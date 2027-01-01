"""fork-radar 任务入口：刷新目标仓库的 fork 快照与 README。"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fork_radar.api import Client, read_token
from fork_radar.job import DEFAULT_TARGET, refresh


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="抓取公开 fork 并刷新 fork-radar 仓库的 README")
    parser.add_argument("--owner", help="账号名，默认取 GITHUB_REPOSITORY_OWNER 或 token 持有者")
    parser.add_argument("--repo", help="目标仓库名，默认 " + DEFAULT_TARGET)
    parser.add_argument("--branch", default="main", help="目标分支，默认 main")
    parser.add_argument(
        "--token-file",
        help="token 文件路径（不给就读 FORK_RADAR_TOKEN / GITHUB_TOKEN / GH_TOKEN）",
    )
    parser.add_argument("--dry-run", action="store_true", help="只算不提交，打印会改哪些文件")
    args = parser.parse_args(argv)

    token = read_token(token_file=args.token_file, base_dir=REPO_ROOT)
    client = Client(token)
    owner = args.owner or os.environ.get("GITHUB_REPOSITORY_OWNER")
    if not owner:
        owner = client.get("/user").get("login")
    if not owner:
        print("[fork-radar] 取不到账号名，请用 --owner 指定", file=sys.stderr)
        return 1

    try:
        result = refresh(
            client,
            owner,
            repo_name=args.repo or DEFAULT_TARGET,
            branch=args.branch,
            dry_run=args.dry_run,
        )
    except Exception as exc:  # noqa: BLE001 - 任务脚本要把失败原因打出来并以非 0 退出
        print(f"[fork-radar] 刷新失败：{exc}", file=sys.stderr)
        return 1

    changed_text = ", ".join(result["changed"]) if result["changed"] else "无"
    if result["dry_run"]:
        print(f"[fork-radar] dry-run：{result['repo']} 将更新 {changed_text}")
    elif result["sha"]:
        print(
            f"[fork-radar] 已提交 {result['sha'][:7]} 到 {result['repo']}：{changed_text}"
            f"（{result['fork_count']} 个 fork）"
        )
    else:
        print(f"[fork-radar] {result['repo']} 内容没有变化，跳过提交")
    return 0


if __name__ == "__main__":
    sys.exit(main())
