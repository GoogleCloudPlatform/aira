"""REST API router for server-aggregated analytical dashboard & KPI settings."""

from __future__ import annotations

import csv
import datetime
import io
import logging
import typing
import uuid

import fastapi
import fastapi_injector
import pydantic
from fastapi.responses import StreamingResponse

from api import dependencies, errors, helpers, models, ports
from api.domain import dashboard as dashboard_domain
from api.domain.pedagogical_rubrics import SupportedLanguage
from api.domain.service.analytics_sync import AnalyticsSyncService
from api.domain.service.intervention_plan_service import InterventionPlanService
from api.helpers import auth
from api.helpers import data as data_helpers
from api.helpers import session_manager as sess_mg

from . import schemas

logger = logging.getLogger(__name__)

router = fastapi.APIRouter(tags=["Dashboard"])

_ALL_DASHBOARD_SCOPES = ["admin", "exam.list", "dashboard.viewer", "user"]
_EDUCATOR_SCOPES = ["admin", "exam.list", "dashboard.viewer"]
_ALLOWED_SORT_BY: frozenset[str] = frozenset(
    {"name", "fluency", "comprehension", "exams", "latest_activity"}
)
_ALLOWED_SORT_DIR: frozenset[str] = frozenset({"asc", "desc"})


def parse_dashboard_filters(
    school_ids: list[uuid.UUID] | None = fastapi.Query(default=None),
    class_ids: list[uuid.UUID] | None = fastapi.Query(default=None),
    grade: models.Grades | None = fastapi.Query(default=None),
    exam_id: uuid.UUID | None = fastapi.Query(default=None),
    reading_level: str | None = fastapi.Query(default=None, max_length=64),
    start_date: datetime.date | None = fastapi.Query(default=None),
    end_date: datetime.date | None = fastapi.Query(default=None),
    q: str | None = fastapi.Query(default=None, max_length=100),
) -> dashboard_domain.DashboardFilters:
    """Explicit FastAPI query dependency (avoids Pydantic v1 Depends list-drop bug)."""
    parsed_level: models.UserRating | None = None
    if reading_level is not None:
        if reading_level not in dashboard_domain.VALID_READING_LEVEL_VALUES:
            raise errors.InvalidDashboardFilter("Invalid reading_level parameter.")
        parsed_level = models.UserRating(reading_level)
    return dashboard_domain.validate_filters(
        school_ids=school_ids,
        class_ids=class_ids,
        grade=grade,
        exam_id=exam_id,
        reading_level=parsed_level,
        start_date=start_date,
        end_date=end_date,
        q=q,
    )


def parse_intervention_plan_filters(
    exam_id: uuid.UUID | None = fastapi.Query(default=None),
    start_date: datetime.date | None = fastapi.Query(default=None),
    end_date: datetime.date | None = fastapi.Query(default=None),
) -> dashboard_domain.DashboardFilters:
    """Narrow filter dependency for intervention plans (never mutates RBAC)."""
    return dashboard_domain.validate_filters(
        exam_id=exam_id,
        start_date=start_date,
        end_date=end_date,
    )


def _serialize_intervention_plan(
    plan: models.StudentInterventionPlan,
    *,
    cooldown_remaining_seconds: int = 0,
) -> schemas.InterventionPlanDetail:
    try:
        payload = schemas.InterventionPlanPayload.parse_obj(plan.plan_payload or {})
    except pydantic.ValidationError as exc:
        logger.warning(
            "Stored intervention plan %s failed schema validation (%d errors).",
            plan.id,
            len(exc.errors()),
        )
        raise errors.DashboardQueryError() from exc
    return schemas.InterventionPlanDetail(
        id=plan.id,
        student_id=plan.student_id,
        language=plan.language,
        kb_grounding_status=plan.kb_grounding_status,
        model_name=plan.model_name,
        filter_snapshot=dict(plan.filter_snapshot or {}),
        deficit_snapshot=dict(plan.deficit_snapshot or {}),
        plan_payload=payload,
        cited_kb_file_ids=list(plan.cited_kb_file_ids or []),
        created_at=plan.created_at,
        completed_at=plan.completed_at,
        cooldown_remaining_seconds=cooldown_remaining_seconds,
    )


