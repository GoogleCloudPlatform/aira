"""Characterization and feature tests for grade-calibrated exams and rubrics."""

from __future__ import annotations

import datetime
import json
import typing

import fastapi
import httpx
import injector
import pytest
from api import factory, models, ports
from api.adapters.google import generative_ai
from api.domain.service import process_result
from api.helpers import auth, prompt_safety, util
from api.helpers.schemas import TokenData
from api.typings import Settings
from httpx import ASGITransport, AsyncClient


class _FakeAuthProvider:
    def auth_headers(self, method: str, url: str) -> dict[str, str]:
        del method, url
        return {"Authorization": "Bearer test-token"}

    def close(self) -> None:
        return None


def _vertex_ok_response(text: str) -> httpx.Response:
    return httpx.Response(
        status_code=200,
        json={
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {"parts": [{"text": text}]},
                }
            ]
        },
    )


def _build_recording_genai(
    response_factory: typing.Callable[[dict[str, typing.Any]], httpx.Response],
    captured_payloads: list[dict[str, typing.Any]],
) -> generative_ai.GenerativeAI:
    def _handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        captured_payloads.append(payload)
        return response_factory(payload)

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    return generative_ai.GenerativeAI(
        project_id="test-project",
        model_version="gemini-4-hydrogen",
        creds_path="",
        location="global",
        thinking_level="LOW",
        enable_gemini_4_upgrade=True,
        http_client=client,
        auth_provider=_FakeAuthProvider(),  # type: ignore[arg-type]
        chroma_client=object(),
    )


