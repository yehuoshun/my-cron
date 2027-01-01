"""fork_sync 任务入口：把上游更新同步进自己的私有镜像仓库。"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fork_sync.job import main

if __name__ == "__main__":
    sys.exit(main())
