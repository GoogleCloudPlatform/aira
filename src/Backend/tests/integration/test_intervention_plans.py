"""Characterization and integration tests for Pedagogical Intervention Plans."""

from __future__ import annotations

import datetime
import typing
import uuid

import pytest
import sqlalchemy as sa
from api import models
from api.helpers import schemas as helper_schemas
from api.typings import SessionFactory
from httpx import AsyncClient
from passlib import context

if typing.TYPE_CHECKING:
    from tests.conftest import MockAnalyticalResult


async def _get_or_create_series(
    session_factory: SessionFactory, grade: models.Grades
) -> models.Series:
    async with session_factory() as session:
        existing = (
            await session.execute(
                sa.select(models.Series).where(models.Series.name == grade.value)
            )
        ).scalar_one_or_none()
        if existing:
            return existing
        series = models.Series(
            name=grade.value,
            code=f"S{uuid.uuid4().hex[:8]}",
        )
        session.add(series)
        await session.commit()
        return series


async def _get_or_create_shift(session_factory: SessionFactory) -> models.WorkShift:
    async with session_factory() as session:
        existing = (
            await session.execute(
                sa.select(models.WorkShift).where(models.WorkShift.name == "Manhã")
            )
        ).scalar_one_or_none()
        if existing:
            return existing
        shift = models.WorkShift(name="Manhã", code="MORNING")
        session.add(shift)
        await session.commit()
        return shift


async def _create_org_and_group(
    session_factory: SessionFactory,
    grade: models.Grades = models.Grades.SECOND_FUND,
    *,
    label: str = "plan",
) -> tuple[models.Organization, models.Group]:
    series = await _get_or_create_series(session_factory, grade)
    shift = await _get_or_create_shift(session_factory)
    suffix = uuid.uuid4().hex[:8]
    org = models.Organization(
        customer_id=None,
        name=f"Org-{label}-{suffix}",
        region="Sudeste",
        city="Juiz de Fora",
        state="MG",
    )
    async with session_factory() as session:
        session.add(org)
        await session.flush()
        group = models.Group(
            name=f"Turma-{label}-{suffix}",
            customer_id=None,
            organization_id=org.id,
            series_id=series.id,
            shift_id=shift.id,
        )
        session.add(group)
        await session.commit()
    return org, group


async def _create_user_with_scopes(
    session_factory: SessionFactory,
    scopes: list[str],
    *,
    groups: list[models.Group] | None = None,
    organizations: list[models.Organization] | None = None,
    name: str = "Plan Test User",
) -> tuple[models.User, str]:
    role = models.Role(
        name=f"role-plan-{uuid.uuid4()}",
        display_name={"en-US": "Role"},
        description={"en-US": "Role"},
        scopes=scopes,
    )
    email = f"plan-{uuid.uuid4()}@example.com"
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
            name=name,
            email_address=email,
            state="MG",
            region="Sudeste",
        )
        user.set_password(password, hash_ctx)
        session.add(user)
        await session.flush()

        for group in groups or []:
            session.add(models.UserGroup(user_id=user.id, group_id=group.id))
        for org in organizations or []:
            session.add(
                models.UserOrganization(user_id=user.id, organization_id=org.id)
            )
        await session.commit()

    return user, password


