"""一次完整的 fork-radar 刷新：读模板与分组 → 抓 fork → 渲染 → 提交回目标仓库。"""

from __future__ import annotations

import json

from .publish import RemoteRepo
from .readme import render_page
from .snapshot import collect

DEFAULT_TARGET = "fork-radar"
COMMIT_MESSAGE = "chore: 刷新 fork 快照与 README"


def refresh(
    client,
    owner: str,
    repo_name: str = DEFAULT_TARGET,
    branch: str = "main",
    dry_run: bool = False,
) -> dict:
    """刷新 owner/repo_name 的 data/forks.json 与 README.md，返回结果摘要。"""
    remote = RemoteRepo(client, f"{owner}/{repo_name}", branch)
    template = remote.read_text("README.template.md")
    if template is None:
        raise RuntimeError(f"目标仓库缺少 README.template.md: {remote.slug}")
    curation_text = remote.read_text("curation.json")
    curation = json.loads(curation_text) if curation_text else {}

    payload = collect(client, owner)
    forks_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    readme_text = render_page(payload, curation, template)

    files = {"data/forks.json": forks_text, "README.md": readme_text}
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
