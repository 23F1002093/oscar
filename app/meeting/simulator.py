"""Replay a transcript file as if it were a live meeting. Lines look like `Speaker: text`."""
from __future__ import annotations

import asyncio
from pathlib import Path

from ..models import Utterance
from ..session import MeetingSession


class ConsoleChat:
    async def send(self, text: str) -> None:
        print(f"\n  💬 [chat] {text}\n")


def read_transcript(path: Path) -> list[Utterance]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        speaker, text = line.split(":", 1)
        out.append(Utterance(speaker=speaker.strip(), text=text.strip()))
    return out


async def replay(session: MeetingSession, transcript: Path, delay: float = 0.5) -> None:
    await session.start()
    for u in read_transcript(transcript):
        print(f"{u.speaker}: {u.text}")
        await session.on_utterance(u)
        await asyncio.sleep(delay)
    print("\n--- meeting ended, writing report ---")
    await session.finish()
