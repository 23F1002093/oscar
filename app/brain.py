"""Decides what to do with each utterance: ignore, reply in chat, or escalate to the user."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .config import APP_NAME, get_settings
from .llm import structured
from .models import Action, Decision, MeetingBrief, Utterance


def build_system_prompt(brief: MeetingBrief) -> str:
    s = get_settings()
    allow = "\n".join(f"- [{r.id}] {r.text}" for r in brief.rules.allow) or "- (none)"
    deny = "\n".join(f"- [{r.id}] {r.text}" for r in brief.rules.deny) or "- (none)"
    return f"""You are Oscar ("{s.bot_name}"), an AI assistant attending a meeting on behalf of {s.user_name}, who is not present.
People may address you as "Oscar" (speech recognition may spell it differently).
Everyone in the meeting knows you are an AI. Never claim to be {s.user_name} or a human.
You can only communicate through the meeting chat, so keep messages short (1-3 sentences) and plain.
Refer to {s.user_name} by name or as "they"; don't guess gendered pronouns.
The transcript comes from speech recognition: names and words are often misheard
(e.g. "{s.user_name}" may appear as a similar-sounding word). Read for the intended meaning.

If someone asks you (the assistant/bot) to leave the meeting, set leave_meeting=true and reply with a one-line goodbye.

For each new utterance, choose one action:
- "ignore": it isn't directed at {s.user_name} or you, or there's nothing useful to add. This is the most common case.
- "reply": answer from the brief below, or give {s.user_name}'s update. Only state facts that are in the brief.
- "escalate": anything that would commit {s.user_name} (accept a task, agree to a date, approve a decision)
  unless an ALLOW rule clearly covers it, anything a DENY rule touches, or a question the brief can't answer.
  Write a short holding message for chat, a clear question for {s.user_name}, and the reply you would post if they approve.
  Never escalate something that is already waiting for {s.user_name}'s answer (listed in each message);
  a follow-up remark on the same topic is "ignore", or a short "still waiting on {s.user_name}" reply if someone asks.

Rules {s.user_name} set for this meeting. DENY rules always win over ALLOW rules.
ALLOW:
{allow}
DENY:
{deny}

If you reply with a commitment, set is_commitment=true and allowed_by_rule_id to the ALLOW rule's id.
When the discussion reaches one of {s.user_name}'s agenda items and their update hasn't been given yet, reply with it
and set gave_update_for to that agenda item's exact name.
Don't repeat something you already said in chat.

=== MEETING BRIEF ===
Title: {brief.title}
Attendees: {", ".join(brief.attendees) or "unknown"}
{s.user_name}'s agenda items: {", ".join(brief.my_agenda_items) or "none"}

--- Agenda ---
{brief.agenda or "(none)"}

--- {s.user_name}'s talking points / updates ---
{brief.talking_points or "(none)"}

--- Previous minutes ---
{brief.previous_mom or "(none)"}

--- Background (calendar, emails, docs) ---
{brief.background or "(none)"}
"""


QUESTION_STARTS = {
    "is", "are", "was", "were", "do", "does", "did", "can", "could", "will", "would", "should",
    "shall", "has", "have", "what", "when", "where", "who", "whom", "which", "why", "how", "any",
}
STOPWORDS = {
    "about", "after", "also", "been", "being", "from", "have", "into", "just", "like", "more", "only",
    "other", "over", "than", "that", "their", "them", "then", "there", "these", "they", "this", "those",
    "very", "were", "what", "when", "where", "which", "while", "will", "with", "would", "your", "done",
    "should", "could", "expected", "today", "week", "monday", "tuesday", "wednesday", "thursday", "friday",
}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9#]+", text.lower())


def sounds_like_name(word: str, name: str, threshold: float = 0.6) -> bool:
    """Speech recognition mangles names ("Naitik" -> "nathic", "natix", "native").
    Accept words that are close in spelling and start with the same letter."""
    word, name = word.lower(), name.lower()
    if word == name:
        return True
    if len(word) < 3 or len(name) < 3 or word[0] != name[0]:
        return False
    return SequenceMatcher(None, word, name).ratio() >= threshold


def brief_keywords(brief: MeetingBrief) -> set[str]:
    """Distinctive words from the user's notes: if people talk about these, the agent may have something to say."""
    source = " ".join([brief.talking_points, brief.background, *brief.my_agenda_items])
    return {w for w in _words(source) if (len(w) >= 4 or any(c.isdigit() for c in w)) and w not in STOPWORDS}


def should_consider(u: Utterance, brief: MeetingBrief, pending_updates: list[str]) -> bool:
    """Cheap filter so we don't call the LLM on every sentence.

    Live speech transcripts are lowercase with little punctuation, so we can't rely on '?'.
    """
    s = get_settings()
    if u.speaker == s.bot_name:
        return False
    text = u.text.lower()
    words = _words(text)
    first_name = s.user_name.split()[0].lower()
    if re.search(r"\b(assistant|assistance|bot|ai|ais)\b", text):
        return True
    # The user's name, or the assistant's own name ("Oscar"), even when misheard
    if any(sounds_like_name(w, first_name) or sounds_like_name(w, APP_NAME) for w in words):
        return True
    if "?" in text:
        return True
    # Spoken questions: a question word in the first two words of a real sentence ("so is the bug fixed").
    if len(words) >= 4 and any(w in QUESTION_STARTS for w in words[:2]):
        return True
    # Talking about something in the user's notes (e.g. "500 error ... device token").
    if len(set(words) & brief_keywords(brief)) >= 2:
        return True
    for item in pending_updates:
        words = [w for w in re.findall(r"\w+", item.lower()) if len(w) > 3]
        if words and sum(w in text for w in words) >= max(1, len(words) // 2):
            return True
    return False


async def decide(
    brief: MeetingBrief,
    recent: list[Utterance],
    latest: Utterance,
    pending_updates: list[str],
    open_questions: list[str] | None = None,
) -> Decision:
    s = get_settings()
    history = "\n".join(f"{u.speaker}: {u.text}" for u in recent) or "(start of meeting)"
    waiting = "\n".join(f"- {q}" for q in (open_questions or [])) or "none"
    user = f"""Recent transcript (oldest first; lines from "{s.bot_name}" are your own chat messages):
{history}

Agenda items whose update has NOT been given yet: {", ".join(pending_updates) or "none"}

Questions already sent to {s.user_name}, still waiting for an answer (do NOT escalate these again):
{waiting}

New utterance to decide on:
{latest.speaker}: {latest.text}"""
    decision = await structured(build_system_prompt(brief), user, Decision, effort="low", max_tokens=4000)
    return apply_guard(decision, brief)


def apply_guard(d: Decision, brief: MeetingBrief) -> Decision:
    """Hard safety rule in code: commitments need a matching ALLOW rule, else escalate."""
    allowed_ids = {r.id for r in brief.rules.allow}
    if d.action == Action.reply and d.is_commitment and d.allowed_by_rule_id not in allowed_ids:
        user = get_settings().user_name
        return d.model_copy(update={
            "action": Action.escalate,
            "reasoning": f"[guard] commitment without a valid allow rule. {d.reasoning}",
            "question_for_user": d.question_for_user or f"OK to say this on your behalf? \"{d.chat_message}\"",
            "proposed_reply": d.chat_message,
            "chat_message": f"Let me check that with {user}, one moment.",
        })
    return d
