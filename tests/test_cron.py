"""cron 包的单元测试（不联网）。"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cron.__main__ import main
from cron.manifest import validate_cron, validate_manifest
from cron.sync import GENERATED_HEADER, sync

REPO_ROOT = Path(__file__).resolve().parent.parent


def make_repo():
    holder = tempfile.TemporaryDirectory()
    root = Path(holder.name)
    shutil.copytree(
        REPO_ROOT / "tasks",
        root / "tasks",
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    shutil.copy(REPO_ROOT / "tasks.json", root / "tasks.json")
    (root / "tasks.json").write_text(
        json.dumps(
            {
                "tasks": [
                    {"id": "hello", "name": "hello", "cron": "0 2 * * *", "enabled": True}
                ]
            }
        ),
        encoding="utf-8",
    )
    return holder, root


def quiet_call(argv: list[str]) -> int:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        return main(argv)


class CronSyntaxTest(unittest.TestCase):
    def test_accepts_standard_expressions(self):
        for expr in ["0 2 * * *", "*/15 * * * *", "0 0 1,15 * *", "5 4 * * 1-5", "30 8 * * 0"]:
            self.assertEqual(validate_cron(expr), [], expr)

    def test_rejects_bad_field_count(self):
        self.assertTrue(validate_cron("0 2 * *"))
        self.assertTrue(validate_cron("0 2 * * * *"))

    def test_rejects_out_of_range_and_garbage(self):
        for expr in [
            "60 2 * * *",
            "0 24 * * *",
            "0 2 0 * *",
            "0 2 * 13 *",
            "0 2 * * 8",
            "0 2 * * MON",
            "0 2 * * */0",
        ]:
            self.assertTrue(validate_cron(expr), expr)

    def test_rejects_non_string(self):
        self.assertTrue(validate_cron(None))
        self.assertTrue(validate_cron(42))


class ManifestTest(unittest.TestCase):
    def test_repo_manifest_is_valid(self):
        tasks, problems = validate_manifest(REPO_ROOT)
        self.assertEqual(problems, [])
        self.assertIn("hello", [task.id for task in tasks])

    def test_reports_duplicate_id_missing_script_and_bad_cron(self):
        holder, root = make_repo()
        try:
            (root / "tasks.json").write_text(
                json.dumps(
                    {
                        "tasks": [
                            {"id": "hello", "name": "a", "cron": "0 2 * * *"},
                            {"id": "hello", "name": "b", "cron": "0 2 * * *"},
                            {"id": "ghost", "name": "c", "cron": "99 2 * * *"},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            _, problems = validate_manifest(root)
            text = "\n".join(problems)
            self.assertIn("重复", text)
            self.assertIn("tasks/ghost.py", text)
            self.assertIn("越界", text)
        finally:
            holder.cleanup()

    def test_missing_manifest_is_reported(self):
        holder, root = make_repo()
        try:
            (root / "tasks.json").unlink()
            tasks, problems = validate_manifest(root)
            self.assertEqual(tasks, [])
            self.assertTrue(any("找不到" in problem for problem in problems), problems)
        finally:
            holder.cleanup()

    def test_secrets_field_validated(self):
        holder, root = make_repo()
        try:
            cases = [
                {"secrets": "FORK_RADAR_TOKEN"},
                {"secrets": ["bad-name"]},
                {"secrets": ["OK_TOKEN", "OK_TOKEN"]},
            ]
            for extra in cases:
                task = {"id": "hello", "name": "hello", "cron": "0 2 * * *", **extra}
                (root / "tasks.json").write_text(json.dumps({"tasks": [task]}), encoding="utf-8")
                tasks, problems = validate_manifest(root)
                self.assertTrue(any("secrets" in problem for problem in problems), (extra, problems))
            task = {"id": "hello", "name": "hello", "cron": "0 2 * * *", "secrets": ["FORK_RADAR_TOKEN"]}
            (root / "tasks.json").write_text(json.dumps({"tasks": [task]}), encoding="utf-8")
            tasks, problems = validate_manifest(root)
            self.assertEqual(problems, [])
            self.assertEqual(tasks[0].secrets, ("FORK_RADAR_TOKEN",))
        finally:
            holder.cleanup()


class SyncTest(unittest.TestCase):
    def test_sync_creates_workflow_then_check_passes(self):
        holder, root = make_repo()
        try:
            dry = sync(root, check=True)
            self.assertEqual(dry, ["已新建 .github/workflows/task-hello.yml"])
            target = root / ".github/workflows/task-hello.yml"
            self.assertFalse(target.exists())

            self.assertEqual(sync(root), ["已新建 .github/workflows/task-hello.yml"])
            content = target.read_text(encoding="utf-8")
            self.assertTrue(content.startswith(GENERATED_HEADER))
            tasks, _ = validate_manifest(root)
            hello = next(task for task in tasks if task.id == "hello")
            self.assertIn(f'cron: "{hello.cron}"', content)
            self.assertIn("run: python -m cron run hello", content)
            self.assertEqual(sync(root, check=True), [])
        finally:
            holder.cleanup()

    def test_disabled_task_drops_schedule(self):
        holder, root = make_repo()
        try:
            manifest = (root / "tasks.json").read_text(encoding="utf-8")
            (root / "tasks.json").write_text(
                manifest.replace('"enabled": true', '"enabled": false'), encoding="utf-8"
            )
            sync(root)
            content = (root / ".github/workflows/task-hello.yml").read_text(encoding="utf-8")
            self.assertNotIn("schedule:", content)
            self.assertIn("workflow_dispatch:", content)
        finally:
            holder.cleanup()

    def test_sync_prunes_stale_generated_workflow_only(self):
        holder, root = make_repo()
        try:
            sync(root)
            workflows = root / ".github/workflows"
            stale = workflows / "task-old.yml"
            stale.write_text(GENERATED_HEADER + "\nname: old\n", encoding="utf-8")
            hand_written = workflows / "hand-written.yml"
            hand_written.write_text("name: hand\n", encoding="utf-8")

            changes = sync(root)
            self.assertIn("已删除 .github/workflows/task-old.yml（不在 tasks.json 里）", changes)
            self.assertFalse(stale.exists())
            self.assertTrue(hand_written.exists())
        finally:
            holder.cleanup()

    def test_check_flags_stale_workflow(self):
        holder, root = make_repo()
        try:
            sync(root)
            target = root / ".github/workflows/task-hello.yml"
            target.write_text(target.read_text(encoding="utf-8") + "# 手改过\n", encoding="utf-8")
            self.assertTrue(sync(root, check=True))
            self.assertIn("已更新 .github/workflows/task-hello.yml", sync(root, check=True))
        finally:
            holder.cleanup()

    def test_sync_injects_declared_secrets(self):
        holder, root = make_repo()
        try:
            task = {
                "id": "hello",
                "name": "hello",
                "cron": "0 2 * * *",
                "secrets": ["FORK_RADAR_TOKEN", "OTHER_TOKEN"],
            }
            (root / "tasks.json").write_text(json.dumps({"tasks": [task]}), encoding="utf-8")
            sync(root)
            content = (root / ".github/workflows/task-hello.yml").read_text(encoding="utf-8")
            self.assertIn("GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}", content)
            self.assertIn("FORK_RADAR_TOKEN: ${{ secrets.FORK_RADAR_TOKEN }}", content)
            self.assertIn("OTHER_TOKEN: ${{ secrets.OTHER_TOKEN }}", content)
        finally:
            holder.cleanup()


class RunTest(unittest.TestCase):
    def test_validate_and_list_ok(self):
        self.assertEqual(quiet_call(["--root", str(REPO_ROOT), "validate"]), 0)
        self.assertEqual(quiet_call(["--root", str(REPO_ROOT), "list"]), 0)

    def test_run_hello_succeeds(self):
        self.assertEqual(quiet_call(["--root", str(REPO_ROOT), "run", "hello"]), 0)

    def test_unknown_task_fails(self):
        self.assertEqual(quiet_call(["--root", str(REPO_ROOT), "run", "nope"]), 1)

    def test_failing_task_returns_nonzero(self):
        holder, root = make_repo()
        try:
            (root / "tasks/fail.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
            manifest = json.loads((root / "tasks.json").read_text(encoding="utf-8"))
            manifest["tasks"].append({"id": "fail", "name": "必败任务", "cron": "0 2 * * *"})
            (root / "tasks.json").write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(quiet_call(["--root", str(root), "run", "fail"]), 1)
        finally:
            holder.cleanup()


if __name__ == "__main__":
    unittest.main()
