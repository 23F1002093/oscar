"""Fixes from the 27 Nov live meeting: misheard names, duplicate escalations, leaving when asked."""
import asyncio

from app import session as session_mod
from app import store
from app.brain import should_consider, sounds_like_name
from app.config import get_settings
from app.models import Action, Decision, EscalationResult, MeetingBrief, Utterance


def test_misheard_names_match():
    for heard in ["nathic", "natix", "naitik", "naitiks", "Naitik"]:
        assert sounds_like_name(heard, "Naitik"), heard
    for other in ["naman", "next", "night", "tripti", "no"]:
        assert not sounds_like_name(other, "Naitik"), other


def test_oscar_responds_to_its_name(monkeypatch):
    monkeypatch.setattr(get_settings(), "user_name", "Naitik")
    brief = MeetingBrief(title="t")
    hit = lambda t: should_consider(Utterance(speaker="Naman", text=t), brief, [])  # noqa: E731
    for line in ["oscar what's the update", "okay oskar thanks", "oscars notes please"]:
        assert hit(line), line
    assert get_settings().bot_name == "Oscar (Naitik's AI assistant)"     # always discloses AI + whose


def test_live_lines_now_considered(monkeypatch):
    monkeypatch.setattr(get_settings(), "user_name", "Naitik")
    brief = MeetingBrief(title="t")
    hit = lambda t: should_consider(Utterance(speaker="Naman", text=t), brief, [])  # noqa: E731
    assert hit("anything from nathic side")
    assert hit("native assistance any update on the release date")
    assert hit("okay natix ais you can leave the")
    assert not hit("okay")


class FakeChat:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(text)


def _session(chat, escalator=None):
    mid = store.new_meeting(MeetingBrief(title="sec-test"))
    return session_mod.MeetingSession(mid, chat, escalator)


def _decision(**kw):
    base = dict(action=Action.ignore, reasoning="r", chat_message="", is_commitment=False)
    return Decision(**{**base, **kw})


def test_leave_when_asked(monkeypatch):
    async def fake_decide(*a, **k):
        return _decision(action=Action.reply, chat_message="Bye all!", leave_meeting=True)

    monkeypatch.setattr(session_mod, "decide", fake_decide)
    chat = FakeChat()
    s = _session(chat)
    left = []
    s.on_leave = lambda: left.append(True)
    asyncio.run(s.on_utterance(Utterance(speaker="P", text="assistant you can leave the call")))
    assert chat.sent == ["Bye all!"] and left == [True]
    # after leaving it stays quiet
    asyncio.run(s.on_utterance(Utterance(speaker="P", text="assistant are you still there?")))
    assert chat.sent == ["Bye all!"]


def test_open_questions_are_passed_to_the_brain(monkeypatch):
    seen = []

    class SlowEscalator:
        async def ask(self, *a):
            await asyncio.sleep(0.05)
            return EscalationResult(approved=True)

    async def fake_decide(brief, recent, latest, pending, open_questions=None):
        seen.append(list(open_questions or []))
        if latest.text.startswith("can the release"):
            return _decision(action=Action.escalate, chat_message="Checking.", question_for_user="Move release?")
        return _decision()

    monkeypatch.setattr(session_mod, "decide", fake_decide)

    async def run():
        s = _session(FakeChat(), SlowEscalator())
        await s.on_utterance(Utterance(speaker="P", text="can the release move to friday"))
        await s.on_utterance(Utterance(speaker="P", text="assistant this should come to your desk"))
        await s.wait_for_escalations()
        return s

    s = asyncio.run(run())
    assert seen[1] == ["Move release?"]          # the 2nd decision knows the 1st question is pending
    assert s.open_questions == []                # cleared once answered
