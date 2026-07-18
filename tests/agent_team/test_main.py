import asyncio
import os
from unittest.mock import MagicMock, patch

from agent_team.main import check_agent_health, create_app

CONFIG_TOML = """
[llm]
model = "gemini-2.0-pro"
use_vertex_ai = false

[agent_team]
host = "agent_team"
port = 8000

[session]
backend = "in_memory"

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
"""


def test_create_app_wires_all_dependencies(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-test-token")
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)

    with patch("agent_team.main.build_agent") as mock_build_agent, \
         patch("agent_team.main.build_router_agent") as mock_build_router, \
         patch("agent_team.main.build_summarizer_agent") as mock_build_summarizer, \
         patch("agent_team.main.AgentTeamAgent") as mock_team_agent_cls, \
         patch("agent_team.main.Runner") as mock_runner_cls, \
         patch("agent_team.main.to_a2a") as mock_to_a2a:
        mock_github_agent = MagicMock(description="Searches GitHub.")
        mock_build_agent.return_value = mock_github_agent
        mock_to_a2a.return_value = "asgi-app"

        app = create_app()

    mock_build_agent.assert_called_once()
    call_args, call_kwargs = mock_build_agent.call_args
    assert call_args[0] == "github"
    assert call_kwargs["token"] == "ghp-test-token"
    assert call_kwargs["model"] == "gemini-2.0-pro"
    assert os.environ["GOOGLE_GENAI_USE_VERTEXAI"] == "FALSE"

    mock_build_router.assert_called_once_with({"github": "Searches GitHub."}, model="gemini-2.0-pro")
    mock_build_summarizer.assert_called_once_with(model="gemini-2.0-pro")
    mock_team_agent_cls.assert_called_once()
    mock_runner_cls.assert_called_once()
    mock_to_a2a.assert_called_once_with(
        mock_team_agent_cls.return_value,
        host="agent_team",
        port=8000,
        runner=mock_runner_cls.return_value,
    )
    assert app == "asgi-app"
    _, team_kwargs = mock_team_agent_cls.call_args
    assert team_kwargs["history_enabled"] is True


A2A_CONFIG_TOML = """
[llm]
model = "gemini-2.0-pro"
use_vertex_ai = false

[agent_team]
port = 8000

[session]
backend = "in_memory"

[agents.slack]
mode = "a2a"
endpoint = "http://slack-agent:8001"
token_env = "SLACK_USER_TOKEN"
"""


def test_create_app_does_not_require_token_env_for_a2a_agents(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(A2A_CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.delenv("SLACK_USER_TOKEN", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)

    with patch("agent_team.main.build_agent") as mock_build_agent, \
         patch("agent_team.main.build_router_agent"), \
         patch("agent_team.main.build_summarizer_agent"), \
         patch("agent_team.main.AgentTeamAgent"), \
         patch("agent_team.main.Runner"), \
         patch("agent_team.main.to_a2a") as mock_to_a2a:
        mock_slack_agent = MagicMock(description="Searches Slack.")
        mock_build_agent.return_value = mock_slack_agent
        mock_to_a2a.return_value = "asgi-app"

        app = create_app()

    mock_build_agent.assert_called_once()
    call_args, call_kwargs = mock_build_agent.call_args
    assert call_args[0] == "slack"
    assert call_kwargs["token"] == ""
    assert app == "asgi-app"


def test_create_app_skips_in_process_agent_that_fails_health_check(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-test-token")

    with patch("agent_team.main.build_agent") as mock_build_agent, \
         patch("agent_team.main.check_agent_health", return_value=False), \
         patch("agent_team.main.build_router_agent") as mock_build_router, \
         patch("agent_team.main.build_summarizer_agent"), \
         patch("agent_team.main.AgentTeamAgent") as mock_team_agent_cls, \
         patch("agent_team.main.Runner"), \
         patch("agent_team.main.to_a2a") as mock_to_a2a:
        mock_build_agent.return_value = MagicMock(description="Searches GitHub.")
        mock_to_a2a.return_value = "asgi-app"

        create_app()

    mock_build_router.assert_called_once_with({}, model="gemini-2.0-pro")
    _, team_kwargs = mock_team_agent_cls.call_args
    assert team_kwargs["search_agents"] == {}


class _FailingToolset:
    async def get_tools(self):
        raise ConnectionError("mcp server down")


class _HealthyToolset:
    async def get_tools(self):
        return []


def _agent_with_tools(tools):
    agent = MagicMock()
    agent.name = "github_agent"
    agent.tools = tools
    return agent


def test_check_agent_health_returns_false_when_toolset_probe_fails():
    assert check_agent_health(_agent_with_tools([_FailingToolset()])) is False


def test_check_agent_health_returns_true_when_toolset_probe_succeeds():
    assert check_agent_health(_agent_with_tools([_HealthyToolset()])) is True


def test_check_agent_health_returns_true_for_plain_function_tools():
    assert check_agent_health(_agent_with_tools([lambda query: []])) is True


def test_create_app_wires_history_enabled_flag_when_disabled_in_config(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(
        CONFIG_TOML + "\n[agent_team.history]\nenabled = false\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-test-token")
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)

    with patch("agent_team.main.build_agent") as mock_build_agent, \
         patch("agent_team.main.build_router_agent"), \
         patch("agent_team.main.build_summarizer_agent"), \
         patch("agent_team.main.AgentTeamAgent") as mock_team_agent_cls, \
         patch("agent_team.main.Runner"), \
         patch("agent_team.main.to_a2a") as mock_to_a2a:
        mock_build_agent.return_value = MagicMock(description="Searches GitHub.")
        mock_to_a2a.return_value = "asgi-app"

        create_app()

    _, team_kwargs = mock_team_agent_cls.call_args
    assert team_kwargs["history_enabled"] is False
