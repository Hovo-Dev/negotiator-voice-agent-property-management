"""Provision the ElevenLabs negotiator agent from code — upsert tools, upsert agent, VERIFY.

Manually-invoked CLI only; never imported by the app (the simulated demo must boot with
zero ElevenLabs dependency). Pattern adapted from a fellow hackathon team's approach:
push the canonical config (app/agent_config.py), then re-fetch the agent and assert the
remote state actually matches — catching mistyped ids, tools created-but-not-attached,
and draft-vs-published drift automatically.

Usage:
  .venv/bin/python scripts/provision_agent.py --dry-run     # print payload, no API calls
  .venv/bin/python scripts/provision_agent.py               # upsert + verify (env agent id)
  .venv/bin/python scripts/provision_agent.py --agent-id agent_xxx

CAUTION: updating the live agent replaces prompt/tools/first_message in place. Run
--dry-run first; settings not in our payload (voice, TTS model, LLM choice) are not sent
by us, but review the diff before trusting an update to leave them untouched.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # allow `from app import ...`

from app import agent_config  # noqa: E402  (plain dicts only; no SDK import here)


# ---- helpers ---------------------------------------------------------------
def _as_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump(exclude_none=True)
    if hasattr(value, "__dict__"):
        return dict(vars(value))
    raise RuntimeError(f"unexpected ElevenLabs response object: {type(value)!r}")


def _status_code(error: Exception) -> int | None:
    for attr in ("status_code", "status"):
        v = getattr(error, attr, None)
        if isinstance(v, int):
            return v
    body = getattr(error, "body", None)
    if isinstance(body, dict) and isinstance(body.get("status_code"), int):
        return body["status_code"]
    return None


def _sdk_types():
    """Import SDK types lazily so --dry-run and tests never need the SDK installed."""
    from elevenlabs import types as t
    return t


def _tool_request(name: str, definition: dict):
    t = _sdk_types()
    properties = {
        key: t.LiteralJsonSchemaProperty(
            type=prop["type"],
            description=prop.get("description", ""),
            enum=prop.get("enum"),
        )
        for key, prop in definition["properties"].items()
    }
    return t.ToolRequestModel(
        tool_config=t.ToolRequestModelToolConfig_Client(
            **definition.get("tool_options", {}),
            name=name,
            description=definition["description"],
            expects_response=True,
            response_timeout_secs=15,
            parameters=t.ObjectJsonSchemaPropertyInput(
                type="object",
                required=definition["required"],
                properties=properties,
            ),
        )
    )


# ---- core steps (api injected for testability) -----------------------------
def upsert_client_tools(api: Any, definitions: dict[str, dict] | None = None) -> dict[str, str]:
    """Create or update each client tool by exact name match. Returns {name: tool_id}."""
    definitions = definitions if definitions is not None else agent_config.CLIENT_TOOL_DEFINITIONS
    tool_ids: dict[str, str] = {}
    for name, definition in definitions.items():
        request = _tool_request(name, definition)
        page = api.conversational_ai.tools.list(search=name, page_size=100)
        exact = [
            tool for tool in getattr(page, "tools", [])
            if getattr(tool, "id", None)
            and getattr(getattr(tool, "tool_config", None), "type", None) == "client"
            and getattr(getattr(tool, "tool_config", None), "name", None) == name
        ]
        if exact:
            response = api.conversational_ai.tools.update(exact[0].id, request=request)
            action = "updated"
        else:
            response = api.conversational_ai.tools.create(request=request)
            action = "created"
        tool_ids[name] = response.id
        print(f"tool {name}: {action} ({response.id})")
    return tool_ids


def _conversation_config_sdk(tool_ids: dict[str, str]):
    t = _sdk_types()
    cfg = agent_config.build_conversation_config(list(tool_ids.values()))
    agent = cfg["agent"]
    prompt = agent["prompt"]
    end_call = prompt["built_in_tools"]["end_call"]
    return t.ConversationalConfig(
        agent=t.AgentConfig(
            first_message=agent["first_message"],
            language=agent["language"],
            prompt=t.PromptAgentApiModelOutput(
                prompt=prompt["prompt"],
                llm=prompt["llm"],
                temperature=prompt["temperature"],
                tool_ids=prompt["tool_ids"],
                built_in_tools=t.BuiltInToolsOutput(
                    end_call=t.SystemToolConfigOutput(
                        name=end_call["name"],
                        description=end_call["description"],
                        pre_tool_speech=end_call["pre_tool_speech"],
                        params=t.SystemToolConfigOutputParams_EndCall(),
                    )
                ),
            ),
        )
    )


def _platform_settings_sdk():
    t = _sdk_types()
    settings = agent_config.build_platform_settings()
    data_collection = {
        name: t.AnalysisProperty(
            type=field["type"],
            description=field.get("description", ""),
            enum=field.get("enum"),
        )
        for name, field in settings["data_collection"].items()
    }
    return t.AgentPlatformSettingsRequestModel(
        auth=t.AuthSettings(enable_auth=True),
        data_collection=data_collection,
        data_collection_scopes=settings["data_collection_scopes"],
    )


def upsert_agent(api: Any, agent_id: str | None, tool_ids: dict[str, str]) -> str:
    """Update the agent in place; create it when the id is absent or gone (404)."""
    conversation_config = _conversation_config_sdk(tool_ids)
    platform_settings = _platform_settings_sdk()

    if agent_id:
        try:
            api.conversational_ai.agents.update(
                agent_id,
                conversation_config=conversation_config,
                platform_settings=platform_settings,
                name=agent_config.AGENT_NAME,
            )
            print(f"agent updated in place ({agent_id})")
            return agent_id
        except Exception as exc:
            if _status_code(exc) != 404:
                raise RuntimeError(f"could not update agent {agent_id}: {exc}") from exc
            print(f"agent {agent_id} not found remotely — creating a new one")

    response = api.conversational_ai.agents.create(
        conversation_config=conversation_config,
        platform_settings=platform_settings,
        name=agent_config.AGENT_NAME,
        tags=["hack-nation", "negotiator"],
    )
    new_id = getattr(response, "agent_id", None)
    if not new_id:
        raise RuntimeError("ElevenLabs create-agent response did not contain an agent_id")
    print(f"agent created ({new_id})")
    return new_id


def verify_remote_agent(api: Any, agent_id: str, tool_ids: dict[str, str]) -> None:
    """Re-fetch the agent and assert the remote state matches our canonical config."""
    remote = _as_dict(api.conversational_ai.agents.get(agent_id))
    if remote.get("agent_id") != agent_id:
        raise RuntimeError("verification: remote returned a different agent_id")
    agent = _as_dict(_as_dict(remote.get("conversation_config", {})).get("agent", {}))
    prompt = _as_dict(agent.get("prompt", {}))
    if prompt.get("prompt") != agent_config.CALLER_SYSTEM_PROMPT:
        raise RuntimeError("verification: remote system prompt does not match agent_config.CALLER_SYSTEM_PROMPT")
    if agent.get("first_message") != agent_config.FIRST_MESSAGE:
        raise RuntimeError("verification: remote first_message does not match agent_config.FIRST_MESSAGE")
    if set(prompt.get("tool_ids") or []) != set(tool_ids.values()):
        raise RuntimeError(
            f"verification: remote tool_ids {sorted(prompt.get('tool_ids') or [])} "
            f"!= expected {sorted(tool_ids.values())}"
        )
    end_call = _as_dict(_as_dict(prompt.get("built_in_tools", {})).get("end_call") or {})
    if end_call.get("name") != "end_call":
        raise RuntimeError("verification: end_call built-in tool is missing on the remote agent")
    print("verify: prompt, first_message, tool_ids, end_call all match ✓")


# ---- CLI -------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision the ElevenLabs negotiator agent from code.")
    parser.add_argument("--agent-id", default=None, help="Agent id to update (default: env ELEVENLABS_AGENT_ID)")
    parser.add_argument("--dry-run", action="store_true", help="Print the payload; make no API calls")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    agent_id = args.agent_id or os.getenv("ELEVENLABS_AGENT_ID") or None

    if args.dry_run:
        payload = {
            "agent_id": agent_id or "(create new)",
            "name": agent_config.AGENT_NAME,
            "conversation_config": agent_config.build_conversation_config(["<tool_id:" + n + ">" for n in agent_config.CLIENT_TOOL_DEFINITIONS]),
            "platform_settings": agent_config.build_platform_settings(),
            "client_tools": agent_config.CLIENT_TOOL_DEFINITIONS,
        }
        print(json.dumps(payload, indent=2))
        return 0

    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        print("ELEVENLABS_API_KEY is not set — aborting before any API call.", file=sys.stderr)
        return 1

    from elevenlabs.client import ElevenLabs
    api = ElevenLabs(api_key=api_key)

    tool_ids = upsert_client_tools(api)
    result_id = upsert_agent(api, agent_id, tool_ids)
    verify_remote_agent(api, result_id, tool_ids)

    if result_id != agent_id:
        print(f"\nNEW AGENT ID: {result_id}\nUpdate .env: ELEVENLABS_AGENT_ID={result_id}")
    else:
        print(f"\nagent {result_id} is in sync with app/agent_config.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
