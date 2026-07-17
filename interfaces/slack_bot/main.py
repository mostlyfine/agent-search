import asyncio
import os
import threading

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from shared.config import load_config
from shared.sessions import build_session_service
from interfaces.slack_bot.app import register_handlers
from interfaces.slack_bot.client import AgentTeamClient


def main() -> None:
    config = load_config(os.environ.get("AGENT_SEARCH_CONFIG", "config/config.toml"))
    iface_config = config.interfaces["slack_bot"]
    bot_token = os.environ[iface_config.token_env]

    app = App(token=bot_token)
    client = AgentTeamClient(
        agent_team_endpoint=iface_config.agent_team_endpoint,
        session_service=build_session_service(config.session),
    )

    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    register_handlers(app, client, loop)

    if iface_config.mode == "socket":
        app_token = os.environ["SLACK_APP_TOKEN"]
        SocketModeHandler(app, app_token).start()
    else:
        app.start(port=int(os.environ.get("PORT", "3000")))


if __name__ == "__main__":
    main()
