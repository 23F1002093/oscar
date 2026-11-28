"""Tests that run without any API keys."""
import asyncio

from app.brain import apply_guard, should_consider
from app.config import get_settings
from app.meeting.recall import parse_transcript_event
from app.models import Action, Decision, EscalationResult, MeetingBrief, Rule, Rules, Utterance

BRIEF = MeetingBrief(
    title="t",
    my_agenda_items=["Notifications service"],
    rules=Rules(allow=[Rule(id="small-tasks", text="ok small tasks")], deny=[Rule(id="no-budget", text="no")]),
)


def d(**kw) -> Decision:
    base = dict(action=Action.reply, reasoning="r", chat_message="Sure, will do.", is_commitment=False)
    return Decision(**{**base, **kw})


def test_guard_blocks_commitment_without_rule():
    out = apply_guard(d(is_commitment=True, allowed_by_rule_id=""), BRIEF)
    assert out.action == Action.escalate
    assert out.proposed_reply == "Sure, will do."


def test_guard_blocks_made_up_rule_id():
    out = apply_guard(d(is_commitment=True, allowed_by_rule_id="no-budget"), BRIEF)
    assert out.action == Action.escalate


def test_guard_allows_commitment_with_allow_rule():
    out = apply_guard(d(is_commitment=True, allowed_by_rule_id="small-tasks"), BRIEF)
    assert out.action == Action.reply


def test_guard_leaves_plain_facts_alone():
    assert apply_guard(d(), BRIEF).action == Action.reply


def test_trigger_filter():
    name = get_settings().user_name.split()[0]
    pending = BRIEF.my_agenda_items
    assert should_consider(Utterance(speaker="P", text=f"{name}, thoughts?"), BRIEF, pending)
    assert should_consider(Utterance(speaker="P", text="Assistant, any update"), BRIEF, pending)
    assert should_consider(Utterance(speaker="P", text="next is the notifications service"), BRIEF, pending)
    assert not should_consider(Utterance(speaker="P", text="I said the build passed."), BRIEF, pending)
    assert not should_consider(Utterance(speaker=get_settings().bot_name, text="Is it?"), BRIEF, pending)


def test_trigger_filter_on_unpunctuated_speech():
    """Real transcripts from the live test: lowercase, no question marks."""
    brief = BRIEF.model_copy(update={
        "talking_points": "Push notifications for Android are done (PR #142).",
        "background": "The notifications API returns 500 when a user has no device token. Fixed in PR #145.",
    })
    pending = brief.my_agenda_items
    hit = lambda t: should_consider(Utterance(speaker="P", text=t), brief, pending)  # noqa: E731
    assert hit("it is the 500 error for users without devices token fixed")   # notes overlap
    assert hit("is the android push merged yet")                               # spoken question
    assert hit("so what is the plan for the next release")                     # question word 2nd
    assert not hit("hello hello how are")                                      # too short to be a question
    assert not hit("moving on to the design screens now")                      # unrelated chatter


def test_parse_recall_transcript_event():
    payload = {"event": "transcript.data", "data": {"data": {
        "words": [{"text": "Hello"}, {"text": "everyone"}],
        "participant": {"id": 1, "name": "Priya"}}}}
    u = parse_transcript_event(payload)
    assert u.speaker == "Priya" and u.text == "Hello everyone"
    assert parse_transcript_event({"event": "transcript.partial_data"}) is None


def test_console_escalator_auto():
    from app.escalation.console import ConsoleEscalator
    r = asyncio.run(ConsoleEscalator("reject").ask("m", "q?", "p", 1))
    assert r == EscalationResult(approved=False)
