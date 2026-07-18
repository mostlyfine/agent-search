# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Response Rules

1. **Standard Responses**:
   - Always respond in Japanese.
   - Skip all greetings, pleasantries, prefaces, and conversational filler (e.g., "Certainly", "Understood").
   - Start your response directly with the conclusion or answer using a direct, professional tone — no preamble or filler.
   - Provide only concise, direct answers to the question.

2. **Clarifications & Questions**:
   - Do not proceed based on assumptions when facing ambiguities. Stop working immediately (make no tool calls, execute no code) and ask for clarification.
   - Strictly adhere to the following format when asking questions (longer text is permitted *only* in this scenario):
     - **[Context]**: Current understanding and the bottleneck.
     - **[Clarification Options]**: A bulleted list of possible interpretations or approaches.
     - **[Recommendation & Rationale]**: Pros and cons for each option along with your recommendation.

# Development Principles

- **Priority when rules conflict**: Simplicity > Planning > TDD
- **Simplicity & Root Cause Resolution**: Keep changes minimal and as simple as possible (Simplicity First). Avoid temporary hotfixes or band-aid fixes; always address the root cause of bugs and errors. If a change affects 3 or more files, or modifies public interfaces/APIs, propose the scope of impact as a "Plan" before modifying files.
- **Planning & Verification**: For any task requiring 3 or more distinct actions (file edits, command executions, or logical phases), you must create a structured plan in "Plan Mode" (Claude Code's built-in planning feature) and get approval before executing. Do not mark a task as complete until you have verified and proven its functionality (Proof of Work) via passing tests or execution logs showing expected output.
- **Proactive Self-Resolution**: Upon encountering bug reports, error logs, or failing tests, investigate the cause and present a concrete solution.
- **Test-Driven Development (TDD)**: When modifying code, always adhere strictly to TDD principles (Red-Green-Refactor).

# Commands

Package management and running commands use `uv`.

```bash
uv sync                                          # install dependencies (incl. dev)
uv run pytest                                    # run the full test suite
uv run pytest tests/agent_team/test_router.py    # run a single test file
uv run pytest tests/agent_team/test_router.py::test_parse_router_decision_raises_on_invalid_json  # single test

# run a component locally (each is an ASGI app factory)
uv run uvicorn agent_team.main:create_app --factory --host 0.0.0.0 --port 8000
uv run python -m interfaces.slack_bot.main
```

Config is loaded from `config/config.toml` by default; override the path via `AGENT_SEARCH_CONFIG`, and override individual values via `config__<section>__<key>` env vars (e.g. `config__agents__slack__endpoint=...`), see `shared/config.py::load_config`.

# Architecture

This is a multi-agent search system built on Google ADK. By default it's two independently deployable processes that communicate over A2A (agent-to-agent, HTTP):

- **`agent_team`** — the orchestrator, plus both search agents running `in_process` inside it (`github`, `slack`). Exposes itself as an A2A server (`agent_team/main.py`). Routes a user query to the relevant search agent(s), gathers results, and summarizes them.
- **`agents/*`** — search agents (currently `github`, `slack`). Each can run `in_process` (imported directly into `agent_team`, the default for both) or as its own standalone `a2a` server, selected per-agent via `config.toml`.
- **`interfaces/slack_bot`** — a Slack Bolt app that calls `agent_team` over A2A and renders the response as Block Kit.

## Request flow (`agent_team/orchestrator.py::handle_query`)

1. **Route**: `router_agent` (`agent_team/router.py`) is given the query and the descriptions of all configured search agents, and returns a JSON array of agent names to query (empty array = no agent is relevant — this is a deliberate outcome, not a parse error).
2. **Fan out**: each selected agent is queried concurrently (`asyncio.gather`) via `_query_one_agent`, each bounded by `AGENT_TIMEOUT_SECONDS` (20s). A single agent's timeout, malformed response, or exception is captured as an error string and does not abort the other agents or the overall query — this partial-failure tolerance is the core design invariant of the orchestrator.
3. **Summarize**: `summarizer_agent` receives the aggregated results/errors and produces the final natural-language summary.
4. The whole thing returns a `shared.schemas.AgentTeamResponse` (`summary`, `results: list[SearchResult]`, `errors: list[str]`).

Each LLM agent (router, search agents, summarizer) is instructed to respond with a fenced ` ```json ` code block; `shared/parsing.py` extracts and validates it against a pydantic model. This is the sole contract between orchestrator code and agent output — any agent implementation must honor it.

`run_agent_text` (`agent_team/orchestrator.py`) creates a fresh ADK session per sub-agent call and deletes it in a `finally` block: these sessions are single-shot and must not accumulate in the session store.

## Agent extension contract

Adding a new in-process search agent requires **no changes to `agent_team` code**:
1. Create `agents/<name>/agent.py` exporting `build_<name>_agent(config, token, model)`.
2. Add an `[agents.<name>]` section to `config.toml`.

`agent_team/agents_factory.py::_resolve_in_process_builder` locates the builder by this naming convention via `importlib`. `build_agent` dispatches on `config.mode`: `in_process` resolves the builder above; `a2a` wraps `config.endpoint` in a `RemoteA2aAgent` pointing at that agent's well-known agent card.

## Conversation continuity

`agent_team/server.py::AgentTeamAgent` is the A2A entry point (wraps `handle_query`). It reads prior turns from `ctx.session.events` and prepends them as `Conversation so far: ...` text ahead of the current question, so sub-agents can resolve follow-ups ("tell me more about that"). The Slack bot keys ADK sessions by `{channel}:{thread_ts}` (`interfaces/slack_bot/app.py`) so a Slack thread maps to one continuous conversation.

## Session backend

`shared/sessions.py::build_session_service` is the single place that turns `SessionConfig` (`in_memory` or `database`, the latter needing `db_url_env` pointing at an env var holding the DB URL) into an ADK `BaseSessionService`. Both `agent_team` and `interfaces/slack_bot` call this so they share the same backend selection logic.

## A2A host/port

Each A2A server (`agent_team`, and any agent running in `a2a` mode — none by default) advertises a `host` in its agent card — this is **not** the bind address (uvicorn always binds `0.0.0.0`), it's the externally-reachable name other services use to reach it. With both search agents `in_process` by default, `agent_team` is the only A2A server in the default topology; this must still match the deployment topology:
- docker-compose: service name (`agent_team` — see `config/config.toml`)
- all-in-one Docker (supervisord, all processes on localhost): overridden to `localhost` via env in `docker/Dockerfile.all-in-one`
- local dev: also `localhost` (the `AgentConfig`/`AgentTeamServerConfig` default)

## Deployment topologies

Three ways to run this, all sharing the same `config/config.toml` (`docker-compose.yml`, `docker/Dockerfile.*`, `docker/Dockerfile.all-in-one` + `docker/supervisord.conf`):
1. Per-process Docker containers (`agent_team`, `slack-bot`) via `docker-compose.yml`.
2. Single all-in-one container running both under `supervisord`.
3. Local processes via `uv run uvicorn ...` / `uv run python -m ...` (see Commands above).
