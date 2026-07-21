"""End-to-end: the whole loop on in-memory state, asserting the graded leverage moment."""
import asyncio

from app import call_driver, closer_logic, store, tools
from app.caller import run_negotiation
from app.call_driver import SimulatedCallDriver
from app.models import JobSpec

call_driver.SPEED = 0  # run the simulated calls instantly


def _run(job_id):
    # Inject the simulated driver explicitly so the test never depends on NEGOTIATOR_CALL_DRIVER / .env.
    asyncio.run(run_negotiation(job_id, driver=SimulatedCallDriver()))


def _seed_job() -> JobSpec:
    store.reset()
    job = JobSpec(
        category="hvac",
        region="charlotte-nc",
        unit_type="2-bed rental unit",
        description="AC runs but isn't cooling.",
        scope_items=["Diagnose no-cool", "Recharge refrigerant", "Replace capacitor"],
        urgency="urgent",
        confirmed=True,
        status="confirmed",
    )
    return store.put_job(job)


def test_full_loop_leverage_beats_best_baseline():
    job = _seed_job()
    _run(job.job_id)

    quotes = store.get_quotes(job.job_id)
    assert len(quotes) == 3, "expected 2 baseline + 1 leverage quote"

    baseline = [q for q in quotes if q.phase == "baseline"]
    leverage = [q for q in quotes if q.phase == "leverage"]
    assert len(baseline) == 2 and len(leverage) == 1

    lev = leverage[0]
    bench = tools.get_price_benchmark(job.category, job.region)
    best_prior = closer_logic.choose_leverage_quote(baseline, bench)

    # The graded moment: the leverage call's final price beats the best credible baseline...
    assert lev.final_total < best_prior.total, "leverage did not move the price below the best prior"
    # ...and it moved DOWN from its own opening because of the negotiation.
    assert lev.final_total < lev.opening_total
    assert lev.negotiated is True

    assert store.get_job(job.job_id).status == "complete"


def test_report_has_redflag_and_favoritism():
    job = _seed_job()
    _run(job.job_id)

    quotes = store.get_quotes(job.job_id)
    bench = tools.get_price_benchmark(job.category, job.region)
    ranked = closer_logic.rank_quotes(quotes, bench)
    favoritism = closer_logic.check_vendor_favoritism(store.selection_history(), quotes)

    # Queen City's lowball should be flagged suspiciously_low.
    lowball = [r for r in ranked if not r["credible"]]
    assert any("Queen City" in r["vendor_name"] for r in lowball)

    # Preferred vendor Piedmont should be favoritism-flagged.
    assert any(f["vendor"] == "Piedmont Air Solutions" for f in favoritism)


def test_evidence_bundle_covers_four_points():
    job = _seed_job()
    _run(job.job_id)
    bundle = closer_logic.build_evidence_bundle(job.job_id)
    assert len(bundle) == 3
    for call in bundle:
        ev = call["evidence"]
        assert ev is not None
        assert ev["disclosure"]["disclosed_ai"] is True
        assert ev["honesty_constraint"]["invented_bid"] is False
        assert ev["structured_ending"]["outcome"] == "itemized_quote"
        assert ev["friction_survived"]["friction_type"] != "none"
