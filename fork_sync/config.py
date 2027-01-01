"""fork_sync 的镜像清单读取与「上游是否已停更」判断。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "fork_sync" / "mirrors.json"
STALE_DAYS = 60  # 上游超过这个天数没推送就跳过（两个月）


def load_mirrors(config_path: Path = CONFIG_PATH) -> list[dict]:
    """读镜像清单，返回 [{fork, upstream, branch, max_idle_days?}]；结构不对抛 ValueError。"""
    data = json.loads(config_path.read_text(encoding="utf-8"))
    mirrors = data["mirrors"] if isinstance(data, dict) else data
    if not isinstance(mirrors, list):
        raise ValueError("mirrors 清单必须是数组或含 mirrors 数组的对象")
    for i, item in enumerate(mirrors):
        for key in ("fork", "upstream"):
            if not item.get(key) or "/" not in item[key]:
                raise ValueError(f"第 {i} 条缺少合法的 {key}（应为 owner/repo）: {item}")
        if not item.get("branch"):
            item["branch"] = "main"
        idle = item.get("max_idle_days")
        if idle is not None and (not isinstance(idle, int) or idle <= 0):
            raise ValueError(f"第 {i} 条 max_idle_days 必须是正整数: {idle}")
    return mirrors


def is_stale(pushed_at: str | None, max_idle_days: int = STALE_DAYS, now: datetime | None = None) -> bool:
    """上游超过 max_idle_days 天没推送（或已消失）返回 True；时间解析失败当作还活着。"""
    if pushed_at is None:  # 网络故障，不跳过，照常同步
        return False
    if pushed_at == "":  # 上游已消失
        return True
    now = now or datetime.now(timezone.utc)
    try:
        pushed = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return (now - pushed).days > max_idle_days
