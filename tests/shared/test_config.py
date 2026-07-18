import pytest

from shared.config import load_config

BASE_TOML = """
[llm]
model = "gemini-flash-latest"
use_vertex_ai = false

[session]
backend = "in_memory"

[agent_team]
host = "0.0.0.0"
port = 8000

[interfaces.slack_bot]
mode = "socket"
token_env = "SLACK_BOT_TOKEN"
agent_team_endpoint = "http://localhost:8000"

[agents.github]
mode = "in_process"
token_env = "GITHUB_TOKEN"
instruction_path = "instructions/github.md"

[agents.slack]
mode = "a2a"
host = "0.0.0.0"
port = 8001
endpoint = "http://slack-agent:8001"
token_env = "SLACK_USER_TOKEN"
"""


def test_load_config_parses_toml_sections(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(config_file, env={})

    assert config.llm.model == "gemini-flash-latest"
    assert config.session.backend == "in_memory"
    assert config.agent_team.port == 8000
    assert config.interfaces["slack_bot"].mode == "socket"
    assert config.agents["github"].mode == "in_process"
    assert config.agents["slack"].endpoint == "http://slack-agent:8001"


def test_env_override_replaces_scalar_value(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={"config__session__backend": "database"},
    )

    assert config.session.backend == "database"


def test_env_override_replaces_nested_agent_value(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={"config__agents__slack__endpoint": "http://localhost:8001"},
    )

    assert config.agents["slack"].endpoint == "http://localhost:8001"


def test_env_override_coerces_int_and_bool(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={
            "config__agent_team__port": "9000",
            "config__llm__use_vertex_ai": "true",
        },
    )

    assert config.agent_team.port == 9000
    assert config.llm.use_vertex_ai is True


def test_env_override_raises_clear_error_on_scalar_path_collision(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    with pytest.raises(ValueError):
        load_config(
            config_file,
            env={"config__llm__model__extra": "1"},
        )


def test_agent_team_history_defaults_to_enabled(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(config_file, env={})

    assert config.agent_team.history.enabled is True


def test_agent_team_history_can_be_disabled_via_toml(tmp_path):
    toml_with_history_disabled = BASE_TOML + "\n[agent_team.history]\nenabled = false\n"
    config_file = tmp_path / "config.toml"
    config_file.write_text(toml_with_history_disabled, encoding="utf-8")

    config = load_config(config_file, env={})

    assert config.agent_team.history.enabled is False


def test_agent_team_history_can_be_disabled_via_env_override(tmp_path):
    config_file = tmp_path / "config.toml"
    config_file.write_text(BASE_TOML, encoding="utf-8")

    config = load_config(
        config_file,
        env={"config__agent_team__history__enabled": "false"},
    )

    assert config.agent_team.history.enabled is False
