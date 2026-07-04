from __future__ import annotations

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.sessions import BaseSessionService
from google.genai import types
from pydantic import ConfigDict, SkipValidation

from agent_team.orchestrator import handle_query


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
