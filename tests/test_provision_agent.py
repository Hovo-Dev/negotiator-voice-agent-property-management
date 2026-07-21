"""Provisioning CLI: upsert/verify logic against a hand-rolled fake ElevenLabs client.

Hermetic by construction — every function takes `api` as a parameter; only main()
builds a real client, and its test covers the missing-key fail-fast branch.
"""
from types import SimpleNamespace

import pytest

from app import agent_config
from app.elevenlabs_driver import _dynamic_variables
from app.models import JobSpec
from scripts.provision_agent import main, upsert_agent, upsert_client_tools, verify_remote_agent


# ---- fake ElevenLabs client -------------------------------------------------
class FakeTools:
    def __init__(self, existing: dict[str, str] | None = None):
        self.existing = existing or {}          # name -> id already on the workspace
        self.created: list[str] = []
        self.updated: list[str] = []

    def list(self, search: str, page_size: int):
        tools = []
        if search in self.existing:
            tools.append(SimpleNamespace(
                id=self.existing[search],
                tool_config=SimpleNamespace(type="client", name=search),
            ))
        return SimpleNamespace(tools=tools)

    def create(self, request):
        name = request.tool_config.name
        self.created.append(name)
        return SimpleNamespace(id=f"tool_new_{name}")

    def update(self, tool_id, request):
        self.updated.append(request.tool_config.name)
        return SimpleNamespace(id=tool_id)


class FakeAgents:
    def __init__(self, known_ids: set[str] | None = None):
        self.known = known_ids or set()
        self.updates: list[str] = []
        self.creates = 0
        self.remote_overrides: dict = {}

    def update(self, agent_id, **kwargs):
        if agent_id not in self.known:
            raise _NotFound()
        self.updates.append(agent_id)
        return SimpleNamespace(agent_id=agent_id)

    def create(self, **kwargs):
        self.creates += 1
        new_id = "agent_created_1"
        self.known.add(new_id)
        return SimpleNamespace(agent_id=new_id)

    def get(self, agent_id):
        base = {
            "agent_id": agent_id,
            "conversation_config": {
                "agent": {
                    "first_message": agent_config.FIRST_MESSAGE,
                    "prompt": {
                        "prompt": agent_config.CALLER_SYSTEM_PROMPT,
                        "tool_ids": ["tool_a", "tool_b"],
                        "built_in_tools": {"end_call": {"name": "end_call"}},
                    },
                }
            },
        }
        base.update(self.remote_overrides)
        return base


class _NotFound(Exception):
    status_code = 404


def _fake_api(existing_tools=None, known_agents=None):
    return SimpleNamespace(conversational_ai=SimpleNamespace(
        tools=FakeTools(existing_tools),
        agents=FakeAgents(known_agents),
    ))


# ---- tests ------------------------------------------------------------------
def test_upsert_tools_creates_when_missing_updates_when_present():
    api = _fake_api(existing_tools={"log_quote": "tool_existing_lq"})
    ids = upsert_client_tools(api)
    assert api.conversational_ai.tools.updated == ["log_quote"]
    assert api.conversational_ai.tools.created == ["get_price_benchmark"]
    assert ids["log_quote"] == "tool_existing_lq"
    assert ids["get_price_benchmark"] == "tool_new_get_price_benchmark"


def test_upsert_agent_updates_in_place_when_id_known():
    api = _fake_api(known_agents={"agent_live_1"})
    result = upsert_agent(api, "agent_live_1", {"a": "tool_a"})
    assert result == "agent_live_1"
    assert api.conversational_ai.agents.updates == ["agent_live_1"]
    assert api.conversational_ai.agents.creates == 0


def test_upsert_agent_creates_on_missing_or_404():
    api = _fake_api()
    assert upsert_agent(api, None, {"a": "tool_a"}) == "agent_created_1"          # no id
    api2 = _fake_api()
    assert upsert_agent(api2, "agent_gone", {"a": "tool_a"}) == "agent_created_1"  # 404 fallback
    assert api2.conversational_ai.agents.creates == 1


def test_verify_passes_on_matching_remote():
    api = _fake_api(known_agents={"agent_live_1"})
    verify_remote_agent(api, "agent_live_1", {"x": "tool_a", "y": "tool_b"})


def test_verify_raises_on_prompt_mismatch():
    api = _fake_api(known_agents={"agent_live_1"})
    api.conversational_ai.agents.remote_overrides = {
        "conversation_config": {"agent": {
            "first_message": agent_config.FIRST_MESSAGE,
            "prompt": {"prompt": "SOMETHING ELSE", "tool_ids": ["tool_a"],
                       "built_in_tools": {"end_call": {"name": "end_call"}}},
        }},
    }
    with pytest.raises(RuntimeError, match="system prompt"):
        verify_remote_agent(api, "agent_live_1", {"x": "tool_a"})


def test_verify_raises_on_tool_id_mismatch():
    api = _fake_api(known_agents={"agent_live_1"})
    with pytest.raises(RuntimeError, match="tool_ids"):
        verify_remote_agent(api, "agent_live_1", {"x": "tool_a", "y": "tool_WRONG"})


def test_main_fails_fast_without_api_key(monkeypatch, capsys):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    assert main([]) == 1
    assert "ELEVENLABS_API_KEY" in capsys.readouterr().err


def test_dry_run_needs_no_key_or_sdk(monkeypatch, capsys):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    assert main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert agent_config.AGENT_NAME in out and "log_quote" in out


def test_dynamic_variables_parity_with_driver():
    """agent_config.DYNAMIC_VARIABLES must match what the driver actually sends per call."""
    job = JobSpec(category="hvac", region="charlotte-nc", description="x")
    sent = _dynamic_variables(job, {"name": "V"}, "call-1", "baseline", None)
    assert set(agent_config.DYNAMIC_VARIABLES) == set(sent.keys())
