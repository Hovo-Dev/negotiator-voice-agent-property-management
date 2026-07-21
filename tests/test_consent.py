"""Outreach-consent gating: confirming a spec is NOT permission to call vendors."""
from fastapi.testclient import TestClient

from app import store
from app.main import app
from app.models import JobSpec


def _job(**overrides) -> JobSpec:
    store.reset()
    defaults = dict(
        category="hvac", region="charlotte-nc", description="AC no cool",
        equipment="central AC, ~8yr", address_hint="Unit 4B", occupied=True,
        access_notes="lockbox", urgency="urgent", approval_cap=800,
    )
    defaults.update(overrides)
    return store.put_job(JobSpec(**defaults))


def test_consent_rejected_before_confirm():
    job = _job(confirmed=False)
    r = TestClient(app).post(f"/api/jobs/{job.job_id}/consent")
    assert r.status_code == 400


def test_negotiate_rejected_without_consent():
    job = _job(confirmed=True, status="confirmed")
    r = TestClient(app).post(f"/api/jobs/{job.job_id}/negotiate")
    assert r.status_code == 400
    assert "consent" in r.json()["detail"]


def test_live_call_start_rejected_without_consent():
    job = _job(confirmed=True, status="confirmed")
    r = TestClient(app).post(f"/api/jobs/{job.job_id}/live-call/start", json={"index": 0})
    assert r.status_code == 400
    assert "consent" in r.json()["detail"]


def test_confirm_then_consent_unlocks_negotiate():
    job = _job(confirmed=True, status="confirmed")
    client = TestClient(app)

    granted = client.post(f"/api/jobs/{job.job_id}/consent")
    assert granted.status_code == 200
    body = granted.json()
    assert body["outreach_consent"] is True
    assert body["consent_at"] is not None

    r = client.post(f"/api/jobs/{job.job_id}/negotiate")
    assert r.status_code == 200 and r.json()["status"] == "started"
