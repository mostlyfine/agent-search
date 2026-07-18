from unittest.mock import AsyncMock, MagicMock, patch

from google.genai import types

from agent_team.server import AgentTeamAgent
from shared.schemas import AgentTeamResponse


def _make_team_agent(history_enabled: bool = True):
    return AgentTeamAgent(
        name="agent_team",
        router_agent=MagicMock(),
        summarizer_agent=MagicMock(),
        search_agents={"github": MagicMock()},
        agent_sources={"github": "github"},
        session_service=MagicMock(),
        history_enabled=history_enabled,
    )


def _make_ctx(query: str, history_events: list | None = None):
    ctx = MagicMock()
    ctx.user_content = types.Content(role="user", parts=[types.Part(text=query)])
    ctx.session.events = history_events or []
    return ctx


def _make_event(role: str, text: str):
    event = MagicMock()
    event.content = types.Content(role=role, parts=[types.Part(text=text)])
    return event


async def test_agent_team_agent_yields_json_response_from_handle_query():
    team_agent = _make_team_agent()
    fake_response = AgentTeamResponse(summary="done", results=[], errors=[])
    ctx = _make_ctx("find bug X")

    with patch("agent_team.server.handle_query", new=AsyncMock(return_value=fake_response)) as mock_handle_query:
        events = [event async for event in team_agent._run_async_impl(ctx)]

    mock_handle_query.assert_called_once_with(
        router_agent=team_agent.router_agent,
        summarizer_agent=team_agent.summarizer_agent,
        search_agents=team_agent.search_agents,
        agent_sources=team_agent.agent_sources,
        session_service=team_agent.session_service,
        query="find bug X",
    )
    assert len(events) == 1
    assert events[0].content.parts[0].text == fake_response.model_dump_json()


async def test_agent_team_agent_prepends_session_history_to_query():
    team_agent = _make_team_agent()
    fake_response = AgentTeamResponse(summary="done", results=[], errors=[])
    ctx = _make_ctx(
        "tell me more about that",
        history_events=[
            _make_event("user", "search auth errors on GitHub"),
            _make_event("model", "found issue #42"),
        ],
    )

    with patch("agent_team.server.handle_query", new=AsyncMock(return_value=fake_response)) as mock_handle_query:
        [event async for event in team_agent._run_async_impl(ctx)]

    query = mock_handle_query.call_args.kwargs["query"]
    assert "user: search auth errors on GitHub" in query
    assert "assistant: found issue #42" in query
    assert query.endswith("Current question: tell me more about that")


async def test_agent_team_agent_excludes_current_turn_from_history():
    team_agent = _make_team_agent()
    fake_response = AgentTeamResponse(summary="done", results=[], errors=[])
    # The runner may have already appended the current turn to session.events.
    ctx = _make_ctx(
        "find bug X",
        history_events=[_make_event("user", "find bug X")],
    )

    with patch("agent_team.server.handle_query", new=AsyncMock(return_value=fake_response)) as mock_handle_query:
        [event async for event in team_agent._run_async_impl(ctx)]

    assert mock_handle_query.call_args.kwargs["query"] == "find bug X"


async def test_agent_team_agent_skips_history_when_disabled():
    team_agent = _make_team_agent(history_enabled=False)
    fake_response = AgentTeamResponse(summary="done", results=[], errors=[])
    ctx = _make_ctx(
        "tell me more about that",
        history_events=[
            _make_event("user", "search auth errors on GitHub"),
            _make_event("model", "found issue #42"),
        ],
    )

    with patch("agent_team.server.handle_query", new=AsyncMock(return_value=fake_response)) as mock_handle_query:
        [event async for event in team_agent._run_async_impl(ctx)]

    assert mock_handle_query.call_args.kwargs["query"] == "tell me more about that"
