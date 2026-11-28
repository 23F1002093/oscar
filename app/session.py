"""One live meeting: receives utterances, runs the brain, posts to chat, escalates.

The session doesn't know whether it's talking to a real meeting (Recall.ai) or the
simulator, or whether escalation goes to Discord or the console. Those are plugged in
as `ChatSink` and `Escalator`.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Protocol

from . import store
from .brain import decide, should_consider
from .config import get_settings
from .models import Action, Decision, EscalationResult, LogEntry, MeetingBrief, Utterance

log = logging.getLogger("session")


class ChatSink(Protocol):
    async def send(self, text: str) -> None: ...


class Escalator(Protocol):
    async def ask(self, meeting_title: str, question: str, proposed_reply: str, timeout: int) -> EscalationResult: ...


class MeetingSession:
    HISTORY = 30  # utterances of context sent to the brain

    def __init__(self, meeting_id: str, chat: ChatSink, escalator: Escalator):
        self.meeting_id = meeting_id
        self.brief: MeetingBrief = store.load_brief(meeting_id)
        self.chat = chat
        self.escalator = escalator
        self.history: list[Utterance] = []
        self.pending_updates = list(self.brief.my_agenda_items)
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()
        self.settings = get_settings()
        self.started = False  # becomes True once the bot is in the call and has introduced itself
        self.open_questions: list[str] = []  # escalations still waiting for the user's answer
        self.on_leave: Callable[[], None] | None = None  # set by the app: leave the call + write report
        self.leaving = False

    def reload_brief(self) -> None:
        """Pick up edits made after the bot was scheduled but before it joined."""
        self.brief = store.load_brief(self.meeting_id)
        self.pending_updates = list(self.brief.my_agenda_items)

    def _log(self, kind: str, data: dict) -> None:
        store.append_log(self.meeting_id, LogEntry(kind=kind, data=data))

    async def start(self) -> None:
        s = self.settings
        self.reload_brief()
        await self.say(
            f"Hi all, I'm Oscar, {s.user_name}'s AI assistant, attending for them today. "
            f"I'm transcribing to take notes and can answer questions from {s.user_name}'s notes here in chat "
            f"(just say \"Oscar\"). Anything that needs {s.user_name}'s decision I'll check with them. "
            f"The host can remove me any time."
        )
        self.started = True

    async def say(self, text: str) -> None:
        await self.chat.send(text)
        u = Utterance(speaker=self.settings.bot_name, text=text)
        self.history.append(u)
        self._log("chat_sent", {"text": text})

    async def on_utterance(self, u: Utterance) -> None:
        self._log("utterance", u.model_dump(mode="json"))
        async with self._lock:  # keep decisions in transcript order
            recent = self.history[-self.HISTORY:]
            self.history.append(u)
            if self.leaving or not should_consider(u, self.brief, self.pending_updates):
                return
            try:
                d = await decide(self.brief, recent, u, self.pending_updates, self.open_questions)
            except Exception as e:  # never crash the meeting on one bad call
                log.exception("brain failed")
                self._log("error", {"where": "decide", "error": str(e)})
                return
            self._log("decision", {"utterance": u.text, **d.model_dump(mode="json")})
            log.info("[%s] %s", d.action.value, d.reasoning)
            await self._act(d)

    async def _act(self, d: Decision) -> None:
        if d.leave_meeting:
            self.leaving = True
            await self.say(d.chat_message or "Thanks everyone, leaving now. I'll pass the notes on.")
            if self.on_leave:
                self.on_leave()
            return
        if d.action == Action.ignore:
            return
        if d.action == Action.reply:
            await self.say(d.chat_message)
            if d.gave_update_for:
                self.pending_updates = [i for i in self.pending_updates
                                        if i.lower() != d.gave_update_for.lower()]
            return
        # escalate: post a holding message now, wait for the user in the background
        await self.say(d.chat_message or f"Let me check that with {self.settings.user_name}.")
        self.open_questions.append(d.question_for_user)  # mark as waiting right away, before the next line
        t = asyncio.create_task(self._escalate(d))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def _escalate(self, d: Decision) -> None:
        s = self.settings
        try:
            res = await self.escalator.ask(
                self.brief.title, d.question_for_user, d.proposed_reply, s.escalation_timeout_seconds
            )
        finally:
            self.open_questions.remove(d.question_for_user)
        self._log("escalation", {"question": d.question_for_user, "proposed": d.proposed_reply,
                                 **res.model_dump()})
        if res.reply_text:
            await self.say(f"{s.user_name} says: {res.reply_text}")
        elif res.approved and d.proposed_reply:
            await self.say(d.proposed_reply)
        elif res.approved:
            await self.say(f"{s.user_name} has seen this and will follow up after the meeting.")
        elif res.approved is False:
            await self.say(f"{s.user_name} can't commit to that right now and will follow up after the meeting.")
        else:
            await self.say(f"I couldn't reach {s.user_name} just now; I've noted it and they'll follow up after the meeting.")

    async def wait_for_escalations(self) -> None:
        """Let open questions to the user finish (each is bounded by its timeout)."""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def finish(self) -> None:
        """Wait for open escalations, then generate the report."""
        await self.wait_for_escalations()
        from .summarizer import summarize
        await summarize(self.meeting_id)