async def _login(client: AsyncClient, email: str, password: str) -> str:
    resp = await client.post(
        "/api/v1/auth/token",
        json={"email_address": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["access_token"])


async def _seed_student_bq_rows(
    mock_analytical: MockAnalyticalResult,
    *,
    org: models.Organization,
    group: models.Group,
    student: models.User,
    grade: str = "2º Ano",
    rating: models.UserRating = models.UserRating.PRE_READER_THREE,
    exam_id: uuid.UUID | None = None,
    timestamp: datetime.datetime | None = None,
) -> uuid.UUID:
    resolved_exam_id = exam_id or uuid.uuid4()
    ts = timestamp or datetime.datetime(2026, 11, 20, 14, 0, tzinfo=datetime.UTC)
    await mock_analytical.save(
        helper_schemas.AnalyticalResult(
            school_uuid=org.id,
            school_name=org.name,
            school_city=org.city or "Juiz de Fora",
            school_state=org.state or "MG",
            school_region=org.region or "Sudeste",
            class_uuid=group.id,
            class_name=group.name,
            class_grade=grade,
            student_uuid=student.id,
            student_name=student.name,
            student_customer_id="",
            exam_uuid=resolved_exam_id,
            exam_name="Avaliação de Fluência Diagnóstica",
            exam_grade=grade,
            exam_start_date=ts,
            exam_end_date=ts,
            question_uuid=uuid.uuid4(),
            question_words=["bola", "casa", "pato", "escola", "janela"],
            question_amount_words=5,
            response_words=["bo", "la", "ca", "pa"],
            response_amount_hits=1,
            response_timestamp=ts,
            user_rating=rating,
            result_uuid=uuid.uuid4(),
            question_type=models.QuestionType.WORDS.value,
            question_name="Leitura de Palavras",
            ai_is_correct=None,
            ai_feedback=None,
            user_accuracy=0.2,
            total_accuracy=0.2,
            exam_user_status="finished",
            synced_at=ts,
        )
    )
    await mock_analytical.save(
        helper_schemas.AnalyticalResult(
            school_uuid=org.id,
            school_name=org.name,
            school_city=org.city or "Juiz de Fora",
            school_state=org.state or "MG",
            school_region=org.region or "Sudeste",
            class_uuid=group.id,
            class_name=group.name,
            class_grade=grade,
            student_uuid=student.id,
            student_name=student.name,
            student_customer_id="",
            exam_uuid=resolved_exam_id,
            exam_name="Avaliação de Fluência Diagnóstica",
            exam_grade=grade,
            exam_start_date=ts,
            exam_end_date=ts,
            question_uuid=uuid.uuid4(),
            question_words=["Quem", "ajudou", "o", "menino"],
            question_amount_words=1,
            response_words=["não", "lembro"],
            response_amount_hits=0,
            response_timestamp=ts,
            user_rating=rating,
            result_uuid=uuid.uuid4(),
            question_type=models.QuestionType.UNDERSTANDING_CHECK.value,
            question_name="Compreensão Literal",
            ai_is_correct=False,
            ai_feedback="O estudante não identificou o personagem principal do texto.",
            user_accuracy=0.0,
            total_accuracy=0.0,
            exam_user_status="finished",
            synced_at=ts,
        )
    )
    return resolved_exam_id


@pytest.mark.asyncio
async def test_characterization_student_detail_contract_and_teacher_anti_oracle(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """Pin baseline: GET /dashboard/students/{id} schema and RBAC anti-oracle."""
    org_a, group_a = await _create_org_and_group(session_factory, label="char-a")
    org_b, group_b = await _create_org_and_group(session_factory, label="char-b")

    admin_user, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Admin Char"
    )
    teacher_a, teacher_pw = await _create_user_with_scopes(
        session_factory,
        ["dashboard.viewer", "exam.list"],
        organizations=[org_a],
        groups=[group_a],
        name="Teacher Char",
    )
    student_a, student_pw = await _create_user_with_scopes(
        session_factory,
        ["user"],
        organizations=[org_a],
        groups=[group_a],
        name="Student Char A",
    )
    student_b, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        organizations=[org_b],
        groups=[group_b],
        name="Student Char B",
    )

    await _seed_student_bq_rows(
        mock_analytical, org=org_a, group=group_a, student=student_a
    )
    await _seed_student_bq_rows(
        mock_analytical, org=org_b, group=group_b, student=student_b
    )

    admin_token = await _login(
        unauthenticated_client, admin_user.email_address, admin_pw
    )
    teacher_token = await _login(
        unauthenticated_client, teacher_a.email_address, teacher_pw
    )
    student_token = await _login(
        unauthenticated_client, student_a.email_address, student_pw
    )

    # Admin sees student detail with stable schema keys (no word arrays leaked)
    resp_admin = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_a.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp_admin.status_code == 200, resp_admin.text
    body = resp_admin.json()
    assert set(body.keys()) == {
        "student",
        "skills",
        "exams",
        "can_drill_down_full_result",
    }
    assert body["student"]["latest_rating"] == "Pré-leitor 3"
    assert len(body["exams"]) == 1
    first_q = body["exams"][0]["questions"][0]
    assert "question_words" not in first_q
    assert "response_words" not in first_q

    # Teacher sees assigned student, gets 403 (never 404) for out-of-scope/unknown UUID
    resp_teacher_ok = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_a.id}",
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert resp_teacher_ok.status_code == 200

    resp_teacher_out = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_b.id}",
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert resp_teacher_out.status_code == 403

    resp_teacher_unknown = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert resp_teacher_unknown.status_code == 403

    # Student sees self, gets 403 for peer
    resp_student_self = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_a.id}",
        headers={"Authorization": f"Bearer {student_token}"},
    )
    assert resp_student_self.status_code == 200

    resp_student_peer = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_b.id}",
        headers={"Authorization": f"Bearer {student_token}"},
    )
    assert resp_student_peer.status_code == 403


