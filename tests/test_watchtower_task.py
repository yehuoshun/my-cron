"""watchtower 单元测试（三）：状态提交回仓库与任务流程。不联网。"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from watchtower import job, publish, state

PAGE_SPEC = {
    "id": "apisou-gongyi",
    "name": "API搜 · 公益站点",
    "type": "html",
    "url": "https://apisou.com/?type=%E5%85%AC%E7%9B%8A&sort=new",
    "selector": "section.board",
}
WEBHOOK = "https://oapi.dingtalk.com/robot/send?access_token=abc"


def make_page(entries: list[str], total: int = 1) -> str:
    rows = "".join(f'<article class="station-row"><a href="/site/{e}">{e}</a></article>' for e in entries)
    return (
        "<html><body>"
        f"<header>收录 {total} 个站点 · 最后更新 2026-12-23</header>"
        f'<section class="board"><div class="board-head">站点 STATION</div>{rows}</section>'
        "<footer>页脚</footer></body></html>"
    )


def page_fetcher(entries: list[str], dingtalk=None):
    """页面 URL 返回给定内容；钉钉 webhook 走 dingtalk（返回响应 dict 或抛异常）。"""

    def fetcher(url, headers=None, **kwargs):
        if url.startswith("https://oapi.dingtalk.com"):
            if isinstance(dingtalk, Exception):
                raise dingtalk
            body = json.dumps(dingtalk or {"errcode": 0, "errmsg": "ok"}).encode()
            return body, {}
        return make_page(entries).encode("utf-8"), {}

    return fetcher


class FakeGitHub:
    """按路径模拟 GitHub Git Data API，记录全部调用。"""

    def __init__(self, fail_patch: bool = False) -> None:
        self.calls: list[tuple[str, str, object]] = []
        self.fail_patch = fail_patch

    def _call(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        if method == "GET" and "/git/ref/heads/" in path:
            return {"object": {"sha": "head1"}}
        if method == "GET" and "/git/commits/" in path:
            return {"tree": {"sha": "tree0"}}
        if method == "POST" and path.endswith("/git/blobs"):
            return {"sha": "blob1"}
        if method == "POST" and path.endswith("/git/trees"):
            return {"sha": "tree1"}
        if method == "POST" and path.endswith("/git/commits"):
            return {"sha": "commit1"}
        if method == "PATCH" and "/git/refs/heads/" in path:
            if self.fail_patch:
                raise publish.PublishError("PATCH -> HTTP 403: forbidden", 403)
            return {"object": {"sha": payload["sha"]}}
        raise AssertionError(f"unexpected API call: {method} {path}")

    def get(self, path):
        return self._call("GET", path)

    def post(self, path, payload):
        return self._call("POST", path, payload)

    def patch(self, path, payload):
        return self._call("PATCH", path, payload)


class TestPublish(unittest.TestCase):
    def test_commit_sequence(self):
        client = FakeGitHub()
        sha = publish.StateRepo(client, "mock/repo").commit({"state/watchtower.json": "{}\n"}, "msg")
        self.assertEqual(sha, "commit1")
        self.assertEqual([c[0] for c in client.calls], ["GET", "GET", "POST", "POST", "POST", "PATCH"])
        tree_call = [c for c in client.calls if c[1].endswith("/git/trees")][0]
        self.assertEqual(tree_call[2]["base_tree"], "tree0")
        self.assertEqual(tree_call[2]["tree"][0]["path"], "state/watchtower.json")
        self.assertEqual(client.calls[-1][2], {"sha": "commit1", "force": False})

    def test_commit_retries_once_on_conflict(self):
        class Flaky(FakeGitHub):
            def __init__(self):
                super().__init__()
                self.patch_calls = 0

            def patch(self, path, payload):
                self.patch_calls += 1
                if self.patch_calls == 1:
                    raise publish.PublishError("PATCH -> HTTP 422: not a fast forward", 422)
                return super().patch(path, payload)

        client = Flaky()
        sha = publish.StateRepo(client, "mock/repo").commit({"a": "b"}, "msg")
        self.assertEqual(sha, "commit1")
        self.assertEqual(client.patch_calls, 2)

    def test_commit_does_not_retry_forbidden(self):
        client = FakeGitHub(fail_patch=True)
        with self.assertRaises(publish.PublishError) as ctx:
            publish.StateRepo(client, "mock/repo").commit({"a": "b"}, "msg")
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual([c[0] for c in client.calls].count("PATCH"), 1)


class TestJob(unittest.TestCase):
    def _paths(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        targets = root / "targets.json"
        targets.write_text(json.dumps({"targets": [PAGE_SPEC]}, ensure_ascii=False), encoding="utf-8")
        return targets, root / "state" / "watchtower.json"

    def _run(self, targets, state_path, **kwargs):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = job.run_job(targets, state_path, **kwargs)
        return code, out.getvalue(), err.getvalue()

    def test_baseline_writes_state_and_commits(self):
        targets, state_path = self._paths()
        github = FakeGitHub()
        code, out, _ = self._run(
            targets, state_path, fetcher=page_fetcher(["a"]), repo="mock/repo", github=github
        )
        self.assertEqual(code, 0)
        self.assertTrue(state_path.exists())
        self.assertIn("状态已提交 commit1 到 mock/repo@main: state/watchtower.json", out)
        blob = [c for c in github.calls if c[1].endswith("/git/blobs")][0]
        self.assertEqual(blob[2]["content"], state_path.read_text(encoding="utf-8"))
        commit = [c for c in github.calls if c[1].endswith("/git/commits")][0]
        self.assertEqual(commit[2]["message"], job.COMMIT_MESSAGE)

    def test_dry_run_does_not_write_or_notify(self):
        targets, state_path = self._paths()
        github = FakeGitHub()
        code, out, _ = self._run(
            targets, state_path, dry_run=True, fetcher=page_fetcher(["a"]), repo="mock/repo", github=github
        )
        self.assertEqual(code, 0)
        self.assertFalse(state_path.exists())
        self.assertEqual(github.calls, [])
        self.assertIn("干跑", out)

    def test_changed_without_webhook_fails_and_keeps_state(self):
        targets, state_path = self._paths()
        code, out, _ = self._run(targets, state_path, fetcher=page_fetcher(["a"]), env={})
        self.assertEqual(code, 0)
        self.assertIn("不提交回仓库", out)
        before = state_path.read_text(encoding="utf-8")
        code, _, err = self._run(targets, state_path, fetcher=page_fetcher(["a", "b"]), env={})
        self.assertEqual(code, 1)
        self.assertIn("未配置 DINGTALK_WEBHOOK", err)
        self.assertEqual(state_path.read_text(encoding="utf-8"), before)

    def test_changed_notifies_then_saves_and_commits(self):
        targets, state_path = self._paths()
        self._run(targets, state_path, fetcher=page_fetcher(["a"]), env={})
        github = FakeGitHub()
        code, out, _ = self._run(
            targets,
            state_path,
            fetcher=page_fetcher(["a", "b"]),
            env={"DINGTALK_WEBHOOK": WEBHOOK},
            repo="mock/repo",
            github=github,
        )
        self.assertEqual(code, 0)
        self.assertIn("钉钉发送成功", out)
        saved = state.load_state(state_path)
        self.assertIsNotNone(saved["targets"]["apisou-gongyi"]["last_changed"])
        self.assertEqual([c[0] for c in github.calls].count("PATCH"), 1)

    def test_notify_failure_keeps_state(self):
        targets, state_path = self._paths()
        self._run(targets, state_path, fetcher=page_fetcher(["a"]), env={})
        before = state_path.read_text(encoding="utf-8")
        code, _, err = self._run(
            targets,
            state_path,
            fetcher=page_fetcher(["a", "b"], dingtalk={"errcode": 310000, "errmsg": "bad"}),
            env={"DINGTALK_WEBHOOK": WEBHOOK},
        )
        self.assertEqual(code, 1)
        self.assertIn("通知失败", err)
        self.assertEqual(state_path.read_text(encoding="utf-8"), before)

    def test_publish_failure_returns_nonzero(self):
        targets, state_path = self._paths()
        github = FakeGitHub(fail_patch=True)
        code, _, err = self._run(
            targets, state_path, fetcher=page_fetcher(["a"]), repo="mock/repo", github=github
        )
        self.assertEqual(code, 1)
        self.assertIn("状态提交回仓库失败", err)
        self.assertTrue(state_path.exists())


if __name__ == "__main__":
    unittest.main()
