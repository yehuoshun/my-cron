# watchtower（已并入 my-cron）

> 记录这次并入，**防止后面再把 watchtower 当新项目重复添加**。
> 原项目 `code/watchtower` 仍保留，但不再作为定时任务运行；定时检查已由本仓库的 `watchtower` 任务接管。

- 并入日期：2027-01-01
- 来源：`code/watchtower`（GitHub `yehuoshun/watchtower`，原 CI 已停用）
- 本仓库提交：`98c8cd4`（代码与测试）、`f211fe8`（README）
- 任务 id：`watchtower`，cron `0 2 * * *`（UTC 2:00 = 北京时间 10:00）

## 并入后的位置

| 内容 | 路径 |
|---|---|
| 实现 | `watchtower/`（`config` / `fetch` / `dom` / `checkers` / `engine` / `notify` / `state` / `publish` / `job`） |
| 任务入口 | `tasks/watchtower.py` |
| 任务登记 | `tasks.json`（含 `DINGTALK_WEBHOOK`、`DINGTALK_SECRET` 两个 secrets） |
| 定时 workflow | `.github/workflows/task-watchtower.yml`（由 `python -m cron sync` 生成，勿手改） |
| 监控目标 | `watchtower/targets.json` |
| 监控状态 | `state/watchtower.json`（由任务回写，勿手改） |
| 测试 | `tests/test_watchtower.py`、`tests/test_watchtower_jobs.py`、`tests/test_watchtower_task.py` |

## 与原版的差异

- **去掉第三方依赖 `bs4`**：用标准库 `html.parser` 写了 `watchtower/dom.py`（极简 DOM + CSS 选择器），符合 my-cron「只用标准库」约束。支持标签、`.class`、`#id`、复合、后代空格、`> 子代`、逗号分组；不支持的片段抛 `SelectorError`。
- **状态回写走本仓库**：Actions 里用默认 `GITHUB_TOKEN`（workflow 已声明 `permissions: contents: write`）经 Git Data API 提交 `state/watchtower.json` 回 `main`，不需要额外 token secret。原版写在 `state/state.json` 并由原仓库 workflow 提交。
- **入口改为 `tasks/watchtower.py`**，由 `python -m cron run watchtower` 调用 `watchtower/job.py` 的 `run_job()`。
- **缺 webhook 时**：有变化但没配 `DINGTALK_WEBHOOK` 会报错退出且不回写状态，下一轮重试（沿用原版「通知不丢」语义）。

## 运行与验证

```bash
python -m cron validate
python -m cron sync --check
python -m unittest discover -s tests -v
python -m cron run watchtower --dry-run   # 只抓取比对，不发通知、不写状态
```

- 首次基线沿用原仓库状态，不会误报。
- 新增监控目标改 `watchtower/targets.json`（字段：`id` / `name` / `type` / `url` / `selector` / `enabled` / `headers` / `ignore_patterns`）。
- 原仓库 Secrets 不能直接复用：需在 `yehuoshun/my-cron` 的 Settings → Secrets and variables → Actions 配置 `DINGTALK_WEBHOOK`（必填）与 `DINGTALK_SECRET`（选填，加签用；不配则走关键词「监控更新」）。
- 并入时验证：58 个单元测试全过；`python -m cron validate`、`python -m cron sync --check` 通过；DOM 文本提取与 bs4 在 8 个合成页面 + example.com + python.org 上结果一致（apisou 页面当时返回 HTTP 522，未能实时比对）。

## 不要再做

- 不要把 `code/watchtower` 再作为一个新任务/新项目并入 my-cron，也不要在原仓库重新启用 CI 定时任务。
- 需要改行为直接改本仓库 `watchtower/` 与 `tasks/watchtower.py`。
