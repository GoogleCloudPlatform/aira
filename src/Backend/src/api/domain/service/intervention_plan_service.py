"""Service orchestrating CAED + Knowledge Base Pedagogical Intervention Plans."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import logging
import math
import re
import typing
import uuid

import pydantic
from sqlalchemy import exc as sa_exc

from api import errors, helpers, models, ports, typings
from api.domain import dashboard as dashboard_domain
from api.domain import intervention_plans as domain
from api.domain.pedagogical_rubrics import SupportedLanguage
from api.domain.reference_materials import sanitize_disposition_filename

logger = logging.getLogger(__name__)

_ALLOWED_KB_DOWNLOAD_MIMES: frozenset[str] = frozenset(
    {
        "application/pdf",
        "video/mp4",
        "video/webm",
        "audio/mpeg",
        "audio/mp3",
        "audio/wav",
        "audio/x-wav",
    }
)

_GCS_LINK_RE = re.compile(r"^gs://[^/]+/(.+)$")


class _DiagnosticSummaryModel(pydantic.BaseModel):
    current_caed_tier: str
    target_caed_tier: str
    curriculum_reference: str
    synthesis: str
    priority_focus: str


class _MappedDeficitModel(pydantic.BaseModel):
    domain: str
    severity: str
    description: str
    observed_evidence: str


class _ActivityModel(pydantic.BaseModel):
    title: str
    objective: str
    steps: list[str]
    frequency_and_duration: str
    grouping_format: str
    grounding_source: str
    citation_refs: list[str]


class _PedagogicalApproachModel(pydantic.BaseModel):
    methodology_name: str
    rationale: str
    activities: list[_ActivityModel] = pydantic.Field(..., min_items=1)


class _CheckpointModel(pydantic.BaseModel):
    milestone: str
    observable_indicator: str
    target_threshold: str


class _ReassessmentCriteriaModel(pydantic.BaseModel):
    recommended_timeframe: str
    checkpoints: list[_CheckpointModel]
    exit_criteria: str


class _ReferenceItemModel(pydantic.BaseModel):
    ref_id: str
    kb_file_id: str
    verbatim_quote: str
    relevance_note: str


class _RawInterventionPlanModel(pydantic.BaseModel):
    diagnostic_summary: _DiagnosticSummaryModel
    mapped_deficits: list[_MappedDeficitModel]
    pedagogical_approach: _PedagogicalApproachModel
    reassessment_criteria: _ReassessmentCriteriaModel
    references: list[_ReferenceItemModel]


def _int_setting(
    settings: typings.Settings, key: str, default: int, *, min_val: int, max_val: int
) -> int:
    raw = settings.get(key)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        parsed = int(str(raw).strip())
    except ValueError:
        return default
    return max(min_val, min(parsed, max_val))


def _is_active_lock_unique_violation(exc: sa_exc.IntegrityError) -> bool:
    orig = getattr(exc, "orig", None)
    pgcode = getattr(orig, "pgcode", None) or getattr(orig, "sqlstate", None)
    msg = str(orig or exc).lower()
    if pgcode == "23505" and "uq_student_intervention_plans_active" in msg:
        return True
    return "uq_student_intervention_plans_active" in msg


def _format_caed_context_text(caed: domain.CaedTierDescriptor) -> str:
    return "\n".join(
        [
            f"Current CAED Tier: {caed.rating_label} ({caed.caed_tier_code})",
            f"Target Next Tier: {caed.next_target_tier}",
            f"Official Descriptor: {caed.official_descriptor}",
            f"Core Pedagogical Focus: {caed.core_pedagogical_focus}",
            f"Progression Criteria: {caed.progression_criteria}",
        ]
    )


def _format_kb_excerpts_text(
    chunks: typing.Sequence[domain.RetrievedKbChunk],
) -> str:
    if not chunks:
        return ""
    blocks: list[str] = []
    for idx, ch in enumerate(chunks, start=1):
        locator = (
            f"Page {ch.page_number}"
            if ch.page_number is not None
            else ch.excerpt_locator
        )
        blocks.append(
            f"[EXCERPT {idx} | kb_file_id={ch.kb_file_id} | "
            f"filename={ch.filename} | locator={locator}]\n{ch.content}"
        )
    return "\n\n".join(blocks)


class InterventionPlanService:
    """Coordinates deficit mapping, KB retrieval, Gemini plan generation & locks."""

    def __init__(
        self,
        *,
        uow_builder: ports.UnitOfWorkBuilder,
        settings: typings.Settings,
        analytical: ports.AnalyticalResult,
        get_dashboard_settings: ports.GetDashboardSettings,
        get_platform_language: ports.GetPlatformLanguage,
        get_pedagogical_rubric: ports.GetPedagogicalRubric,
        get_kb_file: ports.GetKnowledgeBaseFile,
        search_kb_chunks: ports.SearchKnowledgeBaseChunks,
        get_latest_plan: ports.GetLatestInterventionPlan,
        get_plan_by_id: ports.GetInterventionPlanById,
        list_plans: ports.ListInterventionPlans,
        gen_ai: ports.GenAI,
        storage_factory: ports.StorageFactory,
    ) -> None:
        self._uow_builder = uow_builder
        self._settings = settings
        self._analytical = analytical
        self._get_dashboard_settings = get_dashboard_settings
        self._get_platform_language = get_platform_language
        self._get_pedagogical_rubric = get_pedagogical_rubric
        self._get_kb_file = get_kb_file
        self._search_kb_chunks = search_kb_chunks
        self._get_latest_plan = get_latest_plan
        self._get_plan_by_id = get_plan_by_id
        self._list_plans = list_plans
        self._gen_ai = gen_ai
        self._storage_factory = storage_factory

    @property
    def cooldown_seconds(self) -> int:
        return _int_setting(
            self._settings,
            "intervention_plan_cooldown_seconds",
            domain.DEFAULT_COOLDOWN_SECONDS,
            min_val=0,
            max_val=domain.MAX_COOLDOWN_SECONDS,
        )

    @property
    def lock_stale_seconds(self) -> int:
        return _int_setting(
            self._settings,
            "intervention_plan_lock_stale_seconds",
            domain.DEFAULT_LOCK_STALE_SECONDS,
            min_val=60,
            max_val=600,
        )

    @property
    def vertex_timeout_seconds(self) -> int:
        return _int_setting(
            self._settings,
            "intervention_plan_vertex_timeout_seconds",
            domain.DEFAULT_VERTEX_TIMEOUT_SECONDS,
            min_val=10,
            max_val=120,
        )

    def _compute_cooldown_remaining(
        self, completed_at: datetime.datetime | None
    ) -> int:
        cooldown = self.cooldown_seconds
        if cooldown <= 0 or completed_at is None:
            return 0
        now = helpers.time_now()
        comp_utc = (
            completed_at.replace(tzinfo=datetime.UTC)
            if completed_at.tzinfo is None
            else completed_at.astimezone(datetime.UTC)
        )
        elapsed = (now - comp_utc).total_seconds()
        if elapsed < cooldown:
            return max(1, math.ceil(cooldown - elapsed))
        return 0

    async def get_latest_and_history(
        self,
        *,
        scope: dashboard_domain.DashboardAccessScope,
        student_id: uuid.UUID,
        filters: dashboard_domain.DashboardFilters,
        history_limit: int = 10,
    ) -> tuple[
        models.StudentInterventionPlan | None,
        list[models.StudentInterventionPlan],
        bool,
        int,
    ]:
        scope_key = domain.compute_scope_key(scope)
        history = await self._list_plans(
            student_id=student_id, scope_key=scope_key, limit=history_limit
        )
        latest = history[0] if history else None
        filter_mismatch = (
            domain.has_filter_mismatch(latest.filter_snapshot, filters)
            if latest is not None
            else False
        )
        cooldown_rem = self._compute_cooldown_remaining(
            latest.completed_at if latest is not None else None
        )
        return latest, history, filter_mismatch, cooldown_rem

    async def get_plan_by_id(
        self,
        *,
        scope: dashboard_domain.DashboardAccessScope,
        student_id: uuid.UUID,
        plan_id: uuid.UUID,
    ) -> models.StudentInterventionPlan:
        scope_key = domain.compute_scope_key(scope)
        plan = await self._get_plan_by_id(
            plan_id=plan_id, student_id=student_id, scope_key=scope_key
        )
        if plan is None:
            raise errors.NotFound("intervention_plan")
        return plan

    async def _acquire_generation_lock(
        self,
        *,
        student_id: uuid.UUID,
        scope_key: str,
        actor_user_id: uuid.UUID,
        language: SupportedLanguage,
    ) -> uuid.UUID:
        now = helpers.time_now()
        stale_before = now - datetime.timedelta(seconds=self.lock_stale_seconds)
        async with self._uow_builder() as uow:
            await uow.intervention_plan_repository.recover_stale_locks(
                student_id=student_id,
                scope_key=scope_key,
                stale_before=stale_before,
            )
            latest_completed_at = (
                await uow.intervention_plan_repository.get_latest_completed_at(
                    student_id=student_id,
                    scope_key=scope_key,
                )
            )
            remaining = self._compute_cooldown_remaining(latest_completed_at)
            if remaining > 0:
                await uow.commit()
                raise errors.InterventionPlanCooldown(retry_after_seconds=remaining)

            sentinel = models.StudentInterventionPlan(
                student_id=student_id,
                scope_key=scope_key,
                status="generating",
                language=language.value,
                kb_grounding_status="ungrounded_fallback",
                model_name="pending",
                generated_by_user_id=actor_user_id,
                started_at=now,
            )
            try:
                await uow.intervention_plan_repository.create(sentinel)
                # Re-check cooldown after acquiring the unique active-lock slot
                # to eliminate READ COMMITTED TOCTOU race with concurrent completions.
                post_completed_at = (
                    await uow.intervention_plan_repository.get_latest_completed_at(
                        student_id=student_id,
                        scope_key=scope_key,
                    )
                )
                post_remaining = self._compute_cooldown_remaining(post_completed_at)
                if post_remaining > 0:
                    await uow.rollback()
                    raise errors.InterventionPlanCooldown(
                        retry_after_seconds=post_remaining
                    )
                await uow.commit()
                return sentinel.id
            except sa_exc.IntegrityError as exc:
                await uow.rollback()
                if _is_active_lock_unique_violation(exc):
                    raise errors.InterventionPlanInProgress() from exc
                raise

    async def _mark_generation_failed_safely(
        self, sentinel_id: uuid.UUID, exc: BaseException
    ) -> None:
        code = (
            str(exc.output.get("code", "generation_failed"))
            if isinstance(exc, errors.BaseError)
            else type(exc).__name__
        )
        try:
            async with self._uow_builder() as uow:
                await uow.intervention_plan_repository.mark_failed_if_generating(
                    plan_id=sentinel_id,
                    error_code=code,
                )
                await uow.commit()
        except Exception as cleanup_err:
            logger.warning(
                "Failed to mark intervention plan lock %s failed (%s).",
                sentinel_id,
                type(cleanup_err).__name__,
            )

    async def _complete_generation(
        self,
        *,
        sentinel_id: uuid.UUID,
        kb_grounding_status: str,
        model_name: str,
        filter_snapshot: dict[str, typing.Any],
        deficit_snapshot: dict[str, typing.Any],
        plan_payload: dict[str, typing.Any],
        cited_kb_file_ids: list[str],
    ) -> models.StudentInterventionPlan:
        completed_at = helpers.time_now()
        async with self._uow_builder() as uow:
            updated = await uow.intervention_plan_repository.complete_if_generating(
                plan_id=sentinel_id,
                completed_at=completed_at,
                kb_grounding_status=kb_grounding_status,
                model_name=model_name,
                filter_snapshot=filter_snapshot,
                deficit_snapshot=deficit_snapshot,
                plan_payload=plan_payload,
                cited_kb_file_ids=cited_kb_file_ids,
            )
            await uow.commit()
        if updated is None:
            raise errors.InterventionPlanGenerationError()
        return updated

    async def _query_optional_discovery_engine(
        self, query_text: str
    ) -> list[domain.RetrievedKbChunk]:
        datastore_id = str(self._settings.get("vertex_datastore_id") or "").strip()
        project_id = str(self._settings.get("project_id") or "").strip()
        if not datastore_id or not project_id or not query_text.strip():
            return []
        try:
            from google.cloud import (  # type: ignore[attr-defined]
                discoveryengine_v1 as discoveryengine,
            )
            from google.oauth2 import service_account
        except ImportError:
            return []

        def _search_sync() -> list[tuple[str, str]]:
            creds = None
            creds_path = str(
                self._settings.get("gcp_storage_credentials") or ""
            ).strip()
            if str(self._settings.get("env", "local")) != "prd" and creds_path:
                creds = service_account.Credentials.from_service_account_file(  # type: ignore[no-untyped-call]
                    creds_path
                )
            client = discoveryengine.SearchServiceClient(credentials=creds)
            serving_config = client.serving_config_path(
                project=project_id,
                location="global",
                data_store=datastore_id,
                serving_config="default_search",
            )
            spec = discoveryengine.SearchRequest.ContentSearchSpec(
                extractive_content_spec=(
                    discoveryengine.SearchRequest.ContentSearchSpec.ExtractiveContentSpec(
                        max_extractive_segment_count=2
                    )
                )
            )
            req = discoveryengine.SearchRequest(
                serving_config=serving_config,
                query=query_text[:500],
                page_size=5,
                content_search_spec=spec,
            )
            resp = client.search(
                request=req, timeout=float(domain.DISCOVERY_ENGINE_TIMEOUT_SECONDS)
            )
            hits: list[tuple[str, str]] = []
            for item in resp.results:
                derived = dict(item.document.derived_struct_data or {})
                link = str(derived.get("link") or "")
                match = _GCS_LINK_RE.match(link)
                if not match:
                    continue
                rel_path = match.group(1)
                for seg in derived.get("extractive_segments") or []:
                    seg_text = str(seg.get("content") or "").strip()
                    if seg_text:
                        hits.append((rel_path, seg_text[: domain.CHUNK_SIZE_CHARS]))
            return hits

        try:
            raw_hits = await asyncio.to_thread(_search_sync)
        except Exception as exc:
            logger.warning(
                "Optional Discovery Engine search failed (%s); using PostgreSQL KB.",
                type(exc).__name__,
            )
            return []

        if not raw_hits:
            return []
        paths = list({p for p, _ in raw_hits})
        files = await self._search_kb_chunks.list_completed_files_by_paths(
            file_paths=paths
        )
        by_path = {f.file_path: f for f in files}
        out: list[domain.RetrievedKbChunk] = []
        for idx, (rel_path, seg_text) in enumerate(raw_hits):
            kb_file = by_path.get(rel_path)
            if not kb_file:
                continue
            out.append(
                domain.RetrievedKbChunk(
                    kb_file_id=str(kb_file.id),
                    filename=kb_file.filename,
                    content_type=kb_file.content_type,
                    page_number=None,
                    excerpt_locator=f"Discovery Segment {idx + 1}",
                    content=seg_text,
                    score=0.65,
                )
            )
        return out

    async def _retrieve_kb_chunks(
        self,
        profile: domain.StudentDeficitProfile,
        caed: domain.CaedTierDescriptor,
    ) -> list[domain.RetrievedKbChunk]:
        keywords = domain.extract_search_keywords(profile, caed)
        or_tsq = domain.build_simple_or_tsquery(keywords)
        query_text = " ".join(keywords)

        # Stage 1: Durable PostgreSQL 14 lexical search + legacy unchunked fallback
        pg_hits = await self._search_kb_chunks.search_chunks(
            or_tsquery=or_tsq, limit=domain.LEXICAL_CANDIDATE_CAP
        )
        legacy_files = await self._search_kb_chunks.list_unchunked_completed_files(
            limit=domain.MAX_LEGACY_FILES_FALLBACK
        )

        # Stage 2: Bounded semantic query embedding (degrades gracefully to lexical)
        query_embedding: list[float] | None = None
        active_embedding_model: str | None = None
        has_compatible_embeddings = any(h.embedding is not None for h in pg_hits)
        if has_compatible_embeddings and query_text:
            try:
                query_embedding, active_embedding_model = await asyncio.to_thread(
                    self._gen_ai.embed_text,
                    query_text,
                    task_type="RETRIEVAL_QUERY",
                    timeout_seconds=float(domain.EMBED_QUERY_TIMEOUT_SECONDS),
                    max_retries=0,
                )
            except Exception as exc:
                logger.warning(
                    "Query embedding failed (%s); falling back to lexical KB ranking.",
                    type(exc).__name__,
                )

        scored: list[domain.RetrievedKbChunk] = []
        for hit in pg_hits:
            lex_score = domain.score_lexical_overlap(keywords, hit.content)
            # Combine calibrated token overlap with ts_rank_cd floor
            base_lex = max(lex_score, min(1.0, hit.lexical_rank))
            fused = domain.fuse_hybrid_score(
                lexical_score=base_lex,
                query_embedding=query_embedding,
                chunk_embedding=hit.embedding,
                chunk_embedding_model=hit.embedding_model,
                active_embedding_model=active_embedding_model,
            )
            is_semantic = bool(
                query_embedding
                and hit.embedding
                and hit.embedding_model == active_embedding_model
            )
            min_threshold = (
                domain.MIN_HYBRID_RELEVANCE
                if is_semantic
                else domain.MIN_LEXICAL_RELEVANCE
            )
            if fused < min_threshold:
                continue
            scored.append(
                domain.RetrievedKbChunk(
                    kb_file_id=str(hit.kb_file_id),
                    filename=hit.filename,
                    content_type=hit.content_type,
                    page_number=hit.page_number,
                    excerpt_locator=hit.excerpt_locator,
                    content=hit.content,
                    score=fused,
                )
            )

        for legacy_file in legacy_files:
            if not legacy_file.transcription:
                continue
            for draft in domain.chunk_kb_legacy_text(legacy_file.transcription):
                lex_score = domain.score_lexical_overlap(keywords, draft.content)
                if lex_score >= domain.MIN_LEXICAL_RELEVANCE:
                    scored.append(
                        domain.RetrievedKbChunk(
                            kb_file_id=str(legacy_file.id),
                            filename=legacy_file.filename,
                            content_type=legacy_file.content_type,
                            page_number=None,
                            excerpt_locator=draft.excerpt_locator,
                            content=draft.content,
                            score=round(lex_score, 4),
                        )
                    )

        # Stage 3: Optional Discovery Engine enrichment
        de_chunks = await self._query_optional_discovery_engine(query_text)
        if de_chunks:
            scored.extend(de_chunks)

        return domain.select_diverse_kb_chunks(scored, has_semantic=False)

    async def generate_plan(
        self,
        *,
        scope: dashboard_domain.DashboardAccessScope,
        student_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        filters: dashboard_domain.DashboardFilters,
        requested_language: SupportedLanguage | None = None,
    ) -> tuple[models.StudentInterventionPlan, int]:
        scope_key = domain.compute_scope_key(scope)
        language = requested_language or await self._get_platform_language()

        # Fast-fail read-only cooldown pre-check before hitting BigQuery (LLM10)
        latest_existing = await self._get_latest_plan(
            student_id=student_id, scope_key=scope_key
        )
        pre_remaining = self._compute_cooldown_remaining(
            latest_existing.completed_at if latest_existing else None
        )
        if pre_remaining > 0:
            raise errors.InterventionPlanCooldown(retry_after_seconds=pre_remaining)

        # Pre-flight BigQuery check strictly OUTSIDE UnitOfWork (no failed rows on 422)
        kpi_config = await self._get_dashboard_settings()
        try:
            detail = await self._analytical.get_dashboard_student_deficit_detail(
                scope, str(student_id), filters, kpi_config
            )
        except errors.BaseError:
            raise
        except Exception as exc:
            logger.exception("Failed fetching student deficit detail from BigQuery.")
            raise errors.DashboardQueryError() from exc

        if not detail.get("student") or not detail.get("exams"):
            raise errors.InterventionPlanNoData()

        sentinel_id = await self._acquire_generation_lock(
            student_id=student_id,
            scope_key=scope_key,
            actor_user_id=actor_user_id,
            language=language,
        )

        try:
            grade = domain.resolve_grade_for_rubric(
                detail["student"].get("class_grade"), detail["exams"]
            )
            rubric = (
                await self._get_pedagogical_rubric(grade, language)
                if grade is not None
                else None
            )
            profile = domain.build_deficit_profile(detail, rubric, language)
            caed = domain.get_caed_context(profile.caed_tier)
            kb_candidates = await self._retrieve_kb_chunks(profile, caed)

            raw_plan, model_name = await asyncio.to_thread(
                self._gen_ai.generate_intervention_plan,
                deficit_prompt_text=profile.to_prompt_text(),
                caed_context_text=_format_caed_context_text(caed),
                kb_excerpts_text=_format_kb_excerpts_text(kb_candidates),
                rubric=rubric,
                language=language,
                timeout_seconds=float(self.vertex_timeout_seconds),
            )
            try:
                validated = _RawInterventionPlanModel.parse_obj(raw_plan)
                verified_plan, grounding_status, cited_ids = (
                    domain.verify_and_finalize_plan(validated.dict(), kb_candidates)
                )
            except (pydantic.ValidationError, ValueError) as exc:
                logger.warning(
                    "Gemini intervention plan failed validation/sanitization (%s).",
                    type(exc).__name__,
                )
                raise errors.InterventionPlanGenerationError() from exc

            completed = await self._complete_generation(
                sentinel_id=sentinel_id,
                kb_grounding_status=grounding_status,
                model_name=model_name,
                filter_snapshot=domain.filters_to_snapshot(filters),
                deficit_snapshot=profile.to_snapshot(),
                plan_payload=verified_plan,
                cited_kb_file_ids=cited_ids,
            )
        except BaseException as exc:
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.shield(
                    self._mark_generation_failed_safely(sentinel_id, exc)
                )
            raise

        return completed, self._compute_cooldown_remaining(completed.completed_at)

    async def get_educator_kb_view_url(
        self, file_id: uuid.UUID
    ) -> tuple[str, str, str]:
        kb_file = await self._get_kb_file(file_id)
        if kb_file is None or kb_file.status != "completed":
            raise errors.KnowledgeBaseFileUnavailable()

        project_id = str(self._settings.get("project_id") or "").strip()
        configured_bucket = (
            str(self._settings.get("kb_bucket_path") or "").strip()
            or f"{project_id}-aira-kb-files"
        )
        allowed_buckets = {configured_bucket, "aira-kb-files"}
        path_segments = kb_file.file_path.split("/")
        has_safe_path = (
            kb_file.file_path.startswith("kb-files/")
            and "\\" not in kb_file.file_path
            and all(
                seg and seg not in {".", ".."} and all(ord(c) >= 32 for c in seg)
                for seg in path_segments
            )
        )
        if kb_file.bucket_name not in allowed_buckets or not has_safe_path:
            raise errors.KnowledgeBaseFileUnavailable()

        normalized_mime = (
            (kb_file.content_type or "").split(";", 1)[0].strip().lower()
        )
        pinned_mime = (
            normalized_mime
            if normalized_mime in _ALLOWED_KB_DOWNLOAD_MIMES
            else "application/octet-stream"
        )
        safe_filename = sanitize_disposition_filename(kb_file.filename)

        storage = self._storage_factory(kb_file.bucket_name)
        signed_url = await storage.generate_signed_url(
            path=kb_file.file_path,
            mimetype="",
            method="GET",
            response_disposition=f'attachment; filename="{safe_filename}"',
            response_type=pinned_mime,
        )
        return signed_url, safe_filename, pinned_mime
