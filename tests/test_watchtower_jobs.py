"""watchtower 单元测试（二）：引擎、状态与钉钉通知。不联网。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from watchtower import engine, notify, state

PAGE_SPEC = {
    "id": "apisou-gongyi",
    "name": "API搜 · 公益站点",
    "type": "html",
    "url": "https://apisou.com/?type=%E5%85%AC%E7%9B%8A&sort=new",
    "selector": "section.board",
}
PAGE_URL = PAGE_SPEC["url"]
WEBHOOK = "https://oapi.dingtalk.com/robot/send?access_token=abc"
UPDATE = {
    "id": "apisou-gongyi",
    "name": "API搜 · 公益站点",
    "title": "【监控更新】API搜 · 公益站点 有变化",
    "body": "### 【监控更新】API搜 · 公益站点 有变化\n\n新增条目",
    "url": PAGE_URL,
}


def make_page(entries: list[str], total: int = 1) -> str:
    rows = "".join(f'<article class="station-row"><a href="/site/{e}">{e}</a></article>' for e in entries)
    return (
        "<html><body>"
        f"<header>收录 {total} 个站点 · 最后更新 2026-12-23</header>"
        f'<section class="board"><div class="board-head">站点 STATION</div>{rows}</section>'
        "<footer>页脚</footer></body></html>"
    )


def page_fetcher(entries: list[str]):
    def fetcher(url, headers=None, **kwargs):
        return make_page(entries).encode("utf-8"), {}

    return fetcher


class TestEngineAndState(unittest.TestCase):
    def test_run_lifecycle(self):
        state_data = {"version": 1, "targets": {}}
        now1 = datetime(2024, 1, 1, tzinfo=timezone.utc)
        result1 = engine.run([PAGE_SPEC], state_data, page_fetcher(["a"]), now1, log=lambda m: None)
        self.assertEqual(result1.targets[0].status, "new")
        self.assertEqual(result1.updates, [])
        self.assertIn("apisou-gongyi", state_data["targets"])
        self.assertIsNone(state_data["targets"]["apisou-gongyi"]["last_changed"])

        now2 = datetime(2024, 1, 2, 2, tzinfo=timezone.utc)
        result2 = engine.run(
            [PAGE_SPEC], state_data, page_fetcher(["a", "b"]), now2, log=lambda m: None
        )
        self.assertEqual(result2.targets[0].status, "changed")
        self.assertEqual(len(result2.updates), 1)
        self.assertEqual(result2.updates[0]["title"], "【监控更新】API搜 · 公益站点 有变化")
        self.assertEqual(state_data["targets"]["apisou-gongyi"]["last_changed"], now2.isoformat())

        result3 = engine.run(
            [PAGE_SPEC], state_data, page_fetcher(["a", "b"]), now2, log=lambda m: None
        )
        self.assertEqual(result3.targets[0].status, "ok")
        self.assertEqual(result3.updates, [])

    def test_error_keeps_previous_state(self):
        state_data = {
            "version": 1,
            "targets": {"apisou-gongyi": {"fingerprint": "f", "snapshot": "old", "last_changed": None}},
        }

        def broken(url, headers=None, **kwargs):
            raise OSError("boom")

        result = engine.run([PAGE_SPEC], state_data, broken, log=lambda m: None)
        self.assertEqual(result.targets[0].status, "error")
        self.assertIn("boom", result.targets[0].error)
        self.assertEqual(state_data["targets"]["apisou-gongyi"]["fingerprint"], "f")

    def test_disabled_skipped(self):
        spec = dict(PAGE_SPEC, enabled=False)
        result = engine.run([spec], {"version": 1, "targets": {}}, log=lambda m: None)
        self.assertEqual(result.targets, [])

    def test_state_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "watchtower.json"
            self.assertEqual(state.load_state(path), {"version": 1, "targets": {}})
            state.save_state(path, {"version": 1, "targets": {"a": {"fingerprint": "x"}}})
            self.assertEqual(state.load_state(path)["targets"]["a"]["fingerprint"], "x")
            path.write_text("{broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                state.load_state(path)


class TestDingTalk(unittest.TestCase):
    def test_payload_contains_keyword(self):
        payload = notify.build_payload(UPDATE)
        self.assertEqual(payload["msgtype"], "markdown")
        self.assertIn("监控更新", payload["markdown"]["title"])
        self.assertIn("监控更新", payload["markdown"]["text"])
        bare = notify.build_payload({"name": "X", "title": "有变化", "body": "正文"})
        self.assertIn("监控更新", bare["markdown"]["title"])
        self.assertIn("监控更新", bare["markdown"]["text"])

    def test_signed_url(self):
        url = notify.signed_url(WEBHOOK, "SECxyz", timestamp_ms=1700000000000)
        query = parse_qs(urlparse(url).query)
        self.assertEqual(query["access_token"], ["abc"])
        self.assertEqual(query["timestamp"], ["1700000000000"])
        digest = hmac.new(b"SECxyz", b"1700000000000\nSECxyz", hashlib.sha256).digest()
        self.assertEqual(query["sign"], [base64.b64encode(digest).decode()])

    def test_send_update_ok_and_with_secret(self):
        captured = {}

        def fake_fetch(url, headers=None, **kwargs):
            captured["url"] = url
            captured["body"] = json.loads(kwargs["data"].decode("utf-8"))
            return json.dumps({"errcode": 0, "errmsg": "ok"}).encode(), {}

        notify.send_update(UPDATE, {"DINGTALK_WEBHOOK": WEBHOOK}, fetcher=fake_fetch)
        self.assertEqual(captured["url"], WEBHOOK)
        self.assertEqual(captured["body"]["msgtype"], "markdown")
        self.assertIn("监控更新", captured["body"]["markdown"]["text"])

        notify.send_update(
            UPDATE, {"DINGTALK_WEBHOOK": WEBHOOK, "DINGTALK_SECRET": "SECxyz"}, fetcher=fake_fetch
        )
        query = parse_qs(urlparse(captured["url"]).query)
        self.assertIn("timestamp", query)
        self.assertIn("sign", query)

    def test_send_update_error_and_missing_webhook(self):
        def fake_fetch(url, headers=None, **kwargs):
            return json.dumps({"errcode": 310000, "errmsg": "keywords not in content"}).encode(), {}

        with self.assertRaises(RuntimeError) as ctx:
            notify.send_update(UPDATE, {"DINGTALK_WEBHOOK": WEBHOOK}, fetcher=fake_fetch)
        self.assertIn("keywords not in content", str(ctx.exception))
        with self.assertRaises(RuntimeError):
            notify.send_update(UPDATE, {}, fetcher=lambda *a, **k: (b"{}", {}))
        self.assertFalse(notify.configured({}))
        self.assertTrue(notify.configured({"DINGTALK_WEBHOOK": WEBHOOK}))


if __name__ == "__main__":
    unittest.main()
