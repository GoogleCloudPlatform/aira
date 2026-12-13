"""Integration tests for /api/v1/admin/reference-materials CRUD, upload, and Pub/Sub."""

from __future__ import annotations

import base64
import datetime
import io
import json
import typing
import uuid

import pypdf
import pytest
from api import models
from api.adapters.memory import reference_material as memory_rm
from api.adapters.memory import unit_of_work as memory_uow
from api.typings import SessionFactory
from httpx import AsyncClient
from passlib import context


async def _create_scoped_headers(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    scopes: list[str],
) -> dict[str, str]:
    role = models.Role(
        name=f"rm-role-{uuid.uuid4().hex[:8]}",
        display_name={"en-US": "Role"},
        description={"en-US": "Role"},
        scopes=scopes,
    )
    email = f"rm-{uuid.uuid4().hex[:8]}@example.com"
    password = "Password123!"
    hash_ctx = context.CryptContext(schemes=["bcrypt"], deprecated="auto")
    async with session_factory() as session:
        session.add(role)
        await session.flush()
        user = models.User(
            external_id=None,
            customer_id=None,
            type=models.UserType.PASSWORD,
            role_id=role.id,
            name="RM User",
            email_address=email,
            state="PR",
            region="Sul",
        )
        user.set_password(password, hash_ctx)
        session.add(user)
        await session.commit()

    resp = await unauthenticated_client.post(
        "/api/v1/auth/token",
        json={"email_address": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _blank_pdf_bytes(pages: int = 2) -> bytes:
    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_reference_materials_requires_admin_auth(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    unauth = await unauthenticated_client.get("/api/v1/admin/reference-materials")
    assert unauth.status_code == 403

    student_headers = await _create_scoped_headers(
        unauthenticated_client, session_factory, ["user"]
    )
    forbidden = await unauthenticated_client.get(
        "/api/v1/admin/reference-materials", headers=student_headers
    )
    assert forbidden.status_code == 401


@pytest.mark.asyncio
async def test_reference_material_text_crud_archive_lock_and_delete(
    client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    create_res = await client.post(
        "/api/v1/admin/reference-materials/text",
        json={
            "title": "Water Cycle Guide",
            "description": "4th grade science unit",
            "extracted_text": "Evaporation turns liquid water into vapor.",
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    material_id = created["id"]
    assert created["status"] == "ready"
    assert created["source_type"] == "text"
    assert created["reference_count"] == 0
    assert created["is_content_locked"] is False
    assert "Evaporation" in created["extracted_text"]

    # List omits extracted_text and sets Cache-Control: no-store
    list_res = await client.get(
        "/api/v1/admin/reference-materials",
        params={"page_size": -1, "status": "ready", "q": "Water Cycle"},
    )
    assert list_res.status_code == 200, list_res.text
    assert list_res.headers.get("cache-control") == "no-store"
    items = list_res.json()["items"]
    match = next((it for it in items if it["id"] == material_id), None)
    assert match is not None
    assert "extracted_text" not in match

    # Text-only /view returns 400
    view_text_res = await client.get(
        f"/api/v1/admin/reference-materials/{material_id}/view"
    )
    assert view_text_res.status_code == 400

    # Edit title + extracted_text while unlocked
    patch_res = await client.patch(
        f"/api/v1/admin/reference-materials/{material_id}",
        json={
            "title": "Water Cycle Updated",
            "extracted_text": "Evaporation, condensation, and precipitation.",
        },
    )
    assert patch_res.status_code == 200, patch_res.text
    assert patch_res.json()["title"] == "Water Cycle Updated"
    assert "condensation" in patch_res.json()["extracted_text"]

    # Archive hides from active list; restore brings it back
    arch_res = await client.post(
        f"/api/v1/admin/reference-materials/{material_id}/archive"
    )
    assert arch_res.status_code == 200
    assert arch_res.json()["archived_at"] is not None

    active_list = await client.get(
        "/api/v1/admin/reference-materials",
        params={"page_size": -1, "include_archived": False},
    )
    assert all(it["id"] != material_id for it in active_list.json()["items"])

    restore_res = await client.post(
        f"/api/v1/admin/reference-materials/{material_id}/restore"
    )
    assert restore_res.status_code == 200
    assert restore_res.json()["archived_at"] is None

    # Link to an already-started exam -> content edit locked (409), delete blocked (409)
    now = datetime.datetime.now(tz=datetime.UTC)
    async with session_factory() as session:
        exam = models.Exam(
            name=f"Started-{uuid.uuid4().hex[:6]}",
            grade=models.Grades.FIRST_FUND,
            start_date=now - datetime.timedelta(hours=1),
            end_date=now + datetime.timedelta(days=2),
            questions=[
                models.Question(
                    name="specific_knowledge",
                    data="What is condensation?",
                    formatted_data="What is condensation?",
                    phrase_id="p-lock",
                    type=models.QuestionType.SPECIFIC_KNOWLEDGE,
                    theme=None,
                    order=1,
                    answers=None,
                    reference_material_id=uuid.UUID(material_id),
                )
            ],
        )
        session.add(exam)
        await session.commit()

    locked_patch = await client.patch(
        f"/api/v1/admin/reference-materials/{material_id}",
        json={"extracted_text": "Attempted post-start overwrite of content."},
    )
    assert locked_patch.status_code == 409
    assert locked_patch.json()["code"] == "reference_material_locked"

    # Title-only edit still succeeds even when content is locked
    title_patch = await client.patch(
        f"/api/v1/admin/reference-materials/{material_id}",
        json={"title": "Water Cycle Final Title"},
    )
    assert title_patch.status_code == 200

    # Hard delete blocked while referenced
    del_in_use = await client.delete(f"/api/v1/admin/reference-materials/{material_id}")
    assert del_in_use.status_code == 409
    assert del_in_use.json()["code"] == "reference_material_in_use"

    # Unreferenced material deletes cleanly (204)
    unused_res = await client.post(
        "/api/v1/admin/reference-materials/text",
        json={
            "title": "Temporary Material",
            "extracted_text": "Temporary content long enough to validate.",
        },
    )
    unused_id = unused_res.json()["id"]
    del_ok = await client.delete(f"/api/v1/admin/reference-materials/{unused_id}")
    assert del_ok.status_code == 204
    missing = await client.get(f"/api/v1/admin/reference-materials/{unused_id}")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_reference_material_upload_sync_html_and_xss_safe_view(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from conftest import MockStorage  # type: ignore[import-not-found]

    html_bytes = (
        b"<html><head><script>alert(1)</script></head>"
        b"<body><h1>Ecosystems</h1>"
        b"<p>Producers make food using sunlight.</p></body></html>"
    )

    async def _fake_prefix(
        self: MockStorage, path: str, max_bytes: int = 8192
    ) -> bytes:
        del self, path
        return html_bytes[:max_bytes]

    async def _fake_download(self: MockStorage, uri: str, file_name: str) -> str:
        del self, uri
        out = f"/tmp/{file_name}"
        with open(out, "wb") as f:
            f.write(html_bytes)
        return out

    monkeypatch.setattr(MockStorage, "read_blob_prefix", _fake_prefix)
    monkeypatch.setattr(MockStorage, "download", _fake_download)

    # Unsupported extension -> 400
    bad_res = await client.post(
        "/api/v1/admin/reference-materials/register-upload",
        json={
            "title": "Bad File",
            "filename": "malware.exe",
            "content_type": "application/x-msdownload",
            "size_bytes": 100,
        },
    )
    assert bad_res.status_code == 400
    assert bad_res.json()["code"] == "unsupported_reference_material_format"

    reg_res = await client.post(
        "/api/v1/admin/reference-materials/register-upload",
        json={
            "title": "Ecosystems Page",
            "filename": 'lesson "1".html',
            "content_type": "text/html",
            "size_bytes": len(html_bytes),
        },
    )
    assert reg_res.status_code == 201, reg_res.text
    reg_body = reg_res.json()
    material_id = reg_body["id"]
    assert reg_body["content_type"] == "text/html"
    assert reg_body["status"] == "registering"

    confirm_res = await client.post(
        f"/api/v1/admin/reference-materials/{material_id}/confirm-upload"
    )
    assert confirm_res.status_code == 200, confirm_res.text
    confirmed = confirm_res.json()
    assert confirmed["status"] == "ready"
    assert "Producers make food using sunlight." in confirmed["extracted_text"]
    assert "alert" not in confirmed["extracted_text"]

    # Signed GET /view enforces attachment + text/plain for HTML uploads
    captured_opts: list[dict[str, typing.Any]] = []
    orig_gen = MockStorage.generate_signed_url

    async def _spy_signed_url(
        self: MockStorage,
        path: str,
        mimetype: str,
        method: str = "PUT",
        response_disposition: str | None = None,
        response_type: str | None = None,
    ) -> str:
        captured_opts.append(
            {
                "path": path,
                "method": method,
                "response_disposition": response_disposition,
                "response_type": response_type,
            }
        )
        res: str = await orig_gen(
            self, path, mimetype, method, response_disposition, response_type
        )
        return res

    monkeypatch.setattr(MockStorage, "generate_signed_url", _spy_signed_url)
    view_res = await client.get(f"/api/v1/admin/reference-materials/{material_id}/view")
    assert view_res.status_code == 200
    assert view_res.headers.get("cache-control") == "no-store"
    assert len(captured_opts) == 1
    assert captured_opts[0]["method"] == "GET"
    assert captured_opts[0]["response_type"] == "text/plain"
    disp = str(captured_opts[0]["response_disposition"])
    assert disp.startswith('attachment; filename="')
    assert disp.count('"') == 2


@pytest.mark.asyncio
async def test_scanned_pdf_async_ocr_pubsub_and_retry(
    test_app: typing.Any,
    client: AsyncClient,
    session_factory: SessionFactory,
    mock_publisher: typing.Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.helpers import auth as auth_helper
    from conftest import MockStorage

    blank_pdf = _blank_pdf_bytes(pages=2)

    async def _fake_prefix(
        self: MockStorage, path: str, max_bytes: int = 8192
    ) -> bytes:
        del self, path
        return blank_pdf[:max_bytes]

    async def _fake_download(self: MockStorage, uri: str, file_name: str) -> str:
        del self, uri
        out = f"/tmp/{file_name}"
        with open(out, "wb") as f:
            f.write(blank_pdf)
        return out

    monkeypatch.setattr(MockStorage, "read_blob_prefix", _fake_prefix)
    monkeypatch.setattr(MockStorage, "download", _fake_download)

    reg_res = await client.post(
        "/api/v1/admin/reference-materials/register-upload",
        json={
            "title": "Scanned Textbook",
            "filename": "scan.pdf",
            "content_type": "application/pdf",
            "size_bytes": len(blank_pdf),
        },
    )
    assert reg_res.status_code == 201
    material_id = reg_res.json()["id"]

    mock_publisher.published.clear()
    confirm_res = await client.post(
        f"/api/v1/admin/reference-materials/{material_id}/confirm-upload"
    )
    assert confirm_res.status_code == 200, confirm_res.text
    assert confirm_res.json()["status"] == "processing"
    assert len(mock_publisher.published) == 1

    # Simulate OIDC-verified Pub/Sub push delivery
    async def _allow_pubsub() -> None:
        return None

    test_app.dependency_overrides[auth_helper.validate_pubsub_token] = _allow_pubsub
    try:
        payload_b64 = base64.b64encode(
            json.dumps(
                {"job_type": "reference_material", "material_id": material_id}
            ).encode("utf-8")
        ).decode("ascii")
        push_res = await client.post(
            "/api/v1/admin/knowledge-base/process-message",
            json={
                "message": {"data": payload_b64, "messageId": "m-1"},
                "subscription": "projects/test/subscriptions/kb_processing_subs",
            },
        )
        assert push_res.status_code == 200, push_res.text
    finally:
        test_app.dependency_overrides.pop(auth_helper.validate_pubsub_token, None)

    detail_res = await client.get(f"/api/v1/admin/reference-materials/{material_id}")
    assert detail_res.status_code == 200
    assert detail_res.json()["status"] == "ready"
    assert "Mocked OCR" in detail_res.json()["extracted_text"]

    # Retry on a ready material returns 409; retry on a failed material re-dispatches
    retry_ready = await client.post(
        f"/api/v1/admin/reference-materials/{material_id}/retry"
    )
    assert retry_ready.status_code == 409
    assert retry_ready.json()["code"] == "reference_material_invalid_state"

    async with session_factory() as session:
        row = await session.get(models.ReferenceMaterial, uuid.UUID(material_id))
        assert row is not None
        row.status = models.ReferenceMaterialStatus.FAILED.value
        row.error_message = "Transient failure"
        await session.commit()

    mock_publisher.published.clear()
    retry_ok = await client.post(
        f"/api/v1/admin/reference-materials/{material_id}/retry"
    )
    assert retry_ok.status_code == 200, retry_ok.text
    assert retry_ok.json()["status"] == "processing"
    assert len(mock_publisher.published) == 1


def test_memory_reference_material_repository_and_uow() -> None:
    repo = memory_rm.ReferenceMaterialRepository()
    builder = memory_uow.UnitOfWorkBuilder(reference_material_repository=repo)
    assert builder.reference_material_repository is repo


@pytest.mark.asyncio
async def test_local_dev_async_processing_and_stale_processing_retry(  # noqa: PLR0915
    test_app: typing.Any,
    client: AsyncClient,
    session_factory: SessionFactory,
    mock_publisher: typing.Any,
    mock_gen_ai: typing.Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Local dev without Pub/Sub push runs async extraction in-process and recovers."""
    from api.domain.service.reference_material_processor import (
        ReferenceMaterialProcessorService,
    )
    from conftest import MockStorage

    blank_pdf = _blank_pdf_bytes(pages=2)

    async def _fake_prefix(
        self: MockStorage, path: str, max_bytes: int = 8192
    ) -> bytes:
        del self, path
        return blank_pdf[:max_bytes]

    async def _fake_download(self: MockStorage, uri: str, file_name: str) -> str:
        del self, uri
        out = f"/tmp/{file_name}"
        with open(out, "wb") as f:
            f.write(blank_pdf)
        return out

    monkeypatch.setattr(MockStorage, "read_blob_prefix", _fake_prefix)
    monkeypatch.setattr(MockStorage, "download", _fake_download)

    processor: ReferenceMaterialProcessorService = test_app.state.injector.get(
        ReferenceMaterialProcessorService
    )

    # 1. On Cloud Run (K_SERVICE set), local processing MUST stay disabled.
    monkeypatch.setenv("K_SERVICE", "backend")
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert processor._should_process_locally() is False

    # 2. Locally (no K_SERVICE, no pubsub SA email), auto-detect enables it.
    monkeypatch.delenv("K_SERVICE", raising=False)
    assert processor._should_process_locally() is True

    reg_res = await client.post(
        "/api/v1/admin/reference-materials/register-upload",
        json={
            "title": "Local Scanned PDF",
            "filename": "local_scan.pdf",
            "content_type": "application/pdf",
            "size_bytes": len(blank_pdf),
        },
    )
    assert reg_res.status_code == 201, reg_res.text
    material_id = reg_res.json()["id"]

    mock_publisher.published.clear()
    confirm_res = await client.post(
        f"/api/v1/admin/reference-materials/{material_id}/confirm-upload"
    )
    assert confirm_res.status_code == 200, confirm_res.text
    assert confirm_res.json()["status"] == "processing"
    # Local execution must not publish ghost jobs to remote Cloud Pub/Sub.
    assert len(mock_publisher.published) == 0

    await processor.drain_background_tasks()

    detail_res = await client.get(f"/api/v1/admin/reference-materials/{material_id}")
    assert detail_res.status_code == 200
    assert detail_res.json()["status"] == "ready"
    assert "Mocked OCR" in detail_res.json()["extracted_text"]

    # 3. Unexpected exception during local job marks row failed (never stuck).
    async def _boom_ocr(**_kwargs: typing.Any) -> str:
        raise RuntimeError("Simulated Vertex AI failure")

    monkeypatch.setattr(mock_gen_ai, "extract_text_from_media", _boom_ocr)

    reg_fail = await client.post(
        "/api/v1/admin/reference-materials/register-upload",
        json={
            "title": "Failing Local OCR",
            "filename": "fail_scan.pdf",
            "content_type": "application/pdf",
            "size_bytes": len(blank_pdf),
        },
    )
    assert reg_fail.status_code == 201
    fail_id = reg_fail.json()["id"]

    confirm_fail = await client.post(
        f"/api/v1/admin/reference-materials/{fail_id}/confirm-upload"
    )
    assert confirm_fail.status_code == 200
    await processor.drain_background_tasks()

    failed_detail = await client.get(f"/api/v1/admin/reference-materials/{fail_id}")
    assert failed_detail.status_code == 200
    assert failed_detail.json()["status"] == "failed"
    err_msg = failed_detail.json()["error_message"] or ""
    assert "Processing failed." in err_msg
    assert "RuntimeError" not in err_msg

    # 3b. Query/body boundary hardening & registering /view rejection
    bad_page = await client.get(
        "/api/v1/admin/reference-materials", params={"page": 99999999}
    )
    assert bad_page.status_code == 422
    bad_status = await client.get(
        "/api/v1/admin/reference-materials", params={"status": "not_a_status"}
    )
    assert bad_status.status_code == 422
    extra_field = await client.post(
        "/api/v1/admin/reference-materials/text",
        json={
            "title": "Extra Test",
            "extracted_text": "Valid educational text for testing extra fields.",
            "unexpected": True,
        },
    )
    assert extra_field.status_code == 422

    reg_unconfirmed = await client.post(
        "/api/v1/admin/reference-materials/register-upload",
        json={
            "title": "Unconfirmed PDF",
            "filename": "unconfirmed.pdf",
            "content_type": "application/pdf",
            "size_bytes": len(blank_pdf),
        },
    )
    assert reg_unconfirmed.status_code == 201
    unconf_id = reg_unconfirmed.json()["id"]
    view_unconf = await client.get(
        f"/api/v1/admin/reference-materials/{unconf_id}/view"
    )
    assert view_unconf.status_code == 409
    assert view_unconf.json()["code"] == "reference_material_invalid_state"

    stray_gen = await client.post(
        "/api/v1/processor/generate_question",
        json={
            "question_type": "understanding_check",
            "grade": models.Grades.SECOND_FUND.value,
            "reference_material_id": material_id,
        },
    )
    assert stray_gen.status_code == 422
    assert stray_gen.json()["code"] == "reference_material_invalid_for_question_type"

    # 4. Stale 'processing' material (>2 min old) can be retried; fresh cannot.
    async with session_factory() as session:
        row = await session.get(models.ReferenceMaterial, uuid.UUID(fail_id))
        assert row is not None
        row.status = models.ReferenceMaterialStatus.PROCESSING.value
        row.updated_at = datetime.datetime.now(tz=datetime.UTC)
        await session.commit()

    fresh_retry = await client.post(
        f"/api/v1/admin/reference-materials/{fail_id}/retry"
    )
    assert fresh_retry.status_code == 409
    assert fresh_retry.json()["code"] == "reference_material_invalid_state"

    async with session_factory() as session:
        row = await session.get(models.ReferenceMaterial, uuid.UUID(fail_id))
        assert row is not None
        row.updated_at = datetime.datetime.now(tz=datetime.UTC) - datetime.timedelta(
            minutes=5
        )
        await session.commit()

    stale_retry = await client.post(
        f"/api/v1/admin/reference-materials/{fail_id}/retry"
    )
    assert stale_retry.status_code == 200, stale_retry.text
    await processor.drain_background_tasks()

