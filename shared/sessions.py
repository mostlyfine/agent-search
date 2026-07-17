import os

from google.adk.sessions import BaseSessionService, DatabaseSessionService, InMemorySessionService

from shared.config import SessionConfig


def build_session_service(config: SessionConfig) -> BaseSessionService:
    if config.backend == "database":
        if not config.db_url_env:
            raise ValueError(
                "session.db_url_env must be set when session.backend='database'"
            )
        return DatabaseSessionService(db_url=os.environ[config.db_url_env])
    return InMemorySessionService()
