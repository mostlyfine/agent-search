from google.adk.agents import Agent
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams

from shared.config import AgentConfig
from shared.instructions import load_instruction

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"

DEFAULT_INSTRUCTION = """You are a GitHub search specialist agent.
Use your tools to search GitHub code, issues, and pull requests relevant to the user's query.
Respond with a short natural-language explanation, then end your response with a fenced ```json
code block containing a JSON array of objects with the keys "title", "url", and "snippet".
If you find nothing relevant, output an empty JSON array.
"""


def build_github_agent(config: AgentConfig, token: str, model: str = "gemini-flash-latest") -> Agent:
    instruction = load_instruction(DEFAULT_INSTRUCTION, config.instruction_path)
    toolset = McpToolset(
        connection_params=StreamableHTTPConnectionParams(
            url=GITHUB_MCP_URL,
            headers={"Authorization": f"Bearer {token}"},
        ),
    )
    return Agent(
        model=model,
        name="github_agent",
        description="Searches GitHub code, issues, and pull requests.",
        instruction=instruction,
        tools=[toolset],
    )
