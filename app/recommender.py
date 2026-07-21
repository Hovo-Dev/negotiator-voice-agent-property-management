"""Plain-language recommendation — one pluggable LLM call over PRE-COMPUTED facts.

The deterministic Closer has already ranked and flagged everything. This module only turns
those facts into prose; it never re-ranks or invents numbers. Falls back to a template when
no LLM is available.
"""
from __future__ import annotations

import json
from typing import Optional

from . import llm


def _winner(ranked: list[dict]) -> Optional[dict]:
    return next((r for r in ranked if r.get("credible")), ranked[0] if ranked else None)


def _template(job, ranked: list[dict], favoritism: list[dict], leverage_ctx: Optional[dict]) -> str:
    lines: list[str] = []
    win = _winner(ranked)
    if win:
        lines.append(
            f"Recommended: {win['vendor_name']} at ${win['total']:.0f} — the lowest credible quote for this {job.category} job."
        )
    for r in ranked:
        if not r.get("credible") and r.get("red_flags"):
            lines.append(
                f"Caution: {r['vendor_name']}'s ${r['total']:.0f} looks cheapest, but {r['red_flags'][0]} Treat it as a warning, not a win."
            )
    for f in favoritism:
        lines.append(f"Favoritism flag — {f['vendor']}: {f['reason']}")
    if leverage_ctx and leverage_ctx.get("final") != leverage_ctx.get("opening"):
        lines.append(
            f"Leverage worked: citing {leverage_ctx['prior_vendor']}'s ${leverage_ctx['prior_total']:.0f} quote moved "
            f"{leverage_ctx['vendor']} from ${leverage_ctx['opening']:.0f} to ${leverage_ctx['final']:.0f} "
            f"(${leverage_ctx['opening'] - leverage_ctx['final']:.0f} off), beating the prior best by "
            f"${leverage_ctx['beat']:.0f}."
        )
    return " ".join(lines)


async def recommend(job, ranked: list[dict], favoritism: list[dict], leverage_ctx: Optional[dict]) -> dict:
    facts = json.dumps(
        {
            "job": {"category": job.category, "region": job.region, "description": job.description},
            "ranked_quotes": [
                {"vendor": r["vendor_name"], "total": r["total"], "phase": r["phase"],
                 "credible": r.get("credible"), "red_flags": r.get("red_flags")}
                for r in ranked
            ],
            "favoritism_flags": favoritism,
            "leverage": leverage_ctx,
        },
        indent=2,
    )
    text = await llm.recommendation(facts)
    if text:
        return {"text": text, "source": "llm"}
    return {"text": _template(job, ranked, favoritism, leverage_ctx), "source": "template"}
