"""Google sign-in through the browser (works on a server). Uses temp files: the real token is untouched."""
import json
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.context import google
from app.main import app


@pytest.fixture
def fake_google(tmp_path, monkeypatch):
    secrets = tmp_path / "client.json"
    secrets.write_text(json.dumps({"web": {
        "client_id": "123.apps.googleusercontent.com", "client_secret": "x",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": ["http://testserver/auth/google/callback"]}}))
    monkeypatch.setattr(get_settings(), "google_client_secrets_file", str(secrets))
    monkeypatch.setattr(google, "TOKEN", tmp_path / "token.json")
    google._pending.clear()
    return tmp_path


def test_not_connected_shows_connect_button(fake_google):
    page = TestClient(app).get("/import/calendar").text
    assert "Connect your Google account" in page and 'href="/auth/google"' in page


def test_sign_in_redirects_to_google_with_our_callback(fake_google):
    r = TestClient(app).get("/auth/google", follow_redirects=False)
    assert r.status_code == 303
    url = urlparse(r.headers["location"])
    q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert q["redirect_uri"] == ["http://testserver/auth/google/callback"]
    assert q["access_type"] == ["offline"]
    assert "calendar.readonly" in q["scope"][0] and "gmail.readonly" in q["scope"][0]
    assert q["state"][0] in google._pending


def test_callback_with_unknown_state_is_rejected(fake_google):
    r = TestClient(app).get("/auth/google/callback?state=forged&code=abc")
    assert r.status_code == 400 and "expired or was already used" in r.text
    assert not google.TOKEN.exists()


def test_cancelled_sign_in(fake_google):
    r = TestClient(app).get("/auth/google/callback?error=access_denied")
    assert r.status_code == 400 and "cancelled" in r.text


def test_missing_client_file_explains(fake_google, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_secrets_file", str(fake_google / "nope.json"))
    r = TestClient(app).get("/auth/google")
    assert r.status_code == 400 and "Missing" in r.text


def test_gmail_search_without_google_gives_clear_error(fake_google):
    r = TestClient(app).post("/meetings", data={"title": "sec-test", "gmail_query": "x", "rules_yaml": ""})
    assert r.status_code == 400 and "Connect Google" in r.text
