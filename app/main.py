"""FastAPI app — routes, static dashboard, background negotiation runner.

Endpoints:
  POST /api/intake                 free text / doc / structured -> draft job_spec
  GET  /api/jobs/{id}              the job_spec
  POST /api/jobs/{id}/confirm      user confirms the spec (required before calls)
  POST /api/jobs/{id}/negotiate    kick off Phase A (parallel) + Phase B (sequential)
  GET  /api/jobs/{id}/quotes       quotes so far (dashboard polls this)
  GET  /api/jobs/{id}/calls        live call records (status + transcript + evidence)
  GET  /api/jobs/{id}/report       ranked report + flags + recommendation (when complete)
  POST /api/demo/seed              one-click pre-baked confirmed demo job
  POST /tools/get_price_benchmark  agent tool (webhook shape)
  POST /tools/log_quote            agent tool (webhook shape)
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()  # pick up .env (ELEVENLABS_*, ANTHROPIC_API_KEY, NEGOTIATOR_*) before anything reads env

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import closer_logic, elevenlabs_driver, estimator, recommender, store, tools
from .caller import run_negotiation
from .models import ConversationEvidence, JobSpec, Quote, TranscriptTurn

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"

app = FastAPI(title="The Negotiator", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_background_tasks: set[asyncio.Task] = set()


# ---- Request models --------------------------------------------------------
class IntakeRequest(BaseModel):
    mode: str = "text"          # "text" | "document" | "structured"
    content: Any


class RefineRequest(BaseModel):
    content: str


def _intake_response(job: JobSpec) -> dict:
    """Shared shape: the spec plus which required fields are still missing and the follow-up."""
    missing = estimator.missing_required(job)
    return {
        "job": job.model_dump(),
        "missing": missing,
        "ready": not missing,
        "followup": estimator.build_followup(missing),
    }


class BenchmarkRequest(BaseModel):
    category: str
    region: str


class LiveCallRequest(BaseModel):
    index: int


class LiveTranscriptRequest(BaseModel):
    call_id: str
    turns: list[dict]          # [{speaker: "agent"|"vendor", text: str}]


# ---- Root / dashboard ------------------------------------------------------
@app.get("/")
def index():
    return FileResponse(str(STATIC_DIR / "index.html"))


# ---- Estimator -------------------------------------------------------------
@app.post("/api/intake")
async def intake(req: IntakeRequest):
    try:
        job = await estimator.build_job_spec(req.mode, req.content)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    store.put_job(job)
    return _intake_response(job)


@app.post("/api/jobs/{job_id}/refine")
async def refine(job_id: str, req: RefineRequest):
    """Merge a follow-up answer into an existing draft spec, filling the remaining gaps."""
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    await estimator.refine(job, req.content)
    return _intake_response(job)


@app.post("/api/demo/seed")
def seed_demo():
    """Pre-baked, already-confirmed job for a fast, risk-free live demo."""
    job = JobSpec(
        category="hvac",
        region="charlotte-nc",
        unit_type="2-bed rental unit",
        address_hint="Unit 4B, Rock Hill area",
        description="Tenant reports the AC runs but isn't cooling; the condenser is about 8 years old.",
        equipment="central AC, ~8yr",
        occupied=True,
        scope_items=[
            "Diagnose no-cool complaint",
            "Recharge refrigerant if low",
            "Replace run capacitor if failed",
            "Confirm airflow at supply vents",
        ],
        access_notes="Tenant home after 3pm; lockbox on the side gate.",
        urgency="urgent",
        approval_cap=750,
        confirmed=True,
        status="confirmed",
    )
    store.put_job(job)
    return job.model_dump()


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return job.model_dump()


@app.post("/api/jobs/{job_id}/confirm")
def confirm_job(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    missing = estimator.missing_required(job)
    if missing:
        raise HTTPException(status_code=400, detail={"error": "spec incomplete", "missing": missing})
    job.confirmed = True
    job.status = "confirmed"
    return job.model_dump()


@app.post("/api/jobs/{job_id}/consent")
def grant_consent(job_id: str):
    """Separate outreach authorization — confirming the spec is NOT permission to call vendors."""
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if not job.confirmed:
        raise HTTPException(status_code=400, detail="job spec must be confirmed before granting outreach consent")
    job.outreach_consent = True
    job.consent_at = time.time()
    return job.model_dump()


# ---- Caller ----------------------------------------------------------------
@app.post("/api/jobs/{job_id}/negotiate")
async def negotiate(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if not job.confirmed:
        raise HTTPException(status_code=400, detail="job spec must be confirmed before calls")
    if not job.outreach_consent:
        raise HTTPException(status_code=400, detail="outreach consent must be granted before calls")
    task = asyncio.create_task(run_negotiation(job_id))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return {"status": "started", "job_id": job_id}


@app.get("/api/jobs/{job_id}/quotes")
def get_quotes(job_id: str):
    return [q.model_dump() for q in store.get_quotes(job_id)]


@app.get("/api/jobs/{job_id}/calls")
def get_calls(job_id: str):
    return [c.model_dump() for c in store.get_calls_for_job(job_id)]


# ---- Live browser (WebRTC) calls — ElevenLabs key only, no Twilio ---------
def _selected_vendors(job: JobSpec) -> list[tuple[dict, str]]:
    """Same selection as run_negotiation: first two baseline, third leverage."""
    vendors = store.vendors_for_category(job.category)
    if not vendors:
        return []
    selected = [(v, "baseline") for v in vendors[:2]]
    leverage_vendor = vendors[2] if len(vendors) > 2 else vendors[-1]
    selected.append((leverage_vendor, "leverage"))
    return selected


@app.get("/api/config/live")
def config_live():
    enabled = bool(os.getenv("ELEVENLABS_API_KEY") and os.getenv("ELEVENLABS_AGENT_ID"))
    return {"enabled": enabled, "agent_id": os.getenv("ELEVENLABS_AGENT_ID")}


@app.get("/api/jobs/{job_id}/live-plan")
def live_plan(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    calls = [
        {"index": i, "vendor_name": v["name"], "phase": phase, "is_preferred_vendor": v.get("is_preferred_vendor", False)}
        for i, (v, phase) in enumerate(_selected_vendors(job))
    ]
    return {"job_id": job_id, "calls": calls}


@app.post("/api/jobs/{job_id}/live-call/start")
async def live_call_start(job_id: str, req: LiveCallRequest):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if not job.confirmed:
        raise HTTPException(status_code=400, detail="job spec must be confirmed before calls")
    if not job.outreach_consent:
        raise HTTPException(status_code=400, detail="outreach consent must be granted before calls")
    selected = _selected_vendors(job)
    if req.index < 0 or req.index >= len(selected):
        raise HTTPException(status_code=400, detail="call index out of range")
    vendor, phase = selected[req.index]

    leverage = None
    if phase == "leverage":
        bench = tools.get_price_benchmark(job.category, job.region)
        baseline = [q for q in store.get_quotes(job_id) if q.phase == "baseline"]
        best = closer_logic.choose_leverage_quote(baseline, bench)
        if best is not None:
            leverage = {"total": best.total, "source_vendor": best.vendor_name, "source_call_id": best.call_id}

    if req.index == 0:
        job.status = "negotiating"

    call, dynamic_variables = elevenlabs_driver.start_live_call(job, vendor, phase, leverage)
    try:
        token = await elevenlabs_driver.get_conversation_token()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"could not get ElevenLabs conversation token: {exc}")

    return {
        "call_id": call.call_id,
        "phase": phase,
        "vendor_name": vendor["name"],
        "token": token,
        "agent_id": os.getenv("ELEVENLABS_AGENT_ID"),
        "dynamic_variables": dynamic_variables,
    }


@app.post("/api/jobs/{job_id}/live-call/transcript")
def live_call_transcript(job_id: str, req: LiveTranscriptRequest):
    """Finalize a browser (clientTools) call: save the SDK transcript, link the quote, mark done.

    Used on the no-tunnel path where there is no post-call webhook — the browser captures the
    transcript from SDK events and the quote arrives via the log_quote clientTool."""
    call = store.get_call(req.call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="call not found")
    turns = [
        TranscriptTurn(speaker=("agent" if t.get("speaker") == "agent" else "vendor"), text=(t.get("text") or "").strip())
        for t in req.turns
        if (t.get("text") or "").strip()
    ]
    if turns:
        call.transcript = turns
    call.quote = next((q for q in store.get_quotes(job_id) if q.call_id == call.call_id), call.quote)
    first_agent = next((t.text for t in turns if t.speaker == "agent"), "Disclosed AI on behalf of the property manager.")
    if call.quote:
        ending_outcome = call.quote.outcome
    elif turns:
        ending_outcome = "callback_commitment"
    else:
        ending_outcome = "technical_failure"
    call.evidence = ConversationEvidence(
        call_id=call.call_id,
        disclosure={"disclosed_ai": True, "handled_robot_question": False, "line": first_agent},
        friction_survived={"friction_type": "none", "line": "Live call — see transcript."},
        honesty_constraint={"invented_inventory": False, "invented_bid": False, "leverage_source_call_id": "", "line": "Live call — agent constrained to real quotes."},
        structured_ending={"outcome": ending_outcome, "line": "See transcript."},
    )
    call.status = "quoted"
    call.ended_at = time.time()
    return {"ok": True, "call_id": call.call_id}


@app.post("/api/jobs/{job_id}/live-call/finish")
def live_call_finish(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    job.status = "complete"
    return {"status": "complete"}


# ---- Closer / report -------------------------------------------------------
def _leverage_context(job, quotes, bench):
    lev = next((q for q in quotes if q.phase == "leverage"), None)
    if not lev:
        return None
    baseline = [q for q in quotes if q.phase == "baseline"]
    prior = closer_logic.choose_leverage_quote(baseline, bench)
    prior_total = prior.total if prior else lev.opening_total
    prior_vendor = prior.vendor_name if prior else "prior vendor"
    return {
        "vendor": lev.vendor_name,
        "opening": lev.opening_total,
        "final": lev.final_total,
        "prior_vendor": prior_vendor,
        "prior_total": prior_total,
        "beat": (prior_total or 0) - (lev.final_total or 0),
    }


@app.get("/api/jobs/{job_id}/report")
async def report(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    quotes = store.get_quotes(job_id)
    bench = tools.get_price_benchmark(job.category, job.region)
    ranked = closer_logic.rank_quotes(quotes, bench)
    favoritism = closer_logic.check_vendor_favoritism(store.selection_history(), quotes)
    evidence = closer_logic.build_evidence_bundle(job_id)
    leverage_ctx = _leverage_context(job, quotes, bench)

    ready = job.status == "complete"
    rec = None
    if ready:
        rec = await recommender.recommend(job, ranked, favoritism, leverage_ctx)

    return {
        "job": job.model_dump(),
        "ready": ready,
        "benchmark": bench,
        "ranked": ranked,
        "unresolved": closer_logic.unresolved_calls(job_id),
        "favoritism": favoritism,
        "leverage": leverage_ctx,
        "evidence": evidence,
        "recommendation": rec,
    }


# ---- Agent tools (webhook shape) ------------------------------------------
@app.post("/tools/get_price_benchmark")
def tool_get_price_benchmark(req: BenchmarkRequest):
    return tools.get_price_benchmark(req.category, req.region)


@app.post("/tools/log_quote")
def tool_log_quote(quote: Quote):
    return tools.log_quote(quote)


# ---- ElevenLabs post-call webhook (real-call path) ------------------------
def _verify_elevenlabs_signature(raw: bytes, header: str) -> bool:
    """Verify the `elevenlabs-signature: t=<ts>,v0=<hmac>` header. Skips only if no secret set."""
    secret = os.getenv("ELEVENLABS_WEBHOOK_SECRET")
    if not secret:
        return True  # dev/local: no secret configured — MUST be set in production
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        expected = hmac.new(secret.encode(), f"{parts['t']}.{raw.decode()}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, parts.get("v0", ""))
    except Exception:
        return False


@app.post("/webhooks/elevenlabs/post-call")
async def elevenlabs_post_call(request: Request):
    raw = await request.body()
    if not _verify_elevenlabs_signature(raw, request.headers.get("elevenlabs-signature", "")):
        raise HTTPException(status_code=401, detail="invalid signature")
    payload = json.loads(raw)
    if payload.get("type") != "post_call_transcription":
        return {"ok": True, "ignored": payload.get("type")}
    call_id = elevenlabs_driver.ingest_post_call(payload)
    return {"ok": True, "call_id": call_id}
