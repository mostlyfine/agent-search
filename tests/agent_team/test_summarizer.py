from agent_team.summarizer import build_summarizer_agent


def test_build_summarizer_agent_has_expected_name_and_no_tools():
    agent = build_summarizer_agent()

    assert agent.name == "summarizer_agent"
    assert agent.model == "gemini-flash-latest"
    assert list(agent.tools) == []
    assert "summary" in agent.instruction.lower()


def test_build_summarizer_agent_uses_custom_model():
    agent = build_summarizer_agent(model="gemini-2.0-pro")

    assert agent.model == "gemini-2.0-pro"
