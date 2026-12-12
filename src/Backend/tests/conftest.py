import asyncio
import collections.abc
import datetime
import os
import pytest
import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy.ext import asyncio as sqlalchemy_aio
import injector
import fastapi
import typing
from httpx import ASGITransport, AsyncClient
from passlib import context


# Set test environment variable before imports
os.environ["_ENV"] = "local"

from api import db, ports, factory, typings, models
from api.adapters import memory  # noqa: E402
from api.adapters.google import looker  # noqa: E402
from api.typings import SessionFactory, Settings
from api.helpers import auth
from api.helpers.schemas import TokenData


# Mocks for tests
class MockStorage(ports.Storage):
    deleted_paths: list[str] = []

    def __init__(self, project_id: str, storage_path: str, creds_path: str):
        self.project_id = project_id
        self.storage_path = storage_path
        self.signed_url_calls: list[tuple[str, str, str]] = []
        self.signed_url_options: list[dict[str, str | None]] = []
        self.download_calls: list[tuple[str, str]] = []
        self.upload_file_calls: list[tuple[str, str]] = []
        # Capture path in deletion
        mock_blob = lambda path: type("MockBlob", (), {"delete": lambda s: MockStorage.deleted_paths.append(path)})()
        mock_bucket = type(
            "MockBucket", (), {"blob": lambda s, path: mock_blob(path)}
        )()
        self.client = type(
            "MockClient", (), {"bucket": lambda s, name: mock_bucket}
        )()

    async def download(self, uri: str, file_name: str) -> str:
        self.download_calls.append((uri, file_name))
        path = f"/tmp/{file_name}"
        # Write minimal valid PDF bytes so pypdf doesn't crash
        minimal_pdf = b"%PDF-1.4\n1 0 obj\n<<\n/Type /Catalog\n/Pages 2 0 R\n>>\nendobj\n2 0 obj\n<<\n/Type /Pages\n/Kids [3 0 R]\n/Count 1\n>>\nendobj\n3 0 obj\n<<\n/Type /Page\n/Parent 2 0 R\n/Resources <<\n/Font <<\n/F1 <<\n/Type /Font\n/Subtype /Type1\n/BaseFont /Helvetica\n>>\n>>\n>>\n/MediaBox [0 0 612 792]\n/Contents 4 0 R\n>>\nendobj\n4 0 obj\n<< /Length 21 >>\nstream\nBT\n/F1 12 Tf\nET\nendstream\nendobj\nxref\n0 5\n0000000000 65535 f\n0000000009 00000 n\n0000000056 00000 n\n0000000111 00000 n\n0000000282 00000 n\ntrailer\n<<\n/Size 5\n/Root 1 0 R\n>>\nstartxref\n352\n%%EOF"
        with open(path, "wb") as f:
            f.write(minimal_pdf)
        return path

    async def upload_by_text(
        self, path: str, text: bytes, content_type: str | None = None
    ) -> str:
        return "mock-upload-id"

    async def upload_by_file(self, path: str, audio_path: str) -> str:
        self.upload_file_calls.append((path, audio_path))
        return f"{self.storage_path}/{path}"

    async def generate_signed_url(
        self,
        path: str,
        mimetype: str,
        method: str = "PUT",
        response_disposition: str | None = None,
        response_type: str | None = None,
    ) -> str:
        self.signed_url_calls.append((path, mimetype, method))
        self.signed_url_options.append(
            {
                "response_disposition": response_disposition,
                "response_type": response_type,
            }
        )
        return f"https://storage.googleapis.com/test-bucket/{path}?signed=true"

    async def get_blob_content_type(self, path: str) -> str | None:
        return "application/pdf"

    async def get_blob_size(self, path: str) -> int | None:
        return 100

    async def delete_blob(self, path: str) -> None:
        MockStorage.deleted_paths.append(path)

    async def read_blob_prefix(self, path: str, max_bytes: int = 8192) -> bytes:
        del path, max_bytes
        return b"%PDF-1.4\n"


class MockAnalyticalResult(ports.AnalyticalResult):

    def __init__(self) -> None:
        self.saved: list[typing.Any] = []

    async def save(self, result: typing.Any) -> typing.Sequence[dict[str, typing.Any]]:
        self.saved.append(result)
        return []

    async def get_student_results(
        self,
        school_region: str | None = None,
        school_city: str | None = None,
        exam_name: str | None = None,
        school_name: str | None = None,
        class_name: str | None = None,
        exam_start_date: datetime.datetime | None = None,
        exam_end_date: datetime.datetime | None = None,
        organizations: list[str] | None = None,
        groups: list[str] | None = None,
    ) -> typing.Sequence[dict[str, typing.Any]]:
        return []


