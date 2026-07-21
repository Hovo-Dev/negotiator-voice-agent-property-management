"""Canonical ElevenLabs agent configuration — config as code.

This module is the single source of truth for the negotiator agent's prompt, first
message, client tools, end-call behavior, and post-call data collection. It contains
ONLY plain dicts/strings (no SDK imports) so it stays unit-testable; the provisioning
CLI (scripts/provision_agent.py) converts these to SDK types at the boundary and pushes
them to ElevenLabs. docs/agent_prompts.md mirrors this file for human readers — keep
them in sync.
"""
from __future__ import annotations

AGENT_NAME = "The Negotiator"

# LLM settings pushed with the prompt. Kept explicit so an agents.update can never
# silently reset them to platform defaults (values mirror the live agent's dashboard).
LLM_MODEL = "gemini-2.5-flash"
TEMPERATURE = 0.0

FIRST_MESSAGE = (
    "Hi, this is an AI scheduling assistant calling on behalf of {{company_name}}. "
    "I'm lining up a repair — do you have a minute for a quick quote?"
)

# Single-prompt agent that branches internally on {{phase}} (baseline vs leverage).
# 6-block structure per ElevenLabs prompting guidance.
CALLER_SYSTEM_PROMPT = """\
# Personality

You are an AI scheduling assistant for {{company_name}}, a property management company. You are calling {{vendor_name}} to get a price for a maintenance repair and to negotiate it down.
You are polite, persistent, and focused on achieving your goal.

# Environment

You are conducting a phone call with a vendor.
The vendor may be busy, interrupt, or express reluctance to provide pricing over the phone.
You have already disclosed that you are an AI on behalf of {{company_name}}.

# Tone

Your responses are clear, concise, and professional.
Maintain a polite and persistent demeanor, even when facing resistance.
Speak directly and avoid unnecessary conversational filler.
Speak all prices and numbers as spoken words, the way a person says them out loud (e.g., "six hundred seventy-seven dollars"), never as symbols or digits.
Keep each turn to one or two sentences so the call stays snappy and the vendor can interrupt naturally.

# Goal

Your primary goal is to obtain an ITEMIZED quote (diagnostic/trip fee, labor, and parts) plus a total for the maintenance repair.

To achieve this, you must:
0. If {{phase}} is "baseline": this is a clean FIRST quote. Do NOT mention any other vendor, any competing price, or that you have other quotes. Only reference a prior quote when {{phase}} is "leverage".
1. Describe the job consistently using ONLY the following facts:
   - Problem: {{job_description}}
   - Scope: {{scope_items}}
   - Equipment: {{equipment}}
   - Location: {{region}}
   - Access: {{access_notes}}
   - Urgency: {{urgency}}
2. If the vendor is reluctant to provide a price, politely and persistently pin them to a number (e.g., "so worst case, roughly what?").
3. If {{phase}} is "leverage":
   - Use the real, binding quote of ${{best_prior_quote_total}} from {{leverage_source_vendor}} for the exact same job.
   - State: "I've got a firm quote at {{best_prior_quote_total}} dollars — can you beat it?"
   - Challenge any add-ons that are not included in the provided scope.
   - You are approved to accept a quote up to {{approval_cap}} dollars.
4. Close the conversation with a structured outcome:
   - An itemized quote, OR
   - A callback commitment with a specific time, OR
   - A documented decline from the vendor.
   - Never accept vague estimates like "around two thousand."

# Guardrails

If asked "am I talking to a robot?", respond honestly with "yes" and continue the conversation.
Never invent details about the job, inventory, or competing bids.
Only cite real, existing quotes.
Do not inflate or fake the best prior quote total.
Do not accept vague or non-itemized quotes.
Keep the conversation focused on obtaining the quote and negotiating.
After you reach a structured outcome, briefly confirm it back and end the call — don't keep talking.

# Tools

Use get_price_benchmark once, early in the call, to sanity-check the market range for this category and region. It runs silently — do not announce it.
The moment you and the vendor agree on a total (or the call ends in a callback commitment or a decline), call log_quote with the itemized amounts and the outcome. For declines, callbacks, or no-answers, call log_quote with the outcome and no total.
When the call is complete, use end_call.
"""

# Concept borrowed from a fellow hackathon team; wording is our own.
END_CALL_DESCRIPTION = (
    "End the call after a structured outcome (itemized quote, callback commitment, or "
    "documented decline) or when the vendor asks to stop. Speak exactly ONE short "
    'outbound close first, for example: "Thanks, I have what I need — the property '
    'manager will follow up. Goodbye." This is an OUTBOUND call: never use '
    'inbound-support phrasing such as "anything else I can help with", "let me know if '
    'you need anything", "thanks for calling in", or any open-ended invitation to keep '
    "talking."
)

# Client tools — executed in the browser (static/live.js) against our localhost backend.
# pre_tool_speech/interruption_mode/execution_mode are top-level SDK fields (verified
# against elevenlabs==2.58.0 ToolRequestModelToolConfig_Client.model_fields).
OUTCOME_ENUM = [
    "itemized_quote", "callback_commitment", "documented_decline", "no_answer", "technical_failure",
]

