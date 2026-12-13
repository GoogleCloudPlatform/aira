"""Characterization, analytics, and RBAC integration tests for the dashboard revamp."""

from __future__ import annotations

import datetime
import typing
import uuid

import pytest
import sqlalchemy as sa
from api import models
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
    grade: models.Grades = models.Grades.FIRST_FUND,
    *,
    label: str = "dash",
) -> tuple[models.Organization, models.Group]:
    series = await _get_or_create_series(session_factory, grade)
    shift = await _get_or_create_shift(session_factory)
    suffix = uuid.uuid4().hex[:8]
    org = models.Organization(
        customer_id=None,
        name=f"Org-{label}-{suffix}",
        region="Sul",
        city="Curitiba",
        state="PR",
    )
    async with session_factory() as session:
        session.add(org)
        await session.flush()
        group = models.Group(
            name=f"Group-{label}-{suffix}",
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
    name: str = "Dashboard Test User",
) -> tuple[models.User, str]:
    role = models.Role(
        name=f"role-{uuid.uuid4()}",
        display_name={"en-US": "Role"},
        description={"en-US": "Role"},
        scopes=scopes,
    )
    email = f"dash-{uuid.uuid4()}@example.com"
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
            state="PR",
            region="Sul",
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


@pytest.mark.asyncio
async def test_characterization_legacy_dashboard_requires_auth_and_allows_admin(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Pin baseline: /api/v1/users/dashboard rejects unauth and allows admin."""
    unauth = await unauthenticated_client.get("/api/v1/users/dashboard")
    assert unauth.status_code in {401, 403}

    admin_user, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Admin Baseline"
    )
    token = await _login(unauthenticated_client, admin_user.email_address, admin_pw)
    resp = await unauthenticated_client.get(
        "/api/v1/users/dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_characterization_multiple_choice_submission_marks_exam_finished(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """Pin baseline: student MULTIPLE_CHOICE submission grades and persists EUQ."""
    org, group = await _create_org_and_group(
        session_factory, models.Grades.SECOND_FUND, label="mc-char"
    )
    student, student_pw = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group],
        organizations=[org],
        name="MC Student",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    question = models.Question(
        name="MC Question 1",
        type=models.QuestionType.MULTIPLE_CHOICE,
        theme=None,
        phrase_id="",
        data="Qual a cor do céu?",
        formatted_data="Qual a cor do céu?",
        order=1,
        answers=[
            {"answer": "Azul", "is_correct": True},
            {"answer": "Verde", "is_correct": False},
        ],
    )
    exam = models.Exam(
        name=f"MC-Exam-{uuid.uuid4().hex[:6]}",
        start_date=now - datetime.timedelta(hours=1),
        end_date=now + datetime.timedelta(days=1),
        grade=models.Grades.SECOND_FUND,
        questions=[question],
    )
    async with session_factory() as session:
        session.add(exam)
        await session.commit()

    token = await _login(unauthenticated_client, student.email_address, student_pw)
    resp = await unauthenticated_client.post(
        f"/api/v1/users/{student.id}/exams/{exam.id}/questions/{question.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"answers": ["Azul"]},
    )
    assert resp.status_code == 201, resp.text

    async with session_factory() as session:
        euq = (
            await session.execute(
                sa.select(models.ExamUserQuestion).where(
                    models.ExamUserQuestion.user_id == student.id,
                    models.ExamUserQuestion.exam_id == exam.id,
                    models.ExamUserQuestion.question_id == question.id,
                )
            )
        ).unique().scalar_one()
        assert euq.status == models.ExamStatus.FINISHED
        assert euq.right_count == 1
        assert euq.ai_is_correct is True
        exam_user = (
            await session.execute(
                sa.select(models.ExamUser).where(
                    models.ExamUser.user_id == student.id,
                    models.ExamUser.exam_id == exam.id,
                )
            )
        ).scalar_one()
        assert exam_user.status == models.ExamStatus.FINISHED
    assert mock_analytical is not None


@pytest.mark.asyncio
async def test_characterization_student_and_teacher_exam_results_baseline(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Pin baseline: student and shared-group teacher can read exam results."""
    org, group = await _create_org_and_group(
        session_factory, models.Grades.THIRD_FUND, label="res-char"
    )
    student, student_pw = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group],
        organizations=[org],
        name="Result Student",
    )
    teacher, teacher_pw = await _create_user_with_scopes(
        session_factory,
        [
            "dashboard.viewer",
            "user.impersonate",
            "user.list",
            "group.list",
            "exam.list",
        ],
        groups=[group],
        organizations=[org],
        name="Result Teacher",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    question = models.Question(
        name="Words Q1",
        type=models.QuestionType.WORDS,
        theme=None,
        phrase_id="phrase-1",
        data="casa bola",
        formatted_data="casa bola",
        order=1,
        answers=[],
    )
    exam = models.Exam(
        name=f"Res-Exam-{uuid.uuid4().hex[:6]}",
        start_date=now - datetime.timedelta(days=1),
        end_date=now + datetime.timedelta(days=2),
        grade=models.Grades.THIRD_FUND,
        questions=[question],
    )
    async with session_factory() as session:
        session.add(exam)
        await session.flush()
        session.add(
            models.ExamUser(
                exam_id=exam.id,
                user_id=student.id,
                status=models.ExamStatus.FINISHED,
                user_rating=models.UserRating.READER,
                ai_exam_feedback="Bom trabalho!",
            )
        )
        euq = models.ExamUserQuestion(
            user_id=student.id,
            exam_id=exam.id,
            question_id=question.id,
            group_id=group.id,
            organization_id=org.id,
            result=["casa", "bola"],
            right_count=2,
            user_accuracy=1.0,
            total_accuracy=1.0,
            audio_url="https://storage.googleapis.com/test-bucket/a.wav",
            ai_feedback=None,
            ai_is_correct=None,
        )
        euq.status = models.ExamStatus.FINISHED
        session.add(euq)
        await session.commit()

    student_token = await _login(
        unauthenticated_client, student.email_address, student_pw
    )
    teacher_token = await _login(
        unauthenticated_client, teacher.email_address, teacher_pw
    )

    for token in (student_token, teacher_token):
        list_resp = await unauthenticated_client.get(
            f"/api/v1/users/{student.id}/exams-results",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert list_resp.status_code == 200
        assert any(item["id"] == str(exam.id) for item in list_resp.json())

        detail_resp = await unauthenticated_client.get(
            f"/api/v1/exams/{exam.id}/users/{student.id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert detail_resp.status_code == 200
        assert detail_resp.json()["id"] == str(exam.id)
