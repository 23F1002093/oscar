"""After the meeting: minutes, personal brief, follow-up email draft."""
from __future__ import annotations

import json
from pathlib import Path

from . import store
from .config import get_settings
from .llm import structured
from .models import PostMeetingReport


async def summarize(meeting_id: str) -> Path:
    s = get_settings()
    brief = store.load_brief(meeting_id)
    entries = store.load_log(meeting_id)

    lines = []
    for e in entries:
        if e.kind == "utterance":
            lines.append(f"{e.data['speaker']}: {e.data['text']}")
        elif e.kind == "chat_sent":
            lines.append(f"{s.bot_name} (chat): {e.data['text']}")
        elif e.kind == "escalation":
            answer = e.data.get("reply_text") or {True: "approved", False: "rejected", None: "NO ANSWER"}[e.data.get("approved")]
            lines.append(f"[escalated to {s.user_name}: {e.data['question']} -> {answer}]")
        elif e.kind == "decision" and e.data.get("is_commitment") and e.data.get("action") == "reply":
            lines.append(f"[agent committed under rule {e.data.get('allowed_by_rule_id')}]")

    system = f"""You write meeting outputs for {s.user_name}, who did not attend.
Their AI assistant ("{s.bot_name}") attended and its chat messages and escalations are in the log.
Be accurate: only include what was actually said. Use attendee names as spoken.
Refer to {s.user_name} by name or as "they"; don't guess gendered pronouns.
The transcript is from speech recognition, so names may be misheard; use the attendee list to correct obvious ones.
When the assistant answered from {s.user_name}'s notes, say it came from their notes, not that {s.user_name} said it.
The follow-up email is a draft from {s.user_name} to the attendees, friendly and concise, and must mention
that {s.user_name}'s AI assistant attended in their place."""

    user = f"""Meeting: {brief.title}
Attendees: {", ".join(brief.attendees)}
Agenda:
{brief.agenda}

{s.user_name}'s rules for this meeting:
{json.dumps(brief.rules.model_dump(), indent=2)}

Meeting log:
{chr(10).join(lines) or "(empty)"}"""

    report = await structured(system, user, PostMeetingReport, effort="medium")
    return store.save_report(meeting_id, report)
