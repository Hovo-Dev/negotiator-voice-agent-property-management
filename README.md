# The Negotiator

> A voice agent that calls your maintenance vendors, gets real quotes, negotiates the price down, and tells you who to hire — and who's quietly ripping you off.

Built for the **ElevenLabs × Hack-Nation "The Negotiator"** challenge (6th Global AI Hackathon).

![Demo: load a job, authorize outreach, run the negotiation, get a ranked report with red-flag and favoritism warnings](docs/demo.gif)

*Recorded straight from the running app: confirm the job → authorize outreach → the agent calls the vendor panel (disclosure, friction handling, a live leverage-driven price drop) → a ranked report flags a lowball quote and a favoritism pattern automatically.*

---

## The problem

Property managers deal with maintenance constantly — an HVAC unit dies, a pipe leaks, an outlet stops working — and every single time, getting a fair price means calling several vendors, repeating the same job description, sitting through fee structures that are deliberately hard to compare, and then... just picking one. Almost nobody actually negotiates, because nobody has the time to call 3–5 vendors for a $600 repair.

That gap costs money two ways:
- **Opaque pricing.** Identical jobs get wildly different quotes, and the only real check is calling around — which nobody does.
- **A quiet trust problem.** The same one or two "preferred" vendors keep winning the job. Sometimes that's earned. Sometimes it's a kickback nobody's ever caught, because nobody's tracking who's actually cheapest versus who keeps getting picked anyway.

## What it does

The Negotiator runs the whole loop end-to-end, in one voice-driven flow:

1. **Estimator** — takes a job description (typed, or eventually a voice interview) and turns it into one structured, confirmed job spec, so every vendor gets asked about *the exact same work*.
2. **Consent** — before anyone gets called, the property manager explicitly authorizes exactly which vendors are being contacted on their behalf.
3. **Caller** — a real voice agent phones the vendor panel. Two calls run in parallel to establish honest baseline prices with zero leverage. Then one more call runs *armed with the best real quote from the first two* — and asks the vendor to beat it. The price moves live, on the call, because of that leverage — not because a script said so.
4. **Closer** — a fully deterministic decision engine (no AI guessing) ranks every quote, flags anything suspiciously below market rate as a likely bait-and-upcharge, and — the differentiating feature — flags a vendor who keeps winning the job despite rarely being the cheapest bid. Then one LLM call turns the numbers into a plain-language recommendation.

Every call ends in a real, auditable outcome — an itemized quote, a callback commitment, or a documented decline — with a full transcript and evidence of AI disclosure, honesty, and how friction (a busy dispatcher, "are you a robot?") was handled.

## Who this is for

**The buyer:** the property management company — specifically the person who currently owns "call around for quotes" as a manual chore, and the owner/principal above them who cares about proven cost control and catching a coordinator who's quietly steering work to a favorite vendor.

**The market:** property managers negotiate repair quotes *constantly* — weekly, not once every few years — and already have an existing vendor panel, so there's no cold-discovery problem to solve. Every other "AI voice agent for property management" on the market handles *inbound* tenant calls (leasing questions, maintenance requests). Nobody's built the *outbound* side: an agent that calls vendors and fights for a better price on the property manager's behalf.

## How it helps

- **Real money, provably saved.** Every negotiated call records the opening price, the final price, and exactly which real prior quote drove the drop — a hard number you can put in front of an owner.
- **Catches what nobody's watching for.** The vendor-favoritism check is the one thing no competitor does: it compares who keeps winning selection against who was actually cheapest, and flags the mismatch.
- **Trust is enforced, not just claimed.** The agent always discloses it's AI, never invents a competing bid, and every claim in the final report is backed by a transcript and (when live calls are used) a recording.
- **Not locked to one trade.** Vendor panel, price benchmarks, and red-flag thresholds are all config files — adding plumbing, electrical, or any other maintenance category is a config change, not a rewrite.

---

## Status: working MVP

This repo is an **in-memory MVP** — the full loop runs on Python dicts/lists (no database), so it stands up in seconds with zero infrastructure. Two call paths exist behind the same interface:

