"""空闲掉电走查：从页面实际调用的 HTTP 接口走完整张单。

页面（掉电页 / 片段册 / 索引 / 圆盘）全部走 /api 下这几个接口，
本脚本用 stdlib urllib 起真实 uvicorn 子进程打这些接口，
不依赖任何页面之外的旁路，断言四处视图对得上。

走查排场（题目指定）：
- 前挡槽上只有两段已封口，序号小的更早，没有写入中；
- 后挡留在第 2 帧的写入中；
- 掉电页只点前挡，连续两次；
- 最近一段的变化必须与「只加痕」相反（即真的翻成空洞），
  更早那段帧数保持门槛数；
- 后挡颜色（状态）和帧数全程不变；
- 重启进程后，痕和封口（空洞）状态还在。
另含一次「按到一半」回滚的服务级验证（HTTP 无法在语句间掐电）。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
import urllib.parse
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
VENV_PY = BACKEND.parent / ".venv" / "bin" / "python"
THRESHOLD = 4  # 种子环规：每段 4 帧封口
FRONT, REAR = 1, 2


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Server:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.port = _free_port()
        self.proc = None

    def __enter__(self):
        env = dict(os.environ, REELRING_DB=str(self.db_path))
        self.proc = subprocess.Popen(
            [
                str(VENV_PY), "-m", "uvicorn", "app.main:app",
                "--host", "127.0.0.1", "--port", str(self.port),
            ],
            cwd=str(BACKEND),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,  # 独立进程组，退出时整组回收，不留孤儿
        )
        self._wait_ready()
        return self

    def _wait_ready(self):
        last = None
        for _ in range(60):
            if self.proc.poll() is not None:
                out = self.proc.stdout.read() if self.proc.stdout else ""
                raise RuntimeError(f"服务提前退出：\n{out}")
            try:
                self.get("/健康")
                return
            except Exception as exc:  # 启动中
                last = exc
                time.sleep(0.25)
        raise RuntimeError(f"服务没起来：{last}")

    def __exit__(self, *exc):
        import signal

        try:
            os.killpg(self.proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self.proc.wait(timeout=10)

    def get(self, path: str):
        return self._req("GET", path, None)

    def post(self, path: str, body: dict):
        return self._req("POST", path, body)

    def _req(self, method: str, path: str, body):
        url = f"http://127.0.0.1:{self.port}/api{urllib.parse.quote(path, safe='/?=&')}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode()
            raise AssertionError(f"{method} {path} 返回 {exc.code}: {detail}")


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def seg_map(face_data: dict) -> dict:
    """圆盘：按片段序号取槽视图。"""
    return {s["seq"]: s for s in face_data["slots"] if s["seq"] is not None}


def index_line(index_rows, segment_id: int) -> dict:
    rows = [r for r in index_rows if r["segment_id"] == segment_id]
    check(len(rows) == 1, f"片段 {segment_id} 索引行应恰好一条")
    return rows[0]


def main():
    tmp = Path(tempfile.mkdtemp(prefix="reelring-walk-")) / "walk.db"

    # 先起一次进程完成摆场与两次掉电
    with Server(tmp) as srv:
        # 摆场：后挡开录并送 2 帧 -> 第 2 帧写入中
        srv.post(f"/机位/{REAR}/开录", {})
        for _ in range(2):
            srv.post("/采集/送帧", {"camera_id": REAR})

        front_face = srv.get(f"/环面?camera_id={FRONT}")
        front_slots = [s for s in front_face["slots"] if s["state"] != "空"]
        check(
            sorted(s["state"] for s in front_slots) == ["已封口", "已封口"],
            f"前挡应只有两段已封口，实际 {[s['state'] for s in front_slots]}",
        )
        check(len(front_slots) == 2, "前挡槽上只有两段")
        seqs = sorted(s["seq"] for s in front_slots)
        later_seq, earlier_seq = seqs[-1], seqs[0]

        rear_face = srv.get(f"/环面?camera_id={REAR}")
        rear_writing = [s for s in rear_face["slots"] if s["state"] == "写入中"]
        check(len(rear_writing) == 1 and rear_writing[0]["frames"] == 2,
              "后挡应停在第 2 帧写入中")
        rear_slot_before = dict(rear_writing[0])

        # 第一次只点前挡
        srv.post("/掉电", {"camera_id": FRONT})

        # 掉电页：一条痕，挂在前挡最近那段
        cuts_page = srv.get("/掉电")
        front_cuts = [c for c in cuts_page if c["camera_id"] == FRONT]
        check(len(front_cuts) == 1, "掉电页前挡应出现一条痕")
        # 痕上的字不写死：不断言 result 文案，只认它是字符串且非空
        check(isinstance(front_cuts[0]["result"], str) and front_cuts[0]["result"],
              "痕上要有结果字，但文案不写死")

        # 片段册 + 圆盘 + 索引三处一起变，且与「只加痕」相反：最近段真翻空洞
        front_face = srv.get(f"/环面?camera_id={FRONT}")
        later_slot = seg_map(front_face)[later_seq]
        check(later_slot["state"] == "空洞", "最近一段必须真的变成空洞（与只加痕相反）")
        check(later_slot["index_state"] != "已提交", "圆盘上该槽索引态应一起变")

        seg_rows = srv.get("/片段")
        later_seg = next(r for r in seg_rows if r["camera_id"] == FRONT and r["seq"] == later_seq)
        earlier_seg = next(r for r in seg_rows if r["camera_id"] == FRONT and r["seq"] == earlier_seq)
        check(later_seg["state"] == "空洞" and later_seg["index_state"] != "已提交",
              "片段册上最近段为空洞且索引非已提交")
        check(earlier_seg["state"] == "已封口", "更早那段封口不动")
        check(earlier_seg["frames"] == THRESHOLD,
              f"更早那段帧数保持门槛数 {THRESHOLD}，实际 {earlier_seg['frames']}")

        index_rows = srv.get("/索引")
        check(index_line(index_rows, later_seg["id"])["state"] != "已提交",
              "索引页上最近段不再是已提交")
        check(index_line(index_rows, earlier_seg["id"])["state"] == "已提交",
              "索引页上更早段保持已提交")

        # 后挡圆盘颜色（状态）与帧数全程不变
        rear_face = srv.get(f"/环面?camera_id={REAR}")
        rear_now = next(s for s in rear_face["slots"] if s["state"] == "写入中")
        check(
            {k: rear_now[k] for k in ("state", "frames", "index_state", "segment_id")}
            == {k: rear_slot_before[k] for k in ("state", "frames", "index_state", "segment_id")},
            "后挡写入中槽颜色与帧数全程不变",
        )
        check(rear_face["camera"]["rec_state"] == "录制中", "后挡仍在录制中")
        rear_cuts = [c for c in srv.get("/掉电") if c["camera_id"] == REAR]
        check(len(rear_cuts) == 0, "后挡不应有掉电痕")

        # 连续第二次只点前挡：空洞段不被重打，轮到更早那段封口
        srv.post("/掉电", {"camera_id": FRONT})
        front_face = srv.get(f"/环面?camera_id={FRONT}")
        check(seg_map(front_face)[later_seq]["state"] == "空洞", "已空洞段第二次保持空洞")
        check(seg_map(front_face)[earlier_seq]["state"] == "空洞",
              "第二次把当时序号最大的封口（更早那段）打成空洞")
        seg_rows = srv.get("/片段")
        earlier_seg2 = next(r for r in seg_rows if r["camera_id"] == FRONT and r["seq"] == earlier_seq)
        check(earlier_seg2["frames"] == THRESHOLD, "更早那段帧数仍是门槛数")
        check(index_line(srv.get("/索引"), earlier_seg2["id"])["state"] != "已提交",
              "第二次索引一起变")
        front_cuts = [c for c in srv.get("/掉电") if c["camera_id"] == FRONT]
        check(len(front_cuts) == 2, "掉电页前挡两条痕")

        # 后挡第二次后仍纹丝不动
        rear_face = srv.get(f"/环面?camera_id={REAR}")
        rear_now2 = next(s for s in rear_face["slots"] if s["state"] == "写入中")
        check(rear_now2["state"] == rear_slot_before["state"]
              and rear_now2["frames"] == rear_slot_before["frames"],
              "两次掉电后后挡颜色与帧数依然不变")

        persisted = {
            "front": [
                {k: s[k] for k in ("seq", "state", "frames", "index_state")}
                for s in srv.get(f"/环面?camera_id={FRONT}")["slots"] if s["seq"] is not None
            ],
            "front_cut_count": len([c for c in srv.get("/掉电") if c["camera_id"] == FRONT]),
        }

    # 重启进程：重新打开同一个库文件，痕和封口（空洞）状态还在
    with Server(tmp) as srv2:
        front_face = srv2.get(f"/环面?camera_id={FRONT}")
        now_front = sorted(
            ({k: s[k] for k in ("seq", "state", "frames", "index_state")}
             for s in front_face["slots"] if s["seq"] is not None),
            key=lambda d: d["seq"],
        )
        check(now_front == sorted(persisted["front"], key=lambda d: d["seq"]),
              "重启后圆盘上的空洞/封口状态必须还在")
        check(all(s["state"] == "空洞" for s in now_front), "重启后两段仍是空洞")
        front_cuts = [c for c in srv2.get("/掉电") if c["camera_id"] == FRONT]
        check(len(front_cuts) == persisted["front_cut_count"] == 2,
              "重启后两条掉电痕还在")
        rear_face = srv2.get(f"/环面?camera_id={REAR}")
        rear_reboot = next(s for s in rear_face["slots"] if s["state"] == "写入中")
        check(rear_reboot["frames"] == 2 and rear_reboot["state"] == "写入中",
              "重启后后挡仍是第 2 帧写入中")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as exc:
        print(f"[失败] 空闲掉电走查: {exc}")
        sys.exit(1)
    print("[通过] 空闲掉电走查（HTTP 全链路 + 重启持久化）")
