"""notify.yml 监听 workflow 的结构自检（纯文本断言，不引 YAML 解析器）。"""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows" / "notify.yml"


class NotifyWorkflowTest(unittest.TestCase):
    def setUp(self):
        if not WF.is_file():
            self.fail(f"缺少监听 workflow: {WF}")
        self.text = WF.read_text(encoding="utf-8")

    def test_listen_on_workflow_run_completed(self):
        self.assertIn("workflow_run", self.text)
        self.assertIn("types: [completed]", self.text)

    def test_workflow_run_references_workflows(self):
        """GitHub 校验器要求 workflow_run 必须带 workflows 过滤器，
        缺了整份文件被判 invalid（报错 "`on.workflow_run` does not reference
        any workflows"），事件永不触发——用 "*" 通配全部任务 workflow。"""
        self.assertIn('workflows: ["*"]', self.text)

    def test_uses_yehuoshun_notify_v1(self):
        self.assertIn("uses: yehuoshun/yehuoshun-notify@v1", self.text)

    def test_webhook_from_secret(self):
        self.assertIn("${{ secrets.DINGTALK_WEBHOOK }}", self.text)
        self.assertIn("secret: ${{ secrets.DINGTALK_SECRET }}", self.text)

    def test_self_loop_guard(self):
        """notify 自身完成也会发 workflow_run 事件，必须有按路径排除的防环条件。"""
        self.assertIn("github.event.workflow_run.path != '.github/workflows/notify.yml'", self.text)

    def test_not_a_generated_task_workflow(self):
        self.assertFalse(WF.name.startswith("task-"))


if __name__ == "__main__":
    unittest.main()