def _serialize_intervention_history_item(
    plan: models.StudentInterventionPlan,
) -> schemas.InterventionPlanHistoryItem:
    deficit = plan.deficit_snapshot or {}
    return schemas.InterventionPlanHistoryItem(
        id=plan.id,
        created_at=plan.created_at,
        completed_at=plan.completed_at,
        kb_grounding_status=plan.kb_grounding_status,
        language=plan.language,
        model_name=plan.model_name,
        caed_tier=str(deficit["caed_tier"]) if deficit.get("caed_tier") else None,
        filter_snapshot=dict(plan.filter_snapshot or {}),
    )


async def _authorize_educator_for_student(
    *,
    session_manager: sess_mg.SessionManager,
    filters: dashboard_domain.DashboardFilters,
    student_id: uuid.UUID,
    get_user: ports.GetUser,
) -> tuple[models.Session, dashboard_domain.DashboardAccessScope]:
    """Authorize Admin or scoped Teacher for student_id (fail-closed 403)."""
    current_session, scope = await _resolve_live_scope(
        session_manager, filters, educator_only=True
    )
    if scope.role_view == "teacher":
        if scope.is_empty:
            raise errors.Forbidden()
        try:
            target_user = await get_user(user_id=student_id)
        except errors.NotFound as exc:
            raise errors.Forbidden() from exc
        target_orgs = {
            str(org.id) for org in (getattr(target_user, "organizations", None) or [])
        }
        target_groups = {
            str(grp.id) for grp in (getattr(target_user, "groups", None) or [])
        }
        allowed_orgs = set(scope.allowed_organizations or [])
        allowed_groups = set(scope.allowed_groups or [])
        if (
            not target_orgs.intersection(allowed_orgs)
            or not target_groups.intersection(allowed_groups)
        ):
            raise errors.Forbidden()
    return current_session, scope


def _serialize_settings(
    cfg: dashboard_domain.DashboardKpiConfig,
    *,
    include_sync_meta: bool,
) -> schemas.DashboardSettingsResponse:
    return schemas.DashboardSettingsResponse(
        fluency_target_pct=cfg.fluency_target_pct,
        fluency_intervention_pct=cfg.fluency_intervention_pct,
        comprehension_target_pct=cfg.comprehension_target_pct,
        comprehension_intervention_pct=cfg.comprehension_intervention_pct,
        intervention_reading_levels=list(cfg.intervention_reading_levels),
        updated_at=cfg.updated_at,
        last_sync_at=cfg.last_sync_at if include_sync_meta else None,
        last_sync_status=cfg.last_sync_status if include_sync_meta else None,
        last_sync_rows=cfg.last_sync_rows if include_sync_meta else None,
        last_sync_error=cfg.last_sync_error if include_sync_meta else None,
    )


async def _resolve_live_scope(
    session_manager: sess_mg.SessionManager,
    filters: dashboard_domain.DashboardFilters,
    *,
    educator_only: bool = False,
    admin_only: bool = False,
) -> tuple[models.Session, dashboard_domain.DashboardAccessScope]:
    """Validate live DB role scopes and derive fail-closed access scope."""
    current_session = await session_manager.get_current_session()
    scope = dashboard_domain.resolve_access_scope(current_session.user, filters)
    if admin_only and scope.role_view != "admin":
        raise errors.Forbidden()
    if educator_only and scope.role_view == "student":
        raise errors.Forbidden()
    return current_session, scope


_ResponseT = typing.TypeVar("_ResponseT", bound=pydantic.BaseModel)


def _parse_response(
    model_cls: type[_ResponseT], payload: typing.Any
) -> _ResponseT:
    try:
        return model_cls.parse_obj(payload)
    except pydantic.ValidationError as exc:
        logger.exception("Failed to serialize analytical dashboard response.")
        raise errors.DashboardQueryError() from exc


async def _run_analytical_query(coro: typing.Awaitable[typing.Any]) -> typing.Any:
    try:
        return await coro
    except errors.BaseError:
        raise
    except Exception as exc:
        logger.exception("BigQuery analytical query failed.")
        raise errors.DashboardQueryError() from exc


