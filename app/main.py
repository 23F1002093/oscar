"""Web app: prepare meetings, send the bot, receive the live transcript, view reports.

Run:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from urllib.parse import quote

import yaml
from fastapi import FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import auth, store, ui
from .config import ROOT, get_settings
from .escalation.console import ConsoleEscalator
from .meeting import recall
from .models import MeetingBrief, Rules
from .session import MeetingSession

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
templates = Jinja2Templates(directory=ROOT / "app" / "templates")
templates.env.globals["app_status"] = lambda: ui.connection_status(escalator)
# ?v=<file time> so browsers fetch the new CSS/JS after every update instead of a cached copy
templates.env.globals["asset_v"] = lambda name: int((ROOT / "app" / "static" / name).stat().st_mtime)

escalator = None
sessions: dict[str, MeetingSession] = {}
_bg: set[asyncio.Task] = set()


@asynccontextmanager
async def lifespan(_: FastAPI):
    global escalator
    s = get_settings()
    if s.discord_bot_token and s.discord_user_id:
        from .escalation.discord_bot import DiscordEscalator
        escalator = DiscordEscalator(s.discord_bot_token, s.discord_user_id)
        await escalator.start()
    else:
        logging.warning("Discord not configured: escalations will be asked in this terminal.")
        escalator = ConsoleEscalator()
    _restore_sessions()
    yield


app = FastAPI(title="Oscar", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")

@app.exception_handler(store.UnknownMeeting)
async def unknown_meeting(_: Request, __: store.UnknownMeeting):
    return HTMLResponse("Meeting not found", status_code=404)


@app.middleware("http")
async def protect_dashboard(request: Request, call_next):
    """Webhooks are public (each has its own secret). Everything else is the private dashboard:
    - server mode (DASHBOARD_PASSWORD set): needs a login cookie;
    - laptop mode: only this computer, since ngrok makes the server public."""
    path = request.url.path
    if path.startswith(auth.PUBLIC_PATHS):
        if path.startswith("/login") and not auth.login_enabled() and not auth.is_local(request):
            return HTMLResponse("Not available", status_code=403)
        return await call_next(request)
    if auth.login_enabled():
        if not auth.valid_cookie(request.cookies.get(auth.COOKIE)):
            if request.method == "GET":
                return RedirectResponse(f"/login?next={quote(path)}", status_code=303)
            return HTMLResponse("Please sign in", status_code=401)
    elif not auth.is_local(request):
        return HTMLResponse("Not available", status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, next: str = "/"):
    if not auth.login_enabled():
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "login.html", {"next": _safe_next(next), "error": ""})


@app.post("/login")
async def login(request: Request, password: str = Form(""), next: str = Form("/")):
    if not auth.login_enabled():
        return RedirectResponse("/", status_code=303)
    ip = auth.client_ip(request)
    if auth.too_many_failures(ip):
        return templates.TemplateResponse(request, "login.html", {
            "next": _safe_next(next), "error": "Too many attempts. Try again in 15 minutes."}, status_code=429)
    if not auth.check_password(ip, password):
        await asyncio.sleep(1)  # slow down guessing
        return templates.TemplateResponse(request, "login.html", {
            "next": _safe_next(next), "error": "Wrong password."}, status_code=401)
    resp = RedirectResponse(_safe_next(next), status_code=303)
    resp.set_cookie(auth.COOKIE, auth.make_cookie(), max_age=get_settings().session_days * 86400,
                    httponly=True, samesite="lax", secure=auth.cookie_secure())
    return resp


@app.post("/logout")
async def logout():
    resp = RedirectResponse("/login" if auth.login_enabled() else "/", status_code=303)
    resp.delete_cookie(auth.COOKIE)
    return resp


def _safe_next(next_url: str) -> str:
    """Only redirect to our own pages after login (no open redirects)."""
    return next_url if next_url.startswith("/") and not next_url.startswith("//") else "/"


def _bg_task(coro) -> None:
    t = asyncio.create_task(coro)
    _bg.add(t)
    t.add_done_callback(_bg.discard)


async def _read_upload(f: UploadFile | None) -> str:
    if f is None or not f.filename:
        return ""
    return (await f.read()).decode("utf-8", "ignore")


async def _gmail_context(query: str) -> str:
    """Related email threads for the brief, or a clear error if Google isn't connected."""
    if not query.strip():
        return ""
    from .context.google import GoogleNotConnected, email_threads
    try:
        return "\n\n=== Related email threads ===\n" + await asyncio.to_thread(email_threads, query)
    except GoogleNotConnected as e:
        raise HTTPException(400, f"{e} Connect Google from the sidebar, then try again.")


