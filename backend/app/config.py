from __future__ import annotations
import os
from pathlib import Path

PROJECT_NAME = "环录匣"
DB_PATH = Path(os.environ.get("REELRING_DB", str(Path(__file__).resolve().parents[2] / "data" / "reelring.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def current_db_path() -> Path:
    """每次连接时解析库路径，使进程内切换 REELRING_DB（测试隔离用）即时生效；
    未设置环境变量时回退到模块加载时算出的默认 DB_PATH。"""
    return Path(
        os.environ.get("REELRING_DB", str(DB_PATH))
    )