@router.get(
    "/overview",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES),
    ],
    response_model=schemas.DashboardOverviewResponse,
)
async def get_dashboard_overview(
    filters: dashboard_domain.DashboardFilters = fastapi.Depends(
        parse_dashboard_filters
    ),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_settings: ports.GetDashboardSettings = fastapi_injector.Injected(
        ports.GetDashboardSettings
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
) -> schemas.DashboardOverviewResponse:
    """Return server-aggregated KPIs, distributions, skills, timeline & alerts."""
    _, scope = await _resolve_live_scope(session_manager, filters)
    kpi_config = await get_settings()
    payload = await _run_analytical_query(
        analytical.get_dashboard_overview(scope, filters, kpi_config)
    )
    payload["kpi_settings"] = _serialize_settings(
        kpi_config, include_sync_meta=(scope.role_view == "admin")
    )
    return _parse_response(schemas.DashboardOverviewResponse, payload)


@router.get(
    "/students",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_EDUCATOR_SCOPES),
    ],
    response_model=schemas.DashboardStudentsPageResponse,
)
async def list_dashboard_students(
    filters: dashboard_domain.DashboardFilters = fastapi.Depends(
        parse_dashboard_filters
    ),
    page: int = fastapi.Query(default=1, ge=1, le=10_000),
    page_size: int = fastapi.Query(default=20, ge=10, le=100),
    sort_by: str = fastapi.Query(default="latest_activity", max_length=32),
    sort_dir: str = fastapi.Query(default="desc", max_length=8),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_settings: ports.GetDashboardSettings = fastapi_injector.Injected(
        ports.GetDashboardSettings
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
) -> schemas.DashboardStudentsPageResponse:
    """Return server-paginated, server-sorted student performance rows."""
    if sort_by not in _ALLOWED_SORT_BY:
        raise errors.InvalidDashboardFilter("Invalid sort_by parameter.")
    if sort_dir not in _ALLOWED_SORT_DIR:
        raise errors.InvalidDashboardFilter("Invalid sort_dir parameter.")

    _, scope = await _resolve_live_scope(
        session_manager, filters, educator_only=True
    )
    kpi_config = await get_settings()
    payload = await _run_analytical_query(
        analytical.list_dashboard_students(
            scope,
            filters,
            kpi_config,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
    )
    return _parse_response(schemas.DashboardStudentsPageResponse, payload)


@router.get(
    "/exams-cohorts",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_EDUCATOR_SCOPES),
    ],
    response_model=schemas.DashboardExamsCohortsResponse,
)
async def get_dashboard_exams_cohorts(
    filters: dashboard_domain.DashboardFilters = fastapi.Depends(
        parse_dashboard_filters
    ),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
) -> schemas.DashboardExamsCohortsResponse:
    """Return aggregated Exam, Class, and School comparison metrics."""
    _, scope = await _resolve_live_scope(
        session_manager, filters, educator_only=True
    )
    payload = await _run_analytical_query(
        analytical.get_dashboard_exams_cohorts(scope, filters)
    )
    return _parse_response(schemas.DashboardExamsCohortsResponse, payload)