# ---------------- pages ----------------

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    rows, counts = ui.meeting_rows(sessions)
    return templates.TemplateResponse(request, "index.html", {"rows": rows, "counts": counts})


@app.get("/meetings/new", response_class=HTMLResponse)
async def new_meeting_page(request: Request):
    return templates.TemplateResponse(request, "new.html", {
        "past_reports": store.meetings_with_reports(),
        "rules_yaml": yaml.safe_dump(store.load_default_rules().model_dump(), sort_keys=False),
    })


@app.post("/meetings")
async def create_meeting(
    title: str = Form(...),
    meeting_url: str = Form(""),
    start_time: str = Form(""),
    attendees: str = Form(""),
    agenda: str = Form(""),
    previous_mom: str = Form(""),
    previous_mom_file: UploadFile | None = None,
    previous_meeting_id: str = Form(""),
    talking_points: str = Form(""),
    background: str = Form(""),
    background_file: UploadFile | None = None,
    my_agenda_items: str = Form(""),
    rules_yaml: str = Form(""),
    gmail_query: str = Form(""),
):
    try:
        rules = Rules.model_validate(yaml.safe_load(rules_yaml) or {})
    except Exception as e:
        raise HTTPException(400, f"Rules YAML is invalid: {e}")

    bg = "\n\n".join(x for x in [background, await _read_upload(background_file)] if x)
    bg += await _gmail_context(gmail_query)

    brief = MeetingBrief(
        title=title,
        meeting_url=meeting_url.strip(),
        start_time=datetime.fromisoformat(start_time) if start_time else None,
        attendees=[a.strip() for a in attendees.split(",") if a.strip()],
        agenda=agenda,
        previous_mom=await _combine_previous(previous_meeting_id, previous_mom, previous_mom_file),
        talking_points=talking_points,
        background=bg,
        my_agenda_items=[i.strip() for i in my_agenda_items.splitlines() if i.strip()],
        rules=rules,
    )
    return RedirectResponse(f"/meetings/{store.new_meeting(brief)}", status_code=303)


@app.get("/auth/google")
async def google_sign_in(request: Request):
    from .context import google
    redirect_uri = str(request.url_for("google_callback"))
    try:
        return RedirectResponse(google.start_sign_in(redirect_uri), status_code=303)
    except google.GoogleNotConnected as e:
        return templates.TemplateResponse(request, "calendar.html", {"briefs": [], "error": str(e)}, status_code=400)


@app.get("/auth/google/callback", name="google_callback")
async def google_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    from .context import google
    try:
        if error or not code:
            raise google.GoogleNotConnected(f"Google sign-in was cancelled ({error or 'no code'}).")
        await asyncio.to_thread(google.finish_sign_in, state, code)
    except Exception as e:
        logging.warning("google sign-in failed: %s", e)
        return templates.TemplateResponse(request, "calendar.html", {
            "briefs": [], "error": f"Google sign-in didn't complete: {e}"}, status_code=400)
    return RedirectResponse("/import/calendar", status_code=303)


@app.post("/auth/google/disconnect")
async def google_disconnect():
    from .context import google
    google.disconnect()
    return RedirectResponse("/import/calendar", status_code=303)


@app.get("/import/calendar", response_class=HTMLResponse)
async def import_calendar(request: Request):
    from .context.google import GoogleNotConnected, brief_from_event, connected, upcoming_events
    if not connected():
        return templates.TemplateResponse(request, "calendar.html", {"briefs": [], "error": "", "not_connected": True})
    error = ""
    try:
        events = await asyncio.to_thread(upcoming_events)
    except GoogleNotConnected as e:
        return templates.TemplateResponse(request, "calendar.html", {
            "briefs": [], "error": str(e), "not_connected": True})
    except Exception as e:
        logging.warning("calendar import failed: %s", e)
        events, error = [], f"Couldn't read your Google Calendar: {e}"
    briefs = [(e["id"], brief_from_event(e)) for e in events]
    return templates.TemplateResponse(request, "calendar.html", {"briefs": briefs, "error": error, "connected": True})


@app.post("/import/calendar/{event_id}")
async def import_event(event_id: str):
    from .context.google import brief_from_event, get_event
    try:
        ev = await asyncio.to_thread(get_event, event_id)
    except Exception:
        raise HTTPException(404, "Event not found")
    brief = brief_from_event(ev)
    brief.rules = store.load_default_rules()
    return RedirectResponse(f"/meetings/{store.new_meeting(brief)}", status_code=303)


