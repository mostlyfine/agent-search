from unittest.mock import AsyncMock, MagicMock

from interfaces.slack_bot.app import register_handlers
from shared.schemas import AgentTeamResponse


class FakeApp:
    def __init__(self):
        self.handlers = {}

    def event(self, name):
        def _decorator(func):
            self.handlers[name] = func
            return func

        return _decorator


def test_handle_app_mention_replies_in_thread_with_formatted_blocks():
    fake_app = FakeApp()
    client = MagicMock()
    client.query = AsyncMock(
        return_value=AgentTeamResponse(summary="done", results=[], errors=[])
    )
    register_handlers(fake_app, client)

    say_calls = []

    def fake_say(**kwargs):
        say_calls.append(kwargs)

    fake_app.handlers["app_mention"](
        event={"channel": "C1", "ts": "100.1", "text": "search foo"},
        say=fake_say,
    )

    client.query.assert_called_once_with(session_id="C1:100.1", user_id="C1", text="search foo")
    assert say_calls[0]["thread_ts"] == "100.1"
    assert say_calls[0]["text"] == "done"
    assert say_calls[0]["blocks"][0]["text"]["text"] == "done"


def test_handle_app_mention_uses_existing_thread_ts_when_present():
    fake_app = FakeApp()
    client = MagicMock()
    client.query = AsyncMock(
        return_value=AgentTeamResponse(summary="done", results=[], errors=[])
    )
    register_handlers(fake_app, client)

    say_calls = []

    def fake_say(**kwargs):
        say_calls.append(kwargs)

    fake_app.handlers["app_mention"](
        event={"channel": "C1", "ts": "100.2", "thread_ts": "100.1", "text": "follow up"},
        say=fake_say,
    )

    client.query.assert_called_once_with(session_id="C1:100.1", user_id="C1", text="follow up")
    assert say_calls[0]["thread_ts"] == "100.1"
