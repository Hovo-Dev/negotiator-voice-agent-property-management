"""Estimator (intake) — free text -> structured job_spec, then ask only the missing gaps.

Flow (text-only): extract everything we can from the user's text, detect which REQUIRED
intake fields are still missing, and ask for them in ONE batched follow-up. The user's
answer text is merged back in (filling only the gaps) until the spec is complete. Then the
user confirms and calls unlock.

Pluggable LLM extraction with a deterministic keyword/regex fallback so intake works offline.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from jsonschema import ValidationError, validate

from . import llm
from .models import JobSpec

_SCHEMAS = json.loads((Path(__file__).resolve().parent.parent / "schemas" / "schemas.json").read_text())
JOB_SPEC_SCHEMA = _SCHEMAS["job_spec_schema"]

# The shortlist a professional estimator must have before a phone quote is binding, not bait.
REQUIRED_FOR_INTAKE = [
    "category", "description", "equipment", "region",
    "address_hint", "occupied", "access_notes", "urgency", "approval_cap",
]

# The question asked for each field when it's missing (batched into one message).
FIELD_QUESTIONS = {
    "category": "what type of work is it — HVAC, plumbing, electrical, appliance, or general?",
    "description": "what's the problem / symptom?",
    "equipment": "what's the equipment and roughly how old (e.g. central AC, heat pump, furnace, ~age)?",
    "region": "which city or market is the property in?",
    "address_hint": "which property and unit is this?",
    "occupied": "is the unit currently occupied by a tenant?",
    "access_notes": "how will the tech get in — lockbox, gate code, tenant availability, roof/attic access?",
    "urgency": "how urgent is it — emergency, urgent, or routine?",
    "approval_cap": "what's the not-to-exceed amount before you need to sign off?",
}

_CATEGORY_KEYWORDS = {
    "hvac": ["ac", "a/c", "air condition", "hvac", "heat", "furnace", "cooling", "thermostat", "compressor", "refrigerant", "condenser", "heat pump", "mini-split", "mini split"],
    "plumbing": ["leak", "drain", "pipe", "water heater", "toilet", "faucet", "clog", "sewer"],
    "electrical": ["outlet", "wiring", "breaker", "panel", "electrical", "light", "circuit"],
    "appliance-repair": ["dishwasher", "washer", "dryer", "refrigerator", "fridge", "oven", "appliance"],
    "roofing": ["roof", "shingle", "gutter"],
}
_URGENCY_KEYWORDS = {
    "emergency": ["emergency", "flooding", "no heat", "no power", "gas smell", "burst"],
    "urgent": ["urgent", "asap", "today", "tenant complain", "no cooling", "not working", "soon"],
}
_EQUIPMENT_KEYWORDS = {
    "central AC": ["central ac", "central air"],
    "heat pump": ["heat pump"],
    "furnace": ["furnace"],
    "mini-split": ["mini-split", "mini split", "ductless"],
    "condenser": ["condenser"],
    "air handler": ["air handler"],
    "water heater": ["water heater"],
    "boiler": ["boiler"],
}
_CITY_TO_REGION = {
    "charlotte": "charlotte-nc", "rock hill": "charlotte-nc", "concord": "charlotte-nc",
    "raleigh": "raleigh-nc", "durham": "raleigh-nc", "cary": "raleigh-nc",
}
_ACCESS_HINTS = ["lockbox", "gate", "key", "code", "attic", "roof", "crawl", "basement",
                 "tenant home", "tenant available", "after ", "call ahead", "supra"]
_OCCUPIED_TRUE = ["tenant", "occupied", "resident", "renter"]
_OCCUPIED_FALSE = ["vacant", "unoccupied", "empty unit", "turnover"]


def _extract_access(text: str) -> str:
    """Keep only the comma/semicolon-separated clauses that describe site access."""
    parts = re.split(r"[,;]", text)
    hits = [p.strip() for p in parts if any(k in p.lower() for k in _ACCESS_HINTS)]
    return ", ".join(hits)


def _heuristic_extract(text: str) -> dict:
    """Best-effort field extraction from free text. Only includes fields it can determine."""
    lowered = text.lower()
    out: dict = {"description": text.strip()}

    for cat, kws in _CATEGORY_KEYWORDS.items():
        if any(k in lowered for k in kws):
            out["category"] = cat
            break

    for level, kws in _URGENCY_KEYWORDS.items():
        if any(k in lowered for k in kws):
            out["urgency"] = level
            break

    for city, region in _CITY_TO_REGION.items():
        if city in lowered:
            out["region"] = region
            break

    equip = next((label for label, kws in _EQUIPMENT_KEYWORDS.items() if any(k in lowered for k in kws)), None)
    age = re.search(r"(\d{1,2})\s*(?:years?|yrs?|y/o|yo)\b", lowered)
    if equip or age:
        out["equipment"] = ", ".join(p for p in [equip, f"~{age.group(1)}yr" if age else None] if p)

    addr = re.search(r"\b(?:unit|apt|apartment|suite|ste|#)\s*#?\s*([\w-]+)\b", text, re.IGNORECASE)
    if addr:
        out["address_hint"] = f"Unit {addr.group(1)}"

    if any(k in lowered for k in _OCCUPIED_FALSE):
        out["occupied"] = False
    elif any(k in lowered for k in _OCCUPIED_TRUE):
        out["occupied"] = True

    access = _extract_access(text)
    if access:
        out["access_notes"] = access

    cap = re.search(r"(?:up to|not to exceed|nte|cap(?:ped)?(?:\s*at)?|budget(?:\s*of)?|under|max(?:imum)?)\s*\$?\s*([\d,]+)", lowered)
    if cap:
        out["approval_cap"] = float(cap.group(1).replace(",", ""))

    return out


async def _extract(text: str) -> dict:
    """LLM extraction if available, else heuristic. Returns a partial job_spec dict."""
    spec = await llm.extract_job_spec(text)
    if not spec:
        spec = _heuristic_extract(text)
    return {k: v for k, v in spec.items() if k in JOB_SPEC_SCHEMA["properties"]}


def _validate(spec_dict: dict) -> None:
    try:
        validate(spec_dict, JOB_SPEC_SCHEMA)
    except ValidationError as exc:
        raise ValueError(f"Job spec failed schema validation: {exc.message}") from exc


def _is_missing(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def missing_required(spec: JobSpec) -> list[str]:
    """Required intake fields the spec still lacks."""
    return [f for f in REQUIRED_FOR_INTAKE if _is_missing(getattr(spec, f))]


def build_followup(gaps: list[str]) -> str | None:
    """One batched follow-up question covering every missing field."""
    if not gaps:
        return None
    questions = [FIELD_QUESTIONS[f] for f in gaps if f in FIELD_QUESTIONS]
    numbered = " ".join(f"({i + 1}) {q}" for i, q in enumerate(questions))
    return f"A few details so every vendor quotes the same job: {numbered}"


async def build_job_spec(mode: str, content) -> JobSpec:
    """mode='structured' -> validate a full dict; otherwise LLM/heuristic-extract from text."""
    if mode == "structured" and isinstance(content, dict):
        spec_dict = {k: v for k, v in content.items() if k in JOB_SPEC_SCHEMA["properties"]}
    else:
        text = content if isinstance(content, str) else json.dumps(content)
        spec_dict = await _extract(text)
        spec_dict.setdefault("description", text.strip())  # always keep the raw problem statement
    _validate(spec_dict)
    return JobSpec(**spec_dict)


async def refine(spec: JobSpec, text: str) -> JobSpec:
    """Merge a follow-up answer into the spec, filling ONLY the fields that are still missing."""
    extracted = await _extract(text)
    for field, value in extracted.items():
        if field == "description":
            continue  # don't overwrite the original problem statement with the answer text
        if _is_missing(getattr(spec, field)) and not _is_missing(value):
            setattr(spec, field, value)
    # Fallback: if access is still missing, pull just the access-relevant clauses from the answer.
    if "access_notes" in missing_required(spec):
        access = _extract_access(text)
        if access:
            spec.access_notes = access
    return spec
