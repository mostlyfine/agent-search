"""GCS-backed ADK session service.

Storage layout (one JSON blob per unit, all under an optional prefix):
- ``{prefix}/{app_name}/{user_id}/sessions/{session_id}.json`` — the session
  (session-scoped state only, plus serialized events and last_update_time).
- ``{prefix}/{app_name}/app_state.json`` — app-scoped state (unprefixed keys).
- ``{prefix}/{app_name}/{user_id}/user_state.json`` — user-scoped state.

Concurrency: same-process concurrent ``append_event`` calls to one session are
serialized with an asyncio lock; cross-process conflicts are detected via GCS
generation preconditions and fail loudly (no retry) for the session blob, with
a small bounded retry for the more contended shared app/user state blobs.
Unlike DatabaseSessionService there is no stale-Session-object detection: an
event computed against outdated history can still be appended if no write
races inside append_event itself.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any, Callable, Optional

from google.adk.errors.already_exists_error import AlreadyExistsError
from google.adk.events import Event
from google.adk.sessions import Session, State
from google.adk.sessions.base_session_service import (
    BaseSessionService,
    GetSessionConfig,
    ListSessionsResponse,
)
from google.api_core.exceptions import NotFound, PreconditionFailed
from google.cloud import storage

logger = logging.getLogger(__name__)

SHARED_STATE_MAX_ATTEMPTS = 3


def _split_state(state: dict[str, Any]) -> tuple[dict, dict, dict]:
    """Split a flat state dict into (app, user, session) scoped dicts.

    Prefixes are stripped; ``temp:`` keys are dropped entirely.
    """
    app_state: dict[str, Any] = {}
    user_state: dict[str, Any] = {}
    session_state: dict[str, Any] = {}
    for key, value in state.items():
        if key.startswith(State.APP_PREFIX):
            app_state[key[len(State.APP_PREFIX):]] = value
        elif key.startswith(State.USER_PREFIX):
            user_state[key[len(State.USER_PREFIX):]] = value
        elif not key.startswith(State.TEMP_PREFIX):
            session_state[key] = value
    return app_state, user_state, session_state


def _merge_state(session_state: dict, app_state: dict, user_state: dict) -> dict:
    merged = dict(session_state)
    merged.update({f"{State.APP_PREFIX}{k}": v for k, v in app_state.items()})
    merged.update({f"{State.USER_PREFIX}{k}": v for k, v in user_state.items()})
    return merged


def _session_from_data(
    data: dict, app_state: dict, user_state: dict, events: list[Event]
) -> Session:
    return Session(
        id=data["id"],
        app_name=data["app_name"],
        user_id=data["user_id"],
        state=_merge_state(data["state"], app_state, user_state),
        events=events,
        last_update_time=data["last_update_time"],
    )


class GcsSessionService(BaseSessionService):
    def __init__(
        self,
        bucket_name: str,
        prefix: str = "",
        client: storage.Client | None = None,
    ):
        self._client = client or storage.Client()
        self._bucket = self._client.bucket(bucket_name)
        self._prefix = prefix.strip("/")
        # (app_name, user_id, session_id) -> [lock, refcount]
        self._session_locks: dict[tuple[str, str, str], list] = {}

    # --- blob path helpers -------------------------------------------------

    def _path(self, *parts: str) -> str:
        return "/".join(p for p in (self._prefix, *parts) if p)

    def _session_path(self, app_name: str, user_id: str, session_id: str) -> str:
        return self._path(app_name, user_id, "sessions", f"{session_id}.json")

    def _app_state_path(self, app_name: str) -> str:
        return self._path(app_name, "app_state.json")

    def _user_state_path(self, app_name: str, user_id: str) -> str:
        return self._path(app_name, user_id, "user_state.json")

    # --- low-level sync GCS I/O (run via asyncio.to_thread) ----------------

    def _read_json(self, path: str) -> tuple[dict | None, int | None]:
        """Return (data, generation), or (None, None) if the blob is absent."""
        blob = self._bucket.get_blob(path)
        if blob is None:
            return None, None
        return json.loads(blob.download_as_bytes()), blob.generation

    def _write_json(self, path: str, data: dict, if_generation_match: int) -> None:
        self._bucket.blob(path).upload_from_string(
            json.dumps(data, ensure_ascii=False),
            content_type="application/json",
            if_generation_match=if_generation_match,
        )

    def _read_modify_write(
        self, path: str, mutate: Callable[[dict], dict | None], *, max_attempts: int
    ) -> dict | None:
        """Generation-checked read-modify-write. Returns the written data.

        ``mutate`` receives the current data (``{}`` if the blob is absent) and
        returns the new data, or ``None`` to abort (nothing is written and
        ``None`` is returned — used for "session blob was deleted mid-flight").
        """
        for _ in range(max_attempts):
            data, generation = self._read_json(path)
            new_data = mutate({} if data is None else dict(data))
            if new_data is None:
                return None
            try:
                self._write_json(path, new_data, if_generation_match=generation or 0)
                return new_data
            except PreconditionFailed:
                continue
        raise ValueError(
            f"concurrent write conflict on gs://{self._bucket.name}/{path}"
        )

    def _load_or_merge_scope(self, path: str, delta: dict) -> dict:
        """Return the scope blob's final contents, merging ``delta`` in first
        if it is non-empty (the merged result doubles as the read)."""
        if delta:
            return self._read_modify_write(
                path,
                lambda data: {**data, **delta},
                max_attempts=SHARED_STATE_MAX_ATTEMPTS,
            )
        data, _ = self._read_json(path)
        return data or {}

    # --- BaseSessionService implementation ---------------------------------

    async def create_session(
        self,
        *,
        app_name: str,
        user_id: str,
        state: Optional[dict[str, Any]] = None,
        session_id: Optional[str] = None,
    ) -> Session:
        session_id = session_id or uuid.uuid4().hex
        app_delta, user_delta, session_state = _split_state(state or {})
        session_data = {
            "id": session_id,
            "app_name": app_name,
            "user_id": user_id,
            "state": session_state,
            "events": [],
            "last_update_time": time.time(),
        }

        def _write_session() -> None:
            try:
                self._write_json(
                    self._session_path(app_name, user_id, session_id),
                    session_data,
                    if_generation_match=0,
                )
            except PreconditionFailed as exc:
                raise AlreadyExistsError(
                    f"session {session_id} already exists for {app_name}/{user_id}"
                ) from exc

        # The session blob write must succeed before scope deltas are merged;
        # the two scope loads are independent of each other and run in parallel.
        await asyncio.to_thread(_write_session)
        app_state, user_state = await asyncio.gather(
            asyncio.to_thread(
                self._load_or_merge_scope, self._app_state_path(app_name), app_delta
            ),
            asyncio.to_thread(
                self._load_or_merge_scope,
                self._user_state_path(app_name, user_id),
                user_delta,
            ),
        )
        return _session_from_data(session_data, app_state, user_state, [])

    async def get_session(
        self,
        *,
        app_name: str,
        user_id: str,
        session_id: str,
        config: Optional[GetSessionConfig] = None,
    ) -> Optional[Session]:
        (data, _), (app_state, _), (user_state, _) = await asyncio.gather(
            asyncio.to_thread(
                self._read_json, self._session_path(app_name, user_id, session_id)
            ),
            asyncio.to_thread(self._read_json, self._app_state_path(app_name)),
            asyncio.to_thread(self._read_json, self._user_state_path(app_name, user_id)),
        )
        if data is None:
            return None

        events = [Event.model_validate(e) for e in data["events"]]
        if config is not None:
            if config.num_recent_events is not None:
                events = events[-config.num_recent_events:] if config.num_recent_events else []
            elif config.after_timestamp is not None:
                events = [e for e in events if e.timestamp >= config.after_timestamp]

        return _session_from_data(data, app_state or {}, user_state or {}, events)

    async def list_sessions(
        self, *, app_name: str, user_id: Optional[str] = None
    ) -> ListSessionsResponse:
        def _list() -> list[Session]:
            if user_id is not None:
                listing_prefix = self._path(app_name, user_id, "sessions") + "/"
            else:
                listing_prefix = self._path(app_name) + "/"
            app_state, _ = self._read_json(self._app_state_path(app_name))
            user_states: dict[str, dict] = {}
            sessions: list[Session] = []
            for blob in self._client.list_blobs(self._bucket, prefix=listing_prefix):
                if "/sessions/" not in blob.name or not blob.name.endswith(".json"):
                    continue
                data = json.loads(blob.download_as_bytes())
                session_user = data["user_id"]
                if session_user not in user_states:
                    state, _ = self._read_json(
                        self._user_state_path(app_name, session_user)
                    )
                    user_states[session_user] = state or {}
                sessions.append(
                    _session_from_data(
                        data, app_state or {}, user_states[session_user], []
                    )
                )
            return sessions

        return ListSessionsResponse(sessions=await asyncio.to_thread(_list))

    async def delete_session(
        self, *, app_name: str, user_id: str, session_id: str
    ) -> None:
        def _delete():
            try:
                self._bucket.blob(
                    self._session_path(app_name, user_id, session_id)
                ).delete()
            except NotFound:
                pass

        await asyncio.to_thread(_delete)

    async def get_user_state(self, *, app_name: str, user_id: str) -> dict[str, Any]:
        data, _ = await asyncio.to_thread(
            self._read_json, self._user_state_path(app_name, user_id)
        )
        return data or {}

    async def append_event(self, session: Session, event: Event) -> Event:
        if event.partial:
            return event
        self._apply_temp_state(session, event)
        event = self._trim_temp_delta_state(event)

        lock = self._acquire_lock_slot(session)
        try:
            async with lock:
                persisted = await asyncio.to_thread(self._persist_event, session, event)
        finally:
            self._release_lock_slot(session)

        if not persisted:
            logger.warning(
                "session %s/%s/%s not found in GCS, skipping append_event",
                session.app_name, session.user_id, session.id,
            )
            return event

        # Delegate the in-memory Session bookkeeping (state update + event
        # append) to the base class, like the ADK reference implementations.
        await super().append_event(session=session, event=event)
        session.last_update_time = event.timestamp
        return event

    # --- append_event internals --------------------------------------------

    def _persist_event(self, session: Session, event: Event) -> bool:
        """Persist an event and its state deltas. Returns False if the session
        blob no longer exists."""
        delta = dict(event.actions.state_delta) if event.actions else {}
        app_delta, user_delta, session_delta = _split_state(delta)
        event_data = event.model_dump(mode="json", exclude_none=True)

        def _mutate(data: dict) -> dict | None:
            if not data:
                return None
            data["state"] = {**data["state"], **session_delta}
            data["events"] = [*data["events"], event_data]
            data["last_update_time"] = event.timestamp
            return data

        written = self._read_modify_write(
            self._session_path(session.app_name, session.user_id, session.id),
            _mutate,
            max_attempts=1,
        )
        if written is None:
            return False
        if app_delta:
            self._load_or_merge_scope(self._app_state_path(session.app_name), app_delta)
        if user_delta:
            self._load_or_merge_scope(
                self._user_state_path(session.app_name, session.user_id), user_delta
            )
        return True

    def _acquire_lock_slot(self, session: Session) -> asyncio.Lock:
        key = (session.app_name, session.user_id, session.id)
        slot = self._session_locks.setdefault(key, [asyncio.Lock(), 0])
        slot[1] += 1
        return slot[0]

    def _release_lock_slot(self, session: Session) -> None:
        key = (session.app_name, session.user_id, session.id)
        slot = self._session_locks.get(key)
        if slot is None:
            return
        slot[1] -= 1
        if slot[1] <= 0:
            del self._session_locks[key]
