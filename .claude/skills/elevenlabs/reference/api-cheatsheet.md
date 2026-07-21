# API cheat-sheet

Base: `https://api.elevenlabs.io` · Auth header: `xi-api-key: <API_KEY>` (server-side only).

## Conversational AI (agents)
| Purpose | Method + path |
|---|---|
| WebRTC conversation token (browser voice) | `GET /v1/convai/conversation/token?agent_id=…` → `{token}` |
| WebSocket signed URL (text/lower-level) | `GET /v1/convai/conversation/get-signed-url?agent_id=…` → `{signed_url}` |
| Outbound phone call (Twilio native) | `POST /v1/convai/twilio/outbound-call` |
| Create / update / list agents | `…/v1/convai/agents…` (or dashboard/CLI) |
| Knowledge base documents | `…/v1/convai/knowledge-base…` (create_from_file/url/text via SDK) |
| Get a conversation (transcript/audio) | `GET /v1/convai/conversations/{conversation_id}` |

Outbound-call body: `agent_id`, `agent_phone_number_id`, `to_number`,
`call_recording_enabled`, `conversation_initiation_client_data.dynamic_variables`.

## Post-call webhook (ElevenLabs → you)
- `type: "post_call_transcription"`, signed via `elevenlabs-signature: t=…,v0=…`
  (HMAC-SHA256 of `"{t}.{body}"`). See `webhooks.md`.

## Core audio (non-agent)
| Purpose | Method + path |
|---|---|
| Text-to-speech | `POST /v1/text-to-speech/{voice_id}` |
| TTS streaming | `POST /v1/text-to-speech/{voice_id}/stream` |
| Speech-to-text | `POST /v1/speech-to-text` |
| List voices | `GET /v1/voices` |

## SDKs
- Browser/Node: `@elevenlabs/client` — `Conversation.startSession({...})`
- React: `@elevenlabs/react` — `useConversation()`
- Python: `elevenlabs` — tokens, TTS/STT, agent + KB management, webhook `construct_event`
- Widget: `@elevenlabs/convai-widget-embed` (`<elevenlabs-convai agent-id="…">`)

## Auth patterns
- **Server → ElevenLabs**: `xi-api-key`.
- **Browser → ElevenLabs**: never the key. Fetch a `token` (WebRTC) or `signed_url`
  (WebSocket) from your server, valid ~15 min; the session may outlast that once started.

Exact request/response bodies drift — confirm against https://elevenlabs.io/docs or the
in-dashboard **Architect** assistant, then update these files.
