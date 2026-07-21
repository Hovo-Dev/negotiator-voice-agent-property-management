"""Agent tools, also exposed as HTTP webhooks in main.py.

These are the two tools a real ElevenLabs agent would call mid-conversation:
  - get_price_benchmark(category, region): sanity-check a number against market data
  - log_quote(quote): write a structured quote into the backend the moment it's heard
`log_quote` firing mid-call is what makes the dashboard fill in live during the demo.
"""
from __future__ import annotations

from typing import Optional

from . import store
from .models import Quote


def get_price_benchmark(category: str, region: str) -> dict:
    for b in store.benchmarks():
        if b["category"] == category and b["region"] == region:
            return {
                "category": category,
                "region": region,
                "low": b["low"],
                "median": b["median"],
                "high": b["high"],
                "found": True,
            }
    # Fall back to any row for the category (region-agnostic) so callers still get a median.
    for b in store.benchmarks():
        if b["category"] == category:
            return {
                "category": category,
                "region": region,
                "low": b["low"],
                "median": b["median"],
                "high": b["high"],
                "found": False,
            }
    return {"category": category, "region": region, "low": None, "median": None, "high": None, "found": False}


def log_quote(quote: Quote) -> dict:
    store.add_quote(quote.job_id, quote)
    return {"logged": True, "quote_id": quote.quote_id, "total": quote.total, "outcome": quote.outcome}
