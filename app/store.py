"""Very small file-based store: one folder per meeting under data/meetings/<id>/."""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path

import yaml

from .config import get_settings
from .models import LogEntry, MeetingBrief, PostMeetingReport, Rules, Utterance


MEETING_ID = re.compile(r"^[0-9a-f]{8}$")


class UnknownMeeting(KeyError):
    pass


def _dir(meeting_id: str, create: bool = False) -> Path:
    """Folder for a meeting. Only real ids (8 hex chars) are accepted, so a URL can never point
    outside data/meetings, and looking a meeting up never creates a folder."""
    if not MEETING_ID.match(meeting_id or ""):
        raise UnknownMeeting(meeting_id)
    d = get_settings().data_dir / "meetings" / meeting_id
    if create:
        d.mkdir(parents=True, exist_ok=True)
    elif not d.exists():
        raise UnknownMeeting(meeting_id)
    return d


def load_default_rules() -> Rules:
    path = get_settings().rules_file
    if not path.exists():
        path = path.with_name("rules.example.yaml")
    return Rules.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})


def new_meeting(brief: MeetingBrief) -> str:
    meeting_id = uuid.uuid4().hex[:8]
    save_brief(meeting_id, brief)
    return meeting_id


def save_brief(meeting_id: str, brief: MeetingBrief) -> None:
    (_dir(meeting_id, create=True) / "brief.json").write_text(brief.model_dump_json(indent=2), encoding="utf-8")


def load_brief(meeting_id: str) -> MeetingBrief:
    return MeetingBrief.model_validate_json((_dir(meeting_id) / "brief.json").read_text(encoding="utf-8"))


def list_meetings() -> list[tuple[str, str]]:
    root = get_settings().data_dir / "meetings"
    if not root.exists():
        return []
    out = []
    for d in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if MEETING_ID.match(d.name) and (d / "brief.json").exists():
            out.append((d.name, load_brief(d.name).title))
    return out


def append_log(meeting_id: str, entry: LogEntry) -> None:
    with (_dir(meeting_id) / "log.jsonl").open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")


def load_log(meeting_id: str) -> list[LogEntry]:
    p = _dir(meeting_id) / "log.jsonl"
    if not p.exists():
        return []
    return [LogEntry.model_validate_json(line) for line in p.read_text(encoding="utf-8").splitlines() if line]


def transcript(meeting_id: str) -> list[Utterance]:
    return [Utterance.model_validate(e.data) for e in load_log(meeting_id) if e.kind == "utterance"]


def save_report(meeting_id: str, report: PostMeetingReport) -> Path:
    d = _dir(meeting_id)
    (d / "report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    (d / "transcript.md").write_text(
        "\n".join(f"**{u.speaker}** ({u.ts:%H:%M:%S}): {u.text}" for u in transcript(meeting_id)),
        encoding="utf-8",
    )
    m, p, e = report.minutes, report.personal_brief, report.follow_up_email

    def bullets(items):
        return "\n".join(f"- {i}" for i in items) or "- (none)"

    def actions(items):
        return "\n".join(f"- [ ] **{a.owner}**: {a.task}" + (f" (due {a.due})" if a.due else "") for a in items) or "- (none)"

    md = f"""# Minutes: {load_brief(meeting_id).title}

## Summary
{m.summary}

## Decisions
{bullets(m.decisions)}

## Action items
{actions(m.action_items)}

## Open questions
{bullets(m.open_questions)}

---

# Your personal brief

### Asked of you
{bullets(p.asked_of_me)}

### What the agent committed to on your behalf
{bullets(p.agent_committed)}

### Waiting for your reply
{bullets(p.pending_my_reply)}

### Your action items
{actions(p.my_action_items)}

---

# Draft follow-up email (review before sending)

**Subject:** {e.subject}

{e.body}
"""
    out = d / "report.md"
    out.write_text(md, encoding="utf-8")
    return out


def load_report_md(meeting_id: str) -> str | None:
    p = _dir(meeting_id) / "report.md"
    return p.read_text(encoding="utf-8") if p.exists() else None


def load_minutes_md(meeting_id: str) -> str | None:
    """Just the minutes (summary, decisions, action items, open questions): the part to share or
    to feed into the next meeting. The personal brief and email draft come after the first '---'."""
    report = load_report_md(meeting_id)
    if report is None:
        return None
    return report.split("\n---\n", 1)[0].strip() + "\n"


def load_transcript_md(meeting_id: str) -> str | None:
    p = _dir(meeting_id) / "transcript.md"
    return p.read_text(encoding="utf-8") if p.exists() else None


def meetings_with_reports() -> list[tuple[str, str, str]]:
    """(id, title, date) of finished meetings, newest first."""
    out = []
    for mid, title in list_meetings():
        if (_dir(mid) / "report.md").exists():
            b = load_brief(mid)
            when = b.start_time or datetime.fromtimestamp((_dir(mid) / "report.md").stat().st_mtime)
            out.append((mid, title, when.strftime("%d %b %Y")))
    return out


def save_json(meeting_id: str, name: str, data: dict) -> None:
    (_dir(meeting_id) / name).write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_json(meeting_id: str, name: str) -> dict:
    p = _dir(meeting_id) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
