# AGENTS.md — my-cron

> 面向 AI 编程助手的项目约定；运行与配置说明见 [README.md](./README.md)。

## 硬约束

- 仓库内每个代码文件和 Markdown 文件均不得超过 300 行；超出时按职责拆分。
- 定时任务一律登记在 `tasks.json`，对应脚本放 `tasks/<id>.py`；`.github/workflows/task-*.yml` 由 `python -m cron sync` 生成，不要手改。
- `.github/workflows/notify.yml` 是唯一的手写 workflow：任务运行结果的统一钉钉通知（依赖 [yehuoshun/yehuoshun-notify](https://github.com/yehuoshun/yehuoshun-notify) `@v1`，复用 `DINGTALK_WEBHOOK`）。不要给它加 `task-` 前缀、不要交给 `cron sync` 生成；新任务无需单独接通知。
- 只用 Python 标准库，不引入第三方依赖；GitHub Actions 统一 `ubuntu-latest` + Python 3.12。
- 仓库内任何文件不得写密钥 / 令牌：需要凭据走 GitHub Secrets，经环境变量传给任务脚本。
- 动了 `tasks.json` 必须重跑 `python -m cron sync` 并提交生成的 workflow；`python -m cron sync --check` 与 `python -m unittest discover -s tests -v` 必须通过。
- `docs/fork-radar.md` 是 `fork_radar` 任务生成的展示页，不要手改：文案改 `docs/fork-radar.template.md`，分组与备注改 `docs/fork-radar.curation.json`；抓取快照不入库。
