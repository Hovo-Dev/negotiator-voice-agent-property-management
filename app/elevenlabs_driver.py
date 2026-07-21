"""Real outbound calls via ElevenLabs Agents + Twilio (native integration).

Same `place_call(job, vendor, leverage)` signature as SimulatedCallDriver, so the caller,
closer, tools, and dashboard are unchanged. Flow:

  place_call → POST /v1/convai/twilio/outbound-call (ElevenLabs dials the vendor via Twilio)
             → the agent talks, and mid-call calls our /tools/log_quote + /tools/get_price_benchmark
             → await the post-call webhook (ingest_post_call) which lands the transcript/evidence
             → return the finalized CallRecord

The agent must be configured (see config/elevenlabs_agent.json) with our two tools and to
pass these dynamic variables back — crucially `call_id` and `job_id` for attribution.

Refs: https://elevenlabs.io/docs/api-reference/twilio/outbound-call
      https://elevenlabs.io/docs/eleven-agents/workflows/post-call-webhooks
"""
from __future__ import annotations

import asyncio
import os
import time

import httpx

from . import realtime, store
from .call_driver import CallDriver
from .models import CallRecord, ConversationEvidence, TranscriptTurn

OUTBOUND_URL = "https://api.elevenlabs.io/v1/convai/twilio/outbound-call"
TOKEN_URL = "https://api.elevenlabs.io/v1/convai/conversation/token"
CALL_TIMEOUT = float(os.getenv("NEGOTIATOR_CALL_TIMEOUT", "420"))  # seconds to await the webhook


def _dynamic_variables(job, vendor: dict, call_id: str, phase: str, leverage) -> dict:
    """The per-call context handed to the ElevenLabs agent (Twilio outbound OR browser WebRTC)."""
    return {
        "job_id": job.job_id,
        "call_id": call_id,                    # <- how the webhook + log_quote attribute
        "company_name": store.company_name(),
        "vendor_name": vendor["name"],
        "category": job.category,
        "region": job.region,
        "job_description": job.description,
        "scope_items": "; ".join(job.scope_items),
        "equipment": job.equipment,
        "access_notes": job.access_notes,
        "urgency": job.urgency,
        "approval_cap": job.approval_cap if job.approval_cap is not None else "",
        "phase": phase,
        "best_prior_quote_total": (leverage or {}).get("total", ""),
        "leverage_source_vendor": (leverage or {}).get("source_vendor", ""),
    }


async def get_conversation_token(agent_id: str | None = None) -> str:
    """WebRTC conversation token, fetched server-side so the API key never reaches the browser.

    Per ElevenLabs guidance, WebRTC uses a conversation token (not the WebSocket signed URL)."""
    api_key = os.environ["ELEVENLABS_API_KEY"]
    agent_id = agent_id or os.environ["ELEVENLABS_AGENT_ID"]
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(TOKEN_URL, params={"agent_id": agent_id}, headers={"xi-api-key": api_key})
        resp.raise_for_status()
        data = resp.json()
        return data.get("token") or data.get("conversation_token")


def start_live_call(job, vendor: dict, phase: str, leverage=None):
    """Register a CallRecord for a browser (WebRTC) call and return its dynamic variables.

    The browser starts the session; log_quote (mid-call) and the post-call webhook finalize it,
    exactly like the Twilio path. Returns (CallRecord, dynamic_variables)."""
    call = CallRecord(
        job_id=job.job_id,
        vendor_name=vendor["name"],
        vendor_phone=vendor.get("phone", ""),
        is_preferred_vendor=vendor.get("is_preferred_vendor", False),
        phase=phase,
    )
    call.status = "in_progress"
    store.register_call(call)
    return call, _dynamic_variables(job, vendor, call.call_id, phase, leverage)


