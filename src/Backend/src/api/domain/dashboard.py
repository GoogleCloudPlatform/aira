"""Pure domain rules, RBAC scope resolution, and BigQuery SQL builders for Dashboard."""

from __future__ import annotations

import dataclasses
import datetime
import re
import typing
import uuid

from google.cloud import bigquery

from api import errors, models

RoleView = typing.Literal["admin", "teacher", "student"]

FLUENCY_QUESTION_TYPES: frozenset[str] = frozenset(
    {
        models.QuestionType.WORDS.value,
        models.QuestionType.COMPLEX_WORDS.value,
        models.QuestionType.PHRASES.value,
    }
)

COMPREHENSION_QUESTION_TYPES: frozenset[str] = frozenset(
    {
        models.QuestionType.MULTIPLE_CHOICE.value,
        models.QuestionType.UNDERSTANDING_CHECK.value,
        models.QuestionType.LOGICAL_SITUATIONS.value,
        models.QuestionType.SHORT_EXPLANATIONS.value,
        models.QuestionType.SPECIFIC_KNOWLEDGE.value,
    }
)

SKILL_GROUP_BY_QUESTION_TYPE: dict[str, str] = {
    models.QuestionType.MULTIPLE_CHOICE.value: "text_comprehension",
    models.QuestionType.UNDERSTANDING_CHECK.value: "text_comprehension",
    models.QuestionType.LOGICAL_SITUATIONS.value: "critical_thinking",
    models.QuestionType.SHORT_EXPLANATIONS.value: "communication_problem_solving",
    models.QuestionType.SPECIFIC_KNOWLEDGE.value: "specific_knowledge",
}

SKILL_KEYS: tuple[str, ...] = (
    "oral_reading_fluency",
    "text_comprehension",
    "critical_thinking",
    "communication_problem_solving",
    "specific_knowledge",
)

READING_LEVEL_ORDER: tuple[models.UserRating, ...] = (
    models.UserRating.PRE_READER_ONE,
    models.UserRating.PRE_READER_TWO,
    models.UserRating.PRE_READER_THREE,
    models.UserRating.PRE_READER_FOUR,
    models.UserRating.READER,
    models.UserRating.FLUENT,
    models.UserRating.NO_RATING,
)

_READING_LEVEL_RANK: dict[str, int] = {
    rating.value: idx for idx, rating in enumerate(READING_LEVEL_ORDER)
}

VALID_READING_LEVEL_VALUES: frozenset[str] = frozenset(
    rating.value for rating in models.UserRating
)

DEFAULT_FLUENCY_TARGET_PCT: int = 70
DEFAULT_FLUENCY_INTERVENTION_PCT: int = 50
DEFAULT_COMPREHENSION_TARGET_PCT: int = 70
DEFAULT_COMPREHENSION_INTERVENTION_PCT: int = 50
DEFAULT_INTERVENTION_READING_LEVELS: tuple[str, ...] = (
    models.UserRating.PRE_READER_ONE.value,
    models.UserRating.PRE_READER_TWO.value,
    models.UserRating.PRE_READER_THREE.value,
    models.UserRating.PRE_READER_FOUR.value,
)

SYNC_COOLDOWN_SECONDS: int = 60
STALE_SYNC_LOCK_SECONDS: int = 360
MAX_FILTER_IDS: int = 100
MAX_SEARCH_LENGTH: int = 100
MAX_EXPORT_ROWS: int = 10_000
OVERVIEW_INTERVENTION_LIMIT: int = 25
MIN_FILTER_DATE: datetime.date = datetime.date(2000, 1, 1)
MAX_FILTER_DATE: datetime.date = datetime.date(2100, 12, 31)

_PUNCT_CLEAN_RE = re.compile(r"[\[\]\.,\(\)!?\-]")


@dataclasses.dataclass(frozen=True)
class DashboardKpiConfig:
    """Platform-wide KPI target/intervention thresholds and optional sync metadata."""

    fluency_target_pct: int = DEFAULT_FLUENCY_TARGET_PCT
    fluency_intervention_pct: int = DEFAULT_FLUENCY_INTERVENTION_PCT
    comprehension_target_pct: int = DEFAULT_COMPREHENSION_TARGET_PCT
    comprehension_intervention_pct: int = DEFAULT_COMPREHENSION_INTERVENTION_PCT
    intervention_reading_levels: tuple[str, ...] = DEFAULT_INTERVENTION_READING_LEVELS
    updated_at: datetime.datetime | None = None
    last_sync_started_at: datetime.datetime | None = None
    last_sync_at: datetime.datetime | None = None
    last_sync_status: str | None = None
    last_sync_rows: int | None = None
    last_sync_error: str | None = None


@dataclasses.dataclass(frozen=True)
class DashboardFilters:
    """Validated global filter values shared across all dashboard endpoints."""

    school_ids: list[uuid.UUID] | None = None
    class_ids: list[uuid.UUID] | None = None
    grade: models.Grades | None = None
    exam_id: uuid.UUID | None = None
    reading_level: models.UserRating | None = None
    start_date: datetime.date | None = None
    end_date: datetime.date | None = None
    q: str | None = None


@dataclasses.dataclass(frozen=True)
class DashboardAccessScope:
    """Server-enforced RBAC boundary derived from live DB user role & assignments."""

    role_view: RoleView
    allowed_organizations: list[str] | None
    allowed_groups: list[str] | None
    student_uuid: str | None
    is_empty: bool
    can_drill_down_full_result: bool = True
    rbac_organizations: list[str] | None = None
    rbac_groups: list[str] | None = None

    def for_filter_options(self) -> DashboardAccessScope:
        """Return pre-filter RBAC scope so dropdown options stay populated."""
        if self.role_view == "admin":
            return DashboardAccessScope(
                role_view="admin",
                allowed_organizations=None,
                allowed_groups=None,
                student_uuid=None,
                is_empty=False,
                can_drill_down_full_result=self.can_drill_down_full_result,
            )
        if self.role_view == "teacher":
            orgs = (
                self.rbac_organizations
                if self.rbac_organizations is not None
                else self.allowed_organizations
            )
            groups = (
                self.rbac_groups
                if self.rbac_groups is not None
                else self.allowed_groups
            )
            return DashboardAccessScope(
                role_view="teacher",
                allowed_organizations=orgs,
                allowed_groups=groups,
                student_uuid=None,
                is_empty=not orgs or not groups,
                can_drill_down_full_result=self.can_drill_down_full_result,
                rbac_organizations=orgs,
                rbac_groups=groups,
            )
        return self


