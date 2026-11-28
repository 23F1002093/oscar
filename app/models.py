"""Data shapes shared across the app. The LLM output models double as structured-output schemas."""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


# ---------- Before the meeting ----------

class Rule(BaseModel):
    id: str
    text: str


class Rules(BaseModel):
    allow: list[Rule] = []
    deny: list[Rule] = []


class MeetingBrief(BaseModel):
    """Everything the agent knows going in."""
    title: str
    meeting_url: str = ""
    start_time: datetime | None = None
    attendees: list[str] = []
    agenda: str = ""
    previous_mom: str = ""
    talking_points: str = ""      # your updates / what you want said
    background: str = ""          # email threads, calendar description, extra docs
    my_agenda_items: list[str] = []  # agenda items you own; the agent gives your update when reached
    rules: Rules = Rules()


# ---------- During the meeting ----------

class Utterance(BaseModel):
    speaker: str
    text: str
    ts: datetime = Field(default_factory=datetime.now)


class Action(str, Enum):
    ignore = "ignore"
    reply = "reply"
    escalate = "escalate"


class Decision(BaseModel):
    """What the brain wants to do about the latest utterance."""
    action: Action
    reasoning: str = Field(description="One or two sentences on why.")
    chat_message: str = Field(
        default="",
        description="Message to post in meeting chat. For 'escalate', a short holding message.",
    )
    is_commitment: bool = Field(
        description="True if the reply agrees to a task, deadline, decision or anything binding on the user."
    )
    allowed_by_rule_id: str = Field(
        default="", description="If is_commitment, the id of the allow rule that permits it, else empty."
    )
    question_for_user: str = Field(
        default="", description="For 'escalate': the exact question to ask the user, with needed context."
    )
    proposed_reply: str = Field(
        default="", description="For 'escalate': the reply you'd post if the user approves. Empty if unsure."
    )
    leave_meeting: bool = Field(
        default=False, description="True only if someone asked the assistant to leave the meeting."
    )
    gave_update_for: str = Field(
        default="", description="If this reply gives the user's update for one of their agenda items, that item's exact name."
    )


class EscalationResult(BaseModel):
    approved: bool | None = None   # None = no answer in time
    reply_text: str = ""           # free-text answer, if any


class LogEntry(BaseModel):
    ts: datetime = Field(default_factory=datetime.now)
    kind: str                      # "utterance" | "decision" | "escalation" | "chat_sent"
    data: dict


# ---------- After the meeting ----------

class ActionItem(BaseModel):
    owner: str
    task: str
    due: str = Field(default="", description="Due date as said in the meeting, or empty.")


class Minutes(BaseModel):
    summary: str
    decisions: list[str]
    action_items: list[ActionItem]
    open_questions: list[str]


class PersonalBrief(BaseModel):
    asked_of_me: list[str] = Field(description="Things attendees asked of the user.")
    agent_committed: list[str] = Field(description="Commitments the agent made on the user's behalf, with rule ids.")
    pending_my_reply: list[str] = Field(description="Escalations the user didn't answer, or 'will follow up' items.")
    my_action_items: list[ActionItem]


class FollowUpEmail(BaseModel):
    subject: str
    body: str


class PostMeetingReport(BaseModel):
    minutes: Minutes
    personal_brief: PersonalBrief
    follow_up_email: FollowUpEmail
