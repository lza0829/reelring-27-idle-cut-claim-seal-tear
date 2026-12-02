"""空闲掉电脚本 1：最近那段封口变不变。

摆场：片段册里前挡没有「写入中」，槽上只有若干段「已封口」。
所听的那一种：空闲按一次，本台序号最大的已封口段文件状态必须相反——
由「已封口」变「空洞」，对应索引不再是「已提交」；更早的封口连帧带状态原样。
本台连已封口都没有时，只加一条痕，其余一概不动。
圆盘（环面）、片段状态、索引三处必须一起变。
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
    run,
    segment_by_id,
    segments,
    slot_of,
    cuts,
    snapshot,
)


def test_latest_sealed_flips_to_hole():
    fresh_db()
    before = segments(FRONT)
    check(
        all(s["state"] == "已封口" for s in before) and len(before) >= 2,
        "摆场：前挡至少两段已封口且没有写入中",
    )
    check(
        not any(s["state"] == "写入中" for s in before),
        "前挡不能有写入中段",
    )
    latest = max(before, key=lambda s: s["seq"])
    older = [s for s in before if s["id"] != latest["id"]]
    older_kept = [(s["id"], s["state"], s["frames"], s["index_state"]) for s in older]
    before_face = face(FRONT)
    before_latest_slot = slot_of(before_face, latest["slot_no"])

    row, err = cut(FRONT)
    check(err is None, f"空闲掉电不应报错：{err}")

    # 只加了一条痕（痕上的字不写死，只认条数增加且带本台机位）
    after_cuts = cuts(FRONT)
    check(len(after_cuts) == 1, f"应只新增一条掉电痕，实际 {len(after_cuts)}")
    check(after_cuts[0]["camera_id"] == FRONT, "痕要记在前挡名下")

    # 最近那段：文件状态必须与按下之前相反
    flipped = segment_by_id(latest["id"])
    check(
        flipped["state"] == "空洞",
        f"序号最大的封口段应变空洞，实际 {flipped['state']}",
    )
    check(
        flipped["state"] != latest["state"],
        "最近那段的文件状态必须相反",
    )
    # 文件与索引一起变：段上的索引态不再是已提交
    check(
        flipped["index_state"] != "已提交",
        f"打成空洞后段索引态不能仍是已提交，实际 {flipped['index_state']}",
    )
    idx = index_for(latest["id"])
    check(
        idx["state"] != "已提交",
        f"对应索引行不能仍是已提交，实际 {idx['state']}",
    )
    # 帧数不动：空洞只是状态翻转，不吞帧
    check(
        flipped["frames"] == latest["frames"],
        "打成空洞不应改动帧数",
    )

    # 圆盘同一处也要一起变
    after_latest_slot = slot_of(face(FRONT), latest["slot_no"])
    check(
        after_latest_slot["state"] == "空洞",
        f"圆盘上该槽应显示空洞，实际 {after_latest_slot['state']}",
    )
    check(
        after_latest_slot["index_state"] != "已提交",
        "圆盘上该槽索引态应随文件一起变",
    )
    check(
        before_latest_slot["state"] == "已封口",
        "按下之前圆盘该处应是已封口",
    )

    # 更早的封口：文件、索引、帧数全部原样
    for oid, ostate, oframes, oindex in older_kept:
        now_seg = segment_by_id(oid)
        check(now_seg["state"] == ostate, f"更早封口 {oid} 文件状态被改动")
        check(now_seg["frames"] == oframes, f"更早封口 {oid} 帧数被改动")
        check(now_seg["index_state"] == oindex, f"更早封口 {oid} 索引态被改动")
        check(
            index_for(oid)["state"] == "已提交",
            f"更早封口 {oid} 的索引不应被动",
        )

    # 片段册整体：除最近那段外没有别的段被碰
    after = segments(FRONT)
    check(len(after) == len(before), "空闲掉电不应增删片段")


def test_no_sealed_only_leaves_a_trace():
    """本台连已封口都没有（后挡种子库里一段都没有）：只加痕，别的一概不动。"""
    fresh_db()
    check(segments(REAR) == [], "摆场：后挡一段都没有")
    before = snapshot(REAR)

    row, err = cut(REAR)
    check(err is None, f"无段时空闲掉电也不应报错：{err}")

    after_cuts = cuts(REAR)
    check(len(after_cuts) == 1, "无段可打时仍应只加一条痕")
    check(after_cuts[0]["segment_id"] is None, "没有被打中的段，痕不挂片段号")

    after = snapshot(REAR)
    check(after["segments"] == before["segments"], "无段时不应冒出片段")
    check(after["index_lines"] == before["index_lines"], "无段时不应动索引")
    # 只有痕这一张表允许多一行
    check(
        len(after["power_cuts"]) == len(before["power_cuts"]) + 1,
        "无段时只允许痕增加",
    )


def main():
    test_latest_sealed_flips_to_hole()
    test_no_sealed_only_leaves_a_trace()


if __name__ == "__main__":
    run(main)
