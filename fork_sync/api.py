"""fork_sync 的 GitHub REST 查询：上游最后推送时间。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request


def upstream_pushed_at(token: str, upstream: str) -> str | None:
    """查上游仓库的最后推送时间（ISO 串）；404/410 视为已消失返回 ""，网络故障返回 None。

    其它 HTTP 错误（限流、权限等）直接抛出，由调用方决定按仍活跃处理。
    """
    req = urllib.request.Request(
        f"https://api.github.com/repos/{upstream}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp).get("pushed_at")
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            return ""
        raise
