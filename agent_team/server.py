from __future__ import annotations

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.sessions import BaseSessionService
from google.genai import types
from pydantic import ConfigDict, SkipValidation

from agent_team.orchestrator import handle_query

_HISTORY_LINE_MAX_CHARS = 500


def _format_history(ctx: InvocationContext, current_query: str) -> str:
    """Render prior session turns so sub-agents can resolve follow-up questions."""
    session = getattr(ctx, "session", None)
    events = getattr(session, "events", None) or []
    lines: list[str] = []
    for event in events:
        content = getattr(event, "content", None)
        if not content or not content.parts:
            continue
        text = "".join(part.text or "" for part in content.parts).strip()
        if not text:
            continue
        role = "user" if content.role == "user" else "assistant"
        lines.append(f"{role}: {text[:_HISTORY_LINE_MAX_CHARS]}")
    # The runner may have already appended the current turn to the session.
    if lines and current_query and lines[-1] == f"user: {current_query[:_HISTORY_LINE_MAX_CHARS]}":
        lines.pop()
    return "\n".join(lines)


class AgentTeamAgent(BaseAgent):
    """A2A entry point that delegates every incoming query to `handle_query`.

    The collaborator fields (router/summarizer/search agents, session service)
    are annotated with `SkipValidation` because pydantic would otherwise try to
    coerce them via `BaseAgent`/`BaseSessionService` instance checks, which
    rejects the test doubles (and any duck-typed agent) used to construct this
    agent; the runtime behavior is unaffected since these are only stored and
    passed straight through to `handle_query`.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    router_agent: SkipValidation[BaseAgent]
    summarizer_agent: SkipValidation[BaseAgent]
    search_agents: dict[str, SkipValidation[BaseAgent]]
    agent_sources: dict[str, str]
    session_service: SkipValidation[BaseSessionService]

    async def _run_async_impl(self, ctx: InvocationContext):
        query = ""
        if ctx.user_content and ctx.user_content.parts:
            query = "".join(part.text or "" for part in ctx.user_content.parts)

        history = _format_history(ctx, current_query=query)
        if history:
            query = (
                f"Conversation so far:\n{history}\n\nCurrent question: {query}"
            )

        response = await handle_query(
            router_agent=self.router_agent,
            summarizer_agent=self.summarizer_agent,
            search_agents=self.search_agents,
            agent_sources=self.agent_sources,
            session_service=self.session_service,
            query=query,
        )
        yield Event(
            author=self.name,
            content=types.Content(
                role="model", parts=[types.Part(text=response.model_dump_json())]
            ),
        )
