# Spec: Analytical Dashboard Data Integrity, Role Isolation & UX Revamp

**Status:** Draft (Doubt-Verified & Reconciled — Pending Human Approval)  
**Date:** 2026-12-12  
**Source Intent:** [`docs/intents/intent-analytics-dashboard-revamp.md`](../intents/intent-analytics-dashboard-revamp.md)  
**Scope Check (Phase 0):** Single cohesive capability revamp inside the existing AIRA system (BigQuery analytical recording & backfill, PostgreSQL KPI threshold settings, server-side aggregated dashboard endpoints with fail-closed RBAC, and role-tailored Frontend dashboard + Admin KPI Settings UI). All components share one analytical schema (`student_results`), one KPI configuration contract (`dashboard_settings`), and one filter/RBAC contract; no separate multi-module capability map is required.

---

## Assumptions Surfaced

1. **Dedicated `/api/v1/dashboard` router + legacy `/api/v1/users/dashboard` hardened in place:** New server-aggregated dashboard endpoints live under a dedicated `dashboard` router mounted at `/api/v1/dashboard`, while the legacy `GET /api/v1/users/dashboard` endpoint is patched with strict fail-closed RBAC (fixing the `UUID`-vs-`str` IDOR bypass, empty-assignment leak, pure-`user` class leak, and `school_county` `TypeError`) so no unhardened legacy path remains exposed.
2. **Sibling singleton `dashboard_settings` table (instead of mutating `platform_settings`):** Storing platform-wide KPI thresholds and sync lock/status metadata in a dedicated singleton table `dashboard_settings` (`id = 1`, `CheckConstraint("id = 1")`) keeps `platform_settings` (`default_language`) and Pedagogical Rubrics completely decoupled and untouched.
3. **Zero new Python or npm dependencies:** Backend uses already-installed `google-cloud-bigquery 3.27.0`, `fastapi 0.115.6`, `sqlalchemy 2.0.37`, `pydantic 1.10.19`, and `alembic 1.14.0`. Frontend builds all charts (Reading Level Distribution, Skill Profile Bars, Progress Over Time SVG/CSS charts, Reading Level Ladder) using existing Tailwind CSS `3.4.3`, `lucide-react`, and existing Radix/shadcn primitives (`Tabs`, `Sheet`, `Select`, `Card`, `Badge`, `Table`, `Progress`, `PaginationButtonPrevious`/`PaginationButtonNext`) — zero new charting packages or React 19 compatibility risk.
4. **Full Exam Result drill-down uses existing `/users/[user_id]/results` route with optional `?exam_id=` query parameter:** AIRA's existing result page is `src/Frontend/src/app/[locale]/(signed)/users/[user_id]/results/page.tsx`. Adding controlled `<Select value={exam?.id || ""}>` + `?exam_id=` pre-selection to `UserResults.tsx` (fixing `[CATEGORY_USERS, user_id]` cache keying and `admin`-only `getUserById` gating), and authorizing `admin` scope on `GET /api/v1/users/{user_id}/exams-results` (`group_id=None`) and `GET /api/v1/exams/{exam_id}/users/{user_id}` (`groups=None`), enables one-click drill-down for Admins, Teachers, and Students on `finished` exams without duplicating `ExamResult.tsx`.
5. **Local/Test BigQuery mocking & pytest `create_all`:** Integration tests run against `MockAnalyticalResult` in `tests/conftest.py` (no live GCP BigQuery calls in CI/pytest) and create tables via `db.Base.metadata.create_all` (not Alembic), so `GetDashboardSettings` must fall back to built-in defaults when `dashboard_settings` has 0 rows and write paths must upsert (`INSERT ... ON CONFLICT (id) DO NOTHING`) before locking.
6. **Student-safe `ai_feedback` visibility:** Students already see `ai_feedback` for their own answered questions in `ExamResult.tsx` (`GET /api/v1/exams/{exam_id}/users/{user_id}`), so exposing a student's own `ai_feedback` in their Dashboard exam timeline preserves existing privacy boundaries (Reference Material metadata/files/text remain strictly hidden).
7. **Pre-backfill legacy AI rows trade-off:** Historical rows written before this release have `question_type IS NULL` and `response_amount_hits = 0` on AI-evaluated spoken questions; until the CLI/Admin backfill runs, the `question_type IS NULL` legacy fallback treats them as pre-backfill rows. Running the idempotent backfill immediately after deploy populates `question_type` and `ai_is_correct` for all historical rows.

---

## 1. Objective

Eliminate missing records, intra-dashboard discrepancies, cross-tenant RBAC data leakage, and misleading UX on AIRA's analytical dashboard while keeping BigQuery (`dataset_lia.student_results`) as the single analytical store:

1. **Complete & Accurate Analytical Recording (`student_results`):** Expand `student_results` with 9 backward-compatible `NULLABLE` columns (`result_uuid`, `question_type`, `question_name`, `ai_is_correct`, `ai_feedback`, `user_accuracy`, `total_accuracy`, `exam_user_status`, `synced_at`), record all 8 `QuestionType`s in real time (including `MULTIPLE_CHOICE` and all 4 AI-evaluated spoken types), fix `MULTIPLE_CHOICE` accuracy in PostgreSQL, and provide append-only backfill/reconciliation via both a CLI script and an Admin UI button.
2. **Strict Fail-Closed Role Isolation:**
   - **Admin (`admin`):** Full visibility across all schools, classes, grades, exams, and students + access to full exam result drill-downs.
   - **Teacher (`professor` / `dashboard.viewer` + `exam.list` without `admin`):** Strict intersection of **BOTH** assigned `organizations` AND assigned `groups` (`str`-normalized UUIDs); 0 assigned organizations, 0 assigned classes, or empty filter intersection fails closed with empty results.
   - **Student (`user`):** Enabled on `/reports/dashboard`; server enforces `student_uuid == str(session.user_id)` strictly, returning zero peer data, zero class averages, and zero Reference Material metadata.
3. **Server-Side BigQuery Aggregations & Metric Separation:** Replace the `SELECT * ... LIMIT 1000` raw dump with parameterized, deduplicated (`QUALIFY ROW_NUMBER()`) server-side BigQuery SQL endpoints that separate **Oral Reading Fluency** (`words`, `complex_words`, `phrases`) from **Comprehension & Skills** (`multiple_choice`, `understanding_check`, `logical_situations`, `short_explanations`, `specific_knowledge` across 4 skill areas matching `ExamResult.tsx`), ensuring every widget reflects the exact same filtered dataset.
4. **Admin-Configurable KPI Thresholds:** Add a dedicated Admin screen (`/admin/dashboard-settings`) backed by PostgreSQL (`dashboard_settings`) to configure Fluency/Comprehension target & intervention percentages and intervention Reading Levels (defaults: Target `>= 70%`, Intervention `< 50%`, `Pré-leitor 1..4`), Reset to Defaults, and trigger PostgreSQL → BigQuery reconciliation sync.
5. **Engaging Role-Tailored UX & 3-Locale Parity:** Deliver a 3-tab Admin/Teacher dashboard (**Overview**, **Students** + slide-over `<Sheet>` detail drawer, **Exams & Cohorts** + formula-safe CSV export) and a dedicated encouraging **"My Progress"** view for Students, fully localized via `next-intl` across `en-US`, `pt-BR`, and `es-ES` using valid Tailwind CSS `3.4.3` classes.

---

## 2. Tech Stack (Locked Versions in Scope)

- **Backend (`src/Backend/`):** Python `3.13.5` (`>=3.11,<3.14`), Poetry, `fastapi 0.115.6`, `fastapi-injector 0.6.2`, `injector 0.20.1`, **Pydantic v1** `1.10.19`, `sqlalchemy 2.0.37` (async + `MappedAsDataclass`), `alembic 1.14.0`, `google-cloud-bigquery 3.27.0`, `pytest 8.3.4`, `pytest-asyncio 0.23.8` (`asyncio_mode = "strict"`), `ruff`, `mypy` (`strict = true`). **Zero new packages.**
- **Frontend (`src/Frontend/`):** `next 15.5.29`, `react 18.2.0` (Next bundles React 19 internally), TypeScript `^5`, `tailwindcss 3.4.3`, `next-intl 3.26.5` (`en-US`, `pt-BR`, `es-ES`), `@tanstack/react-query 5.28.6`, `@radix-ui/react-tabs 1.1.13`, `@radix-ui/react-dialog 1.0.5`, `@radix-ui/react-select 2.0.0`, `axios 1.6.7`, `zod 3.22.4`, `react-hook-form 7.51.0`, `pnpm 9.0.2`. **Zero new packages.**
- **IAC (`src/IAC/`):** Terraform `hashicorp/google` `7.33.0` (`>= 5.20.0`), `src/IAC/bq/schema.json`, `src/IAC/07-analytics.tf`.

