"""The dashboard must only be reachable locally, and webhooks need the per-meeting secret."""
from fastapi.testclient import TestClient

from app import store
from app.main import app
from app.models import MeetingBrief

# No `with` block: skips app startup, so Discord isn't contacted during tests.
client = TestClient(app)
PAYLOAD = {"event": "transcript.data", "data": {"data": {"words": [{"text": "hi"}], "participant": {"name": "P"}}}}


def _meeting(secret: str) -> str:
    mid = store.new_meeting(MeetingBrief(title="sec-test"))
    store.save_json(mid, "state.json", {"webhook_secret": secret})
    return mid


def test_dashboard_works_locally():
    assert client.get("/").status_code == 200


def test_dashboard_blocked_through_tunnel():
    r = client.get("/", headers={"host": "abc.ngrok-free.app", "x-forwarded-for": "1.2.3.4"})
    assert r.status_code == 403


def test_join_blocked_through_tunnel():
    r = client.post("/meetings/x/join", headers={"host": "abc.ngrok-free.app"})
    assert r.status_code == 403


def test_edit_brief_saves_talking_points():
    mid = _meeting("s")
    r = client.post(f"/meetings/{mid}/edit", data={
        "agenda": "1. Demo", "my_agenda_items": "Status\n", "talking_points": "All done.",
        "rules_yaml": "allow:\n  - id: a\n    text: ok\ndeny: []",
    }, follow_redirects=False)
    assert r.status_code == 303
    b = store.load_brief(mid)
    assert b.talking_points == "All done." and b.my_agenda_items == ["Status"] and b.rules.allow[0].id == "a"
    assert client.get(f"/meetings/{mid}").status_code == 200


def test_edit_blocked_through_tunnel():
    r = client.post("/meetings/x/edit", headers={"host": "abc.ngrok-free.app"})
    assert r.status_code == 403


def test_unknown_meeting_ids_create_nothing():
    root = store.get_settings().data_dir / "meetings"
    before = sorted(p.name for p in root.iterdir())
    for bad in ["none", "deadbeef", "..", "%2e%2e"]:
        r = client.post(f"/webhooks/recall/{bad}/x", json=PAYLOAD, headers={"host": "abc.ngrok-free.app"})
        assert r.status_code == 404, bad
        assert client.get(f"/meetings/{bad}/download/minutes").status_code == 404, bad
    assert sorted(p.name for p in root.iterdir()) == before


def test_webhook_rejects_wrong_secret():
    mid = _meeting("right-secret")
    r = client.post(f"/webhooks/recall/{mid}/wrong", json=PAYLOAD, headers={"host": "abc.ngrok-free.app"})
    assert r.status_code == 404


def test_webhook_accepts_right_secret_through_tunnel():
    mid = _meeting("right-secret")
    r = client.post(f"/webhooks/recall/{mid}/right-secret", json=PAYLOAD,
                    headers={"host": "abc.ngrok-free.app", "x-forwarded-for": "1.2.3.4"})
    assert r.status_code == 200
