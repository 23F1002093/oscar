"""Scheduled bots: wait for the bot to be in the call, end automatically, allow edits until joining."""
import asyncio

from app import main, store
from app.meeting import recall
from app.models import MeetingBrief


class FakeChat:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(text)


def _meeting(status: str) -> str:
    mid = store.new_meeting(MeetingBrief(title="sec-test", talking_points="old"))
    store.save_json(mid, "state.json", {"bot_id": "b1", "status": status, "webhook_secret": "s"})
    return mid


def _run_watch(monkeypatch, statuses: list[str]):
    """Run _watch_bot against a fake sequence of Recall statuses; returns (session, chat, ended)."""
    it = iter(statuses)

    async def fake_status(_):
        return next(it)

    ended = []

    async def fake_end(mid):
        ended.append(mid)
        main.sessions.pop(mid, None)

    monkeypatch.setattr(recall, "bot_status", fake_status)
    monkeypatch.setattr(main, "end_meeting", fake_end)
    mid = _meeting("joining")
    chat = FakeChat()
    session = main.MeetingSession(mid, chat, None)
    main.sessions[mid] = session
    try:
        asyncio.run(main._watch_bot(mid, session, "b1", poll_seconds=0.001))
    finally:
        main.sessions.pop(mid, None)
    return mid, session, chat, ended


def test_intro_waits_until_in_call_then_auto_ends(monkeypatch):
    mid, session, chat, ended = _run_watch(
        monkeypatch, ["", "", "joining_call", "in_waiting_room", "in_call_recording", "in_call_recording", "done"])
    assert session.started and len(chat.sent) == 1          # exactly one intro, only after joining
    assert store.load_json(mid, "state.json")["status"] == "in call"
    assert ended == [mid]                                     # report written when the call ended


def test_bot_that_never_joins_is_not_summarized(monkeypatch):
    mid, session, chat, ended = _run_watch(monkeypatch, ["joining_call", "fatal"])
    assert chat.sent == [] and not session.started and ended == []
    assert store.load_json(mid, "state.json")["status"] == "bot fatal"


def test_edit_allowed_while_scheduled_and_picked_up():
    from fastapi.testclient import TestClient
    mid = _meeting("joining")
    session = main.MeetingSession(mid, FakeChat(), None)
    main.sessions[mid] = session
    try:
        r = TestClient(main.app).post(f"/meetings/{mid}/edit", data={
            "talking_points": "new", "rules_yaml": "allow: []\ndeny: []"}, follow_redirects=False)
        assert r.status_code == 303
        assert session.brief.talking_points == "new"          # the scheduled session sees the edit
        session.started = True
        r = TestClient(main.app).post(f"/meetings/{mid}/edit", data={"rules_yaml": ""}, follow_redirects=False)
        assert r.status_code == 400                           # locked once the bot is in the call
    finally:
        main.sessions.pop(mid, None)