@router.get(
    "/export",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_EDUCATOR_SCOPES),
    ],
)
async def export_dashboard_csv(
    filters: dashboard_domain.DashboardFilters = fastapi.Depends(
        parse_dashboard_filters
    ),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_settings: ports.GetDashboardSettings = fastapi_injector.Injected(
        ports.GetDashboardSettings
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
) -> StreamingResponse:
    """Export active filtered student performance rows as formula-safe UTF-8 CSV."""
    _, scope = await _resolve_live_scope(
        session_manager, filters, educator_only=True
    )
    kpi_config = await get_settings()

    # Fetch all capped rows BEFORE constructing StreamingResponse so BigQuery
    # errors cleanly return HTTP 503 instead of a mid-stream HTTP 200 failure.
    rows = await _run_analytical_query(
        analytical.list_dashboard_export_rows(
            scope,
            filters,
            kpi_config,
            max_rows=dashboard_domain.MAX_EXPORT_ROWS,
        )
    )

    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    headers = [
        "student_name",
        "school_name",
        "class_name",
        "class_grade",
        "exams_taken",
        "fluency_pct",
        "comprehension_pct",
        "latest_rating",
        "intervention_reasons",
        "latest_activity",
    ]
    writer.writerow(headers)
    for item in rows:
        latest_activity = item.get("latest_activity")
        activity_str = (
            latest_activity.isoformat()
            if isinstance(latest_activity, datetime.datetime)
            else str(latest_activity or "")
        )
        reasons = item.get("intervention_reasons") or []
        reasons_str = "; ".join(str(r) for r in reasons)
        writer.writerow(
            [
                data_helpers.sanitize_csv_cell(item.get("student_name")),
                data_helpers.sanitize_csv_cell(item.get("school_name")),
                data_helpers.sanitize_csv_cell(item.get("class_name")),
                data_helpers.sanitize_csv_cell(item.get("class_grade")),
                data_helpers.sanitize_csv_cell(item.get("exams_taken")),
                data_helpers.sanitize_csv_cell(item.get("fluency_pct")),
                data_helpers.sanitize_csv_cell(item.get("comprehension_pct")),
                data_helpers.sanitize_csv_cell(item.get("latest_rating")),
                data_helpers.sanitize_csv_cell(reasons_str),
                data_helpers.sanitize_csv_cell(activity_str),
            ]
        )

    csv_bytes = buffer.getvalue().encode("utf-8")
    today_str = helpers.time_now().strftime("%Y%m%d")
    return StreamingResponse(
        iter([csv_bytes]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="aira-dashboard-export-{today_str}.csv"'
            ),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/settings",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES),
    ],
    response_model=schemas.DashboardSettingsResponse,
)
async def get_dashboard_settings(
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_settings: ports.GetDashboardSettings = fastapi_injector.Injected(
        ports.GetDashboardSettings
    ),
) -> schemas.DashboardSettingsResponse:
    """Return platform-wide KPI threshold settings (sync metadata for admins only)."""
    _, scope = await _resolve_live_scope(
        session_manager, dashboard_domain.DashboardFilters()
    )
    cfg = await get_settings()
    return _serialize_settings(cfg, include_sync_meta=(scope.role_view == "admin"))


@router.put(
    "/settings",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["admin"]),
    ],
    response_model=schemas.DashboardSettingsResponse,
)
async def update_dashboard_settings(
    body: schemas.DashboardSettingsUpdate = fastapi.Body(...),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.DashboardSettingsResponse:
    """Update platform-wide KPI threshold settings (admin only)."""
    await _resolve_live_scope(
        session_manager,
        dashboard_domain.DashboardFilters(),
        admin_only=True,
    )
    async with uow_builder() as uow:
        updated = await uow.dashboard_settings_repository.update_thresholds(
            fluency_target_pct=body.fluency_target_pct,
            fluency_intervention_pct=body.fluency_intervention_pct,
            comprehension_target_pct=body.comprehension_target_pct,
            comprehension_intervention_pct=body.comprehension_intervention_pct,
            intervention_reading_levels=body.intervention_reading_levels,
        )
        await uow.commit()
    return _serialize_settings(updated, include_sync_meta=True)


@router.post(
    "/settings/reset",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["admin"]),
    ],
    response_model=schemas.DashboardSettingsResponse,
)
async def reset_dashboard_settings(
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.DashboardSettingsResponse:
    """Reset KPI thresholds to built-in defaults without erasing sync metadata."""
    await _resolve_live_scope(
        session_manager,
        dashboard_domain.DashboardFilters(),
        admin_only=True,
    )
    async with uow_builder() as uow:
        reset_cfg = await uow.dashboard_settings_repository.reset_defaults()
        await uow.commit()
    return _serialize_settings(reset_cfg, include_sync_meta=True)


@router.post(
    "/sync",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["admin"]),
    ],
    response_model=schemas.DashboardSyncResponse,
)
async def trigger_dashboard_sync(
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    sync_service: AnalyticsSyncService = fastapi_injector.Injected(
        AnalyticsSyncService
    ),
) -> schemas.DashboardSyncResponse:
    """Trigger idempotent PostgreSQL -> BigQuery reconciliation (admin only)."""
    await _resolve_live_scope(
        session_manager,
        dashboard_domain.DashboardFilters(),
        admin_only=True,
    )
    summary = await sync_service.sync(batch_size=500, dry_run=False, enforce_lock=True)
    return schemas.DashboardSyncResponse(
        status=summary.status,
        synced_rows=summary.synced_rows,
        skipped_rows=summary.skipped_rows,
        synced_at=summary.synced_at,
    )


