"""Completion-signal registry for real (async) calls.

A real ElevenLabs call finishes asynchronously: we place it, then the vendor talks, then a
post-call webhook arrives. `ElevenLabsCallDriver.place_call` registers an asyncio.Event for
its call_id and awaits it; the webhook handler calls signal(call_id) when the transcript
lands, so the caller's Phase-A-before-Phase-B ordering still holds.

Everything runs in FastAPI's single event loop, so a plain asyncio.Event is enough.
"""
from __future__ import annotations

import asyncio

_events: dict[str, asyncio.Event] = {}


def register(call_id: str) -> asyncio.Event:
    ev = asyncio.Event()
    _events[call_id] = ev
    return ev


def signal(call_id: str) -> bool:
    """Wake whoever is awaiting this call. Returns True if someone was waiting."""
    ev = _events.get(call_id)
    if ev is None:
        return False
    ev.set()
    return True


def clear(call_id: str) -> None:
    _events.pop(call_id, None)