---

## 3. Commands

Run all commands inside the target subsystem directory (no root task runner exists):

- **Backend (`cd src/Backend`):**
  - Migrations: `poetry run alembic upgrade head` and `poetry run alembic heads`
  - Unit tests (no DB): `poetry run pytest tests/unit/test_dashboard_domain.py -vvv`
  - Targeted integration tests: `poetry run pytest tests/integration/test_dashboard_analytics_and_rbac.py tests/integration/test_dashboard_settings_and_sync.py tests/integration/test_exam_user_details_idor.py tests/integration/test_no_default_admin_credentials.py -vvv`
  - Full test suite: `poetry run pytest -q`
  - Lint & strict type-check (**touched files only**):
    `poetry run ruff check <touched_files> && MYPYPATH=src poetry run mypy --config-file=mypy.ini --follow-imports=silent <touched_files>`
  - Backfill CLI (ops/staging/prod): `poetry run python scripts/backfill_bigquery_results.py [--dry-run] [--batch-size 500]`
- **Frontend (`cd src/Frontend`):**
  - Unit/contract tests: `pnpm test`
  - Lint: `pnpm lint`
  - Type-check: `pnpm exec tsc --noEmit`
  - Production build: `pnpm build`
  - Full validation: `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`
- **Agent Regression Check (`cd src/Agent`):**
  - `PYTHONPATH=. poetry run pytest` (verify zero regressions; `src/Agent/` is not modified)
- **IAC Validation (`cd src/IAC`):**
  - `terraform plan` (verify `google_bigquery_table.resultados_alunos` plans in-place `~`, never destroy/replace `-/+`; **ask before `terraform apply`**)

---

## 4. Where It Hooks In & Affected Project Structure

### IAC & BigQuery Schema (`src/IAC/`)

| File | Change |
|---|---|
| `src/IAC/bq/schema.json` | Append 9 `NULLABLE` columns at the end of the array using BigQuery REST schema type names matching existing columns (`"INTEGER"`): `result_uuid` (`STRING`), `question_type` (`STRING`), `question_name` (`STRING`), `ai_is_correct` (`BOOLEAN` — **not** `BOOL`, preventing Terraform diff drift), `ai_feedback` (`STRING`), `user_accuracy` (`FLOAT`), `total_accuracy` (`FLOAT`), `exam_user_status` (`STRING`), `synced_at` (`TIMESTAMP`). Preserve all 24 existing columns in their exact order and types. |
| `src/IAC/07-analytics.tf` | Do **not** alter dataset ID, table ID, or location (`southamerica-east1`). Evaluate setting `deletion_protection = true` only with explicit user approval during Terraform review (ask before `terraform apply`). |

### Backend Hook-In Points (`src/Backend/`)

