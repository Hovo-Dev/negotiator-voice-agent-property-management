"""Place a real outbound phone call with an agent over Twilio native integration.

Requires a Twilio number connected in ElevenLabs (agent_phone_number_id) and the target
number verified (on trial). dynamic_variables inject per-call context the agent's prompt
references as {{...}}.
"""
import os

import httpx

OUTBOUND_URL = "https://api.elevenlabs.io/v1/convai/twilio/outbound-call"


async def place_outbound_call(to_number: str, dynamic_variables: dict) -> dict:
    body = {
        "agent_id": os.environ["ELEVENLABS_AGENT_ID"],
        "agent_phone_number_id": os.environ["ELEVENLABS_AGENT_PHONE_NUMBER_ID"],
        "to_number": to_number,
        "call_recording_enabled": True,
        "conversation_initiation_client_data": {"dynamic_variables": dynamic_variables},
    }
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            OUTBOUND_URL, headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, json=body
        )
        resp.raise_for_status()
        return resp.json()  # includes conversation/call id; transcript arrives via post-call webhook
