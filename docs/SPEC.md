# Oscar — Project Spec

_Show up without showing up._

An AI agent that joins a meeting in your place, openly as **"<Your name>'s AI assistant"**.
It has your agenda, previous minutes and talking points. It answers what it can in the meeting chat,
follows rules you set beforehand, and pings you on Discord when something needs your decision.
After the meeting you get minutes, a personal brief, the transcript and a draft follow-up email.

## 1. Decisions (from our Q&A)

| Topic | Decision |
|---|---|
| Role in meeting | Participates and **escalates to you live** when a decision is needed |
| Platforms | Google Meet, Zoom, Microsoft Teams, all through one meeting-bot API (Recall.ai) |
| Authority | **Pre-approved rules** you write before each meeting; anything else is escalated |
| Identity | Openly an AI assistant. Announces itself on joining. Never pretends to be you |
| Speaking | **Meeting chat only** (voice is a stretch goal) |
| Context inputs | Web UI upload, Google Calendar invite, email threads |
| Live escalation | **Discord** bot with Approve / Reject / Reply buttons |
| Outputs | MoM + action items, personal brief, full transcript, follow-up email draft |
| Stack | Python 3.11+, FastAPI, an LLM API with structured outputs |
| Purpose | College / portfolio project: clean demo, clear architecture, simulator mode |

## 2. How a meeting runs

```
 BEFORE                      DURING                                         AFTER
 ──────                      ──────                                         ─────
 Web UI / Calendar / Gmail   Recall.ai bot in Meet/Zoom/Teams               Summarizer (LLM)   
        │                          │ real-time transcript (webhook)               │
        ▼                          ▼                                              ▼
 Meeting Brief  ─────────►  Trigger filter ──(relevant?)──► Brain (LLM)      MoM + action items
 (agenda, past MoM,         (your name, a question,            │             Personal brief
  talking points, rules)     agenda keywords)                  │             Transcript
                                                 ┌─────────────┼───────────┐  Follow-up email draft
                                                 ▼             ▼           ▼
                                              ignore    reply in chat   escalate ──► Discord
                                                                            ▲            │
                                                                            └─ your answer┘
                                                                         (relayed to chat)
```

### The brain's three options for each relevant utterance
1. **Ignore**: not directed at you or nothing to add.
2. **Reply in chat**: a factual answer from your brief, or a commitment a rule explicitly allows.
3. **Escalate**: anything that would commit you and no rule allows it, or the brief doesn't cover it.
   The agent posts a holding message ("Checking with Naitik…"), DMs you on Discord, and relays your answer.
   If you don't answer in time (default 90 s) it says you'll follow up after the meeting and logs it in your brief.

### Safety guard (in code, not just in the prompt)
Even if the model proposes a reply, the code downgrades it to an escalation when the reply is marked as a
commitment and does not cite a rule that allows it. Deny rules always win.

## 3. Rules format (`config/rules.yaml`)

```yaml
allow:
  - id: small-tasks
    text: "OK to accept tasks I can finish within 2 working days."
  - id: share-status
    text: "OK to share anything in my talking points."
deny:
  - id: no-budget
    text: "Never agree to budget, pricing, or headcount changes."
  - id: no-deadline-moves
    text: "Never agree to move a deadline that is in the agenda."
```

## 4. Components

| Module | Job |
|---|---|
| `app/main.py` | FastAPI: dashboard, create meeting, upload context, start bot, Recall webhook |
| `app/context/` | Build the Meeting Brief from manual upload, Google Calendar, Gmail |
| `app/meeting/recall.py` | Create bot, send chat message, receive transcript events |
| `app/meeting/simulator.py` | Replay a transcript file, so you can demo without a real meeting |
| `app/brain.py` | Trigger filter + LLM decision (structured output) + safety guard |
| `app/escalation/` | Discord bot (buttons) and a console fallback |
| `app/summarizer.py` | Post-meeting outputs |
| `app/store.py` | Per-meeting folder in `data/meetings/<id>/` (JSON + Markdown) |

## 5. Milestones

1. **M1 — Simulator demo** (no external accounts except the LLM API key): upload brief → replay transcript → decisions in console → MoM.
2. **M2 — Discord escalation**: approve/reject from your phone.
3. **M3 — Real meetings via Recall.ai**: join a Meet/Zoom/Teams link, chat replies.
4. **M4 — Auto context**: Google Calendar + Gmail import.
5. **Stretch**: TTS voice, per-meeting RAG over a docs folder, web dashboard with live transcript, evaluation set of tricky meeting moments.

## 6. Ethics and limits (put this in your report)
- The agent always discloses it is an AI and whose assistant it is, in its name and in a first chat message.
- Recording consent: many places require all-party consent. The intro message says the meeting is being transcribed; the host can remove the bot.
- Some organizations ban meeting bots; respect that.
- The agent never makes commitments outside your written rules.
- Transcripts may contain sensitive information: stored locally, not shared.

## 7. Open questions for later
- Should the agent ever *raise* an agenda point proactively (e.g. give your update when your item comes up)? v1: yes, once, when your agenda item is reached.
- How long should it wait for you before falling back? (configurable, default 90 s)
- Multiple people using it (startup direction) would need auth, per-user Discord linking and a database.
