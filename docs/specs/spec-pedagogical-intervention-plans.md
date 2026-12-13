# Spec: Pedagogical Intervention Plans Grounded in CAED, Rubrics & Knowledge Base

**Status:** Confirmed, Source-Reconciled & Doubt-Verified (Ready for Implementation Planning)  
**Date:** 2026-12-13  
**Source Intent:** [`docs/intents/intent-pedagogical-intervention-plans.md`](../intents/intent-pedagogical-intervention-plans.md)

---

## Assumptions Surfaced

1. **Single cohesive capability:** All components (deficit mapping, durable KB retrieval, Gemini structured plan generation, persistence, educator KB document view, and `StudentDetailDrawer` UI) serve one educator-facing capability inside the existing `/api/v1/dashboard` and `/reports/dashboard` surfaces — no separate multi-module capability map is required.
2. **BigQuery `get_dashboard_student_detail` extension (preserving external API contract):** `BigQuery.get_dashboard_student_detail` (`bigquery.py:840-868`) does **not** currently select `question_words`, and `compute_student_detail_from_rows` (`domain/dashboard.py:1283-1299`) collapses `response_words` into `response_text`. We will add a dedicated internal analytical method `get_dashboard_student_deficit_detail` (or extend the internal SQL row selection to include `question_words` and `response_words` while keeping `DashboardStudentDetailResponse` completely unchanged).
3. **Zero new Python, npm, or Terraform dependencies:** Retrieval runs natively on PostgreSQL 14 FTS + existing Vertex AI `gemini-embedding-001` REST + optional lazy-imported `google-cloud-discoveryengine`; Print/PDF uses native browser `@media print` + Tailwind CSS v3 `print:` utilities + minimal `@media print` resets in `src/Frontend/src/styles/globals.css`; no `pgvector`, WeasyPrint, ReportLab, or new GCP resources are added.
4. **Backward compatibility for pre-existing KB files:** Existing `knowledge_base_files` rows with `status = 'completed'` have `transcription` text but no `knowledge_base_chunks` rows and no PDF page markers yet. Retrieval falls back to bounded on-the-fly chunking (`MAX_LEGACY_FILES_FALLBACK = 10`, `MAX_LEGACY_TRANSCRIPTION_CHARS = 50_000`, `page_number = None`), while new/retried PDFs persist page-numbered chunks via `pypdf` `enumerate(reader.pages, start=1)`.
5. **`errors.BaseError` optional headers & CORS exposure:** `headers: dict[str, str] | None = None` is declared as a **class attribute** on `errors.BaseError` (so none of the 25+ existing subclasses break without calling `super().__init__()`), forwarded defensively by `middleware.error_handler`, AND `expose_headers=["Retry-After"]` is added to `CORSMiddleware` in `factory.py` (alongside `retry_after_seconds` in the `429` JSON body so browsers and proxies always receive the cooldown duration).

---

## 1. Objective

Enable authorized educators (**Admins** and **Teachers** within their live RBAC scope) on AIRA's `/reports/dashboard` to generate, persist, inspect, copy, and print **per-student Pedagogical Intervention Plans** directly inside `StudentDetailDrawer` (with quick-entry CTAs on flagged students in `OverviewTab` and `StudentsTab`).

Each plan:
- Maps the student's concrete reading and comprehension deficits deterministically from filtered assessment evidence against Brazil's **CAED/UFJF Reading Fluency Framework** (`Pré-leitor 1..4`, `Leitor Iniciante`, `Leitor Fluente`) and the student's grade **Pedagogical Rubric** (BNCC / CCSS / LOMLOE).
- Grounds recommended pedagogical approaches and classroom activities in the platform's durable **Knowledge Base** (`knowledge_base_files`) using PostgreSQL 14–first hybrid retrieval (zero reliance on ephemeral Cloud Run ChromaDB disk).
- Enforces **verifiable citation rigor** (server-side validation of `kb_file_id`, page/section locator, and verbatim supporting quotes, plus safe signed view/download links for both Admins and Teachers) and never fabricates references when the KB is empty or unmatched.
- Sends **zero student PII** (no name, email, school, class, or UUIDs) to Gemini and prevents cross-scope plan leakage between Admins and scoped Teachers.

---

## 2. Tech Stack (Locked Versions in Scope)

- **Backend (`src/Backend/`):** Python `3.13.5` (`>=3.11,<3.14`), Poetry, `fastapi 0.115.6`, `fastapi-injector 0.6.2`, `injector 0.20.1`, **Pydantic v1** `1.10.19`, `sqlalchemy 2.0.37` (async + `MappedAsDataclass`), `alembic 1.14.0` (current head `g2c9d4e5f6b7`), `google-cloud-bigquery 3.27.0`, `google-cloud-storage 2.19.0`, `google-auth 2.37.0`, `httpx 0.27.2`, `pypdf 5.4.0`, optional `google-cloud-discoveryengine 0.13.12` (lazy-imported).
- **Frontend (`src/Frontend/`):** `next 15.5.29`, `react 18.2.0` (Next bundles React 19 internally), TypeScript `^5`, `tailwindcss 3.4.3`, `next-intl 3.26.5` (`en-US`, `pt-BR`, `es-ES`), `@tanstack/react-query 5.28.6`, `@radix-ui/react-dialog 1.0.5`, `@radix-ui/react-tabs 1.1.13`, `axios 1.6.7`, `lucide-react 0.358.0`, `pnpm@9.0.2`.
- **Database & Runtime:** Cloud SQL `POSTGRES_14` (`db-f1-micro`, 25 max connections, `_DB_POOL_SIZE=2` / `_DB_MAX_OVERFLOW=2`), Cloud Run (`8Gi` RAM, `2` vCPU, `--max-instances=2`, request-based CPU billing, 300s request timeout; Gunicorn `--workers 2 --threads 1 --timeout 0`).

---

## 3. Commands

All commands run inside their target subsystem directory (no root runner):

- **Backend (`cd src/Backend`):**
  - Migrate: `poetry run alembic upgrade head && poetry run alembic heads`
  - Unit tests (no DB): `poetry run pytest tests/unit/ -vvv`
  - Targeted integration tests: `poetry run pytest tests/integration/test_intervention_plans.py tests/integration/test_dashboard_analytics_and_rbac.py tests/integration/test_no_default_admin_credentials.py tests/integration/test_pedagogical_rubrics_and_calibration.py tests/integration/test_vertex_rest_and_stt_upgrade.py -vvv`
  - Full Backend suite: `poetry run pytest -q`
  - Lint & strict type-check (touched files only):
    `poetry run ruff check <files> && MYPYPATH=src poetry run mypy --config-file=mypy.ini --follow-imports=silent <files>`
- **Frontend (`cd src/Frontend`):**
  - Contract & i18n tests: `pnpm test`
  - Lint: `pnpm lint`
  - Type-check: `pnpm exec tsc --noEmit`
  - Production build: `pnpm build`
- **Agent regression check (`cd src/Agent`):**
  - `PYTHONPATH=. poetry run pytest -q` (must remain unchanged and green)

---

## 4. Where It Hooks In & Affected Project Structure

### Backend (`src/Backend/`)