class MockMessagePublisher(ports.MessagePublisher):

    def __init__(self) -> None:
        self.published = []

    async def publish(self, message: typings.Message, topic: str | None = None) -> None:
        self.published.append((message, topic))


# Injector Test Modules
class TestSQLAlchemyModule(injector.Module):

    def __init__(self, engine: sqlalchemy_aio.AsyncEngine):
        self.engine = engine

    @injector.provider
    @injector.singleton
    def provide_engine(self) -> sqlalchemy_aio.AsyncEngine:
        return self.engine

    @injector.provider
    @injector.singleton
    def provide_session_factory(
        self, engine: sqlalchemy_aio.AsyncEngine
    ) -> SessionFactory:
        return sqlalchemy_aio.async_sessionmaker(
            bind=engine, expire_on_commit=False, class_=sqlalchemy_aio.AsyncSession
        )


class MockGenAI(ports.GenAI):

    def __init__(self):
        self.deleted_doc_ids = []
        self.exam_feedback_calls: list[list[typing.Any]] = []
        self.evaluate_test_calls: list[tuple[typing.Any, ...]] = []
        self.generate_question_calls: list[dict[str, typing.Any]] = []
        self.ocr_calls: list[tuple[str, int]] = []
        self.last_rubric: typing.Any = None
        self.last_language: typing.Any = None

    def generate_words(
        self,
        qty_words: int | str,
        question_type: models.QuestionType,
        block_words: list[str] | None = None,
        *,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> list[str]:
        self.last_rubric = rubric
        self.last_language = language
        return ["word"]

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
        self.last_rubric = rubric
        self.last_language = language
        return {
            "question": "question",
            "answers": [
                {"answer": "A", "is_correct": True},
                {"answer": "B", "is_correct": False},
            ],
        }

    def generate_text(
        self,
        subject: str = "infantil",
        *,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> str:
        self.last_rubric = rubric
        self.last_language = language
        return "text"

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
        self.last_rubric = rubric
        self.last_language = language
        self.generate_question_calls.append(
            {
                "question_type": question_type,
                "text_data": text_data,
                "user_input": user_input,
                "question_theme": question_theme,
                "reference_material_text": reference_material_text,
            }
        )
        return "question"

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
    ) -> tuple[bool, str]:
        self.last_rubric = rubric
        self.last_language = language
        self.evaluate_test_calls.append(
            (
                question_type,
                text_data,
                tts_data,
                question_theme,
                reference_material_text,
            )
        )
        return True, "correct"

    def get_exam_feedback(
        self,
        questions: list[typing.Any],
        *,
        rubric: typing.Any = None,
        language: typing.Any = None,
    ) -> str:
        self.last_rubric = rubric
        self.last_language = language
        self.exam_feedback_calls.append(questions)
        return "feedback"

    async def index_document(
        self, doc_id: str, text: str, metadata: dict[str, typing.Any] | None = None
    ) -> None:
        pass

    async def delete_document(self, doc_id: str) -> None:
        self.deleted_doc_ids.append(doc_id)

    async def query_kb(
        self, query_text: str, limit: int = 5
    ) -> list[dict[str, typing.Any]]:
        return []

    async def generate_description(self, text: str) -> str:
        return "Mocked AI description of the pedagogical file."

    async def extract_text_from_media(
        self,
        *,
        mime_type: str,
        file_bytes: bytes,
        language: typing.Any = None,
    ) -> str:
        del language
        self.ocr_calls.append((mime_type, len(file_bytes)))
        return "Mocked OCR extracted reference text."


class TestGoogleModule(injector.Module):

    def __init__(
        self,
        publisher: MockMessagePublisher,
        gen_ai: MockGenAI,
        storage: MockStorage | None = None,
        analytical: MockAnalyticalResult | None = None,
    ):
        self.publisher = publisher
        self.gen_ai = gen_ai
        self.storage = storage or MockStorage(
            project_id="test", storage_path="test-bucket", creds_path=""
        )
        self.analytical = analytical or MockAnalyticalResult()

    @injector.provider
    @injector.singleton
    def provide_pubsub(self) -> ports.MessagePublisher:
        return self.publisher

    @injector.provider
    @injector.singleton
    def provide_storage(self) -> ports.Storage:
        return self.storage

    @injector.provider
    @injector.singleton
    def provide_storage_factory(self) -> ports.StorageFactory:
        return lambda bucket_name: MockStorage(
            project_id="test", storage_path=bucket_name, creds_path=""
        )

    @injector.provider
    @injector.singleton
    def provide_generative_ai(self) -> ports.GenAI:
        return self.gen_ai

    @injector.provider
    @injector.singleton
    def provide_bigquery(self) -> ports.AnalyticalResult:
        return self.analytical

    @injector.provider
    @injector.singleton
    def provide_looker(self) -> ports.Dashboard:
        return looker.LookerDashboard(
            looker_host="looker.example.com",
            looker_secret="test-looker-secret",
            allowed_dashboard_ids=["1", "2"],
            allowed_embed_domains=["https://app.example.com"],
        )




@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def db_engine():
    db_uri = os.environ.get(
        "_DATABASE_TEST_URI",
        "postgresql+asyncpg://fabriciols@localhost:5432/aira_test",
    )
    engine = sqlalchemy_aio.create_async_engine(db_uri)

    # Drop and recreate tables to start fresh
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.drop_all)
        await conn.run_sync(db.Base.metadata.create_all)

    yield engine
    await engine.dispose()



