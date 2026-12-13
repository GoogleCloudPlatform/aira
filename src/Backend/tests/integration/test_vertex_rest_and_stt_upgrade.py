"""Characterization and upgrade tests for Vertex AI REST and STT v2 Chirp."""

from __future__ import annotations

import datetime
import importlib.util
import json
import typing
from types import SimpleNamespace

import fastapi
import google.auth as google_auth
import google.cloud.speech_v2 as speech
import httpx
import injector
import pytest
from api import dependencies, factory, models, ports
from api.adapters import google
from api.adapters.google import generative_ai, speech_to_text_v2
from api.helpers import auth
from api.helpers.schemas import TokenData
from api.typings import Settings
from google.auth.transport import requests as google_requests
from google.oauth2 import service_account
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

    class _StubLang(ports.GetPlatformLanguage):
        async def __call__(self) -> typing.Any:
            from api.domain.pedagogical_rubrics import SupportedLanguage

            return SupportedLanguage.PT_BR

        async def get_with_metadata(self) -> tuple[typing.Any, typing.Any]:
            from api.domain.pedagogical_rubrics import SupportedLanguage

            return SupportedLanguage.PT_BR, None

    class _StubRubric(ports.GetPedagogicalRubric):
        async def __call__(
            self, grade: models.Grades, language: typing.Any
        ) -> typing.Any:
            from api.domain.pedagogical_rubrics import get_default_rubric

            return get_default_rubric(grade, language)

    class _StubGetRefMaterial(ports.GetReferenceMaterial):
        async def __call__(
            self, material_id: typing.Any
        ) -> ports.ReferenceMaterialWithMeta | None:
            del material_id
            return None

    class _MinimalModule(injector.Module):
        @injector.multiprovider
        @injector.singleton
        def provide_settings(self) -> Settings:
            return settings

        @injector.provider
        @injector.singleton
        def provide_genai(self) -> ports.GenAI:
            return fake_genai

        @injector.provider
        @injector.singleton
        def provide_platform_language(self) -> ports.GetPlatformLanguage:
            return _StubLang()

        @injector.provider
        @injector.singleton
        def provide_pedagogical_rubric(self) -> ports.GetPedagogicalRubric:
            return _StubRubric()

        @injector.provider
        @injector.singleton
        def provide_get_reference_material(self) -> ports.GetReferenceMaterial:
            return _StubGetRefMaterial()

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
                    language_codes=["pt-BR"],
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
        qty_words: int | str,
        question_type: models.QuestionType,
        block_words: list[str] | None = None,
        *,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> typing.Any:
        del qty_words, question_type, block_words, rubric, language
        return ["casa", "bola"]

    def generate_multiple_choice(
        self,
        qty: int,
        text: str | None,
        user_input: str | None,
        block_questions: list[str] | None = None,
        *,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> dict[str, typing.Any]:
        del qty, text, user_input, block_questions, rubric, language
        return {
            "question": "Qual e a cor?",
            "answers": [
                {"answer": "Azul", "is_correct": True},
                {"answer": "Verde", "is_correct": False},
            ],
        }

    def generate_text(
        self,
        subject: str = "infantil",
        *,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> str:
        del subject, rubric, language
        return "Titulo\nEra uma vez."

    def generate_question(
        self,
        question_type: models.QuestionType,
        text_data: str | None,
        user_input: str | None,
        block_questions: list[str] | None,
        question_theme: models.QuestionTheme | None = None,
        *,
        reference_material_text: str | None = None,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> str:
        del (
            question_type,
            text_data,
            user_input,
            block_questions,
            question_theme,
            reference_material_text,
            rubric,
            language,
        )
        return "Por que chove?"

    def evaluate_test(
        self,
        question_type: models.QuestionType,
        text_data: str,
        tts_data: str,
        question_theme: models.QuestionTheme | None = None,
        *,
        reference_material_text: str | None = None,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> tuple[bool | None, str | None]:
        del (
            question_type,
            text_data,
            tts_data,
            question_theme,
            reference_material_text,
            rubric,
            language,
        )
        return True, "ok"

    def get_exam_feedback(
        self,
        questions: list[typing.Any],
        *,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> str:
        del questions, rubric, language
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

    async def extract_text_from_media(
        self,
        *,
        mime_type: str,
        file_bytes: bytes,
        language: typing.Any = None,
    ) -> str:
        del mime_type, file_bytes, language
        return "ocr"

    def embed_text(
        self,
        text: str,
        *,
        task_type: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> tuple[list[float], str]:
        del text, task_type, timeout_seconds, max_retries
        return [0.1, 0.2], "gemini-embedding-001"

    def generate_intervention_plan(
        self,
        *,
        deficit_prompt_text: str,
        caed_context_text: str,
        kb_excerpts_text: str,
        rubric: typing.Any = None,
        language: typing.Any = None,
        timeout_seconds: float | None = None,
    ) -> tuple[dict[str, typing.Any], str]:
        del (
            deficit_prompt_text,
            caed_context_text,
            kb_excerpts_text,
            rubric,
            language,
            timeout_seconds,
        )
        return {}, "gemini-4-hydrogen"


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
                "grade": models.Grades.FIRST_FUND.value,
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
                "grade": models.Grades.FIRST_FUND.value,
            },
        )
        assert mc_resp.status_code == 200
        assert mc_resp.json()["question"] == "Qual e a cor?"
        assert len(mc_resp.json()["answers"]) == 2

        text_resp = await client.get(
            "/api/v1/processor/generate_text",
            params={"subject": "animais", "grade": models.Grades.FIRST_FUND.value},
        )
        assert text_resp.status_code == 200
        assert text_resp.text == "Titulo\nEra uma vez."

        q_resp = await client.post(
            "/api/v1/processor/generate_question",
            json={
                "question_type": models.QuestionType.SHORT_EXPLANATIONS.value,
                "user_input": "chuva",
                "block_questions": [],
                "grade": models.Grades.FIRST_FUND.value,
            },
        )
        assert q_resp.status_code == 200
        assert q_resp.json() == {"question": "Por que chove?"}


class _StubAuthProvider:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    def auth_headers(self, method: str, url: str) -> dict[str, str]:
        self.calls.append((method, url))
        return {"Authorization": "Bearer test-token"}

    def close(self) -> None:
        self.closed = True


def test_build_vertex_endpoint_url_handles_global_multiregion_and_validation() -> None:
    assert (
        generative_ai._build_vertex_endpoint_url(
            "my-proj", "global", "gemini-4-hydrogen", "generateContent"
        )
        == "https://aiplatform.googleapis.com/v1/projects/my-proj/locations/global"
        "/publishers/google/models/gemini-4-hydrogen:generateContent"
    )
    assert (
        generative_ai._build_vertex_endpoint_url(
            "my-proj", "GLOBAL", "gemini-4-hydrogen", "generateContent"
        )
        == "https://aiplatform.googleapis.com/v1/projects/my-proj/locations/global"
        "/publishers/google/models/gemini-4-hydrogen:generateContent"
    )
    assert (
        generative_ai._build_vertex_endpoint_url(
            "my-proj", "us", "gemini-4-hydrogen", "generateContent"
        )
        == "https://aiplatform.us.rep.googleapis.com/v1/projects/my-proj/locations/us"
        "/publishers/google/models/gemini-4-hydrogen:generateContent"
    )
    assert (
        generative_ai._build_vertex_endpoint_url(
            "my-proj", "eu", "gemini-4-hydrogen", "generateContent"
        )
        == "https://aiplatform.eu.rep.googleapis.com/v1/projects/my-proj/locations/eu"
        "/publishers/google/models/gemini-4-hydrogen:generateContent"
    )
    assert (
        generative_ai._build_vertex_endpoint_url(
            "my-proj", "us-central1", "gemini-embedding-001", "predict"
        )
        == "https://us-central1-aiplatform.googleapis.com/v1/projects/my-proj"
        "/locations/us-central1/publishers/google/models/gemini-embedding-001:predict"
    )

    for bad_args in (
        ("", "global", "gemini-4-hydrogen", "generateContent"),
        ("../evil", "global", "gemini-4-hydrogen", "generateContent"),
        ("my-proj", "us/central1", "gemini-4-hydrogen", "generateContent"),
        ("my-proj", "global", "../bad", "generateContent"),
    ):
        with pytest.raises(ValueError):
            generative_ai._build_vertex_endpoint_url(*bad_args)


def test_extract_candidate_text_skips_thought_parts_and_raises_on_empty() -> None:
    payload = {
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "role": "model",
                    "parts": [
                        {"thought": True, "text": "internal reasoning"},
                        {"text": "Resposta "},
                        {"text": "final."},
                    ],
                },
            }
        ]
    }
    assert generative_ai._extract_candidate_text(payload) == "Resposta final."

    with pytest.raises(ValueError):
        generative_ai._extract_candidate_text({"candidates": []})

    with pytest.raises(ValueError):
        generative_ai._extract_candidate_text(
            {
                "candidates": [
                    {
                        "finishReason": "MAX_TOKENS",
                        "content": {
                            "parts": [{"thought": True, "text": "truncated thought"}]
                        },
                    }
                ]
            }
        )


def test_vertex_auth_provider_is_lazy_scoped_and_closable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    default_calls: list[typing.Any] = []
    sa_calls: list[tuple[str, typing.Any]] = []
    closed_sessions: list[bool] = []

    class _FakeCreds:
        def before_request(
            self,
            request: typing.Any,
            method: str,
            url: str,
            headers: dict[str, str],
        ) -> None:
            del request, method, url
            headers["Authorization"] = "Bearer fake-adc"

    class _FakeSession:
        def close(self) -> None:
            closed_sessions.append(True)

    class _FakeRequest:
        def __init__(self) -> None:
            self.session = _FakeSession()

    def _fake_default(*, scopes: typing.Any = None) -> tuple[typing.Any, str]:
        default_calls.append(scopes)
        return _FakeCreds(), "test-project"

    def _fake_sa(
        filename: str, *, scopes: typing.Any = None
    ) -> typing.Any:
        sa_calls.append((filename, scopes))
        return _FakeCreds()

    monkeypatch.setattr(google_auth, "default", _fake_default)
    monkeypatch.setattr(
        service_account.Credentials, "from_service_account_file", _fake_sa
    )
    monkeypatch.setattr(google_requests, "Request", _FakeRequest)

    adc_provider = generative_ai._VertexAuthProvider()
    assert default_calls == []
    headers = adc_provider.auth_headers("POST", "https://aiplatform.googleapis.com/v1")
    assert headers == {"Authorization": "Bearer fake-adc"}
    assert default_calls == [["https://www.googleapis.com/auth/cloud-platform"]]
    adc_provider.close()
    assert closed_sessions == [True]

    sa_provider = generative_ai._VertexAuthProvider(creds_path="local-sa.json")
    assert sa_calls == []
    sa_provider.auth_headers("POST", "https://aiplatform.googleapis.com/v1")
    assert sa_calls == [
        ("local-sa.json", ["https://www.googleapis.com/auth/cloud-platform"])
    ]
    sa_provider.close()


def test_backend_genai_upgrade_flag_on_uses_gemini4_global_rest_and_thinking_level(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_requests: list[tuple[str, dict[str, typing.Any]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append((str(request.url), body))
        if len(captured_requests) == 1:
            reply = json.dumps(
                {
                    "is_correct": True,
                    "feedback": "Muito bem!",
                    "prompt_injection_detected": False,
                }
            )
        else:
            reply = "Otimo desempenho na prova!"
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "role": "model",
                            "parts": [
                                {"thought": True, "text": "hidden thought"},
                                {"text": reply},
                            ],
                        },
                    }
                ]
            },
        )

    client = httpx.Client(
        transport=httpx.MockTransport(_handler),
        timeout=httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0),
    )
    auth_provider = _StubAuthProvider()
    adapter = generative_ai.GenerativeAI(
        project_id="test-project",
        model_version="gemini-4-hydrogen",
        location="global",
        thinking_level="LOW",
        embedding_model="gemini-embedding-001",
        embedding_location="us-central1",
        enable_gemini_4_upgrade=True,
        auth_provider=auth_provider,  # type: ignore[arg-type]
        http_client=client,
        chroma_client=SimpleNamespace(),
    )

    is_correct, feedback = adapter.evaluate_test(
        models.QuestionType.SHORT_EXPLANATIONS,
        "Por que chove?",
        "Porque o vapor condensa nas nuvens.",
    )
    assert is_correct is True
    assert feedback == "Muito bem!"

    summary = adapter.get_exam_feedback([])
    assert summary == "Otimo desempenho na prova!"

    assert len(captured_requests) == 2
    for url, body in captured_requests:
        assert (
            url
            == "https://aiplatform.googleapis.com/v1/projects/test-project"
            "/locations/global/publishers/google/models/gemini-4-hydrogen:generateContent"
        )
        gen_cfg = body["generationConfig"]
        assert "temperature" not in gen_cfg
        assert gen_cfg["thinkingConfig"] == {"thinkingLevel": "LOW"}
        assert gen_cfg["maxOutputTokens"] == 2048

    assert captured_requests[0][1]["generationConfig"]["responseMimeType"] == (
        "application/json"
    )
    client.close()

    with pytest.raises(ValueError):
        generative_ai.GenerativeAI(
            project_id="test-project",
            model_version="gemini-4-hydrogen",
            location="global",
            thinking_level="MINIMAL",
            enable_gemini_4_upgrade=True,
            auth_provider=auth_provider,  # type: ignore[arg-type]
            http_client=client,
            chroma_client=SimpleNamespace(),
        )


