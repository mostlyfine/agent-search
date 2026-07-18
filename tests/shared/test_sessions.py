from unittest.mock import patch

import pytest
from google.adk.sessions import InMemorySessionService

from shared.config import SessionConfig
from shared.sessions import build_session_service


def test_defaults_to_in_memory():
    service = build_session_service(SessionConfig(backend="in_memory"))
    assert isinstance(service, InMemorySessionService)


def test_database_backend_reads_url_from_named_env(monkeypatch):
    monkeypatch.setenv("SESSION_DB_URL", "sqlite:///test.db")
    config = SessionConfig(backend="database", db_url_env="SESSION_DB_URL")

    with patch("shared.sessions.DatabaseSessionService") as mock_db_cls:
        mock_db_cls.return_value = "db-service"
        service = build_session_service(config)

    mock_db_cls.assert_called_once_with(db_url="sqlite:///test.db")
    assert service == "db-service"


def test_database_backend_without_db_url_env_raises_clear_error():
    config = SessionConfig(backend="database", db_url_env=None)

    with pytest.raises(ValueError, match="db_url_env"):
        build_session_service(config)


def test_gcs_backend_reads_bucket_from_named_env(monkeypatch):
    monkeypatch.setenv("SESSION_GCS_BUCKET", "my-sessions-bucket")
    config = SessionConfig(
        backend="gcs", gcs_bucket_env="SESSION_GCS_BUCKET", gcs_prefix="custom-prefix"
    )

    with patch("shared.gcs_session_service.GcsSessionService") as mock_gcs_cls:
        mock_gcs_cls.return_value = "gcs-service"
        service = build_session_service(config)

    mock_gcs_cls.assert_called_once_with(
        bucket_name="my-sessions-bucket", prefix="custom-prefix"
    )
    assert service == "gcs-service"


def test_gcs_backend_without_bucket_env_raises_clear_error():
    config = SessionConfig(backend="gcs", gcs_bucket_env=None)

    with pytest.raises(ValueError, match="gcs_bucket_env"):
        build_session_service(config)


def test_unknown_backend_raises_instead_of_silently_falling_back():
    config = SessionConfig(backend="redis")

    with pytest.raises(ValueError, match="unknown session backend"):
        build_session_service(config)
