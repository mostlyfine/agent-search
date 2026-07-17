from typing import Callable

from slack_sdk import WebClient


def make_search_slack_messages(client: WebClient) -> Callable[[str], list[dict]]:
    def search_slack_messages(query: str) -> list[dict]:
        """Search Slack messages matching the given query string.

        Args:
            query: The search keywords to look up in Slack messages.

        Returns:
            A list of dicts with keys "title" (channel name), "url" (permalink),
            and "snippet" (message text) for each matching message.
        """
        response = client.search_messages(query=query, count=10)
        matches = response.get("messages", {}).get("matches", [])
        return [
            {
                "title": (match.get("channel") or {}).get("name", "unknown-channel"),
                "url": match.get("permalink", ""),
                "snippet": match.get("text", ""),
            }
            for match in matches
        ]

    return search_slack_messages
