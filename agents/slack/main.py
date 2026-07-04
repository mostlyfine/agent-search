import os

from google.adk.a2a.utils.agent_to_a2a import to_a2a

from shared.config import load_config
from agents.slack.agent import build_slack_agent


def create_app():
    config = load_config(os.environ.get("AGENT_SEARCH_CONFIG", "config/config.toml"))
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE" if config.llm.use_vertex_ai else "FALSE"

    agent_config = config.agents["slack"]
    token = os.environ[agent_config.token_env]
    agent = build_slack_agent(agent_config, token=token, model=config.llm.model)
    return to_a2a(agent, port=agent_config.port or 8001)
