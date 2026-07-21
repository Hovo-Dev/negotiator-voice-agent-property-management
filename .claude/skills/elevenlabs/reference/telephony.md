# Telephony: Twilio, SIP, outbound & batch calling

For real PSTN phone calls (vs browser WebRTC). ElevenLabs handles the media; a phone number
comes from Twilio (native integration) or SIP trunking. The agent's phone number has an
`agent_phone_number_id`.

## Twilio native integration
Connect a Twilio number in the dashboard (Agents → Phone numbers). No TwiML/manual webhook
wiring — ElevenLabs manages it. Works for inbound and outbound.

### Outbound call
```
POST https://api.elevenlabs.io/v1/convai/twilio/outbound-call
header: xi-api-key: <KEY>
{
  "agent_id": "agent_…",
  "agent_phone_number_id": "…",
  "to_number": "+15551234567",
  "call_recording_enabled": true,
  "conversation_initiation_client_data": {
    "dynamic_variables": { "customer_name": "…", "job_id": "…" }
  }
}
```
Response includes a conversation/call id. The agent runs; mid-call it can hit your
client-less tools (server/system). Transcript arrives via the post-call webhook
(`webhooks.md`).

### Trial gotchas
- Twilio trial plays a **branding message** before connecting — factor it into demo timing.
- Trial caps **verified caller IDs at 5**; verify each target number first.
- Test one real call end-to-end before building a live demo around it.

## SIP trunking
Alternative to Twilio: bring your own SIP trunk for enterprise telephony / existing carriers.
Configure the trunk in the dashboard; then place calls the same way.

## Batch calling
Fire many outbound calls at once with an agent (campaigns, surveys). Available for
Twilio- or SIP-connected numbers. Configure a batch with the target list + per-recipient
dynamic variables. Good when your "call list" is programmatic.

## Inbound
Point the number's inbound handler at the agent; the agent answers incoming calls. Use
`transfer_to_number`/`transfer_to_agent` system tools for human handoff.

## When to prefer browser WebRTC instead
If you only have an ElevenLabs API key (no Twilio) or the counterpart can be at a computer,
a **WebRTC browser session** (`sdk-webrtc.md`) gives a real voice conversation with zero
telephony setup. Phone is only required when you must dial an actual PSTN number.

Docs: https://elevenlabs.io/docs/agents-platform/phone-numbers
