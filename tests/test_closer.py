"""Unit tests for the deterministic Closer logic."""
from app import store
from app.closer_logic import (
    check_vendor_favoritism,
    choose_leverage_quote,
    flag_quote,
    rank_quotes,
    unresolved_calls,
)
from app.models import CallRecord, LineItem, Quote

BENCH = {"category": "hvac", "region": "charlotte-nc", "low": 280, "median": 520, "high": 1150}


def _q(vendor, total, phase="baseline", items=True, preferred=False):
    return Quote(
        job_id="job-x",
        vendor_name=vendor,
        total=total,
        phase=phase,
        is_preferred_vendor=preferred,
        line_items=[LineItem(label="Labor", amount=total)] if items else [],
    )


def test_flag_quote_flags_30pct_below_median():
    # 520 * 0.7 = 364 -> 322 is below the line
    assert any(f.startswith("suspiciously_low") for f in flag_quote(322, [LineItem(label="x", amount=322)], BENCH))
    # 500 is only ~4% below, not flagged
    assert not any(f.startswith("suspiciously_low") for f in flag_quote(500, [LineItem(label="x", amount=500)], BENCH))


def test_flag_quote_flags_missing_itemization():
    assert any(f.startswith("no_itemization") for f in flag_quote(500, [], BENCH))


def test_rank_quotes_orders_cheapest_first():
    ranked = rank_quotes([_q("A", 677), _q("B", 322), _q("C", 645)], BENCH)
    assert [r["vendor_name"] for r in ranked] == ["B", "C", "A"]
    assert ranked[0]["is_lowest"] is True
    # cheapest is the lowball -> not credible
    assert ranked[0]["credible"] is False
    assert ranked[1]["credible"] is True


def test_choose_leverage_skips_lowball():
    # 322 is cheapest but a lowball; 677 is the cheapest CREDIBLE quote
    best = choose_leverage_quote([_q("Piedmont", 677), _q("QueenCity", 322)], BENCH)
    assert best.vendor_name == "Piedmont"
    assert best.total == 677


def _unpriced(vendor, outcome="documented_decline"):
    return Quote(job_id="job-x", vendor_name=vendor, phase="baseline", outcome=outcome, total=None)


def test_flag_quote_ignores_unpriced():
    assert flag_quote(None, [], BENCH) == []


def test_rank_quotes_excludes_unpriced():
    ranked = rank_quotes([_q("A", 677), _unpriced("B"), _q("C", 645)], BENCH)
    assert [r["vendor_name"] for r in ranked] == ["C", "A"]


def test_choose_leverage_skips_unpriced():
    best = choose_leverage_quote([_unpriced("A"), _q("B", 677)], BENCH)
    assert best.vendor_name == "B"
    assert choose_leverage_quote([_unpriced("A"), _unpriced("B")], BENCH) is None


def test_unresolved_calls_catches_no_quote_and_unpriced_quote():
    store.reset()
    # call that never logged anything (e.g. no answer / crash)
    c1 = CallRecord(job_id="job-x", vendor_name="Ghost HVAC", phase="baseline", status="failed")
    store.register_call(c1)
    # call whose quote has no price (documented decline)
    c2 = CallRecord(job_id="job-x", vendor_name="Decline Bros", phase="baseline", status="quoted")
    c2.quote = _unpriced("Decline Bros")
    store.register_call(c2)
    # priced call — must NOT appear
    c3 = CallRecord(job_id="job-x", vendor_name="Piedmont", phase="leverage", status="quoted")
    c3.quote = _q("Piedmont", 645, phase="leverage")
    store.register_call(c3)

    rows = unresolved_calls("job-x")
    names = {r["vendor_name"] for r in rows}
    assert names == {"Ghost HVAC", "Decline Bros"}
    decline = next(r for r in rows if r["vendor_name"] == "Decline Bros")
    assert decline["outcome"] == "documented_decline"


def test_favoritism_flags_preferred_vendor_from_history():
    flags = check_vendor_favoritism(store.selection_history())
    vendors = {f["vendor"] for f in flags}
    assert "Piedmont Air Solutions" in vendors
    piedmont = next(f for f in flags if f["vendor"] == "Piedmont Air Solutions")
    assert piedmont["times_selected"] >= 4
    assert piedmont["lowest_ratio"] < 0.4
