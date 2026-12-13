# Analytical Dashboard Data Integrity, Role Isolation & UX Revamp — Implementation Walkthrough

This walkthrough documents the incremental, Test-Driven Development (TDD) implementation of [`docs/specs/spec-analytics-dashboard-revamp.md`](../specs/spec-analytics-dashboard-revamp.md) (sourced from [`docs/intents/intent-analytics-dashboard-revamp.md`](../intents/intent-analytics-dashboard-revamp.md)) on branch `analytics-dashboard-revamp`.

---

## 1. Root Causes Resolved & Architecture Summary

| Surface | Root Cause Resolved & Implemented Behavior |
|---|---|
| **BigQuery Schema & Recording Pipelines** | Appended 9 backward-compatible `NULLABLE` columns (`result_uuid`, `question_type`, `question_name`, `ai_is_correct` (`BOOLEAN`), `ai_feedback`, `user_accuracy` (`FLOAT`), `total_accuracy` (`FLOAT`), `exam_user_status`, `synced_at` (`TIMESTAMP`)) to `src/IAC/bq/schema.json` (total 33 columns; all 24 legacy columns untouched) with lazy once-per-process `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` in `BigQuery.ensure_schema()`. Fixed `send_question_data` (`MULTIPLE_CHOICE` branch) to lock `ExamUser` `FOR UPDATE`, compute strict accuracy (`wrong_count == 0`), and save `AnalyticalResult` outside `UnitOfWork` after commit. Fixed `processor/_handle` to remove `end_date > current_date` from `stmt_pending`, stop skipping BigQuery writes when `exam_user.status == FINISHED`, populate all 9 new fields (keeping `question_amount_words = 1` / `response_amount_hits = 1|0` for AI-evaluated questions so untouched `src/Agent/` never false-positives), and save to BigQuery outside `UnitOfWork`. Fixed `CustomEncoder` in `helpers/util.py` to normalize timezone-aware `datetime` values to UTC before formatting. |
| **PostgreSQL KPI Settings & Idempotent Reconciliation** | Added singleton `dashboard_settings` table (`id = 1`, `CheckConstraint`s enforcing `0 <= intervention < target <= 100`, `JSONB` `intervention_reading_levels`, and `last_sync_started_at` lease column) in Alembic revision `g2c9d4e5f6b7` (single head over `f1b8c3d4e5a6`) with SQLAlchemy + in-memory adapters. Added `AnalyticsSyncService` (`src/api/domain/service/analytics_sync.py`) and standalone CLI (`scripts/backfill_bigquery_results.py`, `--dry-run`, `--batch-size`) that acquire/release single-flight locks (`409` active, `429` 60s cooldown, `360s` stale-lock recovery) in short UoWs, stream finished PostgreSQL `ExamUserQuestion` rows in bounded chunks via `SessionFactory`, diff via `row_sync_fingerprint`, and append only missing/changed rows via `load_table_from_json(WRITE_APPEND)` (zero BigQuery DML). |
| **Server-Side Aggregations & Fail-Closed RBAC** | Built pure domain module `api/domain/dashboard.py` and dedicated `/api/v1/dashboard` router (`GET /overview`, `GET /students`, `GET /students/{student_id}`, `GET /exams-cohorts`, `GET /export`, `GET /settings`, `PUT /settings`, `POST /settings/reset`, `POST /sync`) using an explicit `parse_dashboard_filters` FastAPI dependency (avoiding FastAPI `0.115.6` + Pydantic v1 `Depends()` list-drop). All BigQuery queries run parameterized `QUALIFY ROW_NUMBER()` deduplication (`result_uuid DESC NULLS LAST`), normalize legacy `'Leitor'` → `'Leitor Iniciante'`, separate Oral Reading Fluency from Comprehension & 4 Skills, and evaluate live DB `session.user.role.scopes` fail-closed (`admin > educator (exam.list \| dashboard.viewer) > student (user) > 403`). Hardened legacy `GET /api/v1/users/dashboard` (fixing `UUID`-vs-`str` Teacher intersection, pure-`user` self-scoping, and `school_county` `TypeError`) and enabled Admin drill-down on `GET /api/v1/users/{user_id}/exams-results` and `GET /api/v1/exams/{exam_id}/users/{user_id}`. CSV export pre-fetches capped `<= 10,000` rows before `StreamingResponse`, prepends UTF-8 BOM `\ufeff`, applies `sanitize_csv_cell`, and sets `Content-Disposition: attachment`, `Cache-Control: no-store`, and `X-Content-Type-Options: nosniff`. |
| **Frontend Services, KPI Settings & Revamped Role Dashboards** | Updated `api.ts` (`remakeRequest` forwards `responseType`/`paramsSerializer`; error interceptor parses JSON-string errors), guarded `getExamsResultsByUserId` against `404 → undefined`, added `services/dashboard.ts` (`URLSearchParams` repeated bare array keys, `responseType: 'text'` CSV `Blob`), added 3-locale `dashboard.json` + concise `<= 24`-char `sidebar.options.dashboard_settings` + parameterless `toast.json` keys (`en-US`, `pt-BR`, `es-ES`), updated `Menu.tsx` (dynamic live permissions, `SCOPE_USER` on `reports`, `/admin/dashboard-settings` link), and fixed `UserResults.tsx` (controlled `<Select>`, `?exam_id=` pre-selection, `[CATEGORY_USERS, user_id]` cache key, `SCOPE_ADMIN`-only `getUserById`). Built `/admin/dashboard-settings` (`DashboardSettings.tsx` with inline `isAdmin`, Zod validation, Reset to Defaults, and Sync/Reconcile button) and replaced monolithic `Dashboard.tsx` with role-routed `<EducatorDashboard />` (unified filter bar, CSV export, 6-card KPI strip, 3 Radix `<Tabs>`: Overview / Students / Exams & Cohorts, slide-over `<StudentDetailDrawer />`) and encouraging `<StudentDashboard />` ("My Progress" with `ReadingLevelLadder`, `SkillProfileBars`, timeline, and expandable Recent Exams using `user?.user_id`). |

