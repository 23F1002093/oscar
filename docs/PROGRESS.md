# Progress log

_Last updated: 28 Nov 2026_

## Milestones
- **M1 Simulator**: `python scripts\simulate.py` replays a sample meeting with the LLM. ✅
- **M2 Discord escalation**: the bot DMs Approve / Reject / Reply. ✅
- **M3 Real meetings**: Recall.ai bot in Google Meet; two live tests passed. ✅
- **M4 Google Calendar + Gmail import** (read-only); calendar shows only events with a meeting link. ✅
- **UI**: sidebar dashboard, status badges, formatted reports in tabs, meeting timeline, light/dark mode. ✅
- **Deployment**: running on a small cloud VM (Azure for Students) behind Caddy HTTPS, as a systemd service,
  with password login (stored as a PBKDF2 hash) and a read-only GitHub deploy key. See `deploy/DEPLOY.md`. ✅

## Fixes from live testing
- Empty values in `.env` crashed settings → `env_ignore_empty=True`.
- "Approved" escalation with no drafted reply said "couldn't reach" → now "has seen this and will follow up".
- Bot left the call before relaying late Discord answers → ending a meeting waits for open escalations first.
- Live speech has no `?` → trigger filter also uses question words and keywords from your notes.
- Misheard names ("nathic", "natix") → names that sound like the user's (or "Oscar") count.
- Two Discord questions for one topic → the agent sees questions already waiting for an answer.
- Bot ignored "you can leave" → it says goodbye and leaves; the report is written when the call ends.
- Imported meetings had no way to add talking points → edit form, editable until the bot joins.
- Scheduled bots are restored after a restart; the intro is posted only once the bot is in the call.
- Passwords with quotes were misread from `.env` → only a PBKDF2 hash is stored.

## Next
1. Live meeting test on the server (Recall → server webhook, no tunnel).
2. Before Google's 7-day "Testing" sign-in expires: add a Web application OAuth client (`deploy/DEPLOY.md`, step 3).
3. Stretch: an evaluation set of tricky meeting moments, voice (TTS), live-updating dashboard.

## Running locally (laptop)
Double-click **Oscar** on the desktop (runs `start-oscar.cmd`): it opens the tunnel and app windows and the
dashboard. Keep both windows open until the meeting is over; close them to stop. Never run the laptop copy and
the server at the same time (both would answer on Discord).

Server-specific details (address, SSH) are kept in `docs/SERVER.local.md`, which is not committed.
