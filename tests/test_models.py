"""Outcome-conditional Quote validation: totals are only mandatory for itemized quotes."""
import pytest
from pydantic import ValidationError

from app.models import Quote


def test_itemized_quote_requires_total():
    with pytest.raises(ValidationError):
        Quote(job_id="j", vendor_name="V", phase="baseline", outcome="itemized_quote", total=None)


def test_non_priced_outcomes_allow_missing_total():
    for outcome in ("callback_commitment", "documented_decline", "no_answer", "technical_failure"):
        q = Quote(job_id="j", vendor_name="V", phase="baseline", outcome=outcome, total=None)
        assert q.total is None and q.outcome == outcome


def test_itemized_quote_with_total_still_fine():
    q = Quote(job_id="j", vendor_name="V", phase="baseline", outcome="itemized_quote", total=500)
    assert q.total == 500
