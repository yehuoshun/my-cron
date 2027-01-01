"""一次完整巡检流程：检查目标 → 发钉钉通知 → 写状态 → 提交回仓库。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import __version__
from .config import ConfigError, load_targets
from .engine import run
from .notify import configured, send_update
from .publish import GitHub, PublishError, StateRepo
from .state import load_state, save_state

COMMIT_MESSAGE = "chore: 更新 watchtower 监控状态(定时任务回写基线)"
DEFAULT_REPO_STATE_PATH = "state/watchtower.json"


def run_job(
    targets_path: Path,
    state_path: Path,
    *,
    dry_run: bool = False,
    env: dict | None = None,
    fetcher=None,
    log=print,
    repo: str = "",
    branch: str = "main",
    token: str = "",
    github=None,
    commit_path: str | None = None,
) -> int:
    """跑一轮巡检，返回进程退出码。通知失败时状态不回写（下一轮重试）。"""
    env = env if env is not None else os.environ
    try:
        targets = load_targets(targets_path)
    except ConfigError as exc:
        print(f"配置错误: {exc}", file=sys.stderr)
        return 1
    try:
        state = load_state(state_path)
    except ValueError as exc:
        print(f"状态文件错误: {exc}", file=sys.stderr)
        return 1

    enabled = [t for t in targets if t.get("enabled", True)]
    log(f"[watchtower] {__version__} · 目标 {len(enabled)} 个")
    result = run(targets, state, fetcher=fetcher, log=log)

    if dry_run:
        for update in result.updates:
            log(f"[干跑] 有更新（未发送通知、未写状态）: {update['title']}")
        if not result.updates:
            log("[干跑] 没有更新")
        if result.errors:
            print(f"有 {len(result.errors)} 个目标检查失败。", file=sys.stderr)
            return 1
        return 0

    if result.updates:
        if not configured(env):
            print(
                "[错误] 未配置 DINGTALK_WEBHOOK，无法发送通知；状态未回写，下一轮会重试。",
                file=sys.stderr,
            )
            return 1
        failed = 0
        for update in result.updates:
            try:
                send_update(update, env, fetcher=fetcher)
                log(f"[通知] 钉钉发送成功: {update['title']}")
            except Exception as exc:
                failed += 1
                print(f"[通知失败] {update['title']}: {exc}", file=sys.stderr)
        if failed:
            print("有通知发送失败，状态不回写（下一轮重试）。", file=sys.stderr)
            return 1

    if result.dirty:
        save_state(state_path, state)
        log(f"[watchtower] 状态已写入: {state_path}")
        code = _publish(
            state_path,
            repo=repo,
            branch=branch,
            token=token,
            github=github,
            commit_path=commit_path,
            log=log,
        )
        if code:
            return code
    else:
        log("[watchtower] 状态无变化。")

    if result.errors:
        print(f"有 {len(result.errors)} 个目标检查失败：", file=sys.stderr)
        for message in result.errors:
            print(f"  - {message}", file=sys.stderr)
        return 1
    return 0


def _publish(
    state_path: Path,
    *,
    repo: str,
    branch: str,
    token: str,
    github,
    commit_path: str | None,
    log,
) -> int:
    if not repo or not (token or github is not None):
        log("[watchtower] 未配置 GITHUB_REPOSITORY / GITHUB_TOKEN，状态只写本地，不提交回仓库。")
        return 0
    path = commit_path or DEFAULT_REPO_STATE_PATH
    content = state_path.read_text(encoding="utf-8")
    client = github if github is not None else GitHub(token)
    try:
        sha = StateRepo(client, repo, branch).commit({path: content}, COMMIT_MESSAGE)
    except (PublishError, RuntimeError) as exc:
        print(f"[watchtower] 状态提交回仓库失败：{exc}", file=sys.stderr)
        return 1
    log(f"[watchtower] 状态已提交 {sha[:7]} 到 {repo}@{branch}: {path}")
    return 0
