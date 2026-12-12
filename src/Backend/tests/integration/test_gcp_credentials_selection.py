"""Regression tests ensuring prd STT and Vertex AI skip the GCS signing key fallback."""

from __future__ import annotations

import typing
from types import SimpleNamespace

import google.cloud.speech_v2 as speech
import pytest
from api import dependencies, ports
from api.adapters import google
from api.adapters.google import speech_to_text_v2
from api.typings import Settings
from sqlalchemy.ext import asyncio as sqlalchemy_aio


@pytest.mark.parametrize("version", ["v1", "v2", "v2chirp"])
def test_get_speech_to_text_skips_storage_key_fallback_in_prd(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
    version: str,
) -> None:
    captured: list[str] = []

    def _fake_stt(*_args: typing.Any, **kwargs: typing.Any) -> str:
        captured.append(kwargs["creds_path"])
        return "stt"

    monkeypatch.setattr(google, "SpeechToText", _fake_stt)
    monkeypatch.setattr(google, "SpeechToTextV2", _fake_stt)
    monkeypatch.setattr(google, "SpeechToTextV2Chirp", _fake_stt)

    settings = Settings(
        {
            "env": "prd",
            "project_id": "test-project",
            "gcp_storage_credentials": "/secrets/api/gcs_sa_key",
        }
    )
    dependencies.get_speech_to_text(version, settings, mock_storage)
    assert captured == [""]


@pytest.mark.parametrize("version", ["v1", "v2", "v2chirp"])
def test_get_speech_to_text_honors_explicit_stt_creds_in_prd(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
    version: str,
) -> None:
    captured: list[str] = []

    def _fake_stt(*_args: typing.Any, **kwargs: typing.Any) -> str:
        captured.append(kwargs["creds_path"])
        return "stt"

    monkeypatch.setattr(google, "SpeechToText", _fake_stt)
    monkeypatch.setattr(google, "SpeechToTextV2", _fake_stt)
    monkeypatch.setattr(google, "SpeechToTextV2Chirp", _fake_stt)

    settings = Settings(
        {
            "env": "prd",
            "project_id": "test-project",
            "gcp_stt_credentials": "/secrets/api/stt_sa_key",
            "gcp_storage_credentials": "/secrets/api/gcs_sa_key",
        }
    )
    dependencies.get_speech_to_text(version, settings, mock_storage)
    assert captured == ["/secrets/api/stt_sa_key"]


@pytest.mark.parametrize("env", ["local", "dev"])
@pytest.mark.parametrize("version", ["v1", "v2", "v2chirp"])
def test_get_speech_to_text_falls_back_to_storage_key_outside_prd(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
    env: str,
    version: str,
) -> None:
    captured: list[str] = []

    def _fake_stt(*_args: typing.Any, **kwargs: typing.Any) -> str:
        captured.append(kwargs["creds_path"])
        return "stt"

    monkeypatch.setattr(google, "SpeechToText", _fake_stt)
    monkeypatch.setattr(google, "SpeechToTextV2", _fake_stt)
    monkeypatch.setattr(google, "SpeechToTextV2Chirp", _fake_stt)

    settings = Settings(
        {
            "env": env,
            "project_id": "test-project",
            "gcp_storage_credentials": "local-sa.json",
        }
    )
    dependencies.get_speech_to_text(version, settings, mock_storage)
    assert captured == ["local-sa.json"]


