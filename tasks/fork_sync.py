"""fork_sync — 拉取上游更新并同步进自己的私有镜像仓库。

流程：读 fork_sync/mirrors.json 清单 → 对每条记录
git clone 镜像 → 加 upstream → fetch 上游 → merge → push 回镜像。
凭据走环境变量 FORKS_SYNC_TOKEN（GitHub Secrets 注入），仓库内不落任何密钥。
某条失败不中断其它条，最后汇总退出码；全部成功返回 0。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "fork_sync" / "mirrors.json"
SLEEP_SECONDS = 2


def load_mirrors(config_path: Path = CONFIG_PATH) -> list[dict]:
    """读镜像清单，返回 [{fork, upstream, branch}]；结构不对抛 ValueError。"""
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
    return mirrors


def run_git(args: list[str], cwd: Path | None = None) -> bool:
    """跑一条 git 命令，失败时把 stderr 打到本进程 stderr。"""
    proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        print(f"  ! git 失败（exit {proc.returncode}）: {' '.join(args[:4])}…\n{detail}", file=sys.stderr)
    return proc.returncode == 0


def sync_one(token: str, mirror: dict, workdir: Path) -> bool:
    """同步一条镜像：clone → upstream → fetch → merge → push。"""
    fork, upstream, branch = mirror["fork"], mirror["upstream"], mirror["branch"]
    url = lambda repo: f"https://x-access-token:{token}@github.com/{repo}.git"  # noqa: E731
    dest = workdir / fork.replace("/", "__")

    steps = (
        ["git", "clone", "--quiet", url(fork), str(dest)],
        ["git", "-C", str(dest), "remote", "add", "upstream", url(upstream)],
        ["git", "-C", str(dest), "fetch", "--quiet", "upstream", branch],
        ["git", "-C", str(dest), "merge", f"upstream/{branch}", "--no-edit", "--quiet"],
        ["git", "-C", str(dest), "push", "--quiet", "origin", branch],
    )
    for args in steps:
        if not run_git(args, cwd=workdir.parent):
            return False
    return True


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
