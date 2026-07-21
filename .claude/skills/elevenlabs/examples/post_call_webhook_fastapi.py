"""FastAPI receiver for ElevenLabs post-call webhooks, with HMAC verification.

Configure the agent's post-call webhook URL to point here and store ELEVENLABS_WEBHOOK_SECRET.
Attribute the call via dynamic_variables (pass your own call_id at session start).
"""
import hashlib
import hmac
import json
import os

from fastapi import FastAPI, HTTPException, Request

app = FastAPI()


def _verify(raw: bytes, header: str) -> bool:
    secret = os.getenv("ELEVENLABS_WEBHOOK_SECRET")
    if not secret:
        return True  # dev only — MUST be set in production
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        expected = hmac.new(secret.encode(), f"{parts['t']}.{raw.decode()}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, parts.get("v0", ""))
    except Exception:
        return False


@app.post("/webhooks/elevenlabs/post-call")
async def post_call(request: Request):
    raw = await request.body()
    if not _verify(raw, request.headers.get("elevenlabs-signature", "")):
        raise HTTPException(status_code=401, detail="invalid signature")

    payload = json.loads(raw)
    if payload.get("type") != "post_call_transcription":
        return {"ok": True, "ignored": payload.get("type")}

    data = payload["data"]
    dyn = data.get("conversation_initiation_client_data", {}).get("dynamic_variables", {})
    call_id = dyn.get("call_id")                       # your own id, set at session start
    transcript = [(t.get("role"), t.get("message")) for t in data.get("transcript", [])]
    collected = {                                      # typed facts from data-collection fields
        k: (v.get("value") if isinstance(v, dict) else v)
        for k, v in data.get("analysis", {}).get("data_collection_results", {}).items()
    }

    # ... persist transcript + collected against call_id ...
    return {"ok": True, "call_id": call_id, "turns": len(transcript), "collected": collected}