def test_provide_generative_ai_skips_storage_key_in_prd(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[str] = []

    def _fake_genai(*_args: typing.Any, **kwargs: typing.Any) -> str:
        captured.append(kwargs["creds_path"])
        return "genai"

    monkeypatch.setattr(google, "GenerativeAI", _fake_genai)

    module = dependencies.GoogleModule()
    module.provide_generative_ai(
        Settings(
            {
                "env": "prd",
                "project_id": "test-project",
                "gcp_storage_credentials": "/secrets/api/gcs_sa_key",
            }
        )
    )
    module.provide_generative_ai(
        Settings(
            {
                "env": "dev",
                "project_id": "test-project",
                "gcp_storage_credentials": "local-sa.json",
            }
        )
    )
    assert captured == ["", "local-sa.json"]


def test_speech_to_text_v2_uses_global_endpoint_and_caches_recognizers(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
) -> None:
    """SpeechToTextV2 must pair global recognizers with the default global endpoint
    and cache recognizer lookups across requests to avoid STT v2 400/429 storms."""
    async_client_kwargs: list[dict[str, typing.Any]] = []
    list_requests: list[str] = []

    class _FakeAsyncClient:
        def __init__(self, **kwargs: typing.Any) -> None:
            async_client_kwargs.append(kwargs)

    class _FakeSyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        def list_recognizers(self, *, request: typing.Any) -> list[typing.Any]:
            list_requests.append(request.parent)
            return [
                SimpleNamespace(
                    model="latest_long",
                    language_codes=["pt-BR"],
                    name="projects/test-project/locations/global/recognizers/long-1",
                ),
                SimpleNamespace(
                    model="latest_short",
                    language_codes=["pt-BR"],
                    name="projects/test-project/locations/global/recognizers/short-1",
                ),
            ]

    monkeypatch.setattr(speech, "SpeechAsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(speech, "SpeechClient", _FakeSyncClient)
    monkeypatch.setattr(speech_to_text_v2.SpeechToTextV2, "_RECOGNIZER_CACHE", {})

    first = google.SpeechToTextV2(
        project_id="test-project", creds_path="", storage=mock_storage
    )
    second = google.SpeechToTextV2(
        project_id="test-project", creds_path="", storage=mock_storage
    )

    assert first.region == "global"
    assert first.recognizer_name == {
        "latest_long": "projects/test-project/locations/global/recognizers/long-1",
        "latest_short": "projects/test-project/locations/global/recognizers/short-1",
    }
    assert second.recognizer_name == first.recognizer_name
    assert all("client_options" not in kwargs for kwargs in async_client_kwargs)
    assert list_requests == ["projects/test-project/locations/global"]


def test_speech_to_text_v2_chirp_uses_regional_endpoint_and_caches_recognizer(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
) -> None:
    """SpeechToTextV2Chirp defaults to us multi-region endpoint and chirp_3 cache."""
    async_endpoints: list[str] = []
    sync_endpoints: list[str] = []
    list_requests: list[str] = []

    class _FakeAsyncClient:
        def __init__(self, **kwargs: typing.Any) -> None:
            async_endpoints.append(kwargs["client_options"].api_endpoint)

    class _FakeSyncClient:
        def __init__(self, **kwargs: typing.Any) -> None:
            sync_endpoints.append(kwargs["client_options"].api_endpoint)

        def list_recognizers(self, *, request: typing.Any) -> list[typing.Any]:
            list_requests.append(request.parent)
            return [
                SimpleNamespace(
                    model="chirp_3",
                    language_codes=["pt-BR"],
                    name="projects/test-project/locations/us/recognizers/chirp3-1",
                )
            ]

    monkeypatch.setattr(speech, "SpeechAsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(speech, "SpeechClient", _FakeSyncClient)
    monkeypatch.setattr(speech_to_text_v2.SpeechToTextV2Chirp, "_RECOGNIZER_CACHE", {})

    first = google.SpeechToTextV2Chirp(
        project_id="test-project", creds_path="", storage=mock_storage
    )
    second = google.SpeechToTextV2Chirp(
        project_id="test-project", creds_path="", storage=mock_storage
    )

    assert (
        first.recognizer_name
        == "projects/test-project/locations/us/recognizers/chirp3-1"
    )
    assert second.recognizer_name == first.recognizer_name
    assert async_endpoints == [
        "us-speech.googleapis.com",
        "us-speech.googleapis.com",
    ]
    assert sync_endpoints == ["us-speech.googleapis.com"]
    assert list_requests == ["projects/test-project/locations/us"]


def test_engine_sqlalchemy_pool_defaults_bounded_for_small_cloud_sql(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Default SQLAlchemy pool settings stay small and fail fast on saturation."""
    captured: list[dict[str, typing.Any]] = []

    def _fake_create_engine(**kwargs: typing.Any) -> str:
        captured.append(kwargs)
        return "engine"

    monkeypatch.setattr(sqlalchemy_aio, "create_async_engine", _fake_create_engine)

    module = dependencies.EngineSQLAlchemy()
    module.provide_engine(Settings({"database_uri": "postgresql+asyncpg://u:p@h/db"}))
    module.provide_engine(
        Settings(
            {
                "database_uri": "postgresql+asyncpg://u:p@h/db",
                "db_pool_size": "3",
                "db_max_overflow": "1",
                "db_pool_timeout": "10",
                "db_pool_recycle": "900",
            }
        )
    )

    assert captured[0]["pool_size"] == 2
    assert captured[0]["max_overflow"] == 2
    assert captured[0]["pool_timeout"] == 15
    assert captured[0]["pool_recycle"] == 1800

    assert captured[1]["pool_size"] == 3
    assert captured[1]["max_overflow"] == 1
    assert captured[1]["pool_timeout"] == 10
    assert captured[1]["pool_recycle"] == 900
