"""Turning Google Calendar events into meeting briefs (no Google account needed)."""
from app.context.google import brief_from_event


def test_meet_link_from_conference():
    b = brief_from_event({
        "summary": "Sprint review", "hangoutLink": "https://meet.google.com/abc-defg-hij",
        "start": {"dateTime": "2026-12-01T10:00:00+05:30"},
        "attendees": [{"email": "a@x.com", "displayName": "Priya"}, {"email": "b@x.com"}],
        "description": "1. Demo\n2. Planning",
    })
    assert b.meeting_url == "https://meet.google.com/abc-defg-hij"
    assert b.attendees == ["Priya", "b@x.com"]
    assert "Planning" in b.agenda
    assert b.start_time.hour == 10


def test_zoom_link_in_description():
    b = brief_from_event({"summary": "Client call", "description": "Join: https://us02web.zoom.us/j/123456 thanks"})
    assert b.meeting_url == "https://us02web.zoom.us/j/123456"


def test_reminder_without_link():
    b = brief_from_event({"summary": "NOTE DOWN THE METER READING", "start": {"date": "2026-12-07"}})
    assert b.meeting_url == "" and b.start_time is None
