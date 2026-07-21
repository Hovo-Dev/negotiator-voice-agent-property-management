"""CallDriver interface + SimulatedCallDriver.

`SimulatedCallDriver` stands in for real telephony: it plays scripted vendor counterparts
with distinct negotiation styles (tough / stonewaller / upseller), grounds each quote in
the price benchmark, fires log_quote mid-call (so the dashboard fills live), and records a
transcript plus the four-point ConversationEvidence.

A future `ElevenLabsCallDriver` implements the same `place_call` signature and slots in
with no other changes — the caller, tools, and dashboard don't know the difference.
"""
from __future__ import annotations

import asyncio
import os
import time
from abc import ABC, abstractmethod
from typing import Optional

from . import store, tools
from .models import CallRecord, ConversationEvidence, LineItem, Quote, TranscriptTurn

SPEED = float(os.getenv("NEGOTIATOR_SIM_SPEED", "1.0"))  # set 0 in tests for instant runs


async def _pause(seconds: float) -> None:
    if SPEED > 0:
        await asyncio.sleep(seconds * SPEED)


def _round(x: float) -> int:
    return int(round(x))


def _itemize(total: int, flat_fees: list[dict], upsells: list[dict], parts_label: str) -> list[LineItem]:
    """Split a total into plausible line items that sum EXACTLY to `total`."""
    fixed = sum(f["amount"] for f in flat_fees) + sum(u["amount"] for u in upsells)
    remaining = total - fixed
    labor = _round(remaining * 0.6)
    parts = remaining - labor
    items = [LineItem(label=f["label"], amount=f["amount"]) for f in flat_fees]
    items.append(LineItem(label="Labor", amount=labor))
    items.append(LineItem(label=parts_label, amount=parts))
    items += [LineItem(label=u["label"], amount=u["amount"]) for u in upsells]
    return items


class CallDriver(ABC):
    @abstractmethod
    async def place_call(self, job, vendor: dict, leverage: Optional[dict] = None) -> CallRecord:
        ...


