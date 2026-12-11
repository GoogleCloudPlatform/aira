"""Characterization and upgrade tests for Vertex AI REST and STT v2 Chirp."""

from __future__ import annotations

import datetime
import typing
from types import SimpleNamespace

import fastapi
import google.cloud.speech_v2 as speech
import injector
import pytest
from api import dependencies, factory, models, ports
from api.adapters import google
from api.adapters.google import speech_to_text_v2
from api.helpers import auth
from api.helpers.schemas import TokenData
from api.typings import Settings
from httpx import ASGITransport, AsyncClient


def _build_lightweight_processor_app(fake_genai: ports.GenAI) -> fastapi.FastAPI:
    """Build a DB-free FastAPI app to pin processor GenAI endpoint contracts."""
    from api.dependencies import TracingModule

    settings = Settings(
        {
            "project_id": "test-project",
            "env": "local",
            "export_to": "none",
        }
    )

    class _MinimalModule(injector.Module):
        @injector.multiprovider
        @injector.singleton
        def provide_settings(self) -> Settings:
            return settings

        @injector.provider
        @injector.singleton
        def provide_genai(self) -> ports.GenAI:
            return fake_genai

    container = injector.Injector((_MinimalModule(), TracingModule()))
    app = factory.create_app(container)

    async def _override_token() -> TokenData:
        now = datetime.datetime.now(datetime.UTC)
        return TokenData(
            sub="00000000-0000-0000-0000-000000000000:0",
            aud="test-aud",
            exp=now + datetime.timedelta(days=1),
            nbf=now - datetime.timedelta(days=1),
            iat=now,
            scopes=["admin"],
        )

    app.dependency_overrides[auth.get_token] = _override_token
    return app


def test_characterization_backend_genai_provider_current_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pin current Backend GenAI DI defaults before enabling Gemini 4 upgrade."""
    captured: list[dict[str, typing.Any]] = []

    def _fake_genai(*_args: typing.Any, **kwargs: typing.Any) -> str:
        captured.append(kwargs)
        return "genai"

    monkeypatch.setattr(google, "GenerativeAI", _fake_genai)

    settings = Settings({"env": "dev", "project_id": "test-project"})
    dependencies.GoogleModule().provide_generative_ai(settings)
    dependencies.InternetlessModule().provide_generative_ai(settings)

    assert len(captured) == 2
    for kwargs in captured:
        assert kwargs["project_id"] == "test-project"
        assert kwargs["model_version"] == "gemini-2.5-flash"
        assert kwargs["location"] == "us-central1"


def test_characterization_backend_stt_chirp_current_defaults(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
) -> None:
    """Pin current SpeechToTextV2Chirp defaults (chirp on us-central1)."""
    endpoints: list[str] = []
    list_parents: list[str] = []

    class _FakeAsyncClient:
        def __init__(self, **kwargs: typing.Any) -> None:
            endpoints.append(kwargs["client_options"].api_endpoint)

    class _FakeSyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        def list_recognizers(self, *, request: typing.Any) -> list[typing.Any]:
            list_parents.append(request.parent)
            return [
                SimpleNamespace(
                    model="chirp",
                    name="projects/test-project/locations/us-central1/recognizers/c1",
                )
            ]

    monkeypatch.setattr(speech, "SpeechAsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(speech, "SpeechClient", _FakeSyncClient)
    monkeypatch.setattr(speech_to_text_v2.SpeechToTextV2Chirp, "_RECOGNIZER_CACHE", {})

    settings = Settings({"env": "prd", "project_id": "test-project"})
    stt = dependencies.get_speech_to_text("v2chirp", settings, mock_storage)

    assert isinstance(stt, google.SpeechToTextV2Chirp)
    assert stt.region == "us-central1"
    assert endpoints == ["us-central1-speech.googleapis.com"]
    assert list_parents == ["projects/test-project/locations/us-central1"]


class _CharacterizationGenAI(ports.GenAI):
    def generate_words(
        self,
        qty_words: str,
        question_type: models.QuestionType,
        block_words: list[str] | None = None,
    ) -> typing.Any:
        del qty_words, question_type, block_words
        return ["casa", "bola"]

    def generate_multiple_choice(
        self,
        qty: int,
        text: str | None,
        user_input: str | None,
        block_questions: list[str] | None = None,
    ) -> dict[str, typing.Any]:
        del qty, text, user_input, block_questions
        return {
            "question": "Qual e a cor?",
            "answers": [
                {"answer": "Azul", "is_correct": True},
                {"answer": "Verde", "is_correct": False},
            ],
        }

    def generate_text(self, subject: str = "infantil") -> str:
        del subject
        return "Titulo\nEra uma vez."

    def generate_question(
        self,
        question_type: models.QuestionType,
        text_data: str | None,
        user_input: str | None,
        block_questions: list[str] | None,
        question_theme: models.QuestionTheme | None = None,
    ) -> str:
        del question_type, text_data, user_input, block_questions, question_theme
        return "Por que chove?"

    def evaluate_test(
        self,
        question_type: models.QuestionType,
        text_data: str,
        tts_data: str,
        question_theme: models.QuestionTheme | None = None,
    ) -> tuple[bool | None, str | None]:
        del question_type, text_data, tts_data, question_theme
        return True, "ok"

    def get_exam_feedback(self, questions: list[typing.Any]) -> str:
        del questions
        return "feedback"

    async def index_document(
        self,
        doc_id: str,
        text: str,
        metadata: dict[str, typing.Any] | None = None,
    ) -> None:
        del doc_id, text, metadata

    async def delete_document(self, doc_id: str) -> None:
        del doc_id

    async def query_kb(
        self, query_text: str, limit: int = 5
    ) -> list[dict[str, typing.Any]]:
        del query_text, limit
        return []

    async def generate_description(self, text: str) -> str:
        del text
        return "description"


@pytest.mark.asyncio
async def test_characterization_processor_genai_endpoints_contract() -> None:
    """Pin HTTP contracts of processor GenAI endpoints (must not change)."""
    app = _build_lightweight_processor_app(_CharacterizationGenAI())
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        words_resp = await client.post(
            "/api/v1/processor/generate_words",
            json={
                "qty_words": 2,
                "question_type": models.QuestionType.WORDS.value,
                "words": [],
            },
        )
        assert words_resp.status_code == 200
        assert words_resp.json() == {"words": ["casa", "bola"]}

        mc_resp = await client.post(
            "/api/v1/processor/generate_multiple_choice",
            json={
                "qty_options": 2,
                "text_data": "O ceu e azul.",
                "user_input": None,
                "block_questions": [],
            },
        )
        assert mc_resp.status_code == 200
        assert mc_resp.json()["question"] == "Qual e a cor?"
        assert len(mc_resp.json()["answers"]) == 2

        text_resp = await client.get("/api/v1/processor/generate_text?subject=animais")
        assert text_resp.status_code == 200
        assert text_resp.text == "Titulo\nEra uma vez."

        q_resp = await client.post(
            "/api/v1/processor/generate_question",
            json={
                "question_type": models.QuestionType.SHORT_EXPLANATIONS.value,
                "user_input": "chuva",
                "block_questions": [],
            },
        )
        assert q_resp.status_code == 200
        assert q_resp.json() == {"question": "Por que chove?"}
