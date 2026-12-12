"""Characterization and feature tests for exam available grades and validation."""

from __future__ import annotations

import datetime
import typing
import uuid

import pytest
import sqlalchemy as sa
from api import dependencies, models
from api.adapters.memory import group as memory_group
from api.adapters.memory import unit_of_work as memory_uow
from api.helpers import util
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


def _sample_question_payload(
    *,
    name: str = "Q1",
    data: str = "casa bola pato",
    order: int = 1,
) -> dict[str, typing.Any]:
    return {
        "name": name,
        "data": data,
        "formatted_data": data,
        "type": models.QuestionType.WORDS.value,
        "theme": None,
        "order": order,
        "answers": None,
    }


def _sample_exam_payload(
    *,
    grade: str = models.Grades.FIRST_FUND.value,
    name: str | None = None,
    start_offset_days: int = 1,
    end_offset_days: int = 5,
    questions: list[dict[str, typing.Any]] | None = None,
) -> dict[str, typing.Any]:
    now = datetime.datetime.now(tz=datetime.UTC)
    return {
        "name": name or f"Exam-{uuid.uuid4().hex[:8]}",
        "grade": grade,
        "start_date": (now + datetime.timedelta(days=start_offset_days)).isoformat(),
        "end_date": (now + datetime.timedelta(days=end_offset_days)).isoformat(),
        "questions": (
            questions if questions is not None else [_sample_question_payload()]
        ),
    }


