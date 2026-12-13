"""Module with the Google Cloud BigQuery implementation of AnalyticalResult."""

from __future__ import annotations

import asyncio
import dataclasses
import functools
import json
import logging
import re
import typing
from datetime import datetime

from google.cloud import bigquery
from google.oauth2 import service_account

from api import errors, helpers, models, ports
from api.domain import dashboard as dashboard_domain
from api.helpers.schemas import AnalyticalResult as Result

logger = logging.getLogger(__name__)

_SAFE_PROJECT_RE = re.compile(r"^[a-zA-Z0-9._:-]{1,128}$")
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,1023}$")
_BQ_QUERY_TIMEOUT_SECONDS = 30.0
_BQ_INSERT_TIMEOUT_SECONDS = 15.0
_BQ_MAX_BYTES_BILLED = 1_073_741_824  # 1 GiB safety cap per analytical query
_COHORT_QUERY_LIMIT = 500
_DETAIL_ROWS_LIMIT = 2000

# Source: https://cloud.google.com/bigquery/docs/managing-table-schemas#add_columns
# BigQuery GoogleSQL DDL uses BOOL and FLOAT64 (unlike REST schema.json BOOLEAN/FLOAT).
_SCHEMA_EVOLUTION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("result_uuid", "STRING"),
    ("question_type", "STRING"),
    ("question_name", "STRING"),
    ("ai_is_correct", "BOOL"),
    ("ai_feedback", "STRING"),
    ("user_accuracy", "FLOAT64"),
    ("total_accuracy", "FLOAT64"),
    ("exam_user_status", "STRING"),
    ("synced_at", "TIMESTAMP"),
)

_SORT_SQL_MAP: dict[str, str] = {
    "name": "LOWER(student_name)",
    "fluency": "COALESCE(fluency_pct, -1.0)",
    "comprehension": "COALESCE(comprehension_pct, -1.0)",
    "exams": "exams_taken",
    "latest_activity": "latest_activity",
}


