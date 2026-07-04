import os

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.adk.sessions import DatabaseSessionService, InMemorySessionService

from shared.config import AppConfig, load_config
from agent_team.agents_factory import build_agent
from agent_team.router import build_router_agent
from agent_team.server import AgentTeamAgent
from agent_team.summarizer import build_summarizer_agent


def _build_session_service(config: AppConfig):
    if config.session.backend == "database":
        db_url = os.environ[config.session.db_url_env]
        return DatabaseSessionService(db_url=db_url)
    return InMemorySessionService()


def create_app():
    config = load_config(os.environ.get("AGENT_SEARCH_CONFIG", "config/config.toml"))
    os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "TRUE" if config.llm.use_vertex_ai else "FALSE"

    search_agents = {}
    agent_sources = {}
    agent_descriptions = {}
    for name, agent_config in config.agents.items():
        token = (
            os.environ[agent_config.token_env]
            if agent_config.mode == "in_process" and agent_config.token_env
            else ""
        )
        agent = build_agent(name, agent_config, token=token, model=config.llm.model)
        search_agents[name] = agent
        agent_sources[name] = name
        agent_descriptions[name] = agent.description

    team_agent = AgentTeamAgent(
        name="agent_team",
        router_agent=build_router_agent(agent_descriptions, model=config.llm.model),
        summarizer_agent=build_summarizer_agent(model=config.llm.model),
        search_agents=search_agents,
        agent_sources=agent_sources,
        session_service=_build_session_service(config),
    )
    return to_a2a(team_agent, port=config.agent_team.port)