def default_kpi_config() -> DashboardKpiConfig:
    return DashboardKpiConfig()


def is_fluency_question_type(question_type: str | None) -> bool:
    if question_type is None:
        return True
    return question_type in FLUENCY_QUESTION_TYPES


def is_comprehension_question_type(question_type: str | None) -> bool:
    return question_type in COMPREHENSION_QUESTION_TYPES


def skill_key_for_question_type(question_type: str | None) -> str | None:
    if question_type is None:
        return None
    return SKILL_GROUP_BY_QUESTION_TYPE.get(question_type)


def normalize_reading_level(raw: str | None) -> str:
    if not raw or not raw.strip():
        return models.UserRating.NO_RATING.value
    cleaned = raw.strip()
    if cleaned == "Leitor":
        return models.UserRating.READER.value
    if cleaned in VALID_READING_LEVEL_VALUES:
        return cleaned
    return models.UserRating.NO_RATING.value


def reading_level_rank(level: str) -> int:
    normalized = normalize_reading_level(level)
    return _READING_LEVEL_RANK.get(normalized, len(READING_LEVEL_ORDER))


def extract_question_words(text: str) -> list[str]:
    """Tokenize question prompt text deterministically for live & backfill pipelines."""
    if not text:
        return []
    cleaned = re.sub(r"\s+", " ", _PUNCT_CLEAN_RE.sub("", text)).strip()
    return [word for word in cleaned.split(" ") if word]


def compute_intervention_reasons(
    *,
    fluency_pct: float | None,
    comprehension_pct: float | None,
    latest_rating: str | None,
    kpi_config: DashboardKpiConfig,
) -> list[str]:
    reasons: list[str] = []
    if (
        fluency_pct is not None
        and fluency_pct < float(kpi_config.fluency_intervention_pct)
    ):
        reasons.append("fluency")
    if (
        comprehension_pct is not None
        and comprehension_pct < float(kpi_config.comprehension_intervention_pct)
    ):
        reasons.append("comprehension")
    normalized_rating = normalize_reading_level(latest_rating)
    if normalized_rating in set(kpi_config.intervention_reading_levels):
        reasons.append("pre_reader")
    return reasons


def validate_filters(
    *,
    school_ids: list[uuid.UUID] | None = None,
    class_ids: list[uuid.UUID] | None = None,
    grade: models.Grades | None = None,
    exam_id: uuid.UUID | None = None,
    reading_level: models.UserRating | None = None,
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
    q: str | None = None,
) -> DashboardFilters:
    if school_ids is not None and len(school_ids) > MAX_FILTER_IDS:
        raise errors.InvalidDashboardFilter(
            f"At most {MAX_FILTER_IDS} school_ids may be filtered at once."
        )
    if class_ids is not None and len(class_ids) > MAX_FILTER_IDS:
        raise errors.InvalidDashboardFilter(
            f"At most {MAX_FILTER_IDS} class_ids may be filtered at once."
        )
    if start_date is not None and (
        start_date < MIN_FILTER_DATE or start_date > MAX_FILTER_DATE
    ):
        raise errors.InvalidDashboardFilter("Date filter is out of supported range.")
    if end_date is not None and (
        end_date < MIN_FILTER_DATE or end_date > MAX_FILTER_DATE
    ):
        raise errors.InvalidDashboardFilter("Date filter is out of supported range.")
    if start_date is not None and end_date is not None and start_date > end_date:
        raise errors.InvalidDashboardFilter(
            "start_date must be less than or equal to end_date."
        )
    cleaned_q: str | None = None
    if q is not None:
        stripped = q.strip()
        if len(stripped) > MAX_SEARCH_LENGTH:
            raise errors.InvalidDashboardFilter(
                f"Search query must not exceed {MAX_SEARCH_LENGTH} characters."
            )
        cleaned_q = stripped if stripped else None

    return DashboardFilters(
        school_ids=list(dict.fromkeys(school_ids)) if school_ids else None,
        class_ids=list(dict.fromkeys(class_ids)) if class_ids else None,
        grade=grade,
        exam_id=exam_id,
        reading_level=reading_level,
        start_date=start_date,
        end_date=end_date,
        q=cleaned_q,
    )


def resolve_access_scope(
    user: typing.Any,
    filters: DashboardFilters,
) -> DashboardAccessScope:
    """Resolve fail-closed RBAC boundary from live DB user role & assignments.

    Precedence: admin > educator (exam.list | dashboard.viewer) > student (user).
    """
    role = getattr(user, "role", None)
    scopes = set(getattr(role, "scopes", []) or [])

    if "admin" in scopes:
        req_orgs = (
            [str(oid) for oid in filters.school_ids] if filters.school_ids else None
        )
        req_groups = (
            [str(gid) for gid in filters.class_ids] if filters.class_ids else None
        )
        return DashboardAccessScope(
            role_view="admin",
            allowed_organizations=req_orgs,
            allowed_groups=req_groups,
            student_uuid=None,
            is_empty=False,
            can_drill_down_full_result=True,
        )

    if "exam.list" in scopes or "dashboard.viewer" in scopes:
        assigned_orgs = {
            str(org.id) for org in (getattr(user, "organizations", None) or [])
        }
        assigned_groups = {
            str(grp.id) for grp in (getattr(user, "groups", None) or [])
        }
        can_drill_down = "exam.list" in scopes and (
            "user.impersonate" in scopes or "user.list" in scopes
        )
        if not assigned_orgs or not assigned_groups:
            return DashboardAccessScope(
                role_view="teacher",
                allowed_organizations=[],
                allowed_groups=[],
                student_uuid=None,
                is_empty=True,
                can_drill_down_full_result=can_drill_down,
            )

        sorted_orgs = sorted(assigned_orgs)
        sorted_groups = sorted(assigned_groups)
        effective_orgs = (
            sorted(assigned_orgs.intersection(str(oid) for oid in filters.school_ids))
            if filters.school_ids
            else sorted_orgs
        )
        effective_groups = (
            sorted(assigned_groups.intersection(str(gid) for gid in filters.class_ids))
            if filters.class_ids
            else sorted_groups
        )
        is_empty = not effective_orgs or not effective_groups
        return DashboardAccessScope(
            role_view="teacher",
            allowed_organizations=effective_orgs,
            allowed_groups=effective_groups,
            student_uuid=None,
            is_empty=is_empty,
            can_drill_down_full_result=can_drill_down,
            rbac_organizations=sorted_orgs,
            rbac_groups=sorted_groups,
        )

    if "user" in scopes:
        return DashboardAccessScope(
            role_view="student",
            allowed_organizations=None,
            allowed_groups=None,
            student_uuid=str(user.id),
            is_empty=False,
            can_drill_down_full_result=True,
        )

    raise errors.Forbidden()


