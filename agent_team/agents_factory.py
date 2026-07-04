from google.adk.agents import BaseAgent
from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH, RemoteA2aAgent

from shared.config import AgentConfig
from agents.github.agent import build_github_agent
from agents.slack.agent import build_slack_agent


def build_agent(
    name: str, config: AgentConfig, token: str, model: str = "gemini-flash-latest"
) -> BaseAgent:
    if config.mode == "in_process":
        builders = {
            "github": build_github_agent,
            "slack": build_slack_agent,
        }
        builder = builders[name]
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
