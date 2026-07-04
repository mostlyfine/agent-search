from shared.schemas import AgentTeamResponse, SearchResult


def test_search_result_defaults_source_to_empty_string():
    result = SearchResult(title="t", url="http://example.com", snippet="s")
    assert result.source == ""


def test_agent_team_response_round_trips_through_json():
    response = AgentTeamResponse(
        summary="done",
        results=[SearchResult(source="github", title="t", url="http://example.com", snippet="s")],
        errors=["slack: timeout"],
    )
    restored = AgentTeamResponse.model_validate_json(response.model_dump_json())
    assert restored == response
