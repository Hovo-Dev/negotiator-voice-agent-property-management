# Agents: configuration & prompting

An agent = system prompt + first message + voice + LLM + tools + (optional) knowledge base.
Create/edit in the dashboard (Agents) or via the API/CLI. Each agent has an `agent_id`
(`agent_…`), visible in its URL and settings.

## The 6-block system prompt (ElevenLabs' recommended structure)

Models follow a sectioned prompt far more reliably than a blob. Use these headers:

```
# Personality   — who the agent is, its role and disposition
# Environment   — the situation (e.g. "on a phone call with a vendor")
# Tone          — style; for voice: short turns, speak numbers as words
# Goal          — the objective + numbered steps; when to call which tool
# Guardrails    — hard limits (honesty, never invent data, end after outcome)
# Tools         — what tools exist and exactly WHEN to call each
```

Voice-specific tone rules that matter:
- "Speak all prices/numbers as spoken words (e.g. 'six hundred seventy-seven dollars'),
  never symbols or digits." (Required with Flash v2.5 — it does not auto-normalize.)
- "Keep each turn to one or two sentences so the caller can interrupt naturally."

## First message
Set separately from the prompt. It's what the agent says first (the opener/disclosure).
If empty, the agent waits for the user to speak. Supports `{{dynamic_variables}}`.

## Dynamic variables
Reference anywhere in the prompt/first message as `{{var_name}}`. You pass them per-session:
- Browser SDK: `Conversation.startSession({ dynamicVariables: { ... } })`
- Twilio outbound: `conversation_initiation_client_data.dynamic_variables`
Use them to inject per-call context (customer name, IDs, a prior quote to leverage, etc.).
Set default values in the agent so the in-dashboard preview renders cleanly.

## LLM
Choose provider/model in the agent (Gemini Flash, GPT-4o-mini, Claude, etc.). For voice,
prefer a fast model and **low temperature** (consistent, instruction-following). Turn OFF
"Thinking Budget"/reasoning — it adds latency. `-1` token limit = no cap.

## Voice
Pick a voice; for B2B/professional pick a calm, trustworthy one. TTS model + normalization
live in voice settings → see `tts-voices.md`.

## Turn-taking / interruption
`Interruptible` ON = the agent stops when the user talks (barge-in) — correct default for
real calls. Advanced settings: `interruption_ignore_terms` prevents specific short phrases
(e.g. "uh-huh", "okay") from cutting the agent off.

## Language
Set a default language; add more for multilingual. There's a `language_detection` system
tool to switch mid-call (see `tools.md`).

## Workflows vs single-prompt
Templates may ship a multi-node **Workflow** (branching states). You usually don't need it —
a single-prompt agent that branches inside the prompt (e.g. on a `{{phase}}` variable) is
simpler and easier to reason about. Reach for Workflows only for genuinely distinct stages.
