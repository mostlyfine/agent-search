import asyncio
import json
import time
from unittest.mock import patch

import pytest
from google.adk.errors.already_exists_error import AlreadyExistsError
from google.adk.events import Event
from google.adk.events.event_actions import EventActions
from google.adk.sessions import Session
from google.adk.sessions.base_session_service import GetSessionConfig
from google.api_core.exceptions import NotFound, PreconditionFailed
from google.genai import types

from shared.gcs_session_service import GcsSessionService

APP = "agent_search"
USER = "U123"


class FakeGcs:
    """In-memory stand-in for a GCS bucket with generation-match semantics."""

    def __init__(self):
        self.store: dict[str, tuple[str, int]] = {}
        self.pre_upload_hook = None
        self.upload_counts: dict[str, int] = {}

    def upload(self, path, data, if_generation_match):
        self.upload_counts[path] = self.upload_counts.get(path, 0) + 1
        if self.pre_upload_hook:
            self.pre_upload_hook(path)
        current = self.store.get(path)
        if if_generation_match == 0 and current is not None:
            raise PreconditionFailed(f"{path} already exists")
        if if_generation_match != 0:
            if current is None or current[1] != if_generation_match:
                raise PreconditionFailed(f"{path} generation mismatch")
        next_gen = (current[1] + 1) if current else 1
        self.store[path] = (data, next_gen)

    def delete(self, path):
        if path not in self.store:
            raise NotFound(path)
        del self.store[path]


class FakeBlob:
    def __init__(self, fake: FakeGcs, name: str):
        self._fake = fake
        self.name = name

    @property
    def generation(self):
        entry = self._fake.store.get(self.name)
        return entry[1] if entry else None

    def download_as_bytes(self):
        return self._fake.store[self.name][0].encode("utf-8")

    def upload_from_string(self, data, content_type=None, if_generation_match=None):
        self._fake.upload(self.name, data, if_generation_match)

    def delete(self):
        self._fake.delete(self.name)


class FakeBucket:
    def __init__(self, fake: FakeGcs, name: str):
        self._fake = fake
        self.name = name

    def blob(self, path):
        return FakeBlob(self._fake, path)

    def get_blob(self, path):
        if path in self._fake.store:
            return FakeBlob(self._fake, path)
        return None


class FakeClient:
    def __init__(self, fake: FakeGcs):
        self._fake = fake

    def bucket(self, name):
        return FakeBucket(self._fake, name)

    def list_blobs(self, bucket, prefix=None):
        for path in sorted(self._fake.store):
            if path.startswith(prefix):
                yield FakeBlob(self._fake, path)


def make_service(prefix="sessions"):
    fake = FakeGcs()
    service = GcsSessionService(
        bucket_name="test-bucket", prefix=prefix, client=FakeClient(fake)
    )
    return service, fake


def stored_json(fake, path):
    return json.loads(fake.store[path][0])


def make_event(state_delta=None, text="hello"):
    return Event(
        author="user",
        content=types.Content(role="user", parts=[types.Part(text=text)]),
        actions=EventActions(state_delta=state_delta or {}),
    )


async def test_create_session_without_state_writes_empty_session_blob():
    service, fake = make_service()

    session = await service.create_session(app_name=APP, user_id=USER)

    path = f"sessions/{APP}/{USER}/sessions/{session.id}.json"
    data = stored_json(fake, path)
    assert data["state"] == {}
    assert data["events"] == []
    assert session.state == {}


async def test_create_session_splits_scoped_state_and_returns_merged_view():
    service, fake = make_service()

    session = await service.create_session(
        app_name=APP,
        user_id=USER,
        state={"foo": "bar", "app:x": 1, "user:y": 2},
    )

    session_data = stored_json(fake, f"sessions/{APP}/{USER}/sessions/{session.id}.json")
    assert session_data["state"] == {"foo": "bar"}
    assert stored_json(fake, f"sessions/{APP}/app_state.json") == {"x": 1}
    assert stored_json(fake, f"sessions/{APP}/{USER}/user_state.json") == {"y": 2}
    assert session.state == {"foo": "bar", "app:x": 1, "user:y": 2}


async def test_create_session_with_existing_id_raises_already_exists():
    service, _ = make_service()
    await service.create_session(app_name=APP, user_id=USER, session_id="dup")

    with pytest.raises(AlreadyExistsError):
        await service.create_session(app_name=APP, user_id=USER, session_id="dup")


async def test_get_session_returns_none_when_missing():
    service, _ = make_service()

    assert await service.get_session(app_name=APP, user_id=USER, session_id="nope") is None


async def test_get_session_merges_app_and_user_state():
    service, _ = make_service()
    created = await service.create_session(
        app_name=APP, user_id=USER, state={"s": 1, "app:a": 2, "user:u": 3}
    )

    session = await service.get_session(app_name=APP, user_id=USER, session_id=created.id)

    assert session.state == {"s": 1, "app:a": 2, "user:u": 3}


async def test_get_session_applies_event_filters():
    service, _ = make_service()
    created = await service.create_session(app_name=APP, user_id=USER)
    events = [make_event(text=f"e{i}") for i in range(3)]
    for i, event in enumerate(events):
        event.timestamp = 100.0 + i
        await service.append_event(created, event)

    recent = await service.get_session(
        app_name=APP, user_id=USER, session_id=created.id,
        config=GetSessionConfig(num_recent_events=2),
    )
    assert [e.content.parts[0].text for e in recent.events] == ["e1", "e2"]

    none_events = await service.get_session(
        app_name=APP, user_id=USER, session_id=created.id,
        config=GetSessionConfig(num_recent_events=0),
    )
    assert none_events.events == []

    after = await service.get_session(
        app_name=APP, user_id=USER, session_id=created.id,
        config=GetSessionConfig(after_timestamp=101.0),
    )
    assert [e.content.parts[0].text for e in after.events] == ["e1", "e2"]


