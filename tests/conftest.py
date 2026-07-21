"""Keep the test suite hermetic.

The app calls load_dotenv() at import, which would pull the developer's real .env
(Anthropic + ElevenLabs keys) into the test process and make tests hit live services.
We run first (pytest imports conftest before any test module), so we blank those keys.
Because app.main's load_dotenv() uses override=False, it won't overwrite what we set here.
"""
import os

for key in (
    "ANTHROPIC_API_KEY",
    "ELEVENLABS_API_KEY",
    "ELEVENLABS_AGENT_ID",
    "ELEVENLABS_AGENT_PHONE_NUMBER_ID",
    "ELEVENLABS_WEBHOOK_SECRET",
):
    os.environ[key] = ""

os.environ["NEGOTIATOR_CALL_DRIVER"] = "simulated"
os.environ["NEGOTIATOR_SIM_SPEED"] = "0"
