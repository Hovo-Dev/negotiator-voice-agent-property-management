# TTS models, voices & normalization

## Model families (Agents Platform)
- **Flash v2.5** — ultra-low latency (~75 ms), optimized for real-time agents. **Default
  choice for live voice calls.** Trade-off: does **not** normalize numbers/dates/currency.
- **Turbo v2.5** — low latency, a bit richer than Flash.
- **V3 (Conversational)** — most expressive/natural, supports audio tags; higher latency and
  (at time of writing) alpha. For voice agents where latency matters, Flash usually wins.
- **Multilingual v2** — high quality, many languages; heavier, non-real-time leaning.

Rule of thumb: **real-time conversation → Flash v2.5**; pre-rendered/expressive narration →
V3 or Multilingual v2.

## Number & currency normalization (important for money-heavy agents)
Low-latency models (Flash v2.5) skip normalization to stay fast, so "$677" or "677" may be
read oddly. Fixes, in order of preference for a real-time agent:
1. **Make the LLM output spoken words** — prompt: "Speak all prices as words, e.g. 'six
   hundred seventy-seven dollars'." (Keep the agent's Text-normalization setting on
   `System prompt`.) This is the reliable, latency-free path.
2. **`apply_text_normalization`** parameter — ElevenLabs-side normalization, but
   **Enterprise-plan only**.
3. Pronunciation dictionaries (IPA/CMU) for specific mispronounced words (V3 Conversational
   all languages; Flash v2 English).

## Voices
Pick a voice per agent from the library or a cloned voice. For B2B/professional agents choose
calm/trustworthy timbres. V3 supports **audio tags** (e.g. `[confidently]`) for expressive
control; skip them for straight professional delivery. Stability/Speed/Similarity are not
adjustable on V3.

## Output format
`PCM 16000 Hz` is the recommended default for agents. Match your transport's expectations
(telephony often wants 8 kHz μ-law; the native integrations handle this for you).

## Beyond agents
The core TTS API (`POST /v1/text-to-speech/{voice_id}`) and STT (`POST /v1/speech-to-text`)
are available standalone for non-agent audio generation/transcription.

Docs: https://elevenlabs.io/docs/models and
https://elevenlabs.io/docs/best-practices/prompting (pronunciation)
