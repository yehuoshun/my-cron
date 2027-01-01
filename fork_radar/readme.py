"""把 forks 数据、curation 与 README 模板拼成完整 README。"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

from .render import (
    SLEEPY_DAYS,
    localize,
    one_line,
    parse_time,
    render_groups,
    render_overview,
)


def render_watchlist(forks, generated_at, errors=None):
    now = parse_time(generated_at) or datetime.now(timezone.utc)
    behind, changed, dead, sleepy = [], [], [], []
    for fork in forks:
        sync = fork.get("sync") or {}
        upstream = fork.get("upstream")
        if (sync.get("ahead_by") or 0) > 0:
            changed.append(fork)
        if sync.get("state") == "behind":
            behind.append(fork)
        if not upstream or upstream.get("archived") or sync.get("state") == "blocked":
            dead.append(fork)
            continue
        pushed = parse_time(fork.get("pushed_at"))
        if pushed and (now - pushed) > timedelta(days=SLEEPY_DAYS):
            sleepy.append(fork)

    sections = []
    if behind:
        behind.sort(key=lambda item: -((item.get("sync") or {}).get("behind_by") or 0))
        lines = [f"### ⬇️ 该同步了（{len(behind)}）", ""]
        for fork in behind:
            count = (fork.get("sync") or {}).get("behind_by") or 0
            lines.append(f"- **[{fork['name']}]({fork['html_url']})** — 落后上游 {count} 个提交")
        sections.append("\n".join(lines))
    if changed:
        lines = [f"### ✏️ 有本地改动（{len(changed)}）", "", "同步上游前先看一眼，别把自己的提交盖掉。", ""]
        for fork in changed:
            ahead = (fork.get("sync") or {}).get("ahead_by") or 0
            lines.append(f"- **[{fork['name']}]({fork['html_url']})** — 我多出 {ahead} 个提交")
        sections.append("\n".join(lines))
    if dead:
        lines = [f"### 🗄️ 上游已归档 / 已删（{len(dead)}）", ""]
        for fork in dead:
            sync = fork.get("sync") or {}
            if sync.get("state") == "blocked":
                text = "GitHub 已屏蔽这个仓库（ToS），页面上打不开"
            elif (fork.get("upstream") or {}).get("archived"):
                text = "上游已归档"
            else:
                text = "上游仓库已消失"
            lines.append(f"- **[{fork['name']}]({fork['html_url']})** — {text}")
        sections.append("\n".join(lines))
    if sleepy:
        lines = [f"### 😴 一年没动过（{len(sleepy)}）", ""]
        for fork in sorted(sleepy, key=lambda item: str(item.get("pushed_at") or "")):
            stamp = localize(fork.get("pushed_at")).split(" ")[0]
            lines.append(f"- **[{fork['name']}]({fork['html_url']})** — 最后一次推送 {stamp}")
        sections.append("\n".join(lines))
    if errors:
        lines = [f"### ⚠️ 这次没抓到（{len(errors)}）", ""]
        for item in errors:
            lines.append("- " + str(item.get("repo")) + " — " + one_line(item.get("error"), 90))
        sections.append("\n".join(lines))
    return "\n\n".join(sections) if sections else "_暂时没有需要回头看的。_"


def render_page(data, curation, template_text):
    forks = data.get("forks") or []
    total = len(forks)
    changed = sum(1 for item in forks if ((item.get("sync") or {}).get("ahead_by") or 0) > 0)
    behind = sum(1 for item in forks if (item.get("sync") or {}).get("state") == "behind")
    dead = sum(
        1
        for item in forks
        if not item.get("upstream")
        or (item.get("upstream") or {}).get("archived")
        or (item.get("sync") or {}).get("state") == "blocked"
    )
    total_line = (
        f"**{total}** 个 fork · **{changed}** 个我改过 · "
        f"**{behind}** 个落后上游 · **{dead}** 个上游已失效"
    )
    replacements = {
        "{{TOTAL_LINE}}": total_line,
        "{{GENERATED_AT}}": localize(data.get("generated_at")),
        "{{OVERVIEW}}": render_overview(forks, curation),
        "{{GROUPS}}": render_groups(forks, curation),
        "{{WATCHLIST}}": render_watchlist(forks, data.get("generated_at"), data.get("errors")),
    }
    text = template_text
    for key, value in replacements.items():
        if key not in text:
            print("[fork-radar] 警告：README.template.md 里缺少占位符 " + key, file=sys.stderr)
        text = text.replace(key, value)
    if not text.endswith("\n"):
        text = text + "\n"
    return text
