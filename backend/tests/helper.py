"""空闲掉电脚本的公共搭建辅助。

每个脚本都用一块独立临时库，从建表 + 种子数据开始，互不污染。
这里的搭建只走服务函数（与页面调用同一套），脚本里的断言对应
掉电页 / 片段册 / 索引 / 圆盘四处能看到的状态。
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def fresh_db() -> Path:
    from app.config import current_db_path

    tmp = Path(tempfile.mkdtemp(prefix="reelring-idle-cut-")) / "reelring.db"
    os.environ["REELRING_DB"] = str(tmp)
    # 延迟到设置好环境变量后再导入，connect 每次动态解析 REELRING_DB
    from app.db import connect, init_schema
    from app.seed import seed_if_empty

    init_schema(connect())
    seed_if_empty()
    return current_db_path()


def raw_conn() -> sqlite3.Connection:
    from app.db import connect

    conn = connect()
    conn.row_factory = sqlite3.Row
    return conn


def start(camera_id: int) -> None:
    from app.db import db
    from app.services.ring import start_rec

    with db() as conn:
        start_rec(conn, camera_id)


def push(camera_id: int, times: int) -> list[dict]:
    """送若干帧，返回每帧落库后的片段状态。送帧会自动开段、自动封口。"""
    from app.db import db
    from app.services.ring import push_frame

    out = []
    with db() as conn:
        for _ in range(times):
            out.append(dict(push_frame(conn, camera_id)))
    return out


def cut(camera_id: int):
    """直接调服务函数，返回 (power_cut 行, 抛出的异常或 None)。"""
    from app.db import db
    from app.services.ring import power_cut

    try:
        with db() as conn:
            row = dict(power_cut(conn, camera_id))
        return row, None
    except Exception as exc:  # 用于按到一半断开的脚本
        return None, exc


def segments(camera_id: int) -> list[dict]:
    with raw_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM segments WHERE camera_id=? ORDER BY seq ASC",
            (camera_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def segment_by_id(segment_id: int) -> dict:
    with raw_conn() as conn:
        return dict(
            conn.execute("SELECT * FROM segments WHERE id=?", (segment_id,)).fetchone()
        )


def index_for(segment_id: int) -> dict:
    with raw_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM index_lines WHERE segment_id=? ORDER BY id",
            (segment_id,),
        ).fetchall()
        assert len(rows) == 1, f"片段 {segment_id} 的索引行应恰好一条，实际 {len(rows)}"
        return dict(rows[0])


def cuts(camera_id: int) -> list[dict]:
    with raw_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM power_cuts WHERE camera_id=? ORDER BY id",
            (camera_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def face(camera_id: int) -> dict:
    """圆盘（环面）视图，按槽号返回。"""
    from app.db import db
    from app.services.ring import ring_face

    with db() as conn:
        return ring_face(conn, camera_id)


def slot_of(face_data: dict, slot_no: int) -> dict:
    for s in face_data["slots"]:
        if s["slot_no"] == slot_no:
            return s
    raise AssertionError(f"圆盘上没有槽 {slot_no}")


def snapshot(camera_id: int) -> dict:
    """整台机位的可持久化状态，用于按到一半断开后回到按下之前的比对。"""
    with raw_conn() as conn:
        segs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM segments WHERE camera_id=? ORDER BY id", (camera_id,)
            ).fetchall()
        ]
        idx = [
            dict(r)
            for r in conn.execute(
                """SELECT i.* FROM index_lines i
                   JOIN segments s ON s.id=i.segment_id
                   WHERE s.camera_id=? ORDER BY i.id""",
                (camera_id,),
            ).fetchall()
        ]
        pc = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM power_cuts WHERE camera_id=? ORDER BY id", (camera_id,)
            ).fetchall()
        ]
    return {"segments": segs, "index_lines": idx, "power_cuts": pc}


def reopen_snapshot(camera_id: int) -> dict:
    """用一条全新连接重新打开当前库文件，模拟进程重启后的持久状态。"""
    import sqlite3

    from app.config import current_db_path

    conn = sqlite3.connect(str(current_db_path()))
    conn.row_factory = sqlite3.Row
    try:
        segs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM segments WHERE camera_id=? ORDER BY id", (camera_id,)
            ).fetchall()
        ]
        idx = [
            dict(r)
            for r in conn.execute(
                """SELECT i.* FROM index_lines i
                   JOIN segments s ON s.id=i.segment_id
                   WHERE s.camera_id=? ORDER BY i.id""",
                (camera_id,),
            ).fetchall()
        ]
        pc = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM power_cuts WHERE camera_id=? ORDER BY id", (camera_id,)
            ).fetchall()
        ]
    finally:
        conn.close()
    return {"segments": segs, "index_lines": idx, "power_cuts": pc}


# 种子里的两台机位
FRONT = 1
REAR = 2


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def run(main) -> None:
    name = getattr(main, "__name__", "脚本")
    try:
        main()
    except AssertionError as exc:
        print(f"[失败] {name}: {exc}")
        sys.exit(1)
    print(f"[通过] {name}")
