"""The Closer — deterministic ranking, red-flag detection, favoritism detection, evidence.

ZERO model calls live here. Numbers, rankings, and flags are code; only the final
plain-language prose (recommender.py) touches an LLM, and it never re-ranks.
"""
from __future__ import annotations

from typing import Optional

from .models import LineItem, Quote

# A quote this far (or more) below the market median is a warning, not a win — the brief's
# "treat anything 30% below the competition as a red flag" rule.
RED_FLAG_BELOW_MEDIAN_PCT = 0.30


def flag_quote(total: Optional[float], line_items: list[LineItem], benchmark: dict) -> list[str]:
    """Deterministic red flags for a single quote. Unpriced quotes carry no price flags."""
    if total is None:
        return []
    flags: list[str] = []
    median = benchmark.get("median") if benchmark else None
    if median and total <= median * (1 - RED_FLAG_BELOW_MEDIAN_PCT):
        pct = round((1 - total / median) * 100)
        flags.append(
            f"suspiciously_low: {pct}% below the ${median:.0f} market median "
            f"— likely a lowball that upcharges later"
        )
    if not line_items:
        flags.append("no_itemization: total given without a line-item breakdown")
    return flags


def rank_quotes(quotes: list[Quote], benchmark: dict) -> list[dict]:
    """Rank PRICED quotes cheapest-first, annotating red flags and credibility.

    Quotes without a total (declines, callbacks, failures) are excluded here and
    surfaced separately via unresolved_calls()."""
    rows: list[dict] = []
    for q in quotes:
        if q.total is None:
            continue
        flags = flag_quote(q.total, q.line_items, benchmark)
        rows.append(
            {
                "quote": q.model_dump(),
                "vendor_name": q.vendor_name,
                "total": q.total,
                "phase": q.phase,
                "is_preferred_vendor": q.is_preferred_vendor,
                "red_flags": flags,
                "credible": not any(f.startswith("suspiciously_low") for f in flags),
            }
        )
    rows.sort(key=lambda r: r["total"])
    if rows:
        lowest = rows[0]["total"]
        for r in rows:
            r["is_lowest"] = r["total"] == lowest
    return rows


def choose_leverage_quote(quotes: list[Quote], benchmark: dict) -> Optional[Quote]:
    """Pick the quote to wield as leverage: the lowest CREDIBLE (non-lowball) quote.

    Using a suspiciously-low quote as leverage would be self-defeating (it's likely fake),
    so we filter those out first, then take the cheapest legitimate one.
    """
    priced = [q for q in quotes if q.total is not None]
    if not priced:
        return None
    credible = [q for q in priced if not any(f.startswith("suspiciously_low") for f in flag_quote(q.total, q.line_items, benchmark))]
    pool = credible or priced
    return min(pool, key=lambda q: q.total)


def check_vendor_favoritism(
    selection_history: dict,
    quotes: Optional[list[Quote]] = None,
    min_selections: int = 4,
    lowest_ratio_threshold: float = 0.40,
) -> list[dict]:
    """Flag a vendor that keeps winning selection despite rarely being the lowest bid.

    This is the product's unique differentiator — no competitor flags favoritism/kickbacks.
    """
    awards = selection_history.get("awards", []) if selection_history else []
    stats: dict[str, dict] = {}
    for a in awards:
        v = a.get("awarded_to")
        if not v:
            continue
        s = stats.setdefault(v, {"vendor": v, "times_selected": 0, "times_lowest": 0})
        s["times_selected"] += 1
        if a.get("lowest_bidder") == v:
            s["times_lowest"] += 1

    flags: list[dict] = []
    for v, s in stats.items():
        if s["times_selected"] >= min_selections:
            ratio = s["times_lowest"] / s["times_selected"]
            if ratio < lowest_ratio_threshold:
                flags.append(
                    {
                        "vendor": v,
                        "times_selected": s["times_selected"],
                        "times_lowest": s["times_lowest"],
                        "lowest_ratio": round(ratio, 2),
                        "reason": (
                            f"Awarded {s['times_selected']} recent jobs but was the lowest bid "
                            f"only {s['times_lowest']} times ({round(ratio * 100)}%). "
                            f"Possible favoritism/kickback — verify before re-selecting."
                        ),
                    }
                )
    return flags


def unresolved_calls(job_id: str) -> list[dict]:
    """Calls that produced no usable price — declines, callbacks, no-answers, failures.

    Keyed off CallRecords (not quotes) so calls that never logged anything are caught too."""
    from . import store  # local import to keep the pure functions store-free

    rows: list[dict] = []
    for c in store.get_calls_for_job(job_id):
        if c.quote is not None and c.quote.total is not None:
            continue
        rows.append(
            {
                "call_id": c.call_id,
                "vendor_name": c.vendor_name,
                "phase": c.phase,
                "status": c.status,
                "outcome": c.quote.outcome if c.quote else None,
            }
        )
    return rows


def build_evidence_bundle(job_id: str) -> list[dict]:
    """Per-call transcript + the four conversation-evidence fields + the quote."""
    from . import store  # local import to keep the pure functions store-free

    bundle = []
    for c in store.get_calls_for_job(job_id):
        bundle.append(
            {
                "call_id": c.call_id,
                "vendor_name": c.vendor_name,
                "phase": c.phase,
                "status": c.status,
                "transcript": [t.model_dump() for t in c.transcript],
                "evidence": c.evidence.model_dump() if c.evidence else None,
                "quote": c.quote.model_dump() if c.quote else None,
            }
        )
    return bundle