def test_backend_genai_upgrade_flag_off_preserves_legacy_rest_behavior() -> None:
    captured_requests: list[tuple[str, dict[str, typing.Any]]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append((str(request.url), body))
        reply = json.dumps(
            {
                "is_correct": True,
                "feedback": "Correto!",
                "prompt_injection_detected": False,
            }
        )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": reply}]},
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    adapter = generative_ai.GenerativeAI(
        project_id="test-project",
        model_version="gemini-2.5-flash",
        location="us-central1",
        enable_gemini_4_upgrade=False,
        auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
        http_client=client,
        chroma_client=SimpleNamespace(),
    )

    is_correct, feedback = adapter.evaluate_test(
        models.QuestionType.SHORT_EXPLANATIONS,
        "Quanto e 2+2?",
        "Quatro",
    )
    assert is_correct is True
    assert feedback == "Correto!"
    assert (
        captured_requests[0][0]
        == "https://us-central1-aiplatform.googleapis.com/v1/projects/test-project"
        "/locations/us-central1/publishers/google/models/gemini-2.5-flash:generateContent"
    )
    gen_cfg = captured_requests[0][1]["generationConfig"]
    assert gen_cfg["temperature"] == 0.0
    assert gen_cfg["maxOutputTokens"] == 512
    assert "thinkingConfig" not in gen_cfg
    client.close()


def test_generate_words_retries_on_http_429_and_default_timeout_is_60s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    attempts = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, request=request, json={"error": "rate limit"})
        return httpx.Response(
            200,
            request=request,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [{"text": "casa bola pato gato rato"}]
                        },
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    adapter = generative_ai.GenerativeAI(
        project_id="test-project",
        model_version="gemini-4-hydrogen",
        location="global",
        enable_gemini_4_upgrade=True,
        auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
        http_client=client,
        chroma_client=SimpleNamespace(),
    )
    words = adapter.generate_words("3", models.QuestionType.WORDS)
    assert len(words) == 3
    assert attempts == 2
    client.close()

    owned_adapter = generative_ai.GenerativeAI(
        project_id="test-project",
        model_version="gemini-4-hydrogen",
        location="global",
        enable_gemini_4_upgrade=True,
        auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
        chroma_client=SimpleNamespace(),
    )
    assert owned_adapter._http_client.timeout.read is not None
    assert owned_adapter._http_client.timeout.read >= 60.0
    owned_adapter.close()