---

## 2. Incremental TDD Slices (`analytics-dashboard-revamp`)

Each slice followed **RED → GREEN → VERIFY → COMMIT** with isolated atomic commits:

### Docs Baseline (`16f70c2`)
- **Files:** `AGENTS.md`, `docs/intents/intent-analytics-dashboard-revamp.md`, `docs/specs/spec-analytics-dashboard-revamp.md`
- **Summary:** Captured dashboard revamp requirements via `/grill-me`, verified all framework/library contracts against official docs (`source-driven-development`), and reconciled all 22 fresh-context adversarial findings (`doubt-driven-development`) prior to coding.

### Slice 1 — Backend Characterization Tests (`c89d02c`)
- **Files:** `src/Backend/tests/integration/test_dashboard_analytics_and_rbac.py`
- **Changes:** Added 3 baseline characterization tests pinning `/api/v1/users/dashboard` auth/admin access, `/api/v1/users/{id}/exams-results`, and `/api/v1/exams/{id}/users/{id}` behavior.
- **Verification:** `3 passed`; `ruff check` and strict `mypy` `0` errors.

### Slice 2 — BigQuery Schema Evolution, Domain, KPI Settings Model/Migration & Adapters (`ad46d72`)
- **Files:** `src/IAC/bq/schema.json`, `src/Backend/src/api/helpers/{util,schemas}.py`, `src/Backend/src/api/errors.py`, `src/Backend/src/api/domain/dashboard.py`, `src/Backend/src/api/models/{dashboard_settings,__init__}.py`, `src/Backend/migrations/versions/2026_12_12_213000-g2c9d4e5f6b7_add_dashboard_settings.py`, `src/Backend/src/api/ports/{analytical,dashboard_settings,unit_of_work,__init__}.py`, `src/Backend/src/api/adapters/{sqlalchemy,memory}/{dashboard_settings,unit_of_work}.py`, `src/Backend/src/api/adapters/google/bigquery.py`, `src/Backend/src/api/dependencies.py`, `src/Backend/tests/{conftest.py,unit/test_dashboard_domain.py,integration/test_no_default_admin_credentials.py}`
- **Changes:** Appended 9 `NULLABLE` BigQuery columns, fixed UTC serialization in `CustomEncoder`, built pure dashboard domain & SQL CTE builders, created singleton `dashboard_settings` ORM + Alembic migration `g2c9d4e5f6b7`, added BigQuery `ensure_schema`/`save_batch`/fingerprints/server-aggregated queries, and extended `MockAnalyticalResult` + unit tests.
- **Verification:** `32 passed`; `alembic heads` = `g2c9d4e5f6b7 (head)`; `ruff check` and strict `mypy` `0` errors.