class BigQuery(ports.AnalyticalResult):
    """Implementation of Google Cloud BigQuery analytical store."""

    def __init__(
        self, project_id: str, dataset: str, table_name: str, creds_path: str
    ) -> None:
        credentials = None
        if creds_path:
            credentials = (
                service_account.Credentials.from_service_account_file(  # type: ignore[no-untyped-call]
                    creds_path
                )
            )
        self.client = bigquery.Client(project=project_id, credentials=credentials)
        self.project_id = project_id
        self.dataset = dataset
        self.table_name = table_name
        self._schema_ensured = False
        self._schema_lock = asyncio.Lock()

    def _table_id(self) -> str:
        if (
            not _SAFE_PROJECT_RE.fullmatch(self.project_id)
            or not _SAFE_IDENT_RE.fullmatch(self.dataset)
            or not _SAFE_IDENT_RE.fullmatch(self.table_name)
        ):
            raise errors.DashboardQueryError()
        return f"{self.project_id}.{self.dataset}.{self.table_name}"

    def _table_expr(self) -> str:
        return f"`{self._table_id()}`"

    async def ensure_schema(self) -> None:
        """Idempotently append new nullable columns to student_results in-place."""
        if self._schema_ensured:
            return
        async with self._schema_lock:
            if self._schema_ensured:
                return
            add_clauses = ", ".join(
                f"ADD COLUMN IF NOT EXISTS {col} {col_type}"
                for col, col_type in _SCHEMA_EVOLUTION_COLUMNS
            )
            ddl = f"ALTER TABLE {self._table_expr()} {add_clauses}"
            try:
                job = await asyncio.to_thread(functools.partial(self.client.query, ddl))
                await asyncio.to_thread(
                    functools.partial(job.result, timeout=_BQ_QUERY_TIMEOUT_SECONDS)
                )
                self._schema_ensured = True
            except Exception:
                logger.warning(
                    "BigQuery lazy schema evolution failed; continuing safely.",
                    exc_info=True,
                )

    async def _run_query(
        self,
        sql: str,
        params: typing.Sequence[dashboard_domain.BQParam] | None = None,
    ) -> list[dict[str, typing.Any]]:
        await self.ensure_schema()
        job_config = bigquery.QueryJobConfig(
            query_parameters=list(params or []),
            maximum_bytes_billed=_BQ_MAX_BYTES_BILLED,
        )
        query_job: typing.Any = None
        try:
            query_job = await asyncio.to_thread(
                functools.partial(self.client.query, sql, job_config=job_config)
            )
            rows = await asyncio.to_thread(
                functools.partial(query_job.result, timeout=_BQ_QUERY_TIMEOUT_SECONDS)
            )
            return [dict(row) for row in rows]
        except TimeoutError as exc:
            if query_job is not None:
                try:
                    await asyncio.to_thread(query_job.cancel)
                except Exception:
                    logger.warning("Failed to cancel timed-out BigQuery job.")
            logger.error("BigQuery analytical query timed out.", exc_info=True)
            raise errors.DashboardQueryError() from exc
        except Exception as exc:
            logger.error("BigQuery analytical query failed.", exc_info=True)
            raise errors.DashboardQueryError() from exc

    @staticmethod
    def _serialize_result(result: Result) -> dict[str, typing.Any]:
        payload: dict[str, typing.Any] = json.loads(
            json.dumps(dataclasses.asdict(result), cls=helpers.CustomEncoder)
        )
        return payload

    async def save(self, result: Result) -> typing.Sequence[dict[str, typing.Any]]:
        """Stream a single result row to BigQuery via insert_rows_json."""
        await self.ensure_schema()
        payload = self._serialize_result(result)
        row_ids = [str(result.result_uuid)] if result.result_uuid is not None else None
        # Source: https://cloud.google.com/bigquery/docs/streaming-data-into-bigquery
        response: typing.Sequence[dict[str, typing.Any]] = await asyncio.to_thread(
            functools.partial(
                self.client.insert_rows_json,
                self._table_id(),
                [payload],
                row_ids=row_ids,
                ignore_unknown_values=True,
                timeout=_BQ_INSERT_TIMEOUT_SECONDS,
            )
        )
        return response

    async def save_batch(self, results: typing.Sequence[Result]) -> int:
        """Append reconciled rows via free batch load_table_from_json (no DML)."""
        if not results:
            return 0
        await self.ensure_schema()
        payloads = [self._serialize_result(item) for item in results]
        # Source: https://cloud.google.com/bigquery/docs/batch-loading-data
        job_config = bigquery.LoadJobConfig(
            write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
            ignore_unknown_values=True,
        )
        load_job = await asyncio.to_thread(
            functools.partial(
                self.client.load_table_from_json,
                payloads,
                self._table_id(),
                job_config=job_config,
            )
        )
        await asyncio.to_thread(
            functools.partial(load_job.result, timeout=120.0)
        )
        return int(load_job.output_rows or len(payloads))

    async def get_existing_sync_fingerprints(
        self,
    ) -> dict[tuple[str, str, str], tuple[typing.Any, ...]]:
        sql = f"""
        SELECT
            student_uuid,
            exam_uuid,
            question_uuid,
            result_uuid,
            question_type,
            ai_is_correct,
            user_rating,
            exam_user_status,
            response_amount_hits,
            question_amount_words,
            user_accuracy,
            total_accuracy
        FROM {self._table_expr()}
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY student_uuid, exam_uuid, question_uuid
            ORDER BY COALESCE(synced_at, response_timestamp) DESC,
                     response_timestamp DESC,
                     result_uuid DESC NULLS LAST
        ) = 1
        """
        rows = await self._run_query(sql)
        return {
            (
                str(r["student_uuid"]),
                str(r["exam_uuid"]),
                str(r["question_uuid"]),
            ): dashboard_domain.row_sync_fingerprint(r)
            for r in rows
        }

    async def get_student_results(
        self,
        school_region: str | None = None,
        school_city: str | None = None,
        exam_name: str | None = None,
        school_name: str | None = None,
        class_name: str | None = None,
        exam_start_date: datetime | None = None,
        exam_end_date: datetime | None = None,
        organizations: list[str] | None = None,
        groups: list[str] | None = None,
        student_uuid: str | None = None,
    ) -> typing.Sequence[dict[str, typing.Any]]:
        """Legacy endpoint query (hardened fail-closed for empty lists & student)."""
        if organizations is not None and len(organizations) == 0:
            return []
        if groups is not None and len(groups) == 0:
            return []

        fields: list[str] = []
        query_parameters: list[dashboard_domain.BQParam] = []
        if school_region:
            fields.append("school_region=@school_region_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter(
                    "school_region_param", "STRING", school_region
                )
            )
        if school_city:
            fields.append("school_city=@school_city_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter(
                    "school_city_param", "STRING", school_city
                )
            )
        if exam_name:
            fields.append("exam_name=@exam_name_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter("exam_name_param", "STRING", exam_name)
            )
        if school_name:
            fields.append("school_name=@school_name_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter(
                    "school_name_param", "STRING", school_name
                )
            )
        if class_name:
            fields.append("class_name=@class_name_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter("class_name_param", "STRING", class_name)
            )
        if exam_start_date:
            fields.append("exam_start_date>=@exam_start_date_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter(
                    "exam_start_date_param", "TIMESTAMP", exam_start_date
                )
            )
        if exam_end_date:
            fields.append("exam_end_date<=@exam_end_date_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter(
                    "exam_end_date_param", "TIMESTAMP", exam_end_date
                )
            )
        if organizations is not None:
            fields.append("school_uuid IN UNNEST(@organizations_param)")
            query_parameters.append(
                bigquery.ArrayQueryParameter(
                    "organizations_param", "STRING", organizations
                )
            )
        if groups is not None:
            fields.append("class_uuid IN UNNEST(@groups_param)")
            query_parameters.append(
                bigquery.ArrayQueryParameter("groups_param", "STRING", groups)
            )
        if student_uuid is not None:
            fields.append("student_uuid=@student_uuid_param")
            query_parameters.append(
                bigquery.ScalarQueryParameter(
                    "student_uuid_param", "STRING", student_uuid
                )
            )

        where_clause = f"WHERE {' AND '.join(fields)}" if fields else ""
        query = (
            f"SELECT * FROM {self._table_expr()} {where_clause} "
            f"QUALIFY ROW_NUMBER() OVER ("
            f"PARTITION BY student_uuid, exam_uuid, question_uuid "
            f"ORDER BY COALESCE(synced_at, response_timestamp) DESC, "
            f"response_timestamp DESC, result_uuid DESC NULLS LAST"
            f") = 1 "
            f"ORDER BY response_timestamp DESC LIMIT 1000"
        )
        return await self._run_query(query, query_parameters)

    async def get_dashboard_overview(
        self,
        scope: dashboard_domain.DashboardAccessScope,
        filters: dashboard_domain.DashboardFilters,
        kpi_config: dashboard_domain.DashboardKpiConfig,
    ) -> dict[str, typing.Any]:
        if scope.is_empty:
            return dashboard_domain.compute_overview_from_rows(
                [], scope, filters, kpi_config
            )
        cte_sql, params = dashboard_domain.build_deduped_base_cte(
            self._table_expr(), scope, filters
        )
        opt_cte_sql, opt_params = dashboard_domain.build_deduped_base_cte(
            self._table_expr(),
            scope.for_filter_options(),
            dashboard_domain.DashboardFilters(),
            include_non_student_filters=False,
        )

        # 1. KPIs
        kpi_sql = (
            cte_sql
            + """
        SELECT
            ROUND(AVG(fluency_pct), 1) AS avg_fluency_pct,
            ROUND(AVG(comprehension_pct), 1) AS avg_comprehension_pct,
            COUNT(DISTINCT student_uuid) AS students_assessed,
            (SELECT COUNT(DISTINCT class_uuid) FROM filtered_rows) AS classes_covered,
            (SELECT COUNT(DISTINCT CONCAT(student_uuid, '::', exam_uuid))
             FROM filtered_rows) AS exams_taken
        FROM filtered_students
        """
        )
        # 2. Reading Level Distribution
        dist_sql = (
            cte_sql
            + """
        SELECT latest_rating AS level, COUNT(*) AS count
        FROM filtered_students
        GROUP BY latest_rating
        """
        )
        # 3. Skills Breakdown
        skills_sql = (
            cte_sql
            + """
        SELECT
            ROUND(
                SAFE_DIVIDE(
                    SUM(IF(question_type IN ('words', 'complex_words', 'phrases')
                           OR (question_type IS NULL AND question_amount_words > 0),
                           response_amount_hits, 0)),
                    NULLIF(
                        SUM(IF(question_type IN ('words', 'complex_words', 'phrases')
                               OR (question_type IS NULL AND question_amount_words > 0),
                               question_amount_words, 0)),
                        0
                    )
                ) * 100.0,
                1
            ) AS oral_reading_fluency_pct,
            COUNTIF(question_type IN ('words', 'complex_words', 'phrases')
                    OR (question_type IS NULL AND question_amount_words > 0))
                AS oral_reading_fluency_cnt,
            ROUND(
                SAFE_DIVIDE(
                    COUNTIF(question_type IN ('multiple_choice', 'understanding_check')
                            AND ai_is_correct IS TRUE),
                    NULLIF(
                        COUNTIF(
                            question_type IN ('multiple_choice', 'understanding_check')
                            AND ai_is_correct IS NOT NULL
                        ), 0
                    )
                ) * 100.0, 1
            ) AS text_comprehension_pct,
            COUNTIF(question_type IN ('multiple_choice', 'understanding_check')
                    AND ai_is_correct IS NOT NULL) AS text_comprehension_cnt,
            ROUND(
                SAFE_DIVIDE(
                    COUNTIF(question_type = 'logical_situations'
                            AND ai_is_correct IS TRUE),
                    NULLIF(COUNTIF(question_type = 'logical_situations'
                                   AND ai_is_correct IS NOT NULL), 0)
                ) * 100.0, 1
            ) AS critical_thinking_pct,
            COUNTIF(question_type = 'logical_situations'
                    AND ai_is_correct IS NOT NULL) AS critical_thinking_cnt,
            ROUND(
                SAFE_DIVIDE(
                    COUNTIF(question_type = 'short_explanations'
                            AND ai_is_correct IS TRUE),
                    NULLIF(COUNTIF(question_type = 'short_explanations'
                                   AND ai_is_correct IS NOT NULL), 0)
                ) * 100.0, 1
            ) AS communication_problem_solving_pct,
            COUNTIF(question_type = 'short_explanations'
                    AND ai_is_correct IS NOT NULL) AS communication_problem_solving_cnt,
            ROUND(
                SAFE_DIVIDE(
                    COUNTIF(question_type = 'specific_knowledge'
                            AND ai_is_correct IS TRUE),
                    NULLIF(COUNTIF(question_type = 'specific_knowledge'
                                   AND ai_is_correct IS NOT NULL), 0)
                ) * 100.0, 1
            ) AS specific_knowledge_pct,
            COUNTIF(question_type = 'specific_knowledge'
                    AND ai_is_correct IS NOT NULL) AS specific_knowledge_cnt
        FROM filtered_rows
        """
        )
        # 4. Progress Timeline
        timeline_sql = (
            cte_sql
            + """
        SELECT
            exam_uuid,
            ANY_VALUE(exam_name) AS exam_name,
            FORMAT_TIMESTAMP('%Y-%m-%d', MAX(response_timestamp)) AS date,
            ROUND(
                SAFE_DIVIDE(
                    SUM(IF(question_type IN ('words', 'complex_words', 'phrases')
                           OR (question_type IS NULL AND question_amount_words > 0),
                           response_amount_hits, 0)),
                    NULLIF(
                        SUM(IF(question_type IN ('words', 'complex_words', 'phrases')
                               OR (question_type IS NULL AND question_amount_words > 0),
                               question_amount_words, 0)),
                        0
                    )
                ) * 100.0, 1
            ) AS fluency_pct,
            ROUND(
                SAFE_DIVIDE(
                    COUNTIF(question_type IN (
                        'multiple_choice', 'understanding_check', 'logical_situations',
                        'short_explanations', 'specific_knowledge'
                    ) AND ai_is_correct IS TRUE),
                    NULLIF(COUNTIF(question_type IN (
                        'multiple_choice', 'understanding_check', 'logical_situations',
                        'short_explanations', 'specific_knowledge'
                    ) AND ai_is_correct IS NOT NULL), 0)
                ) * 100.0, 1
            ) AS comprehension_pct,
            COUNT(DISTINCT student_uuid) AS students_count
        FROM filtered_rows
        GROUP BY exam_uuid
        ORDER BY date ASC, exam_name ASC
        LIMIT 500
        """
        )
        # 5. Filter options (RBAC-scoped without dropdown filters)
        # BigQuery does not allow DISTINCT on STRUCT inside ARRAY_AGG, so we
        # deduplicate each entity by UUID via GROUP BY inside ARRAY(SELECT AS STRUCT).
        options_sql = (
            opt_cte_sql
            + """
        SELECT
            ARRAY(
                SELECT AS STRUCT
                    school_uuid AS id,
                    ANY_VALUE(school_name) AS name
                FROM enriched
                WHERE school_uuid IS NOT NULL
                GROUP BY school_uuid
            ) AS schools,
            ARRAY(
                SELECT AS STRUCT
                    class_uuid AS id,
                    ANY_VALUE(class_name) AS name,
                    ANY_VALUE(class_grade) AS grade,
                    ANY_VALUE(school_uuid) AS school_id
                FROM enriched
                WHERE class_uuid IS NOT NULL
                GROUP BY class_uuid
            ) AS classes,
            ARRAY(
                SELECT DISTINCT class_grade
                FROM enriched
                WHERE class_grade IS NOT NULL
            ) AS grades,
            ARRAY(
                SELECT AS STRUCT
                    exam_uuid AS id,
                    ANY_VALUE(exam_name) AS name
                FROM enriched
                WHERE exam_uuid IS NOT NULL
                GROUP BY exam_uuid
            ) AS exams,
            ARRAY(
                SELECT DISTINCT latest_rating
                FROM student_scores
                WHERE latest_rating IS NOT NULL
            ) AS reading_levels
        """
        )

        # 6. Interventions (educator/admin only)
        intervention_coro: typing.Awaitable[list[dict[str, typing.Any]]]
        if scope.role_view != "student":
            int_params = [
                *params,
                bigquery.ScalarQueryParameter(
                    "flu_int_param",
                    "FLOAT64",
                    float(kpi_config.fluency_intervention_pct),
                ),
                bigquery.ScalarQueryParameter(
                    "comp_int_param",
                    "FLOAT64",
                    float(kpi_config.comprehension_intervention_pct),
                ),
                bigquery.ArrayQueryParameter(
                    "int_levels_param",
                    "STRING",
                    list(kpi_config.intervention_reading_levels),
                ),
            ]
            int_sql = (
                cte_sql
                + f"""
            SELECT
                student_uuid,
                student_name,
                school_name,
                class_name,
                class_grade,
                ROUND(fluency_pct, 1) AS fluency_pct,
                ROUND(comprehension_pct, 1) AS comprehension_pct,
                latest_rating
            FROM filtered_students
            WHERE (fluency_pct IS NOT NULL AND ROUND(fluency_pct, 1) < @flu_int_param)
               OR (
                   comprehension_pct IS NOT NULL
                   AND ROUND(comprehension_pct, 1) < @comp_int_param
               )
               OR (latest_rating IN UNNEST(@int_levels_param))
            ORDER BY LEAST(
                COALESCE(fluency_pct, 100.0), COALESCE(comprehension_pct, 100.0)
            ) ASC, LOWER(student_name) ASC
            LIMIT {dashboard_domain.OVERVIEW_INTERVENTION_LIMIT}
            """
            )
            intervention_coro = self._run_query(int_sql, int_params)
        else:
            intervention_coro = asyncio.sleep(0, result=[])

        (
            kpi_rows,
            dist_rows,
            skills_rows,
            timeline_rows,
            opt_rows,
            int_rows,
        ) = await asyncio.gather(
            self._run_query(kpi_sql, params),
            self._run_query(dist_sql, params),
            self._run_query(skills_sql, params),
            self._run_query(timeline_sql, params),
            self._run_query(options_sql, opt_params),
            intervention_coro,
        )

        kpi = kpi_rows[0] if kpi_rows else {}
        total_students = int(kpi.get("students_assessed") or 0)
        rating_counts = {str(r["level"]): int(r["count"]) for r in dist_rows}
        predominant = (
            max(
                rating_counts.items(),
                key=lambda kv: (kv[1], -dashboard_domain.reading_level_rank(kv[0])),
            )[0]
            if rating_counts
            else None
        )
        distribution = [
            {
                "level": rating.value,
                "count": rating_counts[rating.value],
                "percentage": (
                    round((rating_counts[rating.value] / total_students) * 100.0, 1)
                    if total_students > 0
                    else 0.0
                ),
            }
            for rating in dashboard_domain.READING_LEVEL_ORDER
            if rating.value in rating_counts
        ]

        sr = skills_rows[0] if skills_rows else {}
        skills = [
            {
                "skill_key": key,
                "score_pct": sr.get(f"{key}_pct"),
                "question_count": int(sr.get(f"{key}_cnt") or 0),
            }
            for key in dashboard_domain.SKILL_KEYS
        ]

        interventions = [
            {
                "student_uuid": str(r["student_uuid"]),
                "student_name": str(r["student_name"]),
                "school_name": str(r["school_name"]),
                "class_name": str(r["class_name"]),
                "class_grade": str(r["class_grade"]),
                "fluency_pct": r.get("fluency_pct"),
                "comprehension_pct": r.get("comprehension_pct"),
                "latest_rating": str(r["latest_rating"]),
                "reasons": dashboard_domain.compute_intervention_reasons(
                    fluency_pct=r.get("fluency_pct"),
                    comprehension_pct=r.get("comprehension_pct"),
                    latest_rating=r.get("latest_rating"),
                    kpi_config=kpi_config,
                ),
            }
            for r in int_rows
        ]

        opt = opt_rows[0] if opt_rows else {}
        raw_grades = set(opt.get("grades") or [])
        canonical_grades = [g.value for g in models.Grades if g.value in raw_grades]
        extra_grades = sorted(g for g in raw_grades if g not in set(canonical_grades))
        raw_levels = set(opt.get("reading_levels") or [])

        return {
            "role_view": scope.role_view,
            "can_drill_down_full_result": scope.can_drill_down_full_result,
            "kpis": {
                "avg_fluency_pct": kpi.get("avg_fluency_pct"),
                "avg_comprehension_pct": kpi.get("avg_comprehension_pct"),
                "students_assessed": total_students,
                "classes_covered": int(kpi.get("classes_covered") or 0),
                "exams_taken": int(kpi.get("exams_taken") or 0),
                "predominant_rating": predominant,
            },
            "reading_level_distribution": distribution,
            "skills_breakdown": skills,
            "progress_timeline": [
                {
                    "exam_uuid": str(r["exam_uuid"]),
                    "exam_name": str(r["exam_name"]),
                    "date": str(r["date"]),
                    "fluency_pct": r.get("fluency_pct"),
                    "comprehension_pct": r.get("comprehension_pct"),
                    "students_count": int(r.get("students_count") or 0),
                }
                for r in timeline_rows
            ],
            "intervention_students": interventions,
            "filter_options": {
                "schools": (
                    sorted(
                        [dict(s) for s in (opt.get("schools") or [])],
                        key=lambda x: str(x["name"]).lower(),
                    )
                    if scope.role_view != "student"
                    else []
                ),
                "classes": (
                    sorted(
                        [dict(c) for c in (opt.get("classes") or [])],
                        key=lambda x: str(x["name"]).lower(),
                    )
                    if scope.role_view != "student"
                    else []
                ),
                "grades": (
                    canonical_grades + extra_grades
                    if scope.role_view != "student"
                    else []
                ),
                "exams": sorted(
                    [dict(e) for e in (opt.get("exams") or [])],
                    key=lambda x: str(x["name"]).lower(),
                ),
                "reading_levels": (
                    [
                        r.value
                        for r in dashboard_domain.READING_LEVEL_ORDER
                        if r.value in raw_levels
                    ]
                    if scope.role_view != "student"
                    else []
                ),
            },
        }

    async def list_dashboard_students(
        self,
        scope: dashboard_domain.DashboardAccessScope,
        filters: dashboard_domain.DashboardFilters,
        kpi_config: dashboard_domain.DashboardKpiConfig,
        *,
        page: int,
        page_size: int,
        sort_by: str,
        sort_dir: str,
    ) -> dict[str, typing.Any]:
        if scope.is_empty:
            return dashboard_domain.compute_students_page_from_rows(
                [],
                scope,
                filters,
                kpi_config,
                page=page,
                page_size=page_size,
                sort_by=sort_by,
                sort_dir=sort_dir,
            )
        cte_sql, params = dashboard_domain.build_deduped_base_cte(
            self._table_expr(), scope, filters
        )
        order_col = _SORT_SQL_MAP.get(sort_by, _SORT_SQL_MAP["fluency"])
        direction = "ASC" if sort_dir == "asc" else "DESC"
        offset = (page - 1) * page_size
        query_params = [
            *params,
            bigquery.ScalarQueryParameter("limit_param", "INT64", page_size),
            bigquery.ScalarQueryParameter("offset_param", "INT64", offset),
        ]
        sql = (
            cte_sql
            + f"""
        SELECT
            student_uuid,
            student_name,
            school_uuid,
            school_name,
            class_uuid,
            class_name,
            class_grade,
            exams_taken,
            ROUND(fluency_pct, 1) AS fluency_pct,
            ROUND(comprehension_pct, 1) AS comprehension_pct,
            latest_rating,
            latest_activity,
            COUNT(*) OVER() AS total_count
        FROM filtered_students
        ORDER BY {order_col} {direction}, LOWER(student_name) ASC
        LIMIT @limit_param OFFSET @offset_param
        """
        )
        rows = await self._run_query(sql, query_params)
        total = int(rows[0]["total_count"]) if rows else 0
        pages = (total + page_size - 1) // page_size if total > 0 else 1
        items = [
            {
                "student_uuid": str(r["student_uuid"]),
                "student_name": str(r["student_name"]),
                "school_uuid": str(r["school_uuid"]),
                "school_name": str(r["school_name"]),
                "class_uuid": str(r["class_uuid"]),
                "class_name": str(r["class_name"]),
                "class_grade": str(r["class_grade"]),
                "exams_taken": int(r["exams_taken"]),
                "fluency_pct": r.get("fluency_pct"),
                "comprehension_pct": r.get("comprehension_pct"),
                "latest_rating": str(r["latest_rating"]),
                "latest_activity": r["latest_activity"],
                "intervention_reasons": (
                    dashboard_domain.compute_intervention_reasons(
                        fluency_pct=r.get("fluency_pct"),
                        comprehension_pct=r.get("comprehension_pct"),
                        latest_rating=r.get("latest_rating"),
                        kpi_config=kpi_config,
                    )
                ),
            }
            for r in rows
        ]
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": pages,
        }

    async def get_dashboard_student_detail(
        self,
        scope: dashboard_domain.DashboardAccessScope,
        student_uuid: str,
        filters: dashboard_domain.DashboardFilters,
        kpi_config: dashboard_domain.DashboardKpiConfig,
    ) -> dict[str, typing.Any]:
        if scope.is_empty:
            return dashboard_domain.compute_student_detail_from_rows(
                [], scope, student_uuid, filters, kpi_config
            )
        student_only_scope = dashboard_domain.DashboardAccessScope(
            role_view=scope.role_view,
            allowed_organizations=scope.allowed_organizations,
            allowed_groups=scope.allowed_groups,
            student_uuid=student_uuid if scope.role_view == "student" else None,
            is_empty=scope.is_empty,
            can_drill_down_full_result=scope.can_drill_down_full_result,
        )
        cte_sql, params = dashboard_domain.build_deduped_base_cte(
            self._table_expr(),
            student_only_scope,
            dashboard_domain.DashboardFilters(
                exam_id=filters.exam_id,
                start_date=filters.start_date,
                end_date=filters.end_date,
            ),
            include_non_student_filters=False,
        )
        query_params = [
            *params,
            bigquery.ScalarQueryParameter(
                "detail_student_uuid_param", "STRING", student_uuid
            ),
        ]
        sql = (
            cte_sql
            + """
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
            question_uuid,
            question_name,
            question_type,
            question_amount_words,
            response_words,
            response_amount_hits,
            response_timestamp,
            exam_user_rating AS user_rating,
            authoritative_exam_status AS exam_user_status,
            ai_is_correct,
            ai_feedback,
            result_uuid,
            synced_at
        FROM enriched
        WHERE student_uuid = @detail_student_uuid_param
        ORDER BY response_timestamp DESC
        LIMIT 2000
        """
        )
        rows = await self._run_query(sql, query_params)
        return dashboard_domain.compute_student_detail_from_rows(
            rows, student_only_scope, student_uuid, filters, kpi_config
        )

    async def get_dashboard_student_deficit_detail(
        self,
        scope: dashboard_domain.DashboardAccessScope,
        student_uuid: str,
        filters: dashboard_domain.DashboardFilters,
        kpi_config: dashboard_domain.DashboardKpiConfig,
    ) -> dict[str, typing.Any]:
        if scope.is_empty:
            return dashboard_domain.compute_student_detail_from_rows(
                [],
                scope,
                student_uuid,
                filters,
                kpi_config,
                include_word_arrays=True,
            )
        student_only_scope = dashboard_domain.DashboardAccessScope(
            role_view=scope.role_view,
            allowed_organizations=scope.allowed_organizations,
            allowed_groups=scope.allowed_groups,
            student_uuid=student_uuid if scope.role_view == "student" else None,
            is_empty=scope.is_empty,
            can_drill_down_full_result=scope.can_drill_down_full_result,
        )
        narrow_filters = dashboard_domain.DashboardFilters(
            exam_id=filters.exam_id,
            start_date=filters.start_date,
            end_date=filters.end_date,
        )
        cte_sql, params = dashboard_domain.build_deduped_base_cte(
            self._table_expr(),
            student_only_scope,
            narrow_filters,
            include_non_student_filters=False,
        )
        query_params = [
            *params,
            bigquery.ScalarQueryParameter(
                "detail_student_uuid_param", "STRING", student_uuid
            ),
        ]
        sql = (
            cte_sql
            + """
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
            question_uuid,
            question_name,
            question_type,
            question_words,
            question_amount_words,
            response_words,
            response_amount_hits,
            response_timestamp,
            exam_user_rating AS user_rating,
            authoritative_exam_status AS exam_user_status,
            ai_is_correct,
            ai_feedback,
            result_uuid,
            synced_at
        FROM enriched
        WHERE student_uuid = @detail_student_uuid_param
        ORDER BY response_timestamp DESC
        LIMIT 2000
        """
        )
        rows = await self._run_query(sql, query_params)
        return dashboard_domain.compute_student_detail_from_rows(
            rows,
            student_only_scope,
            student_uuid,
            filters,
            kpi_config,
            include_word_arrays=True,
        )

    async def get_dashboard_exams_cohorts(
        self,
        scope: dashboard_domain.DashboardAccessScope,
        filters: dashboard_domain.DashboardFilters,
    ) -> dict[str, typing.Any]:
        if scope.is_empty:
            return dashboard_domain.compute_exams_cohorts_from_rows([], scope, filters)
        cte_sql, params = dashboard_domain.build_deduped_base_cte(
            self._table_expr(), scope, filters
        )
        per_group_template = """
        WITH_CTE
        , per_student_group AS (
            SELECT
                {id_col},
                {inner_select_cols},
                student_uuid,
                COUNT(DISTINCT exam_uuid) AS student_exams,
                SAFE_DIVIDE(
                    SUM(IF(question_type IN ('words', 'complex_words', 'phrases')
                           OR (question_type IS NULL AND question_amount_words > 0),
                           response_amount_hits, 0)),
                    NULLIF(
                        SUM(IF(question_type IN ('words', 'complex_words', 'phrases')
                               OR (question_type IS NULL AND question_amount_words > 0),
                               question_amount_words, 0)),
                        0
                    )
                ) * 100.0 AS fluency_pct,
                SAFE_DIVIDE(
                    COUNTIF(question_type IN (
                        'multiple_choice', 'understanding_check', 'logical_situations',
                        'short_explanations', 'specific_knowledge'
                    ) AND ai_is_correct IS TRUE),
                    NULLIF(COUNTIF(question_type IN (
                        'multiple_choice', 'understanding_check', 'logical_situations',
                        'short_explanations', 'specific_knowledge'
                    ) AND ai_is_correct IS NOT NULL), 0)
                ) * 100.0 AS comprehension_pct
            FROM filtered_rows
            GROUP BY {id_col}, student_uuid
        ){extra_cte}
        SELECT
            {select_cols},
            COUNT(DISTINCT per_student_group.student_uuid) AS students_assessed,
            SUM(per_student_group.student_exams) AS exams_taken,
            ROUND(AVG(per_student_group.fluency_pct), 1) AS fluency_pct,
            ROUND(AVG(per_student_group.comprehension_pct), 1) AS comprehension_pct
        FROM per_student_group{extra_join}
        GROUP BY {id_col}
        ORDER BY {order_by}
        LIMIT {limit}
        """

        exams_sql = per_group_template.format(
            id_col="exam_uuid",
            inner_select_cols="ANY_VALUE(exam_name) AS exam_name, "
            "ANY_VALUE(exam_grade) AS exam_grade",
            extra_cte="",
            extra_join="",
            select_cols="exam_uuid, ANY_VALUE(exam_name) AS exam_name, "
            "ANY_VALUE(exam_grade) AS exam_grade",
            order_by="LOWER(exam_name) ASC",
            limit=_COHORT_QUERY_LIMIT,
        ).replace("WITH_CTE", cte_sql)
        classes_sql = per_group_template.format(
            id_col="class_uuid",
            inner_select_cols="ANY_VALUE(class_name) AS class_name, "
            "ANY_VALUE(class_grade) AS class_grade, "
            "ANY_VALUE(school_name) AS school_name",
            extra_cte="",
            extra_join="",
            select_cols="class_uuid, ANY_VALUE(class_name) AS class_name, "
            "ANY_VALUE(class_grade) AS class_grade, "
            "ANY_VALUE(school_name) AS school_name",
            order_by="LOWER(class_name) ASC",
            limit=_COHORT_QUERY_LIMIT,
        ).replace("WITH_CTE", cte_sql)
        schools_sql = per_group_template.format(
            id_col="school_uuid",
            inner_select_cols="ANY_VALUE(school_name) AS school_name",
            extra_cte=", school_classes AS ("
            "SELECT school_uuid, COUNT(DISTINCT class_uuid) AS classes_count "
            "FROM filtered_rows GROUP BY school_uuid)",
            extra_join=" LEFT JOIN school_classes USING (school_uuid)",
            select_cols="school_uuid, "
            "ANY_VALUE(per_student_group.school_name) AS school_name, "
            "ANY_VALUE(school_classes.classes_count) AS classes_count",
            order_by="LOWER(school_name) ASC",
            limit=_COHORT_QUERY_LIMIT,
        ).replace("WITH_CTE", cte_sql)

        exam_rows, class_rows, school_rows = await asyncio.gather(
            self._run_query(exams_sql, params),
            self._run_query(classes_sql, params),
            self._run_query(schools_sql, params),
        )
        return {
            "exams": [
                {
                    "exam_uuid": str(r["exam_uuid"]),
                    "exam_name": str(r["exam_name"]),
                    "exam_grade": str(r["exam_grade"]),
                    "students_assessed": int(r["students_assessed"]),
                    "fluency_pct": r.get("fluency_pct"),
                    "comprehension_pct": r.get("comprehension_pct"),
                }
                for r in exam_rows
            ],
            "classes": [
                {
                    "class_uuid": str(r["class_uuid"]),
                    "class_name": str(r["class_name"]),
                    "class_grade": str(r["class_grade"]),
                    "school_name": str(r["school_name"]),
                    "students_assessed": int(r["students_assessed"]),
                    "exams_taken": int(r["exams_taken"]),
                    "fluency_pct": r.get("fluency_pct"),
                    "comprehension_pct": r.get("comprehension_pct"),
                }
                for r in class_rows
            ],
            "schools": [
                {
                    "school_uuid": str(r["school_uuid"]),
                    "school_name": str(r["school_name"]),
                    "classes_count": int(r["classes_count"]),
                    "students_assessed": int(r["students_assessed"]),
                    "exams_taken": int(r["exams_taken"]),
                    "fluency_pct": r.get("fluency_pct"),
                    "comprehension_pct": r.get("comprehension_pct"),
                }
                for r in school_rows
            ],
        }

    async def list_dashboard_export_rows(
        self,
        scope: dashboard_domain.DashboardAccessScope,
        filters: dashboard_domain.DashboardFilters,
        kpi_config: dashboard_domain.DashboardKpiConfig,
        *,
        max_rows: int,
    ) -> list[dict[str, typing.Any]]:
        page_data = await self.list_dashboard_students(
            scope,
            filters,
            kpi_config,
            page=1,
            page_size=max_rows,
            sort_by="name",
            sort_dir="asc",
        )
        return list(page_data["items"])
