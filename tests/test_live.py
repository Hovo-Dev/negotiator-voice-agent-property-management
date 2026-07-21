"""Browser (WebRTC) live-call endpoints: config gating, plan ordering, start + leverage."""
from fastapi.testclient import TestClient

from app import elevenlabs_driver, store, tools
from app.main import app
from app.models import JobSpec, LineItem, Quote


def _confirmed_job() -> JobSpec:
    store.reset()
    job = JobSpec(
        category="hvac", region="charlotte-nc", description="AC no cool",
        equipment="central AC, ~8yr", address_hint="Unit 4B", occupied=True,
        access_notes="lockbox on gate", urgency="urgent", approval_cap=800,
        confirmed=True, outreach_consent=True, status="confirmed",
    )
    return store.put_job(job)


def test_config_live_reflects_env(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_AGENT_ID", raising=False)
    assert client.get("/api/config/live").json()["enabled"] is False
    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "a")
    assert client.get("/api/config/live").json()["enabled"] is True


def test_live_plan_orders_two_baseline_then_leverage():
    job = _confirmed_job()
    plan = TestClient(app).get(f"/api/jobs/{job.job_id}/live-plan").json()["calls"]
    assert [p["phase"] for p in plan] == ["baseline", "baseline", "leverage"]


def test_live_call_start_and_leverage(monkeypatch):
    async def fake_token(agent_id=None):
        return "conv_token_abc"

    monkeypatch.setattr(elevenlabs_driver, "get_conversation_token", fake_token)
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "agent-1")
    job = _confirmed_job()
    client = TestClient(app)

    r0 = client.post(f"/api/jobs/{job.job_id}/live-call/start", json={"index": 0}).json()
    assert r0["phase"] == "baseline" and r0["token"] == "conv_token_abc"
    assert r0["dynamic_variables"]["call_id"] == r0["call_id"]
    assert r0["dynamic_variables"]["job_description"] == "AC no cool"

    # A baseline quote lands (as the log_quote clientTool would mid-call), giving leverage something real.
    tools.log_quote(Quote(job_id=job.job_id, call_id=r0["call_id"], vendor_name="Piedmont Air Solutions",
                          phase="baseline", total=677, line_items=[LineItem(label="Labor", amount=677)]))

    r2 = client.post(f"/api/jobs/{job.job_id}/live-call/start", json={"index": 2}).json()
    assert r2["phase"] == "leverage"
    assert r2["dynamic_variables"]["best_prior_quote_total"] == 677

    assert client.post(f"/api/jobs/{job.job_id}/live-call/finish").json()["status"] == "complete"


def test_live_call_transcript_finalizes(monkeypatch):
    async def fake_token(agent_id=None):
        return "conv_token_abc"

    monkeypatch.setattr(elevenlabs_driver, "get_conversation_token", fake_token)
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "agent-1")
    job = _confirmed_job()
    client = TestClient(app)

    r0 = client.post(f"/api/jobs/{job.job_id}/live-call/start", json={"index": 0}).json()
    tools.log_quote(Quote(job_id=job.job_id, call_id=r0["call_id"], vendor_name="Piedmont Air Solutions",
                          phase="baseline", total=677, line_items=[LineItem(label="Labor", amount=677)]))

    resp = client.post(f"/api/jobs/{job.job_id}/live-call/transcript", json={
        "call_id": r0["call_id"],
        "turns": [
            {"speaker": "agent", "text": "Hi, this is an AI assistant for the property manager."},
            {"speaker": "vendor", "text": "It's six hundred seventy-seven dollars."},
        ],
    })
    assert resp.status_code == 200
    call = store.get_call(r0["call_id"])
    assert call.status == "quoted"
    assert len(call.transcript) == 2 and call.transcript[1].speaker == "vendor"
    assert call.quote is not None and call.quote.total == 677
    assert call.evidence.disclosure["disclosed_ai"] is True
