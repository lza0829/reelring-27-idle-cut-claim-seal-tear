"""空闲掉电脚本 2：后挡不被打中。

摆场：片段册里前挡没有写入中（只有已封口）；后挡开录并停在第 2 帧，
留着一段「写入中」。只对前挡按一次掉电。
所听的那一种只作用于前挡：前挡最近封口翻空洞；后挡那段写入中的槽，
颜色（页面颜色完全由状态字符串决定）、帧数、索引态全程不变，
后挡不新增掉电痕、机位仍是录制中。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from helper import (
    FRONT,
    REAR,
    check,
    cut,
    face,
    fresh_db,
    index_for,
    push,
    run,
    segment_by_id,
    segments,
    start,
    cuts,
)


def main():
    fresh_db()

    # 后挡开录，送 2 帧：门槛是 4 帧封口，所以停在写入中第 2 帧
    start(REAR)
    pushed = push(REAR, 2)
    rear_open = [s for s in segments(REAR) if s["state"] == "写入中"]
    check(len(rear_open) == 1, "摆场：后挡应恰有一段写入中")
    rear_seg = rear_open[0]
    check(rear_seg["frames"] == 2, f"后挡写入中应停在第 2 帧，实际 {rear_seg['frames']}")

    # 前挡保持种子状态：没有写入中，只有两段封口
    front_before = segments(FRONT)
    check(
        not any(s["state"] == "写入中" for s in front_before)
        and any(s["state"] == "已封口" for s in front_before),
        "摆场：前挡无写入中且有已封口",
    )

    rear_face_before = face(REAR)
    rear_slots_before = [
        {k: s[k] for k in ("slot_no", "state", "seq", "frames", "index_state", "segment_id")}
        for s in rear_face_before["slots"]
    ]
    rear_idx_before = index_for(rear_seg["id"])
    rear_cam_before = rear_face_before["camera"]

    row, err = cut(FRONT)
    check(err is None, f"前挡空闲掉电不应报错：{err}")

    # 前挡按所听的那一种变化
    front_latest = max(front_before, key=lambda s: s["seq"])
    flipped = segment_by_id(front_latest["id"])
    check(flipped["state"] == "空洞", "前挡最近封口应被打成空洞")
    check(index_for(front_latest["id"])["state"] != "已提交", "前挡该段索引应一起变")

    # 后挡写入中段：文件、索引、帧数原封不动
    rear_after = segment_by_id(rear_seg["id"])
    check(rear_after["state"] == "写入中", f"后挡写入中状态被打中：{rear_after['state']}")
    check(rear_after["frames"] == 2, f"后挡帧数被改动：{rear_after['frames']}")
    check(rear_after["index_state"] == rear_seg["index_state"], "后挡索引态被改动")
    rear_idx_after = index_for(rear_seg["id"])
    check(rear_idx_after == rear_idx_before, "后挡索引行被改动")

    # 圆盘上后挡各槽（含颜色所依赖的状态）逐格一致
    rear_face_after = face(REAR)
    rear_slots_after = [
        {k: s[k] for k in ("slot_no", "state", "seq", "frames", "index_state", "segment_id")}
        for s in rear_face_after["slots"]
    ]
    check(
        rear_slots_after == rear_slots_before,
        "后挡圆盘槽颜色/帧/索引全程必须不变",
    )
    check(
        rear_face_after["camera"]["rec_state"] == rear_cam_before["rec_state"] == "录制中",
        "后挡机位仍应是录制中",
    )

    # 痕只记在前挡，后挡一条都不能多
    check(len(cuts(REAR)) == 0, "后挡不应留下掉电痕")
    check(len(cuts(FRONT)) == 1, "前挡应恰有一条掉电痕")


if __name__ == "__main__":
    run(main)
