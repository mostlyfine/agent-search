from unittest.mock import MagicMock, patch

from shared.config import AgentConfig
from agents.github.agent import GITHUB_MCP_URL, build_github_agent


def test_build_github_agent_configures_mcp_toolset_with_token():
    config = AgentConfig(mode="in_process", token_env="GITHUB_TOKEN")

    with patch("agents.github.agent.McpToolset") as mock_toolset_cls, \
         patch("agents.github.agent.StreamableHTTPConnectionParams") as mock_params_cls:
        mock_params = MagicMock()
        mock_params_cls.return_value = mock_params

        agent = build_github_agent(config, token="secret-token")

    mock_params_cls.assert_called_once_with(
        url=GITHUB_MCP_URL,
        headers={"Authorization": "Bearer secret-token"},
    )
    mock_toolset_cls.assert_called_once_with(connection_params=mock_params)
    assert agent.name == "github_agent"
    assert agent.model == "gemini-flash-latest"


def test_build_github_agent_uses_custom_model(tmp_path):
    config = AgentConfig(mode="in_process", token_env="GITHUB_TOKEN")

    with patch("agents.github.agent.McpToolset"), patch(
        "agents.github.agent.StreamableHTTPConnectionParams"
    ):
        agent = build_github_agent(config, token="secret-token", model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"


def test_build_github_agent_uses_custom_instruction(tmp_path):
    instruction_file = tmp_path / "github.md"
    instruction_file.write_text("Custom GitHub instruction.", encoding="utf-8")
    config = AgentConfig(
        mode="in_process", token_env="GITHUB_TOKEN", instruction_path=str(instruction_file)
    )

    with patch("agents.github.agent.McpToolset"), patch(
        "agents.github.agent.StreamableHTTPConnectionParams"
    ):
        agent = build_github_agent(config, token="secret-token")

    assert agent.instruction == "Custom GitHub instruction."
