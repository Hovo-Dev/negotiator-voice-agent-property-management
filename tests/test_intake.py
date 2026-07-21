"""Text-only intake: extract what we can, detect the gaps, batch-ask, merge answers."""
import asyncio

from fastapi.testclient import TestClient

from app import estimator, store
from app.main import app

TERSE = "AC not cooling in unit 4B, tenant complaining, need someone soon"
ANSWERS = "it's a central AC about 8 years old in Charlotte, lockbox on the gate, approve up to $800"


def test_terse_text_detects_gaps():
    store.reset()
    job = asyncio.run(estimator.build_job_spec("text", TERSE))
    missing = estimator.missing_required(job)
    # What the text DID give us:
    assert job.category == "hvac"
    assert job.urgency == "urgent"
    assert job.address_hint == "Unit 4B"
    assert job.occupied is True
    # What it did NOT:
    assert set(missing) == {"equipment", "region", "access_notes", "approval_cap"}
    followup = estimator.build_followup(missing)
    assert followup and followup.startswith("A few details")


def test_refine_fills_gaps_to_ready():
    store.reset()
    job = asyncio.run(estimator.build_job_spec("text", TERSE))
    asyncio.run(estimator.refine(job, ANSWERS))
    assert job.region == "charlotte-nc"
    assert "central AC" in job.equipment and "8yr" in job.equipment
    assert job.approval_cap == 800
    assert job.access_notes
    assert estimator.missing_required(job) == []


def test_confirm_rejects_incomplete_spec():
    store.reset()
    client = TestClient(app)
    r = client.post("/api/intake", json={"mode": "text", "content": TERSE})
    data = r.json()
    assert data["ready"] is False and data["missing"]
    job_id = data["job"]["job_id"]

    # Confirm should be refused while required fields are missing.
    bad = client.post(f"/api/jobs/{job_id}/confirm")
    assert bad.status_code == 400

    # Refine to completion, then confirm succeeds.
    r2 = client.post(f"/api/jobs/{job_id}/refine", json={"content": ANSWERS})
    assert r2.json()["ready"] is True
    ok = client.post(f"/api/jobs/{job_id}/confirm")
    assert ok.status_code == 200 and ok.json()["confirmed"] is True
