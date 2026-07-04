import asyncio
import threading

import pytest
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


@pytest.fixture
def background_loop():
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield loop
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=5)
    loop.close()


def test_handle_app_mention_replies_in_thread_with_formatted_blocks(background_loop):
    fake_app = FakeApp()
    client = MagicMock()
    client.query = AsyncMock(
        return_value=AgentTeamResponse(summary="done", results=[], errors=[])
    )
    register_handlers(fake_app, client, background_loop)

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


def test_handle_app_mention_uses_existing_thread_ts_when_present(background_loop):
    fake_app = FakeApp()
    client = MagicMock()
    client.query = AsyncMock(
        return_value=AgentTeamResponse(summary="done", results=[], errors=[])
    )
    register_handlers(fake_app, client, background_loop)

    say_calls = []

    def fake_say(**kwargs):
        say_calls.append(kwargs)

    fake_app.handlers["app_mention"](
        event={"channel": "C1", "ts": "100.2", "thread_ts": "100.1", "text": "follow up"},
        say=fake_say,
    )

    client.query.assert_called_once_with(session_id="C1:100.1", user_id="C1", text="follow up")
    assert say_calls[0]["thread_ts"] == "100.1"


def test_handle_app_mention_replies_with_error_message_when_query_raises(background_loop):
    fake_app = FakeApp()
    client = MagicMock()
    client.query = AsyncMock(side_effect=RuntimeError("agent team down"))
    register_handlers(fake_app, client, background_loop)

    say_calls = []

    def fake_say(**kwargs):
        say_calls.append(kwargs)

    fake_app.handlers["app_mention"](
        event={"channel": "C1", "ts": "100.1", "text": "search foo"},
        say=fake_say,
    )

    assert say_calls[0]["thread_ts"] == "100.1"
    assert "エラー" in say_calls[0]["text"]
    assert "agent team down" in say_calls[0]["text"]
