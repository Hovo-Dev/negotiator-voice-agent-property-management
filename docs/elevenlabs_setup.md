# Real calls — ElevenLabs setup (teammate role-play demo)

The MVP runs on `SimulatedCallDriver` by default. Two ways to get REAL voice on top of it —
pick one:

## A) Browser voice over WebRTC — recommended, API key only, no Twilio

This is what the "Start live calls (voice)" button in the dashboard uses. A teammate answers
as the vendor over their own mic/speaker; no phone number, no tunnel, no webhook.

1. Developers → API Keys → create a key with **Conversational AI** permission.
2. Fill `.env`: `ELEVENLABS_API_KEY` (and `ELEVENLABS_AGENT_ID` if the agent already exists).
3. **Provision the agent from code** — prompt, both client tools, data collection, and the
   end_call behavior all come from `app/agent_config.py`:
   ```bash
   .venv/bin/python scripts/provision_agent.py --dry-run   # review the payload first
   .venv/bin/python scripts/provision_agent.py             # upsert + self-verify
   ```
   The script is idempotent — re-run it after any `agent_config.py` change. It verifies the
   remote agent actually matches (prompt, first message, attached tool ids, end_call) and
   fails loudly otherwise. If it creates a new agent it prints the id to put in `.env`.
   ⚠️ Against an already-hand-configured agent, run `--dry-run` first and consider testing
   on a throwaway agent — update replaces prompt/tools/first-message in place.
4. In the dashboard, set the agent's **TTS model to Flash v2.5** (lowest latency; V3
   Conversational is prettier but slower) and pick a voice — these are deliberately NOT
   managed by the script. Keep text normalization on `System prompt` (the prompt makes the
   agent speak prices as words; Flash v2.5 doesn't auto-normalize numbers).
5. Confirm a job in the dashboard → **Authorize calls** (consent step) → **Start live calls
   (voice)** → allow mic → answer as the vendor for each of the 3 calls in turn.

<details><summary>Appendix: manual dashboard configuration (if you can't run the script)</summary>

Add two client tools by hand (Tools tab, type = client, no URL): `get_price_benchmark(category,
region)` and `log_quote(diagnostic, labor, parts, total, opening_total, final_total, negotiated,
outcome)` — field types/enums as in `app/agent_config.py::CLIENT_TOOL_DEFINITIONS`. Attach both
to the agent and **Publish**. These run in the browser (`static/live.js`) and POST straight to
this backend's `/tools/*` — nothing needs to be publicly reachable.
</details>

This is the path validated end-to-end for this repo (token mint, `live-call/start`, and the
full simulated-report regression all pass against the real ElevenLabs API).

## B) Real phone calls via Twilio — optional, only if you want actual PSTN calls

Turns on `NEGOTIATOR_CALL_DRIVER=elevenlabs`, which routes through `ElevenLabsCallDriver`
(Twilio outbound) instead of the browser path above. Needs a public tunnel + webhook, so
only reach for this if you specifically need real phone numbers dialed.

### One-time setup

1. **Accounts & telephony.** Create an ElevenLabs account and a Twilio account. In ElevenLabs,
   connect your Twilio number via the native integration (Agents → Phone numbers). Note the
   `agent_phone_number_id`.
2. **Verify the teammate numbers.** On a Twilio trial, add each teammate's phone as a Verified
   Caller ID (max 5). Put those real numbers into `config/vendor_panel.json` → the `phone`
   field of the three `hvac` vendors (order = 2 baseline, then 1 leverage).
3. **Create the agent.** Build an ElevenLabs agent matching `config/elevenlabs_agent.json`:
   - System prompt from `docs/agent_prompts.md` (Baseline vs Leverage by `{{phase}}`).
   - Two **webhook tools** — `get_price_benchmark` and `log_quote` — pointed at
     `{PUBLIC_BASE_URL}/tools/...`. `log_quote` is what fills the dashboard live.
   - The **data-collection fields** (the four conversation-evidence points).
   - A **post-call webhook** → `{PUBLIC_BASE_URL}/webhooks/elevenlabs/post-call`, with HMAC.
4. **Expose the backend.** Run the app, then tunnel it publicly (e.g. `ngrok http 8000`). Set
   `PUBLIC_BASE_URL` to that https URL so ElevenLabs can reach your tools + webhook.
5. **Add to `.env`** (these four are Twilio-only — not in `.env.example` by default, add them
   yourself): `ELEVENLABS_AGENT_PHONE_NUMBER_ID`, `ELEVENLABS_WEBHOOK_SECRET`,
   `PUBLIC_BASE_URL`, and set `NEGOTIATOR_CALL_DRIVER=elevenlabs`. (`ELEVENLABS_API_KEY` and
   `ELEVENLABS_AGENT_ID` are already there from section A.)
6. **Test ONE real call first.** Trial calls play a Twilio branding message before connecting —
   confirm it doesn't wreck live-demo timing before you build the run around it.

## How a call flows (what the code does)

`ElevenLabsCallDriver.place_call` → `POST /v1/convai/twilio/outbound-call` with the job as
`dynamic_variables` (incl. `call_id`, `job_id`, and for Phase B `best_prior_quote_total`).
The agent talks, calls `log_quote` mid-call (dashboard updates live), and on hang-up ElevenLabs
posts the transcript to `/webhooks/elevenlabs/post-call`, which `ingest_post_call` uses to
finalize the `CallRecord` (transcript, recording, evidence) and release the awaiting Phase.

The Phase-A-before-Phase-B ordering still holds because `place_call` awaits the post-call
webhook (via `app/realtime.py`) before returning — so the leverage call still gets a real prior
quote to wield.

## Demo run

1. Teammates stand by; each knows their vendor + style (and, for the leverage vendor, to drop
   the price when the AI cites the prior quote).
2. In the dashboard: load the pre-baked job (or do a live intake) → Confirm → Start calls.
3. Two baseline calls dial in parallel; quotes fill as teammates give numbers. Then the leverage
   call dials, cites the best prior quote, and the price moves live.
4. Report ranks the quotes, flags the lowball and the favoritism pattern, and recommends.

Keep it human role-play — do **not** demo agent-to-agent (two AIs reading at each other reads as
a TTS demo, per the brief). Have a recorded backup run in case live audio glitches.