### Slice 3 — Recording Pipeline Fixes, Legacy Dashboard Hardening & Admin Drill-Down (`6ba5dc0`)
- **Files:** `src/Backend/src/api/ports/exam.py`, `src/Backend/src/api/adapters/sqlalchemy/exam.py`, `src/Backend/src/api/routers/exams/endpoints.py`, `src/Backend/src/api/routers/users/endpoints.py`, `src/Backend/src/api/routers/processor/endpoints.py`, `src/Backend/tests/integration/test_dashboard_analytics_and_rbac.py`
- **Changes:** Fixed `MULTIPLE_CHOICE` and AI-evaluated spoken BigQuery writes (moved outside `UnitOfWork`), hardened legacy `GET /api/v1/users/dashboard` fail-closed RBAC & `school_county` key filtering, and enabled Admin access on `GET /api/v1/users/{user_id}/exams-results` and `GET /api/v1/exams/{exam_id}/users/{user_id}`.
- **Verification:** `24 passed` (`test_dashboard_analytics_and_rbac.py`, `test_exam_user_details_idor.py`, `test_specific_knowledge_grounding.py`); `ruff check` and strict `mypy` `0` errors.

### Slice 4 — `/api/v1/dashboard` Router, `AnalyticsSyncService` & Backfill CLI (`9365444`)
- **Files:** `src/Backend/src/api/domain/service/analytics_sync.py`, `src/Backend/scripts/backfill_bigquery_results.py`, `src/Backend/src/api/routers/dashboard/{__init__,schemas,endpoints}.py`, `src/Backend/src/api/{dependencies,factory,routers/__init__}.py`, `src/Backend/tests/integration/{test_dashboard_settings_and_sync,test_dashboard_analytics_and_rbac}.py`
- **Changes:** Implemented all 9 `/api/v1/dashboard/*` endpoints with live-DB RBAC, Teacher anti-oracle checks (`403` on out-of-scope/unknown UUID), pre-fetched formula-safe UTF-8 BOM CSV export, `AnalyticsSyncService` bounded-chunk reconciliation with lease lock & 60s cooldown, and CLI backfill script.
- **Verification:** `51 passed`; `ruff check` and strict `mypy` `0` errors.

