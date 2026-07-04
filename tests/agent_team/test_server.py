from unittest.mock import AsyncMock, MagicMock, patch

from google.genai import types

from agent_team.server import AgentTeamAgent
from shared.schemas import AgentTeamResponse


async def test_agent_team_agent_yields_json_response_from_handle_query():
    router_agent = MagicMock()
    summarizer_agent = MagicMock()
    github_agent = MagicMock()
    session_service = MagicMock()

    team_agent = AgentTeamAgent(
        name="agent_team",
        router_agent=router_agent,
        summarizer_agent=summarizer_agent,
        search_agents={"github": github_agent},
        agent_sources={"github": "github"},
        session_service=session_service,
    )

    fake_response = AgentTeamResponse(summary="done", results=[], errors=[])
    ctx = MagicMock()
    ctx.user_content = types.Content(role="user", parts=[types.Part(text="find bug X")])

    with patch("agent_team.server.handle_query", new=AsyncMock(return_value=fake_response)) as mock_handle_query:
        events = [event async for event in team_agent._run_async_impl(ctx)]

    mock_handle_query.assert_called_once_with(
        router_agent=router_agent,
        summarizer_agent=summarizer_agent,
        search_agents={"github": github_agent},
        agent_sources={"github": "github"},
        session_service=session_service,
        query="find bug X",
    )
    assert len(events) == 1
    assert events[0].content.parts[0].text == fake_response.model_dump_json()
