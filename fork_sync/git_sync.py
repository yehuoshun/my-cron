"""fork_sync 的 git 同步执行：clone 镜像 → upstream → fetch → merge → push。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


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
