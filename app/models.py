"""Pydantic models — the shared shapes that flow through intake -> calls -> report.

These mirror schemas/schemas.json and schemas/conversation_evidence_schema.json. Pydantic
is the runtime source of truth; the JSON Schemas are used to validate LLM intake output.
"""
from __future__ import annotations

import time
import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

Category = Literal["hvac", "plumbing", "electrical", "appliance-repair", "general", "roofing"]
Urgency = Literal["routine", "urgent", "emergency"]
Phase = Literal["baseline", "leverage"]
Outcome = Literal[
    "itemized_quote", "callback_commitment", "documented_decline", "no_answer", "technical_failure"
]


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


class LineItem(BaseModel):
    label: str
    amount: float


class JobSpec(BaseModel):
    job_id: str = Field(default_factory=lambda: _id("job"))
    category: Category = "general"
    region: str = ""
    unit_type: str = ""
    address_hint: str = ""
    description: str = ""
    equipment: str = ""                       # e.g. "central AC, ~8yr"
    occupied: Optional[bool] = None           # is the unit tenant-occupied?
    scope_items: list[str] = Field(default_factory=list)
    access_notes: str = ""
    urgency: Urgency = "routine"
    approval_cap: Optional[float] = None       # not-to-exceed $ (also the Phase-B lever)
    preferred_time: str = ""
    warranty_note: str = ""
    confirmed: bool = False
    outreach_consent: bool = False             # separate authorization to actually call vendors
    consent_at: Optional[float] = None         # when consent was granted (auditable record)
    status: Literal["draft", "confirmed", "negotiating", "complete"] = "draft"


class TranscriptTurn(BaseModel):
    speaker: Literal["agent", "vendor"]
    text: str


class ConversationEvidence(BaseModel):
    """The brief's four Conversation Requirement points, cited per call."""
    call_id: str
    disclosure: dict
    friction_survived: dict
    honesty_constraint: dict
    structured_ending: dict


class Quote(BaseModel):
    quote_id: str = Field(default_factory=lambda: _id("q"))
    job_id: str
    call_id: str = ""
    vendor_name: str
    vendor_phone: str = ""
    is_preferred_vendor: bool = False
    line_items: list[LineItem] = Field(default_factory=list)
    total: Optional[float] = None              # None is legal for non-priced outcomes
    currency: str = "USD"
    phase: Phase
    opening_total: Optional[float] = None
    final_total: Optional[float] = None
    negotiated: bool = False
    outcome: Outcome = "itemized_quote"
    red_flags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _price_matches_outcome(self) -> "Quote":
        if self.outcome == "itemized_quote" and self.total is None:
            raise ValueError("itemized_quote requires a total")
        return self


class CallRecord(BaseModel):
    call_id: str = Field(default_factory=lambda: _id("call"))
    job_id: str
    vendor_name: str
    vendor_phone: str = ""
    is_preferred_vendor: bool = False
    phase: Phase
    status: Literal["dialing", "in_progress", "negotiating", "quoted", "failed"] = "dialing"
    transcript: list[TranscriptTurn] = Field(default_factory=list)
    evidence: Optional[ConversationEvidence] = None
    quote: Optional[Quote] = None
    recording_url: Optional[str] = None       # set by the real-call post-call webhook
    external_id: Optional[str] = None          # ElevenLabs conversation_id, for real calls
    started_at: float = Field(default_factory=time.time)
    ended_at: Optional[float] = None