@app.get("/meetings/{meeting_id}", response_class=HTMLResponse)
async def meeting_page(request: Request, meeting_id: str):
    brief = store.load_brief(meeting_id)
    live = meeting_id in sessions
    started = live and sessions[meeting_id].started
    status = ui.status_of(meeting_id, live, started)
    report = ui.report_sections(meeting_id)
    return templates.TemplateResponse(request, "meeting.html", {
        "id": meeting_id,
        "brief": brief,
        "status": status,
        "live": live,
        "started": started,
        "editable": not started and report is None and status["key"] not in ("working", "failed"),
        "rules_yaml": yaml.safe_dump(brief.rules.model_dump(), sort_keys=False),
        "past_reports": [m for m in store.meetings_with_reports() if m[0] != meeting_id],
        "report": report,
        "transcript": ui.transcript_html(meeting_id),
        "timeline": ui.timeline(meeting_id),
    })


@app.post("/meetings/{meeting_id}/edit")
async def edit_meeting(
    meeting_id: str,
    agenda: str = Form(""),
    my_agenda_items: str = Form(""),
    talking_points: str = Form(""),
    previous_mom: str = Form(""),
    previous_mom_file: UploadFile | None = None,
    previous_meeting_id: str = Form(""),
    background: str = Form(""),
    background_file: UploadFile | None = None,
    gmail_query: str = Form(""),
    rules_yaml: str = Form(""),
):
    if meeting_id in sessions and sessions[meeting_id].started:
        raise HTTPException(400, "Can't edit a meeting while the assistant is in it.")
    try:
        rules = Rules.model_validate(yaml.safe_load(rules_yaml) or {})
    except Exception as e:
        raise HTTPException(400, f"Rules YAML is invalid: {e}")
    brief = store.load_brief(meeting_id)
    bg = "\n\n".join(x for x in [background, await _read_upload(background_file)] if x)
    bg += await _gmail_context(gmail_query)
    brief = brief.model_copy(update={
        "agenda": agenda,
        "my_agenda_items": [i.strip() for i in my_agenda_items.splitlines() if i.strip()],
        "talking_points": talking_points,
        "previous_mom": await _combine_previous(previous_meeting_id, previous_mom, previous_mom_file),
        "background": bg,
        "rules": rules,
    })
    store.save_brief(meeting_id, brief)
    if meeting_id in sessions:  # scheduled but not joined yet: use the new brief
        sessions[meeting_id].reload_brief()
    return RedirectResponse(f"/meetings/{meeting_id}", status_code=303)


DOWNLOADS = {
    "minutes": store.load_minutes_md,      # summary, decisions, action items: share or reuse next time
    "report": store.load_report_md,        # minutes + personal brief + follow-up email draft
    "transcript": store.load_transcript_md,
}


