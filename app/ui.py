"""View helpers for the dashboard: statuses, table rows, timeline, rendered reports."""
from __future__ import annotations

import html
import re

import markdown as md

from . import store
from .config import APP_NAME, ROOT, TAGLINE, get_settings


def status_of(meeting_id: str, live: bool, started: bool) -> dict:
    """One status for badges: draft / scheduled / live / working / done / failed."""
    state = store.load_json(meeting_id, "state.json").get("status", "")
    if store.load_report_md(meeting_id) is not None and state in ("", "done"):
        return {"key": "done", "label": "Report ready"}
    if started or state == "in call":
        return {"key": "live", "label": "In the meeting"} if live else {"key": "failed", "label": "Interrupted"}
    if state == "summarizing":
        return {"key": "working", "label": "Writing report"}
    if state.startswith("bot "):
        return {"key": "failed", "label": "Bot couldn't join"}
    if live or state == "joining":
        return {"key": "scheduled", "label": "Scheduled"}
    if state == "done":
        return {"key": "done", "label": "Report ready"}
    return {"key": "draft", "label": "Draft"}


def meeting_rows(sessions: dict) -> tuple[list[dict], dict]:
    rows = []
    for mid, title in store.list_meetings():
        b = store.load_brief(mid)
        s = sessions.get(mid)
        st = status_of(mid, s is not None, bool(s and s.started))
        rows.append({
            "id": mid, "title": title,
            "when": b.start_time.strftime("%a %d %b %Y, %H:%M") if b.start_time else "No time set",
            "sort": b.start_time.timestamp() if b.start_time else 0,
            "status_key": st["key"], "status_label": st["label"],
            "attendees": len(b.attendees),
            "has_report": store.load_report_md(mid) is not None,
        })
    # Upcoming / live first (soonest first), then everything else newest first
    active = sorted([r for r in rows if r["status_key"] in ("scheduled", "live", "draft")], key=lambda r: r["sort"] or 9e12)
    rest = sorted([r for r in rows if r not in active], key=lambda r: -r["sort"])
    rows = active + rest
    counts = {
        "total": len(rows),
        "scheduled": sum(r["status_key"] == "scheduled" for r in rows),
        "live": sum(r["status_key"] == "live" for r in rows),
        "done": sum(r["has_report"] for r in rows),
    }
    return rows, counts


def _md_tasks(text: str) -> str:
    """Markdown to HTML; '- [ ] task' becomes a checkbox-style item. Raw HTML in the text is escaped."""
    out = md.markdown(html.escape(text, quote=False), extensions=["sane_lists"])
    return re.sub(r"<li>\[ \]\s*(.*?)</li>", r'<li class="task"><span class="box"></span><span>\1</span></li>', out, flags=re.S)


def report_sections(meeting_id: str) -> dict | None:
    """Split report.md into minutes / personal brief / email draft, rendered to HTML."""
    report = store.load_report_md(meeting_id)
    if report is None:
        return None
    parts = [p.strip() for p in report.split("\n---\n")]
    parts += [""] * (3 - len(parts))
    return {"minutes": _md_tasks(parts[0]), "personal": _md_tasks(parts[1]), "email": _md_tasks(parts[2])}


def transcript_html(meeting_id: str) -> str | None:
    t = store.load_transcript_md(meeting_id)
    if not t:
        return None
    return "".join(f"<p>{md.markdown(html.escape(line, quote=False))[3:-4]}</p>" for line in t.splitlines() if line.strip())


def timeline(meeting_id: str, limit: int = 300) -> list[dict]:
    """The meeting log as readable timeline entries."""
    items = []
    for e in store.load_log(meeting_id)[-limit:]:
        d, time = e.data, e.ts.strftime("%H:%M:%S")
        if e.kind == "utterance":
            items.append({"time": time, "kind": "said", "who": d.get("speaker", "?"), "text": d.get("text", "")})
        elif e.kind == "chat_sent":
            items.append({"time": time, "kind": "chat", "label": APP_NAME, "text": d.get("text", "")})
        elif e.kind == "decision" and d.get("action") == "escalate":
            items.append({"time": time, "kind": "escalate", "label": "Asked you", "text": d.get("question_for_user") or d.get("reasoning", "")})
        elif e.kind == "escalation":
            ans = d.get("reply_text") or {True: "Approved", False: "Rejected"}.get(d.get("approved"), "No answer in time")
            items.append({"time": time, "kind": "you", "label": "Your answer", "text": ans})
        elif e.kind == "error":
            items.append({"time": time, "kind": "error", "label": "Error", "text": d.get("error", "")})
    return items


def connection_status(escalator) -> dict:
    s = get_settings()
    discord_ok = escalator is not None and type(escalator).__name__ == "DiscordEscalator"
    return {
        "app_name": APP_NAME,
        "tagline": TAGLINE,
        "user_name": s.user_name,
        "bot_name": s.bot_name,
        "llm": bool(s.anthropic_api_key),
        "recall": bool(s.recall_api_key and s.public_base_url),
        "discord": discord_ok,
        "google": (ROOT / "config" / "token_google.json").exists(),
        "login_enabled": bool(s.dashboard_password or s.dashboard_password_hash),
    }
