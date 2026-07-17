from __future__ import annotations

import asyncio
import uuid

from google.adk.agents import BaseAgent
from google.adk.runners import Runner
from google.adk.sessions import BaseSessionService
from google.genai import types

from shared.parsing import ResponseParseError, parse_json_list
from shared.schemas import AgentTeamResponse, SearchResult
from agent_team.router import parse_router_decision

APP_NAME = "agent_search"
AGENT_TIMEOUT_SECONDS = 20.0


async def run_agent_text(
    agent: BaseAgent, session_service: BaseSessionService, user_id: str, text: str
) -> str:
    session = await session_service.create_session(app_name=APP_NAME, user_id=user_id)
    try:
        runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final_text = ""
        async for event in runner.run_async(
            user_id=user_id, session_id=session.id, new_message=message
        ):
            if event.is_final_response() and event.content and event.content.parts:
                final_text = "".join(part.text or "" for part in event.content.parts)
        return final_text
    finally:
        # Sub-agent sessions are single-shot; without cleanup the store grows
        # unboundedly for the lifetime of the process.
        await session_service.delete_session(
            app_name=APP_NAME, user_id=user_id, session_id=session.id
        )


async def _query_one_agent(
    name: str,
    agent: BaseAgent,
    source: str,
    session_service: BaseSessionService,
    query: str,
) -> tuple[list[SearchResult], str | None]:
    user_id = f"agent-team-{uuid.uuid4()}"
    try:
        try:
            text = await asyncio.wait_for(
                run_agent_text(agent, session_service, user_id, query),
                timeout=AGENT_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            return [], f"{name}: timeout after {AGENT_TIMEOUT_SECONDS}s"

        try:
            results = parse_json_list(text, SearchResult)
        except ResponseParseError as exc:
            return [], f"{name}: {exc}"

        for result in results:
            result.source = source
        return results, None
    except Exception as exc:  # noqa: BLE001 - one agent's failure must not abort the query
        return [], f"{name}: {exc}"


async def handle_query(
    *,
    router_agent: BaseAgent,
    summarizer_agent: BaseAgent,
    search_agents: dict[str, BaseAgent],
    agent_sources: dict[str, str],
    session_service: BaseSessionService,
    query: str,
) -> AgentTeamResponse:
    router_user_id = f"router-{uuid.uuid4()}"
    try:
        router_text = await asyncio.wait_for(
            run_agent_text(router_agent, session_service, router_user_id, query),
            timeout=AGENT_TIMEOUT_SECONDS,
        )
        selected_names = parse_router_decision(router_text, list(search_agents.keys()))
    except Exception:  # noqa: BLE001 - a broken router must not abort the query
        selected_names = list(search_agents.keys())

    outcomes = await asyncio.gather(
        *(
            _query_one_agent(
                name, search_agents[name], agent_sources[name], session_service, query
            )
            for name in selected_names
        ),
        return_exceptions=True,
    )

    results: list[SearchResult] = []
    errors: list[str] = []
    for name, outcome in zip(selected_names, outcomes):
        if isinstance(outcome, BaseException):
            errors.append(f"{name}: {outcome}")
            continue
        agent_results, error = outcome
        results.extend(agent_results)
        if error:
            errors.append(error)

    summary_input = (
        f"User question: {query}\n"
        f"Search results (JSON): {[r.model_dump() for r in results]}\n"
        f"Errors: {errors}"
    )
    summary_user_id = f"summarizer-{uuid.uuid4()}"
    try:
        summary = await asyncio.wait_for(
            run_agent_text(summarizer_agent, session_service, summary_user_id, summary_input),
            timeout=AGENT_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        summary = ""
        errors.append(f"summarizer: timeout after {AGENT_TIMEOUT_SECONDS}s")
    except Exception as exc:  # noqa: BLE001 - a broken summarizer must not abort the query
        summary = ""
        errors.append(f"summarizer: {exc}")

    return AgentTeamResponse(summary=summary, results=results, errors=errors)