| Status | Path | Hook Point & Responsibility |
|---|---|---|
| **New** | `src/api/domain/intervention_plans.py` | Pure domain module: canonical `CAED_MATRIX` (7 tiers), `resolve_grade_for_rubric(...)`, `compute_scope_key(scope)` (cross-scope isolation), PII-free `StudentDeficitProfile` builder, page-aware + legacy KB chunker, hybrid scorer, strict server-side citation verifier, recursive `plan_payload` sanitizer (`prompt_safety.sanitize_feedback_text`), and OpenAPI-subset `INTERVENTION_PLAN_RESPONSE_SCHEMA`. |
| **New** | `src/api/models/intervention_plan.py` | SQLAlchemy 2 `MappedAsDataclass` ORM models: `StudentInterventionPlan` (`student_intervention_plans`) and `KnowledgeBaseChunk` (`knowledge_base_chunks`, defining `id`/`created_at` directly without `DefaultColumns`), declaring `sa.Computed`, partial unique index, `GIN` index, and `CheckConstraint`s directly on the ORM metadata so `tests/conftest.py:create_all()` matches Alembic DDL. |
| **New** | `migrations/versions/<ts>-h3d0e5f6a7c8_add_intervention_plans_and_kb_chunks.py` | Single-head Alembic revision over `g2c9d4e5f6b7` creating `student_intervention_plans` and `knowledge_base_chunks` with matching constraints and indexes. |
| **New** | `src/api/ports/intervention_plan.py` | Ports: `InterventionPlanRepository`, `GetLatestInterventionPlan`, `GetInterventionPlanById`, `ListInterventionPlans`, `KnowledgeBaseChunkRepository`, `SearchKnowledgeBaseChunks`. |
| **New** | `src/api/adapters/sqlalchemy/intervention_plan.py` | Async SQLAlchemy adapters for `student_intervention_plans` (including atomic single-flight lock acquisition/completion guarded by `WHERE id = :id AND status = 'generating'`, stale-lock recovery, and `completed_at` cooldown) and `knowledge_base_chunks` (PostgreSQL 14 `'simple'` OR-token `to_tsquery` + `ts_rank_cd` lexical search). |
| **New** | `src/api/adapters/memory/intervention_plan.py` | Matching in-memory adapters to keep `memory.UnitOfWorkBuilder` in sync. |
| **New** | `src/api/domain/service/intervention_plan_service.py` | Orchestrator (`InterventionPlanService`): fetches BigQuery deficit detail & validates `> 0` exams **before** acquiring DB lock → short UoW #1 (cooldown + single-flight lock) → outside UoW (KB retrieval + `asyncio.to_thread` Gemini + citation verification + sanitization) → short UoW #2 (atomic complete or `BaseException`-safe fail release). |
| **Modify** | `src/api/models/__init__.py` | Export `StudentInterventionPlan`, `KnowledgeBaseChunk`. |
| **Modify** | `src/api/ports/{__init__,unit_of_work,genai,knowledge_base,analytical}.py` | Export new ports; add `intervention_plan_repository` & `kb_chunk_repository` to `UnitOfWork`; add `GetKnowledgeBaseFile` to `ports/knowledge_base.py`; add `get_dashboard_student_deficit_detail(...)` to `ports/analytical.py`; add `generate_intervention_plan(...) -> tuple[dict[str, typing.Any], str]` and `embed_text(..., task_type: str | None = None) -> list[float]` to `ports/genai.py`. |
| **Modify** | `src/api/adapters/sqlalchemy/{unit_of_work,knowledge_base}.py` & `src/api/adapters/memory/{unit_of_work,knowledge_base}.py` | Wire new repositories; implement `GetKnowledgeBaseFile`; fix `SQLAlchemy UnitOfWork.rollback()` to check `self._session.in_transaction()` (instead of `not self._session.dirty`) so `INSERT` `IntegrityError` rolls back cleanly. |
| **Modify** | `src/api/adapters/google/bigquery.py` | Implement `get_dashboard_student_deficit_detail` selecting `question_words` and `response_words` alongside existing student-detail columns (leaving `get_dashboard_student_detail` schema intact). |
| **Modify** | `src/api/adapters/google/generative_ai.py` & `src/api/helpers/prompt_safety.py` | Add optional `task_type` inside `instances[0]` (only when non-None, preserving existing test contract) on `VertexAIEmbeddingFunction._embed_single`; add `embed_text(...)` with bounded `retries=0` / `10s` timeout for runtime queries; add `generate_intervention_plan(...)` returning `(parsed_dict, self.model_version)`; add `<student_deficit_profile>`, `<caed_framework>`, `<knowledge_base_excerpts>` to `_DATA_ONLY_POLICY` & `_PROMPT_INJECTION_PATTERNS` and `"intervention"` to `_VALID_RUBRIC_SECTIONS`; use `prompt_safety.wrap_untrusted_xml` & `prompt_safety.sanitize_untrusted_prompt_data`. |
| **Modify** | `src/api/domain/service/knowledge_base_processor.py` | Offload `pypdf.PdfReader` via `asyncio.to_thread`, check encrypted/empty PDFs cleanly, extract 1-based page numbers via `enumerate(reader.pages, start=1)`, cap chunks (`MAX_CHUNKS_PER_KB_FILE = 120`) and embeddings (`MAX_EMBEDDED_CHUNKS_PER_KB_FILE = 60`), verify `kb_file` still exists and delete prior chunks for `file_id` before inserting new `KnowledgeBaseChunk` rows (safe for `retry_file_processing` and concurrent `delete_file`). |
| **Modify** | `src/api/errors.py`, `src/api/middleware.py`, `src/api/factory.py` | Add class-level `headers: dict[str, str] | None = None` on `BaseError`; forward `headers=getattr(exc, "headers", None)` in `middleware.error_handler`; add intervention-plan `BaseError` subclasses (`InterventionPlanInProgress`, `InterventionPlanCooldown` with `retry_after_seconds` in body + `Retry-After` header, `InterventionPlanGenerationError`, `InterventionPlanNoData`, `KnowledgeBaseFileUnavailable`); add `expose_headers=["Retry-After"]` on `CORSMiddleware` in `factory.py`. |
| **Modify** | `src/api/dependencies.py` | Bind new query ports (`GetKnowledgeBaseFile`, `GetLatestInterventionPlan`, `GetInterventionPlanById`, `ListInterventionPlans`, `SearchKnowledgeBaseChunks`) and `InterventionPlanService`. |
| **Modify** | `src/api/routers/dashboard/{endpoints,schemas}.py` | Add narrow `parse_intervention_plan_filters(exam_id, start_date, end_date)` dependency + 4 routes under `/api/v1/dashboard` (static `/knowledge-base/files/{file_id}/view` before dynamic `/students/{student_id}` routes), all using `_ALL_DASHBOARD_SCOPES` + `_resolve_live_scope(..., educator_only=True)` so Students always receive `403`. |
| **New** | `tests/unit/test_intervention_plans_domain.py` | Unit tests for CAED matrix, `resolve_grade_for_rubric`, PII-free deficit builder, page-aware/legacy chunking, hybrid scoring, citation verifier, and recursive output sanitization. |
| **New** | `tests/integration/test_intervention_plans.py` | Integration tests for RBAC/anti-oracle/cross-scope isolation, KB grounding & legacy fallback & empty-KB fallback, citation validation, persistence/history/filter-mismatch, single-flight `409` + cooldown `429` (`Retry-After` + body `retry_after_seconds`), `BaseException`/`503` lock release, prompt-injection defense, and safe educator KB signed URLs. |
| **Modify** | `tests/conftest.py`, `tests/integration/test_no_default_admin_credentials.py`, `tests/integration/test_pedagogical_rubrics_and_calibration.py`, `tests/integration/test_vertex_rest_and_stt_upgrade.py` | Add `generate_intervention_plan` & `embed_text` to `MockGenAI`, `_RecordingGenAI`, and `_CharacterizationGenAI`; add `get_dashboard_student_deficit_detail` to `MockAnalyticalResult`; update pinned single-head revision `g2c9d4e5f6b7` → `h3d0e5f6a7c8`. |

### Frontend (`src/Frontend/`)