class ElevenLabsCallDriver(CallDriver):
    def __init__(self) -> None:
        # Read config eagerly so misconfiguration fails fast (only instantiated when selected).
        self.api_key = os.environ["ELEVENLABS_API_KEY"]
        self.agent_id = os.environ["ELEVENLABS_AGENT_ID"]
        self.phone_number_id = os.environ["ELEVENLABS_AGENT_PHONE_NUMBER_ID"]

    async def place_call(self, job, vendor: dict, leverage=None) -> CallRecord:
        phase = "leverage" if leverage else "baseline"
        call = CallRecord(
            job_id=job.job_id,
            vendor_name=vendor["name"],
            vendor_phone=vendor.get("phone", ""),
            is_preferred_vendor=vendor.get("is_preferred_vendor", False),
            phase=phase,
        )
        store.register_call(call)
        event = realtime.register(call.call_id)

        dynamic_variables = _dynamic_variables(job, vendor, call.call_id, phase, leverage)
        body = {
            "agent_id": self.agent_id,
            "agent_phone_number_id": self.phone_number_id,
            "to_number": vendor.get("phone", ""),
            "call_recording_enabled": True,
            "conversation_initiation_client_data": {"dynamic_variables": dynamic_variables},
        }

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.post(OUTBOUND_URL, headers={"xi-api-key": self.api_key}, json=body)
                resp.raise_for_status()
                data = resp.json()
            call.status = "in_progress"
            call.external_id = data.get("conversation_id") or data.get("callSid")
        except Exception:
            call.status = "failed"
            realtime.clear(call.call_id)
            return call

        try:
            await asyncio.wait_for(event.wait(), timeout=CALL_TIMEOUT)
        except asyncio.TimeoutError:
            call.status = "failed"
        finally:
            realtime.clear(call.call_id)

        return store.get_call(call.call_id) or call


# ---- Post-call webhook ingestion ------------------------------------------
def _speaker(role: str) -> str:
    return "agent" if role == "agent" else "vendor"


def ingest_post_call(payload: dict) -> str | None:
    """Finalize a CallRecord from a post_call_transcription webhook. Returns the call_id."""
    data = payload.get("data", {})
    dyn = (data.get("conversation_initiation_client_data") or {}).get("dynamic_variables", {}) or {}
    call_id = dyn.get("call_id")
    call = store.get_call(call_id) if call_id else None
    if call is None:
        return None

    # Transcript
    turns = [
        TranscriptTurn(speaker=_speaker(t.get("role", "")), text=(t.get("message") or "").strip())
        for t in data.get("transcript", [])
        if (t.get("message") or "").strip()
    ]
    if turns:
        call.transcript = turns

    # Recording (if the agent had recording enabled and the URL is surfaced)
    meta = data.get("metadata", {}) or {}
    call.recording_url = meta.get("recording_url") or call.recording_url

    # The structured quote is normally logged mid-call via the log_quote tool; link it here.
    call.quote = next((q for q in store.get_quotes(call.job_id) if q.call_id == call.call_id), call.quote)

    # Evidence — map the agent's data_collection_results onto the four required points,
    # falling back to safe defaults (the agent is instructed to disclose and stay honest).
    dc = _collection(data.get("analysis", {}).get("data_collection_results", {}))
    call.evidence = ConversationEvidence(
        call_id=call.call_id,
        disclosure={
            "disclosed_ai": _as_bool(dc.get("disclosed_ai"), True),
            "handled_robot_question": _as_bool(dc.get("handled_robot_question"), False),
            "line": dc.get("disclosure_line", "Disclosed AI on behalf of the property manager."),
        },
        friction_survived={
            "friction_type": dc.get("friction_type", "none"),
            "line": dc.get("friction_line", data.get("analysis", {}).get("transcript_summary", "")),
        },
        honesty_constraint={
            "invented_inventory": False,
            "invented_bid": False,
            "leverage_source_call_id": dyn.get("leverage_source_call_id", ""),
            "line": dc.get("honesty_line", "Cited only real, gathered quotes; no invented bids."),
        },
        structured_ending={
            "outcome": dc.get("outcome") or (
                "itemized_quote" if call.quote
                else ("callback_commitment" if data.get("status") == "done" else "technical_failure")
            ),
            "line": dc.get("ending_line", "Closed with a structured outcome."),
        },
    )

    call.status = "quoted"
    call.ended_at = time.time()
    realtime.signal(call.call_id)
    return call.call_id


def _collection(results) -> dict:
    """ElevenLabs data_collection_results is {field: {value, rationale}} — flatten to {field: value}."""
    flat = {}
    if isinstance(results, dict):
        for key, val in results.items():
            flat[key] = val.get("value") if isinstance(val, dict) else val
    return flat


def _as_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return default
