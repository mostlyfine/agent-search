from shared.schemas import AgentTeamResponse


def format_block_kit(response: AgentTeamResponse) -> list[dict]:
    blocks: list[dict] = []

    if response.summary:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": response.summary}})

    if response.results:
        blocks.append({"type": "divider"})
        for result in response.results:
            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": f"*<{result.url}|{result.title}>* ({result.source})\n{result.snippet}",
                    },
                }
            )

    if response.errors:
        blocks.append(
            {
                "type": "context",
                "elements": [
                    {"type": "mrkdwn", "text": f":warning: {error}"} for error in response.errors
                ],
            }
        )

    return blocks
