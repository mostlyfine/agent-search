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
    if config.backend == "gcs":
        if not config.gcs_bucket_env:
            raise ValueError(
                "session.gcs_bucket_env must be set when session.backend='gcs'"
            )
        from shared.gcs_session_service import GcsSessionService

        return GcsSessionService(
            bucket_name=os.environ[config.gcs_bucket_env], prefix=config.gcs_prefix
        )
    if config.backend == "in_memory":
        return InMemorySessionService()
    raise ValueError(f"unknown session backend: {config.backend}")