| Status | Path | Hook Point & Responsibility |
|---|---|---|
| **New** | `src/components/dashboard/InterventionPlanPanel.tsx` | Keyed by `studentId`; 5-section structured intervention plan viewer, grounding status banner, client-derived `is_stale` + server `filter_mismatch` banners, version history selector, Generate/Regenerate `useMutation` (with explicit `{ studentId, filters }` variables), Copy-to-Clipboard (with non-HTTPS fallback), Print trigger, and verified KB Reference cards with `isSafeSignedUrl`-validated download/open action. |
| **New** | `src/components/dashboard/InterventionPlanPrintView.tsx` | Dedicated print-only (`hidden print:block print:static print:overflow-visible print:h-auto bg-white text-black`) layout rendered outside `<SheetContent>` whenever a plan is loaded so `window.print()` paginates cleanly with zero React commit race. |
| **Modify** | `src/styles/globals.css` | Add minimal `@media print` rules overriding `html, body, body[data-scroll-locked]` (`height: auto !important; overflow: visible !important; position: static !important; background: #ffffff !important; color: #0f172a !important;`) and `@page { margin: 16mm; }` so neither `[locale]/layout.tsx`'s inline `100vh/overflow:hidden` nor Radix `react-remove-scroll-bar`'s `!important` lock clips printed plans to 1 page. |
| **Modify** | `src/app/[locale]/(signed)/layout.tsx`, `src/app/[locale]/(signed)/reports/dashboard/page.tsx`, `src/components/toast/Toast.tsx`, `src/components/ui/sheet.tsx` | Minimal print-safe classes (`print:hidden` on `<header>` sidebar wrapper, `<ToastContainer />` wrapper, `<SheetOverlay />`, and `<SheetPrimitive.Content>`; `print:h-auto print:overflow-visible print:block print:bg-white print:p-0` on `<main>`, `<section>`, and dashboard `<article>`). Zero visual change on screen. |
| **Modify** | `src/interfaces/dashboard.ts` | Add TypeScript interfaces for `IInterventionPlan`, `IInterventionPlanPayload`, `IInterventionPlanReference`, `IInterventionPlanResponse`, `IInterventionPlanHistoryItem`, `TKbGroundingStatus`, `TStudentDrawerTab = 'profile' | 'intervention'`. |
| **Modify** | `src/services/dashboard.ts` & `src/services/reference-materials.ts` | Export/reuse `isSafeSignedUrl`; add `getStudentInterventionPlan`, `getStudentInterventionPlanById`, `generateStudentInterventionPlan`, `getEducatorKbFileViewUrl` (all validating UUIDs with `isValidUuid` + `encodeURIComponent`, using `isSilent404Error` sentinel for `404` endpoints to prevent double toasts from `api.ts`). |
| **Modify** | `src/components/dashboard/EducatorDashboard.tsx` | Track `drawerTab: TStudentDrawerTab` (`'profile' | 'intervention'`), memoize `drawerFilters` via `useMemo`, track `printablePlan` synced from `InterventionPlanPanel`, apply `print:hidden` to screen dashboard chrome, and render `<InterventionPlanPrintView />` cleanly outside `<Sheet>`. |
| **Modify** | `src/components/dashboard/OverviewTab.tsx` & `StudentsTab.tsx` | Refactor `OverviewTab.tsx:210-252` flagged card from outer `<button>` to `<div role="group">` with two non-nested sibling `<button type="button">` elements (student detail + quick Intervention Plan CTA); in `StudentsTab.tsx`, gate quick CTA on **`row.intervention_reasons.length > 0`** inside the Alerts `<TableCell>` (keeping `colSpan={8}`) with `e.stopPropagation()`. |
| **Modify** | `src/components/dashboard/StudentDetailDrawer.tsx` | Place controlled Radix `<Tabs value={activeTab} onValueChange={onTabChange}>` (`'profile' | 'intervention'`, with explicit light/dark `TabsList`/`TabsTrigger` styling) **outside** the `student-detail` loading/error gate so persisted plans load in parallel and stay accessible if BigQuery returns `503`. Preserve `sm:max-w-2xl`, `overflow-y-auto`, `exam_status === 'finished'`, `can_drill_down_full_result`, and `has_full_result`. |
| **Modify** | `src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{dashboard,toast}.json` | Add all new UI labels, CAED section headings, grounding banners, and parameterized `{seconds}` cooldown text to `dashboard.json` (strict 3-locale key parity); add parameterless toast keys strictly under `toast.success.form.*` and `toast.errors.form.*`. |
| **New** | `tests/intervention-plans-i18n.test.cjs` | Contract & 3-locale parity test verifying i18n keys, `isValidUuid` + `encodeURIComponent`, `isSafeSignedUrl`, `print:` isolation & `@media print` `globals.css` rules, no nested `<button>` in `OverviewTab`, `row.intervention_reasons` in `StudentsTab`, clipboard fallback, no `dangerouslySetInnerHTML`, and `StudentDashboard.tsx` untouched. |

---

## 5. Detailed Contracts: Schema, Retrieval, Deficit Mapping, Endpoints, Config, Limits & Errors

### 5.1 Database Schema & Alembic Migration (`h3d0e5f6a7c8` over `g2c9d4e5f6b7`)

All constraints, generated columns, and indexes below MUST be declared on **both** the SQLAlchemy ORM models (`__table_args__` / `mapped_column`) AND the Alembic migration so `tests/conftest.py:Base.metadata.create_all()` matches production PostgreSQL 14 DDL identically.

#### Table 1: `student_intervention_plans` (`StudentInterventionPlan(db.Base)`)
*(Required non-default dataclass fields declared strictly BEFORE defaulted fields per `MappedAsDataclass` rules!)*
- **Required fields (no Python default):**
  - `student_id`: `UUID` NOT NULL (indexed; no hard FK to `users.id` so Admins can persist plans for historical BigQuery-only students)
  - `scope_key`: `VARCHAR(64)` NOT NULL — SHA-256 hex digest (or `"admin"`) representing the caller's live RBAC boundary (`"admin"` for Admin; canonical hash of sorted `allowed_organizations` + `allowed_groups` for Teacher). Prevents cross-scope leakage when a restricted Teacher opens a student for whom an Admin generated a multi-school plan!
  - `status`: `VARCHAR(24)` NOT NULL — `"generating"` | `"completed"` | `"failed"` (`CheckConstraint`)
  - `language`: `VARCHAR(16)` NOT NULL (`"pt-BR"` | `"en-US"` | `"es-ES"`)
  - `kb_grounding_status`: `VARCHAR(32)` NOT NULL — `"grounded"` | `"partial"` | `"ungrounded_fallback"` (`CheckConstraint`)
  - `model_name`: `VARCHAR(128)` NOT NULL
- **Defaulted / `init=False` fields:**
  - `id`: `UUID` PK (`default_factory=uuid.uuid4`, `init=False`)
  - `generated_by_user_id`: `UUID` NULLABLE FK → `users.id` (`ON DELETE SET NULL`, `default=None`)
  - `filter_snapshot`: `JSONB` NOT NULL (`default_factory=dict`) — `{"exam_id": str | None, "start_date": str | None, "end_date": str | None}`
  - `deficit_snapshot`: `JSONB` NOT NULL (`default_factory=dict`) — CAED tier, fluency %, comprehension %, intervention reasons, 5 skill scores, `class_grade`, `latest_assessment_at` (ISO UTC), `exams_analyzed_count`
  - `plan_payload`: `JSONB` NOT NULL (`default_factory=dict`) — validated & sanitized 5-section structured plan (`{}` while `generating` or `failed`)
  - `cited_kb_file_ids`: `JSONB` NOT NULL (`default_factory=list`) — list of verified KB file UUID strings
  - `error_code`: `VARCHAR(64)` NULLABLE (`default=None`)
  - `started_at`: `TIMESTAMPTZ` NOT NULL (`default_factory=helpers.time_now`, `server_default=sa.func.now()`)
  - `completed_at`: `TIMESTAMPTZ` NULLABLE (`default=None`) — stamped **only when transitioning to `status = "completed"`**; used for cooldown calculation so slow generations never bypass cooldown
  - `created_at`: `TIMESTAMPTZ` NOT NULL (`default_factory=helpers.time_now`, `server_default=sa.func.now()`)
  - `updated_at`: `TIMESTAMPTZ` NOT NULL (`default_factory=helpers.time_now`, `server_default=sa.func.now()`, `onupdate=sa.func.now()`)
- **Indexes:**
  - `ix_student_intervention_plans_student_scope_created` on `(student_id, scope_key, created_at DESC)` `postgresql_where=sa.text("status = 'completed'")`
  - **Atomic single-flight partial unique index:** `uq_student_intervention_plans_active` UNIQUE on `(student_id, scope_key)` `postgresql_where=sa.text("status = 'generating'")`. Stale locks (`status = 'generating'` and `started_at < now() - 180s`) are marked `"failed"` (`error_code = "stale_lock_recovered"`) before acquiring a new lock.

#### Table 2: `knowledge_base_chunks` (`KnowledgeBaseChunk(db.Base)` — does NOT inherit `DefaultColumns`)
- **Required fields:**
  - `kb_file_id`: `UUID` NOT NULL FK → `knowledge_base_files.id` (`ON DELETE CASCADE`)
  - `chunk_index`: `INTEGER` NOT NULL
  - `excerpt_locator`: `VARCHAR(128)` NOT NULL (e.g., `"Page 12"` / `"Section 3"`)
  - `content`: `TEXT` NOT NULL
