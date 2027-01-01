"""watchtower 单元测试（一）：HTML 选择器、checkers 与配置校验。不联网。"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from watchtower import config
from watchtower.checkers import (
    CheckError,
    check_target,
    normalize_text,
    truncate,
    unified_diff_text,
)
from watchtower.dom import SelectorError, parse, select_one, text_of


def fake_fetcher(responses: dict):
    """responses: url -> (body, headers) 或 callable(url, headers)。"""

    def fetcher(url, headers=None, **kwargs):
        value = responses[url]
        if callable(value):
            return value(url, headers)
        body, resp_headers = value
        if isinstance(body, str):
            body = body.encode("utf-8")
        return body, resp_headers

    return fetcher


PAGE_SPEC = {
    "id": "apisou-gongyi",
    "name": "API搜 · 公益站点",
    "type": "html",
    "url": "https://apisou.com/?type=%E5%85%AC%E7%9B%8A&sort=new",
    "selector": "section.board",
}
PAGE_URL = PAGE_SPEC["url"]


def make_page(entries: list[str], total: int = 1) -> str:
    rows = "".join(f'<article class="station-row"><a href="/site/{e}">{e}</a></article>' for e in entries)
    return (
        "<html><body>"
        f"<header>收录 {total} 个站点 · 最后更新 2026-12-23</header>"
        f'<section class="board"><div class="board-head">站点 STATION</div>{rows}</section>'
        "<footer>页脚</footer></body></html>"
    )


class TestDom(unittest.TestCase):
    def test_selector_forms(self):
        html = (
            '<html><body><div id="main" class="wrap">'
            '<section class="board list"><p>a</p><p class="x">b</p></section>'
            '<ul><li>1</li><li>2</li></ul></div></body></html>'
        )
        root = parse(html)
        self.assertEqual(text_of(select_one(root, "section.board")), "a\nb")
        self.assertEqual(text_of(select_one(root, "#main")), "a\nb\n1\n2")
        self.assertEqual(text_of(select_one(root, "p.x")), "b")
        self.assertEqual(text_of(select_one(root, "div section p")), "a")
        self.assertEqual(text_of(select_one(root, "div > section > p.x")), "b")
        self.assertEqual(text_of(select_one(root, "ul li")), "1")
        self.assertEqual(text_of(select_one(root, "footer, ul")), "1\n2")
        self.assertIsNone(select_one(root, "section.nope"))
        self.assertIsNone(select_one(root, "div > p"))

    def test_entities_void_tags_and_skipped_tags(self):
        html = (
            "<html><body><section class='board'>A &amp; B<br>C"
            '<img src="x"><script>var s="<p>no</p>";</script>'
            "<style>.x{}</style><noscript>n</noscript><template>t</template>D</section></body></html>"
        )
        root = parse(html)
        node = select_one(root, "section.board")
        self.assertEqual(text_of(node), "A & B\nC\nD")
        self.assertIsNone(select_one(root, "script"))

    def test_bad_selector_raises(self):
        root = parse("<div></div>")
        for bad in ("", "div >", "> div", "div[", "a..b", "#"):
            with self.assertRaises(SelectorError):
                select_one(root, bad)

    def test_unsupported_selector_becomes_check_error(self):
        spec = dict(PAGE_SPEC, selector="section.board[data-x]")
        with self.assertRaises(CheckError):
            check_target(spec, None, fake_fetcher({PAGE_URL: (make_page(["a"]), {})}))


class TestCheckers(unittest.TestCase):
    def test_normalize_text(self):
        self.assertEqual(normalize_text("  a   b \n\n   c\r\n  "), "a b\nc")
        self.assertEqual(
            normalize_text("value: 1 ts: 12:00", [r"ts: \d+:\d+"]), "value: 1"
        )

    def test_truncate(self):
        self.assertEqual(truncate("abc", 10), "abc")
        self.assertEqual(truncate("abcdef", 4), "abc…")

    def test_unified_diff(self):
        diff = unified_diff_text("a\nb", "a\nc")
        self.assertIn("+c", diff)
        self.assertIn("-b", diff)
        self.assertIn("（内容有变化", unified_diff_text("x", "x"))

    def test_html_selector_baseline_same_and_change(self):
        fetcher = fake_fetcher({PAGE_URL: (make_page(["site-a", "site-b"]), {})})
        first = check_target(PAGE_SPEC, None, fetcher)
        self.assertTrue(first.baseline)
        self.assertFalse(first.changed)
        self.assertEqual(first.snapshot, "站点 STATION\nsite-a\nsite-b")

        same = check_target(
            PAGE_SPEC,
            {"fingerprint": first.fingerprint, "snapshot": first.snapshot},
            fake_fetcher({PAGE_URL: (make_page(["site-a", "site-b"]), {})}),
        )
        self.assertFalse(same.changed)

        # 页面顶部统计、页脚变化不影响结果（不在 selector 内）
        noisy = check_target(
            PAGE_SPEC,
            {"fingerprint": first.fingerprint, "snapshot": first.snapshot},
            fake_fetcher({PAGE_URL: (make_page(["site-a", "site-b"], total=99), {})}),
        )
        self.assertFalse(noisy.changed)

        changed_page = make_page(["site-a", "site-b", "site-c"])
        changed = check_target(
            PAGE_SPEC,
            {"fingerprint": first.fingerprint, "snapshot": first.snapshot},
            fake_fetcher({PAGE_URL: (changed_page, {})}),
        )
        self.assertTrue(changed.changed)
        self.assertEqual(changed.notify_title, "【监控更新】API搜 · 公益站点 有变化")
        self.assertIn("+site-c", changed.notify_body)
        self.assertIn("【监控更新】", changed.notify_body)

    def test_html_selector_missing(self):
        spec = dict(PAGE_SPEC, selector="section.nope")
        fetcher = fake_fetcher({PAGE_URL: (make_page(["a"]), {})})
        with self.assertRaises(CheckError):
            check_target(spec, None, fetcher)

    def test_no_selector_uses_body(self):
        spec = dict(PAGE_SPEC)
        spec.pop("selector")
        html = "<html><body><header>头</header><main>正文</main><footer>脚</footer></body></html>"
        first = check_target(spec, None, fake_fetcher({PAGE_URL: (html, {})}))
        self.assertEqual(first.snapshot, "头\n正文\n脚")

    def test_script_and_style_ignored(self):
        html = (
            '<html><body><section class="board">hi<script>var t=Date.now();</script>'
            "<style>.x{}</style></section></body></html>"
        )
        spec = dict(PAGE_SPEC)
        first = check_target(spec, None, fake_fetcher({PAGE_URL: (html, {})}))
        self.assertEqual(first.snapshot, "hi")

    def test_headers_env_resolution(self):
        spec = dict(PAGE_SPEC, headers={"X-Test": "${TEST_TOKEN_XYZ}"})
        seen = {}

        def capturer(url, headers=None, **kwargs):
            seen.update(headers or {})
            return make_page(["a"]).encode(), {}

        os.environ["TEST_TOKEN_XYZ"] = "secret-value"
        try:
            check_target(spec, None, capturer)
        finally:
            del os.environ["TEST_TOKEN_XYZ"]
        self.assertEqual(seen["X-Test"], "secret-value")

        with self.assertRaises(CheckError):
            check_target(spec, None, lambda url, headers=None, **k: (b"", {}))


class TestConfig(unittest.TestCase):
    def _write(self, payload):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "targets.json"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return path

    def test_valid(self):
        path = self._write(
            {
                "targets": [
                    {"id": "a", "type": "html", "url": "https://example.com", "name": "A"},
                    {"id": "b", "url": "https://example.com/b", "enabled": False},
                ]
            }
        )
        targets = config.load_targets(path)
        self.assertEqual([t["id"] for t in targets], ["a", "b"])
        self.assertEqual(targets[1]["name"], "b")
        self.assertTrue(targets[0]["enabled"])
        self.assertFalse(targets[1]["enabled"])

    def test_errors(self):
        with self.assertRaises(config.ConfigError):
            config.load_targets(
                self._write(
                    {
                        "targets": [
                            {"id": "a", "url": "https://example.com"},
                            {"id": "a", "url": "https://example.com/2"},
                        ]
                    }
                )
            )
        with self.assertRaises(config.ConfigError):
            config.load_targets(self._write({"targets": [{"id": "a", "url": "ftp://example.com"}]}))
        with self.assertRaises(config.ConfigError):
            config.load_targets(self._write({"targets": [{"id": "a", "url": "https://example.com", "type": "rss"}]}))
        with self.assertRaises(config.ConfigError):
            config.load_targets(self._write({"targets": "nope"}))
        with self.assertRaises(config.ConfigError):
            config.load_targets(
                self._write(
                    {"targets": [{"id": "a", "url": "https://example.com", "ignore_patterns": ["(("]}]}
                )
            )

    def test_repo_targets_json_is_valid(self):
        repo = Path(__file__).resolve().parent.parent
        targets = config.load_targets(repo / "watchtower" / "targets.json")
        self.assertEqual(len(targets), 2)
        by_id = {t["id"]: t for t in targets}
        self.assertEqual(by_id["apisou-gongyi"]["selector"], "section.board")
        self.assertEqual(by_id["loeotaa-deals"]["selector"], "section#deals")
        self.assertEqual(by_id["loeotaa-deals"]["url"], "https://loeotaa.cv/#deals")


if __name__ == "__main__":
    unittest.main()
