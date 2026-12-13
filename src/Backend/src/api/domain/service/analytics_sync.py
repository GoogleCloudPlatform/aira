"""Idempotent PostgreSQL -> BigQuery analytical reconciliation service."""

from __future__ import annotations

import dataclasses
import datetime
import logging
import typing

import sqlalchemy as sa

from api import errors, helpers, models, ports, typings
from api.domain import dashboard as dashboard_domain
from api.helpers.schemas import AnalyticalResult as UserResult

logger = logging.getLogger(__name__)

_AI_EVALUATED_TYPES: frozenset[models.QuestionType] = frozenset(
    {
        models.QuestionType.UNDERSTANDING_CHECK,
        models.QuestionType.LOGICAL_SITUATIONS,
        models.QuestionType.SHORT_EXPLANATIONS,
        models.QuestionType.SPECIFIC_KNOWLEDGE,
    }
)


@dataclasses.dataclass(frozen=True)
class SyncSummary:
    """Result summary for an analytics reconciliation run."""

    status: str
    synced_rows: int
    skipped_rows: int
    synced_at: datetime.datetime


def _build_analytical_result(
    *,
    euq: models.ExamUserQuestion,
    exam_user: models.ExamUser | None,
    question: models.Question,
    exam: models.Exam,
    group: models.Group,
    series: models.Series,
    organization: models.Organization,
    student: models.User,
    synced_at: datetime.datetime,
) -> UserResult:
    if question.type == models.QuestionType.MULTIPLE_CHOICE:
        correct_answers = [
            str(item.get("answer", ""))
            for item in (question.answers or [])
            if isinstance(item, dict) and item.get("is_correct")
        ]
        question_words = correct_answers
        bq_question_amount_words = len(correct_answers)
        bq_response_amount_hits = int(euq.right_count or 0)
    elif question.type in _AI_EVALUATED_TYPES:
        question_words = dashboard_domain.extract_question_words(question.data or "")
        bq_question_amount_words = 1 if euq.ai_is_correct is not None else 0
        bq_response_amount_hits = 1 if euq.ai_is_correct is True else 0
    else:
        question_words = dashboard_domain.extract_question_words(question.data or "")
        bq_question_amount_words = len(question_words)
        bq_response_amount_hits = int(euq.right_count or 0)

    user_rating = (
        exam_user.user_rating
        if exam_user is not None and exam_user.user_rating is not None
        else models.UserRating.NO_RATING
    )
    exam_user_status = (
        exam_user.status.value
        if exam_user is not None
        else models.ExamStatus.FINISHED.value
    )
    response_timestamp = euq.updated_at or euq.created_at
    if response_timestamp.tzinfo is None:
        response_timestamp = response_timestamp.replace(tzinfo=datetime.UTC)

    return UserResult(
        school_uuid=euq.organization_id,
        school_name=organization.name,
        school_city=organization.city,
        school_state=organization.state,
        school_region=organization.region,
        class_uuid=euq.group_id,
        class_name=group.name,
        class_grade=series.name,
        student_uuid=euq.user_id,
        student_customer_id=student.customer_id,
        student_name=student.name,
        exam_uuid=euq.exam_id,
        exam_name=exam.name,
        exam_grade=series.name,
        exam_start_date=exam.start_date,
        exam_end_date=exam.end_date,
        question_uuid=euq.question_id,
        question_words=question_words,
        question_amount_words=bq_question_amount_words,
        response_words=list(euq.result or []),
        response_amount_hits=bq_response_amount_hits,
        response_timestamp=response_timestamp,
        user_rating=user_rating,
        result_uuid=euq.id,
        question_type=question.type.value,
        question_name=question.name,
        ai_is_correct=euq.ai_is_correct,
        ai_feedback=euq.ai_feedback,
        user_accuracy=euq.user_accuracy,
        total_accuracy=euq.total_accuracy,
        exam_user_status=exam_user_status,
        synced_at=synced_at,
    )


def _candidate_fingerprint(result: UserResult) -> tuple[typing.Any, ...]:
    return dashboard_domain.row_sync_fingerprint(
        {
            "result_uuid": str(result.result_uuid) if result.result_uuid else "",
            "question_type": result.question_type,
            "ai_is_correct": result.ai_is_correct,
            "user_rating": (
                result.user_rating.value if result.user_rating is not None else None
            ),
            "exam_user_status": result.exam_user_status,
            "response_amount_hits": result.response_amount_hits,
            "question_amount_words": result.question_amount_words,
            "user_accuracy": result.user_accuracy,
            "total_accuracy": result.total_accuracy,
        }
    )


