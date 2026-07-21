"""Mint a WebRTC conversation token server-side (key never reaches the browser).

Expose this from your backend; the frontend calls it, then passes the token to
Conversation.startSession({ conversationToken, connectionType: "webrtc" }).
"""
import os

import httpx

TOKEN_URL = "https://api.elevenlabs.io/v1/convai/conversation/token"


async def get_conversation_token(agent_id: str | None = None) -> str:
    api_key = os.environ["ELEVENLABS_API_KEY"]
    agent_id = agent_id or os.environ["ELEVENLABS_AGENT_ID"]
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(TOKEN_URL, params={"agent_id": agent_id}, headers={"xi-api-key": api_key})
        resp.raise_for_status()
        data = resp.json()
        # field name has varied; accept either
        return data.get("token") or data.get("conversation_token")
