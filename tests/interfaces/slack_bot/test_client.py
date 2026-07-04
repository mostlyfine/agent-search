from unittest.mock import MagicMock, patch

from google.genai import types

from interfaces.slack_bot.client import AgentTeamClient
from shared.schemas import AgentTeamResponse


class FakeEvent:
    def __init__(self, text: str):
        self._text = text

    def is_final_response(self) -> bool:
        return True

    @property
    def content(self):
        return types.Content(role="model", parts=[types.Part(text=self._text)])


class FakeSessionService:
    def __init__(self):
        self.sessions = {}

    async def get_session(self, app_name, user_id, session_id):
        return self.sessions.get(session_id)

    async def create_session(self, app_name, user_id, session_id):
        session = MagicMock(id=session_id)
        self.sessions[session_id] = session
        return session


async def test_query_parses_final_event_text_as_agent_team_response():
    expected = AgentTeamResponse(summary="done", results=[], errors=[])

    class FakeRunner:
        def __init__(self, agent, app_name, session_service):
            pass

        async def run_async(self, user_id, session_id, new_message):
            yield FakeEvent(expected.model_dump_json())

    with patch("interfaces.slack_bot.client.RemoteA2aAgent"), \
         patch("interfaces.slack_bot.client.Runner", FakeRunner):
        client = AgentTeamClient(
            agent_team_endpoint="http://localhost:8000",
            session_service=FakeSessionService(),
        )
        response = await client.query(session_id="C1:100.1", user_id="C1", text="find bug X")

    assert response == expected
