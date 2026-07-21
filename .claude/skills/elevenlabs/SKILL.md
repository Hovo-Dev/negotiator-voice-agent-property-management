---
name: elevenlabs
description: >-
  Build with ElevenLabs — Conversational AI agents (system prompts, tools, knowledge base,
  dynamic variables), the JS/Python SDKs, browser voice over WebRTC, phone voice over
  Twilio/SIP, post-call webhooks, and TTS/STT model selection. Use when creating or
  configuring an ElevenLabs agent, wiring a browser or phone voice conversation, adding
  client/server/system tools or a knowledge base, verifying post-call webhooks, or choosing
  TTS models, voices, and text normalization.
---

# ElevenLabs

Reference for building on the ElevenLabs **Agents Platform** (conversational voice/chat
agents) and the core audio APIs. Auth is always the `xi-api-key` header — keep it
server-side and hand the browser a short-lived **token** (WebRTC) or **signed URL**
(WebSocket), never the raw key.

Base URL: `https://api.elevenlabs.io`

## Pick your path (decision guide)

**How does the user reach the agent?**
- Browser mic/speaker, least setup, no phone needed → **WebRTC + a conversation token**
  (`GET /v1/convai/conversation/token`). See `reference/sdk-webrtc.md`.
- Real phone call → **Twilio native integration** (`POST /v1/convai/twilio/outbound-call`
  for outbound, or an inbound number). See `reference/telephony.md`.
- Text-only web widget → **WebSocket + a signed URL** (`GET /v1/convai/conversation/get-signed-url`).

**What must the agent DO mid-conversation?**
- Run code in the user's browser (update UI, hit your localhost API) → **client tools**.
- Call your backend or a 3rd-party API → **server (webhook) tools**.
- Built-ins: end call, transfer to human/number, detect language → **system tools**.
- Connect to an MCP server → **MCP tools**.
- Answer from your docs/SOPs → **knowledge base + RAG** (`reference/knowledge-base.md`).

All tools: `reference/tools.md`.

**Which TTS model?** Real-time agent → **Flash v2.5** (~75 ms, lowest latency). Most
natural/expressive → **V3 Conversational** (higher latency; alpha). See `reference/tts-voices.md`.

## Fast start: browser voice agent (API key only, no phone)

1. Create an agent (dashboard or API): 6-block system prompt, first message, voice, LLM.
   See `reference/agents.md`.
2. Server mints a token (key stays server-side):
   ```python
   import httpx
   token = httpx.get(
       "https://api.elevenlabs.io/v1/convai/conversation/token",
       params={"agent_id": AGENT_ID}, headers={"xi-api-key": KEY},
   ).json()["token"]
   ```
3. Browser starts the session with the SDK:
   ```js
   import { Conversation } from "@elevenlabs/client";
   await Conversation.startSession({
     conversationToken,                 // from your server
     connectionType: "webrtc",
     dynamicVariables: { job_id, phase },
     clientTools: { log_quote: async (p) => JSON.stringify(await postToBackend(p)) },
     onMessage: (m) => render(m.message, m.source),
   });
   ```
Full options/events → `reference/sdk-webrtc.md`; tool declaration → `reference/tools.md`.

## Gotchas that bite everyone
- **API key never reaches the browser** — always mint a token/signed URL server-side.
- **WebRTC uses a token; WebSocket uses a signed URL** — don't cross them.
- **Flash v2.5 does not normalize numbers/currency** (to stay low-latency). Make the LLM
  say "six hundred dollars" in the prompt, or use `apply_text_normalization` (Enterprise).
- **Client tool names are case-sensitive** and must match between the agent config and your
  `clientTools` map exactly.
- **Twilio trial** plays a branding message before connecting and caps verified caller IDs
  at 5 — test one real call before timing a demo around it.
- **Post-call webhooks are HMAC-signed** (`elevenlabs-signature: t=…,v0=…`) — verify first.
- **Dynamic variables** referenced in the prompt as `{{var}}` are unfilled in the
  in-dashboard preview; test with real values via your app (SDK `dynamicVariables`).

## Reference index
- `reference/agents.md` — agent config, 6-block prompt, dynamic variables, LLM/voice/interruption
- `reference/tools.md` — client / server / system / MCP tools + how to declare and wire them
- `reference/sdk-webrtc.md` — JS & React SDK, WebRTC vs WebSocket, startSession, events
- `reference/telephony.md` — Twilio native, SIP trunking, outbound + batch calling
- `reference/webhooks.md` — post-call webhook payload + HMAC verification
- `reference/knowledge-base.md` — documents, RAG, size limits, attaching to an agent
- `reference/tts-voices.md` — models, voices, text normalization, output formats
- `reference/api-cheatsheet.md` — endpoint + auth quick reference
- `examples/` — runnable snippets (token, outbound call, browser session, webhook receiver)

Official docs: https://elevenlabs.io/docs . For exact/current request bodies, the
in-dashboard **Architect** assistant has first-party knowledge — prefer it for schema
specifics, then verify against these files.
