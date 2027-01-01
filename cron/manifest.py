"""tasks.json 的读取与校验。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

MANIFEST_NAME = "tasks.json"
TASKS_DIR = "tasks"
TASK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
SECRET_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")

# 5 段 cron：分 时 日 月 周；周字段 0 和 7 都表示周日
CRON_FIELDS = (
    ("分", 0, 59),
    ("时", 0, 23),
    ("日", 1, 31),
    ("月", 1, 12),
    ("周", 0, 7),
)


class ManifestError(ValueError):
    """tasks.json 读取失败或结构不对。"""


@dataclass(frozen=True)
class Task:
    id: str
    name: str
    cron: str
    enabled: bool = True
    description: str = ""
    secrets: tuple[str, ...] = ()

    @property
    def script(self) -> str:
        return f"{TASKS_DIR}/{self.id}.py"


def _check_cron_field(field: str, lo: int, hi: int, label: str) -> str | None:
    if not field:
        return f"{label}字段为空"
    for part in field.split(","):
        if "/" in part:
            part, _, step_text = part.partition("/")
            if not step_text.isdigit() or int(step_text) == 0:
                return f"{label}字段的步长不合法: {field}"
            if part == "*":
                part = f"{lo}-{hi}"
        if part == "*":
            continue
        if "-" in part:
            start, _, end = part.partition("-")
            if not (start.isdigit() and end.isdigit()):
                return f"{label}字段范围不合法: {field}"
            start, end = int(start), int(end)
            if start > end or start < lo or end > hi:
                return f"{label}字段范围越界: {field}（允许 {lo}-{hi}）"
            continue
        if not part.isdigit():
            return f"{label}字段只支持数字、*、-、,、/: {field}"
        value = int(part)
        if value < lo or value > hi:
            return f"{label}字段越界: {field}（允许 {lo}-{hi}）"
    return None


def validate_cron(expr: object) -> list[str]:
    """校验 5 段 cron 表达式，返回问题列表（空表示合法）。"""
    if not isinstance(expr, str):
        return ["cron 必须是字符串"]
    fields = expr.split()
    if len(fields) != 5:
        return [f"cron 必须是 5 段（分 时 日 月 周）: {expr!r} 有 {len(fields)} 段"]
    problems: list[str] = []
    for field, (label, lo, hi) in zip(fields, CRON_FIELDS):
        problem = _check_cron_field(field, lo, hi, label)
        if problem:
            problems.append(problem)
    return problems


def load_manifest(root: Path) -> dict:
    path = Path(root) / MANIFEST_NAME
    if not path.is_file():
        raise ManifestError(f"找不到 {MANIFEST_NAME}: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ManifestError(f"{MANIFEST_NAME} 不是合法 JSON: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise ManifestError(f'{MANIFEST_NAME} 顶层必须是 {{"tasks": [...]}}')
    return data


def validate_manifest(root: Path) -> tuple[list[Task], list[str]]:
    """返回 (合法任务列表, 问题列表)；有问题时任务列表不完整。"""
    root = Path(root)
    try:
        data = load_manifest(root)
    except ManifestError as exc:
        return [], [str(exc)]

    tasks: list[Task] = []
    problems: list[str] = []
    seen: set[str] = set()
    for index, raw in enumerate(data["tasks"]):
        where = f"tasks[{index}]"
        if not isinstance(raw, dict):
            problems.append(f"{where} 必须是对象")
            continue
        task_id = raw.get("id")
        if not isinstance(task_id, str) or not TASK_ID_RE.match(task_id):
            problems.append(
                f"{where}.id 只能用小写字母、数字、- 和 _，且以字母/数字开头: {task_id!r}"
            )
            continue
        where = f"tasks[{index}] ({task_id})"
        if task_id in seen:
            problems.append(f"{where} id 重复")
            continue
        seen.add(task_id)

        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            problems.append(f"{where}.name 不能为空")
            name = task_id

        cron = raw.get("cron")
        for problem in validate_cron(cron):
            problems.append(f"{where}.cron: {problem}")

        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            problems.append(f"{where}.enabled 必须是 true/false")

        description = raw.get("description", "")
        if not isinstance(description, str):
            problems.append(f"{where}.description 必须是字符串")
            description = ""

        secrets = raw.get("secrets", [])
        if not isinstance(secrets, list) or any(
            not isinstance(item, str) or not SECRET_NAME_RE.match(item) for item in secrets
        ):
            problems.append(f"{where}.secrets 必须是大写环境变量名组成的数组（如 FORK_RADAR_TOKEN）")
            secrets = []
        elif len(set(secrets)) != len(secrets):
            problems.append(f"{where}.secrets 不能重复")
            secrets = []

        if not (root / TASKS_DIR / f"{task_id}.py").is_file():
            problems.append(f"{where} 缺少脚本 {TASKS_DIR}/{task_id}.py")

        tasks.append(
            Task(
                id=task_id,
                name=name,
                cron=cron if isinstance(cron, str) else "",
                enabled=bool(enabled),
                description=description,
                secrets=tuple(secrets),
            )
        )
    return tasks, problems
