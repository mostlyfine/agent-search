import asyncio
import logging
import os

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from google.adk.agents import BaseAgent
from google.adk.runners import Runner

from shared.config import load_config
from shared.sessions import build_session_service
from agent_team.agents_factory import build_agent
from agent_team.router import build_router_agent
from agent_team.server import AgentTeamAgent
from agent_team.summarizer import build_summarizer_agent

logger = logging.getLogger(__name__)

HEALTH_CHECK_TIMEOUT_SECONDS = 10.0


def check_agent_health(agent: BaseAgent) -> bool:
    """Probe an in-process agent's toolsets (e.g. MCP connections) at startup.

    Per the spec, an agent whose MCP server is unreachable is skipped so it
    does not burn a full query timeout on every request during the outage.
    """
    tools = getattr(agent, "tools", None)
    if not isinstance(tools, (list, tuple)):
        return True

    probeable_tools = [tool for tool in tools if getattr(tool, "get_tools", None)]
    if not probeable_tools:
        return True

    async def _probe_all() -> None:
        await asyncio.gather(*(tool.get_tools() for tool in probeable_tools))

    try:
        asyncio.run(asyncio.wait_for(_probe_all(), timeout=HEALTH_CHECK_TIMEOUT_SECONDS))
        return True
    except Exception as exc:  # noqa: BLE001 - a broken agent must not break startup
        logger.warning("agent %s failed its health check, skipping: %s", agent.name, exc)
        return False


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
        if agent_config.mode == "in_process" and not check_agent_health(agent):
            continue
        search_agents[name] = agent
        agent_sources[name] = name
        agent_descriptions[name] = agent.description

    session_service = build_session_service(config.session)
    team_agent = AgentTeamAgent(
        name="agent_team",
        router_agent=build_router_agent(agent_descriptions, model=config.llm.model),
        summarizer_agent=build_summarizer_agent(model=config.llm.model),
        search_agents=search_agents,
        agent_sources=agent_sources,
        session_service=session_service,
        history_enabled=config.agent_team.history.enabled,
    )
    # Pass an explicit runner so the A2A-facing conversation store honors the
    # configured session backend (to_a2a's default runner is in-memory only),
    # and an explicit host so the advertised agent card URL is reachable from
    # other containers/services (to_a2a defaults to localhost).
    runner = Runner(
        agent=team_agent, app_name=team_agent.name, session_service=session_service
    )
    return to_a2a(
        team_agent,
        host=config.agent_team.host,
        port=config.agent_team.port,
        runner=runner,
    )
