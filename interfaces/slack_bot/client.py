from __future__ import annotations

from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH, RemoteA2aAgent
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService, InMemorySessionService
from google.genai import types

from shared.parsing import extract_text
from shared.schemas import AgentTeamResponse

APP_NAME = "agent_search_slack_bot"


class AgentTeamClient:
    def __init__(self, agent_team_endpoint: str, session_service: BaseSessionService | None = None):
        self._agent = RemoteA2aAgent(
            name="agent_team",
            description="Remote agent team that orchestrates multi-agent search.",
            agent_card=f"{agent_team_endpoint}/a2a/agent_team{AGENT_CARD_WELL_KNOWN_PATH}",
            use_legacy=False,
        )
        self._session_service = session_service or InMemorySessionService()

    async def query(self, session_id: str, user_id: str, text: str) -> AgentTeamResponse:
        session = await self._session_service.get_session(
            app_name=APP_NAME, user_id=user_id, session_id=session_id
        )
        if session is None:
            session = await self._session_service.create_session(
                app_name=APP_NAME, user_id=user_id, session_id=session_id
            )

        runner = Runner(agent=self._agent, app_name=APP_NAME, session_service=self._session_service)
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final_text = ""
        async for event in runner.run_async(
            user_id=user_id, session_id=session.id, new_message=message
        ):
            if event.is_final_response() and event.content and event.content.parts:
                final_text = extract_text(event.content)
        return AgentTeamResponse.model_validate_json(final_text)
