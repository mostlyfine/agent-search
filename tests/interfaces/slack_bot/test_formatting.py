from interfaces.slack_bot.formatting import format_block_kit
from shared.schemas import AgentTeamResponse, SearchResult


def test_format_block_kit_includes_summary_section():
    response = AgentTeamResponse(summary="Found 1 result.", results=[], errors=[])

    blocks = format_block_kit(response)

    assert blocks[0] == {
        "type": "section",
        "text": {"type": "mrkdwn", "text": "Found 1 result."},
    }


def test_format_block_kit_includes_result_sections():
    response = AgentTeamResponse(
        summary="s",
        results=[SearchResult(source="github", title="Issue #1", url="http://gh/1", snippet="bug")],
        errors=[],
    )

    blocks = format_block_kit(response)

    assert {"type": "divider"} in blocks
    result_block = next(b for b in blocks if b.get("text", {}).get("text", "").startswith("*<"))
    assert "http://gh/1" in result_block["text"]["text"]
    assert "Issue #1" in result_block["text"]["text"]
    assert "(github)" in result_block["text"]["text"]


def test_format_block_kit_includes_error_context_block():
    response = AgentTeamResponse(summary="s", results=[], errors=["slack: timeout after 20.0s"])

    blocks = format_block_kit(response)

    context_block = next(b for b in blocks if b["type"] == "context")
    assert context_block["elements"][0]["text"] == ":warning: slack: timeout after 20.0s"


def test_format_block_kit_omits_summary_section_when_summary_empty():
    response = AgentTeamResponse(summary="", results=[], errors=["summarizer: timeout after 20.0s"])

    blocks = format_block_kit(response)

    assert all(b["type"] != "section" for b in blocks)
    assert blocks[0]["type"] == "context"
