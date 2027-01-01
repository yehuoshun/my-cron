"""把 forks 数据与 curation 渲染成 README 的格式化、分组与总览部分。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))
SLEEPY_DAYS = 365
NOTE_LIMIT = 78
DESC_LIMIT = 68


def fmt_stars(value):
    if not value:
        return "0"
    if value >= 1000:
        text = f"{value / 1000:.1f}"
        return text[:-2] + "k" if text.endswith(".0") else text + "k"
    return str(value)


def one_line(text, limit=None):
    text = " ".join(str(text).split()).replace("|", "／")
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def localize(value):
    moment = parse_time(value)
    if not moment:
        return "未知"
    return moment.astimezone(CST).strftime("%Y-%m-%d %H:%M") + " (UTC+8)"


def all_groups(curation):
    groups = [dict(item) for item in (curation.get("groups") or [])]
    if not any(item.get("id") == "other" for item in groups):
        groups.append({"id": "other", "title": "📦 待归类", "desc": ""})
    return groups


def config_of(fork, curation):
    return (curation.get("repos") or {}).get(fork["name"]) or {}


def group_of(fork, curation):
    explicit = config_of(fork, curation).get("group")
    if explicit:
        return explicit
    upstream = fork.get("upstream") or {}
    haystack = " ".join(
        [
            fork.get("name") or "",
            fork.get("description") or "",
            upstream.get("full_name") or "",
            " ".join(fork.get("topics") or []),
        ]
    ).lower()
    for rule in curation.get("rules") or []:
        group = rule.get("group")
        keywords = [str(word).lower() for word in (rule.get("keywords") or [])]
        if group and any(word in haystack for word in keywords):
            return group
    return "other"


def sort_key(fork, curation):
    upstream = fork.get("upstream") or {}
    sync = fork.get("sync") or {}
    pinned = 1 if config_of(fork, curation).get("pinned") else 0
    changed = 1 if (sync.get("ahead_by") or 0) > 0 else 0
    return (-pinned, -changed, -(upstream.get("stars") or 0), fork["name"].lower())


def status_cell(fork):
    upstream = fork.get("upstream")
    sync = fork.get("sync") or {}
    state = sync.get("state") or "unknown"
    if state == "blocked":
        badge = "🚫 仓库已屏蔽"
    elif not upstream or state == "upstream-missing":
        badge = "⛔ 上游已删"
    elif upstream.get("archived"):
        badge = "🗄️ 上游已归档"
    elif state == "synced":
        badge = "✅ 同步"
    elif state == "behind":
        badge = f"⬇️ 落后 {sync.get('behind_by') or 0}"
    elif state == "ahead":
        badge = f"✏️ 领先 {sync.get('ahead_by') or 0}"
    elif state == "diverged":
        badge = f"✂️ +{sync.get('ahead_by') or 0} / −{sync.get('behind_by') or 0}"
    else:
        badge = "❔ 未知"
    if fork.get("archived"):
        badge = badge + " · 📦 我已归档"
    return badge


def note_of(fork, curation):
    note = config_of(fork, curation).get("note")
    if note:
        return one_line(note, NOTE_LIMIT)
    upstream = fork.get("upstream") or {}
    for candidate in (upstream.get("description"), fork.get("description")):
        if candidate:
            return one_line(candidate, DESC_LIMIT)
    return "—"


def table_row(fork, curation):
    upstream = fork.get("upstream") or {}
    if upstream.get("full_name"):
        upstream_cell = (
            "[" + str(upstream["full_name"]) + "](" + str(upstream.get("html_url")) + ") ⭐"
            + fmt_stars(upstream.get("stars"))
        )
    else:
        upstream_cell = "—"
    ahead = (fork.get("sync") or {}).get("ahead_by") or 0
    pin = "📌 " if config_of(fork, curation).get("pinned") else ""
    cells = [
        pin + "[" + fork["name"] + "](" + fork["html_url"] + ")",
        upstream_cell,
        fork.get("language") or upstream.get("language") or "—",
        f"+{ahead}" if ahead > 0 else "—",
        status_cell(fork),
        note_of(fork, curation),
    ]
    return "| " + " | ".join(cells) + " |"


def buckets_of(forks, curation):
    buckets: dict = {}
    for fork in forks:
        buckets.setdefault(group_of(fork, curation), []).append(fork)
    return buckets


def ordered_groups(curation, buckets):
    groups = all_groups(curation)
    declared = {item["id"] for item in groups}
    for key in buckets:
        if key not in declared:
            groups.append({"id": key, "title": key, "desc": ""})
    return groups


def render_overview(forks, curation):
    buckets = buckets_of(forks, curation)
    lines = ["| 分组 | 数量 | 其中我改过 |", "| --- | --- | --- |"]
    for group in ordered_groups(curation, buckets):
        members = buckets.get(group["id"]) or []
        if not members:
            continue
        changed = sum(1 for item in members if ((item.get("sync") or {}).get("ahead_by") or 0) > 0)
        lines.append("| " + str(group.get("title") or group["id"]) + f" | {len(members)} | " + (str(changed) if changed else "—") + " |")
    total_changed = sum(1 for item in forks if ((item.get("sync") or {}).get("ahead_by") or 0) > 0)
    lines.append(f"| **合计** | **{len(forks)}** | " + (f"**{total_changed}**" if total_changed else "—") + " |")
    return "\n".join(lines)


def render_groups(forks, curation):
    buckets = buckets_of(forks, curation)
    blocks = []
    for group in ordered_groups(curation, buckets):
        members = buckets.get(group["id"]) or []
        if not members:
            continue
        members = sorted(members, key=lambda item: sort_key(item, curation))
        block = ["### " + str(group.get("title") or group["id"]), ""]
        if group.get("desc"):
            block.extend([one_line(group["desc"]), ""])
        block.extend(
            [
                "| 仓库 | 上游 | 语言 | 我的改动 | 状态 | 说明 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        block.extend(table_row(item, curation) for item in members)
        blocks.append("\n".join(block))
    return "\n\n".join(blocks)
