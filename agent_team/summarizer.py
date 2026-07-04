from google.adk.agents import Agent

SUMMARIZER_INSTRUCTION = """You are a summarization assistant.
You will be given a user's original question and a JSON array of search results gathered from
multiple search agents. Write a concise natural-language summary (2-4 sentences) of the findings,
referencing the sources by name. Do not invent information that is not present in the results.
If the results array is empty, say that nothing relevant was found.
"""


def build_summarizer_agent(model: str = "gemini-flash-latest") -> Agent:
    return Agent(
        model=model,
        name="summarizer_agent",
        description="Summarizes aggregated search results into a short natural-language answer.",
        instruction=SUMMARIZER_INSTRUCTION,
    )
