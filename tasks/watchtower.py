"""watchtower 任务入口：检查网页更新，发钉钉通知，并把状态提交回本仓库。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from watchtower.job import run_job

DEFAULT_TARGETS = REPO_ROOT / "watchtower" / "targets.json"
DEFAULT_STATE = REPO_ROOT / "state" / "watchtower.json"


def _read_token(token_file: str | None) -> str:
    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    if not token_file:
        return ""
    path = Path(token_file).expanduser()
    if not path.is_absolute():
        path = REPO_ROOT / path
    if not path.is_file():
        raise SystemExit("找不到 token 文件：" + str(path))
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise SystemExit("token 文件是空的：" + str(path))
    return text


def _repo_path(state_path: Path) -> str:
    try:
        return state_path.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return "state/watchtower.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="检查网页更新，发钉钉通知，状态回写 state/watchtower.json"
    )
    parser.add_argument("--targets", help="目标配置，默认 watchtower/targets.json")
    parser.add_argument("--state", help="状态文件，默认 state/watchtower.json")
    parser.add_argument("--repo", help="提交状态的目标仓库 owner/name，默认 GITHUB_REPOSITORY")
    parser.add_argument("--branch", default="main", help="目标分支，默认 main")
    parser.add_argument("--token-file", help="token 文件路径（不给就读 GITHUB_TOKEN / GH_TOKEN）")
    parser.add_argument("--dry-run", action="store_true", help="只检查并打印结果，不通知、不写状态")
    args = parser.parse_args(argv)

    targets_path = Path(args.targets) if args.targets else DEFAULT_TARGETS
    state_path = Path(args.state) if args.state else DEFAULT_STATE
    repo = args.repo or os.environ.get("GITHUB_REPOSITORY", "")
    return run_job(
        targets_path,
        state_path,
        dry_run=args.dry_run,
        repo=repo,
        branch=args.branch,
        token=_read_token(args.token_file),
        commit_path=_repo_path(state_path),
    )


if __name__ == "__main__":
    sys.exit(main())
