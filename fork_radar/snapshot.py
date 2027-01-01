"""抓取账号下全部公开 fork，并记录上游与同步状态，生成 forks.json 的数据结构。"""

from __future__ import annotations

import sys
from datetime import datetime, timezone

from .api import ApiError


def list_repos(client, owner: str) -> list[dict]:
    """只读公开仓库列表：用 token 读得了，也永远不会把私有仓库漏进 README。"""
    repos: list[dict] = []
    page = 1
    while True:
        path = f"/users/{owner}/repos?type=owner&per_page=100&sort=pushed&page={page}"
        batch = client.get(path)
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return repos


def sync_state(client, detail: dict) -> dict:
    """比对 fork 与上游的分支差异：base=上游分支，head=我的分支。"""
    parent = detail.get("parent") or {}
    owner = (detail.get("owner") or {}).get("login") or detail.get("full_name", "/").split("/")[0]
    head_branch = detail.get("default_branch") or "main"
    base_branch = parent.get("default_branch") or "main"
    path = "/repos/" + str(parent.get("full_name")) + "/compare/" + base_branch + "..." + owner + ":" + head_branch
    try:
        compare = client.get(path)
    except ApiError as exc:
        return {
            "state": "unknown",
            "ahead_by": None,
            "behind_by": None,
            "base_branch": base_branch,
            "head_branch": head_branch,
            "error": str(exc),
        }
    mapping = {"identical": "synced", "ahead": "ahead", "behind": "behind", "diverged": "diverged"}
    return {
        "state": mapping.get(compare.get("status") or "", "unknown"),
        "ahead_by": compare.get("ahead_by"),
        "behind_by": compare.get("behind_by"),
        "total_commits": compare.get("total_commits"),
        "base_branch": base_branch,
        "head_branch": head_branch,
    }


def upstream_of(parent: dict | None) -> dict | None:
    if not parent:
        return None
    return {
        "full_name": parent.get("full_name"),
        "html_url": parent.get("html_url"),
        "description": parent.get("description"),
        "language": parent.get("language"),
        "stars": parent.get("stargazers_count"),
        "archived": bool(parent.get("archived")),
        "default_branch": parent.get("default_branch"),
        "pushed_at": parent.get("pushed_at"),
    }


def collect(client, owner: str) -> dict:
    """扫描 owner 的公开 fork，返回可以直接写入 data/forks.json 的 payload。"""
    print("[fork-radar] 账号 " + str(owner) + "，开始扫描……", file=sys.stderr)
    repos = list_repos(client, owner)
    forks = [item for item in repos if item.get("fork") and not item.get("private")]
    forks.sort(key=lambda item: item["full_name"].lower())
    print(
        "[fork-radar] 仓库 " + str(len(repos)) + " 个，其中公开 fork " + str(len(forks)) + " 个",
        file=sys.stderr,
    )

    entries: list[dict] = []
    errors: list[dict] = []
    for repo in forks:
        upstream = None
        sync: dict = {"state": "unknown", "ahead_by": None, "behind_by": None}
        try:
            detail = client.get("/repos/" + repo["full_name"])
            parent = detail.get("parent")
            if parent:
                upstream = upstream_of(parent)
                sync = sync_state(client, detail)
            else:
                sync = {"state": "upstream-missing", "ahead_by": None, "behind_by": None}
        except ApiError as exc:
            blocked = exc.code == 403 and "blocked" in (exc.message or "").lower()
            snapshot = "GitHub 已屏蔽该仓库（Repository access blocked / ToS）" if blocked else str(exc)
            sync = {
                "state": "blocked" if blocked else "unknown",
                "ahead_by": None,
                "behind_by": None,
                "error": snapshot,
            }
            errors.append({"repo": repo["full_name"], "error": snapshot})
            print("[fork-radar] 抓取失败 " + repo["full_name"] + ": " + snapshot, file=sys.stderr)

        entries.append(
            {
                "name": repo["name"],
                "full_name": repo["full_name"],
                "html_url": repo["html_url"],
                "description": repo.get("description"),
                "language": repo.get("language"),
                "topics": repo.get("topics") or [],
                "stars": repo.get("stargazers_count"),
                "archived": bool(repo.get("archived")),
                "default_branch": repo.get("default_branch"),
                "created_at": repo.get("created_at"),
                "pushed_at": repo.get("pushed_at"),
                "upstream": upstream,
                "sync": sync,
            }
        )
        print("  - " + repo["name"] + " → " + str(sync.get("state")), file=sys.stderr)

    return {
        "owner": owner,
        "source": "https://github.com/" + str(owner),
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "api_calls": client.calls,
        "total_repos": len(repos),
        "fork_count": len(entries),
        "forks": entries,
        "errors": errors,
    }
