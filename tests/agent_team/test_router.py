import pytest

from agent_team.router import build_router_agent, parse_router_decision
from shared.parsing import ResponseParseError


def test_build_router_agent_includes_agent_descriptions_in_instruction():
    agent = build_router_agent({"github": "Searches GitHub.", "slack": "Searches Slack."})

    assert agent.name == "router_agent"
    assert agent.model == "gemini-flash-latest"
    assert "github: Searches GitHub." in agent.instruction
    assert "slack: Searches Slack." in agent.instruction


def test_build_router_agent_uses_custom_model():
    agent = build_router_agent({"github": "Searches GitHub."}, model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"


def test_parse_router_decision_returns_known_names():
    text = '```json\n["github", "slack"]\n```'
    assert parse_router_decision(text, ["github", "slack"]) == ["github", "slack"]


def test_parse_router_decision_filters_unknown_names():
    text = '```json\n["github", "unknown-agent"]\n```'
    assert parse_router_decision(text, ["github", "slack"]) == ["github"]


def test_parse_router_decision_raises_when_no_known_names_selected():
    text = '```json\n["unknown-agent"]\n```'
    with pytest.raises(ResponseParseError):
        parse_router_decision(text, ["github", "slack"])


def test_parse_router_decision_raises_on_invalid_json():
    with pytest.raises(ResponseParseError):
        parse_router_decision("not json", ["github", "slack"])


def test_parse_router_decision_treats_empty_array_as_deliberate_none():
    text = "```json\n[]\n```"
    assert parse_router_decision(text, ["github", "slack"]) == []
