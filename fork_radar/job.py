"""一次完整的 fork-radar 刷新：读模板与分组 → 抓 fork → 渲染 → 提交回本仓库的 docs/fork-radar.md。"""

from __future__ import annotations

import json

from .publish import RemoteRepo
from .readme import render_page
from .snapshot import collect

DEFAULT_TARGET = "my-cron"
PAGE_PATH = "docs/fork-radar.md"
TEMPLATE_PATH = "docs/fork-radar.template.md"
CURATION_PATH = "docs/fork-radar.curation.json"
COMMIT_MESSAGE = "chore: 刷新 docs/fork-radar.md"


def refresh(
    client,
    owner: str,
    repo_name: str = DEFAULT_TARGET,
    branch: str = "main",
    dry_run: bool = False,
) -> dict:
    """刷新 owner/repo_name 的 docs/fork-radar.md，返回结果摘要。"""
    remote = RemoteRepo(client, f"{owner}/{repo_name}", branch)
    template = remote.read_text(TEMPLATE_PATH)
    if template is None:
        raise RuntimeError(f"目标仓库缺少 {TEMPLATE_PATH}: {remote.slug}")
    curation_text = remote.read_text(CURATION_PATH)
    curation = json.loads(curation_text) if curation_text else {}

    payload = collect(client, owner)
    page_text = render_page(payload, curation, template)

    files = {PAGE_PATH: page_text}
    changed = {path: text for path, text in files.items() if remote.read_text(path) != text}
    result = {
        "owner": owner,
        "repo": remote.slug,
        "fork_count": len(payload.get("forks") or []),
        "changed": sorted(changed),
        "sha": None,
        "dry_run": dry_run,
    }
    if dry_run or not changed:
        return result
    result["sha"] = remote.commit(changed, COMMIT_MESSAGE)
    return result
