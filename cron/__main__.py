"""my-cron 命令行：list / validate / sync / run。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .manifest import validate_manifest
from .runner import run_tasks
from .sync import sync

DEFAULT_ROOT = Path(__file__).resolve().parent.parent


def _task_table(tasks) -> str:
    rows = [("id", "启用", "cron (UTC)", "名称")]
    for task in tasks:
        rows.append((task.id, "是" if task.enabled else "否", task.cron, task.name))
    widths = [max(len(cell) for cell in column) for column in zip(*rows)]
    lines: list[str] = []
    for index, row in enumerate(rows):
        lines.append("  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip())
        if index == 0:
            lines.append("  ".join("-" * width for width in widths))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m cron",
        description="my-cron：把定时任务交给 GitHub Actions 跑",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=DEFAULT_ROOT,
        help="仓库根目录（默认本包所在仓库）",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="列出 tasks.json 里的任务")
    sub.add_parser("validate", help="校验 tasks.json 与任务脚本")

    sync_parser = sub.add_parser("sync", help="按 tasks.json 生成 workflow 文件")
    sync_parser.add_argument(
        "--check", action="store_true", help="只检查是否最新，不写文件；过时返回 1"
    )

    run_parser = sub.add_parser("run", help="执行指定任务脚本")
    run_parser.add_argument("task_ids", nargs="+", help="任务 id（tasks.json 里的 id）")

    args = parser.parse_args(argv)
    root = args.root.resolve()

    if args.command == "list":
        tasks, problems = validate_manifest(root)
        for problem in problems:
            print(f"! {problem}", file=sys.stderr)
        print(_task_table(tasks))
        return 1 if problems else 0

    if args.command == "validate":
        tasks, problems = validate_manifest(root)
        if problems:
            print("tasks.json 校验未通过:", file=sys.stderr)
            for problem in problems:
                print(f"- {problem}", file=sys.stderr)
            return 1
        enabled = sum(1 for task in tasks if task.enabled)
        print(f"OK：{len(tasks)} 个任务，其中 {enabled} 个启用")
        return 0

    if args.command == "sync":
        try:
            changes = sync(root, check=args.check)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if not changes:
            print("workflow 已是最新")
            return 0
        for change in changes:
            print(change)
        if args.check:
            print(
                "workflow 不是最新，请运行 python -m cron sync 后提交",
                file=sys.stderr,
            )
            return 1
        return 0

    if args.command == "run":
        return run_tasks(root, args.task_ids)

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
