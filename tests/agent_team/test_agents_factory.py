from unittest.mock import patch

import pytest
from google.adk.agents.remote_a2a_agent import AGENT_CARD_WELL_KNOWN_PATH

from shared.config import AgentConfig
from agent_team.agents_factory import build_agent


def test_build_agent_in_process_delegates_to_github_builder():
    config = AgentConfig(mode="in_process", token_env="GITHUB_TOKEN")

    with patch("agents.github.agent.build_github_agent") as mock_builder:
        mock_builder.return_value = "github-agent-instance"

        result = build_agent("github", config, token="tok", model="gemini-2.0-pro")

    mock_builder.assert_called_once_with(config, token="tok", model="gemini-2.0-pro")
    assert result == "github-agent-instance"


def test_build_agent_in_process_rejects_unknown_agent_name_with_clear_error():
    config = AgentConfig(mode="in_process", token_env="SOME_TOKEN")

    with pytest.raises(ValueError, match="no in-process agent found for 'nonexistent'"):
        build_agent("nonexistent", config, token="tok")


def test_build_agent_a2a_builds_remote_agent():
    config = AgentConfig(
        mode="a2a", endpoint="http://slack-agent:8001", token_env="SLACK_USER_TOKEN"
    )

    with patch("agent_team.agents_factory.RemoteA2aAgent") as mock_remote_cls:
        mock_remote_cls.return_value = "remote-agent-instance"

        result = build_agent("slack", config, token="tok")

    mock_remote_cls.assert_called_once_with(
        name="slack_agent",
        description="Remote slack search agent.",
        agent_card=f"http://slack-agent:8001/a2a/slack_agent{AGENT_CARD_WELL_KNOWN_PATH}",
        use_legacy=False,
    )
    assert result == "remote-agent-instance"


def test_build_agent_a2a_requires_endpoint():
    config = AgentConfig(mode="a2a", endpoint=None, token_env="SLACK_USER_TOKEN")

    with pytest.raises(ValueError):
        build_agent("slack", config, token="tok")


def test_build_agent_rejects_unknown_mode():
    config = AgentConfig(mode="carrier-pigeon", token_env="SLACK_USER_TOKEN")

    with pytest.raises(ValueError):
        build_agent("slack", config, token="tok")
