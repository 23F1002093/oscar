"""Import meeting context from Google Calendar and Gmail (read-only).

Setup: Google Cloud Console -> project -> enable Calendar API + Gmail API -> OAuth consent screen ->
Credentials -> OAuth client ID -> download JSON to config/google_client_secret.json.
  - Laptop: a "Desktop app" client works.
  - Server: a "Web application" client with redirect URI https://<your-domain>/auth/google/callback.
Then click "Connect Google" in the dashboard. The token is saved in config/token_google.json.
"""
from __future__ import annotations

import base64
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from ..config import ROOT, get_settings
from ..models import MeetingBrief

SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
]
TOKEN = ROOT / "config" / "token_google.json"
MEETING_LINK = re.compile(r"https://(meet\.google\.com|[\w.]*zoom\.us|teams\.microsoft\.com|teams\.live\.com)/\S+")


class GoogleNotConnected(RuntimeError):
    pass


def connected() -> bool:
    return TOKEN.exists()


def _creds():
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if not TOKEN.exists():
        raise GoogleNotConnected("Google isn't connected yet.")
    creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds.valid:
        return creds
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError as e:
            # e.g. the 7-day expiry of apps in Google's "Testing" mode, or access revoked
            TOKEN.unlink(missing_ok=True)
            raise GoogleNotConnected(f"Google sign-in expired; connect again. ({e})") from e
        TOKEN.write_text(creds.to_json(), encoding="utf-8")
        return creds
    raise GoogleNotConnected("Google sign-in is invalid; connect again.")


# ---- Sign-in in the browser (works on a laptop and on a server) ----

_pending: dict[str, tuple[float, object]] = {}  # state -> (created, Flow); kept for 10 minutes


def start_sign_in(redirect_uri: str) -> str:
    """Returns the Google URL to send the user to."""
    from google_auth_oauthlib.flow import Flow

    if urlparse(redirect_uri).hostname in ("localhost", "127.0.0.1"):
        os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"  # plain http is fine for a local redirect only
    os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")
    secrets_file = ROOT / get_settings().google_client_secrets_file
    if not secrets_file.exists():
        raise GoogleNotConnected(f"Missing {secrets_file.name} in the config folder (see the README).")
    flow = Flow.from_client_secrets_file(str(secrets_file), SCOPES, redirect_uri=redirect_uri)
    url, state = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    now = time.time()
    for s, (t, _) in list(_pending.items()):
        if now - t > 600:
            _pending.pop(s, None)
    _pending[state] = (now, flow)
    return url


def finish_sign_in(state: str, code: str) -> None:
    item = _pending.pop(state, None)
    if item is None:
        raise GoogleNotConnected("This sign-in link expired or was already used. Try again.")
    flow = item[1]
    flow.fetch_token(code=code)
    TOKEN.write_text(flow.credentials.to_json(), encoding="utf-8")


def disconnect() -> None:
    TOKEN.unlink(missing_ok=True)


def _service(name: str, version: str):
    from googleapiclient.discovery import build
    return build(name, version, credentials=_creds(), cache_discovery=False)


def upcoming_events(max_results: int = 10, meetings_only: bool = True, scan: int = 250) -> list[dict]:
    """Next events from the primary calendar.

    meetings_only keeps events with a Meet/Zoom/Teams link, so reminders and repeating
    personal events don't crowd out real meetings. We scan ahead `scan` events to find them.
    """
    now = datetime.now(timezone.utc).isoformat()
    res = _service("calendar", "v3").events().list(
        calendarId="primary", timeMin=now, maxResults=scan, singleEvents=True, orderBy="startTime"
    ).execute()
    items = res.get("items", [])
    if meetings_only:
        items = [e for e in items if brief_from_event(e).meeting_url]
    return items[:max_results]


def get_event(event_id: str) -> dict:
    return _service("calendar", "v3").events().get(calendarId="primary", eventId=event_id).execute()


def brief_from_event(event: dict) -> MeetingBrief:
    desc = event.get("description", "") or ""
    link = event.get("hangoutLink", "")
    if not link:
        m = MEETING_LINK.search(desc + " " + (event.get("location") or ""))
        link = m.group(0) if m else ""
    start = event.get("start", {}).get("dateTime")
    return MeetingBrief(
        title=event.get("summary", "Untitled meeting"),
        meeting_url=link,
        start_time=datetime.fromisoformat(start) if start else None,
        attendees=[a.get("displayName") or a.get("email", "") for a in event.get("attendees", [])],
        agenda=desc,
        background=f"Calendar description:\n{desc}" if desc else "",
    )


def _plain_body(payload: dict) -> str:
    if payload.get("mimeType") == "text/plain" and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", "ignore")
    return "\n".join(_plain_body(p) for p in payload.get("parts", []) or [])


def email_threads(query: str, max_threads: int = 5, max_chars: int = 20000) -> str:
    """Gmail search (same syntax as the Gmail search box), e.g. 'subject:"Sprint review" newer_than:14d'."""
    gmail = _service("gmail", "v1")
    threads = gmail.users().threads().list(userId="me", q=query, maxResults=max_threads).execute().get("threads", [])
    out = []
    for t in threads:
        full = gmail.users().threads().get(userId="me", id=t["id"], format="full").execute()
        for msg in full.get("messages", []):
            headers = {h["name"]: h["value"] for h in msg["payload"].get("headers", [])}
            out.append(f"From: {headers.get('From')}\nDate: {headers.get('Date')}\n"
                       f"Subject: {headers.get('Subject')}\n\n{_plain_body(msg['payload']).strip()}\n")
    text = "\n---\n".join(out)
    if len(text) > max_chars:  # keep the brief a sensible size, and say so
        text = text[:max_chars] + f"\n[... email context truncated at {max_chars} characters ...]"
    return text
