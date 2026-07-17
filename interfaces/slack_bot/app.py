from __future__ import annotations

import asyncio

from interfaces.slack_bot.client import AgentTeamClient
from interfaces.slack_bot.formatting import format_block_kit

# The orchestration pipeline's internal worst case is three sequential
# 20s phases (router → agents → summarizer) = 60s; leave headroom for
# A2A/HTTP transport so a legitimately slow query is not cut off spuriously.
QUERY_TIMEOUT_SECONDS = 90


def register_handlers(app, client: AgentTeamClient, loop: asyncio.AbstractEventLoop) -> None:
    @app.event("app_mention")
    def handle_app_mention(event: dict, say) -> None:
        channel = event["channel"]
        thread_ts = event.get("thread_ts", event["ts"])
        text = event.get("text", "")
        session_id = f"{channel}:{thread_ts}"

        try:
            response = asyncio.run_coroutine_threadsafe(
                client.query(session_id=session_id, user_id=channel, text=text), loop
            ).result(timeout=QUERY_TIMEOUT_SECONDS)
        except Exception as exc:
            say(text=f"検索処理でエラーが発生しました: {exc}", thread_ts=thread_ts)
            return

        say(blocks=format_block_kit(response), thread_ts=thread_ts, text=response.summary)