def test_vertex_ai_embedding_function_sends_one_instance_per_predict_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time

    monkeypatch.setattr(time, "sleep", lambda _s: None)
    requests_seen: list[tuple[str, dict[str, typing.Any]]] = []
    call_count = 0

    def _handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        body = json.loads(request.content.decode("utf-8"))
        requests_seen.append((str(request.url), body))
        if call_count == 2:
            return httpx.Response(429, request=request, json={"error": "throttled"})
        return httpx.Response(
            200,
            request=request,
            json={"predictions": [{"embeddings": {"values": [0.1, 0.2, 0.3]}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    embed_fn = generative_ai.VertexAIEmbeddingFunction(
        project_id="test-project",
        location="us-central1",
        model_name="gemini-embedding-001",
        auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
        http_client=client,
        output_dimensionality=768,
    )
    vectors = embed_fn(["chunk 1", "chunk 2", "chunk 3"])
    assert len(vectors) == 3
    # 3 chunks + 1 retry on chunk 2 = 4 POSTs, each with strictly 1 instance
    assert len(requests_seen) == 4
    for url, body in requests_seen:
        assert (
            url
            == "https://us-central1-aiplatform.googleapis.com/v1/projects/test-project"
            "/locations/us-central1/publishers/google/models/gemini-embedding-001:predict"
        )
        assert len(body["instances"]) == 1
        assert body["parameters"] == {
            "autoTruncate": True,
            "outputDimensionality": 768,
        }
    client.close()


def test_provide_generative_ai_activates_gemini4_defaults_behind_feature_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[dict[str, typing.Any]] = []

    def _fake_genai(*_args: typing.Any, **kwargs: typing.Any) -> str:
        captured.append(kwargs)
        return "genai"

    monkeypatch.setattr(google, "GenerativeAI", _fake_genai)

    enabled_settings = Settings(
        {
            "env": "prd",
            "project_id": "test-project",
            "enable_gemini_4_upgrade": "true",
        }
    )
    dependencies.GoogleModule().provide_generative_ai(enabled_settings)
    dependencies.InternetlessModule().provide_generative_ai(enabled_settings)

    assert len(captured) == 2
    for kwargs in captured:
        assert kwargs["model_version"] == "gemini-4-hydrogen"
        assert kwargs["location"] == "global"
        assert kwargs["thinking_level"] == "LOW"
        assert kwargs["embedding_model"] == "gemini-embedding-001"
        assert kwargs["embedding_location"] == "us-central1"
        assert kwargs["enable_gemini_4_upgrade"] is True
        assert kwargs["creds_path"] == ""


@pytest.mark.asyncio
async def test_speech_to_text_v2_chirp_multi_segment_iterates_all_and_hoists_tail_rerun(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
) -> None:
    """Prove-it test: multi-segment results are all read and tail rerun runs once."""
    rerun_calls: list[tuple[float, float]] = []

    seg1 = SimpleNamespace(
        alternatives=[
            SimpleNamespace(
                words=[
                    SimpleNamespace(
                        word="casa",
                        start_offset=datetime.timedelta(seconds=0),
                        end_offset=datetime.timedelta(seconds=1),
                    )
                ]
            )
        ]
    )
    seg2 = SimpleNamespace(
        alternatives=[
            SimpleNamespace(
                words=[
                    SimpleNamespace(
                        word="bola",
                        start_offset=datetime.timedelta(seconds=2),
                        end_offset=datetime.timedelta(seconds=3),
                    )
                ]
            )
        ]
    )
    fake_response = SimpleNamespace(
        results={
            "gs://bucket/audio.wav": SimpleNamespace(
                transcript=SimpleNamespace(results=[seg1, seg2])
            )
        }
    )

    class _FakeOp:
        async def result(self, timeout: float | None = None) -> typing.Any:
            assert timeout == 300
            return fake_response

    class _FakeAsyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        async def batch_recognize(self, *, request: typing.Any) -> _FakeOp:
            del request
            return _FakeOp()

    class _FakeSyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        def list_recognizers(self, *, request: typing.Any) -> list[typing.Any]:
            del request
            return [
                SimpleNamespace(
                    model="chirp_3",
                    language_codes=["pt-BR"],
                    name="projects/test-project/locations/us/recognizers/c3",
                )
            ]

    monkeypatch.setattr(speech, "SpeechAsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(speech, "SpeechClient", _FakeSyncClient)
    monkeypatch.setattr(speech_to_text_v2.SpeechToTextV2Chirp, "_RECOGNIZER_CACHE", {})

    stt = google.SpeechToTextV2Chirp(
        project_id="test-project",
        creds_path="",
        storage=mock_storage,
        region="us",
        model_type="chirp_3",
    )

    async def _fake_rerun(
        path: str,
        desired: str,
        start_time: datetime.timedelta,
        last_time: datetime.timedelta,
        *_args: typing.Any,
        **_kwargs: typing.Any,
    ) -> str:
        del path, desired
        rerun_calls.append((start_time.total_seconds(), last_time.total_seconds()))
        return "pato"

    monkeypatch.setattr(stt, "_rerun_audio", _fake_rerun)

    transcript = await stt.process(
        phrases_id="",
        path="gs://bucket/audio.wav",
        desired="audio.wav",
        words=["casa", "bola", "pato"],
        duration=10,
    )
    assert transcript == "casa bola pato"
    assert rerun_calls == [(3.0, 10.0)]


@pytest.mark.asyncio
async def test_speech_to_text_v2_chirp_empty_results_returns_empty_without_rerun(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
) -> None:
    rerun_calls: list[typing.Any] = []
    fake_response = SimpleNamespace(
        results={
            "gs://bucket/silent.wav": SimpleNamespace(
                transcript=SimpleNamespace(results=[])
            )
        }
    )

    class _FakeOp:
        async def result(self, timeout: float | None = None) -> typing.Any:
            assert timeout == 300
            return fake_response

    class _FakeAsyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        async def batch_recognize(self, *, request: typing.Any) -> _FakeOp:
            del request
            return _FakeOp()

    class _FakeSyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        def list_recognizers(self, *, request: typing.Any) -> list[typing.Any]:
            del request
            return [
                SimpleNamespace(
                    model="chirp_3",
                    language_codes=["pt-BR"],
                    name="projects/test-project/locations/us/recognizers/c3",
                )
            ]

    monkeypatch.setattr(speech, "SpeechAsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(speech, "SpeechClient", _FakeSyncClient)
    monkeypatch.setattr(speech_to_text_v2.SpeechToTextV2Chirp, "_RECOGNIZER_CACHE", {})

    stt = google.SpeechToTextV2Chirp(
        project_id="test-project",
        creds_path="",
        storage=mock_storage,
        region="us",
        model_type="chirp_3",
    )

    async def _fake_rerun(*args: typing.Any, **kwargs: typing.Any) -> str:
        rerun_calls.append((args, kwargs))
        return "should-not-run"

    monkeypatch.setattr(stt, "_rerun_audio", _fake_rerun)

    transcript = await stt.process(
        phrases_id="",
        path="gs://bucket/silent.wav",
        desired="silent.wav",
        words=[],
        duration=10,
    )
    assert transcript == ""
    assert rerun_calls == []


def test_stt_chirp_activates_chirp3_us_behind_flag_and_omits_options_on_global(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
) -> None:
    async_kwargs_list: list[dict[str, typing.Any]] = []
    sync_kwargs_list: list[dict[str, typing.Any]] = []
    list_parents: list[str] = []

    class _FakeAsyncClient:
        def __init__(self, **kwargs: typing.Any) -> None:
            async_kwargs_list.append(kwargs)

    class _FakeSyncClient:
        def __init__(self, **kwargs: typing.Any) -> None:
            sync_kwargs_list.append(kwargs)

        def list_recognizers(self, *, request: typing.Any) -> list[typing.Any]:
            list_parents.append(request.parent)
            return [
                SimpleNamespace(
                    model="chirp_3",
                    language_codes=["pt-BR"],
                    name=f"{request.parent}/recognizers/c3",
                ),
                SimpleNamespace(
                    model="chirp",
                    language_codes=["pt-BR"],
                    name=f"{request.parent}/recognizers/c1",
                ),
            ]

    monkeypatch.setattr(speech, "SpeechAsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(speech, "SpeechClient", _FakeSyncClient)
    monkeypatch.setattr(speech_to_text_v2.SpeechToTextV2Chirp, "_RECOGNIZER_CACHE", {})

    enabled_settings = Settings(
        {
            "env": "prd",
            "project_id": "test-project",
            "enable_gemini_4_upgrade": "true",
        }
    )
    stt_us = dependencies.get_speech_to_text("v2chirp", enabled_settings, mock_storage)
    assert isinstance(stt_us, google.SpeechToTextV2Chirp)
    assert stt_us.region == "us"
    assert stt_us.model_type == "chirp_3"
    assert stt_us.recognizer_name == "projects/test-project/locations/us/recognizers/c3"
    assert async_kwargs_list[-1]["client_options"].api_endpoint == (
        "us-speech.googleapis.com"
    )
    assert sync_kwargs_list[-1]["client_options"].api_endpoint == (
        "us-speech.googleapis.com"
    )

    global_override = Settings(
        {
            "env": "prd",
            "project_id": "test-project",
            "enable_gemini_4_upgrade": "true",
            "stt_chirp_location": "global",
            "stt_chirp_model": "chirp_3",
        }
    )
    stt_global = dependencies.get_speech_to_text(
        "v2chirp", global_override, mock_storage
    )
    assert isinstance(stt_global, google.SpeechToTextV2Chirp)
    assert stt_global.region == "global"
    assert "client_options" not in async_kwargs_list[-1]
    assert "client_options" not in sync_kwargs_list[-1]
    assert list_parents == [
        "projects/test-project/locations/us",
        "projects/test-project/locations/global",
    ]

    with pytest.raises(ValueError):
        google.SpeechToTextV2Chirp(
            project_id="test-project",
            creds_path="",
            storage=mock_storage,
            region="bad/region",
        )


def test_vertexai_sdk_removed_from_backend_environment() -> None:
    """Backend must not depend on deprecated google-cloud-aiplatform / vertexai."""
    assert importlib.util.find_spec("vertexai") is None


def test_vertex_rest_errors_are_sanitized_and_do_not_leak_tokens_or_bodies() -> None:
    """HTTP/transport/JSON errors must detach httpx request/response."""
    secret_token = "ya29.super-secret-bearer-token"
    upstream_secret = "internal-upstream-stack-trace-xyz"

    class _SecretAuthProvider:
        def auth_headers(self, method: str, url: str) -> dict[str, str]:
            del method, url
            return {"Authorization": f"Bearer {secret_token}"}

        def close(self) -> None:
            pass

    def _error_handler(request: httpx.Request) -> httpx.Response:
        if "timeout" in str(request.url):
            raise httpx.ReadTimeout("timed out", request=request)
        if "badjson" in str(request.url):
            return httpx.Response(
                200, request=request, text=f"<html>{upstream_secret}</html>"
            )
        return httpx.Response(403, request=request, text=upstream_secret)

    client = httpx.Client(transport=httpx.MockTransport(_error_handler))
    for model_name, expected_status in (
        ("gemini-4-hydrogen", 403),
        ("model-timeout", None),
        ("model-badjson", None),
    ):
        adapter = generative_ai.GenerativeAI(
            project_id="test-project",
            model_version=model_name,
            location="global",
            enable_gemini_4_upgrade=True,
            auth_provider=_SecretAuthProvider(),  # type: ignore[arg-type]
            http_client=client,
            chroma_client=SimpleNamespace(),
        )
        with pytest.raises(generative_ai._VertexAPIError) as exc_info:
            adapter.generate_text("animais")
        exc = exc_info.value
        assert exc.status_code == expected_status
        assert exc.__cause__ is None
        assert exc.__suppress_context__ is True
        assert secret_token not in str(exc)
        assert upstream_secret not in str(exc)
        assert not hasattr(exc, "request")
        assert not hasattr(exc, "response")
    client.close()

    owned = generative_ai.GenerativeAI(
        project_id="test-project",
        model_version="gemini-4-hydrogen",
        location="global",
        enable_gemini_4_upgrade=True,
        auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
        chroma_client=SimpleNamespace(),
    )
    assert owned._http_client.follow_redirects is False
    owned.close()


def test_vertex_limits_blocked_finish_reasons_and_sanitized_words() -> None:
    """Enforce output caps, blocked finishReason, embedding bounds, and word cleanup."""
    with pytest.raises(ValueError):
        generative_ai._build_vertex_endpoint_url(
            "my-proj", "-bad", "gemini-4-hydrogen", "generateContent"
        )
    with pytest.raises(ValueError):
        generative_ai._build_vertex_endpoint_url(
            "my-proj", "global", "gemini-4-hydrogen", "deleteModel"
        )
    with pytest.raises(ValueError):
        generative_ai._extract_candidate_text(
            {
                "candidates": [
                    {
                        "finishReason": "SAFETY",
                        "content": {"parts": [{"text": "partial blocked text"}]},
                    }
                ]
            }
        )
    with pytest.raises(ValueError):
        generative_ai._extract_candidate_text(
            {
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": "   \n"}]}}
                ]
            }
        )

    captured_cfg: list[dict[str, typing.Any]] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        if ":predict" in str(request.url):
            return httpx.Response(
                200,
                request=request,
                json={"predictions": [{"embeddings": {"values": [float("nan")]}}]},
            )
        captured_cfg.append(body["generationConfig"])
        return httpx.Response(
            200,
            request=request,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "parts": [
                                {"text": "<script>x</script> casa bloqueada bola"}
                            ]
                        },
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(_handler))
    adapter = generative_ai.GenerativeAI(
        project_id="test-project",
        model_version="gemini-4-hydrogen",
        location="global",
        enable_gemini_4_upgrade=True,
        auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
        http_client=client,
        chroma_client=SimpleNamespace(),
    )
    words = adapter.generate_words(
        2, models.QuestionType.WORDS, block_words=["bloqueada"]
    )
    assert set(words) == {"casa", "bola"}
    assert captured_cfg[0]["maxOutputTokens"] == 4096

    with pytest.raises(ValueError):
        adapter.generate_words(0, models.QuestionType.WORDS)
    with pytest.raises(ValueError):
        adapter.generate_words(201, models.QuestionType.WORDS)
    with pytest.raises(ValueError):
        adapter.generate_multiple_choice(1, "Texto", None)

    for bad_dim in (0, -1, 3073, True):
        with pytest.raises(ValueError):
            generative_ai.VertexAIEmbeddingFunction(
                project_id="test-project",
                location="us-central1",
                auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
                http_client=client,
                output_dimensionality=bad_dim,
            )

    embed_fn = generative_ai.VertexAIEmbeddingFunction(
        project_id="test-project",
        location="us-central1",
        auth_provider=_StubAuthProvider(),  # type: ignore[arg-type]
        http_client=client,
    )
    with pytest.raises(ValueError):
        embed_fn(["chunk"] * 251)
    with pytest.raises(ValueError):
        embed_fn(["nan-check"])
    client.close()


@pytest.mark.asyncio
async def test_processor_schemas_reject_unbounded_generation_limits() -> None:
    """Processor schemas enforce ge/le bounds on qty_words and qty_options."""
    app = _build_lightweight_processor_app(_CharacterizationGenAI())
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        bad_words = await client.post(
            "/api/v1/processor/generate_words",
            json={
                "qty_words": 0,
                "question_type": models.QuestionType.WORDS.value,
                "words": [],
                "grade": models.Grades.FIRST_FUND.value,
            },
        )
        assert bad_words.status_code == 422

        bad_mc = await client.post(
            "/api/v1/processor/generate_multiple_choice",
            json={
                "qty_options": 99,
                "text_data": "Texto",
                "user_input": None,
                "block_questions": [],
                "grade": models.Grades.FIRST_FUND.value,
            },
        )
        assert bad_mc.status_code == 422


@pytest.mark.asyncio
async def test_stt_chirp_raises_on_file_error_validates_inputs_and_cleans_tmp(
    monkeypatch: pytest.MonkeyPatch,
    mock_storage: ports.Storage,
    tmp_path: typing.Any,
) -> None:
    """STT Chirp fails closed on file_result.error, validates IDs, and unlinks tmp."""
    fake_response = SimpleNamespace(
        results={
            "gs://bucket/bad.wav": SimpleNamespace(
                error=SimpleNamespace(code=3, message="INVALID_ARGUMENT"),
                transcript=SimpleNamespace(results=[]),
            )
        }
    )

    class _FakeOp:
        async def result(self, timeout: float | None = None) -> typing.Any:
            assert timeout == 300
            return fake_response

    class _FakeAsyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        async def batch_recognize(self, *, request: typing.Any) -> _FakeOp:
            del request
            return _FakeOp()

    class _FakeSyncClient:
        def __init__(self, **_kwargs: typing.Any) -> None:
            pass

        def list_recognizers(self, *, request: typing.Any) -> list[typing.Any]:
            del request
            return [
                SimpleNamespace(
                    model="chirp_3",
                    language_codes=["pt-BR"],
                    name="projects/test-project/locations/us/recognizers/c3",
                )
            ]

    monkeypatch.setattr(speech, "SpeechAsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(speech, "SpeechClient", _FakeSyncClient)
    monkeypatch.setattr(speech_to_text_v2.SpeechToTextV2Chirp, "_RECOGNIZER_CACHE", {})

    with pytest.raises(ValueError):
        google.SpeechToTextV2Chirp(
            project_id="../bad", creds_path="", storage=mock_storage
        )
    with pytest.raises(ValueError):
        google.SpeechToTextV2Chirp(
            project_id="test-project",
            creds_path="",
            storage=mock_storage,
            model_type="bad/model",
        )

    stt = google.SpeechToTextV2Chirp(
        project_id="test-project", creds_path="", storage=mock_storage
    )
    with pytest.raises(RuntimeError, match="code 3"):
        await stt.process(
            phrases_id="",
            path="gs://bucket/bad.wav",
            desired="bad.wav",
            words=[],
            duration=10,
        )

    cut_file = tmp_path / "cutted.wav"
    cut_file.write_bytes(b"wav")
    seen_durations: list[int] = []

    async def _fake_download(path: str, desired: str) -> str:
        del path, desired
        return str(cut_file)

    async def _fake_cut(
        audio_path: str, file_name: str, start_time: float, end_time: float
    ) -> str:
        del file_name, start_time, end_time
        return audio_path

    async def _fake_upload(dest: str, file_path: str) -> str:
        del dest, file_path
        return "bucket/cutted/out.wav"

    async def _fake_process(*_args: typing.Any, **kwargs: typing.Any) -> str:
        seen_durations.append(kwargs["duration"])
        return "ok"

    monkeypatch.setattr(mock_storage, "download", _fake_download)
    monkeypatch.setattr(stt, "_cut_audio", _fake_cut)
    monkeypatch.setattr(mock_storage, "upload_by_file", _fake_upload)
    monkeypatch.setattr(stt, "process", _fake_process)

    out = await stt._rerun_audio(
        path="gs://bucket/orig.wav",
        desired="orig.wav",
        start_time=datetime.timedelta(seconds=2),
        last_time=datetime.timedelta(seconds=9),
        phrases="",
        words=[],
        duration=60,
        i=1,
        depth=1,
    )
    assert out == "ok"
    assert not cut_file.exists()
    assert seen_durations == [7]
