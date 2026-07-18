from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class LlmConfig(BaseModel):
    model: str = "gemini-flash-latest"
    use_vertex_ai: bool = False


class SessionConfig(BaseModel):
    backend: str = "in_memory"
    db_url_env: str | None = None
    # Used only when backend = "gcs": name of the env var holding the bucket
    # name, and the object-name prefix inside that bucket.
    gcs_bucket_env: str | None = None
    gcs_prefix: str = "agent-search-sessions"


class ConversationHistoryConfig(BaseModel):
    enabled: bool = True


class AgentTeamServerConfig(BaseModel):
    # Externally reachable hostname advertised in the A2A agent card
    # (the bind address is uvicorn's --host, not this field).
    host: str = "localhost"
    port: int = 8000
    history: ConversationHistoryConfig = ConversationHistoryConfig()


class SlackBotInterfaceConfig(BaseModel):
    mode: str = "socket"
    token_env: str = "SLACK_BOT_TOKEN"
    agent_team_endpoint: str = "http://localhost:8000"


class AgentConfig(BaseModel):
    mode: str = "in_process"
    # Externally reachable hostname advertised in the A2A agent card
    # (used only when this agent runs as its own A2A server).
    host: str = "localhost"
    port: int | None = None
    endpoint: str | None = None
    token_env: str | None = None
    instruction_path: str | None = None


class AppConfig(BaseModel):
    llm: LlmConfig = LlmConfig()
    session: SessionConfig = SessionConfig()
    agent_team: AgentTeamServerConfig = AgentTeamServerConfig()
    interfaces: dict[str, SlackBotInterfaceConfig] = {}
    agents: dict[str, AgentConfig] = {}


def _coerce_like(current: Any, value: str) -> Any:
    if isinstance(current, bool):
        return value.lower() in ("1", "true", "yes")
    if isinstance(current, int):
        return int(value)
    return value


def _set_nested(data: dict[str, Any], keys: list[str], value: str) -> None:
    cursor = data
    for key in keys[:-1]:
        next_val = cursor.setdefault(key, {})
        if not isinstance(next_val, dict):
            raise ValueError(f"env override path conflicts with non-dict config value at '{key}'")
        cursor = next_val
    leaf = keys[-1]
    cursor[leaf] = _coerce_like(cursor.get(leaf), value)


def load_config(path: str | Path, env: dict[str, str] | None = None) -> AppConfig:
    env = dict(os.environ) if env is None else env
    with open(path, "rb") as f:
        data = tomllib.load(f)

    prefix = "config__"
    for key, value in env.items():
        if not key.startswith(prefix):
            continue
        parts = key[len(prefix):].lower().split("__")
        _set_nested(data, parts, value)

    return AppConfig.model_validate(data)
