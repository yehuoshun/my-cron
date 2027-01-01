"""按 tasks.json 生成每个任务一个 workflow 文件。"""

from __future__ import annotations

import json
from pathlib import Path

from .manifest import Task, validate_manifest

GENERATED_HEADER = (
    "# 由 `python -m cron sync` 从 tasks.json 生成，不要手改；改任务请改 tasks.json 后重跑 sync。"
)
WORKFLOW_DIR = Path(".github/workflows")
PREFIX = "task-"


def workflow_path(task_id: str) -> Path:
    return WORKFLOW_DIR / f"{PREFIX}{task_id}.yml"


def _q(text: str) -> str:
    """JSON 字符串（双引号转义）同时是合法的 YAML 双引号标量。"""
    return json.dumps(text, ensure_ascii=False)


def render_workflow(task: Task) -> str:
    lines = [
        GENERATED_HEADER,
        f"name: {_q(f'{task.id} · {task.name}')}",
        "",
        "on:",
    ]
    if task.enabled:
        lines += ["  schedule:", f"    - cron: {_q(task.cron)}"]
    lines += [
        "  workflow_dispatch:",
        "",
        "permissions:",
        "  contents: write",
        "",
        "concurrency:",
        f"  group: my-cron-{task.id}",
        "  cancel-in-progress: false",
        "",
        "jobs:",
        "  run:",
        "    runs-on: ubuntu-latest",
        "    steps:",
        "      - name: 检出仓库",
        "        uses: actions/checkout@v4",
        "      - name: 设置 Python",
        "        uses: actions/setup-python@v5",
        "        with:",
        '          python-version: "3.12"',
        "      - name: 执行任务",
        "        env:",
        "          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}",
    ]
    for name in task.secrets:
        lines.append(f"          {name}: ${{{{ secrets.{name} }}}}")
    lines += [
        f"        run: python -m cron run {task.id}",
        "",
    ]
    return "\n".join(lines)


def expected_workflows(root: Path) -> dict[Path, str]:
    tasks, problems = validate_manifest(root)
    if problems:
        raise ValueError("tasks.json 校验未通过:\n" + "\n".join(f"- {p}" for p in problems))
    return {workflow_path(task.id): render_workflow(task) for task in tasks}


def sync(root: Path, *, check: bool = False) -> list[str]:
    """生成（或检查）workflow 文件；返回变更/问题列表，check 模式下不写文件。"""
    root = Path(root)
    expected = expected_workflows(root)
    workflow_dir = root / WORKFLOW_DIR
    changes: list[str] = []

    for rel, content in expected.items():
        target = root / rel
        current = target.read_text(encoding="utf-8") if target.is_file() else None
        if current == content:
            continue
        action = "已更新" if target.is_file() else "已新建"
        changes.append(f"{action} {rel.as_posix()}")
        if not check:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")

    # 清理不再对应任务的生成文件（只动带生成标记的文件）
    if workflow_dir.is_dir():
        for target in sorted(workflow_dir.glob(f"{PREFIX}*.yml")):
            rel = target.relative_to(root)
            if rel in expected:
                continue
            changes.append(f"已删除 {rel.as_posix()}（不在 tasks.json 里）")
            if not check:
                target.unlink()

    return changes
