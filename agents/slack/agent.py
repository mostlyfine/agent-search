from google.adk.agents import Agent
from slack_sdk import WebClient

from shared.config import AgentConfig
from shared.instructions import load_instruction
from agents.slack.tools import make_search_slack_messages

DEFAULT_INSTRUCTION = """You are a Slack search specialist agent.
Use your search_slack_messages tool to find Slack messages relevant to the user's query.
Respond with a short natural-language explanation, then end your response with a fenced ```json
code block containing a JSON array of objects with the keys "title", "url", and "snippet".
If you find nothing relevant, output an empty JSON array.
"""


def build_slack_agent(config: AgentConfig, token: str, model: str = "gemini-flash-latest") -> Agent:
    instruction = load_instruction(DEFAULT_INSTRUCTION, config.instruction_path)
    client = WebClient(token=token)
    return Agent(
        model=model,
        name="slack_agent",
        description="Searches Slack messages.",
        instruction=instruction,
        tools=[make_search_slack_messages(client)],
    )
