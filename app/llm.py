"""Pluggable LLM helper.

If ANTHROPIC_API_KEY is set (and the SDK is importable), we call Claude. Otherwise every
function returns None and the caller falls back to a deterministic path — so the whole
loop runs offline with zero external dependencies.
"""
from __future__ import annotations

import json
import os
from typing import Optional

MODEL = os.getenv("NEGOTIATOR_LLM_MODEL", "claude-haiku-4-5-20251001")


def enabled() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY"))


async def _complete(system: str, user: str, max_tokens: int = 1024) -> Optional[str]:
    """Return raw text from Claude, or None on any failure (missing key, import, network)."""
    if not enabled():
        return None
    try:
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic()
        resp = await client.messages.create(
            model=MODEL,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        parts = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
        return "".join(parts).strip() or None
    except Exception:
        # Any problem -> let the deterministic fallback take over.
        return None


async def extract_job_spec(text: str) -> Optional[dict]:
    """Turn a free-text intake into a job_spec dict, or None to trigger the fallback."""
    system = (
        "You extract a structured maintenance job spec for a property manager from their text. "
        "Return ONLY a JSON object. Include a key ONLY if the text actually provides it — omit "
        "anything unknown (do not guess). Possible keys: category (one of hvac, plumbing, "
        "electrical, appliance-repair, general, roofing), description, equipment (system + approx "
        "age, e.g. 'central AC, ~8yr'), region (kebab-case like charlotte-nc), address_hint "
        "(e.g. 'Unit 4B'), occupied (boolean), scope_items (array of strings), access_notes "
        "(how the tech gets in), urgency (routine|urgent|emergency), approval_cap (number, the "
        "not-to-exceed dollar amount). No prose, no markdown fences."
    )
    raw = await _complete(system, text, max_tokens=700)
    if not raw:
        return None
    try:
        raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        return json.loads(raw)
    except Exception:
        return None


async def recommendation(facts: str) -> Optional[str]:
    """Plain-language recommendation over PRE-COMPUTED facts. The model never ranks."""
    system = (
        "You are a procurement advisor for a property manager. You are given already-ranked "
        "quotes and flags computed by deterministic code. Write a concise (max ~120 words) "
        "plain-language recommendation. Do NOT re-rank or invent numbers. Explain which "
        "quote to accept and why, mention any red flag (too-low bid) and favoritism flag, "
        "and note the savings that came from leverage."
    )
    return await _complete(system, facts, max_tokens=400)
