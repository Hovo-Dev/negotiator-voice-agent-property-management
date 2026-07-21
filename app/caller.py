"""Caller orchestration — Phase A parallel baseline calls, Phase B sequential leverage call.

This is the required non-parallel structure: the leverage call cannot start until the
baseline calls have produced real prices to leverage.
"""
from __future__ import annotations

import asyncio
import os

from . import store, tools
from .call_driver import CallDriver, SimulatedCallDriver
from .closer_logic import choose_leverage_quote


def get_driver() -> CallDriver:
    """Pick the caller backend from NEGOTIATOR_CALL_DRIVER (default: simulated)."""
    if os.getenv("NEGOTIATOR_CALL_DRIVER", "simulated").lower() == "elevenlabs":
        from .elevenlabs_driver import ElevenLabsCallDriver  # imported lazily; needs env keys
        return ElevenLabsCallDriver()
    return SimulatedCallDriver()


async def run_negotiation(job_id: str, driver: CallDriver | None = None) -> None:
    """Drive the full call sequence for a confirmed job. Mutates in-memory state as it goes."""
    driver = driver or get_driver()
    job = store.get_job(job_id)
    if job is None:
        return
    job.status = "negotiating"

    vendors = store.vendors_for_category(job.category)
    if len(vendors) < 2:
        job.status = "complete"
        return

    baseline_vendors = vendors[:2]
    leverage_vendor = vendors[2] if len(vendors) > 2 else vendors[1]
    bench = tools.get_price_benchmark(job.category, job.region)

    # ---- Phase A: baseline calls, truly in parallel, no leverage ----------
    await asyncio.gather(*[driver.place_call(job, v) for v in baseline_vendors])

    # ---- Pick leverage: lowest CREDIBLE (non-lowball) baseline quote ------
    baseline_quotes = [q for q in store.get_quotes(job_id) if q.phase == "baseline"]
    best = choose_leverage_quote(baseline_quotes, bench)
    leverage = None
    if best is not None:
        leverage = {
            "total": best.total,
            "source_vendor": best.vendor_name,
            "source_call_id": best.call_id,
        }

    # ---- Phase B: single sequential call, armed with the leverage ---------
    await driver.place_call(job, leverage_vendor, leverage=leverage)

    job.status = "complete"
