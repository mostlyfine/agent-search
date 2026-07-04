import os
from unittest.mock import MagicMock, patch

from agent_team.main import create_app

CONFIG_TOML = """
[llm]
model = "gemini-2.0-pro"
use_vertex_ai = false

[agent_team]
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
    mock_to_a2a.assert_called_once_with(mock_team_agent_cls.return_value, port=8000)
    assert app == "asgi-app"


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
         patch("agent_team.main.build_router_agent") as mock_build_router, \
         patch("agent_team.main.build_summarizer_agent") as mock_build_summarizer, \
         patch("agent_team.main.AgentTeamAgent") as mock_team_agent_cls, \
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


def test_build_session_service_defaults_to_in_memory(tmp_path):
    from shared.config import load_config

    config_file = tmp_path / "config.toml"
    config_file.write_text(CONFIG_TOML, encoding="utf-8")
    config = load_config(config_file, env={})

    from agent_team.main import _build_session_service
    from google.adk.sessions import InMemorySessionService

    assert isinstance(_build_session_service(config), InMemorySessionService)


DATABASE_BACKEND_CONFIG_TOML = """
[session]
backend = "database"
db_url_env = "SESSION_DB_URL"

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
"""


def test_build_session_service_uses_database_backend_when_configured(monkeypatch, tmp_path):
    from shared.config import load_config

    config_file = tmp_path / "config.toml"
    config_file.write_text(DATABASE_BACKEND_CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("SESSION_DB_URL", "sqlite:///test.db")
    config = load_config(config_file, env={})

    from agent_team.main import _build_session_service

    with patch("agent_team.main.DatabaseSessionService") as mock_db_service_cls:
        mock_db_service_cls.return_value = "db-session-service"
        result = _build_session_service(config)

    mock_db_service_cls.assert_called_once_with(db_url="sqlite:///test.db")
    assert result == "db-session-service"
