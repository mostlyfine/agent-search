import json

from google.adk.agents import Agent

from shared.parsing import ResponseParseError, extract_json_block

ROUTER_INSTRUCTION_TEMPLATE = """You are a routing assistant for a multi-agent search system.
Available search agents:
{agent_descriptions}

Given the user's message, decide which agent name(s) should be queried.
Respond ONLY with a fenced ```json code block containing a JSON array of agent name strings,
chosen from the available agent names above. Include every agent that is relevant; you may
include more than one. If no agent is relevant to the message, respond with an empty JSON
array [].
"""


def build_router_agent(agent_descriptions: dict[str, str], model: str = "gemini-flash-latest") -> Agent:
    descriptions_text = "\n".join(
        f"- {name}: {description}" for name, description in agent_descriptions.items()
    )
    instruction = ROUTER_INSTRUCTION_TEMPLATE.format(agent_descriptions=descriptions_text)
    return Agent(
        model=model,
        name="router_agent",
        description="Decides which search agents to query for a given user message.",
        instruction=instruction,
    )


def parse_router_decision(text: str, known_agent_names: list[str]) -> list[str]:
    raw = extract_json_block(text)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ResponseParseError(f"invalid JSON: {exc}") from exc
    if not isinstance(data, list) or not all(isinstance(item, str) for item in data):
        raise ResponseParseError("expected a JSON array of strings")

    selected = [name for name in data if name in known_agent_names]
    if not selected and data:
        # A non-empty selection with no known names is a hallucinated response;
        # an empty array is a deliberate "no agent is relevant" decision.
        raise ResponseParseError("no known agent names selected")
    return selected