def _date_bounds_utc(
    start_date: datetime.date | None,
    end_date: datetime.date | None,
) -> tuple[datetime.datetime | None, datetime.datetime | None]:
    start_ts = (
        datetime.datetime(
            start_date.year, start_date.month, start_date.day, tzinfo=datetime.UTC
        )
        if start_date is not None
        else None
    )
    end_ts_exclusive = (
        datetime.datetime(
            end_date.year, end_date.month, end_date.day, tzinfo=datetime.UTC
        )
        + datetime.timedelta(days=1)
        if end_date is not None
        else None
    )
    return start_ts, end_ts_exclusive


BQParam = bigquery.ScalarQueryParameter | bigquery.ArrayQueryParameter


def build_deduped_base_cte(
    table_expr: str,
    scope: DashboardAccessScope,
    filters: DashboardFilters,
    *,
    include_non_student_filters: bool = True,
) -> tuple[str, list[BQParam]]:
    """Build parameterized deduplicated CTE + exam_ratings + student_agg CTEs."""
    conditions: list[str] = []
    params: list[BQParam] = []

    if scope.role_view == "student":
        conditions.append("student_uuid = @student_uuid_param")
        params.append(
            bigquery.ScalarQueryParameter(
                "student_uuid_param", "STRING", scope.student_uuid
            )
        )
    else:
        if scope.allowed_organizations is not None:
            conditions.append("school_uuid IN UNNEST(@allowed_orgs_param)")
            params.append(
                bigquery.ArrayQueryParameter(
                    "allowed_orgs_param", "STRING", scope.allowed_organizations
                )
            )
        if scope.allowed_groups is not None:
            conditions.append("class_uuid IN UNNEST(@allowed_groups_param)")
            params.append(
                bigquery.ArrayQueryParameter(
                    "allowed_groups_param", "STRING", scope.allowed_groups
                )
            )

    if filters.exam_id is not None:
        conditions.append("exam_uuid = @exam_id_param")
        params.append(
            bigquery.ScalarQueryParameter(
                "exam_id_param", "STRING", str(filters.exam_id)
            )
        )

    start_ts, end_ts_exclusive = _date_bounds_utc(filters.start_date, filters.end_date)
    if start_ts is not None:
        conditions.append("response_timestamp >= @start_ts_param")
        params.append(
            bigquery.ScalarQueryParameter("start_ts_param", "TIMESTAMP", start_ts)
        )
    if end_ts_exclusive is not None:
        conditions.append("response_timestamp < @end_ts_param")
        params.append(
            bigquery.ScalarQueryParameter(
                "end_ts_param", "TIMESTAMP", end_ts_exclusive
            )
        )

    if include_non_student_filters and scope.role_view != "student":
        if filters.grade is not None:
            conditions.append("class_grade = @grade_param")
            params.append(
                bigquery.ScalarQueryParameter(
                    "grade_param", "STRING", filters.grade.value
                )
            )
        if filters.q is not None:
            conditions.append("STRPOS(LOWER(student_name), LOWER(@search_q_param)) > 0")
            params.append(
                bigquery.ScalarQueryParameter("search_q_param", "STRING", filters.q)
            )

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    reading_level_filter_sql = ""
    if (
        include_non_student_filters
        and scope.role_view != "student"
        and filters.reading_level is not None
    ):
        reading_level_filter_sql = "WHERE latest_rating = @reading_level_param"
        params.append(
            bigquery.ScalarQueryParameter(
                "reading_level_param", "STRING", filters.reading_level.value
            )
        )

    cte_sql = f"""
WITH deduped_raw AS (
    SELECT
        school_uuid,
        school_name,
        class_uuid,
        class_name,
        class_grade,
        student_uuid,
        student_name,
        exam_uuid,
        exam_name,
        exam_grade,
        exam_start_date,
        exam_end_date,
        question_uuid,
        question_words,
        question_amount_words,
        response_words,
        response_amount_hits,
        response_timestamp,
        CASE
            WHEN TRIM(user_rating) = 'Leitor' THEN 'Leitor Iniciante'
            WHEN TRIM(user_rating) IN (
                'Pré-leitor 1', 'Pré-leitor 2', 'Pré-leitor 3', 'Pré-leitor 4',
                'Leitor Iniciante', 'Leitor Fluente', 'Sem Classificação'
            ) THEN TRIM(user_rating)
            ELSE 'Sem Classificação'
        END AS normalized_rating,
        result_uuid,
        question_type,
        question_name,
        ai_is_correct,
        ai_feedback,
        user_accuracy,
        total_accuracy,
        COALESCE(exam_user_status, 'finished') AS exam_user_status,
        synced_at
    FROM {table_expr}
    {where_sql}
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY student_uuid, exam_uuid, question_uuid
        ORDER BY COALESCE(synced_at, response_timestamp) DESC,
                 response_timestamp DESC,
                 result_uuid DESC NULLS LAST
    ) = 1
),
exam_ratings AS (
    SELECT
        student_uuid,
        exam_uuid,
        COALESCE(
            ARRAY_AGG(
                IF(normalized_rating != 'Sem Classificação', normalized_rating, NULL)
                IGNORE NULLS
                ORDER BY COALESCE(synced_at, response_timestamp) DESC,
                         response_timestamp DESC,
                         result_uuid DESC NULLS LAST
                LIMIT 1
            )[SAFE_OFFSET(0)],
            'Sem Classificação'
        ) AS exam_user_rating,
        MAX(response_timestamp) AS exam_latest_ts,
        ARRAY_AGG(
            exam_user_status
            ORDER BY COALESCE(synced_at, response_timestamp) DESC,
                     response_timestamp DESC,
                     result_uuid DESC NULLS LAST
            LIMIT 1
        )[SAFE_OFFSET(0)] AS authoritative_exam_status
    FROM deduped_raw
    GROUP BY student_uuid, exam_uuid
),
enriched AS (
    SELECT
        d.*,
        er.exam_user_rating,
        er.exam_latest_ts,
        er.authoritative_exam_status
    FROM deduped_raw d
    JOIN exam_ratings er
      ON d.student_uuid = er.student_uuid
     AND d.exam_uuid = er.exam_uuid
),
student_latest_meta AS (
    SELECT
        student_uuid,
        student_name,
        school_uuid,
        school_name,
        class_uuid,
        class_name,
        class_grade,
        exam_user_rating AS latest_rating,
        response_timestamp AS latest_activity
    FROM enriched
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY student_uuid
        ORDER BY exam_latest_ts DESC,
                 response_timestamp DESC,
                 result_uuid DESC NULLS LAST
    ) = 1
),
student_scores AS (
    SELECT
        e.student_uuid,
        m.student_name,
        m.school_uuid,
        m.school_name,
        m.class_uuid,
        m.class_name,
        m.class_grade,
        m.latest_rating,
        m.latest_activity,
        COUNT(DISTINCT e.exam_uuid) AS exams_taken,
        SAFE_DIVIDE(
            SUM(IF(e.question_type IN ('words', 'complex_words', 'phrases')
                   OR (e.question_type IS NULL AND e.question_amount_words > 0),
                   e.response_amount_hits, 0)),
            NULLIF(
                SUM(IF(e.question_type IN ('words', 'complex_words', 'phrases')
                       OR (e.question_type IS NULL AND e.question_amount_words > 0),
                       e.question_amount_words, 0)),
                0
            )
        ) * 100.0 AS fluency_pct,
        SAFE_DIVIDE(
            COUNTIF(
                e.question_type IN (
                    'multiple_choice', 'understanding_check', 'logical_situations',
                    'short_explanations', 'specific_knowledge'
                ) AND e.ai_is_correct IS TRUE
            ),
            NULLIF(
                COUNTIF(
                    e.question_type IN (
                        'multiple_choice', 'understanding_check', 'logical_situations',
                        'short_explanations', 'specific_knowledge'
                    ) AND e.ai_is_correct IS NOT NULL
                ),
                0
            )
        ) * 100.0 AS comprehension_pct
    FROM enriched e
    JOIN student_latest_meta m ON e.student_uuid = m.student_uuid
    GROUP BY
        e.student_uuid,
        m.student_name,
        m.school_uuid,
        m.school_name,
        m.class_uuid,
        m.class_name,
        m.class_grade,
        m.latest_rating,
        m.latest_activity
),
filtered_students AS (
    SELECT * FROM student_scores
    {reading_level_filter_sql}
),
filtered_rows AS (
    SELECT e.*
    FROM enriched e
    JOIN filtered_students fs ON e.student_uuid = fs.student_uuid
)
"""
    return cte_sql, params


