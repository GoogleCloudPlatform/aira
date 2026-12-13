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


@pytest.mark.asyncio
async def test_multiple_choice_records_to_bigquery_and_checks_wrong_options(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """MULTIPLE_CHOICE writes accuracy + BigQuery row and fails when wrong chosen."""
    org, group = await _create_org_and_group(
        session_factory, models.Grades.FOURTH_FUND, label="mc-bq"
    )
    student_ok, pw_ok = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group],
        organizations=[org],
        name="MC Good Student",
    )
    student_bad, pw_bad = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group],
        organizations=[org],
        name="MC Mixed Student",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    question = models.Question(
        name="MC Science",
        type=models.QuestionType.MULTIPLE_CHOICE,
        theme=None,
        phrase_id="",
        data="Qual planeta é o terceiro a partir do Sol?",
        formatted_data="Qual planeta é o terceiro a partir do Sol?",
        order=1,
        answers=[
            {"answer": "Terra", "is_correct": True},
            {"answer": "Marte", "is_correct": False},
        ],
    )
    exam = models.Exam(
        name=f"MC-BQ-{uuid.uuid4().hex[:6]}",
        start_date=now - datetime.timedelta(hours=1),
        end_date=now + datetime.timedelta(days=1),
        grade=models.Grades.FOURTH_FUND,
        questions=[question],
    )
    async with session_factory() as session:
        session.add(exam)
        await session.commit()

    before_count = len(mock_analytical.saved)
    tok_ok = await _login(unauthenticated_client, student_ok.email_address, pw_ok)
    resp_ok = await unauthenticated_client.post(
        f"/api/v1/users/{student_ok.id}/exams/{exam.id}/questions/{question.id}",
        headers={"Authorization": f"Bearer {tok_ok}"},
        json={"answers": ["Terra"]},
    )
    assert resp_ok.status_code == 201, resp_ok.text

    tok_bad = await _login(unauthenticated_client, student_bad.email_address, pw_bad)
    resp_bad = await unauthenticated_client.post(
        f"/api/v1/users/{student_bad.id}/exams/{exam.id}/questions/{question.id}",
        headers={"Authorization": f"Bearer {tok_bad}"},
        json={"answers": ["Terra", "Marte"]},
    )
    assert resp_bad.status_code == 201, resp_bad.text

    assert len(mock_analytical.saved) == before_count + 2
    saved_ok = mock_analytical.saved[before_count]
    saved_bad = mock_analytical.saved[before_count + 1]

    assert saved_ok.question_type == models.QuestionType.MULTIPLE_CHOICE.value
    assert saved_ok.question_name == "MC Science"
    assert saved_ok.ai_is_correct is True
    assert saved_ok.question_amount_words == 1
    assert saved_ok.response_amount_hits == 1
    assert saved_ok.total_accuracy == 1.0
    assert saved_ok.user_accuracy == 1.0
    assert saved_ok.result_uuid is not None
    assert saved_ok.synced_at is not None

    assert saved_bad.ai_is_correct is False
    assert saved_bad.question_type == models.QuestionType.MULTIPLE_CHOICE.value


