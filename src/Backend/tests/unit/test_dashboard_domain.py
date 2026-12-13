"""Unit tests for dashboard domain logic, RBAC scope resolution, and SQL builders."""

from __future__ import annotations

import datetime
import json
import types
import uuid

import pytest
from api import errors, models
from api.domain import dashboard as dashboard_domain
from api.helpers import util


def _fake_user(
    *,
    scopes: list[str],
    org_ids: list[uuid.UUID] | None = None,
    group_ids: list[uuid.UUID] | None = None,
    user_id: uuid.UUID | None = None,
) -> types.SimpleNamespace:
    uid = user_id or uuid.uuid4()
    return types.SimpleNamespace(
        id=uid,
        role=types.SimpleNamespace(scopes=scopes),
        organizations=[types.SimpleNamespace(id=oid) for oid in (org_ids or [])],
        groups=[types.SimpleNamespace(id=gid) for gid in (group_ids or [])],
    )


def test_question_type_classification_and_skill_mapping() -> None:
    assert dashboard_domain.is_fluency_question_type("words") is True
    assert dashboard_domain.is_fluency_question_type("complex_words") is True
    assert dashboard_domain.is_fluency_question_type("phrases") is True
    assert dashboard_domain.is_fluency_question_type(None) is True
    assert dashboard_domain.is_fluency_question_type("multiple_choice") is False
    assert dashboard_domain.is_fluency_question_type("specific_knowledge") is False

    assert dashboard_domain.skill_key_for_question_type("multiple_choice") == (
        "text_comprehension"
    )
    assert dashboard_domain.skill_key_for_question_type("understanding_check") == (
        "text_comprehension"
    )
    assert dashboard_domain.skill_key_for_question_type("logical_situations") == (
        "critical_thinking"
    )
    assert dashboard_domain.skill_key_for_question_type("short_explanations") == (
        "communication_problem_solving"
    )
    assert dashboard_domain.skill_key_for_question_type("specific_knowledge") == (
        "specific_knowledge"
    )
    assert dashboard_domain.skill_key_for_question_type("words") is None


def test_reading_level_normalization_and_pedagogical_order() -> None:
    assert dashboard_domain.normalize_reading_level("Leitor") == (
        models.UserRating.READER.value
    )
    assert dashboard_domain.normalize_reading_level(None) == (
        models.UserRating.NO_RATING.value
    )
    assert dashboard_domain.normalize_reading_level("Leitor Fluente") == (
        models.UserRating.FLUENT.value
    )

    ordered = [r.value for r in dashboard_domain.READING_LEVEL_ORDER]
    assert ordered == [
        "Pré-leitor 1",
        "Pré-leitor 2",
        "Pré-leitor 3",
        "Pré-leitor 4",
        "Leitor Iniciante",
        "Leitor Fluente",
        "Sem Classificação",
    ]


def test_intervention_reasons_follow_configured_thresholds() -> None:
    cfg = dashboard_domain.default_kpi_config()
    assert cfg.fluency_target_pct == 70
    assert cfg.fluency_intervention_pct == 50
    assert cfg.comprehension_target_pct == 70
    assert cfg.comprehension_intervention_pct == 50

    assert dashboard_domain.compute_intervention_reasons(
        fluency_pct=45.0,
        comprehension_pct=40.0,
        latest_rating="Pré-leitor 2",
        kpi_config=cfg,
    ) == ["fluency", "comprehension", "pre_reader"]

    assert dashboard_domain.compute_intervention_reasons(
        fluency_pct=82.0,
        comprehension_pct=75.0,
        latest_rating="Leitor Fluente",
        kpi_config=cfg,
    ) == []

    # None scores do not falsely trigger fluency or comprehension alerts
    assert dashboard_domain.compute_intervention_reasons(
        fluency_pct=None,
        comprehension_pct=None,
        latest_rating="Leitor Iniciante",
        kpi_config=cfg,
    ) == []