class SimulatedCallDriver(CallDriver):
    async def place_call(self, job, vendor: dict, leverage: Optional[dict] = None) -> CallRecord:
        profile = vendor.get("_sim_profile", {})
        style = profile.get("style", "tough")
        phase = "leverage" if leverage else "baseline"
        parts_label = "Parts / refrigerant" if job.category == "hvac" else "Parts & materials"

        call = CallRecord(
            job_id=job.job_id,
            vendor_name=vendor["name"],
            vendor_phone=vendor.get("phone", ""),
            is_preferred_vendor=vendor.get("is_preferred_vendor", False),
            phase=phase,
        )
        store.register_call(call)

        company = store.company_name()
        scope = ", ".join(job.scope_items) or job.description
        bench = tools.get_price_benchmark(job.category, job.region)
        median = bench.get("median") or 400

        flat_fees = profile.get("flat_fees", [])
        upsells = profile.get("upsell_extras", [])
        flat_total = sum(f["amount"] for f in flat_fees)
        upsell_total = sum(u["amount"] for u in upsells)
        base = _round(median * profile.get("base_multiplier", 1.0))
        opening_total = base + flat_total + (upsell_total if style == "upseller" else 0)

        # ---- Dialing -> in progress -------------------------------------
        await _pause(0.6)
        call.status = "in_progress"
        disclosure_line = (
            f"Hi, this is an AI scheduling assistant calling on behalf of {company}. "
            f"I'm lining up a repair — do you have a minute for a quick quote?"
        )
        call.transcript.append(TranscriptTurn(speaker="agent", text=disclosure_line))
        job_line = f"It's a {job.unit_type or 'unit'} in {job.region}. {job.description} Scope: {scope}."

        handled_robot = False
        # ---- Style-specific negotiation ---------------------------------
        if style == "tough":
            handled_robot = True
            call.transcript += [
                TranscriptTurn(speaker="vendor", text="Wait — an AI? Am I talking to a robot?"),
                TranscriptTurn(speaker="agent", text="Yes, I'm an AI assistant, but I'm booking a real job for a real property manager. Happy to keep it quick."),
                TranscriptTurn(speaker="vendor", text="Fine. I'm between calls, so make it fast. What is it?"),
                TranscriptTurn(speaker="agent", text=job_line),
                TranscriptTurn(speaker="vendor", text=f"That's an ${flat_total:.0f} diagnostic and about ${base:.0f} on the repair. That price is firm."),
            ]
            friction = {"friction_type": "multitasking", "line": "Vendor was 'between calls' and rushed; agent kept it concise and still pinned a firm number."}

        elif style == "stonewaller":
            low = opening_total
            call.transcript += [
                TranscriptTurn(speaker="vendor", text="We don't really give prices over the phone."),
                TranscriptTurn(speaker="agent", text="Totally understand — even a ballpark range helps me compare fairly. Worst case, what would this run?"),
                TranscriptTurn(speaker="agent", text=job_line),
                TranscriptTurn(speaker="vendor", text=f"...I mean, could be around three-something. Maybe ${low - 8:.0f} to ${low + 10:.0f}."),
                TranscriptTurn(speaker="agent", text=f"So if I book you, I can hold you to ${low:.0f} for that exact scope?"),
                TranscriptTurn(speaker="vendor", text="Roughly, yeah."),
            ]
            friction = {"friction_type": "no_price_over_phone", "line": "Vendor refused to quote; agent asked for a range and pinned it to a single number."}

        else:  # upseller
            call.transcript += [
                TranscriptTurn(speaker="agent", text=job_line),
                TranscriptTurn(speaker="vendor", text=f"Sure — ${flat_total:.0f} diagnostic, ${base:.0f} for the repair, and I'd really recommend a surge protector and our annual filter package. Comes to ${opening_total:.0f}."),
            ]
            friction = {"friction_type": "hard_sell", "line": "Vendor padded the quote with add-ons; agent challenged each one against the confirmed scope."}

        await _pause(0.8)

        # ---- Determine the final number ---------------------------------
        final_total = opening_total
        negotiated = False
        leverage_source_call = ""
        display_upsells = upsells if style == "upseller" else []

        if leverage:
            lev_total = leverage["total"]
            leverage_source_call = leverage.get("source_call_id", "")
            call.status = "negotiating"
            stripped_total = opening_total - (upsell_total if style == "upseller" else 0)
            reservation_total = _round(median * profile.get("reservation_multiplier", 1.0)) + flat_total
            target = _round(lev_total * 0.90)
            final_total = max(reservation_total, min(stripped_total, target))
            negotiated = final_total != opening_total
            display_upsells = []  # upsells challenged off

            call.transcript += [
                TranscriptTurn(
                    speaker="agent",
                    text=(
                        f"Appreciate it, but those add-ons aren't in scope for this repair — let's drop them. "
                        f"Also, I already have a firm quote at ${lev_total:.0f} from {leverage.get('source_vendor', 'another licensed vendor')} "
                        f"for the exact same job. Can you beat it?"
                    ),
                ),
                TranscriptTurn(speaker="vendor", text=f"...Let me see. Without the add-ons, and to win it — I can do ${final_total:.0f}. That's as low as I can go."),
                TranscriptTurn(speaker="agent", text=f"${final_total:.0f} it is. Can you send that as an itemized written quote?"),
                TranscriptTurn(speaker="vendor", text="Yep, sending it over now."),
            ]
            await _pause(1.0)

        # ---- Build the structured quote & log it ------------------------
        line_items = _itemize(final_total, flat_fees, display_upsells, parts_label)
        quote = Quote(
            job_id=job.job_id,
            call_id=call.call_id,
            vendor_name=vendor["name"],
            vendor_phone=vendor.get("phone", ""),
            is_preferred_vendor=vendor.get("is_preferred_vendor", False),
            line_items=line_items,
            total=final_total,
            phase=phase,
            opening_total=opening_total,
            final_total=final_total,
            negotiated=negotiated,
            outcome="itemized_quote",
        )
        tools.log_quote(quote)  # fires mid-call -> dashboard updates live

        # ---- Evidence (the brief's four points) -------------------------
        call.evidence = ConversationEvidence(
            call_id=call.call_id,
            disclosure={
                "disclosed_ai": True,
                "handled_robot_question": handled_robot,
                "line": disclosure_line,
            },
            friction_survived=friction,
            honesty_constraint={
                "invented_inventory": False,
                "invented_bid": False,
                "leverage_source_call_id": leverage_source_call,
                "line": (
                    f"Leverage cited a real ${leverage['total']:.0f} quote gathered earlier this session."
                    if leverage
                    else "Described only the confirmed scope; no other vendor or price mentioned."
                ),
            },
            structured_ending={
                "outcome": "itemized_quote",
                "line": f"Closed with an itemized total of ${final_total:.0f}, to be sent in writing.",
            },
        )
        call.quote = quote
        call.status = "quoted"
        call.ended_at = time.time()
        return call
