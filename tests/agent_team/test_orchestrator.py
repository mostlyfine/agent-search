import asyncio
from unittest.mock import MagicMock, patch

from agent_team import orchestrator


class FakeEvent:
    def __init__(self, text: str):
        self._text = text

    def is_final_response(self) -> bool:
        return True

    @property
    def content(self):
        return MagicMock(parts=[MagicMock(text=self._text)])


class FakeSessionService:
    def __init__(self):
        self.deleted: list[str] = []

    async def create_session(self, app_name, user_id, session_id=None):
        return MagicMock(id=session_id or f"session-for-{user_id}")

    async def delete_session(self, app_name, user_id, session_id):
        self.deleted.append(session_id)


def make_fake_runner_factory(
    text_by_agent_name: dict,
    delay_by_agent_name: dict | None = None,
    raise_by_agent_name: dict | None = None,
):
    delay_by_agent_name = delay_by_agent_name or {}
    raise_by_agent_name = raise_by_agent_name or {}

    class FakeRunner:
        def __init__(self, agent, app_name, session_service):
            self._agent = agent

        async def run_async(self, user_id, session_id, new_message):
            if self._agent.name in raise_by_agent_name:
                raise raise_by_agent_name[self._agent.name]
            delay = delay_by_agent_name.get(self._agent.name, 0)
            if delay:
                await asyncio.sleep(delay)
            yield FakeEvent(text_by_agent_name[self._agent.name])

    return FakeRunner


def make_agent(name: str):
    agent = MagicMock()
    agent.name = name
    return agent


async def test_handle_query_aggregates_results_from_all_selected_agents():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")
    slack_agent = make_agent("slack_agent")

    text_by_agent = {
        "router_agent": '```json\n["github", "slack"]\n```',
        "github_agent": '```json\n[{"title": "gh issue", "url": "http://gh", "snippet": "s1"}]\n```',
        "slack_agent": '```json\n[{"title": "#general", "url": "http://slack", "snippet": "s2"}]\n```',
        "summarizer_agent": "Found one GitHub issue and one Slack message.",
    }

    with patch.object(orchestrator, "Runner", make_fake_runner_factory(text_by_agent)):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent, "slack": slack_agent},
            agent_sources={"github": "github", "slack": "slack"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert response.model_dump() == {
        "summary": "Found one GitHub issue and one Slack message.",
        "results": [
            {"source": "github", "title": "gh issue", "url": "http://gh", "snippet": "s1"},
            {"source": "slack", "title": "#general", "url": "http://slack", "snippet": "s2"},
        ],
        "errors": [],
    }


async def test_handle_query_records_error_and_keeps_other_results_on_timeout():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")
    slack_agent = make_agent("slack_agent")

    text_by_agent = {
        "router_agent": '```json\n["github", "slack"]\n```',
        "github_agent": '```json\n[{"title": "gh issue", "url": "http://gh", "snippet": "s1"}]\n```',
        "slack_agent": '```json\n[]\n```',
        "summarizer_agent": "Found one GitHub issue; Slack search timed out.",
    }

    with patch.object(
        orchestrator,
        "Runner",
        make_fake_runner_factory(text_by_agent, delay_by_agent_name={"slack_agent": 10}),
    ), patch.object(orchestrator, "AGENT_TIMEOUT_SECONDS", 0.05):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent, "slack": slack_agent},
            agent_sources={"github": "github", "slack": "slack"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert [r.model_dump() for r in response.results] == [
        {"source": "github", "title": "gh issue", "url": "http://gh", "snippet": "s1"}
    ]
    assert response.errors == ["slack: timeout after 0.05s"]


async def test_handle_query_falls_back_to_all_agents_when_router_output_unparseable():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")

    text_by_agent = {
        "router_agent": "not json at all",
        "github_agent": '```json\n[]\n```',
        "summarizer_agent": "Nothing found.",
    }

    with patch.object(orchestrator, "Runner", make_fake_runner_factory(text_by_agent)):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent},
            agent_sources={"github": "github"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert response.results == []
    assert response.errors == []
    assert response.summary == "Nothing found."


async def test_handle_query_records_error_when_agent_output_is_unparseable():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")

    text_by_agent = {
        "router_agent": '```json\n["github"]\n```',
        "github_agent": "no json block here",
        "summarizer_agent": "Nothing usable came back.",
    }

    with patch.object(orchestrator, "Runner", make_fake_runner_factory(text_by_agent)):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent},
            agent_sources={"github": "github"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert response.results == []
    assert len(response.errors) == 1
    assert response.errors[0].startswith("github: ")


async def test_handle_query_records_error_when_agent_raises_unexpected_exception():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")
    slack_agent = make_agent("slack_agent")

    text_by_agent = {
        "router_agent": '```json\n["github", "slack"]\n```',
        "github_agent": '```json\n[{"title": "gh issue", "url": "http://gh", "snippet": "s1"}]\n```',
        "slack_agent": '```json\n[]\n```',
        "summarizer_agent": "Found one GitHub issue; Slack failed.",
    }

    with patch.object(
        orchestrator,
        "Runner",
        make_fake_runner_factory(
            text_by_agent, raise_by_agent_name={"slack_agent": RuntimeError("boom")}
        ),
    ):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent, "slack": slack_agent},
            agent_sources={"github": "github", "slack": "slack"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert [r.model_dump() for r in response.results] == [
        {"source": "github", "title": "gh issue", "url": "http://gh", "snippet": "s1"}
    ]
    assert response.errors == ["slack: boom"]


async def test_handle_query_falls_back_to_all_agents_when_router_raises():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")

    text_by_agent = {
        "router_agent": "irrelevant",
        "github_agent": '```json\n[{"title": "gh issue", "url": "http://gh", "snippet": "s1"}]\n```',
        "summarizer_agent": "Found one GitHub issue.",
    }

    with patch.object(
        orchestrator,
        "Runner",
        make_fake_runner_factory(
            text_by_agent, raise_by_agent_name={"router_agent": RuntimeError("router down")}
        ),
    ):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent},
            agent_sources={"github": "github"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert [r.model_dump() for r in response.results] == [
        {"source": "github", "title": "gh issue", "url": "http://gh", "snippet": "s1"}
    ]


async def test_handle_query_degrades_summary_when_summarizer_fails():
    router_agent = make_agent("router_agent")
    summarizer_agent = make_agent("summarizer_agent")
    github_agent = make_agent("github_agent")

    text_by_agent = {
        "router_agent": '```json\n["github"]\n```',
        "github_agent": '```json\n[{"title": "gh issue", "url": "http://gh", "snippet": "s1"}]\n```',
        "summarizer_agent": "irrelevant",
    }

    with patch.object(
        orchestrator,
        "Runner",
        make_fake_runner_factory(
            text_by_agent,
            raise_by_agent_name={"summarizer_agent": RuntimeError("summarizer down")},
        ),
    ):
        response = await orchestrator.handle_query(
            router_agent=router_agent,
            summarizer_agent=summarizer_agent,
            search_agents={"github": github_agent},
            agent_sources={"github": "github"},
            session_service=FakeSessionService(),
            query="find bug X",
        )

    assert [r.model_dump() for r in response.results] == [
        {"source": "github", "title": "gh issue", "url": "http://gh", "snippet": "s1"}
    ]
    assert response.summary == ""
    assert any(e.startswith("summarizer: ") for e in response.errors)
