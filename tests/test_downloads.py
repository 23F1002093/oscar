"""Downloading past meetings and reusing their minutes in the next meeting."""
from datetime import datetime

from fastapi.testclient import TestClient

from app import store
from app.main import app
from app.models import MeetingBrief

client = TestClient(app)
REPORT = """# Minutes: Old sync

## Summary
We met.

## Action items
- [ ] **Naitik**: ship it

---

# Your personal brief
private stuff

---

# Draft follow-up email
hello
"""


def _finished_meeting() -> str:
    mid = store.new_meeting(MeetingBrief(title="sec-test Old sync", start_time=datetime(2026, 11, 20, 10, 0)))
    d = store.get_settings().data_dir / "meetings" / mid
    (d / "report.md").write_text(REPORT, encoding="utf-8")
    (d / "transcript.md").write_text("**P** (10:00:00): hi", encoding="utf-8")
    return mid


def test_download_minutes_only_has_minutes():
    mid = _finished_meeting()
    r = client.get(f"/meetings/{mid}/download/minutes")
    assert r.status_code == 200
    assert "ship it" in r.text and "private stuff" not in r.text and "Draft follow-up" not in r.text
    assert 'filename="2026-11-20-sec-test-old-sync-minutes.md"' in r.headers["content-disposition"]


def test_download_report_and_transcript():
    mid = _finished_meeting()
    assert "private stuff" in client.get(f"/meetings/{mid}/download/report").text
    assert "hi" in client.get(f"/meetings/{mid}/download/transcript").text
    assert client.get(f"/meetings/{mid}/download/secrets").status_code == 404


def test_download_blocked_through_tunnel():
    mid = _finished_meeting()
    r = client.get(f"/meetings/{mid}/download/minutes", headers={"host": "abc.ngrok-free.app"})
    assert r.status_code == 403


def test_pick_previous_meeting_fills_previous_minutes_once():
    old = _finished_meeting()
    new = store.new_meeting(MeetingBrief(title="sec-test New sync"))
    form = {"previous_meeting_id": old, "rules_yaml": "allow: []\ndeny: []"}
    client.post(f"/meetings/{new}/edit", data=form, follow_redirects=False)
    first = store.load_brief(new).previous_mom
    assert "From the previous meeting (20 Nov 2026)" in first and "ship it" in first
    assert "private stuff" not in first
    # saving again with the text already in the box doesn't duplicate it
    client.post(f"/meetings/{new}/edit", data={**form, "previous_mom": first}, follow_redirects=False)
    assert store.load_brief(new).previous_mom.count("ship it") == 1


def test_new_meeting_form_lists_past_meetings():
    old = _finished_meeting()
    assert f'value="{old}"' in client.get("/meetings/new").text            # picker on the new-meeting form
    assert f"/meetings/{old}/download/minutes" in client.get("/").text     # download link in the list


def test_pages_render_and_escape_untrusted_text():
    mid = _finished_meeting()
    store.append_log(mid, store.LogEntry(kind="utterance", data={
        "speaker": "Eve", "text": "<script>alert(1)</script>", "ts": "2026-11-20T10:00:00"}))
    d = store.get_settings().data_dir / "meetings" / mid
    (d / "transcript.md").write_text("**Eve** (10:00:00): <img src=x onerror=alert(1)>", encoding="utf-8")
    page = client.get(f"/meetings/{mid}").text
    assert "<script>alert(1)" not in page and "<img src=x" not in page
    assert "Report ready" in page and 'class="task"' in page              # badge + checkbox action items
    for url in ["/", "/meetings/new", "/static/app.css", "/static/app.js"]:
        assert client.get(url).status_code == 200, url