@pytest.mark.asyncio
async def test_legacy_users_dashboard_fail_closed_teacher_student_and_extra_cols(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """Legacy /users/dashboard isolates teachers/students and tolerates extra cols."""
    org_a, grp_a = await _create_org_and_group(
        session_factory, models.Grades.FIFTH_FUND, label="leg-a"
    )
    org_b, grp_b = await _create_org_and_group(
        session_factory, models.Grades.FIFTH_FUND, label="leg-b"
    )
    teacher_a, teacher_a_pw = await _create_user_with_scopes(
        session_factory,
        ["dashboard.viewer", "exam.list"],
        groups=[grp_a],
        organizations=[org_a],
        name="Teacher A",
    )
    teacher_empty, teacher_empty_pw = await _create_user_with_scopes(
        session_factory,
        ["dashboard.viewer", "exam.list"],
        groups=[],
        organizations=[org_a],
        name="Teacher No Class",
    )
    student_a1, student_a1_pw = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[grp_a],
        organizations=[org_a],
        name="Student A1",
    )
    student_a2, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[grp_a],
        organizations=[org_a],
        name="Student A2",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    exam_id = uuid.uuid4()
    for stu, org, grp in (
        (student_a1, org_a, grp_a),
        (student_a2, org_a, grp_a),
    ):
        mock_analytical.rows.append(
            {
                "school_uuid": str(org.id),
                "school_name": org.name,
                "school_city": org.city,
                "school_state": org.state,
                "school_region": org.region,
                "school_county": "ExtraCountyCol",
                "class_uuid": str(grp.id),
                "class_name": grp.name,
                "class_grade": models.Grades.FIFTH_FUND.value,
                "student_uuid": str(stu.id),
                "student_customer_id": None,
                "student_name": stu.name,
                "exam_uuid": str(exam_id),
                "exam_name": "Legacy Exam",
                "exam_grade": models.Grades.FIFTH_FUND.value,
                "exam_start_date": now.isoformat(),
                "exam_end_date": (now + datetime.timedelta(days=1)).isoformat(),
                "question_uuid": str(uuid.uuid4()),
                "question_words": ["casa"],
                "question_amount_words": 1,
                "response_words": ["casa"],
                "response_amount_hits": 1,
                "response_timestamp": now.isoformat(),
                "user_rating": models.UserRating.FLUENT.value,
            }
        )

    # Teacher A passing hostile org_b/grp_b must fail closed with []
    tok_ta = await _login(
        unauthenticated_client, teacher_a.email_address, teacher_a_pw
    )
    hostile = await unauthenticated_client.get(
        "/api/v1/users/dashboard",
        params={"organizations": [str(org_b.id)], "groups": [str(grp_b.id)]},
        headers={"Authorization": f"Bearer {tok_ta}"},
    )
    assert hostile.status_code == 200
    assert hostile.json() == []

    # Teacher A without hostile filters gets class A rows cleanly despite school_county
    ok_ta = await unauthenticated_client.get(
        "/api/v1/users/dashboard",
        headers={"Authorization": f"Bearer {tok_ta}"},
    )
    assert ok_ta.status_code == 200
    assert {r["student_uuid"] for r in ok_ta.json()} == {
        str(student_a1.id),
        str(student_a2.id),
    }

    # Teacher with 0 assigned classes fails closed with []
    tok_empty = await _login(
        unauthenticated_client, teacher_empty.email_address, teacher_empty_pw
    )
    empty_resp = await unauthenticated_client.get(
        "/api/v1/users/dashboard",
        headers={"Authorization": f"Bearer {tok_empty}"},
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json() == []

    # Student A1 only sees own rows (never Student A2)
    tok_s1 = await _login(
        unauthenticated_client, student_a1.email_address, student_a1_pw
    )
    stu_resp = await unauthenticated_client.get(
        "/api/v1/users/dashboard",
        headers={"Authorization": f"Bearer {tok_s1}"},
    )
    assert stu_resp.status_code == 200
    assert [r["student_uuid"] for r in stu_resp.json()] == [str(student_a1.id)]


@pytest.mark.asyncio
async def test_admin_can_drill_down_into_student_exam_results(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Admin (with groups=[]) can access student exam-results list and detail."""
    org, group = await _create_org_and_group(
        session_factory, models.Grades.SIXTH_FUND, label="adm-drill"
    )
    admin, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], groups=[], organizations=[], name="Drill Admin"
    )
    student, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group],
        organizations=[org],
        name="Drill Student",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    question = models.Question(
        name="Words Q1",
        type=models.QuestionType.WORDS,
        theme=None,
        phrase_id="p-1",
        data="sol mar",
        formatted_data="sol mar",
        order=1,
        answers=[],
    )
    exam = models.Exam(
        name=f"AdmDrill-{uuid.uuid4().hex[:6]}",
        start_date=now - datetime.timedelta(days=1),
        end_date=now + datetime.timedelta(days=1),
        grade=models.Grades.SIXTH_FUND,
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
                user_rating=models.UserRating.FLUENT,
                ai_exam_feedback="Excelente!",
            )
        )
        euq = models.ExamUserQuestion(
            user_id=student.id,
            exam_id=exam.id,
            question_id=question.id,
            group_id=group.id,
            organization_id=org.id,
            result=["sol", "mar"],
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

    admin_tok = await _login(unauthenticated_client, admin.email_address, admin_pw)
    list_resp = await unauthenticated_client.get(
        f"/api/v1/users/{student.id}/exams-results",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert list_resp.status_code == 200, list_resp.text
    assert any(item["id"] == str(exam.id) for item in list_resp.json())

    detail_resp = await unauthenticated_client.get(
        f"/api/v1/exams/{exam.id}/users/{student.id}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert detail_resp.status_code == 200, detail_resp.text
    assert detail_resp.json()["id"] == str(exam.id)


@pytest.mark.asyncio
async def test_dashboard_v2_rbac_isolation_filters_and_csv_export(  # noqa: PLR0915
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """Verify Admin, Teacher, and Student isolation, repeated filters & CSV export."""
    org_a, group_a = await _create_org_and_group(
        session_factory, models.Grades.FIFTH_FUND, label="v2-a"
    )
    org_b, group_b = await _create_org_and_group(
        session_factory, models.Grades.SIXTH_FUND, label="v2-b"
    )

    admin, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="V2 Admin"
    )
    teacher_a, teacher_a_pw = await _create_user_with_scopes(
        session_factory,
        ["exam.list", "dashboard.viewer"],
        groups=[group_a],
        organizations=[org_a],
        name="V2 Teacher A",
    )
    teacher_empty, teacher_empty_pw = await _create_user_with_scopes(
        session_factory,
        ["exam.list", "dashboard.viewer"],
        name="V2 Teacher Empty",
    )
    student_a, student_a_pw = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group_a],
        organizations=[org_a],
        name="=CMD|' /C calc'!A0",
    )
    student_b, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group_b],
        organizations=[org_b],
        name="Student Beta",
    )
    student_zero, student_zero_pw = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group_a],
        organizations=[org_a],
        name="Student Zero Rows",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    exam_a_id = str(uuid.uuid4())
    exam_b_id = str(uuid.uuid4())
    mock_analytical.rows.clear()
    mock_analytical.rows.extend(
        [
            {
                "school_uuid": str(org_a.id),
                "school_name": org_a.name,
                "class_uuid": str(group_a.id),
                "class_name": group_a.name,
                "class_grade": models.Grades.FIFTH_FUND.value,
                "student_uuid": str(student_a.id),
                "student_name": student_a.name,
                "exam_uuid": exam_a_id,
                "exam_name": "V2 Fluency + Comp",
                "exam_grade": models.Grades.FIFTH_FUND.value,
                "exam_start_date": now - datetime.timedelta(days=1),
                "exam_end_date": now + datetime.timedelta(days=1),
                "question_uuid": str(uuid.uuid4()),
                "question_words": ["sol", "mar", "lua", "céu"],
                "question_amount_words": 4,
                "response_words": ["sol", "mar"],
                "response_amount_hits": 2,
                "response_timestamp": now - datetime.timedelta(minutes=2),
                "user_rating": "Pré-leitor 2",
                "result_uuid": str(uuid.uuid4()),
                "question_type": "words",
                "question_name": "Fluency Q1",
                "ai_is_correct": None,
                "ai_feedback": None,
                "user_accuracy": 0.5,
                "total_accuracy": 0.5,
                "exam_user_status": "finished",
                "synced_at": now,
            },
            {
                "school_uuid": str(org_a.id),
                "school_name": org_a.name,
                "class_uuid": str(group_a.id),
                "class_name": group_a.name,
                "class_grade": models.Grades.FIFTH_FUND.value,
                "student_uuid": str(student_a.id),
                "student_name": student_a.name,
                "exam_uuid": exam_a_id,
                "exam_name": "V2 Fluency + Comp",
                "exam_grade": models.Grades.FIFTH_FUND.value,
                "exam_start_date": now - datetime.timedelta(days=1),
                "exam_end_date": now + datetime.timedelta(days=1),
                "question_uuid": str(uuid.uuid4()),
                "question_words": ["Resposta"],
                "question_amount_words": 1,
                "response_words": ["Resposta"],
                "response_amount_hits": 1,
                "response_timestamp": now - datetime.timedelta(minutes=1),
                "user_rating": "Pré-leitor 2",
                "result_uuid": str(uuid.uuid4()),
                "question_type": "understanding_check",
                "question_name": "Understanding Q2",
                "ai_is_correct": True,
                "ai_feedback": "Boa resposta!",
                "user_accuracy": 1.0,
                "total_accuracy": 1.0,
                "exam_user_status": "finished",
                "synced_at": now,
            },
            {
                "school_uuid": str(org_b.id),
                "school_name": org_b.name,
                "class_uuid": str(group_b.id),
                "class_name": group_b.name,
                "class_grade": models.Grades.SIXTH_FUND.value,
                "student_uuid": str(student_b.id),
                "student_name": student_b.name,
                "exam_uuid": exam_b_id,
                "exam_name": "V2 School B Exam",
                "exam_grade": models.Grades.SIXTH_FUND.value,
                "exam_start_date": now - datetime.timedelta(days=1),
                "exam_end_date": now + datetime.timedelta(days=1),
                "question_uuid": str(uuid.uuid4()),
                "question_words": ["casa", "bola"],
                "question_amount_words": 2,
                "response_words": ["casa", "bola"],
                "response_amount_hits": 2,
                "response_timestamp": now,
                "user_rating": "Leitor Fluente",
                "result_uuid": str(uuid.uuid4()),
                "question_type": "words",
                "question_name": "School B Q1",
                "ai_is_correct": None,
                "ai_feedback": None,
                "user_accuracy": 1.0,
                "total_accuracy": 1.0,
                "exam_user_status": "finished",
                "synced_at": now,
            },
        ]
    )

    admin_tok = await _login(unauthenticated_client, admin.email_address, admin_pw)
    t_a_tok = await _login(
        unauthenticated_client, teacher_a.email_address, teacher_a_pw
    )
    t_empty_tok = await _login(
        unauthenticated_client, teacher_empty.email_address, teacher_empty_pw
    )
    s_a_tok = await _login(
        unauthenticated_client, student_a.email_address, student_a_pw
    )
    s_zero_tok = await _login(
        unauthenticated_client, student_zero.email_address, student_zero_pw
    )

    # Admin sees both schools and can filter with repeated school_ids query param
    adm_ov = await unauthenticated_client.get(
        "/api/v1/dashboard/overview",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert adm_ov.status_code == 200, adm_ov.text
    assert adm_ov.json()["role_view"] == "admin"
    assert adm_ov.json()["kpis"]["students_assessed"] == 2

    adm_filtered = await unauthenticated_client.get(
        f"/api/v1/dashboard/overview?school_ids={org_a.id}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert adm_filtered.status_code == 200, adm_filtered.text
    assert adm_filtered.json()["kpis"]["students_assessed"] == 1

    # Invalid date range returns 422 invalid_dashboard_filter
    bad_dates = await unauthenticated_client.get(
        "/api/v1/dashboard/overview?start_date=2026-12-20&end_date=2026-12-01",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert bad_dates.status_code == 422
    assert bad_dates.json()["code"] == "invalid_dashboard_filter"

    # Teacher A sees only Student A; requesting Org B fails closed to 0
    ta_ov = await unauthenticated_client.get(
        "/api/v1/dashboard/overview",
        headers={"Authorization": f"Bearer {t_a_tok}"},
    )
    assert ta_ov.status_code == 200, ta_ov.text
    assert ta_ov.json()["role_view"] == "teacher"
    assert ta_ov.json()["kpis"]["students_assessed"] == 1
    assert ta_ov.json()["kpis"]["avg_fluency_pct"] == 50.0
    assert ta_ov.json()["kpis"]["avg_comprehension_pct"] == 100.0

    ta_cross = await unauthenticated_client.get(
        f"/api/v1/dashboard/students?school_ids={org_b.id}",
        headers={"Authorization": f"Bearer {t_a_tok}"},
    )
    assert ta_cross.status_code == 200
    assert ta_cross.json()["total"] == 0

    # Teacher A cannot drill into Student B OR unknown UUID (403, no existence oracle)
    ta_detail_b = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_b.id}",
        headers={"Authorization": f"Bearer {t_a_tok}"},
    )
    assert ta_detail_b.status_code == 403

    ta_detail_unknown = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {t_a_tok}"},
    )
    assert ta_detail_unknown.status_code == 403

    # Teacher A CAN drill into Student A
    ta_detail_a = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_a.id}",
        headers={"Authorization": f"Bearer {t_a_tok}"},
    )
    assert ta_detail_a.status_code == 200, ta_detail_a.text
    assert ta_detail_a.json()["student"]["student_uuid"] == str(student_a.id)
    assert len(ta_detail_a.json()["exams"]) == 1

    # Teacher with 0 assignments fails closed
    te_ov = await unauthenticated_client.get(
        "/api/v1/dashboard/overview",
        headers={"Authorization": f"Bearer {t_empty_tok}"},
    )
    assert te_ov.status_code == 200
    assert te_ov.json()["kpis"]["students_assessed"] == 0

    # Student A sees own data only, zero peers/interventions, blocked from educator tabs
    sa_ov = await unauthenticated_client.get(
        "/api/v1/dashboard/overview",
        headers={"Authorization": f"Bearer {s_a_tok}"},
    )
    assert sa_ov.status_code == 200, sa_ov.text
    sa_body = sa_ov.json()
    assert sa_body["role_view"] == "student"
    assert sa_body["kpis"]["students_assessed"] == 1
    assert sa_body["intervention_students"] == []
    assert sa_body["filter_options"]["schools"] == []
    assert sa_body["filter_options"]["classes"] == []

    for forbidden_path in (
        "/api/v1/dashboard/students",
        "/api/v1/dashboard/exams-cohorts",
        "/api/v1/dashboard/export",
        f"/api/v1/dashboard/students/{student_b.id}",
    ):
        resp = await unauthenticated_client.get(
            forbidden_path,
            headers={"Authorization": f"Bearer {s_a_tok}"},
        )
        assert resp.status_code in {401, 403}, f"{forbidden_path} -> {resp.status_code}"

    # Student with 0 BigQuery rows receives 200 with empty exams (never 404)
    sz_detail = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_zero.id}",
        headers={"Authorization": f"Bearer {s_zero_tok}"},
    )
    assert sz_detail.status_code == 200, sz_detail.text
    assert sz_detail.json()["exams"] == []

    # Exams & cohorts endpoint
    ec_resp = await unauthenticated_client.get(
        "/api/v1/dashboard/exams-cohorts",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert ec_resp.status_code == 200, ec_resp.text
    assert len(ec_resp.json()["exams"]) == 2
    assert len(ec_resp.json()["classes"]) == 2
    assert len(ec_resp.json()["schools"]) == 2

    # CSV export includes UTF-8 BOM, security headers, and formula neutralization
    csv_resp = await unauthenticated_client.get(
        "/api/v1/dashboard/export",
        headers={"Authorization": f"Bearer {t_a_tok}"},
    )
    assert csv_resp.status_code == 200, csv_resp.text
    assert "attachment;" in csv_resp.headers.get("content-disposition", "")
    assert csv_resp.headers.get("cache-control") == "no-store"
    assert csv_resp.headers.get("x-content-type-options") == "nosniff"
    assert csv_resp.content.startswith(b"\xef\xbb\xbf")
    csv_text = csv_resp.content.decode("utf-8-sig")
    assert "'=CMD|' /C calc'!A0" in csv_text
    assert student_b.name not in csv_text


@pytest.mark.asyncio
async def test_student_detail_drill_down_gated_by_postgres_finished_result(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """BigQuery-only students/exams must not advertise dead full-result drill-downs."""
    org, group = await _create_org_and_group(
        session_factory, models.Grades.FIFTH_FUND, label="drill-gate"
    )
    admin, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Drill Gate Admin"
    )
    student_pg, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group],
        organizations=[org],
        name="PG Student",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    question = models.Question(
        name="PG Q1",
        type=models.QuestionType.WORDS,
        theme=None,
        phrase_id="",
        data="sol mar",
        formatted_data="sol mar",
        order=1,
        answers=None,
    )
    exam_pg = models.Exam(
        name=f"PG-Exam-{uuid.uuid4().hex[:6]}",
        start_date=now - datetime.timedelta(days=1),
        end_date=now + datetime.timedelta(days=1),
        grade=models.Grades.FIFTH_FUND,
        questions=[question],
    )
    async with session_factory() as session:
        session.add(exam_pg)
        await session.flush()
        session.add(
            models.ExamUser(
                exam_id=exam_pg.id,
                user_id=student_pg.id,
                status=models.ExamStatus.FINISHED,
                user_rating=models.UserRating.FLUENT,
            )
        )
        euq = models.ExamUserQuestion(
            user_id=student_pg.id,
            exam_id=exam_pg.id,
            question_id=question.id,
            group_id=group.id,
            organization_id=org.id,
            result=["sol", "mar"],
            right_count=2,
            user_accuracy=1.0,
            total_accuracy=1.0,
            audio_url="",
            ai_feedback=None,
            ai_is_correct=None,
        )
        euq.status = models.ExamStatus.FINISHED
        session.add(euq)
        await session.commit()

    orphan_student_id = str(uuid.uuid4())
    orphan_exam_id = str(uuid.uuid4())
    mock_analytical.rows.clear()
    mock_analytical.rows.extend(
        [
            {
                "school_uuid": str(org.id),
                "school_name": org.name,
                "class_uuid": str(group.id),
                "class_name": group.name,
                "class_grade": models.Grades.FIFTH_FUND.value,
                "student_uuid": orphan_student_id,
                "student_name": "BQ Only Student",
                "exam_uuid": orphan_exam_id,
                "exam_name": "Legacy BQ Exam",
                "exam_grade": models.Grades.FIFTH_FUND.value,
                "exam_start_date": now - datetime.timedelta(days=1),
                "exam_end_date": now + datetime.timedelta(days=1),
                "question_uuid": str(uuid.uuid4()),
                "question_words": ["sol", "mar"],
                "question_amount_words": 2,
                "response_words": ["sol", "mar"],
                "response_amount_hits": 2,
                "response_timestamp": now,
                "user_rating": "Leitor Fluente",
                "result_uuid": str(uuid.uuid4()),
                "question_type": "words",
                "question_name": "Legacy Q",
                "ai_is_correct": None,
                "ai_feedback": None,
                "user_accuracy": 1.0,
                "total_accuracy": 1.0,
                "exam_user_status": "finished",
                "synced_at": now,
            },
            {
                "school_uuid": str(org.id),
                "school_name": org.name,
                "class_uuid": str(group.id),
                "class_name": group.name,
                "class_grade": models.Grades.FIFTH_FUND.value,
                "student_uuid": str(student_pg.id),
                "student_name": student_pg.name,
                "exam_uuid": str(exam_pg.id),
                "exam_name": exam_pg.name,
                "exam_grade": models.Grades.FIFTH_FUND.value,
                "exam_start_date": now - datetime.timedelta(days=1),
                "exam_end_date": now + datetime.timedelta(days=1),
                "question_uuid": str(question.id),
                "question_words": ["sol", "mar"],
                "question_amount_words": 2,
                "response_words": ["sol", "mar"],
                "response_amount_hits": 2,
                "response_timestamp": now,
                "user_rating": "Leitor Fluente",
                "result_uuid": str(uuid.uuid4()),
                "question_type": "words",
                "question_name": "PG Q1",
                "ai_is_correct": None,
                "ai_feedback": None,
                "user_accuracy": 1.0,
                "total_accuracy": 1.0,
                "exam_user_status": "finished",
                "synced_at": now,
            },
        ]
    )

    admin_tok = await _login(unauthenticated_client, admin.email_address, admin_pw)

    # BigQuery-only historical student: analytics visible, dead link disabled
    orphan_resp = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{orphan_student_id}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert orphan_resp.status_code == 200, orphan_resp.text
    orphan_body = orphan_resp.json()
    assert orphan_body["can_drill_down_full_result"] is False
    assert len(orphan_body["exams"]) == 1
    assert orphan_body["exams"][0]["has_full_result"] is False

    # Student with finished PostgreSQL result: full-result drill-down enabled
    pg_resp = await unauthenticated_client.get(
        f"/api/v1/dashboard/students/{student_pg.id}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert pg_resp.status_code == 200, pg_resp.text
    pg_body = pg_resp.json()
    assert pg_body["can_drill_down_full_result"] is True
    assert len(pg_body["exams"]) == 1
    assert pg_body["exams"][0]["has_full_result"] is True


@pytest.mark.asyncio
async def test_dashboard_filter_hardening_reading_level_sort_and_legacy_bounds(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Reject unknown reading_level, avoid reflecting bad sort params, bound legacy."""
    admin, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Hardening Admin"
    )
    tok = await _login(unauthenticated_client, admin.email_address, admin_pw)
    headers = {"Authorization": f"Bearer {tok}"}

    bad_level = await unauthenticated_client.get(
        "/api/v1/dashboard/overview?reading_level=NotARealLevel", headers=headers
    )
    assert bad_level.status_code == 422
    assert bad_level.json()["code"] == "invalid_dashboard_filter"

    bad_sort = await unauthenticated_client.get(
        "/api/v1/dashboard/students?sort_by=bad_col_probe", headers=headers
    )
    assert bad_sort.status_code == 422
    assert "bad_col_probe" not in bad_sort.text

    bad_date = await unauthenticated_client.get(
        "/api/v1/dashboard/overview?end_date=9999-12-31", headers=headers
    )
    assert bad_date.status_code == 422

    bad_legacy = await unauthenticated_client.get(
        "/api/v1/users/dashboard"
        "?exam_start_date=2025-12-01T00:00:00Z&exam_end_date=2025-01-01T00:00:00Z",
        headers=headers,
    )
    assert bad_legacy.status_code == 422