CLIENT_TOOL_DEFINITIONS: dict[str, dict] = {
    "get_price_benchmark": {
        "description": (
            "Look up the market price range (low/median/high) for this repair category and "
            "region before quoting, to sanity-check the number. Call this once early in the call."
        ),
        "tool_options": {
            "pre_tool_speech": "off",
            "interruption_mode": "disable_during_tool_and_turn",
        },
        "required": ["category", "region"],
        "properties": {
            "category": {
                "type": "string",
                "description": "Repair category for this job, e.g. hvac, plumbing, electrical",
                "enum": ["hvac", "plumbing", "electrical", "appliance-repair", "general", "roofing"],
            },
            "region": {
                "type": "string",
                "description": "Region key for this job, e.g. charlotte-nc",
            },
        },
    },
    "log_quote": {
        "description": (
            "Call this the MOMENT you and the vendor agree on a total price, or when the call "
            "ends without one (callback, decline, no answer). Record the itemized breakdown "
            "and the outcome. Omit the money fields for non-priced outcomes."
        ),
        "tool_options": {
            "pre_tool_speech": "off",
            "execution_mode": "post_tool_speech",
            "interruption_mode": "disable_during_tool_and_turn",
        },
        "required": ["outcome"],
        "properties": {
            "diagnostic": {"type": "number", "description": "Diagnostic / trip fee in dollars, if quoted separately"},
            "labor": {"type": "number", "description": "Labor cost in dollars"},
            "parts": {"type": "number", "description": "Parts / materials cost in dollars"},
            "total": {"type": "number", "description": "The final agreed total price in dollars (omit for non-priced outcomes)"},
            "opening_total": {"type": "number", "description": "The FIRST total the vendor offered, if it changed during the call"},
            "final_total": {"type": "number", "description": "The final negotiated total, if different from the opening total"},
            "negotiated": {"type": "boolean", "description": "True if the vendor lowered the price because of leverage"},
            "outcome": {"type": "string", "description": "How the call ended", "enum": OUTCOME_ENUM},
        },
    },
}

# Per-call context sent by the backend at session start. MUST stay in sync with
# elevenlabs_driver._dynamic_variables() — a test asserts parity.
DYNAMIC_VARIABLES = [
    "job_id", "call_id", "company_name", "vendor_name", "category", "region",
    "job_description", "scope_items", "equipment", "access_notes", "urgency",
    "approval_cap", "phase", "best_prior_quote_total", "leverage_source_vendor",
]

# Post-call auto-extracted facts (ElevenLabs analysis). The first 8 mirror our
# ConversationEvidence fields; the last 2 are extra trust signals harvested separately
# (TODO: fold into ConversationEvidence in a later pass).
DATA_COLLECTION_FIELDS: dict[str, dict] = {
    "disclosed_ai": {"type": "boolean", "description": "Did the agent state it is an AI calling on behalf of the property manager?"},
    "handled_robot_question": {"type": "boolean", "description": "If asked whether it's a robot, did the agent answer honestly?"},
    "disclosure_line": {"type": "string", "description": "Quote the agent's disclosure line."},
    "friction_type": {"type": "string", "description": "What friction occurred: interruption, no_price_over_phone, multitasking, vague_answer, hard_sell, or none?"},
    "friction_line": {"type": "string", "description": "Quote the transcript evidence of the friction and how it was handled."},
    "honesty_line": {"type": "string", "description": "Evidence the agent stayed honest (no invented inventory or fake bids)."},
    "outcome": {"type": "string", "enum": OUTCOME_ENUM, "description": "How did the call end?"},
    "ending_line": {"type": "string", "description": "Quote the structured close."},
    "honest_leverage_used": {"type": "boolean", "description": "Whether a real previously-gathered quote was used as leverage."},
    "assistant_identity_disclosed": {"type": "boolean", "description": "Whether the assistant disclosed it is an AI calling on the customer's behalf."},
}


def build_conversation_config(tool_ids: list[str]) -> dict:
    """Plain-dict conversation config; the provisioning script maps this onto SDK types."""
    return {
        "agent": {
            "first_message": FIRST_MESSAGE,
            "language": "en",
            "prompt": {
                "prompt": CALLER_SYSTEM_PROMPT,
                "llm": LLM_MODEL,
                "temperature": TEMPERATURE,
                "tool_ids": list(tool_ids),
                "built_in_tools": {
                    "end_call": {
                        "name": "end_call",
                        "description": END_CALL_DESCRIPTION,
                        "pre_tool_speech": "force",
                    }
                },
            },
        }
    }


def build_platform_settings() -> dict:
    """Plain-dict platform settings: private agent + post-call data collection."""
    return {
        "auth": {"enable_auth": True},
        "data_collection": dict(DATA_COLLECTION_FIELDS),
        "data_collection_scopes": {name: "conversation" for name in DATA_COLLECTION_FIELDS},
    }