@pytest_asyncio.fixture
async def session_factory(db_engine):
    factory: SessionFactory = sqlalchemy_aio.async_sessionmaker(
        bind=db_engine, expire_on_commit=False, class_=sqlalchemy_aio.AsyncSession
    )
    yield factory


@pytest.fixture
def mock_publisher():
    return MockMessagePublisher()


@pytest.fixture
def mock_gen_ai():
    return MockGenAI()


@pytest.fixture
def mock_storage():
    return MockStorage(project_id="test", storage_path="test-bucket", creds_path="")


@pytest.fixture
def mock_analytical():
    return MockAnalyticalResult()


_TEST_SECRET_MANAGER = memory.SecretManager()
_TEST_EXTERNAL_AUTH = memory.ExternalAuth()


class TestAuthAndHashingModule(injector.Module):

    @injector.provider
    @injector.singleton
    def provide_secret_manager(self) -> ports.SecretManager:
        return _TEST_SECRET_MANAGER

    @injector.provider
    @injector.singleton
    def provide_external_auth(self) -> ports.ExternalAuth:
        return _TEST_EXTERNAL_AUTH

    @injector.multiprovider
    @injector.singleton
    def provide_hashing_context(self) -> context.CryptContext:
        return context.CryptContext(schemes=["bcrypt"], deprecated="auto")


@pytest_asyncio.fixture
async def test_app(
    db_engine, mock_publisher, mock_gen_ai, mock_storage, mock_analytical
):
    # Setup dependencies injection container with in-memory database
    from api.dependencies import (
        SettingsModule,
        SQLAlchemyModule,
        SyncModule,
        UtilModule,
        TracingModule,
    )

    settings = Settings(
        {
            "project_id": "test-project",
            "bucket_path": "test-bucket",
            "kb_bucket_path": "test-kb-bucket",
            "kb_processing_topic": "kb_processing_topic",
            "env": "local",
        }
    )

    class TestSettingsModule(injector.Module):

        @injector.multiprovider
        @injector.singleton
        def provide_settings(self) -> Settings:
            return settings

    modules = (
        TestSettingsModule(),
        TestAuthAndHashingModule(),
        TestSQLAlchemyModule(db_engine),
        SQLAlchemyModule(),
        SyncModule(),
        TestGoogleModule(mock_publisher, mock_gen_ai, mock_storage, mock_analytical),
        UtilModule(),
        TracingModule(),
    )

    container = injector.Injector(modules)
    application = factory.create_app(container)

    yield application


@pytest_asyncio.fixture
async def client(test_app):
    # Override auth.get_token globally for API tests
    async def override_get_token():
        return TokenData(
            sub="00000000-0000-0000-0000-000000000000:0",
            aud="test-aud",
            exp=datetime.datetime.now(datetime.timezone.utc)
            + datetime.timedelta(days=1),
            nbf=datetime.datetime.now(datetime.timezone.utc)
            - datetime.timedelta(days=1),
            iat=datetime.datetime.now(datetime.timezone.utc),
            scopes=["admin"],
        )

    test_app.dependency_overrides[auth.get_token] = override_get_token

    async with AsyncClient(
        app=test_app, base_url="http://testserver"
    ) as async_client:
        yield async_client

    test_app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def unauthenticated_client(
    test_app: fastapi.FastAPI,
) -> collections.abc.AsyncIterator[AsyncClient]:
    saved_overrides = dict(test_app.dependency_overrides)
    test_app.dependency_overrides.clear()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=test_app),
            base_url="http://testserver",
        ) as async_client:
            yield async_client
    finally:
        test_app.dependency_overrides.update(saved_overrides)
