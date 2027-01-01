# my-cron

用 GitHub Actions 当 cron 的个人定时任务仓库：所有定时任务登记在 `tasks.json`，每个任务一个脚本（`tasks/<id>.py`），`python -m cron sync` 按清单给每个任务生成定时 workflow，到点由 GitHub Actions 执行。

- 零第三方依赖：只用 Python 标准库 + GitHub Actions
- 任务清单集中一处，`list` 一眼看全；`validate` 提前拦住写错的 cron / 缺脚本
- workflow 由清单生成，`sync --check` 保证清单与 workflow 不脱节

## 加一个任务

1. 写脚本 `tasks/<id>.py`（独立可跑，失败用非 0 退出码）：

   ```python
   """每天打一次问候。"""
   from datetime import datetime, timedelta, timezone

   now = datetime.now(timezone.utc) + timedelta(hours=8)
   print(f"[greet] 北京时间 {now:%Y-%m-%d %H:%M:%S} 打个招呼")
   ```

2. 在 `tasks.json` 的 `tasks` 里登记（`cron` 用 UTC 5 段表达式）：

   ```json
   {
     "id": "greet",
     "name": "每日问候",
     "cron": "0 2 * * *",
     "enabled": true,
     "description": "每天北京时间 10:00 打个招呼"
   }
   ```

3. 生成 workflow 并提交：

   ```bash
   python -m cron sync
   git add tasks.json tasks/greet.py .github/workflows/task-greet.yml
   git commit -m "feat: 新增每日问候任务"
   git push
   ```

## 时间口径（UTC）

GitHub Actions 的 `schedule` 用的是 **UTC**，北京时间 = UTC+8：

| 北京时间 | cron（UTC） |
|---|---|
| 每天 10:00 | `0 2 * * *` |
| 每天 08:00 | `0 0 * * *` |
| 每小时整点 | `0 * * * *` |
| 每 15 分钟 | `*/15 * * * *` |
| 工作日 09:00 | `0 1 * * 1-5` |

- 周字段：0 和 7 都是周日；只支持数字和 `*` `-` `,` `/`。
- GitHub 的 schedule 允许延迟（几分钟到十几分钟，仓库冷清时更久），不承诺准点。
- `enabled: false` 的任务不生成 `schedule`，只能手动 `workflow_dispatch`。

### tasks.json 字段

| 字段 | 说明 |
|---|---|
| `id` | 任务标识，小写字母/数字/`-`/`_`，对应 `tasks/<id>.py` 与 `.github/workflows/task-<id>.yml` |
| `name` | 任务名，显示在 workflow 名称与 `list` 里 |
| `cron` | 5 段 UTC cron（分 时 日 月 周） |
| `enabled` | 是否按 cron 自动触发，默认 `true` |
| `description` | 可选，写给人看的说明 |
| `secrets` | 可选，数组：任务需要的额外 GitHub Secrets 变量名（大写字母 / 数字 / `_`），`sync` 会把它们注入 workflow 的 `env` |

## 命令

```bash
python -m cron list                       # 列出任务（id、启用、cron、名称）
python -m cron validate                   # 校验 tasks.json 和任务脚本
python -m cron sync                       # 按 tasks.json 生成/更新 workflow
python -m cron sync --check               # 只检查 workflow 是否最新（过时返回 1）
python -m cron run hello                  # 本地跑指定任务（可传多个 id）
python -m unittest discover -s tests -v   # 跑单元测试
```

## 内置任务

- `hello`：示例任务，每天北京时间 0:00 打印当前时间，验证 cron → workflow → 任务 链路。
- `fork_radar`：每天 UTC 0:00（北京时间 08:00）扫描账号下公开 fork、与上游比对同步状态，刷新本仓库的 [`docs/fork-radar.md`](./docs/fork-radar.md)。逻辑在 `fork_radar/`（`api` / `snapshot` / `render` / `readme` / `publish` / `job`），入口是 `tasks/fork_radar.py`。
  - 内容源：模板 `docs/fork-radar.template.md`、分组与备注 `docs/fork-radar.curation.json`；`docs/fork-radar.md` 是生成物，不要手改。
  - 本地跑：`python -m cron run fork_radar`；token 取 `GITHUB_TOKEN` / `GH_TOKEN`，或传 `--token-file <路径>`；加 `--dry-run` 只算不提交。
  - Actions 里用默认的 `GITHUB_TOKEN`（workflow 已声明 `permissions: contents: write`）经 Git Data API 提交回本仓库，不需要额外 secret。

## 目录结构

```
my-cron/
├── cron/
│   ├── __main__.py   # 命令行：list / validate / sync / run
│   ├── manifest.py   # tasks.json 读取、cron 表达式与字段校验
│   ├── runner.py     # 执行 tasks/<id>.py
│   └── sync.py       # 生成/清理 .github/workflows/task-*.yml
├── fork_radar/       # fork-radar 任务的实现（抓取 → 渲染 → 提交回本仓库）
│   ├── api.py        # GitHub REST 客户端与 token 读取
│   ├── snapshot.py   # 扫描公开 fork、比对上游同步状态
│   ├── render.py     # 分组、表格、总览渲染
│   ├── readme.py     # 值得回头看 + 整页 README 拼接
│   ├── publish.py    # 用 Git Data API 提交文件回分支
│   └── job.py        # 一次完整刷新流程 refresh()
├── docs/             # fork_radar 的内容源与生成页
│   ├── fork-radar.md            # 生成的数据展示页，不要手改
│   ├── fork-radar.template.md   # 展示页模板
│   └── fork-radar.curation.json # 分组与备注配置
├── tasks/
│   ├── hello.py      # 示例任务
│   └── fork_radar.py # fork_radar 任务入口
├── tests/
│   ├── test_cron.py
│   └── test_fork_radar.py
├── tasks.json        # 任务清单
└── .github/workflows/
    ├── task-hello.yml      # 由 sync 生成，不要手改
    └── task-fork_radar.yml # 由 sync 生成，不要手改
```

## 密钥与凭据

仓库和生成物里不放任何密钥。任务脚本需要凭据时走 GitHub Secrets，在任务里用环境变量读取：

```yaml
env:
  MY_TOKEN: ${{ secrets.MY_TOKEN }}
```

生成器已给每个任务注入 `GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}`（GitHub 自动提供，用于调 GitHub API），workflow 也声明了 `permissions: contents: write`。任务需要额外凭据时，在 `tasks.json` 里写 `"secrets": ["MY_TOKEN"]`，`sync` 会在 workflow 的 `env` 里补上对应的 `secrets.X` 行。任务若要把结果写回本仓库，可以在 `tasks/<id>.py` 里自己 `git add/commit/push`（checkout 默认保留凭据），或像 `fork_radar` 一样直接用 `GITHUB_TOKEN` 经 API 提交。

## License

[MIT](LICENSE)