@app.get("/meetings/{meeting_id}/download/{kind}")
async def download(meeting_id: str, kind: str):
    if kind not in DOWNLOADS:
        raise HTTPException(404)
    text = DOWNLOADS[kind](meeting_id)
    if text is None:
        raise HTTPException(404, "No report yet for this meeting.")
    brief = store.load_brief(meeting_id)
    date = (brief.start_time or datetime.now()).strftime("%Y-%m-%d")
    slug = re.sub(r"[^a-z0-9]+", "-", brief.title.lower()).strip("-")[:50] or meeting_id
    return Response(text, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{date}-{slug}-{kind}.md"'})


async def _combine_previous(previous_meeting_id: str, typed: str, upload: UploadFile | None) -> str:
    """Previous minutes = picked earlier meeting (if any) + typed text + uploaded file, without duplicates."""
    parts = []
    picked = previous_minutes_text(previous_meeting_id) if previous_meeting_id else ""
    if picked and picked.strip() not in typed:
        parts.append(picked)
    parts += [typed, await _read_upload(upload)]
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


def previous_minutes_text(meeting_id: str) -> str:
    """Minutes of an earlier meeting, labelled, for the 'previous minutes' field."""
    minutes = store.load_minutes_md(meeting_id)
    if not minutes:
        return ""
    when = next((d for m, _, d in store.meetings_with_reports() if m == meeting_id), "")
    return f"=== From the previous meeting ({when}) ===\n{minutes}"


# ---------------- meeting lifecycle ----------------

@app.post("/meetings/{meeting_id}/join")
async def join(meeting_id: str):
    brief = store.load_brief(meeting_id)
    if not brief.meeting_url:
        raise HTTPException(400, "This meeting has no meeting URL.")
    secret = secrets.token_urlsafe(24)
    bot_id = await recall.create_bot(brief.meeting_url, meeting_id, secret, brief.start_time)
    store.save_json(meeting_id, "state.json", {"bot_id": bot_id, "status": "joining", "webhook_secret": secret})
    _attach_session(meeting_id, bot_id)
    return RedirectResponse(f"/meetings/{meeting_id}", status_code=303)


def _attach_session(meeting_id: str, bot_id: str) -> MeetingSession:
    session = MeetingSession(meeting_id, recall.RecallChat(bot_id), escalator)
    session.on_leave = lambda: _bg_task(end_meeting(meeting_id))  # someone asked the bot to leave
    sessions[meeting_id] = session
    _bg_task(_watch_bot(meeting_id, session, bot_id))
    return session


async def _watch_bot(meeting_id: str, session: MeetingSession, bot_id: str,
                     poll_seconds: float = 15, max_hours: float = 12) -> None:
    """Follow the bot's status with Recall:
    - once it's in the call (it may be scheduled hours ahead, or wait in the lobby), post the intro;
    - when the call ends (host ended it, or the bot was removed), write the report automatically."""
    for _ in range(int(max_hours * 3600 / poll_seconds)):
        if sessions.get(meeting_id) is not session:
            return  # the meeting was already ended
        try:
            status = await recall.bot_status(bot_id)
        except Exception as e:
            logging.warning("status check failed: %s", e)
            status = ""
        if status in recall.IN_CALL and not session.started:
            try:
                await session.start()
                store.save_json(meeting_id, "state.json",
                                {**store.load_json(meeting_id, "state.json"), "status": "in call"})
            except Exception as e:
                logging.warning("intro failed, retrying: %s", e)
        elif status in recall.FINISHED:
            logging.info("bot for %s has left the call (%s)", meeting_id, status)
            if session.started:
                await end_meeting(meeting_id)
            else:
                sessions.pop(meeting_id, None)
                store.save_json(meeting_id, "state.json",
                                {**store.load_json(meeting_id, "state.json"), "status": f"bot {status}"})
            return
        await asyncio.sleep(poll_seconds)


def _restore_sessions() -> None:
    """After a restart, reattach meetings whose bot was scheduled or in a call."""
    for meeting_id, _ in store.list_meetings():
        st = store.load_json(meeting_id, "state.json")
        if st.get("bot_id") and st.get("status") in {"joining", "in call"}:
            session = _attach_session(meeting_id, st["bot_id"])
            if st["status"] == "in call":
                session.started = True  # don't introduce itself twice
            logging.info("restored meeting %s (%s)", meeting_id, st["status"])


@app.post("/webhooks/recall/{meeting_id}/{secret}")
async def recall_webhook(meeting_id: str, secret: str, request: Request):
    expected = store.load_json(meeting_id, "state.json").get("webhook_secret", "")
    if not expected or not secrets.compare_digest(secret, expected):
        raise HTTPException(404)
    session = sessions.get(meeting_id)
    u = recall.parse_transcript_event(await request.json())
    if session and u:
        _bg_task(session.on_utterance(u))  # respond to Recall immediately
    return {"ok": True}


@app.post("/meetings/{meeting_id}/end")
async def end(meeting_id: str):
    await end_meeting(meeting_id)
    return RedirectResponse(f"/meetings/{meeting_id}", status_code=303)


async def end_meeting(meeting_id: str) -> None:
    """Relay pending answers, leave the call, write the report. Safe to call more than once."""
    session = sessions.pop(meeting_id, None)
    state = store.load_json(meeting_id, "state.json")
    if state.get("status") in {"summarizing", "done"}:
        return
    if session:
        # Relay any answers still coming from Discord before the bot leaves the call.
        await session.wait_for_escalations()
    if state.get("bot_id"):
        try:
            await recall.leave(state["bot_id"])
        except Exception as e:
            logging.info("leave: %s (the bot may already be out of the call)", e)
    store.save_json(meeting_id, "state.json", {**state, "status": "summarizing"})
    if session:
        await session.finish()
    else:
        from .summarizer import summarize
        await summarize(meeting_id)
    store.save_json(meeting_id, "state.json", {**state, "status": "done"})
    logging.info("report ready for %s", meeting_id)
