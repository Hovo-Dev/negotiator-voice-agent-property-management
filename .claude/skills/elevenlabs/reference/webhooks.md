# Post-call webhooks

After a conversation ends, ElevenLabs POSTs the transcript + analysis to a URL you
configure (Agents → Settings → Webhooks, or per-agent). Three types:
- `post_call_transcription` — full transcript, metadata, analysis (the one you usually want)
- `post_call_audio` — minimal, base64 audio
- call-initiation-failure — failed outbound attempts

Needs a **publicly reachable** URL (ngrok/cloudflared in dev). If you're on a WebRTC browser
session and want zero tunnel, skip webhooks and capture the transcript client-side from the
SDK `onMessage` events instead.

## Payload shape (`post_call_transcription`)
```json
{
  "type": "post_call_transcription",
  "event_timestamp": 1739537297,
  "data": {
    "agent_id": "agent_…",
    "conversation_id": "…",
    "status": "done",
    "transcript": [ { "role": "agent", "message": "…" }, { "role": "user", "message": "…" } ],
    "metadata": { /* timing, cost, phone, has_audio, ... */ },
    "analysis": {
      "transcript_summary": "…",
      "data_collection_results": { "field_name": { "value": "…", "rationale": "…" } }
    },
    "conversation_initiation_client_data": { "dynamic_variables": { "call_id": "…" } }
  }
}
```
Attribute the call via `data.conversation_initiation_client_data.dynamic_variables` (pass
your own `call_id`/`job_id` at session start, read them back here).

## Data collection = structured extraction
Define **data collection fields** on the agent (name, type, prompt). After the call they show
up in `analysis.data_collection_results` as `{ value, rationale }`. Use this to pull typed
facts out of the conversation (did it disclose? what outcome? etc.) without parsing text.

## HMAC signature verification (do this before trusting the body)
Header: `elevenlabs-signature: t=<unix_ts>,v0=<hex_hmac>`. HMAC-SHA256 over
`"{t}.{raw_request_body}"` with your webhook secret.
```python
import hashlib, hmac

def verify(raw: bytes, header: str, secret: str) -> bool:
    parts = dict(p.split("=", 1) for p in header.split(","))
    expected = hmac.new(secret.encode(), f"{parts['t']}.{raw.decode()}".encode(),
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts.get("v0", ""))
```
The Python/JS SDKs also expose `construct_event` / `constructEvent` which verify + parse.

See `examples/post_call_webhook_fastapi.py` for a full receiver.
Docs: https://elevenlabs.io/docs/agents-platform/workflows/post-call-webhooks