@router.get(
    "/knowledge-base/files/{file_id}/view",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES),
    ],
    response_model=schemas.EducatorKbFileViewResponse,
)
async def get_educator_kb_file_view(
    response: fastapi.Response,
    file_id: uuid.UUID = fastapi.Path(...),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    plan_service: InterventionPlanService = fastapi_injector.Injected(
        InterventionPlanService
    ),
) -> schemas.EducatorKbFileViewResponse:
    """Return safe V4 GCS download signed URL for a completed KB file (educators)."""
    await _resolve_live_scope(
        session_manager,
        dashboard_domain.DashboardFilters(),
        educator_only=True,
    )
    signed_url, safe_filename, pinned_mime = (
        await plan_service.get_educator_kb_view_url(file_id)
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return schemas.EducatorKbFileViewResponse(
        url=signed_url,
        filename=safe_filename,
        content_type=pinned_mime,
    )


@router.get(
    "/students/{student_id}/intervention-plan",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES),
    ],
    response_model=schemas.InterventionPlanResponse,
)
async def get_student_intervention_plan(
    student_id: uuid.UUID = fastapi.Path(...),
    filters: dashboard_domain.DashboardFilters = fastapi.Depends(
        parse_intervention_plan_filters
    ),
    history_limit: int = fastapi.Query(default=10, ge=1, le=25),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_user: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
    plan_service: InterventionPlanService = fastapi_injector.Injected(
        InterventionPlanService
    ),
) -> schemas.InterventionPlanResponse:
    """Return latest persisted intervention plan + history (zero BigQuery RPC)."""
    _, scope = await _authorize_educator_for_student(
        session_manager=session_manager,
        filters=filters,
        student_id=student_id,
        get_user=get_user,
    )
    latest, history, filter_mismatch, cooldown_rem = (
        await plan_service.get_latest_and_history(
            scope=scope,
            student_id=student_id,
            filters=filters,
            history_limit=history_limit,
        )
    )
    return schemas.InterventionPlanResponse(
        latest_plan=(
            _serialize_intervention_plan(
                latest, cooldown_remaining_seconds=cooldown_rem
            )
            if latest is not None
            else None
        ),
        history=[_serialize_intervention_history_item(item) for item in history],
        filter_mismatch=filter_mismatch,
        cooldown_remaining_seconds=cooldown_rem,
    )


@router.get(
    "/students/{student_id}/intervention-plan/{plan_id}",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES),
    ],
    response_model=schemas.InterventionPlanDetail,
)
async def get_student_intervention_plan_by_id(
    student_id: uuid.UUID = fastapi.Path(...),
    plan_id: uuid.UUID = fastapi.Path(...),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_user: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
    plan_service: InterventionPlanService = fastapi_injector.Injected(
        InterventionPlanService
    ),
) -> schemas.InterventionPlanDetail:
    """Return a specific persisted intervention plan version for a student."""
    _, scope = await _authorize_educator_for_student(
        session_manager=session_manager,
        filters=dashboard_domain.DashboardFilters(),
        student_id=student_id,
        get_user=get_user,
    )
    plan = await plan_service.get_plan_by_id(
        scope=scope, student_id=student_id, plan_id=plan_id
    )
    return _serialize_intervention_plan(plan)


@router.post(
    "/students/{student_id}/intervention-plan",
    status_code=fastapi.status.HTTP_201_CREATED,
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES),
    ],
    response_model=schemas.InterventionPlanDetail,
)
async def generate_student_intervention_plan(
    student_id: uuid.UUID = fastapi.Path(...),
    body: schemas.InterventionPlanGenerateRequest = fastapi.Body(
        default_factory=schemas.InterventionPlanGenerateRequest
    ),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_user: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
    plan_service: InterventionPlanService = fastapi_injector.Injected(
        InterventionPlanService
    ),
) -> schemas.InterventionPlanDetail:
    """Generate and persist a CAED + KB-grounded pedagogical intervention plan."""
    filters = dashboard_domain.validate_filters(
        exam_id=body.exam_id,
        start_date=body.start_date,
        end_date=body.end_date,
    )
    requested_lang: SupportedLanguage | None = None
    if body.language is not None:
        try:
            requested_lang = SupportedLanguage(body.language.strip())
        except ValueError as exc:
            raise errors.InvalidDashboardFilter("Invalid language parameter.") from exc

    current_session, scope = await _authorize_educator_for_student(
        session_manager=session_manager,
        filters=filters,
        student_id=student_id,
        get_user=get_user,
    )
    plan, cooldown_rem = await plan_service.generate_plan(
        scope=scope,
        student_id=student_id,
        actor_user_id=current_session.user_id,
        filters=filters,
        requested_language=requested_lang,
    )
    return _serialize_intervention_plan(
        plan, cooldown_remaining_seconds=cooldown_rem
    )


