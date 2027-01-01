"""fork_radar 包与任务的单元测试（不联网，用假 API 客户端）。"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from fork_radar.api import ApiError, read_token
from fork_radar.job import COMMIT_MESSAGE, DEFAULT_TARGET, PAGE_PATH, refresh
from fork_radar.publish import RemoteRepo
from fork_radar.readme import render_page
from fork_radar.render import group_of, localize, status_cell
from fork_radar.snapshot import collect

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = (
    "# 标题\n\n{{TOTAL_LINE}}\n\n数据快照：{{GENERATED_AT}}\n\n"
    "{{OVERVIEW}}\n\n{{GROUPS}}\n\n{{WATCHLIST}}\n"
)


class FakeClient:
    """按 (method, path 前缀) 路由的假客户端，记录全部调用。"""

    def __init__(self, routes):
        self.routes = list(routes)
        self.calls: list[tuple[str, str, object]] = []

    def _call(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        for route_method, prefix, value in self.routes:
            if route_method == method and path.startswith(prefix):
                if callable(value):
                    return value(path, payload)
                return value
        raise AssertionError(f"unexpected API call: {method} {path}")

    def get(self, path):
        return self._call("GET", path)

    def post(self, path, payload):
        return self._call("POST", path, payload)

    def patch(self, path, payload):
        return self._call("PATCH", path, payload)


def repo_entry(name, fork=True, private=False, description=None, language="Python"):
    return {
        "name": name,
        "full_name": "mock/" + name,
        "html_url": "https://github.com/mock/" + name,
        "fork": fork,
        "private": private,
        "description": description,
        "language": language,
        "topics": [],
        "stargazers_count": 1,
        "archived": False,
        "default_branch": "main",
        "created_at": "2025-01-01T00:00:00Z",
        "pushed_at": "2026-12-01T00:00:00Z",
    }


def fork_parent(name, archived=False, stars=100):
    return {
        "full_name": "up/" + name,
        "html_url": "https://github.com/up/" + name,
        "description": "upstream " + name,
        "language": "Python",
        "stargazers_count": stars,
        "archived": archived,
        "default_branch": "main",
        "pushed_at": "2026-12-01T00:00:00Z",
    }


class SnapshotTest(unittest.TestCase):
    def test_collect_classifies_synced_ahead_and_blocked(self):
        repos = [
            repo_entry("ahead-repo", description="llm agent tool"),
            repo_entry("behind-repo", description="java mybatis"),
            repo_entry("blocked-repo"),
            repo_entry("not-a-fork", fork=False),
            repo_entry("private-fork", private=True),
        ]
        client = FakeClient(
            [
                ("GET", "/users/mock/repos", repos),
                (
                    "GET",
                    "/repos/mock/ahead-repo",
                    {"owner": {"login": "mock"}, "default_branch": "main", "parent": fork_parent("ahead-repo")},
                ),
                ("GET", "/repos/mock/behind-repo", {"owner": {"login": "mock"}, "default_branch": "main", "parent": fork_parent("behind-repo")}),
                ("GET", "/repos/mock/blocked-repo", ApiError("/repos/mock/blocked-repo", 403, "Repository access blocked")),
                ("GET", "/repos/up/ahead-repo/compare/main...mock:main", {"status": "ahead", "ahead_by": 2, "behind_by": 0, "total_commits": 2}),
                ("GET", "/repos/up/behind-repo/compare/main...mock:main", {"status": "behind", "ahead_by": 0, "behind_by": 5, "total_commits": 5}),
            ]
        )

        # blocked-repo 的 GET 需要抛错而不是返回：把 ApiError 包一层
        fixed_routes = []
        for method, prefix, value in client.routes:
            if isinstance(value, Exception):
                def raiser(path, payload=None, exc=value):
                    raise exc
                fixed_routes.append((method, prefix, raiser))
            else:
                fixed_routes.append((method, prefix, value))
        client.routes = fixed_routes

        with contextlib.redirect_stderr(io.StringIO()):
            payload = collect(client, "mock")

        names = [item["name"] for item in payload["forks"]]
        self.assertEqual(names, ["ahead-repo", "behind-repo", "blocked-repo"])
        by_name = {item["name"]: item for item in payload["forks"]}
        self.assertEqual(by_name["ahead-repo"]["sync"]["state"], "ahead")
        self.assertEqual(by_name["ahead-repo"]["sync"]["ahead_by"], 2)
        self.assertEqual(by_name["behind-repo"]["sync"]["state"], "behind")
        self.assertEqual(by_name["blocked-repo"]["sync"]["state"], "blocked")
        self.assertEqual(payload["fork_count"], 3)
        self.assertEqual(len(payload["errors"]), 1)
        self.assertTrue(payload["generated_at"].endswith("Z"))


class RenderTest(unittest.TestCase):
    def setUp(self):
        self.data = {
            "generated_at": "2026-12-31T00:00:00Z",
            "errors": [],
            "forks": [
                {
                    "name": "ahead-repo",
                    "full_name": "mock/ahead-repo",
                    "html_url": "https://github.com/mock/ahead-repo",
                    "description": "llm agent tool",
                    "language": "Python",
                    "topics": [],
                    "pushed_at": "2026-12-01T00:00:00Z",
                    "upstream": fork_parent("ahead-repo"),
                    "sync": {"state": "ahead", "ahead_by": 2, "behind_by": 0},
                },
                {
                    "name": "old-repo",
                    "full_name": "mock/old-repo",
                    "html_url": "https://github.com/mock/old-repo",
                    "description": "game mod",
                    "language": "Java",
                    "topics": [],
                    "pushed_at": "2020-01-01T00:00:00Z",
                    "upstream": fork_parent("old-repo", archived=True),
                    "sync": {"state": "synced", "ahead_by": 0, "behind_by": 0},
                },
            ],
        }
        self.curation = {
            "groups": [
                {"id": "ai", "title": "AI 组", "desc": "desc"},
                {"id": "other", "title": "待归类", "desc": ""},
            ],
            "rules": [{"group": "ai", "keywords": ["llm"]}],
            "repos": {"ahead-repo": {"group": "ai", "note": "自己标的备注", "pinned": True}},
        }

    def test_group_and_status_helpers(self):
        fork = self.data["forks"][0]
        self.assertEqual(group_of(fork, self.curation), "ai")
        self.assertEqual(status_cell(fork), "✏️ 领先 2")
        archived = self.data["forks"][1]
        self.assertEqual(group_of(archived, self.curation), "other")
        self.assertEqual(status_cell(archived), "🗄️ 上游已归档")
        self.assertEqual(localize("2026-12-31T00:00:00Z"), "2026-12-31 08:00 (UTC+8)")

    def test_render_page_fills_placeholders(self):
        text = render_page(self.data, self.curation, TEMPLATE)
        self.assertIn("**2** 个 fork · **1** 个我改过", text)
        self.assertIn("数据快照：2026-12-31 08:00 (UTC+8)", text)
        self.assertIn("### AI 组", text)
        self.assertIn("自己标的备注", text)
        self.assertIn("📌 [ahead-repo](https://github.com/mock/ahead-repo)", text)
        self.assertIn("### ✏️ 有本地改动（1）", text)
        self.assertIn("### 🗄️ 上游已归档 / 已删（1）", text)
        self.assertNotIn("{{", text)

    def test_missing_placeholder_warns(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            render_page(self.data, self.curation, "# 没有占位符\n")
        self.assertIn("缺少占位符", err.getvalue())


def encode(text):
    return {"content": base64.b64encode(text.encode("utf-8")).decode("ascii")}


class PublishAndJobTest(unittest.TestCase):
    def build_client(self, template=None, curation=None, page="old page\n"):
        template = template if template is not None else TEMPLATE
        curation = curation if curation is not None else {"groups": [{"id": "other", "title": "待归类"}], "rules": [], "repos": {}}
        state = {"blob": 0}

        def post_value(path, payload):
            if path.endswith("/git/blobs"):
                state["blob"] += 1
                return {"sha": f"blob{state['blob']}"}
            if path.endswith("/git/trees"):
                return {"sha": "newtree"}
            if path.endswith("/git/commits"):
                return {"sha": "newcommit"}
            raise AssertionError(path)

        return FakeClient(
            [
                ("GET", "/repos/mock/my-cron/contents/docs/fork-radar.template.md", encode(template)),
                ("GET", "/repos/mock/my-cron/contents/docs/fork-radar.curation.json", encode(json.dumps(curation))),
                ("GET", "/repos/mock/my-cron/contents/docs/fork-radar.md", encode(page)),
                ("GET", "/users/mock/repos", [repo_entry("ahead-repo")]),
                (
                    "GET",
                    "/repos/mock/ahead-repo",
                    {"owner": {"login": "mock"}, "default_branch": "main", "parent": fork_parent("ahead-repo")},
                ),
                ("GET", "/repos/up/ahead-repo/compare/main...mock:main", {"status": "ahead", "ahead_by": 1, "behind_by": 0}),
                ("GET", "/repos/mock/my-cron/git/ref/heads/main", {"object": {"sha": "headsha"}}),
                ("GET", "/repos/mock/my-cron/git/commits/headsha", {"tree": {"sha": "basetree"}}),
                ("POST", "/repos/mock/my-cron/git/", post_value),
                ("PATCH", "/repos/mock/my-cron/git/refs/heads/main", {}),
            ]
        )

    def test_remote_read_text_missing_file_returns_none(self):
        client = FakeClient([("GET", "/repos/o/r/contents/gone.md", ApiError("p", 404, "Not Found"))])
        repo = RemoteRepo(client, "o/r")
        self.assertIsNone(repo.read_text("gone.md"))

    def test_refresh_commits_page(self):
        self.assertEqual(DEFAULT_TARGET, "my-cron")
        self.assertEqual(PAGE_PATH, "docs/fork-radar.md")
        client = self.build_client()
        with contextlib.redirect_stderr(io.StringIO()):
            result = refresh(client, "mock")
        self.assertEqual(result["sha"], "newcommit")
        self.assertEqual(result["repo"], "mock/my-cron")
        self.assertEqual(result["changed"], ["docs/fork-radar.md"])
        self.assertEqual(result["fork_count"], 1)

        ref_patches = [call for call in client.calls if call[0] == "PATCH"]
        self.assertEqual(len(ref_patches), 1)
        self.assertEqual(ref_patches[0][2], {"sha": "newcommit", "force": False})

        commits = [call for call in client.calls if call[1].endswith("/git/commits") and call[0] == "POST"]
        self.assertEqual(len(commits), 1)
        message = commits[0][2]["message"]
        self.assertEqual(message, COMMIT_MESSAGE)
        self.assertEqual(commits[0][2]["parents"], ["headsha"])

        trees = [call for call in client.calls if call[1].endswith("/git/trees") and call[0] == "POST"]
        paths = sorted(entry["path"] for entry in trees[0][2]["tree"])
        self.assertEqual(paths, ["docs/fork-radar.md"])

    def test_dry_run_does_not_write(self):
        client = self.build_client()
        with contextlib.redirect_stderr(io.StringIO()):
            result = refresh(client, "mock", dry_run=True)
        self.assertIsNone(result["sha"])
        writes = [call for call in client.calls if call[0] in ("POST", "PATCH")]
        self.assertEqual(writes, [])
        self.assertEqual(result["changed"], ["docs/fork-radar.md"])

    def test_missing_template_fails(self):
        client = FakeClient([("GET", "/repos/mock/my-cron/contents/docs/fork-radar.template.md", ApiError("p", 404, "Not Found"))])
        with self.assertRaises(RuntimeError):
            refresh(client, "mock")


class TokenTest(unittest.TestCase):
    def test_env_precedence_and_token_file(self):
        with mock.patch.dict("os.environ", {"FORK_RADAR_TOKEN": "legacy", "GITHUB_TOKEN": "from-github", "GH_TOKEN": "gh"}, clear=False):
            self.assertEqual(read_token(), "from-github")
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "", "GH_TOKEN": ""}, clear=False):
            result = read_token(env_names=("MISSING_ENV",), token_file=str(REPO_ROOT / "tasks.json"))
            self.assertTrue(result.startswith("{"))
            with self.assertRaises(SystemExit):
                read_token(env_names=("MISSING_ENV",))


if __name__ == "__main__":
    unittest.main()