- **Simulated** (default): scripted vendor counter-agents with distinct negotiation styles (tough / stonewaller / upseller), so the entire loop — including the live price-drop moment — runs deterministically offline, no accounts needed.
- **Real voice** (ElevenLabs, browser WebRTC): a genuine voice conversation, no phone number required. The agent is provisioned from code (`scripts/provision_agent.py`) — prompt, tools, and guardrails are version-controlled, not hand-configured in a dashboard.

### Real ElevenLabs voice — verified, not simulated

![Real ElevenLabs voice call: genuine WebRTC session, real speech-to-text, real LLM reasoning, and a real itemized quote logged via tool-calling](docs/real-voice-demo.gif)

*A real, unscripted proof: a live WebRTC session against the actual ElevenLabs agent, with a synthesized vendor voice standing in for the human side. The agent's speech-to-text genuinely transcribes the spoken price, its LLM reasons over that transcript to confirm the itemized total out loud, and it calls the real `log_quote` tool — landing a proper structured `Quote` (diagnostic $89 / labor $400 / parts $188 / total $677) in the same backend/report pipeline the rest of the app uses. Not a script — the actual non-simulated call path, working end to end.*

## The three modules (code)

1. **Estimator** (`app/estimator.py`) — free text / document / structured intake → a validated `job_spec`. The user confirms before any calls run.
2. **Caller** (`app/caller.py`, `app/call_driver.py`, `app/elevenlabs_driver.py`) — Phase A: two baseline calls in parallel, no leverage. Phase B: one sequential call armed with the best baseline quote as leverage.
3. **Closer** (`app/closer_logic.py`, `app/recommender.py`) — deterministic ranking, 30%-below-median red-flag detection, vendor-favoritism detection, and one pluggable-LLM plain-language recommendation.

A separate **consent gate** (`outreach_consent` on the job) sits between confirming the spec and placing any call — authorizing the spec is not authorization to call vendors on someone's behalf.

Everything vertical-specific lives in `config/` (vendor panel, price benchmarks, selection history) — switching verticals is a config swap, not a code change.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
# open http://127.0.0.1:8000
```

In the dashboard: **Load demo job → Confirm → Authorize calls → Start calls**. Watch the two baseline quotes fill in, then the leverage call beat the best prior, then the ranked report with red-flag and favoritism alerts.

### Tests

```bash
.venv/bin/python -m pytest -q
```

Covers the Closer logic (ranking, favoritism math, 30%-below threshold, optional-total handling), consent gating, and an end-to-end run asserting the leverage call's final price beats the best credible baseline.

### Optional: real LLM for intake + recommendation

Set `ANTHROPIC_API_KEY` and the Estimator and Recommender use Claude; otherwise a deterministic fallback keeps the whole loop working offline.

### Optional: real voice calls (ElevenLabs)

Get an ElevenLabs API key and agent, then:

```bash
.venv/bin/python scripts/provision_agent.py --dry-run   # review the config first
.venv/bin/python scripts/provision_agent.py             # push prompt/tools/guardrails, self-verify
```

See `docs/elevenlabs_setup.md` for the full setup (browser voice — no phone number needed — plus an optional Twilio path for real PSTN calls). `.claude/skills/elevenlabs/` has a reusable reference for the ElevenLabs Agents Platform (tools, prompting, WebRTC vs telephony) if you're extending this further.

## Layout

```
app/         FastAPI backend
             ├─ estimator, caller, closer_logic, recommender, tools, store, models, llm
             ├─ agent_config.py       canonical ElevenLabs prompt/tools/guardrails (config as code)
             ├─ call_driver.py        CallDriver + SimulatedCallDriver (default)
             ├─ elevenlabs_driver.py  real calls + post-call ingestion (flag-gated)
             └─ realtime.py           Phase-ordering signal for async real calls
scripts/     provision_agent.py — creates/updates/verifies the live ElevenLabs agent from code
config/      vendor_panel.json, price_benchmarks.json, selection_history.json (swap-a-file),
             elevenlabs_agent.json   reference config for the ElevenLabs agent
schemas/     job_spec + quote + conversation_evidence JSON Schemas
static/      vanilla HTML/JS/CSS dashboard
docs/        agent_prompts.md, elevenlabs_setup.md, challenge brief PDF
tests/       pytest suite (closer, intake, e2e, webhook, consent, models, provisioning)
```
