"""Integration tests for /api/v1/dashboard/settings, /reset, and /sync."""

from __future__ import annotations

import datetime
import typing
import uuid

import pytest
import sqlalchemy as sa
from api import errors, models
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
        series = models.Series(name=grade.value, code=f"S{uuid.uuid4().hex[:8]}")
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
    label: str = "sync",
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
    name: str = "Sync Test User",
) -> tuple[models.User, str]:
    role = models.Role(
        name=f"role-{uuid.uuid4()}",
        display_name={"en-US": "Role"},
        description={"en-US": "Role"},
        scopes=scopes,
    )
    email = f"sync-{uuid.uuid4()}@example.com"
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
async def test_dashboard_settings_defaults_update_validation_and_reset(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    admin, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="KPI Admin"
    )
    student, student_pw = await _create_user_with_scopes(
        session_factory, ["user"], name="KPI Student"
    )
    admin_tok = await _login(unauthenticated_client, admin.email_address, admin_pw)
    stu_tok = await _login(unauthenticated_client, student.email_address, student_pw)

    # Default read works even when table starts empty (pytest create_all)
    get_adm = await unauthenticated_client.get(
        "/api/v1/dashboard/settings",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert get_adm.status_code == 200, get_adm.text
    body = get_adm.json()
    assert body["fluency_target_pct"] == 70
    assert body["fluency_intervention_pct"] == 50
    assert body["comprehension_target_pct"] == 70
    assert body["comprehension_intervention_pct"] == 50
    assert body["intervention_reading_levels"] == [
        "Pré-leitor 1",
        "Pré-leitor 2",
        "Pré-leitor 3",
        "Pré-leitor 4",
    ]

    # Non-admin cannot update or reset
    forbid_put = await unauthenticated_client.put(
        "/api/v1/dashboard/settings",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "fluency_target_pct": 80,
            "fluency_intervention_pct": 55,
            "comprehension_target_pct": 75,
            "comprehension_intervention_pct": 45,
            "intervention_reading_levels": ["Pré-leitor 1", "Pré-leitor 2"],
        },
    )
    assert forbid_put.status_code in {401, 403}

    # Invalid range (intervention >= target) returns 422
    bad_range = await unauthenticated_client.put(
        "/api/v1/dashboard/settings",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "fluency_target_pct": 50,
            "fluency_intervention_pct": 50,
            "comprehension_target_pct": 70,
            "comprehension_intervention_pct": 50,
            "intervention_reading_levels": ["Pré-leitor 1"],
        },
    )
    assert bad_range.status_code == 422

    # Extra unknown field forbidden (Extra.forbid)
    bad_extra = await unauthenticated_client.put(
        "/api/v1/dashboard/settings",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "fluency_target_pct": 80,
            "fluency_intervention_pct": 55,
            "comprehension_target_pct": 75,
            "comprehension_intervention_pct": 45,
            "intervention_reading_levels": ["Pré-leitor 1"],
            "unexpected_field": True,
        },
    )
    assert bad_extra.status_code == 422

    # Valid update persists
    ok_put = await unauthenticated_client.put(
        "/api/v1/dashboard/settings",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "fluency_target_pct": 80,
            "fluency_intervention_pct": 55,
            "comprehension_target_pct": 75,
            "comprehension_intervention_pct": 45,
            "intervention_reading_levels": ["Pré-leitor 1", "Pré-leitor 2"],
        },
    )
    assert ok_put.status_code == 200, ok_put.text
    assert ok_put.json()["fluency_target_pct"] == 80
    assert ok_put.json()["intervention_reading_levels"] == [
        "Pré-leitor 1",
        "Pré-leitor 2",
    ]

    # Reset restores defaults
    reset_resp = await unauthenticated_client.post(
        "/api/v1/dashboard/settings/reset",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert reset_resp.status_code == 200, reset_resp.text
    assert reset_resp.json()["fluency_target_pct"] == 70
    assert reset_resp.json()["fluency_intervention_pct"] == 50


@pytest.mark.asyncio
async def test_dashboard_sync_idempotent_cooldown_and_stale_lock_recovery(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    org, group = await _create_org_and_group(
        session_factory, models.Grades.SEVENTH_FUND, label="sync-org"
    )
    admin, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Sync Admin"
    )
    student, _ = await _create_user_with_scopes(
        session_factory,
        ["user"],
        groups=[group],
        organizations=[org],
        name="Sync Student",
    )

    now = datetime.datetime.now(tz=datetime.UTC)
    q_mc = models.Question(
        name="Sync MC",
        type=models.QuestionType.MULTIPLE_CHOICE,
        theme=None,
        phrase_id="",
        data="2 + 2?",
        formatted_data="2 + 2?",
        order=1,
        answers=[{"answer": "4", "is_correct": True}],
    )
    exam = models.Exam(
        name=f"SyncExam-{uuid.uuid4().hex[:6]}",
        start_date=now - datetime.timedelta(days=1),
        end_date=now + datetime.timedelta(days=1),
        grade=models.Grades.SEVENTH_FUND,
        questions=[q_mc],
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
            )
        )
        euq = models.ExamUserQuestion(
            user_id=student.id,
            exam_id=exam.id,
            question_id=q_mc.id,
            group_id=group.id,
            organization_id=org.id,
            result=["4"],
            right_count=1,
            user_accuracy=1.0,
            total_accuracy=1.0,
            audio_url="",
            ai_feedback=None,
            ai_is_correct=True,
        )
        euq.status = models.ExamStatus.FINISHED
        session.add(euq)
        # Clear any prior sync cooldown state in singleton table
        await session.execute(sa.delete(models.DashboardSetting))
        await session.commit()

    admin_tok = await _login(unauthenticated_client, admin.email_address, admin_pw)

    # First sync reconciles finished rows
    sync_1 = await unauthenticated_client.post(
        "/api/v1/dashboard/sync",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert sync_1.status_code == 200, sync_1.text
    s1 = sync_1.json()
    assert s1["status"] == "completed"
    assert s1["synced_rows"] >= 1
    assert mock_analytical.schema_ensured is True

    # Immediate second sync hits 429 cooldown
    sync_cool = await unauthenticated_client.post(
        "/api/v1/dashboard/sync",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert sync_cool.status_code == 429
    assert sync_cool.json()["code"] == "dashboard_sync_cooldown"

    # Active running lock hits 409
    async with session_factory() as session:
        row = (
            await session.execute(
                sa.select(models.DashboardSetting).where(
                    models.DashboardSetting.id == 1
                )
            )
        ).scalar_one()
        row.last_sync_status = "running"
        row.last_sync_started_at = datetime.datetime.now(tz=datetime.UTC)
        await session.commit()

    sync_busy = await unauthenticated_client.post(
        "/api/v1/dashboard/sync",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert sync_busy.status_code == 409
    assert sync_busy.json()["code"] == "dashboard_sync_in_progress"

    # Stale running lock (>360s old) self-heals and skips already-synced rows (0 new)
    async with session_factory() as session:
        row = (
            await session.execute(
                sa.select(models.DashboardSetting).where(
                    models.DashboardSetting.id == 1
                )
            )
        ).scalar_one()
        row.last_sync_status = "running"
        row.last_sync_started_at = datetime.datetime.now(
            tz=datetime.UTC
        ) - datetime.timedelta(seconds=400)
        row.last_sync_at = datetime.datetime.now(tz=datetime.UTC) - datetime.timedelta(
            seconds=400
        )
        await session.commit()

    sync_2 = await unauthenticated_client.post(
        "/api/v1/dashboard/sync",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert sync_2.status_code == 200, sync_2.text
    assert sync_2.json()["synced_rows"] == 0
    assert sync_2.json()["skipped_rows"] >= 1


@pytest.mark.asyncio
async def test_dashboard_sync_releases_lock_on_base_error(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    mock_analytical: MockAnalyticalResult,
) -> None:
    """BaseError (DashboardQueryError) during sync must release lock as failed."""
    admin, admin_pw = await _create_user_with_scopes(
        session_factory, ["admin"], name="Sync Fail Admin"
    )
    async with session_factory() as session:
        await session.execute(sa.delete(models.DashboardSetting))
        await session.commit()

    admin_tok = await _login(unauthenticated_client, admin.email_address, admin_pw)
    orig_fp = mock_analytical.get_existing_sync_fingerprints

    async def _fail_bq() -> dict[tuple[str, str, str], tuple[typing.Any, ...]]:
        raise errors.DashboardQueryError()

    mock_analytical.get_existing_sync_fingerprints = _fail_bq  # type: ignore[method-assign]
    try:
        failed_sync = await unauthenticated_client.post(
            "/api/v1/dashboard/sync",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert failed_sync.status_code == 503
    finally:
        mock_analytical.get_existing_sync_fingerprints = orig_fp  # type: ignore[method-assign]

    async with session_factory() as session:
        row = (
            await session.execute(
                sa.select(models.DashboardSetting).where(
                    models.DashboardSetting.id == 1
                )
            )
        ).scalar_one()
        assert row.last_sync_status == "failed"
