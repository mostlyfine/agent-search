from __future__ import annotations

import asyncio

from interfaces.slack_bot.client import AgentTeamClient
from interfaces.slack_bot.formatting import format_block_kit


def register_handlers(app, client: AgentTeamClient) -> None:
    @app.event("app_mention")
    def handle_app_mention(event: dict, say) -> None:
        channel = event["channel"]
        thread_ts = event.get("thread_ts", event["ts"])
        text = event.get("text", "")
        session_id = f"{channel}:{thread_ts}"

        response = asyncio.run(client.query(session_id=session_id, user_id=channel, text=text))
        say(blocks=format_block_kit(response), thread_ts=thread_ts, text=response.summary)
