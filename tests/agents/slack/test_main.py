import os
from unittest.mock import MagicMock, patch

from agents.slack.main import create_app

CONFIG_TOML = """
[llm]
model = "gemini-2.0-pro"
use_vertex_ai = true

[agents.slack]
mode = "a2a"
host = "slack-agent"
port = 8001
token_env = "SLACK_USER_TOKEN"
"""


def test_create_app_builds_agent_and_exposes_it_via_a2a(monkeypatch, tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(CONFIG_TOML, encoding="utf-8")
    monkeypatch.setenv("AGENT_SEARCH_CONFIG", str(config_file))
    monkeypatch.setenv("SLACK_USER_TOKEN", "xoxp-test-token")
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)

    with patch("agents.slack.main.build_slack_agent") as mock_build_agent, \
         patch("agents.slack.main.to_a2a") as mock_to_a2a:
        mock_build_agent.return_value = MagicMock()
        mock_to_a2a.return_value = "asgi-app"

        app = create_app()

    _, kwargs = mock_build_agent.call_args
    assert kwargs["token"] == "xoxp-test-token"
    assert kwargs["model"] == "gemini-2.0-pro"
    assert os.environ["GOOGLE_GENAI_USE_VERTEXAI"] == "TRUE"
    mock_to_a2a.assert_called_once_with(
        mock_build_agent.return_value, host="slack-agent", port=8001
    )
    assert app == "asgi-app"
