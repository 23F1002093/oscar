"""Recall.ai meeting bot: one API for Google Meet, Zoom and Microsoft Teams.

Docs: https://docs.recall.ai/docs/bot-real-time-transcription.md
      https://docs.recall.ai/docs/sending-chat-messages.md
"""
from __future__ import annotations

from datetime import datetime

import httpx

from ..config import get_settings
from ..models import Utterance

MAX_CHAT_CHARS = 500  # Google Meet's limit; Zoom/Teams allow 4096


def _base() -> str:
    return f"https://{get_settings().recall_region}.recall.ai/api/v1"


def _headers() -> dict:
    return {"Authorization": get_settings().recall_api_key, "Content-Type": "application/json"}


async def create_bot(meeting_url: str, meeting_id: str, webhook_secret: str,
                     join_at: datetime | None = None) -> str:
    s = get_settings()
    if not s.public_base_url:
        raise RuntimeError("PUBLIC_BASE_URL must be set so Recall.ai can reach the transcript webhook.")
    body = {
        "meeting_url": meeting_url,
        "bot_name": s.bot_name,
        "metadata": {"meeting_id": meeting_id},
        "recording_config": {
            "transcript": {
                "provider": {
                    "recallai_streaming": {"mode": "prioritize_low_latency", "language_code": "en"}
                },
                "diarization": {"use_separate_streams_when_available": True},
            },
            "realtime_endpoints": [{
                "type": "webhook",
                "url": f"{s.public_base_url.rstrip('/')}/webhooks/recall/{meeting_id}/{webhook_secret}",
                "events": ["transcript.data"],
            }],
        },
    }
    if join_at:
        body["join_at"] = join_at.isoformat()
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(f"{_base()}/bot/", headers=_headers(), json=body)
        r.raise_for_status()
        return r.json()["id"]


IN_CALL = {"in_call_not_recording", "in_call_recording"}
FINISHED = {"call_ended", "done", "fatal", "analysis_done"}


async def bot_status(bot_id: str) -> str:
    """Latest status code, e.g. 'joining_call', 'in_waiting_room', 'in_call_recording', 'done'. '' if scheduled."""
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.get(f"{_base()}/bot/{bot_id}/", headers=_headers())
        r.raise_for_status()
        changes = r.json().get("status_changes") or []
        return changes[-1].get("code", "") if changes else ""


async def leave(bot_id: str) -> None:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(f"{_base()}/bot/{bot_id}/leave_call/", headers=_headers())
        r.raise_for_status()


class RecallChat:
    """ChatSink that posts into the meeting chat."""

    def __init__(self, bot_id: str):
        self.bot_id = bot_id

    async def send(self, text: str) -> None:
        chunks = [text[i:i + MAX_CHAT_CHARS] for i in range(0, len(text), MAX_CHAT_CHARS)] or [""]
        async with httpx.AsyncClient(timeout=30) as c:
            for chunk in chunks:
                r = await c.post(f"{_base()}/bot/{self.bot_id}/send_chat_message/",
                                 headers=_headers(), json={"message": chunk})
                r.raise_for_status()


def parse_transcript_event(payload: dict) -> Utterance | None:
    """Turn a `transcript.data` webhook payload into an Utterance."""
    if payload.get("event") != "transcript.data":
        return None
    inner = (payload.get("data") or {}).get("data") or {}
    words = inner.get("words") or []
    text = " ".join(w.get("text", "") for w in words).strip()
    if not text:
        return None
    name = (inner.get("participant") or {}).get("name") or "Unknown"
    return Utterance(speaker=name, text=text)
