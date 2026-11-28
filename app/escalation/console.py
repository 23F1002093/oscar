"""Escalation in the terminal. Used by the simulator and when Discord isn't configured."""
from __future__ import annotations

import asyncio

from ..models import EscalationResult


class ConsoleEscalator:
    def __init__(self, auto_answer: str | None = None):
        # auto_answer: "approve" | "reject" | "timeout" | None (ask interactively)
        self.auto_answer = auto_answer

    async def ask(self, meeting_title: str, question: str, proposed_reply: str, timeout: int) -> EscalationResult:
        print("\n" + "=" * 60)
        print(f"ESCALATION from '{meeting_title}'")
        print(f"  Question: {question}")
        if proposed_reply:
            print(f"  Proposed reply: {proposed_reply}")
        if self.auto_answer:
            print(f"  (auto: {self.auto_answer})")
            print("=" * 60)
            return {"approve": EscalationResult(approved=True),
                    "reject": EscalationResult(approved=False)}.get(self.auto_answer, EscalationResult())
        print(f"  Type y (approve), n (reject), or a custom reply. {timeout}s to answer.")
        print("=" * 60)
        try:
            ans = (await asyncio.wait_for(asyncio.to_thread(input, "> "), timeout)).strip()
        except asyncio.TimeoutError:
            print("  (no answer, timed out)")
            return EscalationResult()
        if ans.lower() in {"y", "yes"}:
            return EscalationResult(approved=True)
        if ans.lower() in {"n", "no"}:
            return EscalationResult(approved=False)
        return EscalationResult(approved=True, reply_text=ans) if ans else EscalationResult()