class _RecordingGenAI(ports.GenAI):
    """Stub GenAI recording calls for processor endpoint characterization."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[typing.Any, ...], dict[str, typing.Any]]] = []

    def generate_words(self, *args: typing.Any, **kwargs: typing.Any) -> typing.Any:
        self.calls.append(("generate_words", args, kwargs))
        return ["casa", "bola"]

    def generate_multiple_choice(
        self, *args: typing.Any, **kwargs: typing.Any
    ) -> dict[str, typing.Any]:
        self.calls.append(("generate_multiple_choice", args, kwargs))
        return {
            "question": "Qual o tema?",
            "answers": [
                {"answer": "A", "is_correct": True},
                {"answer": "B", "is_correct": False},
            ],
        }

    def generate_text(self, *args: typing.Any, **kwargs: typing.Any) -> str:
        self.calls.append(("generate_text", args, kwargs))
        return "Era uma vez um gato."

    def generate_question(self, *args: typing.Any, **kwargs: typing.Any) -> str:
        self.calls.append(("generate_question", args, kwargs))
        return "O que aconteceu no texto?"

    def evaluate_test(
        self, *args: typing.Any, **kwargs: typing.Any
    ) -> tuple[bool | None, str | None]:
        self.calls.append(("evaluate_test", args, kwargs))
        return True, "Muito bem!"

    def get_exam_feedback(self, *args: typing.Any, **kwargs: typing.Any) -> str:
        self.calls.append(("get_exam_feedback", args, kwargs))
        return "Bom progresso!"

    async def index_document(
        self, doc_id: str, text: str, metadata: dict[str, typing.Any] | None = None
    ) -> None:
        return None

    async def delete_document(self, doc_id: str) -> None:
        return None

    async def query_kb(
        self, query_text: str, limit: int = 5
    ) -> list[dict[str, typing.Any]]:
        return []

    async def generate_description(self, text: str) -> str:
        return "desc"


def _build_lightweight_app(fake_genai: ports.GenAI) -> fastapi.FastAPI:
    from api.dependencies import TracingModule

    settings = Settings(
        {
            "project_id": "test-project",
            "env": "local",
            "export_to": "none",
        }
    )

    class _Module(injector.Module):
        @injector.multiprovider
        @injector.singleton
        def provide_settings(self) -> Settings:
            return settings

        @injector.provider
        @injector.singleton
        def provide_genai(self) -> ports.GenAI:
            return fake_genai

    container = injector.Injector((_Module(), TracingModule()))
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


@pytest.mark.asyncio
async def test_characterization_processor_generation_endpoints_current_behavior() -> (
    None
):
    """Pin current processor generate_* contracts before grade calibration."""
    fake = _RecordingGenAI()
    app = _build_lightweight_app(fake)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        r_words = await client.post(
            "/api/v1/processor/generate_words",
            json={"qty_words": 2, "question_type": "words", "words": ["sol"]},
        )
        assert r_words.status_code == 200
        assert r_words.json() == {"words": ["casa", "bola"]}

        r_text = await client.get("/api/v1/processor/generate_text")
        assert r_text.status_code == 200
        assert r_text.text == "Era uma vez um gato."

        r_mc = await client.post(
            "/api/v1/processor/generate_multiple_choice",
            json={
                "qty_options": 2,
                "text_data": "O gato dormiu.",
                "user_input": "animais",
                "block_questions": [],
            },
        )
        assert r_mc.status_code == 200
        assert r_mc.json()["question"] == "Qual o tema?"

        r_q = await client.post(
            "/api/v1/processor/generate_question",
            json={
                "question_type": "understanding_check",
                "text_data": "O gato dormiu.",
                "user_input": "animais",
                "block_questions": [],
                "question_theme": None,
            },
        )
        assert r_q.status_code == 200
        assert r_q.json() == {"question": "O que aconteceu no texto?"}

    assert [call[0] for call in fake.calls] == [
        "generate_words",
        "generate_text",
        "generate_multiple_choice",
        "generate_question",
    ]
    # Current default subject on GET /generate_text is "infantil".
    assert fake.calls[1][1] == ("infantil",)


def test_characterization_genai_current_uncalibrated_prompts_and_fallbacks() -> None:
    """Pin current uncalibrated pt-BR prompts and (None, None) error fallback."""
    payloads: list[dict[str, typing.Any]] = []
    genai = _build_recording_genai(
        lambda _p: _vertex_ok_response("Um texto curto para leitura."),
        payloads,
    )
    try:
        text = genai.generate_text(subject="natureza")
        assert text == "Um texto curto para leitura."
        sys_text = payloads[0]["systemInstruction"]["parts"][0]["text"]
        assert "140 palavras" in sys_text
        assert "fase inicial" in sys_text
    finally:
        genai.close()

    # Transient failure with substantive speech returns (None, None).
    err_payloads: list[dict[str, typing.Any]] = []
    failing_genai = _build_recording_genai(
        lambda _p: httpx.Response(status_code=503, text="unavailable"),
        err_payloads,
    )
    try:
        assert (
            failing_genai.evaluate_test(
                models.QuestionType.UNDERSTANDING_CHECK,
                "Quem foi à escola?",
                "A Maria foi para a escola de manhã.",
            )
            == (None, None)
        )
        assert failing_genai.evaluate_test(
            models.QuestionType.UNDERSTANDING_CHECK,
            "Quem foi à escola?",
            "",
        ) == (False, prompt_safety.EMPTY_ANSWER_FALLBACK_FEEDBACK)
    finally:
        failing_genai.close()


def test_characterization_number_conversion_and_phrases_scoring() -> None:
    """Pin existing multi-locale digit maps and phrase comparison behavior."""
    assert util.convert_number_to_written_text("12", "pt-BR") == ["um", "dois"]
    assert util.convert_number_to_written_text("12", "en-US") == ["one", "two"]
    assert util.convert_number_to_written_text("12", "es-ES") == ["uno", "dos"]

    count, cleaned = process_result.get_right_count_user_result(
        ["gato", "corre"],
        "gato corre.",
        models.QuestionType.PHRASES.value,
    )
    assert count == 2
    assert cleaned == ["gato", "corre"]
