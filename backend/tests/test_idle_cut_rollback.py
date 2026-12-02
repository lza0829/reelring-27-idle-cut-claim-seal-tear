"""空闲掉电脚本 4：按到一半断开，文件和索引回到按下之前。

故障注入：在同一笔事务里，索引行已经改成非已提交、但片段文件状态
还没来得及改成空洞的那一拍掐断。掉电路由的事务边界必须整笔回滚：
片段、索引、掉电痕三张表全部回到按下之前，一条痕都不能留下。
回滚之后再正常按一次，应能成功——证明回滚没有把库弄脏。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from helper import FRONT, check, cuts, fresh_db, run, segments, snapshot


class CutInterrupted(Exception):
    """模拟掉电处理进行到一半进程被掐断。"""


class _FailConn:
    """连接代理：语句照常交给真实连接（在同一事务内生效、未提交），
    命中指定 SQL 片段时在该句执行后立即抛断，模拟进程被掐电。
    返回值就是真实 cursor，fetchone/lastrowid 等行为不变。
    """

    def __init__(self, real, fail_on: str):
        self._real = real
        self._fail_on = fail_on

    def execute(self, sql, params=()):
        cur = self._real.execute(sql, params)
        if self._fail_on in sql:
            raise CutInterrupted(f"在语句中途断开：{sql[:40]}")
        return cur

    def executemany(self, sql, seq):
        return self._real.executemany(sql, seq)

    def executescript(self, sql):
        return self._real.executescript(sql)

    def cursor(self):
        return self._real.cursor()

    def commit(self):
        return self._real.commit()

    def rollback(self):
        return self._real.rollback()

    def close(self):
        return self._real.close()

    def __getattr__(self, name):
        return getattr(self._real, name)


def interrupted_cut(camera_id: int, fail_on: str):
    """用故障连接跑一次掉电服务，返回抛出的异常。"""
    from app.db import connect
    from app.services.ring import power_cut

    real = connect()
    proxy = _FailConn(real, fail_on)
    try:
        power_cut(proxy, camera_id)
        raise AssertionError("故障注入应当让掉电中途抛出异常")
    except CutInterrupted as exc:
        # 与路由事务边界一致：出错即回滚并关连接
        real.rollback()
        real.close()
        return exc


def main():
    fresh_db()
    before = segments(FRONT)
    check(
        len(before) == 2 and all(s["state"] == "已封口" for s in before),
        "摆场：前挡两段已封口、无写入中",
    )
    snap_before = snapshot(FRONT)

    # 索引 UPDATE 已发出、片段 UPDATE 尚未发出的那一拍掐断
    interrupted_cut(FRONT, fail_on="UPDATE index_lines")

    # 三张表都回到按下之前：片段、索引、连痕都不留
    snap_after = snapshot(FRONT)
    check(
        snap_after["segments"] == snap_before["segments"],
        "中断后片段文件状态必须回到按下之前（不能停在半改状态）",
    )
    check(
        snap_after["index_lines"] == snap_before["index_lines"],
        "中断后索引必须回到按下之前（不能只改了索引没改文件）",
    )
    check(
        snap_after["power_cuts"] == snap_before["power_cuts"],
        "中断后掉电痕也必须回滚，一条都不能留",
    )
    check(len(cuts(FRONT)) == 0, "中断不能留下半截痕")
    still_sealed = segments(FRONT)
    check(
        all(s["state"] == "已封口" and s["index_state"] == "已提交" for s in still_sealed),
        "回滚后两段都应仍是已封口/已提交",
    )

    # 也验证另一拍：片段文件已经改完、正要写痕时断开，同样整笔回滚
    interrupted_cut(FRONT, fail_on="INSERT INTO power_cuts")
    check(
        snapshot(FRONT) == snap_before,
        "在写痕前断开也必须整笔回到按下之前",
    )

    # 回滚后库是干净的：正常按一次应成功并落库
    from helper import cut, index_for, segment_by_id

    row, err = cut(FRONT)
    check(err is None, f"回滚后的库应能正常完成一次掉电：{err}")
    latest = max(before, key=lambda s: s["seq"])
    flipped = segment_by_id(latest["id"])
    check(flipped["state"] == "空洞", "正常重试后最近封口应成功变空洞")
    check(index_for(latest["id"])["state"] != "已提交", "正常重试后索引一起变")
    check(len(cuts(FRONT)) == 1, "成功的这一次只留一条痕")


if __name__ == "__main__":
    run(main)