class AnalyticsSyncService:
    """Reconciles finished PostgreSQL exam results into BigQuery append-only."""

    def __init__(
        self,
        *,
        session_factory: typings.SessionFactory,
        uow_builder: ports.UnitOfWorkBuilder,
        analytical: ports.AnalyticalResult,
    ) -> None:
        self._session_factory = session_factory
        self._uow_builder = uow_builder
        self._analytical = analytical

    async def _fetch_finished_chunk(
        self,
        *,
        offset: int,
        limit: int,
    ) -> list[typing.Any]:
        stmt = (
            sa.select(
                models.ExamUserQuestion,
                models.ExamUser,
                models.Question,
                models.Exam,
                models.Group,
                models.Series,
                models.Organization,
                models.User,
            )
            .join(
                models.Question,
                models.Question.id == models.ExamUserQuestion.question_id,
            )
            .join(
                models.Exam,
                models.Exam.id == models.ExamUserQuestion.exam_id,
            )
            .join(
                models.Group,
                models.Group.id == models.ExamUserQuestion.group_id,
            )
            .join(
                models.Series,
                models.Series.id == models.Group.series_id,
            )
            .join(
                models.Organization,
                models.Organization.id == models.ExamUserQuestion.organization_id,
            )
            .join(
                models.User,
                models.User.id == models.ExamUserQuestion.user_id,
            )
            .outerjoin(
                models.ExamUser,
                sa.and_(
                    models.ExamUser.exam_id == models.ExamUserQuestion.exam_id,
                    models.ExamUser.user_id == models.ExamUserQuestion.user_id,
                ),
            )
            .where(models.ExamUserQuestion.status == models.ExamStatus.FINISHED)
            .order_by(
                models.ExamUserQuestion.created_at.asc(),
                models.ExamUserQuestion.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        )
        async with self._session_factory() as session:
            return list((await session.execute(stmt)).unique().all())

    async def _reconcile_all_chunks(
        self,
        *,
        batch_size: int,
        dry_run: bool,
    ) -> tuple[int, int]:
        if not dry_run:
            await self._analytical.ensure_schema()

        existing_fingerprints = await self._analytical.get_existing_sync_fingerprints()
        synced_rows = 0
        skipped_rows = 0
        offset = 0

        while True:
            chunk = await self._fetch_finished_chunk(offset=offset, limit=batch_size)
            if not chunk:
                break

            batch_synced_at = helpers.time_now()
            to_append: list[UserResult] = []
            for (
                euq,
                exam_user,
                question,
                exam,
                group,
                series,
                organization,
                student,
            ) in chunk:
                candidate = _build_analytical_result(
                    euq=euq,
                    exam_user=exam_user,
                    question=question,
                    exam=exam,
                    group=group,
                    series=series,
                    organization=organization,
                    student=student,
                    synced_at=batch_synced_at,
                )
                key = (
                    str(candidate.student_uuid),
                    str(candidate.exam_uuid),
                    str(candidate.question_uuid),
                )
                if existing_fingerprints.get(key) == _candidate_fingerprint(candidate):
                    skipped_rows += 1
                else:
                    to_append.append(candidate)

            if to_append:
                synced_rows += (
                    len(to_append)
                    if dry_run
                    else await self._analytical.save_batch(to_append)
                )

            if len(chunk) < batch_size:
                break
            offset += batch_size

        return synced_rows, skipped_rows

    async def _record_sync_failure(
        self, *, enforce_lock: bool, dry_run: bool
    ) -> None:
        if not enforce_lock or dry_run:
            return
        try:
            async with self._uow_builder() as uow:
                await uow.dashboard_settings_repository.record_sync_result(
                    status="failed",
                    synced_rows=0,
                    finished_at=helpers.time_now(),
                    error_message="Analytics synchronization failed.",
                )
                await uow.commit()
        except Exception:
            logger.exception("Failed to persist sync failure status.")

    async def sync(
        self,
        *,
        batch_size: int = 500,
        dry_run: bool = False,
        enforce_lock: bool = True,
    ) -> SyncSummary:
        """Run bounded-batch reconciliation from PostgreSQL to BigQuery."""
        safe_batch = max(1, min(batch_size, 2000))
        started_at = helpers.time_now()

        if enforce_lock and not dry_run:
            async with self._uow_builder() as uow:
                await uow.dashboard_settings_repository.acquire_sync_lock(
                    now=started_at,
                    cooldown_seconds=dashboard_domain.SYNC_COOLDOWN_SECONDS,
                    stale_lock_seconds=dashboard_domain.STALE_SYNC_LOCK_SECONDS,
                )
                await uow.commit()

        try:
            synced_rows, skipped_rows = await self._reconcile_all_chunks(
                batch_size=safe_batch,
                dry_run=dry_run,
            )
            finished_at = helpers.time_now()
            if enforce_lock and not dry_run:
                async with self._uow_builder() as uow:
                    await uow.dashboard_settings_repository.record_sync_result(
                        status="completed",
                        synced_rows=synced_rows,
                        finished_at=finished_at,
                        error_message=None,
                    )
                    await uow.commit()

            return SyncSummary(
                status="dry_run" if dry_run else "completed",
                synced_rows=synced_rows,
                skipped_rows=skipped_rows,
                synced_at=finished_at,
            )
        except errors.BaseError:
            await self._record_sync_failure(enforce_lock=enforce_lock, dry_run=dry_run)
            raise
        except Exception as exc:
            logger.exception("Analytics sync failed.")
            await self._record_sync_failure(enforce_lock=enforce_lock, dry_run=dry_run)
            raise errors.DashboardQueryError() from exc
