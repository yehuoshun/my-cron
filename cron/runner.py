"""执行 tasks/<id>.py 任务脚本。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .manifest import TASKS_DIR, validate_manifest


def run_tasks(root: Path, task_ids: list[str]) -> int:
    """逐个执行任务脚本；全部成功返回 0，否则返回 1。"""
    root = Path(root)
    tasks, problems = validate_manifest(root)
    if problems:
        print("tasks.json 校验未通过:", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1

    by_id = {task.id: task for task in tasks}
    unknown = [task_id for task_id in task_ids if task_id not in by_id]
    if unknown:
        print(
            f"未知任务: {', '.join(unknown)}（可用: {', '.join(by_id)}）",
            file=sys.stderr,
        )
        return 1

    failed = False
    for task_id in task_ids:
        task = by_id[task_id]
        script = root / TASKS_DIR / f"{task.id}.py"
        print(f"=== 开始任务 {task.id}（{task.name}）===", flush=True)
        code = subprocess.run([sys.executable, str(script)], cwd=root).returncode
        if code == 0:
            print(f"=== 任务 {task.id} 完成 ===", flush=True)
        else:
            print(f"=== 任务 {task.id} 失败（退出码 {code}）===", file=sys.stderr, flush=True)
            failed = True
    return 1 if failed else 0
