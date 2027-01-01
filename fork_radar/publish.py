"""通过 GitHub REST API 读写目标仓库文件，并把变更提交回分支（不依赖本地 git）。"""

from __future__ import annotations

import base64

from .api import ApiError


class RemoteRepo:
    """目标仓库（如 yehuoshun/fork-radar）的读写封装。"""

    def __init__(self, client, slug: str, branch: str = "main") -> None:
        self.client = client
        self.slug = slug
        self.branch = branch

    def read_text(self, path: str) -> str | None:
        """读取分支上某个文本文件；文件不存在返回 None。"""
        try:
            data = self.client.get(f"/repos/{self.slug}/contents/{path}?ref={self.branch}")
        except ApiError as exc:
            if exc.code == 404:
                return None
            raise
        if not isinstance(data, dict) or "content" not in data:
            return None
        return base64.b64decode(data["content"]).decode("utf-8")

    def commit(self, files: dict[str, str], message: str) -> str:
        """把 files（路径→文本）一次提交到分支，返回新 commit sha。"""
        ref = self.client.get(f"/repos/{self.slug}/git/ref/heads/{self.branch}")
        head_sha = ((ref.get("object") or {}).get("sha")) or ""
        if not head_sha:
            raise RuntimeError("读不到分支头：" + self.branch)
        head = self.client.get(f"/repos/{self.slug}/git/commits/{head_sha}")
        base_tree = (head.get("tree") or {}).get("sha")

        tree_entries = []
        for path, content in files.items():
            blob = self.client.post(
                f"/repos/{self.slug}/git/blobs",
                {"content": content, "encoding": "utf-8"},
            )
            tree_entries.append(
                {"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]}
            )
        tree = self.client.post(
            f"/repos/{self.slug}/git/trees",
            {"base_tree": base_tree, "tree": tree_entries},
        )
        commit = self.client.post(
            f"/repos/{self.slug}/git/commits",
            {"message": message, "tree": tree["sha"], "parents": [head_sha]},
        )
        self.client.patch(
            f"/repos/{self.slug}/git/refs/heads/{self.branch}",
            {"sha": commit["sha"], "force": False},
        )
        return commit["sha"]