| File | Change |
|---|---|
| `src/api/errors.py` | Add `DashboardSyncInProgress(BaseError)` (`409`, `code="dashboard_sync_in_progress"`), `DashboardSyncCooldown(BaseError)` (`429`, `code="dashboard_sync_cooldown"`), `DashboardQueryError(BaseError)` (`503`, `code="dashboard_query_error"`), and `InvalidDashboardFilter(BaseError)` (`422`, `code="invalid_dashboard_filter"`). |
| `src/api/helpers/util.py` | Fix `CustomEncoder.default` (`L58-59`): when `isinstance(o, datetime.datetime)` and `o.tzinfo is not None`, convert via `o.astimezone(datetime.UTC)` before `strftime("%Y-%m-%d %H:%M:%S.%fZ")` so non-UTC timezone-aware datetimes are never silently shifted. |
| `src/api/domain/dashboard.py` *(new)* | Pure domain module (zero I/O): canonical question-type classification (`FLUENCY_QUESTION_TYPES`, `COMPREHENSION_QUESTION_TYPES`, `SKILL_GROUP_BY_QUESTION_TYPE`), canonical `UserRating` pedagogical ordering (`PRE_READER_ONE` → `FLUENT`, `NO_RATING` last) + legacy `"Leitor"` → `"Leitor Iniciante"` normalization, shared `extract_question_words(text)` tokenization helper (used identically by live submission and backfill), default KPI settings (`DashboardKpiConfig`: `70/50/70/50`, `Pré-leitor 1..4`), intervention reason evaluation (`fluency`, `comprehension`, `pre_reader`), live-DB RBAC scope resolution (`DashboardAccessScope` with explicit precedence `admin > educator (exam.list \| dashboard.viewer) > student (user) > forbidden` and strict fail-closed intersection), and parameterized BigQuery SQL query builders. |
| `src/api/models/dashboard_settings.py` *(new)* & `src/api/models/__init__.py` | Add singleton ORM model `DashboardSetting(db.Base)` (`__tablename__ = "dashboard_settings"`, `id = 1`, `CheckConstraint("id = 1")`, `fluency_target_pct`, `fluency_intervention_pct`, `comprehension_target_pct`, `comprehension_intervention_pct`, `intervention_reading_levels` `JSONB` with `default_factory=...` + `server_default` & `jsonb_typeof = 'array'`, `last_sync_started_at: Mapped[datetime.datetime | None]` (`DateTime(timezone=True)`, stale-lock lease watermark independent of `updated_at`), `last_sync_at`, `last_sync_status`, `last_sync_rows`, `last_sync_error`, `updated_at`) with `CheckConstraint` enforcing `0 <= intervention < target <= 100`. |
| `migrations/versions/<ts>-<rev>_add_dashboard_settings.py` *(new)* | Single-head Alembic revision over `f1b8c3d4e5a6` creating `dashboard_settings` and inserting the default singleton row (`id = 1`). |
| `src/api/helpers/schemas.py` | Extend `AnalyticalResult` dataclass with optional fields defaulting to `None`: `result_uuid: uuid.UUID | None = None`, `question_type: str | None = None`, `question_name: str | None = None`, `ai_is_correct: bool | None = None`, `ai_feedback: str | None = None`, `user_accuracy: float | None = None`, `total_accuracy: float | None = None`, `exam_user_status: str | None = None`, `synced_at: datetime.datetime | None = None`. |
| `src/api/ports/analytical.py` | Keep `save(result)` and `get_student_results(...)` (adding optional `student_uuid: str | None = None`) backward-compatible; add abstract methods: `ensure_schema()`, `save_batch(results)`, `get_existing_sync_fingerprints()`, `get_dashboard_overview(scope, filters, kpi_config)`, `list_dashboard_students(scope, filters, kpi_config, page, page_size, sort_by, sort_dir)`, `get_dashboard_student_detail(scope, student_uuid, filters, kpi_config)`, `get_dashboard_exams_cohorts(scope, filters, kpi_config)`, and `list_dashboard_export_rows(scope, filters, kpi_config, max_rows)`. |
| `src/api/ports/dashboard_settings.py` *(new)*, `src/api/ports/unit_of_work.py`, `src/api/ports/__init__.py` | Add `GetDashboardSettings` (`SessionFactory` query port; falls back to built-in defaults if 0 rows exist, supporting pytest `create_all`) and `DashboardSettingsRepository` (on `UnitOfWork`: `ensure_singleton`, `update_thresholds`, `reset_defaults`, `try_acquire_sync_lock(now, cooldown_seconds, stale_lock_seconds)`, `record_sync_result`). |
| `src/api/adapters/sqlalchemy/dashboard_settings.py` *(new)* & `unit_of_work.py` | Implement SQLAlchemy 2.0 `GetDashboardSettings` and `DashboardSettingsRepository` (executing `INSERT ... ON CONFLICT (id) DO NOTHING` before `SELECT ... FOR UPDATE` on singleton mutations/lock acquisition; releasing/committing the lock UoW strictly before BigQuery I/O). |
| `src/api/adapters/memory/dashboard_settings.py` *(new)* & `unit_of_work.py` | Implement in-memory `DashboardSettingsRepository` so `memory.UnitOfWorkBuilder` stays concrete. |
| `src/api/adapters/google/bigquery.py` | 1. Lazily invoke `ensure_schema()` once per process (`asyncio.Lock` + `_schema_ensured` flag) on first BigQuery read/write using BigQuery GoogleSQL DDL types (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS ... FLOAT64` / `BOOL` / `STRING` / `TIMESTAMP`) so deploys before manual sync never hit `400 Unrecognized name` or silently drop new columns.<br>2. Refactor `save()` to call `self.client.insert_rows_json(table_id, [payload], row_ids=[str(result.result_uuid)] if result.result_uuid else None, ignore_unknown_values=True, timeout=15.0)` (removing redundant `get_table()` RPC).<br>3. Implement `save_batch()` via `self.client.load_table_from_json(payloads, table_id, job_config=LoadJobConfig(write_disposition=WRITE_APPEND, ignore_unknown_values=True))`.<br>4. Implement `get_existing_sync_fingerprints()` (querying latest deduplicated BigQuery rows per `(student_uuid, exam_uuid, question_uuid)`) so backfill/sync skips unchanged rows cleanly.<br>5. Implement all server-aggregated dashboard queries using parameterized `ScalarQueryParameter`/`ArrayQueryParameter`, deduplicated `QUALIFY ROW_NUMBER()` CTE with deterministic tie-breaker (`result_uuid DESC NULLS LAST`), legacy `"Leitor"` → `"Leitor Iniciante"` normalization, authoritative exam-level `user_rating`, and `SAFE_DIVIDE` (never `LIMIT 1000` on aggregations).<br>6. Add `student_uuid` support and fail-closed `is not None` / empty-list short-circuiting to legacy `get_student_results`. |
| `src/api/domain/service/analytics_sync.py` *(new)* | Shared idempotent PostgreSQL → BigQuery reconciliation service (bound in `SQLAlchemyModule`): calls `analytical.ensure_schema()`, fetches existing deduplicated fingerprints via `analytical.get_existing_sync_fingerprints()`, streams finished `ExamUserQuestion` (+ `ExamUser`, `Question`, `Exam`, `Group`, `Series`, `Organization`, `User`) from PostgreSQL in bounded chunks (`batch_size=500`) via `SessionFactory` (never holding a `UnitOfWork` open during BigQuery I/O), builds `AnalyticalResult` with shared `extract_question_words` and `synced_at = helpers.time_now()`, skips rows whose fingerprint already matches BigQuery (`skipped_rows`), and appends only missing/changed rows via `analytical.save_batch(...)`. |
| `scripts/backfill_bigquery_results.py` *(new)* | Standalone CLI entrypoint invoking `AnalyticsSyncService` (supports `--dry-run`, `--batch-size`). |
| `src/api/routers/dashboard/{__init__,schemas,endpoints}.py` *(new)* | Dedicated dashboard router mounted at `/api/v1/dashboard` using a FastAPI dependency function `parse_dashboard_filters(...)` (NOT `BaseModel = Depends()`, which drops `list[uuid.UUID]` in FastAPI `0.115.6` + Pydantic `1.10.19`), enforcing live DB `session.user.role.scopes` on every route, injecting `ports.GetUser` on `/students/{student_id}`, and declaring all static routes before `/{student_id}`:<br>- `GET /overview` (`admin`, `exam.list`, `dashboard.viewer`, `user`)<br>- `GET /students` (`admin`, `exam.list`, `dashboard.viewer`)<br>- `GET /students/{student_id}` (`admin`, `exam.list`, `dashboard.viewer`, `user`; Teacher verified via `ports.GetUser` shared org+group → `403` on out-of-scope/unknown without existence oracle; Student self-only → `403` on peer, `200` with empty `exams: []` when 0 rows)<br>- `GET /exams-cohorts` (`admin`, `exam.list`, `dashboard.viewer`)<br>- `GET /export` (`admin`, `exam.list`, `dashboard.viewer`; fetches capped `<= 10,000` rows *before* constructing `StreamingResponse` so BigQuery failures cleanly return `503`; emits UTF-8 BOM `\ufeff`, `sanitize_csv_cell`, `Content-Disposition: attachment`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`)<br>- `GET /settings` (`admin`, `exam.list`, `dashboard.viewer`, `user`)<br>- `PUT /settings` (`admin`)<br>- `POST /settings/reset` (`admin`)<br>- `POST /sync` (`admin`; acquires lock via short UoW #1, runs `AnalyticsSyncService` outside UoW, records outcome via short UoW #2; awaits completion directly before `200`) |
| `src/api/routers/users/endpoints.py` | 1. In `send_question_data` (`MULTIPLE_CHOICE` branch, `L779-852`): acquire `FOR UPDATE` lock on `ExamUser` inside `uow` (preventing concurrent `user_rating` clobber); fix `ai_is_correct = bool(total_correct > 0 and right_count == total_correct and wrong_count == 0)` (matching `ExamResult.tsx:229-232`) and compute `user_accuracy`/`total_accuracy` (`right_count / total_correct` if `total_correct > 0` else `0.0`); query remaining pending questions on `uow._session` (`== 0` check, removing nested `SessionFactory` lookup); reload `ExamUserQuestion` via `uow.result_repository.get(exam_user_question.id)` before exiting `uow` to construct `AnalyticalResult` with `question_amount_words = total_correct`, `response_amount_hits = right_count` (preventing false-positive intervention alerts in untouched `src/Agent/`), `question_type="multiple_choice"`, `ai_is_correct`, `user_accuracy`, `total_accuracy`, `exam_user_status`, `result_uuid`, `synced_at`; commit `uow`, then call `await analytical.save(result_data)` **outside** `uow`.<br>2. In legacy `GET /api/v1/users/dashboard` (`L213-268`): branch pure-`user` (`student_uuid = str(current_session.user_id)`) *first* before teacher scoping, fix `str(gp.id)`/`str(org.id)` fail-closed intersection, and filter row dict keys to `AnalyticalResult` dataclass fields (fixing `school_county` `TypeError`).<br>3. In `GET /api/v1/users/{user_id}/exams-results` (`L593-646`) and `adapters/sqlalchemy/exam.py:384-430` (`ListExamsWithResults`): add `"admin"` scope (passing `group_id=None` for Admin after verifying target user exists via `get_user`, so 0-group/multi-group/promoted students work cleanly). |
| `src/api/routers/processor/endpoints.py` | In `/_handle` (`L616-669`):<br>1. Remove `models.Exam.end_date > current_date` from `stmt_pending` so an expired exam window does not prematurely mark an incomplete exam `FINISHED`.<br>2. Move the `exam_user.status == FINISHED` guard so a newly-finished `ExamUserQuestion` is never skipped before `analytical.save(...)`.<br>3. Populate all 9 new `AnalyticalResult` fields (`result_uuid`, `question_type`, `question_name`, `ai_is_correct`, `ai_feedback`, `user_accuracy`, `total_accuracy`, `exam_user_status`, `synced_at`); for the 4 AI-evaluated spoken types, write `question_amount_words = 1` and `response_amount_hits = 1 if ai_is_correct else 0` (or `0`/`0` when `ai_is_correct is None`) so untouched `src/Agent/` does not false-positive passing answers.<br>4. Extract `result_data` inside `uow`, execute `await uow.commit()`, and invoke `await analytical.save(result_data)` **outside** `uow` (protecting the 4-connection Cloud SQL pool and preventing phantom BigQuery rows on rollback). |
| `src/api/routers/exams/endpoints.py` | In `_resolve_authorized_exam_groups` and `GET /{exam_id}/users/{user_id}` (`L246-291`): add `"admin"` to allowed scopes; check `"admin" in role_scopes` *before* `if not caller_group_ids:`, verify `target_user` exists via `get_user_query(user_id=target_user_id)` (`NotFound` → `404`), and return `None` (`GetUsersExamDetails` already accepts `groups=None` to bypass group filtering), while keeping Teacher shared-group and Student self-only checks untouched. |
| `src/api/dependencies.py` & `src/api/factory.py` | Bind `GetDashboardSettings` and `AnalyticsSyncService` in `SQLAlchemyModule`; include `routers.dashboard_router` at prefix `/api/v1/dashboard` in `factory.py`. |
| `tests/conftest.py` | Extend `MockAnalyticalResult` to implement all new `ports.AnalyticalResult` methods using an in-memory row store mirroring deduplication, RBAC filtering, and metric formulas. |
| `tests/unit/test_dashboard_domain.py` *(new)*, `tests/integration/test_dashboard_analytics_and_rbac.py` *(new)*, `tests/integration/test_dashboard_settings_and_sync.py` *(new)*, `tests/integration/test_no_default_admin_credentials.py`, `tests/integration/test_exam_user_details_idor.py` | Full unit + integration test coverage, update pinned single-head Alembic revision, and add Admin-allowed drill-down test while keeping all existing Teacher/Student IDOR tests green. |

### Frontend Hook-In Points (`src/Frontend/`)

| File | Change |
|---|---|
| `src/api/api.ts` | 1. Forward `responseType` and `paramsSerializer` inside `remakeRequest` (`L35-39`, preserving `case "PUT":`, `params`, `_retry`, `ENDPOINT_AUTH_TOKEN`, and `return retryResponse` for existing tests).<br>2. In the response error interceptor (`L88-96`), if `typeof error.response.data === "string"` and response `content-type` includes `application/json` (e.g., `responseType: 'text'` CSV export returning a `401`/`403`/`422`/`503` JSON error), parse JSON safely before checking `(data as IErrorResponse).detail` so scope-rejection `401`s never trigger bogus token refresh loops and structured error `code`s remain inspectable. |
| `src/constants/endpoints.ts` | Add `ENDPOINT_DASHBOARD_V2 = 'dashboard'` (with subpaths `overview`, `students`, `exams-cohorts`, `export`, `settings`, `settings/reset`, `sync`). |
| `src/interfaces/dashboard.ts` *(new)* | Strict TypeScript interfaces matching Backend Pydantic v1 schemas (`IDashboardSettings`, `IDashboardFilters`, `IDashboardOverview`, `IDashboardStudentRow`, `IDashboardStudentsPage`, `IDashboardStudentDetail`, `IDashboardExamsCohorts`, `IDashboardSyncResult`). |
| `src/services/dashboard.ts` *(new)* | Typed `async/await` service wrappers (`getDashboardOverview`, `getDashboardStudents`, `getDashboardStudentDetail`, `getDashboardExamsCohorts`, `exportDashboardCsv`, `getDashboardSettings`, `updateDashboardSettings`, `resetDashboardSettings`, `triggerDashboardSync`):<br>- Use a dedicated `buildDashboardQueryString(params)` helper via `URLSearchParams` emitting repeated bare keys (`?school_ids=a&school_ids=b`) and omitting `undefined`/`null`/`""`/`[]` (never `getURL`, which comma-joins arrays, and never Axios `1.6.7` default `school_ids[]` brackets).<br>- Request `/dashboard/export` with `responseType: 'text'` and build the client-side `Blob` (`new Blob([csvText], { type: 'text/csv;charset=utf-8;' })`) so `api.ts` interceptors never mishandle `Blob` errors.<br>- Guard `if (!response?.data)` against `api.ts`'s `404 → undefined` interceptor. |
| `src/services/user.ts` | In `getExamsResultsByUserId` (`L223-234`), guard `if (!response?.data)` returning `[]` cleanly so `404 → undefined` renders `<UserResultsEmptyState />` instead of throwing `TypeError`. |
| `src/components/menu/Menu.tsx` | 1. Add `SCOPE_USER` to the `reports` sidebar item (`[SCOPE_DASHBOARD_VIEWER, SCOPE_ADMIN, SCOPE_EXAM_LIST, SCOPE_USER]`).<br>2. Add Admin submenu item `dashboard_settings` (`order: 14`, `SCOPE_ADMIN`, route `/admin/dashboard-settings`, concise label `≤ 24` chars across all 3 locales).<br>3. Evaluate `render` dynamically from live `hasScopePermission(...)` instead of freezing it once inside initial `useState(...)`. |
| `src/app/[locale]/(signed)/reports/dashboard/page.tsx` | Add `SCOPE_USER` to `RBACWrapper` (or delegate cleanly to `<Dashboard />`'s localized role/access-denied guard with explicit `text-slate-900 dark:text-slate-100`). |
| `src/app/[locale]/(signed)/admin/dashboard-settings/page.tsx` *(new)* | Admin route mounting `<DashboardSettings />` (following `PedagogicalRubrics.tsx`/`ReferenceMaterials.tsx`: inline `isAdmin = hasScopePermission([SCOPE_ADMIN])`, query gated by `enabled: isAdmin`, localized `access_denied` state with explicit `text-slate-900 dark:text-slate-100` overriding `(signed)/layout.tsx:8`'s `text-white` — never `RBACWrapper` returning `null`). |
| `src/components/dashboard/` | Replace monolithic `Dashboard.tsx` (preserving `export default Dashboard`) with modular components, all with explicit `text-slate-900 dark:text-slate-100` roots and `retry: false`, `refetchOnWindowFocus: false` on BigQuery queries:<br>- `Dashboard.tsx`: Role router rendering `<StudentDashboard />` for pure `SCOPE_USER` and `<EducatorDashboard />` for Admin/Teacher/Viewer.<br>- `EducatorDashboard.tsx`: Unified `DashboardFilterBar`, CSV export button, Top KPI Strip, Radix `<Tabs>` (`OverviewTab`, `StudentsTab` using localized pagination controls instead of `ui/pagination.tsx`'s hardcoded English `PaginationPrevious`/`PaginationNext`, `ExamsCohortsTab`), and `<StudentDetailDrawer />` (Radix `<SheetContent className="w-full sm:max-w-2xl overflow-y-auto">`, showing "View Full Exam Result" link only when `exam.exam_status === 'finished'` and caller has `[SCOPE_ADMIN, SCOPE_EXAM_LIST, SCOPE_USER_IMPERSONATE, SCOPE_USER]`). Override `<Badge>` dark text colors explicitly (avoiding `ui/badge.tsx:12`'s invalid `dark:text-white-foreground`).<br>- `StudentDashboard.tsx`: Encouraging "My Progress" layout (`ReadingLevelLadder`, personal KPI cards, `SkillProfileBars`, Progress Over Time chart, Recent Exams with expandable question feedback + `/users/${user.user_id}/results?exam_id=...` link on `finished` exams, lightweight Date Range & Exam filter). **MUST use `user?.user_id`** (never `user?.id` / `user?.uid`), gated with `enabled: Boolean(user?.user_id)`.<br>- `DashboardSettings.tsx`: Admin KPI Threshold form (React Hook Form + Zod with parameterless `toast.json` keys, Reset to Defaults, and "Sync / Reconcile Analytics" panel with last sync summary). |
| `src/components/user-results/UserResults.tsx` | 1. Make `<Select>` controlled (`value={exam?.id || ""}`), read optional `exam_id` via `useSearchParams()`, pre-select matching exam when present in `data` (falling back to `data[0]`).<br>2. Fix `getUserById` query key from `[CATEGORY_USERS]` to `[CATEGORY_USERS, user_id]` (eliminating cross-student name cache poisoning) and gate `enabled` strictly on `mounted && hasScopePermission([SCOPE_ADMIN])` (eliminating `401` errors for Teachers on the `admin`-only endpoint). |
| `src/libs/i18n/i18n-config.ts` & `src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{dashboard,common,toast}.json` | Register new `dashboard.json` across all 3 locales; add concise `sidebar.options.dashboard_settings` (`≤ 24` chars) in `common.json` and parameterless Zod/API keys in `toast.json`. Remove inline `DASHBOARD_LANG` completely. |
| `tests/dashboard-revamp-i18n.test.cjs` *(new)* | Contract test suite guarding 3-locale i18n parity (`dashboard.json`, `common.json`, `toast.json`), sidebar label length, absence of invalid Tailwind shades (`slate-150`, `green-55`, `red-550`, `white-foreground`, etc.) and hardcoded `DASHBOARD_LANG`, `api.ts` `responseType`/`paramsSerializer` preservation, `URLSearchParams` repeated-key array serialization, `user?.user_id` usage in `StudentDashboard`, `SCOPE_USER` route/menu access, inline `SCOPE_ADMIN` settings guard, `UserResults.tsx` controlled `<Select>` + `[CATEGORY_USERS, user_id]` key, and TanStack Query v5 `placeholderData: keepPreviousData` + `retry: false` + `refetchOnWindowFocus: false`. |

---

## 5. Detailed Contracts: Schema, Metrics, Endpoints, Config, Limits & Errors

### 5.1 BigQuery Schema Additions (`src/IAC/bq/schema.json` — Appended Only)

| Column Name | `schema.json` Type | GoogleSQL DDL Type | Mode | Purpose |
|---|---|---|---|---|
| `result_uuid` | `STRING` | `STRING` | `NULLABLE` | `str(ExamUserQuestion.id)` for deterministic identity & `row_ids` |
| `question_type` | `STRING` | `STRING` | `NULLABLE` | Canonical `models.QuestionType.value` (8 values) |
| `question_name` | `STRING` | `STRING` | `NULLABLE` | `Question.name` for drill-down display |
| `ai_is_correct` | `BOOLEAN` | `BOOL` | `NULLABLE` | Authoritative correctness boolean for MC + 4 AI-evaluated types (`NULL` for fluency types) |
| `ai_feedback` | `STRING` | `STRING` | `NULLABLE` | AI feedback text (`NULL` for fluency/MC) |
| `user_accuracy` | `FLOAT` | `FLOAT64` | `NULLABLE` | `ExamUserQuestion.user_accuracy` (`0.0–1.0`) |
| `total_accuracy` | `FLOAT` | `FLOAT64` | `NULLABLE` | `ExamUserQuestion.total_accuracy` (`0.0–1.0`) |
| `exam_user_status` | `STRING` | `STRING` | `NULLABLE` | `ExamUser.status.value` (`in_progress` \| `finished`) |
| `synced_at` | `TIMESTAMP` | `TIMESTAMP` | `NULLABLE` | UTC write/reconciliation timestamp (watermark for deduplication; leaves historical `response_timestamp` intact) |

### 5.2 BigQuery Deduplication, Rating Resolution & Metric Formulas

Every dashboard query starts from a shared parameterized CTE pipeline:

1. **`scoped_raw`:** Applies mandatory RBAC predicates (`school_uuid IN UNNEST(@allowed_orgs)` AND `class_uuid IN UNNEST(@allowed_groups)` for Teachers; `student_uuid = @student_uuid` for Students) plus user-selected global filters (`school_uuid`, `class_grade`, `class_uuid`, `exam_uuid`, `response_timestamp >= @start_ts AND response_timestamp < @end_ts_exclusive`, case-insensitive `student_name` search).
2. **`deduped`:** Deduplicates per answered question with a deterministic tie-breaker via:
   ```sql
   QUALIFY ROW_NUMBER() OVER (
     PARTITION BY student_uuid, exam_uuid, question_uuid
     ORDER BY COALESCE(synced_at, response_timestamp) DESC, response_timestamp DESC, result_uuid DESC NULLS LAST
   ) = 1
   ```
3. **`exam_ratings`:** Normalizes legacy `'Leitor'` → `'Leitor Iniciante'` (`CASE WHEN user_rating = 'Leitor' THEN 'Leitor Iniciante' ELSE user_rating END`) and resolves one authoritative `exam_user_rating` per `(student_uuid, exam_uuid)` from `deduped` by taking the latest non-`NULL`, non-`"Sem Classificação"` rating by `(COALESCE(synced_at, response_timestamp) DESC, response_timestamp DESC, result_uuid DESC NULLS LAST)`, falling back to `"Sem Classificação"` only if every row in that exam is unclassified.
4. **Question-Type Partitioning & Intentional Alignment vs. `ExamResult.tsx`:**
   - **Oral Reading Fluency:** `question_type IN ('words', 'complex_words', 'phrases')` **OR** (`question_type IS NULL` for pre-backfill legacy rows where `question_amount_words > 0`).
     - Per-student Fluency %: `SAFE_DIVIDE(SUM(response_amount_hits), NULLIF(SUM(question_amount_words), 0)) * 100.0` (canonical prompt-word accuracy, matching PostgreSQL `total_accuracy`; returns `NULL` if 0 fluency questions — displayed as `N/A`, never `0%`). *(Intentional distinction from untouched `ExamResult.tsx:211-215`, which displays spoken-word precision `hits / len(spoken_words)`.)*
   - **Comprehension & Skills:** `question_type IN ('multiple_choice', 'understanding_check', 'logical_situations', 'short_explanations', 'specific_knowledge')` with `ai_is_correct IS NOT NULL`.
     - Per-student Comprehension %: `SAFE_DIVIDE(COUNTIF(ai_is_correct IS TRUE), COUNTIF(ai_is_correct IS NOT NULL)) * 100.0` across all 5 non-fluency question types (returns `NULL` if 0 comprehension questions). *(Intentional distinction from untouched `ExamResult.tsx:65`, whose `objectiveQuestions` omits `short_explanations`.)*
     - **4 Skill Sub-Scores (exact numeric parity with `ExamResult.tsx`):**
       - `text_comprehension`: `question_type IN ('multiple_choice', 'understanding_check')`
       - `critical_thinking`: `question_type = 'logical_situations'`
       - `communication_problem_solving`: `question_type = 'short_explanations'`
       - `specific_knowledge`: `question_type = 'specific_knowledge'`
5. **Student & Cohort Rollups:**
   - **Student Latest Reading Level:** `exam_user_rating` from the student's exam with the latest `MAX(response_timestamp)` within the active filter (applied *before* optional `reading_level` filter so filtering by Reading Level filters students by their latest rating consistently across every widget).
   - **Reading Level Filter:** Applied to the student-level CTE so KPIs, Reading Level Distribution, Skills Breakdown, Trend, Intervention list, Students table, and Exams & Cohorts all evaluate over the **exact same student-exam set**.
   - **Cohort KPI Averages (`avg_fluency_pct`, `avg_comprehension_pct`):** Equal-weight `AVG(...)` across filtered students who have a non-`NULL` score in that dimension.
   - **Students Assessed:** `COUNT(DISTINCT student_uuid)` from BigQuery results only.
   - **Exams Taken:** `COUNT(DISTINCT CONCAT(student_uuid, '::', exam_uuid))` (never counting question rows; exams always keyed by `exam_uuid`).
   - **Intervention Reasons (driven by `dashboard_settings`):**
     - `"fluency"` if `student.fluency_pct IS NOT NULL AND student.fluency_pct < fluency_intervention_pct`
     - `"comprehension"` if `student.comprehension_pct IS NOT NULL AND student.comprehension_pct < comprehension_intervention_pct`
     - `"pre_reader"` if `student.latest_rating IN intervention_reading_levels`

### 5.3 REST API Endpoints (`/api/v1/dashboard`)

| Method & Path | Allowed Scopes | Purpose & Key Response Shape |
|---|---|---|
| `GET /api/v1/dashboard/overview` | `admin`, `exam.list`, `dashboard.viewer`, `user` | Returns `{ role_view, kpi_settings, kpis, reading_level_distribution, skills_breakdown, progress_timeline, intervention_students (capped at top 25 ordered by lowest score; empty for Student), filter_options }`. |
| `GET /api/v1/dashboard/students` | `admin`, `exam.list`, `dashboard.viewer` | Server-paginated (`page`, `page_size`), server-sorted (`sort_by`: `name`\|`fluency`\|`comprehension`\|`exams`\|`latest_activity`, `sort_dir`: `asc`\|`desc`) list of student performance rows (`items`, `total`, `page`, `page_size`, `pages`). |
| `GET /api/v1/dashboard/students/{student_id}` | `admin`, `exam.list`, `dashboard.viewer`, `user` | On-demand drill-down for slide-over drawer and Student Recent Exams: `{ student, skills, exams: [{ exam_uuid, exam_name, exam_grade, completed_at, exam_status, reading_level, fluency_pct, comprehension_pct, questions: [{ question_uuid, question_name, question_type, response_timestamp, hits, total_words, fluency_pct, response_text, ai_is_correct, ai_feedback }] }] }`. For `user`, `student_id != session.user_id` returns `403`. |
| `GET /api/v1/dashboard/exams-cohorts` | `admin`, `exam.list`, `dashboard.viewer` | Returns `{ exams: [...grouped by exam_uuid...], classes: [...grouped by class_uuid...], schools: [...grouped by school_uuid (Admin / multi-school Teacher)...] }` under active filters. |
| `GET /api/v1/dashboard/export` | `admin`, `exam.list`, `dashboard.viewer` | Streams formula-safe UTF-8 CSV (`StreamingResponse`, `text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="aira-dashboard-export-YYYYMMDD.csv"`, `Cache-Control: no-store`) of the active filtered student performance rows. |
| `GET /api/v1/dashboard/settings` | `admin`, `exam.list`, `dashboard.viewer`, `user` | Returns current platform-wide KPI thresholds (plus last sync metadata for `admin` only — omitted/null for non-admins). |
| `PUT /api/v1/dashboard/settings` | `admin` | Validates (`Extra.forbid`, `0 <= intervention < target <= 100`, valid `UserRating` allowlist) and updates `dashboard_settings` singleton. |
| `POST /api/v1/dashboard/settings/reset` | `admin` | Resets thresholds to built-in defaults (`70/50/70/50`, `Pré-leitor 1..4`) without erasing last sync metadata. |
| `POST /api/v1/dashboard/sync` | `admin` | Runs idempotent PostgreSQL → BigQuery reconciliation (`ensure_schema` + batched `load_table_from_json`), awaits completion directly before returning `200` (Cloud Run CPU safety), returns `{ status, synced_rows, skipped_rows, synced_at }`. |

**Common Global Filter Query Parameters (all read/export endpoints):**
- `school_ids: list[uuid.UUID] | None` (Admin / multi-school Teacher; ignored for Student)
- `class_ids: list[uuid.UUID] | None` (Admin / Teacher; ignored for Student)
- `grade: models.Grades | None` (Admin / Teacher; ignored for Student)
- `exam_id: uuid.UUID | None` (all roles)
- `reading_level: models.UserRating | None` (Admin / Teacher; ignored for Student)
- `start_date: datetime.date | None` (UTC `00:00:00Z` inclusive; all roles)
- `end_date: datetime.date | None` (UTC `< next_day 00:00:00Z` inclusive of entire day; all roles)
- `q: str | None` (student name search; Admin / Teacher; ignored for Student)

### 5.4 Configuration & Defaults

- **Environment variables:** None newly required. Continues using existing `_PROJECT_ID`, `_BQ_DATASET` (`dataset_lia`), `_BQ_TABLE_NAME` (`student_results`), and `_GCP_BIGQUERY_CREDENTIALS`.
- **Pre-populated `dashboard_settings` defaults:**
  - `fluency_target_pct = 70`
  - `fluency_intervention_pct = 50`
  - `comprehension_target_pct = 70`
  - `comprehension_intervention_pct = 50`
  - `intervention_reading_levels = ["Pré-leitor 1", "Pré-leitor 2", "Pré-leitor 3", "Pré-leitor 4"]`
- **TanStack Query v5 configuration (Frontend):**
  - Root query keys: `['dashboard', 'overview', filters]`, `['dashboard', 'students', filters, pagination, sort]`, `['dashboard', 'student-detail', studentId, filters]`, `['dashboard', 'exams-cohorts', filters]`, `['dashboard', 'settings']`.
  - All BigQuery-backed dashboard hooks MUST set `retry: false` and `refetchOnWindowFocus: false` (overriding `App.tsx:15`'s `new QueryClient()` defaults of `retry: 3` and `refetchOnWindowFocus: true` to prevent error-retry storms and tab-focus BigQuery quota burn).
  - Paginated/filtered queries use `placeholderData: keepPreviousData` (from `@tanstack/react-query 5.28.6`) and reflect `isPlaceholderData` subtly without flashing full-screen skeletons.
  - Admin KPI mutations (`PUT /settings`, `POST /settings/reset`) and `POST /sync` invalidate `['dashboard']`.

### 5.5 Limits & Resource Bounds

- **Pagination:** `page` (`1..10000`), `page_size` (`10..100`, default `20`).
- **Search query (`q`):** Trimmed, max `100` chars; `None` if empty after stripping.
- **Date range:** If both `start_date` and `end_date` are provided, `start_date <= end_date` is enforced (`422 invalid_dashboard_filter` otherwise).
- **Filter list caps:** Max `100` UUIDs per `school_ids` / `class_ids` param (`422` if exceeded).
- **Overview intervention preview cap:** Top `25` students in Overview widget (full filterable list accessible in Students tab).
- **CSV export cap:** Max `10,000` student summary rows per export (fetched *before* constructing `StreamingResponse` so BigQuery errors cleanly return `503`); UTF-8 BOM `\ufeff` prepended; `X-Content-Type-Options: nosniff`; every cell passed through `helpers/data.py:sanitize_csv_cell`.
- **BigQuery timeouts & batch sizes:** Query job timeout `30s`; `insert_rows_json` timeout `15s`; reconciliation `save_batch` chunk size `500` rows per batch load job (only appending rows whose fingerprint changed vs BigQuery); PostgreSQL reconciliation reads in chunks of `500` via `SessionFactory` (never holding a `UnitOfWork` open while talking to BigQuery — protects the 4-connection Cloud SQL pool).
- **Admin Sync cooldown & crash-safe lease lock:** Minimum `60s` cooldown between completed syncs (`429 dashboard_sync_cooldown`) and single-flight lock via `dashboard_settings.last_sync_status == "running"` + `last_sync_started_at` lease TTL (`STALE_SYNC_LOCK_SECONDS = 360` — strictly above Cloud Run's 300s request timeout so crashed/OOM/SIGTERM syncs self-heal automatically instead of deadlocking `409` forever).

### 5.6 Error Response Contract

| Endpoint | Condition | HTTP Status | Error `code` / Body |
|---|---|---|---|
| Any `/api/v1/dashboard/*` | Missing or invalid bearer token | `401` / `403` | Standard FastAPI / `auth.get_token` error |
| `/students`, `/exams-cohorts`, `/export` | Caller has only `user` (Student) scope | `401` / `403` | Standard scope rejection |
| `GET /students/{student_id}` | Student requests another `student_id`, OR Teacher requests a student outside their assigned `(school_uuid, class_uuid)` scope | `403` | `errors.Forbidden` (`code: "forbidden"`) |
| `PUT /settings`, `POST /settings/reset`, `POST /sync` | Non-`admin` caller | `401` / `403` | Standard scope rejection |
| `GET /overview`, `/students`, `/exams-cohorts`, `/export` | `start_date > end_date`, invalid UUID, invalid `sort_by`, or `> 100` filter IDs | `422` | `code: "invalid_dashboard_filter"` (or Pydantic `422`) |
| `PUT /settings` | Extra unknown key (`Extra.forbid`), `intervention >= target`, out of `0..100`, or unknown `UserRating` value | `422` | Pydantic v1 validation error |
| `POST /sync` | Sync already running (`status == "running"`) | `409` | `code: "dashboard_sync_in_progress"` |
| `POST /sync` | Triggered within 60s of last completed sync | `429` | `code: "dashboard_sync_cooldown"` |
| Any BigQuery read/export endpoint | BigQuery unavailable / timeout | `503` | `code: "dashboard_query_error"` (sanitized message; never leaks table/SQL/stack trace) |

---

## 6. Code Style & Canonical Patterns

### Backend Pattern (Hexagonal + Fail-Closed Live-DB RBAC + FastAPI Function Dependency)
```python
def parse_dashboard_filters(
    school_ids: list[uuid.UUID] | None = fastapi.Query(default=None),
    class_ids: list[uuid.UUID] | None = fastapi.Query(default=None),
    grade: models.Grades | None = fastapi.Query(default=None),
    exam_id: uuid.UUID | None = fastapi.Query(default=None),
    reading_level: models.UserRating | None = fastapi.Query(default=None),
    start_date: datetime.date | None = fastapi.Query(default=None),
    end_date: datetime.date | None = fastapi.Query(default=None),
    q: str | None = fastapi.Query(default=None, max_length=100),
) -> dashboard_domain.DashboardFilters:
    return dashboard_domain.validate_filters(
        school_ids=school_ids,
        class_ids=class_ids,
        grade=grade,
        exam_id=exam_id,
        reading_level=reading_level,
        start_date=start_date,
        end_date=end_date,
        q=q,
    )

@router.get(
    "/overview",
    dependencies=[
        fastapi.Security(
            auth.get_token,
            scopes=["admin", "exam.list", "dashboard.viewer", "user"],
        )
    ],
    response_model=schemas.DashboardOverviewResponse,
)
async def get_dashboard_overview(
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
    get_settings: ports.GetDashboardSettings = fastapi_injector.Injected(
        ports.GetDashboardSettings
    ),
    filters: dashboard_domain.DashboardFilters = fastapi.Depends(
        parse_dashboard_filters
    ),
) -> schemas.DashboardOverviewResponse:
    session = await session_manager.get_current_session()
    scope = dashboard_domain.resolve_access_scope(session.user, filters)
    kpi_settings = await get_settings()
    if scope.is_empty:
        return schemas.DashboardOverviewResponse.empty(scope.role_view, kpi_settings)
    return await analytical.get_dashboard_overview(scope, filters, kpi_settings)
```

### Frontend Pattern (TanStack Query v5 + Repeated-Key Query Serializer + Valid Tailwind 3)
```tsx
// TanStack Query v5 paginated/filtered query
// Source: https://tanstack.com/query/v5/docs/framework/react/guides/paginated-queries
const { data, isPending, isError, isPlaceholderData, refetch } = useQuery({
    queryKey: ['dashboard', 'students', filters, page, pageSize, sortBy, sortDir],
    queryFn: () => getDashboardStudents({ ...filters, page, page_size: pageSize, sort_by: sortBy, sort_dir: sortDir }),
    placeholderData: keepPreviousData,
    retry: false,
    refetchOnWindowFocus: false,
    enabled: !isStudent,
});
```

- Backend follows strict `mypy` + `ruff`, Pydantic v1 (`.dict()`, `from_orm()`, `class Config: orm_mode = True`, `extra = Extra.forbid`), `MappedAsDataclass` column default ordering, and never nests `SessionFactory` inside an open `UnitOfWork`.
- Frontend follows 4-space ESLint indentation, `@/*` path aliases, 3-locale `next-intl` JSON bundles, Radix `<Select>` non-empty sentinels (`"ALL"`), and valid Tailwind 3 palette shades (`50`–`950`).

---

## 7. What Must NOT Change (Invariants & Preservation Guarantees)

1. **`src/Agent/` (Zero Modifications):** Do not modify any file under `src/Agent/`. All 24 existing columns, names, and data types of `dataset_lia.student_results` must remain intact so `src/Agent/tools/bq_query.py` and `src/Agent/tools/pedagogical_recommendations.py` continue functioning with zero regressions (`PYTHONPATH=. poetry run pytest` stays green).
2. **Legacy Looker Embed Surface:** Do not remove or modify `/api/v1/auth/dashboard`, `src/Backend/src/api/adapters/google/looker.py`, `src/Frontend/src/components/looker/Looker.tsx`, or `tests/integration/test_looker_dashboard_auth_and_src.py`.
3. **Existing `platform_settings` & Pedagogical Rubrics:** Do not alter `platform_settings.default_language`, `pedagogical_rubrics`, or `/admin/pedagogical-rubrics`.
4. **Student Privacy & Reference Materials Isolation:** `QuestionStudentBase` on `GET /api/v1/users/{user_id}/exams/{exam_id}/questions` and `GET /api/v1/exams/{exam_id}/users/{user_id}` must continue omitting `reference_material_id`, material summaries, `extracted_text`, and signed URLs. Student dashboard endpoints must never expose peer names, peer scores, class/school averages, or Reference Materials.
5. **Existing Teacher & Student IDOR Boundaries:** Existing Teacher shared-group and Student self-only isolation rules tested in `tests/integration/test_exam_user_details_idor.py` must remain strictly enforced when adding `admin` access to `GET /api/v1/exams/{exam_id}/users/{user_id}` and `GET /api/v1/users/{user_id}/exams-results`.
6. **Existing Exam Grading & Reading-Level Rules:** Do not alter `calculate_user_rating(...)` thresholds, `process_result.get_right_count_user_result(...)` phonetic scoring, or `ExamResult.tsx`'s 5-category score calculation logic (the dashboard aligns *to* `ExamResult.tsx`, not the reverse).
7. **Existing `src/Frontend/package.json` `@radix-ui` `pnpm.overrides`:** Keep overrides intact (`tests/radix-react19-ref.test.cjs` must pass).
8. **BigQuery Dataset / Table Identity & Streaming-Buffer Safety:** Never drop/recreate `dataset_lia.student_results`, never change its `southamerica-east1` location, and never run DML (`UPDATE`/`DELETE`/`MERGE`/`TRUNCATE`) against `student_results` in runtime code or backfill scripts.
9. **Cloud SQL Connection Pool Bounds:** Keep `_DB_POOL_SIZE=2` / `_DB_MAX_OVERFLOW=2`, Gunicorn workers (`2`), and Cloud Run `--max-instances=2` unchanged; never run BigQuery or `SessionFactory` calls inside an open `UnitOfWork`.

---

## 8. Testing Strategy

1. **Backend Unit Tests (`tests/unit/test_dashboard_domain.py`, no DB):**
   - Question-type classification (all 8 types + `None` legacy fallback), skill grouping, Reading Level pedagogical ordering, KPI threshold validation (`0 <= intervention < target <= 100`), intervention reason badges (`fluency`, `comprehension`, `pre_reader`), RBAC scope intersection (Admin, Teacher with valid intersection, Teacher with non-matching filter → empty, Teacher with 0 classes or 0 schools → empty, Student forcing self-only), and parameterized BigQuery SQL builder assertions (`QUALIFY ROW_NUMBER()`, `SAFE_DIVIDE`, zero string-interpolated user values).
2. **Backend Integration Tests (`tests/integration/`):**
   - `test_dashboard_analytics_and_rbac.py`:
     - Recording verification: `MULTIPLE_CHOICE` submission computes `user_accuracy`/`total_accuracy` in PostgreSQL AND calls `analytical.save(...)`; `processor/_handle` writes all 9 new fields for both fluency and AI-evaluated questions without skipping on already-finished `ExamUser`.
     - Strict RBAC matrix across `/overview`, `/students`, `/students/{student_id}`, `/exams-cohorts`, `/export`, and hardened legacy `/users/dashboard`: Admin (all), Teacher (only assigned schools ∩ assigned classes; UUID-str filter mismatch & empty assignment fail closed with 0 rows; cross-class student detail returns `403`), Student (self-only `/overview` & `/students/{self}`; `403` on peer `student_id`; `401`/`403` on `/students`, `/exams-cohorts`, `/export`), unauthenticated (`401`/`403`).
     - Metric consistency: Fluency % and Comprehension % never mix; deduplication picks latest `synced_at`; authoritative exam rating resolves across multi-question exams; Exams Taken counts distinct `(student_uuid, exam_uuid)`; CSV export neutralizes formula cells (`=CMD()`, `+1`, `-1`, `@SUM`) and sets `Cache-Control: no-store` + `Content-Disposition: attachment`.
   - `test_dashboard_settings_and_sync.py`:
     - Default singleton seeding (`70/50/70/50`, `Pré-leitor 1..4`), `PUT /settings` validation (`422` on `intervention >= target`, extra fields, invalid ratings), `POST /settings/reset`, non-admin `401`/`403`, and `POST /sync` idempotent reconciliation + `429` cooldown + `409` concurrent lock + sanitized error recording.
   - `test_exam_user_details_idor.py`: Verify `admin` can now access `GET /api/v1/exams/{exam_id}/users/{user_id}` and `GET /api/v1/users/{user_id}/exams-results` while all existing Teacher/Student IDOR assertions remain green.
   - `test_no_default_admin_credentials.py`: Update pinned single-head revision to the new `dashboard_settings` migration revision.
3. **Frontend Contract & Build Tests (`src/Frontend/`):**
   - `tests/dashboard-revamp-i18n.test.cjs`: Verify 3-locale parity (`en-US`, `pt-BR`, `es-ES`) across `dashboard.json`, `common.json`, and `toast.json`; zero occurrences of inline `DASHBOARD_LANG` or invalid Tailwind shades; `SCOPE_USER` enabled on `/reports/dashboard` & `Menu.tsx`; `SCOPE_ADMIN` gate on `/admin/dashboard-settings`; `api.ts` `remakeRequest` forwards `responseType`; TanStack Query v5 `keepPreviousData` usage.
   - Full `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`.

---

## 9. Boundaries

- **Always:**
  - Validate every Backend touched file with `ruff check` and strict `mypy`, and run Backend unit + integration tests plus Frontend `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`.
  - Keep `adapters/memory/` in sync with every `UnitOfWork` / repository port change.
  - Keep all BigQuery SQL strictly parameterized (`ScalarQueryParameter` / `ArrayQueryParameter`) and fail closed on empty non-admin scopes.
  - Add every new UI/toast key to all 3 locales (`en-US`, `pt-BR`, `es-ES`) with parameterless Zod keys in `toast.json`.
- **Ask First:**
  - Before running `terraform apply` (especially `07-analytics.tf` `deletion_protection` or `schema.json` changes) or executing `scripts/backfill_bigquery_results.py` against a production GCP project.
  - Before adding any new Python or npm dependency.
- **Never:**
  - Never read, log, or commit `.env`, service-account JSON keys, `terraform.tfstate*`, `terraform.tfvars`, `backend.tf`, `variables.tf`, `src/Agent/deploy/deploy.py`, or `local_pubsub_forwarder.py`.
  - Never modify `src/Agent/`, legacy Looker embed code, or `platform_settings` / `pedagogical_rubrics`.
  - Never run DML (`UPDATE`, `DELETE`, `MERGE`, `TRUNCATE`) against live BigQuery `student_results`.
  - Never log student PII (names, emails, transcripts) or expose raw BigQuery SQL/table paths in API error responses.

---

## 10. Success Criteria

1. **Zero Missing Records Across All 8 Question Types:** Submitting a `MULTIPLE_CHOICE` question records non-zero PostgreSQL accuracy and streams a complete BigQuery row; processing any of the 4 AI-evaluated spoken question types streams `question_type`, `ai_is_correct`, `ai_feedback`, `result_uuid`, and `synced_at` without polluting Oral Reading Fluency accuracy.
2. **Zero Intra-Dashboard Discrepancies:** Under every combination of filters (School, Grade, Class, Exam, Reading Level, Date Range, Search), Overview KPIs, Reading Level Distribution, Skills Breakdown, Intervention Needed, Students table, Exams & Cohorts, Student Slide-Over Drawer, and CSV Export all compute from the exact same deduplicated BigQuery CTE (with no 1,000-row truncation), match `/users/[user_id]/results` (`ExamResult.tsx`) on all 4 skill sub-scores, and apply consistent canonical formulas for prompt-word Oral Reading Fluency and all-5-type Comprehension & Skills.
3. **100% Fail-Closed Role Isolation:** Automated integration tests prove Admin sees all, Teacher sees strictly `(assigned schools ∩ assigned classes)` even when passing hostile `school_ids`/`class_ids` query params or having empty assignments, and Student accesses `/reports/dashboard` seeing strictly their own "My Progress" dashboard (`403` on any peer `student_id`).
4. **Live Admin-Configurable KPI Thresholds & Reconciliation:** Admins can configure and reset Fluency/Comprehension targets, intervention cutoffs, and Pre-reader intervention levels on `/admin/dashboard-settings`, immediately updating dashboard targets, status colors, and Intervention reason badges; both CLI backfill and Admin UI sync idempotently reconcile PostgreSQL into BigQuery without duplicates or streaming-buffer DML errors.
5. **Clean Verification Gates:** Backend `pytest`, `ruff`, strict `mypy`, Agent `pytest` (untouched), and Frontend `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build` all pass cleanly with full 3-locale i18n parity.

---

## 11. Doubt-Driven Reconciliation Log

Fresh-context single-model adversarial review (2 parallel reviewers inspecting Backend/BigQuery/IAC and Frontend/UX/RBAC against the live codebase; cross-model review explicitly offered and skipped by the user) surfaced 22 findings. Every finding was classified against live source files and reconciled into this spec:

| ID | Area | Classification | Resolution Applied |
|---|---|---|---|
| B1 | FastAPI `Depends()` + Pydantic v1 `list[uuid.UUID]` | Valid + actionable | Replaced `BaseModel = Depends()` with `parse_dashboard_filters(...)` dependency function using explicit `fastapi.Query(default=None)`. |
| B2 | `WRITE_APPEND` duplicate flood & MC `question_amount_words` vs untouched `src/Agent/` | Valid + actionable | Added `get_existing_sync_fingerprints()` diffing in `AnalyticsSyncService` (0 rows appended on no-op sync) and safe `question_amount_words` / `response_amount_hits` mapping for MC & AI-evaluated types. |
| B3 | Permanent `last_sync_status == "running"` deadlock on Cloud Run 300s timeout/OOM | Valid + actionable | Added `last_sync_started_at` column + `STALE_SYNC_LOCK_SECONDS = 360` lease reclamation and committed lock UoW before BigQuery I/O. |
| B4 | `schema.json` `BOOLEAN` vs DDL `FLOAT64` + deploy-order `ensure_schema()` | Valid + actionable | Standardized `schema.json` to `"BOOLEAN"`/`"FLOAT"`, GoogleSQL DDL to `BOOL`/`FLOAT64`, and added lazy once-per-process `ensure_schema()` on first BigQuery read/write. |
| B5 | `MULTIPLE_CHOICE` & `processor/_handle` UoW pool/race/`MissingGreenlet`/`ai_is_correct` | Valid + actionable | Moved `analytical.save()` outside `uow` after `commit`, locked `ExamUser` `FOR UPDATE`, queried pending count on `uow._session`, reloaded `ExamUserQuestion` before exiting `uow`, and fixed MC `ai_is_correct` (`total_correct > 0 and right_count == total_correct and wrong_count == 0`). |
| B6 | Admin drill-down on 0-group/multi-group/promoted/`in_progress` exams | Valid + actionable | Checked `"admin"` before `caller_group_ids` returning `groups=None`/`group_id=None`, and gated "View Full Exam Result" link on `exam.exam_status === 'finished'`. |
| B7 | Stale JWT role downgrade bypass | Valid + actionable | Enforced live DB `session.user.role.scopes` with explicit precedence (`admin > educator > student > 403`) on every `/api/v1/dashboard/*` endpoint. |
| B8 | Teacher `403` vs `200` on `/students/{student_id}` | Valid + actionable | Injected `ports.GetUser` to verify shared org+group before BigQuery (returning `403` on out-of-scope or unknown student with no existence oracle). |
| B9 | Legacy `GET /users/dashboard` `school_county` `TypeError` & student class leak | Valid + actionable | Filtered BigQuery keys to `AnalyticalResult` fields, fixed empty-list `is not None` short-circuit, and branched pure-`user` before teacher scoping. |
| B10 | `CustomEncoder` non-UTC datetime shift | Valid + actionable | Normalized timezone-aware `datetime` to `datetime.UTC` before `strftime`. |
| B11 | Legacy `"Leitor"` rating, `QUALIFY` tie-breaker, `row_ids`, pre-backfill AI rows | Valid + actionable / Trade-off | Normalized `'Leitor'` → `'Leitor Iniciante'` in SQL, added `result_uuid DESC NULLS LAST`, guarded `row_ids` against `[None]`, and documented pre-backfill AI-row trade-off in Assumption #7. |
| B12 | `processor/_handle` `stmt_pending` prematurely finishing expired exams | Valid + actionable | Removed `end_date > current_date` predicate from `stmt_pending`. |
| B13 | `dashboard_settings` pytest `create_all` fallback, `default_factory`, DI, shared tokenization | Valid + actionable | Added 0-row default fallback + `ON CONFLICT DO NOTHING`, `default_factory`, `AnalyticsSyncService` DI binding, and shared `extract_question_words` helper. |
| B14 | `GET /export` `StreamingResponse` error contract + UTF-8 BOM + `nosniff` | Valid + actionable | Pre-fetch capped rows before constructing `StreamingResponse` (preserving `503`), prepend `\ufeff`, and set `X-Content-Type-Options: nosniff`. |
| F1 | Array query-param serialization (`getURL`, Axios `1.6.7`, `remakeRequest`) | Valid + actionable | Added `buildDashboardQueryString` using `URLSearchParams` repeated bare keys and forwarded `paramsSerializer` in `api.ts` `remakeRequest`. |
| F2 | `api.ts` error interceptor mishandling `responseType: 'blob'` JSON errors | Valid + actionable | Switched CSV export to `responseType: 'text'` + client-side `Blob` creation and parsed JSON-string error responses in `api.ts` before `.detail` check. |
| F3 | Mathematical parity conflict vs untouched `ExamResult.tsx` | Contract misread → Valid + actionable / Trade-off | Clarified exact parity on all 4 skill sub-scores and documented intentional canonical Fluency prompt-word & all-5-type Comprehension formulas in Section 5.2 and Section 10 #2. |
| F4 | `UserResults.tsx` uncontrolled `<Select>`, `[CATEGORY_USERS]` cache poisoning, Teacher `401`, `dashboard.viewer`-only link | Valid + actionable | Made `<Select>` controlled, keyed query `[CATEGORY_USERS, user_id]`, gated `getUserById` on `SCOPE_ADMIN`, guarded `404 → []` in `getExamsResultsByUserId`, and hid drill-down link for `dashboard.viewer`-only callers. |
| F5 | `RBACWrapper` blank page + `(signed)/layout.tsx` `text-white`, `user.user_id` vs `user.id`, `Menu.tsx` stale `useState` | Valid + actionable | Adopted inline `isAdmin` + explicit `text-slate-900 dark:text-slate-100`, mandated `user?.user_id`, and derived `Menu.tsx` item `render` dynamically. |
| F6 | `ui/pagination.tsx` English text, `ui/sheet.tsx` width cap, `ui/badge.tsx` invalid dark class | Valid + actionable | Mandated localized pagination buttons, `w-full sm:max-w-2xl overflow-y-auto` on `<SheetContent>`, and explicit dark text classes on `<Badge>`. |
| F7 | Global `QueryClient` `retry: 3` / `refetchOnWindowFocus: true` + `200` on zero-exam student | Valid + actionable | Set `retry: false` and `refetchOnWindowFocus: false` on all BigQuery hooks; guaranteed `200` (`exams: []`) for zero-exam student detail. |
| F8 | i18n namespace clean, sidebar label length, `export default Dashboard`, `api.ts` test guard | Verified constraint | Documented concise `≤ 24` char label, `export default Dashboard`, and `api.ts` contract preservation. |

---

## 12. Open Questions

None blocking — all architectural, RBAC, metric, backfill, KPI configuration, and UX decisions were confirmed during `/grill-me` and reconciled against official documentation. Two operational confirmations remain for deployment time (not blocking implementation):
1. When preparing production Terraform rollout for `src/IAC/bq/schema.json`, should we also flip `deletion_protection = "true"` in `src/IAC/07-analytics.tf` after confirming `terraform plan` shows an in-place update (`~`)?
2. Should the legacy `GET /api/v1/users/dashboard` endpoint remain permanently hardened for backward compatibility, or be marked deprecated for removal in a future release once `/api/v1/dashboard/*` is live?
