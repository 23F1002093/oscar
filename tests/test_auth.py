"""Server mode: password login protects the dashboard; webhooks stay reachable."""
import pytest
from fastapi.testclient import TestClient

from app import auth, store
from app.config import get_settings
from app.main import app
from app.models import MeetingBrief

SERVER = {"host": "pa.example.com", "x-forwarded-for": "203.0.113.9"}


@pytest.fixture
def server_mode(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "dashboard_password", "correct horse battery staple")
    monkeypatch.setattr(s, "session_secret", "test-secret")
    auth._failures.clear()
    yield
    auth._failures.clear()


def test_pages_need_login(server_mode):
    c = TestClient(app, headers=SERVER)
    r = c.get("/meetings/new", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/meetings/new"
    assert c.post("/meetings", data={"title": "x"}, follow_redirects=False).status_code == 401
    assert c.get("/login").status_code == 200
    assert c.get("/static/app.css").status_code == 200
    assert c.get("/healthz").json() == {"ok": True}


def test_wrong_then_right_password(server_mode):
    c = TestClient(app, headers=SERVER)
    assert c.post("/login", data={"password": "nope"}).status_code == 401
    r = c.post("/login", data={"password": "correct horse battery staple", "next": "/meetings/new"},
               follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/meetings/new"
    assert "httponly" in r.headers["set-cookie"].lower()
    assert c.get("/meetings/new").status_code == 200          # cookie now works
    c.post("/logout")
    assert c.get("/", follow_redirects=False).status_code == 303


def test_forged_or_expired_cookie_rejected(server_mode):
    c = TestClient(app, headers=SERVER)
    for bad in ["9999999999.deadbeef", "1.abc", "garbage", ""]:
        c.cookies.set(auth.COOKIE, bad)
        assert c.get("/", follow_redirects=False).status_code == 303, bad


def test_lockout_after_many_failures(server_mode):
    c = TestClient(app, headers=SERVER)
    for _ in range(auth.MAX_FAILURES):
        c.post("/login", data={"password": "wrong"})
    r = c.post("/login", data={"password": "correct horse battery staple"})
    assert r.status_code == 429                               # even the right password waits


def test_no_open_redirect(server_mode):
    c = TestClient(app, headers=SERVER)
    r = c.post("/login", data={"password": "correct horse battery staple", "next": "//evil.example"},
               follow_redirects=False)
    assert r.headers["location"] == "/"


def test_webhooks_still_work_in_server_mode(server_mode):
    mid = store.new_meeting(MeetingBrief(title="sec-test"))
    store.save_json(mid, "state.json", {"webhook_secret": "s3"})
    c = TestClient(app, headers=SERVER)
    assert c.post(f"/webhooks/recall/{mid}/s3", json={"event": "x"}).status_code == 200
    assert c.post(f"/webhooks/recall/{mid}/bad", json={"event": "x"}).status_code == 404


TRICKY = ["simple-password-123", "my pass #with hash", "it's a \"quote\" $HOME", "back\\slash and 'single'"]


@pytest.mark.parametrize("pw", TRICKY)
def test_hashed_password_login(monkeypatch, pw):
    """The server stores only a PBKDF2 hash; any characters work."""
    s = get_settings()
    monkeypatch.setattr(s, "dashboard_password", "")
    monkeypatch.setattr(s, "dashboard_password_hash", auth.hash_password(pw, iterations=1000))
    monkeypatch.setattr(s, "session_secret", "test-secret")
    auth._failures.clear()
    assert auth.login_enabled()
    c = TestClient(app, headers=SERVER)
    assert c.post("/login", data={"password": pw + "x"}).status_code == 401
    assert c.post("/login", data={"password": pw}, follow_redirects=False).status_code == 303
    auth._failures.clear()


def test_helper_hash_is_read_back_from_env_file(tmp_path, monkeypatch):
    """The line written by deploy/set-password.py parses back exactly, whatever the password."""
    import importlib.util
    from pydantic_settings import BaseSettings, SettingsConfigDict
    spec = importlib.util.spec_from_file_location("setpw", "deploy/set-password.py")
    setpw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setpw)
    env = tmp_path / ".env"
    env.write_text("SESSION_SECRET=abc\nDASHBOARD_PASSWORD=\n", encoding="utf-8")
    pw = "it's a \"quote\" $HOME #x"
    answers = iter([pw, pw])
    monkeypatch.setattr(setpw.getpass, "getpass", lambda prompt="": next(answers))
    monkeypatch.setattr(setpw.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(setpw.subprocess, "call", lambda *a, **k: 1)
    monkeypatch.setattr(setpw, "ENV", str(env))
    setpw.main()

    class S(BaseSettings):
        model_config = SettingsConfigDict(env_file=env, extra="ignore")
        dashboard_password: str = ""
        dashboard_password_hash: str = ""
    s = S()
    assert s.dashboard_password == "" and s.dashboard_password_hash.startswith("pbkdf2:600000:")
    monkeypatch.setattr(get_settings(), "dashboard_password", "")
    monkeypatch.setattr(get_settings(), "dashboard_password_hash", s.dashboard_password_hash)
    assert auth._matches(pw) and not auth._matches("wrong")
    assert pw not in env.read_text(encoding="utf-8")          # the password itself is never stored


def test_laptop_mode_unchanged():
    assert not auth.login_enabled()
    assert TestClient(app).get("/").status_code == 200                        # this computer: fine
    assert TestClient(app, headers=SERVER).get("/").status_code == 403         # via tunnel: blocked
    assert TestClient(app, headers=SERVER).get("/login").status_code == 403
