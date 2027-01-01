"""通过 GitHub REST API 把状态文件提交回仓库（只用标准库，不依赖本地 git）。"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

API_ROOT = "https://api.github.com"
USER_AGENT = "my-cron watchtower (+https://github.com/yehuoshun/my-cron)"
RETRIES = 3


class PublishError(RuntimeError):
    """GitHub API 请求或提交失败。"""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class GitHub:
    """极简 GitHub REST 客户端（只实现提交状态需要的 GET / POST / PATCH）。"""

    def __init__(self, token: str) -> None:
        self.token = token

    def _headers(self) -> dict:
        return {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
            "Authorization": "Bearer " + self.token,
        }

    def request(self, method: str, path: str, payload: dict | None = None):
        url = path if path.startswith("http") else API_ROOT + path
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        last: PublishError | None = None
        for attempt in range(RETRIES):
            headers = self._headers()
            if data is not None:
                headers["Content-Type"] = "application/json"
            request = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = response.read().decode("utf-8")
                    return json.loads(body) if body else {}
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace").replace("\n", " ")[:300]
                last = PublishError(f"{method} {path} -> HTTP {exc.code}: {detail}", exc.code)
                busy = exc.code >= 500 or exc.code in (403, 429)
                if busy and attempt + 1 < RETRIES:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise last from None
            except (urllib.error.URLError, OSError) as exc:
                last = PublishError(f"{method} {path} -> {type(exc).__name__}: {exc}")
                if attempt + 1 < RETRIES:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise last from None
        raise last if last else PublishError(f"{method} {path} -> unreachable")

    def get(self, path: str):
        return self.request("GET", path)

    def post(self, path: str, payload: dict):
        return self.request("POST", path, payload)

    def patch(self, path: str, payload: dict):
        return self.request("PATCH", path, payload)


class StateRepo:
    """把文件经 Git Data API 一次提交回目标仓库分支；分支头被并发推进时重试一次。"""

    def __init__(self, client, slug: str, branch: str = "main") -> None:
        self.client = client
        self.slug = slug
        self.branch = branch

    def commit(self, files: dict[str, str], message: str) -> str:
        last: PublishError | None = None
        for attempt in range(2):
            try:
                return self._commit_once(files, message)
            except PublishError as exc:
                last = exc
                if exc.status in (409, 422) and attempt == 0:
                    continue
                raise
        raise last if last else PublishError("提交失败")

    def _commit_once(self, files: dict[str, str], message: str) -> str:
        ref = self.client.get(f"/repos/{self.slug}/git/ref/heads/{self.branch}")
        head_sha = ((ref.get("object") or {}).get("sha")) or ""
        if not head_sha:
            raise PublishError("读不到分支头：" + self.branch)
        head = self.client.get(f"/repos/{self.slug}/git/commits/{head_sha}")
        base_tree = (head.get("tree") or {}).get("sha")

        entries = []
        for path, content in files.items():
            blob = self.client.post(
                f"/repos/{self.slug}/git/blobs",
                {"content": content, "encoding": "utf-8"},
            )
            entries.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        tree = self.client.post(
            f"/repos/{self.slug}/git/trees",
            {"base_tree": base_tree, "tree": entries},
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
