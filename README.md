<p align="center"><img src="app/static/oscar-logo.svg" width="96" alt="Oscar logo"></p>

<h1 align="center">Oscar</h1>
<p align="center"><em>Show up without showing up.</em></p>

Oscar is an AI assistant that attends meetings for you, openly as **"Oscar (&lt;your name&gt;'s AI assistant)"**.

- **Before:** you give it the agenda, previous minutes, your talking points, related emails, and **rules** for what it may agree to.
- **During:** it joins Google Meet, Zoom or Teams (via [Recall.ai](https://recall.ai)), follows the live transcript, answers questions in the meeting chat from your notes, gives your update when your agenda item comes up, and **DMs you on Discord** (Approve / Reject / Reply) before committing to anything your rules don't allow.
- **After:** you get minutes with action items, a personal brief (what was asked of you, what it agreed to, what's waiting on you), the full transcript, and a draft follow-up email.

The full design is in [docs/SPEC.md](docs/SPEC.md).

## How it decides

```
utterance ─► trigger filter ─► LLM (structured Decision) ─► safety guard ─► ignore | reply in chat | escalate to you
             (your name, a        brief + rules + last 30          commitment without a
              question, your      lines of transcript              valid ALLOW rule → escalate
              agenda item)
```

The guard is code, not only a prompt instruction, so the model can't talk itself into a commitment
(see `apply_guard` in [app/brain.py](app/brain.py) and the tests in [tests/test_offline.py](tests/test_offline.py)).

## Project layout

```
app/
  main.py              FastAPI dashboard + Recall webhook
  session.py           One live meeting: utterance → decision → chat / escalation
  brain.py             Trigger filter, LLM prompt, safety guard
  summarizer.py        Minutes, personal brief, follow-up email
  llm.py               LLM structured-output helper (prompt caching, refusal fallback)
  models.py            Pydantic models (also the LLM output schemas)
  store.py             data/meetings/<id>/  brief.json, log.jsonl, report.md, transcript.md
  meeting/recall.py    Recall.ai bot: create, chat, leave, parse transcript webhooks
  meeting/simulator.py Replay a transcript file instead of a real meeting
  escalation/discord_bot.py   DM with Approve / Reject / Reply buttons
  escalation/console.py       Terminal fallback
  context/google.py    Google Calendar events + Gmail threads → brief
config/rules.example.yaml     Default allow/deny rules
samples/                      Demo brief + transcript (a sprint review)
scripts/simulate.py           Run the whole flow offline
tests/test_offline.py         Tests that need no API keys
```

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\Activate.ps1
```
```powershell
pip install -r requirements.txt pytest
```
```powershell
Copy-Item .env.example .env; Copy-Item config\rules.example.yaml config\rules.yaml
```

Then edit `.env`: set `ANTHROPIC_API_KEY` (your LLM API key) and `USER_NAME`.

> If `python -m venv` fails with an `ensurepip` error, the folder path is probably too long for the
> Microsoft Store Python. Move the project somewhere short like `D:\oscar`, or install Python from python.org.

## Deploying to a server

See **[deploy/DEPLOY.md](deploy/DEPLOY.md)**: a VPS with HTTPS (Caddy), password login, a system service
that restarts automatically, and Google sign-in through the browser. On the server no ngrok is needed.

## Everyday use (after setup)

Double-click **Oscar** on your desktop (or `start-oscar.cmd` in this folder). It:
1. starts the ngrok tunnel and the app in two windows,
2. opens the dashboard at http://localhost:8000.

Then import a meeting from Google Calendar (or fill in the form), add your talking points, and click
**Send assistant to the meeting**. The bot joins at the meeting's start time; when the call ends, the report
is written automatically.

- Keep both windows open and the computer awake until your meetings are over.
- To stop, close both windows. If you start it again later, scheduled meetings are picked up automatically.
- Double-clicking while it's already running just opens the dashboard.

**Past meetings.** Each finished meeting has download buttons: **Minutes** (summary, decisions, action items:
the part to share), **Full report** (adds your personal brief and the email draft) and **Transcript**.
To carry them into the next meeting, pick the earlier meeting in **Previous minutes → "Use minutes from a
previous meeting…"** (or upload a downloaded / edited minutes file there).

## Milestone 1: simulator demo (only needs the LLM API key)

```powershell
python -m pytest -q tests
```
```powershell
python scripts\simulate.py
```

It replays [samples/transcript.txt](samples/transcript.txt). The sample uses the name "Naitik", so set `USER_NAME=Naitik`
or edit the sample. The scenario is built so the agent should:
- give the notifications update when asked (`share-status` rule),
- answer the bug question from the background notes,
- **escalate** "move the release to the 22nd" (`no-deadline-moves`) and the budget question (`no-budget`),
- accept the 1-day onboarding task (`small-tasks`) and the 20-minute Thursday sync (`schedule-sync`).

Answer escalations with `y`, `n`, or type a reply. For a hands-free demo: `python scripts\simulate.py --auto approve`.

## Milestone 2: Discord escalation

1. Create an application at https://discord.com/developers/applications → **Bot** → copy the token into `DISCORD_BOT_TOKEN`.
2. **OAuth2 → URL Generator** → scope `bot` → open the URL and add the bot to a server you're in (bots can only DM people who share a server).
3. Discord **Settings → Advanced → Developer Mode**, right-click your name → **Copy User ID** → `DISCORD_USER_ID`.
4. `python scripts\simulate.py --discord`: escalations now arrive on your phone.

## Milestone 3: real meetings via Recall.ai

1. Sign up at recall.ai, create an API key → `RECALL_API_KEY`, and set `RECALL_REGION` to your dashboard's region.
2. Expose your local server publicly (e.g. `ngrok http 8000`) and put the https URL in `PUBLIC_BASE_URL`.
3. Start the app:
   ```powershell
   uvicorn app.main:app --port 8000
   ```
4. Open http://localhost:8000, prepare a meeting with its link, and click **Send assistant to the meeting**.
   The host may need to admit the bot from the waiting room. Click **End & write report** afterwards.

Notes: Google Meet chat messages are limited to 500 characters (long replies are split).
Recall.ai is a paid service with a free trial; check their pricing.

## Milestone 4: Google Calendar + Gmail

Create an OAuth "Desktop app" client in Google Cloud (enable Calendar API and Gmail API, add yourself as a test user),
save the JSON as `config/google_client_secret.json`. Then use **Import from Google Calendar** on the dashboard, and the
**Gmail search** field in the meeting form. Only read-only scopes are requested.

## Responsible use

- The assistant always identifies itself as an AI and whose assistant it is, by name and in its first chat message,
  and says the meeting is being transcribed. Don't change that: impersonating you would mislead attendees, and many
  places require consent for recording.
- Some organizations don't allow meeting bots. Ask the host.
- Transcripts stay in `data/` on your machine.

## Ideas for extending (good for a project report)

- **Evaluation set:** 30-50 tricky meeting moments ("can you take this by tomorrow?", vague asks, rule conflicts) with the expected action; measure how often the agent ignores / replies / escalates correctly.
- **Voice:** text-to-speech so it can speak its update.
- **Docs RAG:** search a project folder for answers beyond the brief.
- **Live dashboard:** stream the transcript to the browser with WebSockets instead of page refresh.
- **Cost control:** the brief is prompt-cached; you could also use a cheaper model for the trigger step.

## License

MIT. See [LICENSE](LICENSE).
