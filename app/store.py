"""In-memory stores + config loaders. No database — this is the whole persistence layer.

Everything lives in module-level dicts/lists for the lifetime of the process. Config files
(vendor panel, benchmarks, selection history) are read from disk and cached; call reload()
to pick up edits without restarting.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .models import CallRecord, JobSpec, Quote

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"

# ---- In-memory state -------------------------------------------------------
JOBS: dict[str, JobSpec] = {}
CALLS: dict[str, CallRecord] = {}          # call_id -> CallRecord
QUOTES: dict[str, list[Quote]] = {}        # job_id  -> [Quote]

# ---- Config cache ----------------------------------------------------------
_vendor_panel: Optional[dict] = None
_benchmarks: Optional[list[dict]] = None
_selection_history: Optional[dict] = None


def _read(name: str) -> dict:
    with open(CONFIG_DIR / name, "r", encoding="utf-8") as fh:
        return json.load(fh)


def reload() -> None:
    """Drop the config cache so the next access re-reads from disk."""
    global _vendor_panel, _benchmarks, _selection_history
    _vendor_panel = None
    _benchmarks = None
    _selection_history = None


# ---- Config accessors ------------------------------------------------------
def vendor_panel() -> dict:
    global _vendor_panel
    if _vendor_panel is None:
        _vendor_panel = _read("vendor_panel.json")
    return _vendor_panel


def company_name() -> str:
    return vendor_panel().get("company_name", "the property manager")


def vendors_for_category(category: str) -> list[dict]:
    return list(vendor_panel().get("panel", {}).get(category, []))


def benchmarks() -> list[dict]:
    global _benchmarks
    if _benchmarks is None:
        _benchmarks = _read("price_benchmarks.json").get("benchmarks", [])
    return _benchmarks


def selection_history() -> dict:
    global _selection_history
    if _selection_history is None:
        _selection_history = _read("selection_history.json")
    return _selection_history


# ---- Job / call / quote state ---------------------------------------------
def put_job(job: JobSpec) -> JobSpec:
    JOBS[job.job_id] = job
    return job


def get_job(job_id: str) -> Optional[JobSpec]:
    return JOBS.get(job_id)


def register_call(call: CallRecord) -> CallRecord:
    CALLS[call.call_id] = call
    return call


def get_call(call_id: str) -> Optional[CallRecord]:
    return CALLS.get(call_id)


def get_calls_for_job(job_id: str) -> list[CallRecord]:
    calls = [c for c in CALLS.values() if c.job_id == job_id]
    calls.sort(key=lambda c: c.started_at)
    return calls


def add_quote(job_id: str, quote: Quote) -> Quote:
    QUOTES.setdefault(job_id, []).append(quote)
    return quote


def get_quotes(job_id: str) -> list[Quote]:
    return list(QUOTES.get(job_id, []))


def reset() -> None:
    """Wipe all runtime state (used by tests)."""
    JOBS.clear()
    CALLS.clear()
    QUOTES.clear()
