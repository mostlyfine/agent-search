from pydantic import BaseModel


class SearchResult(BaseModel):
    # source は各agentのLLM出力には含めず、agent_teamが集約後に埋める
    source: str = ""
    title: str
    url: str
    snippet: str


class AgentTeamResponse(BaseModel):
    summary: str
    results: list[SearchResult]
    errors: list[str]
