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

## 运行结果通知（notify.yml）

每个任务 workflow 跑完（手动触发或定时），`.github/workflows/notify.yml` 都会收到 `workflow_run` 事件，经 [yehuoshun/yehuoshun-notify](https://github.com/yehuoshun/yehuoshun-notify)（Composite Action，锁 `@v1`，v1.4.0 起支持加签）给钉钉推一条统一格式消息：✅ 成功 / ❌ 失败 + 运行链接，钉钉机器人复用现有 `DINGTALK_WEBHOOK` 与 `DINGTALK_SECRET`。

- 这是仓库里唯一的手写 workflow：不带 `task-` 前缀、不归 `cron sync` 生成；新登记的任务自动被覆盖，无需单独接通知。
- `workflow_run` 必须显式带 `workflows: ["*"]`，否则 GitHub 把文件判为 invalid、事件永不触发。
- 它按「workflow 路径 ≠ 自身」排除自己，防止 `workflow_run` 事件成环。
- `watchtower` 的「变化内容」钉钉通知与这条运行结果通知互补（一个讲变了什么、一个讲跑没跑成），互不影响。

## 内置任务

- `hello`：示例任务，每天北京时间 0:00 打印当前时间，验证 cron → workflow → 任务 链路。
- `watchtower`：每天 UTC 2:00（北京时间 10:00）检查 `watchtower/targets.json` 里登记的网页是否有更新，有变化就发钉钉机器人通知，并把新基线回写 `state/watchtower.json`。逻辑在 `watchtower/`（`config` / `fetch` / `dom` / `checkers` / `engine` / `notify` / `state` / `publish` / `job`），入口是 `tasks/watchtower.py`。
  - 目标清单：`watchtower/targets.json`（字段 `id` / `name` / `type`（`html`）/ `url` / `selector`（CSS 选择器，支持标签、`.class`、`#id`、复合、后代空格、`> 子代`、逗号分组；不写 `selector` 就取整页 `<body>` 文本）/ 可选 `enabled`）。
  - 需要在本仓库 Settings → Secrets and variables → Actions 配置 `DINGTALK_WEBHOOK`（必填，钉钉自定义机器人 webhook 完整地址）和 `DINGTALK_SECRET`（可选，机器人「加签」密钥；不配则按关键词校验，关键词需含「监控更新」）。缺 `DINGTALK_WEBHOOK` 时有变化会报错退出且不回写状态，下一轮会重试。
  - 状态回写：Actions 里用默认 `GITHUB_TOKEN`（`permissions: contents: write`）经 GitHub API 提交 `state/watchtower.json`，不需要额外 secret；本地跑没 token 时只写本地状态、不提交。
  - 本地跑：`python -m cron run watchtower`；加 `--dry-run` 只检查不发通知不写状态；token 取 `GITHUB_TOKEN` / `GH_TOKEN` 或 `--token-file <路径>`。
  - 并入记录与不要再重复添加的说明见 [docs/watchtower.md](./docs/watchtower.md)。
- `fork_sync`：每天 UTC 21:00（北京时间 05:00）按 `fork_sync/mirrors.json` 把上游仓库的更新拉取、合并并推送进自己的私有镜像仓库。逻辑在 `fork_sync/`（`config` / `api` / `git_sync` / `job`），入口是 `tasks/fork_sync.py`。
  - 镜像清单：`fork_sync/mirrors.json`，一行一条 `{"fork": "我的私有仓", "upstream": "上游owner/repo", "branch": "main"}`；可加 `"max_idle_days": 30` 单独调该条的跳过阈值。
  - 省请求规则：每条先查上游最后推送时间（1 次 API 请求），**超过两个月（默认 60 天，可按条覆盖）没更新的上游直接跳过**，不 clone 不 fetch；上游已消失（404/410）同样跳过；查询失败按仍活跃处理。
  - 需要在本仓库 Settings → Secrets and variables → Actions 配置 `FORKS_SYNC_TOKEN`：对清单里镜像仓库有读写权限的 PAT（默认 `GITHUB_TOKEN` 只能操作本仓库，推不了别的仓库）。
  - 某条失败（冲突、diverged）不中断其它条，最后汇总失败清单以非 0 退出，Actions 页面可见。
  - 本地跑：`python -m cron run fork_sync`；需先在本机环境变量里提供 `FORKS_SYNC_TOKEN`。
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
├── fork_sync/         # fork_sync 任务的实现（查停更 → git 同步）
│   ├── __init__.py    # 包导出
│   ├── config.py      # 镜像清单读取与停更判断
│   ├── api.py         # GitHub REST 查上游 pushed_at
│   ├── git_sync.py    # clone / fetch / merge / push 执行
│   ├── job.py         # 一次完整同步流程 main()
│   └── mirrors.json   # 镜像 ↔ 上游 对照表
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
├── watchtower/       # watchtower 任务的实现（抓取 → 比对 → 钉钉通知 → 提交回本仓库）
│   ├── config.py     # 目标清单读取与校验
│   ├── fetch.py      # HTTP 抓取
│   ├── dom.py        # 纯标准库的 HTML 解析与 CSS 选择器
│   ├── checkers.py   # 文本归一化、哈希、diff 与单目标检查
│   ├── engine.py     # 批量检查、状态迁移、通知文案生成
│   ├── notify.py     # 钉钉机器人（关键词 / 加签）
│   ├── state.py      # 状态文件读写
│   ├── publish.py    # 用 Git Data API 提交状态回分支
│   ├── job.py        # 一次完整检查流程 run_job()
│   └── targets.json  # 监控目标清单
├── state/
│   └── watchtower.json # 监控基线状态（由任务回写，不要手改）
├── tasks/
│   ├── hello.py      # 示例任务
│   ├── fork_radar.py # fork_radar 任务入口
│   ├── fork_sync.py  # fork_sync 任务入口
│   └── watchtower.py # watchtower 任务入口
├── tests/
│   ├── test_cron.py
│   ├── test_fork_radar.py
│   ├── test_fork_sync.py
│   ├── test_watchtower.py
│   ├── test_watchtower_jobs.py
│   └── test_watchtower_task.py
├── tasks.json        # 任务清单
└── .github/workflows/
    ├── task-hello.yml      # 由 sync 生成，不要手改
    ├── task-fork_radar.yml # 由 sync 生成，不要手改
    ├── task-fork_sync.yml  # 由 sync 生成，不要手改
    ├── task-watchtower.yml # 由 sync 生成，不要手改
    └── notify.yml          # 唯一手写：任务运行结果统一钉钉通知（yehuoshun-notify@v1）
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