- **Defaulted / `init=False` fields:**
  - `id`: `UUID` PK (`default_factory=uuid.uuid4`, `init=False`)
  - `page_number`: `INTEGER` NULLABLE (`default=None`; 1-based physical PDF page via `pypdf` `enumerate(reader.pages, start=1)`)
  - `embedding`: `JSONB` NULLABLE (`default=None`; 768-float list from `embed_text(..., task_type="RETRIEVAL_DOCUMENT")`)
  - `embedding_model`: `VARCHAR(128)` NULLABLE (`default=None`; tracks exact model name e.g. `"gemini-embedding-001"` vs `"text-embedding-004"` so cosine similarity is never computed across mismatched vector spaces!)
  - `search_vector`: `TSVECTOR` via `sa.Computed("to_tsvector('simple', coalesce(content, ''))", persisted=True)` with `init=False`
  - `created_at`: `TIMESTAMPTZ` NOT NULL (`default_factory=helpers.time_now`, `server_default=sa.func.now()`)
- **Indexes:**
  - `uq_kb_chunks_file_idx` UNIQUE on `(kb_file_id, chunk_index)`
  - `ix_kb_chunks_search_gin` `USING GIN (search_vector)`

### 5.2 CAED Framework Matrix & Deterministic Deficit Mapping

