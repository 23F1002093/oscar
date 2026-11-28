"""Thin wrapper over the Anthropic SDK: one call that returns a validated Pydantic object."""
from __future__ import annotations

from typing import TypeVar

import anthropic
from pydantic import BaseModel

from .config import get_settings

T = TypeVar("T", bound=BaseModel)

_client: anthropic.AsyncAnthropic | None = None


def client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        key = get_settings().anthropic_api_key or None  # None -> SDK falls back to env / `ant auth login`
        _client = anthropic.AsyncAnthropic(api_key=key)
    return _client


class LLMRefused(RuntimeError):
    pass


async def structured(
    system: str,
    user: str,
    schema: type[T],
    *,
    effort: str = "medium",
    max_tokens: int = 16000,
) -> T:
    """Ask the LLM for a response that matches `schema` (structured outputs).

    The stable part of the prompt (system: brief + rules) is cached, so repeated
    calls during one meeting are cheaper and faster.
    Server-side fallbacks route to another model if a safety classifier declines.
    """
    s = get_settings()
    resp = await client().beta.messages.parse(
        model=s.model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort},
        output_format=schema,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resp.stop_reason == "refusal":
        raise LLMRefused(getattr(resp.stop_details, "explanation", "refused"))
    if resp.parsed_output is None:
        raise RuntimeError(f"No structured output (stop_reason={resp.stop_reason})")
    return resp.parsed_output
