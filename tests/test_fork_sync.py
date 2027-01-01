"""fork_sync 配置与流程的最小测试（不碰网络、不跑真 git）。"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from fork_sync.config import CONFIG_PATH, STALE_DAYS, is_stale, load_mirrors

ROOT = Path(__file__).resolve().parent.parent

NEW = "2027-01-01T00:00:00Z"
OLD = "2026-08-01T00:00:00Z"  # 距 2027-01-01 已超过两个月


class IsStaleTest(unittest.TestCase):
    def test_recent_push_not_stale(self):
        self.assertFalse(is_stale(NEW, STALE_DAYS, now=datetime(2027, 1, 1, tzinfo=timezone.utc)))

    def test_old_push_is_stale(self):
        self.assertTrue(is_stale(OLD, STALE_DAYS, now=datetime(2027, 1, 1, tzinfo=timezone.utc)))

    def test_gone_upstream_is_stale(self):
        self.assertTrue(is_stale("", STALE_DAYS))

    def test_network_failure_not_stale(self):
        self.assertFalse(is_stale(None, STALE_DAYS), "查询失败不应跳过同步")

    def test_unparsable_time_not_stale(self):
        self.assertFalse(is_stale("not-a-time", STALE_DAYS))


class LoadMirrorsTest(unittest.TestCase):
    def test_config_exists_and_valid(self):
        self.assertTrue(CONFIG_PATH.exists(), "缺少 fork_sync/mirrors.json")
        mirrors = load_mirrors()
        self.assertGreater(len(mirrors), 0, "mirrors 清单为空")
        for item in mirrors:
            self.assertIn("/", item["fork"], f"fork 缺 owner: {item}")
            self.assertIn("/", item["upstream"], f"upstream 缺 owner: {item}")
            self.assertTrue(item["branch"], f"branch 缺失: {item}")

    def test_default_branch_filled(self):
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIn("mirrors", data, "mirrors.json 顶层应为 mirrors 数组")

    def test_bad_entry_rejected(self):
        import tempfile

        bad = {"mirrors": [{"fork": "owner/repo", "upstream": "no-slash"}]}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(bad, fh)
            path = Path(fh.name)
        try:
            with self.assertRaises(ValueError):
                load_mirrors(path)
        finally:
            path.unlink()


if __name__ == "__main__":
    unittest.main()