@pytest.mark.asyncio
async def test_characterization_admin_kb_view_remains_admin_only(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Pin baseline: /api/v1/admin/knowledge-base/files/{id}/view is Admin-only."""
    kb_file = models.KnowledgeBaseFile(
        filename="guia_fluencia_caed.pdf",
        file_path=f"kb-files/{uuid.uuid4()}/guide.pdf",
        content_type="application/pdf",
        size_bytes=2048,
        status="completed",
        bucket_name="aira-kb-files",
        transcription="Atividade de consciência fonológica para pré-leitores.",
        description="Guia CAED de fluência leitora.",
    )
    async with session_factory() as session:
        session.add(kb_file)
        await session.commit()

    admin_user, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Admin KB Char"
    )
    teacher_user, teacher_pw = await _create_user_with_scopes(
        session_factory, ["dashboard.viewer", "exam.list"], name="Teacher KB Char"
    )
    student_user, student_pw = await _create_user_with_scopes(
        session_factory, ["user"], name="Student KB Char"
    )

    admin_token = await _login(
        unauthenticated_client, admin_user.email_address, admin_pw
    )
    teacher_token = await _login(
        unauthenticated_client, teacher_user.email_address, teacher_pw
    )
    student_token = await _login(
        unauthenticated_client, student_user.email_address, student_pw
    )

    resp_admin = await unauthenticated_client.get(
        f"/api/v1/admin/knowledge-base/files/{kb_file.id}/view",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert resp_admin.status_code == 200
    assert "url" in resp_admin.json()

    resp_teacher = await unauthenticated_client.get(
        f"/api/v1/admin/knowledge-base/files/{kb_file.id}/view",
        headers={"Authorization": f"Bearer {teacher_token}"},
    )
    assert resp_teacher.status_code in {401, 403}

    resp_student = await unauthenticated_client.get(
        f"/api/v1/admin/knowledge-base/files/{kb_file.id}/view",
        headers={"Authorization": f"Bearer {student_token}"},
    )
    assert resp_student.status_code in {401, 403}


@pytest.mark.asyncio
async def test_intervention_plan_rbac_student_403_and_teacher_anti_oracle(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """Students receive 403 (never 401) on all 4 endpoints; Teachers get 403."""
    org_a, group_a = await _create_org_and_group(session_factory, label="rbac-a")
    org_b, group_b = await _create_org_and_group(session_factory, label="rbac-b")

    teacher_a, teacher_pw = await _create_user_with_scopes(
        session_factory,
        ["dashboard.viewer", "exam.list"],
        organizations=[org_a],
        groups=[group_a],
        name="Teacher RBAC A",
    )
    student_a, student_pw = await _create_user_with_scopes(
        session_factory,
        ["user"],
        organizations=[org_a],
        groups=[group_a],
        name="Student RBAC A",
    )
    student_b, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        organizations=[org_b],
        groups=[group_b],
        name="Student RBAC B",
    )
    await _seed_student_bq_rows(
        mock_analytical, org=org_a, group=group_a, student=student_a
    )
    await _seed_student_bq_rows(
        mock_analytical, org=org_b, group=group_b, student=student_b
    )

    teacher_token = await _login(
        unauthenticated_client, teacher_a.email_address, teacher_pw
    )
    student_token = await _login(
        unauthenticated_client, student_a.email_address, student_pw
    )

    # Student MUST receive 403 (never 401) across all 4 endpoints
    s_headers = {"Authorization": f"Bearer {student_token}"}
    r1 = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_a.id}/intervention-plan",
        headers=s_headers,
    )
    r2 = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_a.id}/intervention-plan/{uuid.uuid4()}",
        headers=s_headers,
    )
    r3 = await unauthenticated_client.post(
        f"/api/v1/dashboard/students/{student_a.id}/intervention-plan",
        json={},
        headers=s_headers,
    )
    r4 = await unauthenticated_client.get(
        f"/api/v1/dashboard/knowledge-base/files/{uuid.uuid4()}/view",
        headers=s_headers,
    )
    assert r1.status_code == 403
    assert r2.status_code == 403
    assert r3.status_code == 403
    assert r4.status_code == 403

    # Teacher gets 403 anti-oracle on out-of-scope and non-existent student UUIDs
    t_headers = {"Authorization": f"Bearer {teacher_token}"}
    for target_id in (student_b.id, uuid.uuid4()):
        resp_get = await unauthenticated_client.get(
            f"/api/v1/dashboard/students/{target_id}/intervention-plan",
            headers=t_headers,
        )
        resp_post = await unauthenticated_client.post(
            f"/api/v1/dashboard/students/{target_id}/intervention-plan",
            json={},
            headers=t_headers,
        )
        assert resp_get.status_code == 403
        assert resp_post.status_code == 403


@pytest.mark.asyncio
async def test_intervention_plan_grounded_e2e_persistence_and_zero_pii(  # noqa: PLR0915
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
    mock_gen_ai: typing.Any,
) -> None:
    """Grounded plan with page citation, zero PII, zero-BQ GET, and scope isolation."""
    org, group = await _create_org_and_group(session_factory, label="e2e")
    admin_user, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Admin E2E"
    )
    teacher_user, teacher_pw = await _create_user_with_scopes(
        session_factory,
        ["dashboard.viewer", "exam.list"],
        organizations=[org],
        groups=[group],
        name="Teacher E2E",
    )
    student, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        organizations=[org],
        groups=[group],
        name="Lucas Pereira Confidencial",
    )

    exam_id = await _seed_student_bq_rows(
        mock_analytical, org=org, group=group, student=student
    )

    kb_file = models.KnowledgeBaseFile(
        filename="manual_caed_fluencia_2ano.pdf",
        file_path=f"kb-files/{uuid.uuid4()}/manual.pdf",
        content_type="application/pdf",
        size_bytes=4096,
        status="completed",
        bucket_name="aira-kb-files",
        transcription=(
            "Para estudantes em Pré-leitor 3 que apresentam silabação, "
            "aplique oficinas de síntese silábica e consciência fonológica."
        ),
        description="Manual CAED de Fluência Leitora.",
    )
    async with session_factory() as session:
        session.add(kb_file)
        await session.flush()
        chunk = models.KnowledgeBaseChunk(
            kb_file_id=kb_file.id,
            chunk_index=0,
            excerpt_locator="Page 14",
            content=(
                "Para estudantes em Pré-leitor 3 com silabação e decodificação "
                "lenta, utilize oficinas de síntese silábica com palavras simples."
            ),
            page_number=14,
            embedding=[0.5, 0.5, 0.5, 0.5],
            embedding_model="gemini-embedding-001",
        )
        session.add(chunk)
        await session.commit()

    admin_token = await _login(
        unauthenticated_client, admin_user.email_address, admin_pw
    )
    teacher_token = await _login(
        unauthenticated_client, teacher_user.email_address, teacher_pw
    )
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    teacher_headers = {"Authorization": f"Bearer {teacher_token}"}

    # Initial GET returns 200 with latest_plan=None (never 404)
    init_resp = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student.id}/intervention-plan",
        headers=admin_headers,
    )
    assert init_resp.status_code == 200, init_resp.text
    assert init_resp.json()["latest_plan"] is None
    assert init_resp.json()["history"] == []

    # Admin generates plan (201)
    gen_resp = await unauthenticated_client.post(
        f"/api/v1/dashboard/students/{student.id}/intervention-plan",
        json={"exam_id": str(exam_id)},
        headers=admin_headers,
    )
    assert gen_resp.status_code == 201, gen_resp.text
    plan = gen_resp.json()
    assert plan["kb_grounding_status"] == "grounded"
    assert plan["model_name"] == "gemini-4-hydrogen"
    assert len(plan["plan_payload"]["references"]) == 1
    ref = plan["plan_payload"]["references"][0]
    assert ref["kb_file_id"] == str(kb_file.id)
    assert ref["filename"] == "manual_caed_fluencia_2ano.pdf"
    assert ref["page_number"] == 14
    assert ref["excerpt_locator"] == "Page 14"

    # Zero PII leaked to Gemini prompt
    last_call = mock_gen_ai.intervention_plan_calls[-1]
    prompt_blob = last_call["deficit_prompt_text"] + last_call["caed_context_text"]
    for secret in (
        "Lucas Pereira",
        "Confidencial",
        student.email_address,
        str(student.id),
        org.name,
        group.name,
    ):
        assert secret not in prompt_blob

    # Immediate repeat POST hits 429 cooldown with Retry-After header + JSON field
    cd_resp = await unauthenticated_client.post(
        f"/api/v1/dashboard/students/{student.id}/intervention-plan",
        json={},
        headers=admin_headers,
    )
    assert cd_resp.status_code == 429, cd_resp.text
    assert cd_resp.json()["code"] == "intervention_plan_cooldown"
    assert cd_resp.json()["retry_after_seconds"] >= 1
    assert int(cd_resp.headers["retry-after"]) >= 1

    # GET succeeds even when BigQuery is down (zero BigQuery RPC on GET)
    mock_analytical.fail_queries = True
    try:
        get_resp = await unauthenticated_client.get(
            f"/api/v1/dashboard/students/{student.id}/intervention-plan",
            headers=admin_headers,
        )
        assert get_resp.status_code == 200
        get_body = get_resp.json()
        assert get_body["latest_plan"]["id"] == plan["id"]
        assert get_body["filter_mismatch"] is True  # saved exam_id vs empty query
        assert len(get_body["history"]) == 1

        by_id = await unauthenticated_client.get(
            f"/api/v1/dashboard/students/{student.id}/intervention-plan/{plan['id']}",
            headers=admin_headers,
        )
        assert by_id.status_code == 200
        assert by_id.json()["id"] == plan["id"]

        # Cross-scope isolation: Teacher CANNOT see Admin's persisted plan
        teacher_get = await unauthenticated_client.get(
            f"/api/v1/dashboard/students/{student.id}/intervention-plan",
            headers=teacher_headers,
        )
        assert teacher_get.status_code == 200
        assert teacher_get.json()["latest_plan"] is None
    finally:
        mock_analytical.fail_queries = False


@pytest.mark.asyncio
async def test_intervention_plan_no_data_422_single_flight_409_and_503_unlock(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
    mock_gen_ai: typing.Any,
) -> None:
    """Verify 422 before lock, 409 single-flight, and 503 failed-lock release."""
    org, group = await _create_org_and_group(session_factory, label="locks")
    admin_user, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Admin Locks"
    )
    student_empty, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        organizations=[org],
        groups=[group],
        name="Empty Student",
    )
    student_err, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        organizations=[org],
        groups=[group],
        name="Error Student",
    )
    await _seed_student_bq_rows(
        mock_analytical, org=org, group=group, student=student_err
    )

    admin_token = await _login(
        unauthenticated_client, admin_user.email_address, admin_pw
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    # 1. Zero exams -> 422 BEFORE acquiring any DB sentinel row
    resp_422 = await unauthenticated_client.post(
        f"/api/v1/dashboard/students/{student_empty.id}/intervention-plan",
        json={},
        headers=headers,
    )
    assert resp_422.status_code == 422
    assert resp_422.json()["code"] == "intervention_plan_no_data"
    async with session_factory() as session:
        count = (
            await session.execute(
                sa.select(sa.func.count(models.StudentInterventionPlan.id)).where(
                    models.StudentInterventionPlan.student_id == student_empty.id
                )
            )
        ).scalar_one()
        assert count == 0

    # 2. Active 'generating' lock -> 409 Conflict
    async with session_factory() as session:
        session.add(
            models.StudentInterventionPlan(
                student_id=student_err.id,
                scope_key="admin",
                status="generating",
                language="pt-BR",
                kb_grounding_status="ungrounded_fallback",
                model_name="pending",
            )
        )
        await session.commit()

    resp_409 = await unauthenticated_client.post(
        f"/api/v1/dashboard/students/{student_err.id}/intervention-plan",
        json={},
        headers=headers,
    )
    assert resp_409.status_code == 409
    assert resp_409.json()["code"] == "intervention_plan_in_progress"

    # Clear lock and trigger malformed Gemini payload -> 503 + lock marked 'failed'
    async with session_factory() as session:
        await session.execute(
            sa.delete(models.StudentInterventionPlan).where(
                models.StudentInterventionPlan.student_id == student_err.id
            )
        )
        await session.commit()

    mock_gen_ai.intervention_plan_override = lambda **_kw: (
        {"invalid_key": True},
        "gemini-4-hydrogen",
    )
    try:
        resp_503 = await unauthenticated_client.post(
            f"/api/v1/dashboard/students/{student_err.id}/intervention-plan",
            json={},
            headers=headers,
        )
        assert resp_503.status_code == 503
        assert resp_503.json()["code"] == "intervention_plan_generation_error"
    finally:
        mock_gen_ai.intervention_plan_override = None

    # Verify lock was released as 'failed' so a subsequent POST succeeds (201)
    resp_retry = await unauthenticated_client.post(
        f"/api/v1/dashboard/students/{student_err.id}/intervention-plan",
        json={},
        headers=headers,
    )
    assert resp_retry.status_code == 201, resp_retry.text


@pytest.mark.asyncio
async def test_educator_kb_view_allows_teacher_and_admin_with_safe_headers(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Educator KB view returns safe V4 URL with no-store & nosniff; 404 pending."""
    completed_file = models.KnowledgeBaseFile(
        filename="guia pedagógico.pdf",
        file_path=f"kb-files/{uuid.uuid4()}/guia.pdf",
        content_type="application/pdf; charset=binary",
        size_bytes=1024,
        status="completed",
        bucket_name="aira-kb-files",
        transcription="Conteúdo pedagógico.",
    )
    pending_file = models.KnowledgeBaseFile(
        filename="pendente.pdf",
        file_path=f"kb-files/{uuid.uuid4()}/pendente.pdf",
        content_type="application/pdf",
        size_bytes=1024,
        status="processing",
        bucket_name="aira-kb-files",
    )
    async with session_factory() as session:
        session.add_all([completed_file, pending_file])
        await session.commit()

    teacher, teacher_pw = await _create_user_with_scopes(
        session_factory, ["dashboard.viewer", "exam.list"], name="Teacher KB View"
    )
    teacher_token = await _login(
        unauthenticated_client, teacher.email_address, teacher_pw
    )
    headers = {"Authorization": f"Bearer {teacher_token}"}

    resp_ok = await unauthenticated_client.get(
        f"/api/v1/dashboard/knowledge-base/files/{completed_file.id}/view",
        headers=headers,
    )
    assert resp_ok.status_code == 200, resp_ok.text
    assert resp_ok.headers.get("cache-control") == "no-store"
    assert resp_ok.headers.get("x-content-type-options") == "nosniff"
    data = resp_ok.json()
    assert data["content_type"] == "application/pdf"
    assert data["url"].startswith("https://")

    resp_pending = await unauthenticated_client.get(
        f"/api/v1/dashboard/knowledge-base/files/{pending_file.id}/view",
        headers=headers,
    )
    assert resp_pending.status_code == 404
    assert resp_pending.json()["code"] == "kb_file_unavailable"
