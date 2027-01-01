"""fork_sync 的一次完整同步流程：查停更 → 跳过或 clone/merge/push。"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

from .api import upstream_pushed_at
from .config import STALE_DAYS, is_stale, load_mirrors
from .git_sync import sync_one

SLEEP_SECONDS = 2


def main() -> int:
    token = os.environ.get("FORKS_SYNC_TOKEN", "").strip()
    if not token:
        print("缺少环境变量 FORKS_SYNC_TOKEN", file=sys.stderr)
        return 1

    mirrors = load_mirrors()
    print(f"共 {len(mirrors)} 条镜像待同步")
    failed: list[str] = []
    with tempfile.TemporaryDirectory(prefix="fork-sync-") as tmp:
        workdir = Path(tmp)
        for mirror in mirrors:
            fork = mirror["fork"]
            print(f"=== {fork}（{mirror['branch']}）<- {mirror['upstream']}", flush=True)
            max_idle = mirror.get("max_idle_days", STALE_DAYS)
            try:
                pushed = upstream_pushed_at(token, mirror["upstream"])
            except OSError as exc:
                print(f"  ! 查询上游状态失败，按仍活跃处理: {exc}", file=sys.stderr)
                pushed = None
            if pushed is not None and is_stale(pushed, max_idle):
                print(f"  跳过：上游超过 {max_idle} 天没更新（pushed_at={pushed or '上游已消失'}），不再访问")
                continue
            if sync_one(token, mirror, workdir):
                print("  OK 同步完成（无变化时 push 为 no-op）")
            else:
                failed.append(fork)
            time.sleep(SLEEP_SECONDS)

    if failed:
        print("同步失败，需人工处理: " + ", ".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
