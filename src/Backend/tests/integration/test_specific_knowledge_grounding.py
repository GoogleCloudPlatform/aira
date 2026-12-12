"""Characterization and grounding tests for Specific Knowledge Reference Materials."""

from __future__ import annotations

import datetime
import typing
import uuid

import pytest
import sqlalchemy as sa
from api import dependencies, models
from api.typings import SessionFactory
from httpx import AsyncClient
from passlib import context


class _FakeSpeechV1:
    """Minimal stub for Speech-to-Text v1 phrase-set calls in exam CRUD."""

    def __init__(self) -> None:
        self.created_phrase_sets: list[tuple[str, list[str]]] = []
        self.deleted_phrase_sets: list[str] = []

    async def create_phrase_set(self, phrases: list[str]) -> str:
        phrase_id = f"phrase-set-{uuid.uuid4().hex[:8]}"
        self.created_phrase_sets.append((phrase_id, phrases))
        return phrase_id

    async def delete_phrase_set(self, phrase_set_id: str) -> None:
        self.deleted_phrase_sets.append(phrase_set_id)


async def _ensure_group_for_grade(
    session_factory: SessionFactory,
    grade: models.Grades = models.Grades.FIRST_FUND,
) -> tuple[uuid.UUID, uuid.UUID]:
    async with session_factory() as session:
        series = (
            await session.execute(
                sa.select(models.Series).where(models.Series.name == grade.value)
            )
        ).scalar_one_or_none()
        if series is None:
            series = models.Series(name=grade.value, code=f"S{uuid.uuid4().hex[:8]}")
            session.add(series)
            await session.flush()

        shift = (
            await session.execute(
                sa.select(models.WorkShift).where(models.WorkShift.code == "MORNING")
            )
        ).scalar_one_or_none()
        if shift is None:
            shift = models.WorkShift(name="Manhã", code="MORNING")
            session.add(shift)
            await session.flush()

        suffix = uuid.uuid4().hex[:8]
        org = models.Organization(
            customer_id=None,
            name=f"Org-{suffix}",
            region="Sul",
            city="Curitiba",
            state="PR",
        )
        session.add(org)
        await session.flush()

        group = models.Group(
            name=f"Group-{suffix}",
            customer_id=None,
            organization_id=org.id,
            series_id=series.id,
            shift_id=shift.id,
        )
        session.add(group)
        await session.commit()
        return org.id, group.id