async def _get_or_create_series(
    session_factory: SessionFactory,
    name: str,
) -> models.Series:
    async with session_factory() as session:
        existing = (
            await session.execute(
                sa.select(models.Series).where(models.Series.name == name)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        series = models.Series(name=name, code=f"S{uuid.uuid4().hex[:8]}")
        session.add(series)
        await session.commit()
        return series


async def _get_or_create_shift(session_factory: SessionFactory) -> models.WorkShift:
    async with session_factory() as session:
        existing = (
            await session.execute(
                sa.select(models.WorkShift).where(models.WorkShift.code == "MORNING")
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        shift = models.WorkShift(name="Manhã", code="MORNING")
        session.add(shift)
        await session.commit()
        return shift


async def _create_group_for_series_name(
    session_factory: SessionFactory,
    series_name: str,
) -> models.Group:
    series = await _get_or_create_series(session_factory, series_name)
    shift = await _get_or_create_shift(session_factory)
    suffix = uuid.uuid4().hex[:8]
    org = models.Organization(
        customer_id=None,
        name=f"Org-{suffix}",
        region="Sul",
        city="Curitiba",
        state="PR",
    )
    async with session_factory() as session:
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
        return group


async def _create_auth_headers_with_scopes(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    scopes: list[str],
) -> dict[str, str]:
    role = models.Role(
        name=f"role-{uuid.uuid4().hex[:8]}",
        display_name={"en-US": "Role"},
        description={"en-US": "Role"},
        scopes=scopes,
    )
    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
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
            name="Test Auth User",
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
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_characterization_exam_create_get_and_patch_baseline(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pins baseline POST, GET /{exam_id}, and PATCH /{exam_id} behaviors."""
    fake_speech = _FakeSpeechV1()
    monkeypatch.setattr(
        dependencies,
        "get_speech_to_text",
        lambda *_args, **_kwargs: fake_speech,
    )
    await _create_group_for_series_name(
        session_factory, models.Grades.FIRST_FUND.value
    )
    admin_headers = await _create_auth_headers_with_scopes(
        unauthenticated_client, session_factory, scopes=["admin"]
    )

    # 1. POST rejects start_date > end_date with 400 start_date_error
    bad_dates_payload = _sample_exam_payload(
        grade=models.Grades.FIRST_FUND.value,
        start_offset_days=5,
        end_offset_days=1,
    )
    r_bad_dates = await unauthenticated_client.post(
        "/api/v1/exams", json=bad_dates_payload, headers=admin_headers
    )
    assert r_bad_dates.status_code == 400
    assert r_bad_dates.json()["code"] == "start_date_error"

    # 2. POST succeeds with valid payload and creates STT phrase set
    create_payload = _sample_exam_payload(grade=models.Grades.FIRST_FUND.value)
    r_create = await unauthenticated_client.post(
        "/api/v1/exams", json=create_payload, headers=admin_headers
    )
    assert r_create.status_code == 200
    created = r_create.json()
    exam_id = created["id"]
    assert created["name"] == create_payload["name"]
    assert created["grade"] == models.Grades.FIRST_FUND.value
    assert len(fake_speech.created_phrase_sets) == 1

    # 3. GET /{exam_id} returns the created exam by UUID
    r_get = await unauthenticated_client.get(
        f"/api/v1/exams/{exam_id}", headers=admin_headers
    )
    assert r_get.status_code == 200
    assert r_get.json()["id"] == exam_id
    assert r_get.json()["grade"] == models.Grades.FIRST_FUND.value

    # 4. PATCH /{exam_id} updates an editable future exam
    patch_payload = _sample_exam_payload(
        grade=models.Grades.FIRST_FUND.value,
        name=f"Updated-{uuid.uuid4().hex[:8]}",
    )
    r_patch = await unauthenticated_client.patch(
        f"/api/v1/exams/{exam_id}", json=patch_payload, headers=admin_headers
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["name"] == patch_payload["name"]

    # 5. PATCH /{exam_id} rejects an already-started exam with 400
    now = datetime.datetime.now(tz=datetime.UTC)
    started_exam = models.Exam(
        name=f"Started-{uuid.uuid4().hex[:8]}",
        questions=[],
        grade=models.Grades.FIRST_FUND,
        start_date=now - datetime.timedelta(hours=1),
        end_date=now + datetime.timedelta(days=1),
    )
    async with session_factory() as session:
        session.add(started_exam)
        await session.commit()

    r_started = await unauthenticated_client.patch(
        f"/api/v1/exams/{started_exam.id}", json=patch_payload, headers=admin_headers
    )
    assert r_started.status_code == 400
    assert r_started.json()["code"] == "cant_edit_after_start_date"


@pytest.mark.asyncio
async def test_characterization_exam_create_requires_admin_auth(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Pins existing admin-only auth enforcement on POST /api/v1/exams."""
    payload = _sample_exam_payload(grade=models.Grades.FIRST_FUND.value)

    r_unauth = await unauthenticated_client.post("/api/v1/exams", json=payload)
    assert r_unauth.status_code == 403

    headers = await _create_auth_headers_with_scopes(
        unauthenticated_client, session_factory, scopes=["exam.list"]
    )
    r_non_admin = await unauthenticated_client.post(
        "/api/v1/exams", json=payload, headers=headers
    )
    assert r_non_admin.status_code == 401


async def _clear_all_groups(session_factory: SessionFactory) -> None:
    """Clear persistent Group rows for deterministic global available-grades tests."""
    async with session_factory() as session:
        await session.execute(sa.delete(models.Group))
        await session.commit()


@pytest.mark.asyncio
async def test_available_grades_requires_admin_auth(
    unauthenticated_client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """GET /api/v1/exams/available-grades requires admin scope (403/401)."""
    r_unauth = await unauthenticated_client.get("/api/v1/exams/available-grades")
    assert r_unauth.status_code == 403

    for scope in ("exam.list", "user"):
        headers = await _create_auth_headers_with_scopes(
            unauthenticated_client, session_factory, scopes=[scope]
        )
        r_non_admin = await unauthenticated_client.get(
            "/api/v1/exams/available-grades", headers=headers
        )
        assert r_non_admin.status_code == 401


@pytest.mark.asyncio
async def test_available_grades_returns_empty_when_no_groups_exist(
    client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Returns empty list when no groups exist even if orphan Series rows exist."""
    await _clear_all_groups(session_factory)
    await _get_or_create_series(session_factory, models.Grades.FIFTH_FUND.value)

    resp = await client.get("/api/v1/exams/available-grades")
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "no-store"
    assert resp.json() == {"items": []}


@pytest.mark.asyncio
async def test_available_grades_deduplicates_filters_non_canonical_and_orders(
    client: AsyncClient,
    session_factory: SessionFactory,
) -> None:
    """Returns deduplicated canonical grades in pedagogical order, no custom series."""
    await _clear_all_groups(session_factory)
    try:
        await _create_group_for_series_name(
            session_factory, models.Grades.THIRD_HS.value
        )
        await _create_group_for_series_name(
            session_factory, models.Grades.THIRD_HS.value
        )
        await _create_group_for_series_name(
            session_factory, models.Grades.FIRST_HS.value
        )
        await _create_group_for_series_name(session_factory, "EJA Especial")
        await _create_group_for_series_name(
            session_factory, models.Grades.SECOND_FUND.value
        )
        await _create_group_for_series_name(
            session_factory, models.Grades.FIRST_FUND.value
        )

        resp = await client.get("/api/v1/exams/available-grades")
        assert resp.status_code == 200
        assert resp.json() == {
            "items": [
                models.Grades.FIRST_FUND.value,
                models.Grades.SECOND_FUND.value,
                models.Grades.FIRST_HS.value,
                models.Grades.THIRD_HS.value,
            ]
        }
    finally:
        await _clear_all_groups(session_factory)


@pytest.mark.asyncio
async def test_create_exam_rejects_grade_without_groups_before_stt(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/exams returns 422 grade_without_groups before calling STT."""
    await _clear_all_groups(session_factory)
    stt_calls: list[tuple[typing.Any, ...]] = []

    def _fail_if_stt_called(*args: typing.Any, **kwargs: typing.Any) -> typing.Any:
        stt_calls.append((args, kwargs))
        raise AssertionError("get_speech_to_text must not be called on 422 rejection")

    monkeypatch.setattr(dependencies, "get_speech_to_text", _fail_if_stt_called)

    payload = _sample_exam_payload(grade=models.Grades.FOURTH_FUND.value)
    resp = await client.post("/api/v1/exams", json=payload)
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "grade_without_groups"
    assert stt_calls == []


@pytest.mark.asyncio
async def test_patch_exam_rejects_changing_to_grade_without_groups_before_stt(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH rejects switching to a classless grade before STT and accepts active."""
    await _clear_all_groups(session_factory)
    try:
        fake_speech = _FakeSpeechV1()
        monkeypatch.setattr(
            dependencies,
            "get_speech_to_text",
            lambda *_args, **_kwargs: fake_speech,
        )
        await _create_group_for_series_name(
            session_factory, models.Grades.FIRST_FUND.value
        )
        await _create_group_for_series_name(
            session_factory, models.Grades.SECOND_FUND.value
        )

        create_payload = _sample_exam_payload(grade=models.Grades.FIRST_FUND.value)
        r_create = await client.post("/api/v1/exams", json=create_payload)
        assert r_create.status_code == 200
        exam_id = r_create.json()["id"]

        # Switch STT stub to strict fail-if-called for the rejected PATCH
        stt_calls: list[tuple[typing.Any, ...]] = []

        def _fail_if_stt_called(
            *args: typing.Any, **kwargs: typing.Any
        ) -> typing.Any:
            stt_calls.append((args, kwargs))
            raise AssertionError("get_speech_to_text must not be called on 422 PATCH")

        monkeypatch.setattr(dependencies, "get_speech_to_text", _fail_if_stt_called)

        bad_patch = _sample_exam_payload(
            grade=models.Grades.NINETH_FUND.value,
            name="Should Not Persist",
        )
        r_reject = await client.patch(f"/api/v1/exams/{exam_id}", json=bad_patch)
        assert r_reject.status_code == 422
        assert r_reject.json()["code"] == "grade_without_groups"
        assert stt_calls == []
        assert fake_speech.deleted_phrase_sets == []

        # Changing to another grade that HAS a class succeeds
        monkeypatch.setattr(
            dependencies,
            "get_speech_to_text",
            lambda *_args, **_kwargs: fake_speech,
        )
        good_patch = _sample_exam_payload(
            grade=models.Grades.SECOND_FUND.value,
            name="Moved To Second Grade",
        )
        r_ok = await client.patch(f"/api/v1/exams/{exam_id}", json=good_patch)
        assert r_ok.status_code == 200
        assert r_ok.json()["grade"] == models.Grades.SECOND_FUND.value
        assert r_ok.json()["name"] == "Moved To Second Grade"
    finally:
        await _clear_all_groups(session_factory)


@pytest.mark.asyncio
async def test_patch_exam_preserves_legacy_grade_when_unchanged_or_omitted(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PATCH allows unchanged or omitted grade even after its classes are deleted."""
    await _clear_all_groups(session_factory)
    fake_speech = _FakeSpeechV1()
    monkeypatch.setattr(
        dependencies,
        "get_speech_to_text",
        lambda *_args, **_kwargs: fake_speech,
    )
    await _create_group_for_series_name(
        session_factory, models.Grades.SIXTH_FUND.value
    )
    r_create = await client.post(
        "/api/v1/exams",
        json=_sample_exam_payload(grade=models.Grades.SIXTH_FUND.value),
    )
    assert r_create.status_code == 200
    exam_id = r_create.json()["id"]

    # Delete all groups so SIXTH_FUND is now a legacy grade with 0 classes
    await _clear_all_groups(session_factory)

    # 1. Explicit unchanged legacy grade succeeds
    r_unchanged = await client.patch(
        f"/api/v1/exams/{exam_id}",
        json=_sample_exam_payload(
            grade=models.Grades.SIXTH_FUND.value,
            name="Edited Legacy Explicit",
        ),
    )
    assert r_unchanged.status_code == 200
    assert r_unchanged.json()["grade"] == models.Grades.SIXTH_FUND.value
    assert r_unchanged.json()["name"] == "Edited Legacy Explicit"

    # 2. Omitted grade & questions succeeds without 500 or STT client call
    stt_calls: list[tuple[typing.Any, ...]] = []

    def _fail_if_stt_called(*args: typing.Any, **kwargs: typing.Any) -> typing.Any:
        stt_calls.append((args, kwargs))
        raise AssertionError("STT not needed when questions are omitted")

    monkeypatch.setattr(dependencies, "get_speech_to_text", _fail_if_stt_called)
    r_omitted = await client.patch(
        f"/api/v1/exams/{exam_id}",
        json={"name": "Edited Legacy Omitted"},
    )
    assert r_omitted.status_code == 200
    assert r_omitted.json()["grade"] == models.Grades.SIXTH_FUND.value
    assert r_omitted.json()["name"] == "Edited Legacy Omitted"
    assert len(r_omitted.json()["questions"]) == 1
    assert stt_calls == []


@pytest.mark.asyncio
async def test_memory_group_repository_has_groups_for_grade() -> None:
    """memory.GroupRepository & memory.UnitOfWorkBuilder remain concrete."""
    series = models.Series(name=models.Grades.FIRST_FUND.value, code="S1")
    group = models.Group(
        name="Turma A",
        customer_id=None,
        organization_id=uuid.uuid4(),
        series_id=series.id,
        shift_id=uuid.uuid4(),
    )
    group.series = series

    repo = memory_group.GroupRepository(items=[group])
    assert await repo.has_groups_for_grade(models.Grades.FIRST_FUND) is True
    assert await repo.has_groups_for_grade(models.Grades.SECOND_FUND) is False

    uow_builder = memory_uow.UnitOfWorkBuilder()
    async with uow_builder() as uow:
        assert (
            await uow.group_repository.has_groups_for_grade(models.Grades.FIRST_FUND)
            is False
        )


@pytest.mark.asyncio
async def test_exam_create_and_patch_date_and_input_limits_hardening(
    client: AsyncClient,
    session_factory: SessionFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies TZ-aware date bounds, PATCH date checks, schema caps, and recursion."""
    await _clear_all_groups(session_factory)
    try:
        fake_speech = _FakeSpeechV1()
        monkeypatch.setattr(
            dependencies,
            "get_speech_to_text",
            lambda *_args, **_kwargs: fake_speech,
        )
        await _create_group_for_series_name(
            session_factory, models.Grades.FIRST_FUND.value
        )

        # 1. POST rejects TZ-inverted dates (09:00-03:00 == 12:00Z > 10:00Z)
        tz_inverted = _sample_exam_payload(grade=models.Grades.FIRST_FUND.value)
        tz_inverted["start_date"] = "2030-05-01T09:00:00-03:00"
        tz_inverted["end_date"] = "2030-05-01T10:00:00Z"
        r_tz = await client.post("/api/v1/exams", json=tz_inverted)
        assert r_tz.status_code == 400
        assert r_tz.json()["code"] == "start_date_error"

        # 2. POST missing start_date returns 422 (never 500 KeyError)
        missing_date = _sample_exam_payload(grade=models.Grades.FIRST_FUND.value)
        del missing_date["start_date"]
        r_missing = await client.post("/api/v1/exams", json=missing_date)
        assert r_missing.status_code == 422

        # 3. POST enforces name max_length=50 and order <= 32767
        overlong_name = _sample_exam_payload(
            grade=models.Grades.FIRST_FUND.value,
            name="X" * 51,
        )
        r_overlong = await client.post("/api/v1/exams", json=overlong_name)
        assert r_overlong.status_code == 422

        bad_order = _sample_exam_payload(
            grade=models.Grades.FIRST_FUND.value,
            questions=[_sample_question_payload(order=40000)],
        )
        assert (await client.post("/api/v1/exams", json=bad_order)).status_code == 422

        # 4. PATCH rejects partial and full inverted dates BEFORE calling STT
        r_create = await client.post(
            "/api/v1/exams",
            json=_sample_exam_payload(
                grade=models.Grades.FIRST_FUND.value,
                start_offset_days=2,
                end_offset_days=5,
            ),
        )
        assert r_create.status_code == 200
        exam_id = r_create.json()["id"]

        def _fail_stt(*_args: typing.Any, **_kwargs: typing.Any) -> typing.Any:
            raise AssertionError("STT must not be called when PATCH dates are invalid")

        monkeypatch.setattr(dependencies, "get_speech_to_text", _fail_stt)
        now = datetime.datetime.now(tz=datetime.UTC)
        r_partial_inverted = await client.patch(
            f"/api/v1/exams/{exam_id}",
            json={
                "start_date": (now + datetime.timedelta(days=10)).isoformat(),
                "questions": [_sample_question_payload(name="Q2")],
            },
        )
        assert r_partial_inverted.status_code == 400
        assert r_partial_inverted.json()["code"] == "start_date_error"

        # 5. words_recursion splits 100+ char delimiter-free tokens safely
        chunks = util.words_recursion("a" * 250)
        assert "".join(chunks) == "a" * 250
        assert all(len(c) <= 100 for c in chunks)
    finally:
        await _clear_all_groups(session_factory)


