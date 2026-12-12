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