def row_sync_fingerprint(row: dict[str, typing.Any]) -> tuple[typing.Any, ...]:
    """Deterministic fingerprint for idempotent PostgreSQL -> BigQuery diffing."""
    user_acc = row.get("user_accuracy")
    total_acc = row.get("total_accuracy")
    return (
        str(row.get("result_uuid") or ""),
        str(row.get("question_type") or ""),
        row.get("ai_is_correct"),
        normalize_reading_level(row.get("user_rating")),
        str(row.get("exam_user_status") or ""),
        int(row.get("response_amount_hits") or 0),
        int(row.get("question_amount_words") or 0),
        round(float(user_acc), 4) if user_acc is not None else None,
        round(float(total_acc), 4) if total_acc is not None else None,
    )


def _as_utc(value: typing.Any) -> datetime.datetime:
    if isinstance(value, datetime.datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=datetime.UTC)
        return value.astimezone(datetime.UTC)
    if isinstance(value, str):
        parsed = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=datetime.UTC)
        return parsed.astimezone(datetime.UTC)
    return datetime.datetime.min.replace(tzinfo=datetime.UTC)


def _round_opt(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None


def _dedupe_and_enrich_rows(  # noqa: PLR0912, PLR0915
    raw_rows: typing.Sequence[dict[str, typing.Any]],
    scope: DashboardAccessScope,
    filters: DashboardFilters,
    *,
    apply_non_student_filters: bool = True,
) -> tuple[list[dict[str, typing.Any]], list[dict[str, typing.Any]]]:
    """In-memory mirror of BigQuery CTEs used by tests and pure verification."""
    if scope.is_empty:
        return [], []

    start_ts, end_ts_exclusive = _date_bounds_utc(filters.start_date, filters.end_date)
    scoped: list[dict[str, typing.Any]] = []
    for row in raw_rows:
        if scope.role_view == "student":
            if str(row.get("student_uuid")) != scope.student_uuid:
                continue
        else:
            if (
                scope.allowed_organizations is not None
                and str(row.get("school_uuid")) not in scope.allowed_organizations
            ):
                continue
            if (
                scope.allowed_groups is not None
                and str(row.get("class_uuid")) not in scope.allowed_groups
            ):
                continue

        if filters.exam_id is not None and str(row.get("exam_uuid")) != str(
            filters.exam_id
        ):
            continue

        resp_ts = _as_utc(row.get("response_timestamp"))
        if start_ts is not None and resp_ts < start_ts:
            continue
        if end_ts_exclusive is not None and resp_ts >= end_ts_exclusive:
            continue

        if apply_non_student_filters and scope.role_view != "student":
            if (
                filters.grade is not None
                and str(row.get("class_grade")) != filters.grade.value
            ):
                continue
            if (
                filters.q is not None
                and filters.q.lower() not in str(row.get("student_name", "")).lower()
            ):
                continue

        scoped.append(dict(row))

    # Deduplicate by (student_uuid, exam_uuid, question_uuid)
    best_by_key: dict[tuple[str, str, str], dict[str, typing.Any]] = {}
    for row in scoped:
        key = (
            str(row.get("student_uuid")),
            str(row.get("exam_uuid")),
            str(row.get("question_uuid")),
        )
        sort_key = (
            _as_utc(row.get("synced_at") or row.get("response_timestamp")),
            _as_utc(row.get("response_timestamp")),
            str(row.get("result_uuid") or ""),
        )
        existing = best_by_key.get(key)
        if existing is None or sort_key > existing["_sort_key"]:
            copy = dict(row)
            copy["_sort_key"] = sort_key
            copy["normalized_rating"] = normalize_reading_level(row.get("user_rating"))
            copy["exam_user_status"] = str(row.get("exam_user_status") or "finished")
            best_by_key[key] = copy

    deduped = list(best_by_key.values())
    if not deduped:
        return [], []

    # Authoritative exam-level rating & status
    by_student_exam: dict[tuple[str, str], list[dict[str, typing.Any]]] = {}
    for row in deduped:
        se_key = (str(row["student_uuid"]), str(row["exam_uuid"]))
        by_student_exam.setdefault(se_key, []).append(row)

    exam_meta: dict[tuple[str, str], tuple[str, datetime.datetime, str]] = {}
    for se_key, rows_list in by_student_exam.items():
        rows_sorted = sorted(rows_list, key=lambda r: r["_sort_key"], reverse=True)
        non_empty = [
            r["normalized_rating"]
            for r in rows_sorted
            if r["normalized_rating"] != models.UserRating.NO_RATING.value
        ]
        rating = non_empty[0] if non_empty else models.UserRating.NO_RATING.value
        latest_ts = max(_as_utc(r["response_timestamp"]) for r in rows_list)
        status = rows_sorted[0]["exam_user_status"]
        exam_meta[se_key] = (rating, latest_ts, status)

    for row in deduped:
        se_key = (str(row["student_uuid"]), str(row["exam_uuid"]))
        rating, latest_ts, status = exam_meta[se_key]
        row["exam_user_rating"] = rating
        row["exam_latest_ts"] = latest_ts
        row["authoritative_exam_status"] = status

    # Student-level aggregation
    by_student: dict[str, list[dict[str, typing.Any]]] = {}
    for row in deduped:
        by_student.setdefault(str(row["student_uuid"]), []).append(row)

    students: list[dict[str, typing.Any]] = []
    for s_uuid, s_rows in by_student.items():
        latest_row = max(
            s_rows,
            key=lambda r: (
                r["exam_latest_ts"],
                _as_utc(r["response_timestamp"]),
                str(r.get("result_uuid") or ""),
            ),
        )
        fluency_hits = 0
        fluency_words = 0
        comp_correct = 0
        comp_total = 0
        exam_ids: set[str] = set()
        for r in s_rows:
            exam_ids.add(str(r["exam_uuid"]))
            qtype = r.get("question_type")
            qwords = int(r.get("question_amount_words") or 0)
            rhits = int(r.get("response_amount_hits") or 0)
            if qtype in FLUENCY_QUESTION_TYPES or (qtype is None and qwords > 0):
                fluency_hits += rhits
                fluency_words += qwords
            elif (
                qtype in COMPREHENSION_QUESTION_TYPES
                and r.get("ai_is_correct") is not None
            ):
                comp_total += 1
                if r.get("ai_is_correct") is True:
                    comp_correct += 1

        fluency_pct = (
            (fluency_hits / fluency_words) * 100.0 if fluency_words > 0 else None
        )
        comp_pct = (comp_correct / comp_total) * 100.0 if comp_total > 0 else None
        students.append(
            {
                "student_uuid": s_uuid,
                "student_name": str(latest_row["student_name"]),
                "school_uuid": str(latest_row["school_uuid"]),
                "school_name": str(latest_row["school_name"]),
                "class_uuid": str(latest_row["class_uuid"]),
                "class_name": str(latest_row["class_name"]),
                "class_grade": str(latest_row["class_grade"]),
                "latest_rating": str(latest_row["exam_user_rating"]),
                "latest_activity": _as_utc(latest_row["response_timestamp"]),
                "exams_taken": len(exam_ids),
                "fluency_pct": fluency_pct,
                "comprehension_pct": comp_pct,
            }
        )

    if (
        apply_non_student_filters
        and scope.role_view != "student"
        and filters.reading_level is not None
    ):
        students = [
            s for s in students if s["latest_rating"] == filters.reading_level.value
        ]

    allowed_student_ids = {s["student_uuid"] for s in students}
    filtered_rows = [
        r for r in deduped if str(r["student_uuid"]) in allowed_student_ids
    ]
    return students, filtered_rows


def _compute_skill_breakdown(
    rows: list[dict[str, typing.Any]],
) -> list[dict[str, typing.Any]]:
    fluency_hits = 0
    fluency_words = 0
    fluency_count = 0
    skill_counts: dict[str, list[int]] = {
        "text_comprehension": [0, 0],
        "critical_thinking": [0, 0],
        "communication_problem_solving": [0, 0],
        "specific_knowledge": [0, 0],
    }
    for r in rows:
        qtype = r.get("question_type")
        qwords = int(r.get("question_amount_words") or 0)
        rhits = int(r.get("response_amount_hits") or 0)
        if qtype in FLUENCY_QUESTION_TYPES or (qtype is None and qwords > 0):
            fluency_hits += rhits
            fluency_words += qwords
            fluency_count += 1
        elif (
            qtype in COMPREHENSION_QUESTION_TYPES
            and r.get("ai_is_correct") is not None
        ):
            skey = SKILL_GROUP_BY_QUESTION_TYPE.get(str(qtype))
            if skey is not None:
                skill_counts[skey][1] += 1
                if r.get("ai_is_correct") is True:
                    skill_counts[skey][0] += 1

    result: list[dict[str, typing.Any]] = [
        {
            "skill_key": "oral_reading_fluency",
            "score_pct": _round_opt(
                (fluency_hits / fluency_words) * 100.0 if fluency_words > 0 else None
            ),
            "question_count": fluency_count,
        }
    ]
    for key in (
        "text_comprehension",
        "critical_thinking",
        "communication_problem_solving",
        "specific_knowledge",
    ):
        correct, total = skill_counts[key]
        result.append(
            {
                "skill_key": key,
                "score_pct": _round_opt(
                    (correct / total) * 100.0 if total > 0 else None
                ),
                "question_count": total,
            }
        )
    return result


def compute_overview_from_rows(  # noqa: PLR0912, PLR0915
    raw_rows: typing.Sequence[dict[str, typing.Any]],
    scope: DashboardAccessScope,
    filters: DashboardFilters,
    kpi_config: DashboardKpiConfig,
) -> dict[str, typing.Any]:
    """Compute DashboardOverview payload from in-memory rows (mirroring BigQuery)."""
    # Filter options come from pre-filter RBAC-scoped rows without dropdown filters
    all_scoped_students, all_scoped_rows = _dedupe_and_enrich_rows(
        raw_rows,
        scope.for_filter_options(),
        DashboardFilters(),
        apply_non_student_filters=False,
    )
    students, filtered_rows = _dedupe_and_enrich_rows(
        raw_rows, scope, filters, apply_non_student_filters=True
    )

    fluency_vals = [
        s["fluency_pct"] for s in students if s["fluency_pct"] is not None
    ]
    comp_vals = [
        s["comprehension_pct"] for s in students if s["comprehension_pct"] is not None
    ]
    avg_fluency = (
        round(sum(fluency_vals) / len(fluency_vals), 1) if fluency_vals else None
    )
    avg_comp = round(sum(comp_vals) / len(comp_vals), 1) if comp_vals else None

    distinct_classes = {str(r["class_uuid"]) for r in filtered_rows}
    distinct_exams_taken = {
        (str(r["student_uuid"]), str(r["exam_uuid"])) for r in filtered_rows
    }

    # Reading level distribution in pedagogical order
    rating_counts: dict[str, int] = {}
    for s in students:
        lvl = s["latest_rating"]
        rating_counts[lvl] = rating_counts.get(lvl, 0) + 1

    predominant_rating: str | None = None
    if rating_counts:
        predominant_rating = max(
            rating_counts.items(),
            key=lambda kv: (kv[1], -reading_level_rank(kv[0])),
        )[0]

    total_students = len(students)
    distribution = [
        {
            "level": rating.value,
            "count": rating_counts[rating.value],
            "percentage": round((rating_counts[rating.value] / total_students) * 100, 1)
            if total_students > 0
            else 0.0,
        }
        for rating in READING_LEVEL_ORDER
        if rating.value in rating_counts
    ]

    # Progress timeline grouped by exam_uuid ordered by exam_latest_ts ascending
    by_exam: dict[str, list[dict[str, typing.Any]]] = {}
    for r in filtered_rows:
        by_exam.setdefault(str(r["exam_uuid"]), []).append(r)

    timeline: list[dict[str, typing.Any]] = []
    for exam_id, e_rows in by_exam.items():
        latest_ts = max(_as_utc(r["response_timestamp"]) for r in e_rows)
        f_hits = sum(
            int(r.get("response_amount_hits") or 0)
            for r in e_rows
            if r.get("question_type") in FLUENCY_QUESTION_TYPES
            or (
                r.get("question_type") is None
                and int(r.get("question_amount_words") or 0) > 0
            )
        )
        f_words = sum(
            int(r.get("question_amount_words") or 0)
            for r in e_rows
            if r.get("question_type") in FLUENCY_QUESTION_TYPES
            or (
                r.get("question_type") is None
                and int(r.get("question_amount_words") or 0) > 0
            )
        )
        c_ok = sum(
            1
            for r in e_rows
            if r.get("question_type") in COMPREHENSION_QUESTION_TYPES
            and r.get("ai_is_correct") is True
        )
        c_tot = sum(
            1
            for r in e_rows
            if r.get("question_type") in COMPREHENSION_QUESTION_TYPES
            and r.get("ai_is_correct") is not None
        )
        timeline.append(
            {
                "exam_uuid": exam_id,
                "exam_name": str(e_rows[0]["exam_name"]),
                "date": latest_ts.date().isoformat(),
                "fluency_pct": _round_opt(
                    (f_hits / f_words) * 100.0 if f_words > 0 else None
                ),
                "comprehension_pct": _round_opt(
                    (c_ok / c_tot) * 100.0 if c_tot > 0 else None
                ),
                "students_count": len({str(r["student_uuid"]) for r in e_rows}),
            }
        )
    timeline.sort(key=lambda item: (item["date"], item["exam_name"]))

    # Intervention students (empty for student view)
    interventions: list[dict[str, typing.Any]] = []
    if scope.role_view != "student":
        for s in students:
            rounded_flu = _round_opt(s["fluency_pct"])
            rounded_comp = _round_opt(s["comprehension_pct"])
            reasons = compute_intervention_reasons(
                fluency_pct=rounded_flu,
                comprehension_pct=rounded_comp,
                latest_rating=s["latest_rating"],
                kpi_config=kpi_config,
            )
            if reasons:
                interventions.append(
                    {
                        "student_uuid": s["student_uuid"],
                        "student_name": s["student_name"],
                        "school_name": s["school_name"],
                        "class_name": s["class_name"],
                        "class_grade": s["class_grade"],
                        "fluency_pct": rounded_flu,
                        "comprehension_pct": rounded_comp,
                        "latest_rating": s["latest_rating"],
                        "reasons": reasons,
                    }
                )
        interventions.sort(
            key=lambda item: (
                min(
                    [
                        v
                        for v in (item["fluency_pct"], item["comprehension_pct"])
                        if v is not None
                    ]
                    or [100.0]
                ),
                item["student_name"].lower(),
            )
        )
        interventions = interventions[:OVERVIEW_INTERVENTION_LIMIT]

    # Filter options
    schools_map: dict[str, str] = {}
    classes_map: dict[str, dict[str, str]] = {}
    grades_set: set[str] = set()
    exams_map: dict[str, str] = {}
    levels_set: set[str] = set()
    for r in all_scoped_rows:
        schools_map[str(r["school_uuid"])] = str(r["school_name"])
        classes_map[str(r["class_uuid"])] = {
            "id": str(r["class_uuid"]),
            "name": str(r["class_name"]),
            "grade": str(r["class_grade"]),
            "school_id": str(r["school_uuid"]),
        }
        grades_set.add(str(r["class_grade"]))
        exams_map[str(r["exam_uuid"])] = str(r["exam_name"])
    for s in all_scoped_students:
        levels_set.add(s["latest_rating"])

    canonical_grades = [g.value for g in models.Grades if g.value in grades_set]
    extra_grades = sorted(g for g in grades_set if g not in set(canonical_grades))

    return {
        "role_view": scope.role_view,
        "can_drill_down_full_result": scope.can_drill_down_full_result,
        "kpis": {
            "avg_fluency_pct": avg_fluency,
            "avg_comprehension_pct": avg_comp,
            "students_assessed": total_students,
            "classes_covered": len(distinct_classes),
            "exams_taken": len(distinct_exams_taken),
            "predominant_rating": predominant_rating,
        },
        "reading_level_distribution": distribution,
        "skills_breakdown": _compute_skill_breakdown(filtered_rows),
        "progress_timeline": timeline,
        "intervention_students": interventions,
        "filter_options": {
            "schools": (
                sorted(
                    [{"id": k, "name": v} for k, v in schools_map.items()],
                    key=lambda x: x["name"].lower(),
                )
                if scope.role_view != "student"
                else []
            ),
            "classes": (
                sorted(classes_map.values(), key=lambda x: x["name"].lower())
                if scope.role_view != "student"
                else []
            ),
            "grades": (
                canonical_grades + extra_grades
                if scope.role_view != "student"
                else []
            ),
            "exams": sorted(
                [{"id": k, "name": v} for k, v in exams_map.items()],
                key=lambda x: x["name"].lower(),
            ),
            "reading_levels": (
                [r.value for r in READING_LEVEL_ORDER if r.value in levels_set]
                if scope.role_view != "student"
                else []
            ),
        },
    }


def compute_students_page_from_rows(
    raw_rows: typing.Sequence[dict[str, typing.Any]],
    scope: DashboardAccessScope,
    filters: DashboardFilters,
    kpi_config: DashboardKpiConfig,
    *,
    page: int,
    page_size: int,
    sort_by: str,
    sort_dir: str,
) -> dict[str, typing.Any]:
    students, _ = _dedupe_and_enrich_rows(
        raw_rows, scope, filters, apply_non_student_filters=True
    )
    enriched_items = [
        {
            "student_uuid": s["student_uuid"],
            "student_name": s["student_name"],
            "school_uuid": s["school_uuid"],
            "school_name": s["school_name"],
            "class_uuid": s["class_uuid"],
            "class_name": s["class_name"],
            "class_grade": s["class_grade"],
            "exams_taken": s["exams_taken"],
            "fluency_pct": _round_opt(s["fluency_pct"]),
            "comprehension_pct": _round_opt(s["comprehension_pct"]),
            "latest_rating": s["latest_rating"],
            "latest_activity": s["latest_activity"],
            "intervention_reasons": compute_intervention_reasons(
                fluency_pct=_round_opt(s["fluency_pct"]),
                comprehension_pct=_round_opt(s["comprehension_pct"]),
                latest_rating=s["latest_rating"],
                kpi_config=kpi_config,
            ),
        }
        for s in students
    ]

    reverse = sort_dir == "desc"

    def _sort_key(item: dict[str, typing.Any]) -> typing.Any:
        if sort_by == "name":
            return item["student_name"].lower()
        if sort_by == "fluency":
            val = item["fluency_pct"]
            return (-1.0 if val is None else float(val), item["student_name"].lower())
        if sort_by == "comprehension":
            val = item["comprehension_pct"]
            return (-1.0 if val is None else float(val), item["student_name"].lower())
        if sort_by == "exams":
            return (int(item["exams_taken"]), item["student_name"].lower())
        return (item["latest_activity"], item["student_name"].lower())

    enriched_items.sort(key=_sort_key, reverse=reverse)
    total = len(enriched_items)
    pages = (total + page_size - 1) // page_size if total > 0 else 1
    start = (page - 1) * page_size
    page_items = enriched_items[start : start + page_size]
    return {
        "items": page_items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }


def compute_student_detail_from_rows(
    raw_rows: typing.Sequence[dict[str, typing.Any]],
    scope: DashboardAccessScope,
    student_uuid: str,
    filters: DashboardFilters,
    kpi_config: DashboardKpiConfig,
    *,
    include_word_arrays: bool = False,
) -> dict[str, typing.Any]:
    # Force student_uuid match within the authorized scope
    student_scope = DashboardAccessScope(
        role_view="student" if scope.role_view == "student" else scope.role_view,
        allowed_organizations=scope.allowed_organizations,
        allowed_groups=scope.allowed_groups,
        student_uuid=student_uuid if scope.role_view == "student" else None,
        is_empty=scope.is_empty,
        can_drill_down_full_result=scope.can_drill_down_full_result,
    )
    narrowed_rows = [
        r for r in raw_rows if str(r.get("student_uuid")) == student_uuid
    ]
    students, filtered_rows = _dedupe_and_enrich_rows(
        narrowed_rows,
        student_scope,
        DashboardFilters(
            exam_id=filters.exam_id,
            start_date=filters.start_date,
            end_date=filters.end_date,
        ),
        apply_non_student_filters=False,
    )
    if not students:
        return {
            "student": None,
            "skills": _compute_skill_breakdown([]),
            "exams": [],
        }

    s = students[0]
    by_exam: dict[str, list[dict[str, typing.Any]]] = {}
    for r in filtered_rows:
        by_exam.setdefault(str(r["exam_uuid"]), []).append(r)

    exams_out: list[dict[str, typing.Any]] = []
    for exam_id, e_rows in by_exam.items():
        e_rows_sorted = sorted(
            e_rows, key=lambda r: _as_utc(r["response_timestamp"])
        )
        f_hits = 0
        f_words = 0
        c_ok = 0
        c_tot = 0
        questions_out: list[dict[str, typing.Any]] = []
        for r in e_rows_sorted:
            qtype = r.get("question_type")
            qwords = int(r.get("question_amount_words") or 0)
            rhits = int(r.get("response_amount_hits") or 0)
            q_fluency: float | None = None
            if qtype in FLUENCY_QUESTION_TYPES or (qtype is None and qwords > 0):
                f_hits += rhits
                f_words += qwords
                q_fluency = round((rhits / qwords) * 100.0, 1) if qwords > 0 else None
            elif (
                qtype in COMPREHENSION_QUESTION_TYPES
                and r.get("ai_is_correct") is not None
            ):
                c_tot += 1
                if r.get("ai_is_correct") is True:
                    c_ok += 1

            resp_words = r.get("response_words") or []
            q_entry: dict[str, typing.Any] = {
                "question_uuid": str(r["question_uuid"]),
                "question_name": r.get("question_name") or None,
                "question_type": qtype,
                "response_timestamp": _as_utc(r["response_timestamp"]),
                "hits": rhits if is_fluency_question_type(qtype) else None,
                "total_words": qwords if is_fluency_question_type(qtype) else None,
                "fluency_pct": q_fluency,
                "response_text": (
                    " ".join(str(w) for w in resp_words) if resp_words else None
                ),
                "ai_is_correct": r.get("ai_is_correct"),
                "ai_feedback": r.get("ai_feedback"),
            }
            if include_word_arrays:
                q_entry["question_words"] = [
                    str(w) for w in (r.get("question_words") or [])
                ]
                q_entry["response_words"] = [str(w) for w in resp_words]
            questions_out.append(q_entry)

        exams_out.append(
            {
                "exam_uuid": exam_id,
                "exam_name": str(e_rows_sorted[0]["exam_name"]),
                "exam_grade": str(e_rows_sorted[0]["exam_grade"]),
                "completed_at": e_rows_sorted[0]["exam_latest_ts"],
                "exam_status": str(e_rows_sorted[0]["authoritative_exam_status"]),
                "reading_level": str(e_rows_sorted[0]["exam_user_rating"]),
                "fluency_pct": _round_opt(
                    (f_hits / f_words) * 100.0 if f_words > 0 else None
                ),
                "comprehension_pct": _round_opt(
                    (c_ok / c_tot) * 100.0 if c_tot > 0 else None
                ),
                "questions": questions_out,
            }
        )
    exams_out.sort(key=lambda item: item["completed_at"], reverse=True)

    return {
        "student": {
            "student_uuid": s["student_uuid"],
            "student_name": s["student_name"],
            "school_uuid": s["school_uuid"],
            "school_name": s["school_name"],
            "class_uuid": s["class_uuid"],
            "class_name": s["class_name"],
            "class_grade": s["class_grade"],
            "exams_taken": s["exams_taken"],
            "fluency_pct": _round_opt(s["fluency_pct"]),
            "comprehension_pct": _round_opt(s["comprehension_pct"]),
            "latest_rating": s["latest_rating"],
            "latest_activity": s["latest_activity"],
            "intervention_reasons": compute_intervention_reasons(
                fluency_pct=_round_opt(s["fluency_pct"]),
                comprehension_pct=_round_opt(s["comprehension_pct"]),
                latest_rating=s["latest_rating"],
                kpi_config=kpi_config,
            ),
        },
        "skills": _compute_skill_breakdown(filtered_rows),
        "exams": exams_out,
    }


def compute_exams_cohorts_from_rows(
    raw_rows: typing.Sequence[dict[str, typing.Any]],
    scope: DashboardAccessScope,
    filters: DashboardFilters,
) -> dict[str, typing.Any]:
    students, filtered_rows = _dedupe_and_enrich_rows(
        raw_rows, scope, filters, apply_non_student_filters=True
    )

    def _summarize_group(
        rows_list: list[dict[str, typing.Any]],
    ) -> tuple[float | None, float | None, int, int]:
        # Equal-weight per student within the group
        per_s_flu: dict[str, list[int]] = {}
        per_s_comp: dict[str, list[int]] = {}
        student_set: set[str] = set()
        exam_pairs: set[tuple[str, str]] = set()
        for r in rows_list:
            su = str(r["student_uuid"])
            student_set.add(su)
            exam_pairs.add((su, str(r["exam_uuid"])))
            qtype = r.get("question_type")
            qwords = int(r.get("question_amount_words") or 0)
            rhits = int(r.get("response_amount_hits") or 0)
            if qtype in FLUENCY_QUESTION_TYPES or (qtype is None and qwords > 0):
                bucket = per_s_flu.setdefault(su, [0, 0])
                bucket[0] += rhits
                bucket[1] += qwords
            elif (
                qtype in COMPREHENSION_QUESTION_TYPES
                and r.get("ai_is_correct") is not None
            ):
                bucket = per_s_comp.setdefault(su, [0, 0])
                bucket[1] += 1
                if r.get("ai_is_correct") is True:
                    bucket[0] += 1

        flu_vals = [
            (h / w) * 100.0 for h, w in per_s_flu.values() if w > 0
        ]
        comp_vals = [
            (c / t) * 100.0 for c, t in per_s_comp.values() if t > 0
        ]
        return (
            round(sum(flu_vals) / len(flu_vals), 1) if flu_vals else None,
            round(sum(comp_vals) / len(comp_vals), 1) if comp_vals else None,
            len(student_set),
            len(exam_pairs),
        )

    by_exam: dict[str, list[dict[str, typing.Any]]] = {}
    by_class: dict[str, list[dict[str, typing.Any]]] = {}
    by_school: dict[str, list[dict[str, typing.Any]]] = {}
    for r in filtered_rows:
        by_exam.setdefault(str(r["exam_uuid"]), []).append(r)
        by_class.setdefault(str(r["class_uuid"]), []).append(r)
        by_school.setdefault(str(r["school_uuid"]), []).append(r)

    exams_list = []
    for exam_id, rows_list in by_exam.items():
        flu, comp, s_cnt, _ = _summarize_group(rows_list)
        exams_list.append(
            {
                "exam_uuid": exam_id,
                "exam_name": str(rows_list[0]["exam_name"]),
                "exam_grade": str(rows_list[0]["exam_grade"]),
                "students_assessed": s_cnt,
                "fluency_pct": flu,
                "comprehension_pct": comp,
            }
        )
    exams_list.sort(key=lambda x: str(x["exam_name"]).lower())

    classes_list = []
    for class_id, rows_list in by_class.items():
        flu, comp, s_cnt, ex_cnt = _summarize_group(rows_list)
        classes_list.append(
            {
                "class_uuid": class_id,
                "class_name": str(rows_list[0]["class_name"]),
                "class_grade": str(rows_list[0]["class_grade"]),
                "school_name": str(rows_list[0]["school_name"]),
                "students_assessed": s_cnt,
                "exams_taken": ex_cnt,
                "fluency_pct": flu,
                "comprehension_pct": comp,
            }
        )
    classes_list.sort(key=lambda x: str(x["class_name"]).lower())

    schools_list = []
    for school_id, rows_list in by_school.items():
        flu, comp, s_cnt, ex_cnt = _summarize_group(rows_list)
        schools_list.append(
            {
                "school_uuid": school_id,
                "school_name": str(rows_list[0]["school_name"]),
                "classes_count": len({str(r["class_uuid"]) for r in rows_list}),
                "students_assessed": s_cnt,
                "exams_taken": ex_cnt,
                "fluency_pct": flu,
                "comprehension_pct": comp,
            }
        )
    schools_list.sort(key=lambda x: str(x["school_name"]).lower())

    _ = students
    return {
        "exams": exams_list,
        "classes": classes_list,
        "schools": schools_list,
    }
