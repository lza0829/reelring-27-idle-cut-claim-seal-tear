"""空闲掉电脚本 3：连续按两次。

摆场：前挡无写入中，只有已封口段。
规则：
- 每按一次只打当前「序号最大的已封口段」；已经变成空洞的段，
  第二次不能再当成已封口打一遍。
- 每按一次各加一条痕；痕挂的片段号必须是当次真正被打中的段。
- 两次之后所有被打中的段都是空洞、索引都不再已提交，帧数一律不动。
另摆一个只有一段封口的场子：第二次没有封口可打，只加痕，
已经空洞的那段保持空洞、不被二次触碰。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from helper import (
    FRONT,
    check,
    cut,
    fresh_db,
    index_for,
    run,
    segment_by_id,
    segments,
    cuts,
)


def test_two_sealed_two_presses():
    fresh_db()
    sealed_before = segments(FRONT)
    check(len(sealed_before) == 2, "摆场：前挡恰好两段已封口")
    check(all(s["state"] == "已封口" for s in sealed_before), "两段都应已封口")
    latest = max(sealed_before, key=lambda s: s["seq"])
    earlier = min(sealed_before, key=lambda s: s["seq"])
    latest_frames, earlier_frames = latest["frames"], earlier["frames"]

    # 第一次：打序号最大的封口
    row1, err1 = cut(FRONT)
    check(err1 is None, f"第一次掉电不应报错：{err1}")
    first = segment_by_id(latest["id"])
    check(first["state"] == "空洞", "第一次后最近封口应变空洞")
    check(index_for(latest["id"])["state"] != "已提交", "第一次索引应一起变")
    check(segment_by_id(earlier["id"])["state"] == "已封口", "第一次更早封口不动")
    trace1 = cuts(FRONT)
    check(len(trace1) == 1 and trace1[0]["segment_id"] == latest["id"],
          "第一条痕应挂在第一次被打中的段上")

    # 第二次：空洞段不得再被当封口；轮到当时序号最大的封口
    row2, err2 = cut(FRONT)
    check(err2 is None, f"第二次掉电不应报错：{err2}")
    first_again = segment_by_id(latest["id"])
    check(first_again["state"] == "空洞", "已空洞的段第二次不能被改回/重打")
    check(first_again["frames"] == latest_frames, "第一次被打段的帧数不得二次变动")
    check(index_for(latest["id"])["state"] != "已提交", "第一次段索引保持非已提交")

    second_target = segment_by_id(earlier["id"])
    check(second_target["state"] == "空洞",
          f"第二次应打剩下序号最大的封口，实际 {second_target['state']}")
    check(second_target["frames"] == earlier_frames, "第二次被打段帧数不动")
    check(index_for(earlier["id"])["state"] != "已提交", "第二次索引应一起变")

    traces = cuts(FRONT)
    check(len(traces) == 2, "连按两次应恰有两条痕")
    check(traces[1]["segment_id"] == earlier["id"],
          "第二条痕应挂在第二次被打中的段上，而不是已空洞的那段")
    check(traces[0]["segment_id"] != traces[1]["segment_id"],
          "两次痕不能指向同一段（空洞段被重打）")

    final = segments(FRONT)
    check(all(s["state"] == "空洞" for s in final), "两段最终都应是空洞")
    check({s["frames"] for s in final} == {latest_frames, earlier_frames},
          "所有段帧数保持原样")


def test_one_sealed_second_press_only_traces():
    fresh_db()
    # 先手动把序号较小的封口段清掉，只留一段封口（删其索引与片段）
    import sqlite3

    from app.config import current_db_path

    conn = sqlite3.connect(str(current_db_path()))
    try:
        segs = conn.execute(
            "SELECT id, seq FROM segments WHERE camera_id=? ORDER BY seq", (FRONT,)
        ).fetchall()
        smaller = min(segs, key=lambda r: r[1])
        conn.execute("DELETE FROM index_lines WHERE segment_id=?", (smaller[0],))
        conn.execute("DELETE FROM segments WHERE id=?", (smaller[0],))
        conn.commit()
    finally:
        conn.close()

    only = segments(FRONT)
    check(len(only) == 1 and only[0]["state"] == "已封口", "摆场：只剩一段已封口")
    lone = only[0]
    lone_frames = lone["frames"]

    first_row, err1 = cut(FRONT)
    check(err1 is None, f"第一次掉电不应报错：{err1}")
    check(segment_by_id(lone["id"])["state"] == "空洞", "第一次把独苗封口打成空洞")

    # 第二次：没有任何已封口，只能加痕，空洞段不许被重打
    second_row, err2 = cut(FRONT)
    check(err2 is None, f"第二次无封口可打也不应报错：{err2}")
    lone_after = segment_by_id(lone["id"])
    check(lone_after["state"] == "空洞", "已空洞段第二次仍须保持空洞")
    check(lone_after["frames"] == lone_frames, "空洞段帧数不得被二次改动")
    check(index_for(lone["id"])["state"] != "已提交", "空洞段索引保持非已提交")

    traces = cuts(FRONT)
    check(len(traces) == 2, "两次各一条痕")
    check(traces[0]["segment_id"] == lone["id"], "第一条痕挂在被打中的独苗段")
    check(traces[1]["segment_id"] is None,
          "第二次无封口可打，痕不挂任何片段号")


def main():
    test_two_sealed_two_presses()
    test_one_sealed_second_press_only_traces()


if __name__ == "__main__":
    run(main)
