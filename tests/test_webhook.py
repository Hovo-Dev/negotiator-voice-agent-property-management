"""Real-call scaffold: driver selection + post-call webhook ingestion & signature check."""
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app import store, tools
from app.caller import get_driver
from app.call_driver import SimulatedCallDriver
from app.main import app
from app.models import CallRecord, JobSpec, LineItem, Quote

SECRET = "whsec_test_123"


def _signed(client, payload: dict):
    body = json.dumps(payload).encode()
    ts = "1739537297"
    mac = hmac.new(SECRET.encode(), f"{ts}.{body.decode()}".encode(), hashlib.sha256).hexdigest()
    return client.post(
        "/webhooks/elevenlabs/post-call",
        content=body,
        headers={"elevenlabs-signature": f"t={ts},v0={mac}", "content-type": "application/json"},
    )


def _seed_call() -> CallRecord:
    store.reset()
    job = JobSpec(job_id="job-x", category="hvac", region="charlotte-nc", description="AC no cool")
    store.put_job(job)
    call = CallRecord(job_id="job-x", vendor_name="Piedmont Air Solutions", phase="baseline")
    store.register_call(call)
    tools.log_quote(Quote(job_id="job-x", call_id=call.call_id, vendor_name="Piedmont Air Solutions",
                          phase="baseline", total=677, line_items=[LineItem(label="Labor", amount=677)]))
    return call


def _payload(call_id: str) -> dict:
    return {
        "type": "post_call_transcription",
        "event_timestamp": 1739537297,
        "data": {
            "agent_id": "agent-1",
            "conversation_id": "conv-1",
            "status": "done",
            "transcript": [
                {"role": "agent", "message": "Hi, this is an AI assistant on behalf of Cardinal PM."},
                {"role": "user", "message": "It's an 89 dollar diagnostic and 588 on the repair."},
            ],
            "metadata": {"recording_url": "https://example.com/rec.mp3"},
            "analysis": {
                "transcript_summary": "Vendor was busy but gave a firm number.",
                "data_collection_results": {
                    "disclosed_ai": {"value": True},
                    "friction_type": {"value": "multitasking"},
                    "outcome": {"value": "itemized_quote"},
                },
            },
            "conversation_initiation_client_data": {"dynamic_variables": {"call_id": call_id, "job_id": "job-x"}},
        },
    }


def test_driver_selection_defaults_to_simulated(monkeypatch):
    monkeypatch.delenv("NEGOTIATOR_CALL_DRIVER", raising=False)
    assert isinstance(get_driver(), SimulatedCallDriver)


def test_elevenlabs_driver_selected_when_configured(monkeypatch):
    monkeypatch.setenv("NEGOTIATOR_CALL_DRIVER", "elevenlabs")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "a")
    monkeypatch.setenv("ELEVENLABS_AGENT_PHONE_NUMBER_ID", "p")
    from app.elevenlabs_driver import ElevenLabsCallDriver
    assert isinstance(get_driver(), ElevenLabsCallDriver)


def test_post_call_webhook_finalizes_call(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_WEBHOOK_SECRET", SECRET)
    call = _seed_call()
    client = TestClient(app)

    r = _signed(client, _payload(call.call_id))
    assert r.status_code == 200 and r.json()["call_id"] == call.call_id

    done = store.get_call(call.call_id)
    assert done.status == "quoted"
    assert len(done.transcript) == 2
    assert done.transcript[1].speaker == "vendor"
    assert done.recording_url == "https://example.com/rec.mp3"
    assert done.quote is not None and done.quote.total == 677          # linked to the mid-call log_quote
    assert done.evidence.disclosure["disclosed_ai"] is True
    assert done.evidence.friction_survived["friction_type"] == "multitasking"


def test_post_call_webhook_rejects_bad_signature(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_WEBHOOK_SECRET", SECRET)
    call = _seed_call()
    client = TestClient(app)
    bad = client.post(
        "/webhooks/elevenlabs/post-call",
        content=json.dumps(_payload(call.call_id)).encode(),
        headers={"elevenlabs-signature": "t=1,v0=deadbeef", "content-type": "application/json"},
    )
    assert bad.status_code == 401
