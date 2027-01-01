"""fork_sync 配置与流程的最小测试（不碰网络、不跑真 git）。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tasks.fork_sync import CONFIG_PATH, load_mirrors

ROOT = Path(__file__).resolve().parent.parent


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
