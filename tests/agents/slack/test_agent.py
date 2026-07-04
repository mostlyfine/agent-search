from unittest.mock import patch

from shared.config import AgentConfig
from agents.slack.agent import build_slack_agent


def test_build_slack_agent_wires_tool_and_token():
    config = AgentConfig(mode="a2a", token_env="SLACK_USER_TOKEN")

    def fake_search_tool(query: str) -> list[dict]:
        return []

    with patch("agents.slack.agent.WebClient") as mock_client_cls, \
         patch("agents.slack.agent.make_search_slack_messages") as mock_make_tool:
        mock_make_tool.return_value = fake_search_tool

        agent = build_slack_agent(config, token="xoxp-secret")

    mock_client_cls.assert_called_once_with(token="xoxp-secret")
    mock_make_tool.assert_called_once_with(mock_client_cls.return_value)
    assert agent.name == "slack_agent"
    assert list(agent.tools) == [fake_search_tool]
    assert agent.model == "gemini-flash-latest"


def test_build_slack_agent_uses_custom_model():
    config = AgentConfig(mode="a2a", token_env="SLACK_USER_TOKEN")

    with patch("agents.slack.agent.WebClient"), patch(
        "agents.slack.agent.make_search_slack_messages"
    ):
        agent = build_slack_agent(config, token="xoxp-secret", model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"


def test_build_slack_agent_uses_custom_instruction(tmp_path):
    instruction_file = tmp_path / "slack.md"
    instruction_file.write_text("Custom Slack instruction.", encoding="utf-8")
    config = AgentConfig(
        mode="a2a", token_env="SLACK_USER_TOKEN", instruction_path=str(instruction_file)
    )

    with patch("agents.slack.agent.WebClient"), patch(
        "agents.slack.agent.make_search_slack_messages"
    ):
        agent = build_slack_agent(config, token="xoxp-secret")

    assert agent.instruction == "Custom Slack instruction."
