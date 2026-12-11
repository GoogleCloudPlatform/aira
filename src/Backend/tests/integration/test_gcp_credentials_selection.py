"""Regression tests ensuring prd STT and Vertex AI skip the GCS signing key fallback."""

from __future__ import annotations

import typing

import pytest
from api import dependencies, ports
from api.adapters import google
from api.typings import Settings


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
