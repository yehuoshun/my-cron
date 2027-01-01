"""极简 GitHub REST 客户端与凭据读取，只用标准库。"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

API_ROOT = "https://api.github.com"
USER_AGENT = "my-cron fork-radar (+https://github.com/yehuoshun/my-cron)"
RETRIES = 3


class ApiError(RuntimeError):
    """GitHub API 返回非 2xx 或网络错误。"""

    def __init__(self, path: str, code: int, message: str) -> None:
        super().__init__(f"{path} -> HTTP {code}: {message}")
        self.path = path
        self.code = code
        self.message = message


class Client:
    """极简 GitHub REST 客户端，只用标准库。"""

    def __init__(self, token: str) -> None:
        self.token = token
        self.calls = 0

    def _headers(self) -> dict:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
        }
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        return headers

    def request(self, method: str, path: str, payload: dict | None = None):
        url = path if path.startswith("http") else API_ROOT + path
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        last = None
        for attempt in range(RETRIES):
            headers = self._headers()
            if data is not None:
                headers["Content-Type"] = "application/json"
            request = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    self.calls += 1
                    body = response.read().decode("utf-8")
                    return json.loads(body) if body else {}
            except urllib.error.HTTPError as exc:
                self.calls += 1
                body = exc.read().decode("utf-8", "replace").replace("\n", " ")[:300]
                last = ApiError(path, exc.code, body)
                busy = exc.code >= 500 or (exc.code in (403, 429) and "rate limit" in body.lower())
                if busy and attempt + 1 < RETRIES:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise last from None
            except urllib.error.URLError as exc:
                self.calls += 1
                last = ApiError(path, 0, str(exc.reason))
                if attempt + 1 < RETRIES:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise last from None
            except OSError as exc:  # 读超时 / 连接重置等（TimeoutError 也走这里）
                self.calls += 1
                last = ApiError(path, 0, str(exc))
                if attempt + 1 < RETRIES:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise last from None
        raise last if last else ApiError(path, 0, "unreachable")

    def get(self, path: str):
        return self.request("GET", path)

    def post(self, path: str, payload: dict):
        return self.request("POST", path, payload)

    def patch(self, path: str, payload: dict):
        return self.request("PATCH", path, payload)


def read_token(
    env_names: tuple[str, ...] = ("FORK_RADAR_TOKEN", "GITHUB_TOKEN", "GH_TOKEN"),
    token_file: str | None = None,
    base_dir: Path | None = None,
) -> str:
    """取 token：先读环境变量，再读 --token-file 指定的文件（相对路径按 base_dir 解析）。"""
    for name in env_names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    if token_file:
        path = Path(token_file).expanduser()
        if not path.is_absolute() and base_dir is not None:
            path = Path(base_dir) / path
        if not path.is_file():
            raise SystemExit("找不到 token 文件：" + str(path))
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            raise SystemExit("token 文件是空的：" + str(path))
        return text
    raise SystemExit("缺少凭据：设置 " + " / ".join(env_names) + "，或用 --token-file 指定文件")