def test_resolve_access_scope_admin_teacher_student_fail_closed() -> None:
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    grp_a, grp_b = uuid.uuid4(), uuid.uuid4()
    empty_filters = dashboard_domain.DashboardFilters()

    # Admin sees all
    admin = _fake_user(scopes=["admin"])
    admin_scope = dashboard_domain.resolve_access_scope(admin, empty_filters)
    assert admin_scope.role_view == "admin"
    assert admin_scope.is_empty is False
    assert admin_scope.allowed_organizations is None
    assert admin_scope.allowed_groups is None

    # Teacher with valid org + group gets strict intersection
    teacher = _fake_user(
        scopes=["dashboard.viewer", "exam.list"],
        org_ids=[org_a],
        group_ids=[grp_a],
    )
    t_scope = dashboard_domain.resolve_access_scope(teacher, empty_filters)
    assert t_scope.role_view == "teacher"
    assert t_scope.is_empty is False
    assert t_scope.allowed_organizations == [str(org_a)]
    assert t_scope.allowed_groups == [str(grp_a)]

    # Teacher passing hostile org_b fails closed (is_empty=True)
    hostile_filters = dashboard_domain.DashboardFilters(school_ids=[org_b])
    hostile_scope = dashboard_domain.resolve_access_scope(teacher, hostile_filters)
    assert hostile_scope.is_empty is True

    # Teacher passing hostile grp_b fails closed (is_empty=True)
    hostile_grp_scope = dashboard_domain.resolve_access_scope(
        teacher, dashboard_domain.DashboardFilters(class_ids=[grp_b])
    )
    assert hostile_grp_scope.is_empty is True

    # Teacher with 0 assigned classes fails closed
    no_class_teacher = _fake_user(
        scopes=["dashboard.viewer", "exam.list"], org_ids=[org_a], group_ids=[]
    )
    assert (
        dashboard_domain.resolve_access_scope(no_class_teacher, empty_filters).is_empty
        is True
    )

    # Teacher with 0 assigned organizations fails closed
    no_org_teacher = _fake_user(
        scopes=["dashboard.viewer", "exam.list"], org_ids=[], group_ids=[grp_a]
    )
    assert (
        dashboard_domain.resolve_access_scope(no_org_teacher, empty_filters).is_empty
        is True
    )

    # Student forces self-only student_uuid
    student_id = uuid.uuid4()
    student = _fake_user(
        scopes=["user"], org_ids=[org_a], group_ids=[grp_a], user_id=student_id
    )
    s_scope = dashboard_domain.resolve_access_scope(
        student,
        dashboard_domain.DashboardFilters(school_ids=[org_b], q="other"),
    )
    assert s_scope.role_view == "student"
    assert s_scope.is_empty is False
    assert s_scope.student_uuid == str(student_id)
    assert s_scope.allowed_organizations is None
    assert s_scope.allowed_groups is None

    # No recognized scopes raises Forbidden
    with pytest.raises(errors.Forbidden):
        dashboard_domain.resolve_access_scope(
            _fake_user(scopes=["unknown"]), empty_filters
        )


def test_validate_filters_rejects_inverted_dates_and_excess_ids() -> None:
    with pytest.raises(errors.InvalidDashboardFilter):
        dashboard_domain.validate_filters(
            start_date=datetime.date(2026, 6, 10),
            end_date=datetime.date(2026, 6, 1),
        )

    with pytest.raises(errors.InvalidDashboardFilter):
        dashboard_domain.validate_filters(
            school_ids=[uuid.uuid4() for _ in range(101)]
        )

    clean = dashboard_domain.validate_filters(q="   Alice  ")
    assert clean.q == "Alice"
    assert dashboard_domain.validate_filters(q="   ").q is None


def test_custom_encoder_normalizes_non_utc_datetime_to_utc() -> None:
    br_tz = datetime.timezone(datetime.timedelta(hours=-3))
    dt = datetime.datetime(2026, 5, 1, 10, 30, 0, tzinfo=br_tz)
    dumped = json.loads(json.dumps({"ts": dt}, cls=util.CustomEncoder))
    assert dumped["ts"] == "2026-05-01 13:30:00.000000Z"


def test_build_base_cte_sql_is_parameterized_and_deduplicated() -> None:
    org_id = uuid.uuid4()
    grp_id = uuid.uuid4()
    scope = dashboard_domain.DashboardAccessScope(
        role_view="teacher",
        allowed_organizations=[str(org_id)],
        allowed_groups=[str(grp_id)],
        student_uuid=None,
        is_empty=False,
    )
    filters = dashboard_domain.DashboardFilters(
        q="O'Brien; DROP TABLE student_results;--",
        start_date=datetime.date(2026, 1, 1),
        end_date=datetime.date(2026, 12, 31),
    )
    sql, params = dashboard_domain.build_deduped_base_cte(
        "`proj.dataset.student_results`", scope, filters
    )
    assert "QUALIFY ROW_NUMBER() OVER" in sql
    assert "result_uuid DESC NULLS LAST" in sql
    assert "WHEN user_rating = 'Leitor' THEN 'Leitor Iniciante'" in sql
    assert "DROP TABLE" not in sql
    param_names = {p.name for p in params}
    assert "allowed_orgs_param" in param_names
    assert "allowed_groups_param" in param_names
    assert "search_q_param" in param_names
    assert "start_ts_param" in param_names
    assert "end_ts_param" in param_names