async def test_list_sessions_scopes_by_user_and_returns_merged_state_without_events():
    service, _ = make_service()
    s1 = await service.create_session(app_name=APP, user_id=USER, state={"k": 1, "app:a": 9})
    await service.append_event(s1, make_event())
    await service.create_session(app_name=APP, user_id="other-user")

    mine = await service.list_sessions(app_name=APP, user_id=USER)
    assert [s.id for s in mine.sessions] == [s1.id]
    assert mine.sessions[0].events == []
    assert mine.sessions[0].state == {"k": 1, "app:a": 9}

    everyone = await service.list_sessions(app_name=APP)
    assert len(everyone.sessions) == 2


async def test_append_event_excludes_temp_state_from_persisted_event():
    service, fake = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)

    event = make_event(state_delta={"temp:scratch": "x", "kept": "y"})
    await service.append_event(session, event)

    data = stored_json(fake, f"sessions/{APP}/{USER}/sessions/{session.id}.json")
    persisted_delta = data["events"][0].get("actions", {}).get("stateDelta", {})
    assert "temp:scratch" not in persisted_delta
    assert session.state.get("temp:scratch") == "x"
    assert data["state"] == {"kept": "y"}


async def test_append_event_routes_scoped_deltas_and_updates_session():
    service, fake = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)

    event = make_event(state_delta={"s": 1, "app:a": 2, "user:u": 3})
    event.timestamp = 123.0
    await service.append_event(session, event)

    data = stored_json(fake, f"sessions/{APP}/{USER}/sessions/{session.id}.json")
    assert data["state"] == {"s": 1}
    assert data["last_update_time"] == 123.0
    assert stored_json(fake, f"sessions/{APP}/app_state.json") == {"a": 2}
    assert stored_json(fake, f"sessions/{APP}/{USER}/user_state.json") == {"u": 3}
    assert len(session.events) == 1
    assert session.last_update_time == 123.0


async def test_append_event_on_deleted_session_warns_and_returns_event():
    service, _ = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)
    await service.delete_session(app_name=APP, user_id=USER, session_id=session.id)

    event = make_event()
    result = await service.append_event(session, event)

    assert result is event
    assert session.events == []


async def test_append_event_conflict_on_session_blob_fails_without_retry():
    service, fake = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)
    path = f"sessions/{APP}/{USER}/sessions/{session.id}.json"
    fake.upload_counts.clear()

    def bump_generation(upload_path):
        if upload_path == path:
            data, gen = fake.store[path]
            fake.store[path] = (data, gen + 1)

    fake.pre_upload_hook = bump_generation
    with pytest.raises(ValueError):
        await service.append_event(session, make_event())
    assert fake.upload_counts[path] == 1


async def test_append_event_retries_shared_state_blob_conflicts():
    service, fake = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)
    app_path = f"sessions/{APP}/app_state.json"
    failures = {"remaining": 2}

    def bump_app_state(upload_path):
        if upload_path == app_path and failures["remaining"] > 0:
            failures["remaining"] -= 1
            current = fake.store.get(app_path)
            fake.store[app_path] = ("{}", (current[1] if current else 0) + 1)

    fake.pre_upload_hook = bump_app_state
    await service.append_event(session, make_event(state_delta={"app:a": 1}))
    assert fake.upload_counts[app_path] == 3


async def test_append_event_gives_up_after_max_shared_state_attempts():
    service, fake = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)
    app_path = f"sessions/{APP}/app_state.json"

    def always_bump(upload_path):
        if upload_path == app_path:
            current = fake.store.get(app_path)
            fake.store[app_path] = ("{}", (current[1] if current else 0) + 1)

    fake.pre_upload_hook = always_bump
    with pytest.raises(ValueError):
        await service.append_event(session, make_event(state_delta={"app:a": 1}))
    assert fake.upload_counts[app_path] == 3


async def test_append_event_serializes_concurrent_calls_to_same_session():
    service, _ = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)
    order = []

    def slow_persist(sess, event):
        order.append("start")
        time.sleep(0.05)
        order.append("end")
        return True

    with patch.object(service, "_persist_event", side_effect=slow_persist):
        await asyncio.gather(
            service.append_event(session, make_event()),
            service.append_event(session, make_event()),
        )

    assert order == ["start", "end", "start", "end"]


async def test_delete_session_is_idempotent():
    service, _ = make_service()
    session = await service.create_session(app_name=APP, user_id=USER)

    await service.delete_session(app_name=APP, user_id=USER, session_id=session.id)
    await service.delete_session(app_name=APP, user_id=USER, session_id=session.id)


async def test_get_user_state_returns_raw_dict_or_empty():
    service, _ = make_service()
    assert await service.get_user_state(app_name=APP, user_id=USER) == {}

    await service.create_session(app_name=APP, user_id=USER, state={"user:pref": "dark"})
    assert await service.get_user_state(app_name=APP, user_id=USER) == {"pref": "dark"}


async def test_event_round_trips_through_gcs_serialization():
    service, _ = make_service()
    created = await service.create_session(app_name=APP, user_id=USER)
    original = make_event(text="round trip 日本語")
    await service.append_event(created, original)

    reloaded = await service.get_session(app_name=APP, user_id=USER, session_id=created.id)

    event = reloaded.events[0]
    assert isinstance(event, Event)
    assert event.content.parts[0].text == "round trip 日本語"
    assert event.author == "user"