async def _create_user_with_headers(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    scopes: list[str],
    *,
    org_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
) -> tuple[uuid.UUID, dict[str, str]]:
    role = models.Role(
        name=f"role-{uuid.uuid4().hex[:8]}",
        display_name={"en-US": "Test Role"},
        description={"en-US": "Test Role"},
        scopes=scopes,
    )
    password = "TestPassword123!"
    hash_ctx = context.CryptContext(schemes=["bcrypt"], deprecated="auto")
    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
    async with session_factory() as session:
        session.add(role)
        await session.flush()
        orgs: list[models.Organization] = []
        groups: list[models.Group] = []
        if org_id is not None:
            org = await session.get(models.Organization, org_id)
            assert org is not None
            orgs.append(org)
        if group_id is not None:
            group = await session.get(models.Group, group_id)
            assert group is not None
            groups.append(group)
        user = models.User(
            external_id=None,
            role_id=role.id,
            customer_id=None,
            type=models.UserType.PASSWORD,
            email_address=email,
            name="Test User",
            state="PR",
            region="Sul",
        )
        user.groups = groups
        user.organizations = orgs
        user.set_password(password, hash_ctx)
        session.add(user)
        await session.commit()
        user_id = user.id

    login_res = await unauthenticated_client.post(
        "/api/v1/auth/token",
        json={"email_address": email, "password": password},
    )
    assert login_res.status_code == 200, login_res.text
    token = login_res.json()["access_token"]
    return user_id, {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_characterization_specific_knowledge_exam_and_student_endpoints(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pin baseline Specific Knowledge exam GET and BOTH student endpoint shapes."""
    org_id, group_id = await _ensure_group_for_grade(
        session_factory, models.Grades.FIRST_FUND
    )
    _, admin_headers = await _create_user_with_headers(
        unauthenticated_client, session_factory, ["admin"]
    )
    student_id, student_headers = await _create_user_with_headers(
        unauthenticated_client,
        session_factory,
        ["user"],
        org_id=org_id,
        group_id=group_id,
    )
    fake_speech = _FakeSpeechV1()
    monkeypatch.setattr(
        dependencies,
        "get_speech_to_text",
        lambda *_args, **_kwargs: fake_speech,
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    async with session_factory() as session:
        legacy_exam = models.Exam(
            name=f"LegacySK-{uuid.uuid4().hex[:6]}",
            grade=models.Grades.FIRST_FUND,
            start_date=now - datetime.timedelta(hours=1),
            end_date=now + datetime.timedelta(days=5),
            questions=[
                models.Question(
                    name="specific_knowledge",
                    data="Por que a água limpa é importante?",
                    formatted_data="Por que a água limpa é importante?",
                    phrase_id="legacy-phrase-1",
                    type=models.QuestionType.SPECIFIC_KNOWLEDGE,
                    theme=models.QuestionTheme.MONICA_AGUA_BOA,
                    order=1,
                    answers=None,
                )
            ],
        )
        session.add(legacy_exam)
        await session.flush()
        exam_id = legacy_exam.id
        question_id = legacy_exam.questions[0].id
        session.add(
            models.ExamUser(
                exam_id=exam_id,
                user_id=student_id,
                status=models.ExamStatus.FINISHED,
                ai_exam_feedback="Ótimo trabalho!",
            )
        )
        euq = models.ExamUserQuestion(
            user_id=student_id,
            exam_id=exam_id,
            question_id=question_id,
            group_id=group_id,
            organization_id=org_id,
            result=["agua", "limpa"],
            right_count=2,
            user_accuracy=1.0,
            total_accuracy=1.0,
            audio_url="audio/test.wav",
            ai_feedback="Muito bem!",
            ai_is_correct=True,
        )
        euq.status = models.ExamStatus.FINISHED
        session.add(euq)
        await session.commit()

    admin_get = await unauthenticated_client.get(
        f"/api/v1/exams/{exam_id}",
        headers=admin_headers,
    )
    assert admin_get.status_code == 200, admin_get.text
    admin_body = admin_get.json()
    assert len(admin_body["questions"]) == 1
    assert admin_body["questions"][0]["type"] == "specific_knowledge"
    assert admin_body["questions"][0]["theme"] == "monica_agua_boa"

    # Pin BOTH student-accessible endpoints
    student_q_res = await unauthenticated_client.get(
        f"/api/v1/users/{student_id}/exams/{exam_id}/questions",
        headers=student_headers,
    )
    assert student_q_res.status_code == 200, student_q_res.text
    student_questions: list[dict[str, typing.Any]] = student_q_res.json()
    assert len(student_questions) == 1
    assert "reference_material_id" not in student_questions[0]
    assert "reference_material" not in student_questions[0]

    student_result_res = await unauthenticated_client.get(
        f"/api/v1/exams/{exam_id}/users/{student_id}",
        headers=student_headers,
    )
    assert student_result_res.status_code == 200, student_result_res.text
    result_body = student_result_res.json()
    assert len(result_body["questions"]) == 1
    assert "reference_material_id" not in result_body["questions"][0]
    assert "reference_material" not in result_body["questions"][0]


@pytest.mark.asyncio
async def test_characterization_generate_question_specific_knowledge_legacy_theme(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Pin baseline POST /api/v1/processor/generate_question with legacy theme."""
    unauth = await unauthenticated_client.post(
        "/api/v1/processor/generate_question",
        json={
            "question_type": "specific_knowledge",
            "question_theme": "monica_agua_boa",
            "user_input": "água",
            "grade": models.Grades.FIRST_FUND.value,
        },
    )
    assert unauth.status_code == 403

    _, admin_headers = await _create_user_with_headers(
        unauthenticated_client, session_factory, ["admin"]
    )
    res = await unauthenticated_client.post(
        "/api/v1/processor/generate_question",
        headers=admin_headers,
        json={
            "question_type": "specific_knowledge",
            "question_theme": "monica_agua_boa",
            "user_input": "água",
            "grade": models.Grades.FIRST_FUND.value,
        },
    )
    assert res.status_code == 200, res.text
    assert isinstance(res.json()["question"], str)
    assert len(res.json()["question"]) > 0


@pytest.mark.asyncio
async def test_exam_create_and_patch_enforce_reference_material_before_stt(  # noqa: PLR0915
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST/PATCH validate Specific Knowledge reference_material_id before STT calls."""
    org_id, group_id = await _ensure_group_for_grade(
        session_factory, models.Grades.SECOND_FUND
    )
    _, admin_headers = await _create_user_with_headers(
        unauthenticated_client, session_factory, ["admin"]
    )
    student_id, student_headers = await _create_user_with_headers(
        unauthenticated_client,
        session_factory,
        ["user"],
        org_id=org_id,
        group_id=group_id,
    )

    stt_invocations = 0
    fake_speech = _FakeSpeechV1()

    def _counting_stt(*_args: typing.Any, **_kwargs: typing.Any) -> _FakeSpeechV1:
        nonlocal stt_invocations
        stt_invocations += 1
        return fake_speech

    monkeypatch.setattr(dependencies, "get_speech_to_text", _counting_stt)

    now = datetime.datetime.now(tz=datetime.UTC)
    async with session_factory() as session:
        ready_mat = models.ReferenceMaterial(
            title="Biomes Lesson",
            source_type=models.ReferenceMaterialSourceType.TEXT.value,
            status=models.ReferenceMaterialStatus.READY.value,
            extracted_text="The Cerrado is a tropical savanna ecoregion in Brazil.",
        )
        processing_mat = models.ReferenceMaterial(
            title="Processing Video",
            source_type=models.ReferenceMaterialSourceType.FILE.value,
            status=models.ReferenceMaterialStatus.PROCESSING.value,
        )
        archived_mat = models.ReferenceMaterial(
            title="Archived Guide",
            source_type=models.ReferenceMaterialSourceType.TEXT.value,
            status=models.ReferenceMaterialStatus.READY.value,
            extracted_text="Archived educational text content for tests.",
            archived_at=now - datetime.timedelta(days=1),
        )
        session.add_all([ready_mat, processing_mat, archived_mat])
        await session.commit()
        ready_id = str(ready_mat.id)
        processing_id = str(processing_mat.id)
        archived_id = str(archived_mat.id)

    def _exam_body(questions: list[dict[str, typing.Any]]) -> dict[str, typing.Any]:
        return {
            "name": f"SKExam-{uuid.uuid4().hex[:6]}",
            "grade": models.Grades.SECOND_FUND.value,
            "start_date": (now + datetime.timedelta(days=2)).isoformat(),
            "end_date": (now + datetime.timedelta(days=5)).isoformat(),
            "questions": questions,
        }

    # 1. Missing reference_material_id -> 422 before STT
    missing_res = await unauthenticated_client.post(
        "/api/v1/exams",
        headers=admin_headers,
        json=_exam_body(
            [
                {
                    "name": "specific_knowledge",
                    "data": "Describe the Cerrado.",
                    "formatted_data": "Describe the Cerrado.",
                    "type": "specific_knowledge",
                    "theme": "monica_agua_boa",
                    "order": 1,
                    "answers": None,
                }
            ]
        ),
    )
    assert missing_res.status_code == 422, missing_res.text
    assert missing_res.json()["code"] == "reference_material_required"
    assert stt_invocations == 0

    # 2. Unknown UUID -> 404 before STT
    unknown_res = await unauthenticated_client.post(
        "/api/v1/exams",
        headers=admin_headers,
        json=_exam_body(
            [
                {
                    "name": "specific_knowledge",
                    "data": "Describe the Cerrado.",
                    "formatted_data": "Describe the Cerrado.",
                    "type": "specific_knowledge",
                    "theme": None,
                    "reference_material_id": str(uuid.uuid4()),
                    "order": 1,
                    "answers": None,
                }
            ]
        ),
    )
    assert unknown_res.status_code == 404
    assert unknown_res.json()["code"] == "reference_material_not_found"
    assert stt_invocations == 0

    # 3. Processing material -> 422 before STT
    unready_res = await unauthenticated_client.post(
        "/api/v1/exams",
        headers=admin_headers,
        json=_exam_body(
            [
                {
                    "name": "specific_knowledge",
                    "data": "Describe the Cerrado.",
                    "formatted_data": "Describe the Cerrado.",
                    "type": "specific_knowledge",
                    "theme": None,
                    "reference_material_id": processing_id,
                    "order": 1,
                    "answers": None,
                }
            ]
        ),
    )
    assert unready_res.status_code == 422
    assert unready_res.json()["code"] == "reference_material_not_ready"
    assert stt_invocations == 0

    # 4. Archived material on POST -> 422 before STT
    archived_res = await unauthenticated_client.post(
        "/api/v1/exams",
        headers=admin_headers,
        json=_exam_body(
            [
                {
                    "name": "specific_knowledge",
                    "data": "Describe the Cerrado.",
                    "formatted_data": "Describe the Cerrado.",
                    "type": "specific_knowledge",
                    "theme": None,
                    "reference_material_id": archived_id,
                    "order": 1,
                    "answers": None,
                }
            ]
        ),
    )
    assert archived_res.status_code == 422
    assert archived_res.json()["code"] == "reference_material_archived"
    assert stt_invocations == 0

    # 5. Non-specific_knowledge with reference_material_id -> 422 before STT
    wrong_type_res = await unauthenticated_client.post(
        "/api/v1/exams",
        headers=admin_headers,
        json=_exam_body(
            [
                {
                    "name": "words",
                    "data": "casa bola",
                    "formatted_data": "casa bola",
                    "type": "words",
                    "theme": None,
                    "reference_material_id": ready_id,
                    "order": 1,
                    "answers": None,
                }
            ]
        ),
    )
    assert wrong_type_res.status_code == 422
    assert (
        wrong_type_res.json()["code"]
        == "reference_material_invalid_for_question_type"
    )
    assert stt_invocations == 0

    # 6. Valid ready material succeeds, clears theme, and hydrates summary on POST/GET
    ok_res = await unauthenticated_client.post(
        "/api/v1/exams",
        headers=admin_headers,
        json=_exam_body(
            [
                {
                    "name": "specific_knowledge",
                    "data": "What biome is the Cerrado?",
                    "formatted_data": "What biome is the Cerrado?",
                    "type": "specific_knowledge",
                    "theme": "monica_agua_boa",
                    "reference_material_id": ready_id,
                    "order": 1,
                    "answers": None,
                }
            ]
        ),
    )
    assert ok_res.status_code == 200, ok_res.text
    created_exam = ok_res.json()
    exam_id = created_exam["id"]
    q0 = created_exam["questions"][0]
    assert q0["reference_material_id"] == ready_id
    assert q0["theme"] is None
    assert q0["reference_material"]["title"] == "Biomes Lesson"
    assert "extracted_text" not in q0["reference_material"]

    # Seed ExamUser + ExamUserQuestion and verify BOTH student endpoints hide material
    async with session_factory() as session:
        exam_row = await session.get(models.Exam, uuid.UUID(exam_id))
        assert exam_row is not None
        exam_row.start_date = now - datetime.timedelta(minutes=5)
        session.add(
            models.ExamUser(
                exam_id=exam_row.id,
                user_id=student_id,
                status=models.ExamStatus.FINISHED,
                ai_exam_feedback="Nice!",
            )
        )
        euq = models.ExamUserQuestion(
            user_id=student_id,
            exam_id=exam_row.id,
            question_id=exam_row.questions[0].id,
            group_id=group_id,
            organization_id=org_id,
            result=["savanna"],
            right_count=1,
            user_accuracy=1.0,
            total_accuracy=1.0,
            audio_url="audio/sk.wav",
            ai_feedback="Good!",
            ai_is_correct=True,
        )
        euq.status = models.ExamStatus.FINISHED
        session.add(euq)
        await session.commit()

    student_q_res = await unauthenticated_client.get(
        f"/api/v1/users/{student_id}/exams/{exam_id}/questions",
        headers=student_headers,
    )
    assert student_q_res.status_code == 200, student_q_res.text
    assert "reference_material_id" not in student_q_res.json()[0]
    assert "reference_material" not in student_q_res.json()[0]

    student_res = await unauthenticated_client.get(
        f"/api/v1/exams/{exam_id}/users/{student_id}",
        headers=student_headers,
    )
    assert student_res.status_code == 200, student_res.text
    assert "reference_material_id" not in student_res.json()["questions"][0]
    assert "reference_material" not in student_res.json()["questions"][0]


@pytest.mark.asyncio
async def test_patch_exam_multiset_preserves_legacy_and_archived_but_blocks_new(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH preserves existing legacy/archived questions but blocks adding new ones."""
    await _ensure_group_for_grade(session_factory, models.Grades.THIRD_FUND)
    _, admin_headers = await _create_user_with_headers(
        unauthenticated_client, session_factory, ["admin"]
    )
    fake_speech = _FakeSpeechV1()
    monkeypatch.setattr(
        dependencies,
        "get_speech_to_text",
        lambda *_args, **_kwargs: fake_speech,
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    async with session_factory() as session:
        archived_mat = models.ReferenceMaterial(
            title="Old Archived",
            source_type=models.ReferenceMaterialSourceType.TEXT.value,
            status=models.ReferenceMaterialStatus.READY.value,
            extracted_text="Old archived material still attached to an exam.",
            archived_at=now - datetime.timedelta(hours=2),
        )
        session.add(archived_mat)
        await session.flush()
        archived_id = str(archived_mat.id)
        exam = models.Exam(
            name=f"PatchLegacy-{uuid.uuid4().hex[:6]}",
            grade=models.Grades.THIRD_FUND,
            start_date=now + datetime.timedelta(days=3),
            end_date=now + datetime.timedelta(days=7),
            questions=[
                models.Question(
                    name="specific_knowledge",
                    data="Legacy question",
                    formatted_data="Legacy question",
                    phrase_id="p-leg",
                    type=models.QuestionType.SPECIFIC_KNOWLEDGE,
                    theme=models.QuestionTheme.MONICA_AGUA_BOA,
                    order=1,
                    answers=None,
                ),
                models.Question(
                    name="specific_knowledge",
                    data="Archived mat question",
                    formatted_data="Archived mat question",
                    phrase_id="p-arch",
                    type=models.QuestionType.SPECIFIC_KNOWLEDGE,
                    theme=None,
                    order=2,
                    answers=None,
                    reference_material_id=archived_mat.id,
                ),
            ],
        )
        session.add(exam)
        await session.commit()
        exam_id = exam.id

    # Keeping both unchanged succeeds (200)
    keep_res = await unauthenticated_client.patch(
        f"/api/v1/exams/{exam_id}",
        headers=admin_headers,
        json={
            "name": "Updated Legacy Name",
            "questions": [
                {
                    "name": "specific_knowledge",
                    "data": "Legacy question edited",
                    "formatted_data": "Legacy question edited",
                    "type": "specific_knowledge",
                    "theme": "monica_agua_boa",
                    "order": 1,
                    "answers": None,
                },
                {
                    "name": "specific_knowledge",
                    "data": "Archived mat question edited",
                    "formatted_data": "Archived mat question edited",
                    "type": "specific_knowledge",
                    "theme": None,
                    "reference_material_id": archived_id,
                    "order": 2,
                    "answers": None,
                },
            ],
        },
    )
    assert keep_res.status_code == 200, keep_res.text

    # Adding a SECOND question referencing the archived material is rejected (422)
    extra_arch = await unauthenticated_client.patch(
        f"/api/v1/exams/{exam_id}",
        headers=admin_headers,
        json={
            "questions": [
                {
                    "name": "specific_knowledge",
                    "data": "Q1",
                    "formatted_data": "Q1",
                    "type": "specific_knowledge",
                    "theme": None,
                    "reference_material_id": archived_id,
                    "order": 1,
                    "answers": None,
                },
                {
                    "name": "specific_knowledge",
                    "data": "Q2 extra archived",
                    "formatted_data": "Q2 extra archived",
                    "type": "specific_knowledge",
                    "theme": None,
                    "reference_material_id": archived_id,
                    "order": 2,
                    "answers": None,
                },
            ],
        },
    )
    assert extra_arch.status_code == 422
    assert extra_arch.json()["code"] == "reference_material_archived"


@pytest.mark.asyncio
async def test_generate_question_and_evaluate_ground_on_reference_material(  # noqa: PLR0915
    test_app: typing.Any,
    client: AsyncClient,
    session_factory: SessionFactory,
    mock_gen_ai: typing.Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """generate_question and processor/_handle ground on PostgreSQL extracted_text."""
    import base64
    import json

    from api.helpers import auth as auth_helper

    org_id, group_id = await _ensure_group_for_grade(
        session_factory, models.Grades.FOURTH_FUND
    )
    now = datetime.datetime.now(tz=datetime.UTC)
    async with session_factory() as session:
        mat = models.ReferenceMaterial(
            title="Solar Energy Facts",
            source_type=models.ReferenceMaterialSourceType.TEXT.value,
            status=models.ReferenceMaterialStatus.READY.value,
            extracted_text=(
                "Photovoltaic cells convert sunlight directly into electricity."
            ),
        )
        unready = models.ReferenceMaterial(
            title="Pending Audio",
            source_type=models.ReferenceMaterialSourceType.FILE.value,
            status=models.ReferenceMaterialStatus.PROCESSING.value,
        )
        session.add_all([mat, unready])
        await session.commit()
        mat_id = str(mat.id)
        unready_id = str(unready.id)

    # Generate with reference_material_id ONLY (no user_input!) succeeds -> 200
    mock_gen_ai.generate_question_calls.clear()
    gen_res = await client.post(
        "/api/v1/processor/generate_question",
        json={
            "question_type": "specific_knowledge",
            "reference_material_id": mat_id,
            "grade": models.Grades.FOURTH_FUND.value,
        },
    )
    assert gen_res.status_code == 200, gen_res.text
    assert len(mock_gen_ai.generate_question_calls) == 1
    assert "Photovoltaic cells" in str(
        mock_gen_ai.generate_question_calls[0]["reference_material_text"]
    )

    # Missing both material and legacy theme -> 422
    gen_missing = await client.post(
        "/api/v1/processor/generate_question",
        json={
            "question_type": "specific_knowledge",
            "grade": models.Grades.FOURTH_FUND.value,
        },
    )
    assert gen_missing.status_code == 422
    assert gen_missing.json()["code"] == "reference_material_required"

    # Unready material -> 422
    gen_unready = await client.post(
        "/api/v1/processor/generate_question",
        json={
            "question_type": "specific_knowledge",
            "reference_material_id": unready_id,
            "grade": models.Grades.FOURTH_FUND.value,
        },
    )
    assert gen_unready.status_code == 422
    assert gen_unready.json()["code"] == "reference_material_not_ready"

    # Unknown UUID -> 404
    gen_404 = await client.post(
        "/api/v1/processor/generate_question",
        json={
            "question_type": "specific_knowledge",
            "reference_material_id": str(uuid.uuid4()),
            "grade": models.Grades.FOURTH_FUND.value,
        },
    )
    assert gen_404.status_code == 404
    assert gen_404.json()["code"] == "reference_material_not_found"

    # Verify processor/_handle passes reference_material_text to evaluate_test
    role = models.Role(
        name=f"eval-student-{uuid.uuid4().hex[:6]}",
        display_name={"en-US": "Student"},
        description={"en-US": "Student"},
        scopes=["user"],
    )
    async with session_factory() as session:
        session.add(role)
        await session.flush()
        user = models.User(
            external_id=None,
            customer_id=None,
            type=models.UserType.PASSWORD,
            role_id=role.id,
            name="Eval Student",
            email_address=f"eval-{uuid.uuid4().hex[:6]}@example.com",
            state="PR",
            region="Sul",
        )
        session.add(user)
        exam = models.Exam(
            name=f"EvalExam-{uuid.uuid4().hex[:6]}",
            grade=models.Grades.FOURTH_FUND,
            start_date=now - datetime.timedelta(hours=1),
            end_date=now + datetime.timedelta(days=2),
            questions=[
                models.Question(
                    name="specific_knowledge",
                    data="How do photovoltaic cells work?",
                    formatted_data="How do photovoltaic cells work?",
                    phrase_id="p-eval",
                    type=models.QuestionType.SPECIFIC_KNOWLEDGE,
                    theme=None,
                    order=1,
                    answers=None,
                    reference_material_id=uuid.UUID(mat_id),
                )
            ],
        )
        session.add(exam)
        await session.flush()
        session.add(
            models.ExamUser(
                exam_id=exam.id,
                user_id=user.id,
                status=models.ExamStatus.IN_PROGRESS,
            )
        )
        euq = models.ExamUserQuestion(
            user_id=user.id,
            exam_id=exam.id,
            question_id=exam.questions[0].id,
            group_id=group_id,
            organization_id=org_id,
            result=[],
            right_count=0,
            user_accuracy=0.0,
            total_accuracy=0.0,
            audio_url="",
            ai_feedback=None,
            ai_is_correct=None,
        )
        session.add(euq)
        await session.commit()
        euq_id = str(euq.id)

    class _FakeSpeechV2:
        async def process(self, *_args: typing.Any, **_kwargs: typing.Any) -> str:
            return "They convert sunlight into electricity"

    monkeypatch.setattr(
        dependencies,
        "get_speech_to_text",
        lambda *_args, **_kwargs: _FakeSpeechV2(),
    )
    mock_gen_ai.evaluate_test_calls.clear()

    async def _allow_pubsub() -> None:
        return None

    test_app.dependency_overrides[auth_helper.validate_pubsub_token] = _allow_pubsub
    try:
        msg_data = base64.b64encode(
            json.dumps(
                {
                    "result_id": euq_id,
                    "phrase_set_id": "p-eval",
                    "audio": "test-bucket/audio/answer.wav",
                    "duration": 5,
                    "words": ["How", "do"],
                    "sample_rate": 16000,
                    "channels": 1,
                    "question_type": "specific_knowledge",
                    "question_theme": None,
                }
            ).encode("utf-8")
        ).decode("ascii")
        handle_res = await client.post(
            "/api/v1/processor/_handle",
            json={
                "message": {"data": msg_data, "messageId": "eval-1"},
                "subscription": "projects/test/subscriptions/processor_queue_subs",
            },
        )
        assert handle_res.status_code == 200, handle_res.text
    finally:
        test_app.dependency_overrides.pop(auth_helper.validate_pubsub_token, None)

    assert len(mock_gen_ai.evaluate_test_calls) == 1
    assert "Photovoltaic cells" in str(mock_gen_ai.evaluate_test_calls[0][4])

