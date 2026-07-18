from pathlib import Path

from shared.config import load_config

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "config.toml"


def test_default_config_file_loads_and_declares_both_agents():
    config = load_config(CONFIG_PATH, env={})

    assert set(config.agents.keys()) == {"github", "slack"}
    assert config.agents["github"].mode == "in_process"
    assert config.agents["slack"].mode == "in_process"
    assert "slack_bot" in config.interfaces


def test_default_config_history_enabled_by_default():
    config = load_config(CONFIG_PATH, env={})

    assert config.agent_team.history.enabled is True