async def _resolve_pg_finished_exam_ids(
    *,
    scope: dashboard_domain.DashboardAccessScope,
    student_id: uuid.UUID,
    shared_group_ids: list[uuid.UUID],
    student_groups: list[models.Group] | None,
    get_user: ports.GetUser,
    exams_with_result: ports.ListExamsWithResults,
) -> set[str]:
    """Return PostgreSQL exam UUIDs with full results inside the caller's scope."""
    if not scope.can_drill_down_full_result:
        return set()
    if scope.role_view == "admin":
        try:
            await get_user(user_id=student_id)
            pg_exams = await exams_with_result(user_id=student_id, group_id=None)
            return {str(exam.id) for exam in pg_exams}
        except errors.NotFound:
            return set()
    if scope.role_view == "teacher":
        finished: set[str] = set()
        for gid in shared_group_ids:
            pg_exams = await exams_with_result(user_id=student_id, group_id=gid)
            finished.update(str(exam.id) for exam in pg_exams)
        return finished
    if scope.role_view == "student" and student_groups:
        pg_exams = await exams_with_result(
            user_id=student_id, group_id=student_groups[0].id
        )
        return {str(exam.id) for exam in pg_exams}
    return set()


@router.get(
    "/students/{student_id}",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES),
    ],
    response_model=schemas.DashboardStudentDetailResponse,
)
async def get_dashboard_student_detail(
    student_id: uuid.UUID = fastapi.Path(...),
    filters: dashboard_domain.DashboardFilters = fastapi.Depends(
        parse_dashboard_filters
    ),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    get_user: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
    exams_with_result: ports.ListExamsWithResults = fastapi_injector.Injected(
        ports.ListExamsWithResults
    ),
    get_settings: ports.GetDashboardSettings = fastapi_injector.Injected(
        ports.GetDashboardSettings
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
) -> schemas.DashboardStudentDetailResponse:
    """Return on-demand student drill-down with strict RBAC & anti-oracle checks."""
    current_session, scope = await _resolve_live_scope(session_manager, filters)

    shared_group_ids: list[uuid.UUID] = []
    if scope.role_view == "student":
        if str(student_id) != scope.student_uuid:
            raise errors.Forbidden()
    elif scope.role_view == "teacher":
        if scope.is_empty:
            raise errors.Forbidden()
        try:
            target_user = await get_user(user_id=student_id)
        except errors.NotFound as exc:
            # Return 403 (never 404) so teachers cannot probe user UUID existence.
            raise errors.Forbidden() from exc
        target_orgs = {
            str(org.id) for org in (getattr(target_user, "organizations", None) or [])
        }
        target_groups = {
            str(grp.id) for grp in (getattr(target_user, "groups", None) or [])
        }
        allowed_orgs = set(scope.allowed_organizations or [])
        allowed_groups = set(scope.allowed_groups or [])
        shared_groups = target_groups.intersection(allowed_groups)
        if not target_orgs.intersection(allowed_orgs) or not shared_groups:
            raise errors.Forbidden()
        shared_group_ids = [uuid.UUID(gid) for gid in sorted(shared_groups)]

    pg_finished_exam_ids = await _resolve_pg_finished_exam_ids(
        scope=scope,
        student_id=student_id,
        shared_group_ids=shared_group_ids,
        student_groups=current_session.user.groups,
        get_user=get_user,
        exams_with_result=exams_with_result,
    )

    kpi_config = await get_settings()
    payload = await _run_analytical_query(
        analytical.get_dashboard_student_detail(
            scope, str(student_id), filters, kpi_config
        )
    )
    for exam_item in payload.get("exams") or []:
        exam_item["has_full_result"] = bool(
            scope.can_drill_down_full_result
            and str(exam_item.get("exam_uuid")) in pg_finished_exam_ids
        )
    payload["can_drill_down_full_result"] = bool(
        scope.can_drill_down_full_result and bool(pg_finished_exam_ids)
    )
    return _parse_response(schemas.DashboardStudentDetailResponse, payload)