### Slice 5 — Frontend API Services, 3-Locale i18n, `UserResults` Fix & Admin KPI Settings (`fedd94a`)
- **Files:** `src/Frontend/src/api/api.ts`, `src/Frontend/src/constants/endpoints.ts`, `src/Frontend/src/interfaces/{dashboard,menu}.ts`, `src/Frontend/src/services/{dashboard,user}.ts`, `src/Frontend/src/libs/i18n/i18n-config.ts`, `src/Frontend/src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{dashboard,common,toast}.json`, `src/Frontend/src/components/menu/Menu.tsx`, `src/Frontend/src/components/user-results/UserResults.tsx`, `src/Frontend/src/components/dashboard/DashboardSettings.tsx`, `src/Frontend/src/app/[locale]/(signed)/admin/dashboard-settings/page.tsx`, `src/Frontend/tests/dashboard-revamp-i18n.test.cjs`
- **Changes:** Added `api.ts` retry/JSON-error fixes, `services/dashboard.ts` (`URLSearchParams` repeated keys + text CSV export), 3-locale `dashboard.json`/`common.json`/`toast.json` parity, live-permission `Menu.tsx`, `UserResults.tsx` `?exam_id=` pre-selection & cache-key fix, and `/admin/dashboard-settings` UI.
- **Verification:** `pnpm test` (`22/22`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

### Slice 6 — Revamped Educator 3-Tab & Student "My Progress" Dashboards (`174c128`)
- **Files:** `src/Frontend/src/components/dashboard/{Dashboard,EducatorDashboard,StudentDashboard,DashboardFilterBar,OverviewTab,StudentsTab,ExamsCohortsTab,StudentDetailDrawer,SkillProfileBars,ReadingLevelLadder}.tsx`, `src/Frontend/src/app/[locale]/(signed)/reports/dashboard/page.tsx`, `src/Frontend/tests/dashboard-revamp-i18n.test.cjs`
- **Changes:** Replaced monolithic `Dashboard.tsx` (removing inline `DASHBOARD_LANG` and legacy `LIMIT 1000` dump) with role-routed Educator 3-Tab and Student "My Progress" views, TanStack Query v5 `placeholderData: keepPreviousData` + `retry: false` + `refetchOnWindowFocus: false`, localized pagination, `sm:max-w-2xl overflow-y-auto` detail drawer with conditional full-result drill-down, and `SCOPE_USER` access on `/reports/dashboard`.
- **Verification:** `pnpm test` (`24/24`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

---

## 3. Security & Reliability Verification Checklist

- **Fail-Closed Live-DB RBAC & Anti-Oracle:** Every `/api/v1/dashboard/*` endpoint verifies JWT scopes and re-checks live DB `session.user.role.scopes`. Teachers are strictly bounded to the intersection of assigned organizations AND assigned classes (`str`-normalized UUIDs), and `/students/{student_id}` validates target membership via `ports.GetUser` returning `403` (never `404`) for out-of-scope or unknown UUIDs. Students are strictly restricted to `student_uuid == str(session.user_id)`, receive `403` on educator endpoints and peer detail URLs, and receive `200` with `exams: []` when they have 0 results.
- **CSV Formula Neutralization & Response Hardening:** `GET /api/v1/dashboard/export` pre-fetches capped rows (`<= 10,000`) before `StreamingResponse` (clean `503` on BigQuery error), prepends UTF-8 BOM `\ufeff`, passes every cell through `helpers/data.py:sanitize_csv_cell`, and sets `Content-Disposition: attachment`, `Cache-Control: no-store`, and `X-Content-Type-Options: nosniff`.
- **Cloud SQL Pool & BigQuery Safety:** All BigQuery `save()` / `save_batch()` calls execute strictly outside `UnitOfWork` blocks; sync locks acquire and commit in short UoWs with `360s` crash-safe stale-lock recovery and `60s` cooldown; zero BigQuery DML (`UPDATE`/`DELETE`/`MERGE`/`TRUNCATE`) is ever issued against `student_results`.
- **Untouched Boundaries:** Zero new Python or npm dependencies; `src/Agent/` untouched (`42 passed`); legacy Looker embed, `platform_settings`, `pedagogical_rubrics`, `calculate_user_rating`, `ExamResult.tsx` scoring, and `@radix-ui` `pnpm.overrides` untouched; `terraform apply` was NOT run (deployers should inspect `terraform plan` in `src/IAC/` before applying the 9 nullable column additions in-place).

---

## 4. Final Verification Results

- **Backend Full Test Suite (`cd src/Backend && poetry run pytest -q`):** **`518 passed`** (`0` failures, `123.14s`).
- **Backend Alembic Migration Head (`cd src/Backend && poetry run alembic heads`):** Single head `g2c9d4e5f6b7 (head)` (`test_no_default_admin_credentials.py` green).
- **Backend Lint & Strict Type-Check (all 16 new/core dashboard files):** `ruff check` `All checks passed!`, strict `mypy` `Success: no issues found in 16 source files`.
- **Agent Regression Suite (`cd src/Agent && PYTHONPATH=. poetry run pytest -q`):** **`42 passed`** (`0` failures, `0.38s`).
- **Frontend Tests (`cd src/Frontend && pnpm test`):** **`24 passed`** (`0` failures), including 3-locale i18n parity, React 19 Radix ref safety, and dashboard revamp contracts.
- **Frontend Lint (`cd src/Frontend && pnpm lint`):** **`0` errors** (only 2 pre-existing `react-hooks/exhaustive-deps` warnings).
- **Frontend Type-Check (`cd src/Frontend && pnpm exec tsc --noEmit`):** **`0` errors**.
- **Frontend Production Build (`cd src/Frontend && pnpm build`):** **`exit 0`**, all App Router routes (including `/[locale]/admin/dashboard-settings` and `/[locale]/reports/dashboard`) compiled cleanly.
- **IAC Schema Validation (`src/IAC/bq/schema.json`):** Valid JSON with 33 columns (24 legacy + 9 appended `NULLABLE` columns using BigQuery REST types).

---

## 5. Post-Deploy Operations Note

1. **Terraform Plan/Apply (`src/IAC/`):** Run `terraform plan` and confirm `google_bigquery_table.resultados_alunos` plans an **in-place update (`~`)** adding the 9 nullable columns (never destroy/replace `-/+`). Note that `BigQuery.ensure_schema()` also lazily runs `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` on first read/write so deploys before Terraform apply will not fail.
2. **Historical Data Backfill:** Run either `cd src/Backend && poetry run python scripts/backfill_bigquery_results.py --dry-run` followed by `poetry run python scripts/backfill_bigquery_results.py`, or click **"Sync / Reconcile Analytics"** on `/admin/dashboard-settings` to populate `question_type`, `ai_is_correct`, `ai_feedback`, `MULTIPLE_CHOICE`, and previously skipped AI-evaluated results in BigQuery.

---

## 6. Post-Implementation Local Bug Fixes

- **BigQuery `400 BadRequest` on `GET /api/v1/dashboard/overview` (`ARRAY_AGG(DISTINCT STRUCT(...))`):** BigQuery GoogleSQL does not allow `DISTINCT` inside aggregate functions over `STRUCT` arguments. Replaced `options_sql` in `src/Backend/src/api/adapters/google/bigquery.py` with `ARRAY(SELECT AS STRUCT ... GROUP BY <uuid>)` subqueries (also guaranteeing one filter option per UUID), added `scope.is_empty` short-circuiting across all BigQuery dashboard methods, and removed the stray `# noqa: E501` comment from inside `cte_sql` in `src/Backend/src/api/domain/dashboard.py`. Guarded with `test_bigquery_adapter_emits_valid_googlesql_without_distinct_struct` in `src/Backend/tests/unit/test_dashboard_domain.py` and verified end-to-end against live BigQuery (`admin`, `empty_teacher`, `student`).
- **Reading Level Key Alignment (`"Leitor Fluente"` vs `"Fluente"`):** Aligned `CANONICAL_READING_LEVELS` (`interfaces/dashboard.ts`), `ReadingLevelLadder.tsx`, `OverviewTab.tsx`, and all 3 `dashboard.json` locale bundles (`en-US`, `pt-BR`, `es-ES`) to exact Backend `models.UserRating.FLUENT.value` (`"Leitor Fluente"`), preventing `next-intl` missing-message errors and `422` validation failures on `/admin/dashboard-settings`. Guarded in `src/Frontend/tests/dashboard-revamp-i18n.test.cjs` (`25 passed`).
- **Admin `401` on `getExamsByUserId` (`services/user.ts:217`) & Dead Full-Result Drill-Downs for BigQuery-Only Rows:** Historical BigQuery students not present in PostgreSQL previously returned `can_drill_down_full_result: true` on `GET /api/v1/dashboard/students/{student_id}`, sending Admins to `/users/{id}/results` (`404` -> `<UserResultsEmptyState />`), whose CTA button hardcoded Student-only `/exams` (`UserExams` -> `GET /api/v1/users/{admin_id}/exams` -> `401 Unauthorized`). Updated `GET /api/v1/dashboard/students/{student_id}` (`endpoints.py` & `schemas.py`) to cross-check PostgreSQL `ListExamsWithResults` and emit per-exam `has_full_result`, gated the "Ver Resultado Completo" link on `exam.has_full_result === true` in `StudentDetailDrawer.tsx` and `StudentDashboard.tsx`, updated `UserResultsEmptyState.tsx` to route non-students back to `/reports/dashboard`, and gated `UserExams.tsx` queries on `[SCOPE_USER, SCOPE_USER_IMPERSONATE, SCOPE_USER_LIST]`. Guarded in `test_student_detail_drill_down_gated_by_postgres_finished_result` and `tests/dashboard-revamp-i18n.test.cjs` (`26 passed`).