- **`CAED_MATRIX` (`src/api/domain/intervention_plans.py`):** Maps all 7 `UserRating` values (`Pré-leitor 1..4`, `Leitor Iniciante`, `Leitor Fluente`, `Sem Classificação`) to `caed_tier_code`, `next_target_tier`, `official_descriptor`, `core_pedagogical_focus`, and `progression_criteria`.
- **Non-Canonical Grade Resolution (`resolve_grade_for_rubric`):**
  - Normalizes legacy `'3ª Ano'` → `'3º Ano'` and checks `class_grade` (then latest exam's `exam_grade`) against `models.Grades`.
  - If no canonical `models.Grades` matches (e.g., custom `Series.name` or `"None"`), resolves `rubric = None` cleanly (relying on `CAED_MATRIX` + observed deficits without raising `ValueError`).
- **Deterministic Deficit Assembly (strictly PII-free):**
  - Input: `analytical.get_dashboard_student_deficit_detail(scope, str(student_id), filters, kpi_config)` (which includes `question_words` and `response_words` alongside all standard student detail fields).
  - If `detail["student"] is None` or `not detail["exams"]`, raise `422 InterventionPlanNoData` **before** acquiring any DB generation lock!
  - Cap to `MAX_EXAMS_FOR_DEFICIT = 5` most recent exams and `MAX_ERROR_SAMPLES = 12` prioritized error items (expected vs. spoken word diff summary for oral reading + incorrect comprehension items with `question_type`, response excerpt ≤ 300 chars, `ai_feedback` ≤ 300 chars).
  - **PII Stripping Guarantee:** `StudentDeficitProfile` contains **zero** `student_name`, `student_uuid`, `email`, `school_name`, `school_uuid`, `class_name`, or `class_uuid`.

### 5.3 Durable Hybrid Knowledge Base Retrieval & Citation Verification

1. **Deterministic Keyword Extraction (No Extra LLM Round-Trip):**
   - Extract 8–16 normalized pedagogical keywords (accent-folded & original tokens) from `caed_tier`, `core_pedagogical_focus`, flagged `intervention_reasons`, weakest skills, and `reading_stage` in the target `language`.
2. **Stage 1 — Durable PostgreSQL 14 Lexical Search (Matched `'simple'` Lexemes + OR Query):**
   - Query `knowledge_base_chunks` joined to `knowledge_base_files` (`status = 'completed'`) using **`'simple'` configuration on BOTH sides** (`search_vector @@ to_tsquery('simple', 'tok1 | tok2 | ...')`, with sanitized alphanumeric/Unicode tokens joined by `|`, never implicit `AND` and never mismatched stemmed vs. `'simple'` lexemes!) and rank by `ts_rank_cd(search_vector, query)` (capped at `LEXICAL_CANDIDATE_CAP = 30`).
   - **Legacy Unchunked Fallback:** For completed `knowledge_base_files` rows with non-empty `transcription` and 0 rows in `knowledge_base_chunks`, load at most `MAX_LEGACY_FILES_FALLBACK = 10` files truncating each to `MAX_LEGACY_TRANSCRIPTION_CHARS = 50_000` (protecting `db-f1-micro` 0.6 GB RAM), chunk deterministically (`1200`/`150` chars, `page_number = None`), and score via deterministic token-overlap ratio (bounded `[0.0, 1.0]`, never min-max promoting a single weak hit to `1.0`).
3. **Stage 2 — Bounded Semantic Reranking (`gemini-embedding-001`):**
   - Compute 1 query embedding via `await asyncio.to_thread(gen_ai.embed_text, query_text, task_type="RETRIEVAL_QUERY")` with bounded `10s` timeout and `retries=0`.
   - For shortlisted candidates whose `embedding` is non-null **AND** `embedding_model == active_embedding_model`, compute cosine similarity and fuse `0.45 * lexical_score + 0.55 * cosine_similarity`; candidates without compatible embeddings keep their calibrated lexical score. Gracefully degrade to lexical-only if `embed_text` fails transiently.
4. **Stage 3 — Optional Discovery Engine Enrichment:**
   - Only when `_VERTEX_DATASTORE_ID` is non-empty AND `google.cloud.discoveryengine_v1` imports cleanly, initialize `SearchServiceClient` with service-account credentials outside `prd` (matching `_GCP_STORAGE_CREDENTIALS`), call `client.search(...)` via `asyncio.to_thread` with `8s` timeout, and map `derived_struct_data.get("link")` back to completed `knowledge_base_files` rows. Catch `ImportError`, `GoogleAPICallError` (e.g., `400` without Enterprise add-on), and timeouts silently with warning logs (zero PII).
5. **Selection & Grounding Threshold:**
   - Select top `MAX_KB_CHUNKS_IN_PROMPT = 8` chunks (≤ `MAX_KB_CONTEXT_CHARS = 12_000` total, max 3 chunks per `kb_file_id`) meeting absolute `MIN_KB_RELEVANCE_SCORE` (`>= 0.15` lexical or `>= 0.45` fused).
   - If 0 completed KB files exist or 0 chunks meet the threshold, pass empty `<knowledge_base_excerpts/>` so Gemini outputs `references: []` and `grounding_source = "general_framework"`.
6. **Mandatory Server-Side Citation Verification & Output Sanitization (Post-Gemini):**
   - Catch `pydantic.ValidationError` / `json.JSONDecodeError` and map to `503 InterventionPlanGenerationError`.
   - Recursively sanitize all generated string fields via `prompt_safety.sanitize_feedback_text(...)` before saving.
   - Verify every reference: `kb_file_id` must exist in the retrieved candidate map; overwrite `filename`, `content_type`, `page_number`, and `excerpt_locator` from authoritative PostgreSQL records; verify normalized `verbatim_quote` (≤ 320 chars) against the cited chunk text (exact normalized substring or ≥ 80% contiguous token-window match — otherwise replace with best verified chunk excerpt or drop reference).
   - Re-index surviving references (`REF-1..REF-N`), prune dangling `citation_refs`, and compute final `kb_grounding_status` (`grounded` | `partial` | `ungrounded_fallback`) deterministically server-side.

### 5.4 Gemini Structured Output Contract (`ports.GenAI.generate_intervention_plan`)

- **Prompt isolation (`helpers/prompt_safety.py`):**
  - `system_instruction`: Pedagogical specialist role + `_DATA_ONLY_POLICY` (updated to include `<student_deficit_profile>`, `<caed_framework>`, `<knowledge_base_excerpts>`) + strict JSON schema & citation rules + target language (`pt-BR` / `en-US` / `es-ES`).
  - `user_parts`: Wrapped via `prompt_safety.wrap_untrusted_xml(tag, content)` and `prompt_safety.sanitize_untrusted_prompt_data(...)`; rubric formatted via `_build_pedagogical_rubric_xml(rubric, section="intervention")`. Zero student PII.
- **Vertex AI `generationConfig`:**
  - `responseMimeType`: `"application/json"` + OpenAPI 3.0 subset `responseSchema` enforcing the 5 top-level sections (`diagnostic_summary`, `mapped_deficits`, `pedagogical_approach`, `reassessment_criteria`, `references`).
  - `maxOutputTokens`: `8192`
  - `timeout`: `httpx.Timeout(connect=10.0, read=55.0, write=10.0, pool=10.0)`
  - Executed via `await asyncio.to_thread(...)`, returning `(parsed_dict, self.model_version)`.

### 5.5 REST API Endpoints (Under Existing `/api/v1/dashboard` Router)

All 4 routes declare `Security(auth.get_token, scopes=_ALL_DASHBOARD_SCOPES)` and immediately invoke `_resolve_live_scope(..., educator_only=True)` so **Students ALWAYS receive `403 Forbidden`** (never `401`), Teachers receive **`403 Forbidden` anti-oracle** for unknown/out-of-scope `student_id`, and revoked scopes fail closed.

Static route `/knowledge-base/files/{file_id}/view` MUST be declared **before** dynamic `/students/{student_id}` routes:

1. **`GET /api/v1/dashboard/knowledge-base/files/{file_id}/view`**
   - **Auth:** `_ALL_DASHBOARD_SCOPES` + `_resolve_live_scope(..., educator_only=True)`.
   - **Behavior:** Fetches `KnowledgeBaseFile` via new `ports.GetKnowledgeBaseFile` (`SessionFactory`, outside UoW). Rejects missing or `status != "completed"` with `404 KnowledgeBaseFileUnavailable`. Allows `bucket_name` in `{configured_kb_bucket, "aira-kb-files"}` (where `configured_kb_bucket = settings.get("kb_bucket_path") or f"{settings.get('project_id')}-aira-kb-files"`) and `file_path.startswith("kb-files/")`. Normalizes MIME (`content_type.split(";")[0].strip().lower()`) against the KB MIME allowlist before passing `response_type` and `response_disposition=f'attachment; filename="{safe_name}"'` to `CloudStorage.generate_signed_url(path=..., mimetype="", method="GET", ...)` (existing 1h V4 TTL).
   - **Response (`200 OK`):** `{"url": "<v4-signed-url>", "filename": "<safe_name>", "content_type": "<pinned_mime>"}` with headers `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.

2. **`GET /api/v1/dashboard/students/{student_id}/intervention-plan`**
   - **Auth:** `_ALL_DASHBOARD_SCOPES` + `_resolve_live_scope(..., educator_only=True)` + Teacher membership anti-oracle `403` check.
   - **Query params:** Dedicated narrow dependency `parse_intervention_plan_filters(exam_id, start_date, end_date)` (never `parse_dashboard_filters`, avoiding global `school_ids`/`class_ids` scope mutation!) + `history_limit: int = Query(default=10, ge=1, le=25)`.
   - **Zero BigQuery RPC on `GET`:** Reads PostgreSQL only (`scope_key = compute_scope_key(scope)`), guaranteeing instant drawer open and resilience during BigQuery `503`.
   - **Response (`200 OK`):**
     - `latest_plan`: `InterventionPlanDetail | None` (never `404` on 0 plans!)
     - `history`: `list[InterventionPlanHistoryItem]`
     - `filter_mismatch`: `bool` (comparing requested `exam_id`/`start_date`/`end_date` against `latest_plan.filter_snapshot`)
     - `cooldown_remaining_seconds`: `int` (computed from latest completed plan's `completed_at`)
     *(Frontend derives `is_stale` client-side by comparing `studentDetailQuery.data?.student?.latest_activity` against `latest_plan.deficit_snapshot.latest_assessment_at`.)*

3. **`GET /api/v1/dashboard/students/{student_id}/intervention-plan/{plan_id}`**
   - **Auth:** Same educator-only + Teacher anti-oracle `403` check + `scope_key` match.
   - **Behavior:** Returns specific completed plan matching `(plan_id, student_id, scope_key)` (`404` if not found).
   - **Response (`200 OK`):** `InterventionPlanDetail`.

4. **`POST /api/v1/dashboard/students/{student_id}/intervention-plan`**
   - **Auth:** Same educator-only + Teacher anti-oracle `403` check.
   - **Body (`InterventionPlanGenerateRequest`, Pydantic v1 `extra = Extra.forbid`):** `exam_id`, `start_date`, `end_date`, `language: SupportedLanguage | None = None` (defaults to `platform_settings.default_language`).
   - **Execution Sequence (strict UoW hygiene & zero stranded locks):**
     1. Validate filters & RBAC (`_resolve_live_scope`, Teacher anti-oracle check, `scope_key = compute_scope_key(scope)`).
     2. **Outside UoW (pre-flight):** Fetch `analytical.get_dashboard_student_deficit_detail(...)` and validate `detail["student"] is not None` and `len(detail["exams"]) > 0` (raise `422 InterventionPlanNoData` BEFORE touching DB locks!).
     3. **Short UoW #1 (acquire lock):** Recover stale `generating` locks (`started_at < now() - 180s`), check `completed_at` cooldown (`45s` → `429` with `Retry-After` header AND `retry_after_seconds` in JSON body), insert `"generating"` sentinel row (catch `IntegrityError` specifically for `pgcode == "23505"` on `uq_student_intervention_plans_active`, roll back cleanly, raise `409`), commit & close UoW.
     4. **Outside UoW (external I/O, bounded `<= 103s`):** Resolve `PedagogicalRubricData` via `resolve_grade_for_rubric`, build PII-free `StudentDeficitProfile`, run durable KB retrieval (`<= 10s` embed + `<= 8s` optional Discovery Engine), call `await asyncio.to_thread(gen_ai.generate_intervention_plan, ...)` (`<= 55s`), validate Pydantic schema (mapping `ValidationError` → `503`), recursively sanitize text, and verify citations.
     5. **Short UoW #2 (finalize):** Update sentinel row guarded by `WHERE id = :sentinel_id AND status = 'generating'` to `status = "completed"`, `completed_at = now()`, validated `plan_payload`, `deficit_snapshot`, `cited_kb_file_ids`, `kb_grounding_status`. On **any `BaseException`** (including `asyncio.CancelledError`, `errors.BaseError`, or `Exception`), execute `_mark_generation_failed(sentinel_id, exc)` inside its own `try/except` before re-raising so locks are never stranded.
   - **Response (`201 Created`):** `InterventionPlanDetail` (including `cooldown_remaining_seconds`).

### 5.6 Configuration & Operational Limits

| Parameter / Env Var | Default | Hard Bound / Rationale |
|---|---|---|
| `_INTERVENTION_PLAN_COOLDOWN_SECONDS` | `45` | `0..300`s per-`(student_id, scope_key)` cooldown measured from `completed_at`. |
| `_INTERVENTION_PLAN_LOCK_STALE_SECONDS` | `180` | Exceeds worst-case sequential external I/O (`30s` BQ + `10s` embed + `8s` DE + `55s` Vertex = `103s`). |
| `_INTERVENTION_PLAN_VERTEX_TIMEOUT_SECONDS` | `55` | Read timeout on Vertex `generateContent` (well inside Cloud Run 300s timeout). |
| `EMBED_QUERY_TIMEOUT_SECONDS` | `10` | `retries=0` for runtime query embedding (degrades to lexical on timeout). |
| `MAX_EXAMS_FOR_DEFICIT` / `MAX_ERROR_SAMPLES` | `5` / `12` | Caps prompt size and latency. |
| `CHUNK_SIZE_CHARS` / `CHUNK_OVERLAP_CHARS` | `1200` / `150` | Deterministic chunk size for `knowledge_base_chunks` & legacy fallback. |
| `MAX_CHUNKS_PER_KB_FILE` / `MAX_EMBEDDED_CHUNKS_PER_KB_FILE` | `120` / `60` | Bounds `KBProcessorService` memory & sequential 1-instance `:predict` calls on 200 MB PDFs. |
| `MAX_LEGACY_FILES_FALLBACK` / `MAX_LEGACY_TRANSCRIPTION_CHARS` | `10` / `50,000` | Protects `db-f1-micro` RAM for pre-existing unchunked KB files. |
| `LEXICAL_CANDIDATE_CAP` / `MAX_KB_CHUNKS_IN_PROMPT` / `MAX_KB_CONTEXT_CHARS` | `30` / `8` / `12,000` | Max 3 chunks per `kb_file_id` for source diversity. |
| `MAX_QUOTE_CHARS` / `MAX_OUTPUT_TOKENS` | `320` / `8192` | Verified quote length cap & `_MAX_OUTPUT_TOKENS_CEILING` budget. |
| `SIGNED_URL_TTL` | `1 hour` | Existing `CloudStorage.generate_signed_url` V4 TTL (zero `ports.Storage` signature break). |
| `HISTORY_PAGE_LIMIT` | `10` (max `25`) | Bounded history list per student/scope. |

### 5.7 Error Response Catalog (`errors.BaseError` Subclasses)

All custom errors serialize via `middleware.error_handler` as `{"status_code": ..., "message": ..., "code": ...}` (plus optional extra fields & HTTP headers) with zero untrusted input reflection and zero PII:

| HTTP Status | Source / Error Class | `code` | Extra / Headers | Trigger Condition |
|---|---|---|---|---|
| `401` / `403` | `errors.TokenExpired` (`401`) / `HTTPBearer` (`403`) | `token_expired_or_invalid` / FastAPI `detail` | — | Expired/invalid JWT (`401`) or missing `Authorization` header (`403` from `HTTPBearer`). |
| `403` | `errors.Forbidden` (existing) | `forbidden` | — | Student role (`_resolve_live_scope(..., educator_only=True)`); Teacher with empty org/group scope; Teacher querying unknown or out-of-scope `student_id` (anti-oracle). |
| `404` | `errors.NotFound("intervention_plan")` / `errors.KnowledgeBaseFileUnavailable` | `intervention_plan_not_found` / `kb_file_unavailable` | — | Unknown `plan_id` for `(student_id, scope_key)`; KB file missing or `status != 'completed'`. |
| `409` | `errors.InterventionPlanInProgress` | `intervention_plan_in_progress` | — | Concurrent generation active (`status = 'generating'`) for `(student_id, scope_key)`. |
| `422` | `errors.InvalidDashboardFilter` / `errors.InterventionPlanNoData` | `invalid_dashboard_filter` / `intervention_plan_no_data` | — | Invalid date range/filters or student has 0 assessed exams in active scope. |
| `429` | `errors.InterventionPlanCooldown` | `intervention_plan_cooldown` | Body `retry_after_seconds: int` + Header `Retry-After: <seconds>` (CORS-exposed) | Plan completed within cooldown window. |
| `503` | `errors.DashboardQueryError` / `errors.InterventionPlanGenerationError` | `dashboard_query_error` / `intervention_plan_generation_error` | — | BigQuery failure, Vertex timeout/HTTP error, safety block, or unparseable/`ValidationError` JSON. |

### 5.8 Frontend UI, Print & Clipboard Contracts

- **Drawer Tabs (`StudentDetailDrawer.tsx`):** Controlled Radix `<Tabs value={activeTab} onValueChange={onTabChange}>` with values **`'profile' | 'intervention'`** rendered **outside** the BigQuery `student-detail` loading/error gate, with explicit light/dark `TabsList`/`TabsTrigger` classes (matching `EducatorDashboard.tsx:333-351`). `student` metadata is typed nullable (`IDashboardStudentRow | null`).
- **Quick CTAs (Valid HTML & Correct Types):**
  - `OverviewTab.tsx`: Refactor flagged student card from `<button>` to `<div role="group">` containing sibling `<button type="button">` elements (no nested `<button>`!).
  - `StudentsTab.tsx`: Show quick CTA when `row.intervention_reasons.length > 0` inside the Alerts `<TableCell>` (`colSpan={8}` unchanged) with `e.stopPropagation()`.
- **TanStack Query v5 (`5.28.6`):**
  - Key `<InterventionPlanPanel key={studentId} ... />` and memoize `drawerFilters` in `EducatorDashboard.tsx`.
  - Fetch query key: `['dashboard', 'intervention-plan', studentId, drawerFilters]` with `enabled: Boolean(studentId) && isValidUuid(studentId) && !hasDateError`, `retry: false`, `refetchOnWindowFocus: false`.
  - `useMutation` takes explicit variables `{ studentId, filters }` (`onSuccess(createdPlan, vars)`) so mid-flight student/filter switches never corrupt another student's cache; reads `cooldown_remaining_seconds` from server response (never hardcodes `45`).
  - Handles `409`, `429` (reading `error.response?.data?.retry_after_seconds` with fallback to `Retry-After` header), `422`, and `503` inline with localized messages from `dashboard.json` (`{seconds}` lives in `dashboard.json`, never `toast.json`).
  - Uses `isSilent404Error` sentinel on `GET /intervention-plan/{plan_id}` and `GET /knowledge-base/files/{file_id}/view` so `api.ts`'s `404` interceptor never causes duplicate error toasts.
- **Copy to Clipboard & Print/Save as PDF:**
  - **Copy:** Formats all 5 sections + verified citations into Markdown/plain text; uses `navigator.clipboard.writeText(...)` in secure contexts with temporary offscreen `<textarea>` fallback for plain-HTTP local dev origins.
  - **Print:** `<InterventionPlanPrintView />` stays mounted outside `<Sheet>` (`hidden print:block print:static print:overflow-visible print:h-auto bg-white text-black`) whenever a plan is loaded; `globals.css` `@media print` overrides `body` inline `100vh`/`overflow: hidden` and Radix `body[data-scroll-locked]`, while `print:hidden` hides `(signed)/layout.tsx` `<header>`, `<ToastContainer />`, `<SheetOverlay />`, `<SheetPrimitive.Content>`, and dashboard screen chrome. Invoking `window.print()` after `requestAnimationFrame` ensures DOM commit before print preview.
- **Safe Rendering & KB Download:** Render all Gemini text purely as React text nodes (zero `dangerouslySetInnerHTML`), validate UUIDs with `isValidUuid` + `encodeURIComponent`, validate signed URLs with shared `isSafeSignedUrl` (supporting `https:` + local GCS emulator `http://localhost|127.0.0.1`), and trigger download via an anchor element (`target="_blank" rel="noopener noreferrer"`) with an inline fallback link if blocked.

---

## 6. Code Style & Canonical Patterns

### Backend Pattern (Pre-Flight Check + Short-UoW Lock + Async Offload + `BaseException` Release)

```python
async def generate_plan(
    self,
    *,
    scope: dashboard_domain.DashboardAccessScope,
    student_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    filters: dashboard_domain.DashboardFilters,
    language: SupportedLanguage,
) -> models.StudentInterventionPlan:
    scope_key = domain.compute_scope_key(scope)
    kpi_config = await self._get_settings()
    detail = await self._analytical.get_dashboard_student_deficit_detail(
        scope, str(student_id), filters, kpi_config
    )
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
        rubric = await self._get_rubric(grade, language) if grade else None
        profile = domain.build_deficit_profile(detail, rubric, language)
        kb_candidates = await self._retrieve_kb_chunks(profile, language)
        raw_plan, model_name = await asyncio.to_thread(
            self._gen_ai.generate_intervention_plan,
            deficit_profile=profile,
            caed_context=domain.get_caed_context(profile.caed_tier),
            rubric=rubric,
            kb_chunks=kb_candidates,
            language=language,
        )
        verified_plan, grounding_status, cited_ids = domain.verify_and_finalize_plan(
            raw_plan, kb_candidates
        )
    except BaseException as exc:
        await self._mark_generation_failed_safely(sentinel_id, exc)
        raise
    return await self._complete_generation(
        sentinel_id=sentinel_id,
        plan_payload=verified_plan,
        grounding_status=grounding_status,
        cited_kb_file_ids=cited_ids,
        deficit_snapshot=profile.to_snapshot(),
        filter_snapshot=domain.filters_to_snapshot(filters),
        model_name=model_name,
    )
```

### Frontend Pattern (4-Space Indent, Explicit Mutation Vars, Safe `toast.success.form.*`)

```tsx
const generateMutation = useMutation({
    mutationFn: (vars: { studentId: string; filters: TInterventionFilters }) =>
        generateStudentInterventionPlan(vars.studentId, vars.filters),
    onSuccess: (createdPlan, vars) => {
        queryClient.setQueryData<IInterventionPlanResponse>(
            ['dashboard', 'intervention-plan', vars.studentId, vars.filters],
            (prev) => ({
                latest_plan: createdPlan,
                history: [
                    toHistoryItem(createdPlan),
                    ...(prev?.history ?? []).filter((h) => h.id !== createdPlan.id),
                ],
                filter_mismatch: false,
                cooldown_remaining_seconds: createdPlan.cooldown_remaining_seconds ?? 0,
            })
        );
        queryClient.invalidateQueries({
            queryKey: ['dashboard', 'intervention-plan', vars.studentId],
        });
        toast.success(tToast('success.form.intervention_plan_generated'));
    },
});
```

---

## 7. What Must NOT Change (Invariants & Preservation Guarantees)

1. **Zero BigQuery schema or write-path changes:** `src/IAC/bq/schema.json` (33 columns), `BigQuery.save`/`save_batch`, `AnalyticsSyncService`, and `scripts/backfill_bigquery_results.py` remain untouched.
2. **Zero `src/Agent/` or Legacy Looker changes:** Do not modify `src/Agent/` tools/prompts or `/auth/dashboard` / `Looker.tsx`.
3. **Zero Student Dashboard exposure:** `StudentDashboard.tsx` ("My Progress") must remain strictly unchanged and Student (`user`) tokens must receive `403` on all 4 new routes.
4. **Existing Dashboard API & RBAC contracts preserved:** `GET /api/v1/dashboard/{overview,students,students/{student_id},exams-cohorts,export,settings}`, `PUT /settings`, `POST /settings/reset`, `POST /sync`, `DashboardStudentDetailResponse`, and `GET /api/v1/users/dashboard` keep identical response schemas, RBAC boundaries, and anti-oracle `403` semantics.
5. **Existing Admin Knowledge Base & Reference Materials endpoints preserved:** Do not break `/api/v1/admin/knowledge-base/*` or `/api/v1/admin/reference-materials/*`.
6. **Existing Exam Authoring, Grading & CAED Rating formulas preserved:** `calculate_user_rating`, `pedagogical_rubrics`, `QuestionStudentBase` privacy isolation, and `ExamResult.tsx` scoring must not change.
7. **Existing Frontend & Test Invariants preserved:** Keep `api.ts` retry/`404` behavior, `@radix-ui` `pnpm.overrides`, 4-space ESLint indent, `StudentDetailDrawer.tsx` markers (`sm:max-w-2xl`, `overflow-y-auto`, `exam_status === 'finished'`, `can_drill_down_full_result`, `has_full_result`), zero banned Tailwind tokens (`slate-150|green-55|red-550|white-foreground|DASHBOARD_LANG`), and 3-locale key parity across `en-US`, `pt-BR`, `es-ES`.
8. **Zero new Python/npm dependencies & zero Terraform changes.**

---

## 8. Testing Strategy

- **Backend Unit Tests (`src/Backend/tests/unit/test_intervention_plans_domain.py`, no DB):**
  - CAED matrix coverage for all 7 `UserRating` tiers + `resolve_grade_for_rubric` (`'3ª Ano'` → `'3º Ano'`, custom/null grade → `None`).
  - Deterministic deficit builder: PII stripping audit (zero name/email/school/class/UUID), error-sample capping, expected-vs-spoken word diffs.
  - Page-aware PDF chunking (`page_number`) + bounded legacy unpaged fallback + `'simple'` OR-token `tsquery` builder.
  - Citation verifier + recursive `sanitize_feedback_text` sanitizer + `grounded` / `partial` / `ungrounded_fallback` derivation.
- **Backend Integration Tests (`src/Backend/tests/integration/test_intervention_plans.py`):**
  - RBAC & cross-scope isolation: Admin allowed globally; Teacher allowed strictly for assigned org ∩ group; Teacher cannot see Admin-scoped cross-school plan (`scope_key` isolation); Teacher receives `403` (never `404`) for out-of-scope/unknown `student_id`; Student receives `403` (never `401`) on all 4 endpoints.
  - `POST` → `GET` → `GET /{plan_id}` persistence, `filter_mismatch`, `422 InterventionPlanNoData` (without creating failed sentinel row), single-flight `409` (`INSERT` `IntegrityError` rollback verified), cooldown `429` (`Retry-After` header + `CORS` exposure + JSON `retry_after_seconds` measured from `completed_at`), and `BaseException`/`503` lock release.
  - KB grounding modes: page-numbered chunks, legacy unchunked fallback, `embedding_model` mismatch safety, empty-KB `ungrounded_fallback`, `KBProcessorService` retry chunk replacement, and prompt-injection resilience.
  - Educator KB view endpoint: allows Admin and Teacher on `status='completed'` files with `attachment` disposition, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`; blocks Students (`403`) and incomplete files (`404`).
  - Existing suites kept green: `test_no_default_admin_credentials.py` (single head `h3d0e5f6a7c8`), `test_pedagogical_rubrics_and_calibration.py`, `test_vertex_rest_and_stt_upgrade.py`, `test_dashboard_analytics_and_rbac.py`.
- **Frontend Contract & i18n Tests (`src/Frontend/tests/intervention-plans-i18n.test.cjs`):**
  - 3-locale parity across `dashboard.json` and parameterless `toast.json` (`toast.success.form.*` / `toast.errors.form.*`).
  - Static guards: `isValidUuid` + `encodeURIComponent`, `isSafeSignedUrl`, `@media print` `globals.css` rules + `print:hidden` on overlays/sidebar/toast, no nested `<button>` in `OverviewTab.tsx`, `row.intervention_reasons` in `StudentsTab.tsx`, explicit `useMutation` variables, clipboard fallback, no `dangerouslySetInnerHTML`, and `StudentDashboard.tsx` untouched.
- **Full Regression Gates:** Backend full `pytest`, touched-file `ruff` + strict `mypy`, Frontend `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`, and Agent `PYTHONPATH=. poetry run pytest`.

---

## 9. Boundaries

- **Always:** Keep all external I/O outside `UnitOfWork` and offloaded via `asyncio.to_thread(...)`; verify every Gemini citation server-side; sanitize LLM output before persistence; keep `adapters/memory/` and all `ports.GenAI` test doubles in sync; maintain 3-locale i18n parity and 4-space ESLint indentation; run full verification gates per slice.
- **Ask First:** Running `alembic upgrade` against production/shared Cloud SQL, running `terraform apply`, adding any dependency, or changing `calculate_user_rating` thresholds.
- **Never:** Read/log/commit `.env`, SA keys, Terraform state/vars, or real student PII; send student PII to Gemini; render LLM text via `dangerouslySetInnerHTML`; expose intervention plans or KB downloads to Student (`user`) accounts; use `BackgroundTasks` for plan generation.

---

## 10. Success Criteria

1. Admins and authorized Teachers can trigger intervention plan generation from quick CTAs on flagged students in `OverviewTab`/`StudentsTab` or from `StudentDetailDrawer` for any authorized student, viewing all 5 structured sections immediately upon load or generation.
2. Every displayed KB citation is server-side verified against completed `knowledge_base_files` (authoritative filename, page number when available or section locator, verified verbatim quote) and downloads safely via V4 signed URL for both Admins and Teachers.
3. When the KB is empty or lacks matching content, zero citations are fabricated; a clear warning banner and "General Framework Guidance" labels are shown.
4. Plans persist in PostgreSQL scoped by `(student_id, scope_key)` with history, zero-BigQuery instant `GET` reopen, staleness/filter-mismatch indicators, atomic single-flight `409`, and `completed_at`-based `429` (`Retry-After` + `retry_after_seconds`).
5. Automated tests prove zero PII in Gemini prompts, prompt-injection resilience, cross-scope Teacher isolation, Teacher anti-oracle `403`, and Student `403` across all 4 endpoints.
6. Educators can copy plans to clipboard (including non-HTTPS local fallback) and print/save multi-page PDFs cleanly with zero 1-page clipping or dark-overlay/sidebar artifacts across `pt-BR`, `en-US`, and `es-ES`.
7. All Backend, Frontend, and Agent tests, linters, strict `mypy`, `tsc --noEmit`, and `pnpm build` pass with zero errors.

---

## 11. Doubt-Driven Reconciliation Log

Fresh-context single-model adversarial review (Backend + Frontend reviewers; cross-model review offered and skipped by user) surfaced **21 concrete findings** — all classified **Valid + actionable** and reconciled above:

| # | Area | Finding Surfaced Against Actual Source | Reconciliation Applied |
|---|---|---|---|
| B1 | BigQuery | `get_dashboard_student_detail` omits `question_words` and joins `response_words` into `response_text` | Added dedicated `get_dashboard_student_deficit_detail` on `ports.AnalyticalResult` + `BigQuery`, leaving `DashboardStudentDetailResponse` untouched. |
| B2 | PostgreSQL FTS | Querying `'simple'` `tsvector` with stemmed `websearch_to_tsquery` + implicit `AND` returns ~0 matches | Matched `'simple'` on both index and OR-joined `to_tsquery('simple', 'tok1 | tok2 | ...')` with `ts_rank_cd`. |
| B3 | Auth / RBAC | `errors.Unauthorized` doesn't exist; `Security(scopes=_EDUCATOR_SCOPES)` returns `401` (not `403`) for Students | Used `_ALL_DASHBOARD_SCOPES` + `_resolve_live_scope(..., educator_only=True)` for consistent `403`; documented actual `TokenExpired`/`HTTPBearer` behavior. |
| B4 | `ports.GenAI` | `_RecordingGenAI` & `_CharacterizationGenAI` break on new abstract methods; `GenAI` has no `model_version` | Added both test files to Section 4; `generate_intervention_plan` returns `(parsed_dict, model_name)`. |
| B5 | Prompt Safety | `escape_xml_text` doesn't exist; `_DATA_ONLY_POLICY`/`_VALID_RUBRIC_SECTIONS` miss new tags; uncaught `ValidationError` → `422` | Used `wrap_untrusted_xml`/`sanitize_untrusted_prompt_data`/`sanitize_feedback_text`; updated policy/sections; mapped `ValidationError` → `503`. |
| B6 | ORM / Tests | `MappedAsDataclass` field ordering; `DefaultColumns` adds `updated_at`; `conftest.py` runs `create_all()` (not Alembic) | Reordered required fields first; removed `DefaultColumns` from `KnowledgeBaseChunk`; declared `sa.Computed`, partial index, `GIN` index, and constraints on ORM models. |
| B7 | Concurrency & Scope | Cross-scope Teacher leak; `120s` stale lock < `155s+` I/O; `UoW.rollback()` no-op on `INSERT` `IntegrityError`; `CancelledError`; `422` lock waste; `created_at` cooldown | Added `scope_key` isolation; pre-flight BigQuery `> 0` exams before lock; bounded I/O `<= 103s` vs `180s` stale lock; guarded `WHERE id = :id AND status = 'generating'`; fixed `UoW.rollback()` (`in_transaction()`); `BaseException` cleanup; `completed_at` cooldown. |
| B8 | `GET` Staleness | `GET` `is_stale` conflicted with zero-BigQuery instant open; `parse_dashboard_filters` mutated Teacher scope | Removed BigQuery RPC from `GET`; client compares `student.latest_activity` vs `deficit_snapshot.latest_assessment_at`; added narrow `parse_intervention_plan_filters`. |
| B9 | Grade Parsing | Non-canonical `class_grade` (`'3ª Ano'`, `"None"`, custom `Series.name`) crashes `models.Grades(...)` | Added `resolve_grade_for_rubric` with `'3ª Ano'` normalization, `exam_grade` fallback, and safe `rubric = None`. |
| B10 | KB Pipeline & GCS | Retry chunk collision; `pypdf` event-loop block & unbounded 200 MB PDFs; 1h GCS TTL; missing `GetKnowledgeBaseFile`; `embedding_model` drift; Discovery Engine ADC/`link` | Added `asyncio.to_thread` + chunk/embedding caps + atomic chunk replace on retry; added `embedding_model` column; kept 1h GCS TTL; added `GetKnowledgeBaseFile` port + legacy bucket + normalized MIME; fixed Discovery Engine creds & `derived_struct_data["link"]`. |
| B11 | `BaseError` | Existing subclasses don't call `super().__init__()`, breaking instance-init `self.headers` | Declared `headers: dict[str, str] | None = None` as a class attribute on `BaseError`. |
| F1 | `@media print` | 6 ancestors/portals (`body` inline `100vh`, Radix `react-remove-scroll`, Sidebar, `SheetOverlay`, Toast, commit race) clip print to 1 page | Added `@media print` overrides in `globals.css`, `print:hidden` on Sidebar/Toast/`SheetOverlay`/`SheetContent`, always-mounted `hidden print:block` view + `requestAnimationFrame`. |
| F2 | Tabs & Tables | Illegal nested `<button>` in `OverviewTab.tsx:211`; wrong `row.reasons` instead of `row.intervention_reasons` in `StudentsTab.tsx` | Refactored `OverviewTab` card to `<div role="group">` with sibling `<button>`s; fixed `StudentsTab` to `row.intervention_reasons` inside Alerts cell (`colSpan={8}`). |
| F3 | `api.ts` `404` | `api.ts:164-172` fires generic `"Request error"` toast and resolves `undefined` on `404` | Used `isSilent404Error` sentinel on `404`-capable endpoints and `200 { latest_plan: null }` on `GET /intervention-plan`. |
| F4 | CORS `429` | `CORSMiddleware` lacks `expose_headers=["Retry-After"]` | Added `expose_headers=["Retry-After"]` in `factory.py` AND `retry_after_seconds` in `429` JSON body. |
| F5 | Drawer Tabs | `'overview'` vs `'profile'` mismatch & unsynced mounted tab state | Standardized `TStudentDrawerTab = 'profile' | 'intervention'` and controlled tab state from `EducatorDashboard`. |
| F6 | Mutation & Query | Stale-closure cross-student cache corruption; hardcoded `45`; missing `hasDateError` guard; unstable `filters` literal | Keyed `InterventionPlanPanel` by `studentId`; passed `{ studentId, filters }` mutation vars; used server `cooldown_remaining_seconds`; guarded with `!hasDateError` & `isValidUuid`; memoized `drawerFilters`. |
| F7 | i18n & Toasts | `toast.json` nests under `toast.success.form.*`; `useTranslations('dashboard')` cannot resolve `toast.*` | Placed parameterless keys under `toast.{success,errors}.form.*`, `{seconds}` in `dashboard.json`, and used `useTranslations('toast')`. |
| F8 | Drawer Waterfall | Gating `<Tabs>` behind BigQuery `student-detail` blocked Postgres plans during loading/`503` | Moved `<Tabs>` outside BigQuery gate; typed `student` as nullable. |
| F9 | Signed URLs | Strict `https://` breaks local GCS emulator; post-`await` `window.open` popup-blocked | Reused `isSafeSignedUrl` and anchor download trigger with inline fallback link. |
| F10 | Dark Mode & Tests | Bare `ui/tabs.tsx` lacks `dark:` contrast; `dashboard-revamp-i18n.test.cjs` invariants | Specified explicit light/dark `TabsList`/`TabsTrigger` classes and documented all preserved `.test.cjs` markers in Section 7. |

---

## 12. Open Questions

1. **Live `gemini-4-hydrogen` structured-output verification (`UNVERIFIED` in intent):** During live Vertex integration testing, confirm `gemini-4-hydrogen` (`location=global`, `thinkingLevel=LOW`, `maxOutputTokens=8192`) honors the full 5-section `responseSchema` without truncation.
2. **Upper-grade CAED pedagogy review (`UNVERIFIED` in intent):** Confirm with a literacy specialist whether CAED's early-literacy tiers paired with AIRA's grade-specific BNCC/CCSS/LOMLOE rubrics meet expectations for grades 3º–9º Ano and Ensino Médio, or if upper-grade WPM norms should follow later.
3. **Existing KB PDFs page-number backfill:** Pre-existing KB PDFs work immediately via bounded legacy unpaged chunk fallback (`page_number = None`). Confirm whether Admins should trigger existing `POST /api/v1/admin/knowledge-base/files/{id}/retry` on priority PDFs to populate exact page numbers or if a one-time CLI chunk-backfill script is desired.
