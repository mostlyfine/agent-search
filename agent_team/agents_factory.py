import importlib

from google.adk.agents import BaseAgent
from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH, RemoteA2aAgent

from shared.config import AgentConfig


def _resolve_in_process_builder(name: str):
    """Locate agents/<name>/agent.py:build_<name>_agent by convention.

    This keeps the spec's extension contract: adding an in-process agent only
    requires a new agents/<name>/ package plus a config.toml entry — no edits
    to agent_team code.
    """
    try:
        module = importlib.import_module(f"agents.{name}.agent")
    except ModuleNotFoundError as exc:
        raise ValueError(
            f"no in-process agent found for '{name}' (expected agents/{name}/agent.py)"
        ) from exc
    builder = getattr(module, f"build_{name}_agent", None)
    if builder is None:
        raise ValueError(f"agents.{name}.agent must define build_{name}_agent")
    return builder


def build_agent(
    name: str, config: AgentConfig, token: str, model: str = "gemini-flash-latest"
) -> BaseAgent:
    if config.mode == "in_process":
        builder = _resolve_in_process_builder(name)
        return builder(config, token=token, model=model)

    if config.mode == "a2a":
        if not config.endpoint:
            raise ValueError(f"agents.{name}.endpoint is required when mode='a2a'")
        return RemoteA2aAgent(
            name=f"{name}_agent",
            description=f"Remote {name} search agent.",
            agent_card=f"{config.endpoint}/a2a/{name}_agent{AGENT_CARD_WELL_KNOWN_PATH}",
            use_legacy=False,
        )

    raise ValueError(f"unknown agent mode: {config.mode}")
