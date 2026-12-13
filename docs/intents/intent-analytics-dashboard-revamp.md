# Intent: Analytical Dashboard Data Integrity, Role Isolation & UX Revamp

**Status:** Confirmed, Source-Reconciled & Doubt-Verified (Ready for Implementation Planning)  
**Date:** 2026-12-12

## Detected Stack & Locked Versions

- **Backend (`src/Backend/pyproject.toml`, verified against installed Poetry venv):** Python `3.13.5` (`>=3.11,<3.14`), Poetry (`api` under `src/`), `fastapi` `0.115.6` (`^0.115.0`), `fastapi-injector` `0.6.2` (`^0.6.0`), `injector` `0.20.1` (`^0.20.1`), **Pydantic v1** `1.10.19` (`^1.10.9`), `sqlalchemy` `2.0.37` (`^2.0.25`, async + `MappedAsDataclass`), `alembic` `1.14.0` (`^1.13.1`, current pinned single head `f1b8c3d4e5a6`), `google-cloud-bigquery` `3.27.0` (`^3.19.0`).
  - **Current Analytics & Recording Surface:**
    - `src/IAC/07-analytics.tf`, `src/IAC/bq/schema.json`, & `src/IAC/.terraform.lock.hcl`: Terraform `hashicorp/google` `7.33.0` (`>= 5.20.0`) managing BigQuery dataset `dataset_lia` (`southamerica-east1`) and table `student_results` (`deletion_protection = "false"`, 24 columns; lacks `result_uuid`, `question_type`, `question_name`, `ai_is_correct`, `ai_feedback`, `user_accuracy`, `total_accuracy`, `exam_user_status`, `synced_at`).
    - `src/Backend/src/api/helpers/schemas.py`: `AnalyticalResult` dataclass (`L60-L89`).
    - `src/Backend/src/api/ports/analytical.py` & `src/Backend/src/api/adapters/google/bigquery.py`: `BigQuery.save(...)` (extra `get_table` RPC + streaming `insert_rows` without `row_ids` or `ignore_unknown_values`) and `BigQuery.get_student_results(...)` (`SELECT * ... LIMIT 1000`, no `ORDER BY`, no `student_uuid` filter).
    - `src/Backend/src/api/routers/processor/endpoints.py`: Audio/AI Pub/Sub handler (`/_handle`, `L340-L669`) and `calculate_user_rating(...)` (`L38-L82`).
    - `src/Backend/src/api/routers/users/endpoints.py`: `GET /api/v1/users/dashboard` (`L213-L268`, scopes `["admin", "exam.list"]`), `GET /api/v1/users/export` (`L50-L91`, GCS-backed `helpers/data.py:handle_export`), and `POST /api/v1/users/{user_id}/exams/{exam_id}/questions/{question_id}` (`L714-L853`, synchronous `MULTIPLE_CHOICE` grading without BigQuery write).
    - `src/Backend/src/api/routers/exams/endpoints.py`: `GET /api/v1/exams/{exam_id}/users/{user_id}` (`L246-L313`, currently scopes `["exam.list", "user"]` — excludes `admin`).
    - `src/Backend/src/api/models/pedagogical_rubric.py`: Existing singleton `PlatformSetting` (`platform_settings`, `id = 1`, `CheckConstraint("id = 1")`, `default_language`).
    - `src/Backend/src/api/models/exams.py`: 8 `QuestionType` values (`words`, `complex_words`, `phrases`, `multiple_choice`, `understanding_check`, `logical_situations`, `short_explanations`, `specific_knowledge`), 7 `UserRating` values (`Sem Classificação`, `Pré-leitor 1..4`, `Leitor Iniciante`, `Leitor Fluente`), `ExamUser`, and `ExamUserQuestion`.
    - `src/Backend/src/api/helpers/data.py`: `sanitize_csv_cell(...)` (OWASP CWE-1236 formula neutralization).
    - Active DB roles: `admin` (`["admin"]`), `professor` (`["dashboard.viewer", "user.impersonate", "user.list", "group.list", "exam.list"]`), `user` (`["user"]`).
- **Frontend (`src/Frontend/package.json`, verified against installed `node_modules`):** `next` `15.5.29` (App Router), `react` `18.2.0` (Next bundles React 19 internally), TypeScript `^5`, `tailwindcss` `3.4.3` (default `50`–`950` shade scale + custom theme tokens in `tailwind.config.ts`), `next-intl` `3.26.5` (`en-US`, `pt-BR`, `es-ES`), `@tanstack/react-query` `5.28.6` (`keepPreviousData` exported as function), `@radix-ui/react-tabs` `1.1.13`, `@radix-ui/react-dialog` `1.0.5`, `@radix-ui/react-select` `2.0.0`, `axios` `1.6.7`, `zod` `3.22.4`, `react-hook-form` `7.51.0`, `pnpm@9.0.2`.
  - **Current Dashboard, API & Results Surface:**
    - `src/Frontend/src/app/[locale]/(signed)/reports/dashboard/page.tsx`: Wraps `<Dashboard />` in `<RBACWrapper requiredScopes={[SCOPE_ADMIN, SCOPE_DASHBOARD_VIEWER, SCOPE_EXAM_LIST]}>` (excludes `SCOPE_USER`).
    - `src/Frontend/src/components/menu/Menu.tsx`: Sidebar `reports` entry (`L41-L47`) excludes `SCOPE_USER`.
    - `src/Frontend/src/components/dashboard/Dashboard.tsx`: 1,093-line monolithic component fetching raw BigQuery rows via `getDashboardResults()` (`src/Frontend/src/services/user.ts:249-271`) with hardcoded inline `DASHBOARD_LANG` dictionary, non-existent Tailwind classes (`slate-150`, `green-55`, etc.), and client-side aggregations.
    - `src/Frontend/src/api/api.ts`: Axios interceptors (`L30-L55` `remakeRequest` retries `401` with `{ params, headers, _retry: true }` — currently omits `responseType`; `L148-L156` resolves `404` as `undefined`).
    - `src/Frontend/src/components/ui/{sheet,tabs,select,badge,card,table,pagination,progress}.tsx`: Existing Radix/shadcn UI primitives ready for reuse.
    - `src/Frontend/src/components/user-results/ExamResult.tsx`: PostgreSQL-backed per-exam detailed result view separating Oral Reading Fluency (`words`/`complex_words`/`phrases`) from skill categories (`Text Comprehension`, `Critical Thinking`, `Communication & Problem Solving`, `Specific Knowledge`).
- **Downstream Consumers (Read-Only Compatibility Boundary):**
  - `src/Agent/tools/bq_query.py` & `src/Agent/tools/pedagogical_recommendations.py`: Query `dataset_lia.student_results` directly.
  - `src/Backend/src/api/routers/auth/endpoints.py` (`/auth/dashboard`) & `src/Frontend/src/components/looker/Looker.tsx`: Legacy Looker embed surface.

## Background, Motivation & Codebase Root-Cause Audit

A full review of the analytical pipeline and dashboard revealed concrete root causes behind missing records, contradictory numbers within the same screen, role-isolation/leakage flaws, and disorganized UX:

### 1. Missing, Incomplete, or Corrupted Data Recording
- **`MULTIPLE_CHOICE` responses are never written to BigQuery:** `send_question_data` (`src/Backend/src/api/routers/users/endpoints.py:821-837`) grades `MULTIPLE_CHOICE` synchronously in PostgreSQL, leaves `user_accuracy` and `total_accuracy` at `0.0`, and never calls `analytical.save(...)`.
- **AI-evaluated spoken responses record `0` hits and lose verdicts:** In `processor/endpoints.py:477-528`, `UNDERSTANDING_CHECK`, `LOGICAL_SITUATIONS`, `SHORT_EXPLANATIONS`, and `SPECIFIC_KNOWLEDGE` leave `right_count = 0` even when `ai_is_correct == True`. BigQuery receives `response_amount_hits = 0` against `question_amount_words = len(question_prompt_words)` and stores no `question_type` or `ai_is_correct`, turning every correct comprehension/knowledge answer into **0% accuracy** and falsely flagging fluent students for intervention.
- **Silent truncation and write loss:** `BigQuery.get_student_results` (`bigquery.py:135-140`) executes `SELECT * ... LIMIT 1000` with no `ORDER BY`, silently dropping rows once the table exceeds 1,000 responses. `processor/endpoints.py:663-667` logs a warning and returns `200` if `analytical.save(...)` fails, permanently dropping rows without retry or reconciliation. Additionally, `processor/endpoints.py:624-629` exits early before `analytical.save(...)` when `exam_user.status == FINISHED` with 0 pending questions.
- **Intermediate stale `user_rating` per question:** Because BigQuery appends one row per question with the running `exam_user.user_rating` at that moment, earlier questions in the same exam carry older ratings (e.g., `Sem Classificação`) while later questions carry upgraded ratings (e.g., `Leitor Fluente`), and retries/replays can create duplicate rows with no deduplication key.

### 2. Data Discrepancies Within the Same Dashboard
- **Filtered vs. unfiltered widgets on the same screen:** In `Dashboard.tsx`, the Active Students KPI subtitle (`In {classOptions.length} Classes`, `L521`) and the entire **Exams Assessment** card (`L924-L958`) compute directly from unfiltered `data`, contradicting filtered KPIs and student tables.
- **Exam filter does not filter student metrics:** `studentMetrics` (`L267-L314`) aggregates across *all* exams before `selectedExam` is applied (`L338-L346`), so selecting a specific exam still displays multi-exam accuracy, counts, and attempts for matching students.
- **Contradictory math & grouping:** Class Accuracy averages student percentages unweighted (`L372`), Student Accuracy divides summed hits by summed words across incompatible question types (`L307`), Exams Assessment groups by `exam_name` string instead of `exam_uuid`, and `"Evaluations Taken"` counts individual *question* rows (`L390`) rather than exam submissions.
- **Contradictory word-level highlights & KPI badges:** The detail view (`L1051-L1080`) recomputes green/red word highlights in JS via naive exact-string matching, disagreeing with Backend phonetic matching (`espeak` + Levenshtein `right_count`). KPI card claims `"Target > 70%"` while table badges highlight green at `>= 80%`. Reading level badges check `.toLowerCase().includes("leitor")` (`L686, L819`), coloring `"Pré-leitor 1..4"` **green** like fluent readers.
- **Split-brain vs. `/users/results`:** `ExamResult.tsx` reads accurate multi-skill scores from PostgreSQL, showing completely different metrics for the same student than `/reports/dashboard`.

### 3. Data Leakage & Broken Role Isolation
- **Teacher scope bypass (IDOR / fail-open):** In `src/Backend/src/api/routers/users/endpoints.py:236-254`, `gp.id in groups` and `org.id in organizations` compare `uuid.UUID` objects against `str` query parameters — always evaluating to `False` and producing `[]`. Because `bigquery.py:118-129` checks `if organizations:` / `if groups:`, empty lists `[]` (and `None` when a teacher has no assignments) **omit the `WHERE` predicate entirely**, leaking all classes and all schools across the platform.
- **Students completely blocked:** `GET /api/v1/users/dashboard`, `Menu.tsx`, and `reports/dashboard/page.tsx` omit the `user` scope, and `BigQuery.get_student_results` has no `student_uuid` constraint.
- **Admin drill-down gap:** `GET /api/v1/exams/{exam_id}/users/{user_id}` (`routers/exams/endpoints.py:246-291`) only authorizes `["exam.list", "user"]`, blocking `admin` users from following a student drill-down link into full exam results.

### 4. Misleading & Disorganized UX
- `Dashboard.tsx` packs all widgets into one cluttered scroll view with a bottom-mounted detail panel, uses an inline hardcoded `DASHBOARD_LANG` dictionary instead of `next-intl` JSON bundles (leaving `"Missed"` untranslated in `pt-BR` and `es-ES`), and references non-existent Tailwind 3 shades (`slate-150`, `slate-350`, `slate-450`, `slate-750`, `green-55`, `blue-55`, `amber-55`, `red-550`, etc.).

## Confirmed Definitions & Requirements

### 1. BigQuery as Primary Analytical Store & Backward-Compatible Schema Evolution
- **Keep BigQuery (`dataset_lia.student_results`) as the primary analytical data store** for the Dashboard so the Dashboard, AI Agent, and BI tools share one unified analytical dataset.
- **Expand `student_results` (`src/IAC/bq/schema.json`) by appending backward-compatible `NULLABLE` columns at the end of the schema** (BigQuery requires new columns on existing tables to be `NULLABLE` and appended; all 24 existing columns and types remain unchanged so `src/Agent/` and Looker continue working without modification):
  - `result_uuid` (`STRING`, nullable): `ExamUserQuestion.id` for deterministic row identity and deduplication.
  - `question_type` (`STRING`, nullable): canonical `QuestionType` value (`words`, `complex_words`, `phrases`, `multiple_choice`, `understanding_check`, `logical_situations`, `short_explanations`, `specific_knowledge`).
  - `question_name` (`STRING`, nullable): question label/title for clean drill-down presentation.
  - `ai_is_correct` (`BOOL`, nullable): authoritative correctness verdict for `multiple_choice`, `understanding_check`, `logical_situations`, `short_explanations`, and `specific_knowledge`.
  - `ai_feedback` (`STRING`, nullable): AI evaluation feedback text for drill-down inspection.
  - `user_accuracy` (`FLOAT64`, nullable) & `total_accuracy` (`FLOAT64`, nullable): authoritative per-question accuracy values matching PostgreSQL.
  - `exam_user_status` (`STRING`, nullable): `ExamUser.status` (`in_progress` | `finished`).
  - `synced_at` (`TIMESTAMP`, nullable): reconciliation/write watermark so append-only backfill rows supersede older snapshots in `QUALIFY ROW_NUMBER()` deduplication **without** overwriting the student's historical `response_timestamp` and **without** executing DML against BigQuery's streaming buffer.
- **Safe In-Place Schema Evolution:** Apply new nullable columns to existing deployments via idempotent BigQuery DDL (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS ...`, free instantaneous metadata update) inside the backfill/sync routine, in addition to appending them to `src/IAC/bq/schema.json` for fresh Terraform provisions. Verify `terraform plan` shows in-place update (`~`) — never destroy/recreate (`-/+`), especially since `src/IAC/07-analytics.tf:35` currently sets `deletion_protection = "false"`.
- **Keep `src/Agent/` and legacy Looker embed code untouched in this pass:** Do not modify `src/Agent/` tools or remove `/auth/dashboard` / `Looker.tsx`; guarantee strict backward compatibility of existing `student_results` column names and semantics.

### 2. Complete Real-Time Recording, Deduplication & PostgreSQL Alignment
- **Write ALL 8 question types to BigQuery in real time using `insert_rows_json`:**
  - Replace `client.get_table(table_ref)` + `client.insert_rows(table, row)` in `src/Backend/src/api/adapters/google/bigquery.py` with `client.insert_rows_json(table_id, json_rows, row_ids=[...], ignore_unknown_values=True, timeout=...)` (verified in installed `google-cloud-bigquery 3.27.0`), eliminating the redundant `get_table` RPC per write, supplying deterministic `row_ids` for best-effort retry deduplication within the streaming buffer, and preventing crashes during rolling deploys before schema columns are added.
  - Fix `MULTIPLE_CHOICE` in `send_question_data` (`src/Backend/src/api/routers/users/endpoints.py`) to compute accurate `user_accuracy` and `total_accuracy` in PostgreSQL (`right_count / total_correct` when `total_correct > 0`, else `0.0`) AND record the completed question to BigQuery with `question_type="multiple_choice"`, `ai_is_correct`, `user_accuracy`, `total_accuracy`, `exam_user_status`, `result_uuid`, and `synced_at`.
  - Fix `processor/_handle` (`src/Backend/src/api/routers/processor/endpoints.py`) so all 4 AI-evaluated spoken question types (`understanding_check`, `logical_situations`, `short_explanations`, `specific_knowledge`) populate `question_type`, `question_name`, `ai_is_correct`, `ai_feedback`, `exam_user_status`, `result_uuid`, and `synced_at` cleanly (and never pollute reading-fluency word-hit ratios), and so completed question rows are never skipped due to the early `exam_user.status == FINISHED` guard.
- **Deduplication & Authoritative Exam-Level Rating in BigQuery Queries:**
  - Because `insert_rows_json` `row_ids` deduplication is officially **best-effort only** (and batch `load_table_from_json` performs no deduplication), every dashboard read query MUST deduplicate `student_results` per `(student_uuid, exam_uuid, question_uuid)` via GoogleSQL `QUALIFY ROW_NUMBER() OVER (PARTITION BY student_uuid, exam_uuid, question_uuid ORDER BY COALESCE(synced_at, response_timestamp) DESC, response_timestamp DESC) = 1`.
  - Derive each `(student_uuid, exam_uuid)`'s authoritative `user_rating` consistently via window/aggregation over the exam's deduplicated rows (selecting the latest non-empty / highest-precedence rating recorded for that student-exam pair, using `SAFE_DIVIDE` for all percentage calculations so zero denominators gracefully yield `NULL` rather than query errors).

### 3. Historical Backfill & Ongoing Reconciliation Operations (Streaming-Buffer Safe)
- **Append-Only Batch Load (No DML on Live Streaming Buffer):** Because BigQuery blocks DML (`UPDATE`, `DELETE`, `MERGE`, `TRUNCATE`) on rows still in `tabledata.insertAll`'s streaming buffer (~30–90 minutes), both the CLI backfill script and Admin UI sync MUST operate **append-only** using free BigQuery batch load jobs (`client.load_table_from_json(rows, table_id, job_config=bigquery.LoadJobConfig(write_disposition=bigquery.WriteDisposition.WRITE_APPEND, ignore_unknown_values=True))`, verified in `google-cloud-bigquery 3.27.0`), stamping `synced_at = NOW()` while preserving each row's original historical `response_timestamp`.
- **Idempotent CLI Backfill Script:** Provide a standalone Backend CLI script (runnable via `poetry run python ...`) that ensures the nullable columns exist (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`), reads finished `ExamUserQuestion` + `ExamUser` + `Question` + `Exam` + `Group` + `Organization` + `User` records from PostgreSQL in bounded batches, and appends reconciled rows into BigQuery (filling missing `MULTIPLE_CHOICE` rows, populating new columns for historical rows, and syncing final `exam_user.user_rating` and `exam_user.status`).
- **Admin UI "Sync / Reconcile Analytics" Action:** Provide an Admin-only `POST /api/v1/admin/dashboard/sync` endpoint (rate-limited/idempotent, awaiting completion directly before returning `200` per Cloud Run request-based CPU throttling rules) and a trigger button on the Admin Dashboard KPI Settings screen displaying the last sync status, timestamp, and synced record counts.
- **No new Cloud Scheduler Terraform resources:** Ongoing sync relies on real-time writes on every finished question plus on-demand CLI/Admin reconciliation.

### 4. Strict Fail-Closed RBAC & Data Isolation
Enforce server-side role isolation in **every** dashboard endpoint (never trusting client-supplied org/group/student filters to widen scope):
- **Admin (`admin` scope):**
  - Can view analytics across **all** schools, classes, grades, exams, and students, filterable by any combination of authorized dimensions.
  - Also authorize `admin` scope on `GET /api/v1/exams/{exam_id}/users/{user_id}` so Admins can follow the dashboard's "View Full Exam Result" drill-down link seamlessly (preserving existing Teacher shared-group and Student self-only IDOR rules, and preserving `QuestionStudentBase` privacy isolation for students).
- **Teacher (`professor` role / `dashboard.viewer` + `exam.list` without `admin`):**
  - **Strict fail-closed scoping:** Always intersect query results with **BOTH** the teacher's assigned `organizations` (`school_uuid`) **AND** assigned `groups` (`class_uuid`), comparing UUIDs normalized as canonical lowercase strings.
  - If a teacher has **0 assigned organizations OR 0 assigned groups**, fail closed and return an **empty dataset** — never omit the `WHERE` predicate and never fall back to school-wide or platform-wide data.
  - Any user-supplied `organizations` or `groups` query filter must be strictly intersected with the teacher's authorized sets; if the intersection is empty, return an empty dataset (never drop the filter).
- **Student (`user` scope without `admin` or `exam.list`):**
  - Enable `/reports/dashboard` in the Frontend sidebar (`Menu.tsx`), route guard (`RBACWrapper`), and Backend dashboard endpoints for `user` scope.
  - **Strict self-only isolation:** Always enforce `student_uuid = str(current_session.user_id)` server-side (ignoring any org/group/student filter params that attempt to access others).
  - Return **strictly the student's own data only** — zero peer names, zero peer counts, zero class/school averages or rankings, and zero Reference Material metadata/content.

### 5. Assessment Metrics Separation & Server-Side BigQuery Aggregations
- **Move all filtering, aggregation, sorting, and pagination server-side into dedicated BigQuery SQL endpoints:**
  - Replace the single raw `SELECT * ... LIMIT 1000` dump with cohesive, server-aggregated dashboard endpoints (e.g., overview/KPIs + filter options + charts, paginated/sortable student performance list, exam & cohort comparisons, on-demand student detail drill-down, and CSV export) sharing a single filtered + deduplicated BigQuery CTE so **every widget on the screen reflects the exact same filtered dataset** and scales far beyond 1,000 rows.
- **Separate AIRA's 8 Question Types into Two Clean Assessment Dimensions (Matching `ExamResult.tsx`):**
  1. **Oral Reading Fluency** (`words`, `complex_words`, `phrases`):
     - Measured by authoritative phonetic word accuracy (`SUM(response_amount_hits) / SUM(question_amount_words)` or authoritative `total_accuracy`) and **Reading Level** (`user_rating`: ordered pedagogically `Pré-leitor 1` → `Pré-leitor 2` → `Pré-leitor 3` → `Pré-leitor 4` → `Leitor Iniciante` → `Leitor Fluente`, with `Sem Classificação` separated).
  2. **Comprehension & Skills** (`multiple_choice`, `understanding_check`, `logical_situations`, `short_explanations`, `specific_knowledge`):
     - Measured strictly by correctness rate (`% of answered questions where ai_is_correct == TRUE`), never mixed with word-count hit ratios.
     - Broken down into the 4 canonical pedagogical skill areas matching `ExamResult.tsx`:
       - **Text Comprehension:** `multiple_choice` + `understanding_check`
       - **Critical Thinking:** `logical_situations`
       - **Communication & Problem Solving:** `short_explanations`
       - **Specific Knowledge:** `specific_knowledge`
- **Consistent Definitions Across All Widgets:**
  - **Cohort KPI averages** (Fluency Avg, Comprehension Avg): equal-weight average across assessed students within the active filters (showing `N/A` / empty state when no questions of that dimension exist in the filtered cohort, never fake `0%`).
  - **Students Assessed:** distinct `student_uuid` count strictly from BigQuery results within the active filters (no cross-DB PostgreSQL enrollment Participation Rate join in this release).
  - **Exams Taken:** distinct `(student_uuid, exam_uuid)` count within the active filters (never counting raw question rows, and always grouping exams by `exam_uuid`, never `exam_name`).
  - **Student Latest Reading Level:** the authoritative reading level of the student's most recent exam within the active filters.

### 6. Admin-Configurable Dashboard KPI Thresholds & Alert Settings
- **Dedicated Admin Configuration Screen (e.g., `/admin/dashboard-settings` under Admin Sidebar):**
  - Persists platform-wide KPI & intervention configuration in PostgreSQL (accessible via `Security(auth.get_token, scopes=["admin"])` for writes, readable by authenticated dashboard endpoints/users for consistent rendering).
  - **Configurable Settings (Pre-Populated with Defaults):**
    - **Oral Reading Fluency Target %** (default: `70%`) — Proficient/on-target threshold.
    - **Oral Reading Fluency Intervention %** (default: `50%`) — Below this triggers Fluency intervention alert.
    - **Comprehension & Skills Target %** (default: `70%`) — Proficient/on-target threshold.
    - **Comprehension & Skills Intervention %** (default: `50%`) — Below this triggers Comprehension intervention alert.
    - **Intervention Reading Levels** (default: `["Pré-leitor 1", "Pré-leitor 2", "Pré-leitor 3", "Pré-leitor 4"]`) — Multi-select of `UserRating` levels that automatically flag a student for intervention.
  - **Validation & Persistence (SQLAlchemy `2.0.37` + Pydantic `1.10.19`):**
    - Persist as columns on existing singleton `platform_settings` (`id = 1`) or a sibling singleton `dashboard_settings` table using `MappedAsDataclass` (`init=False` / `default_factory` for `server_default`-backed columns, PostgreSQL `JSONB` with `server_default=sa.text(...)` and `CheckConstraint` enforcing `0 <= intervention < target <= 100` and `jsonb_typeof(...) = 'array'`). Update the pinned Alembic single-head assertion in `src/Backend/tests/integration/test_no_default_admin_credentials.py` (`f1b8c3d4e5a6` → new revision).
    - Validate write payloads in Pydantic v1 using `class Config: extra = pydantic.Extra.forbid` and `@pydantic.root_validator(pre=False)` enforcing `0 <= intervention_threshold < target_threshold <= 100` and canonical `models.UserRating` allowlist membership; include a **"Reset to Defaults"** action and the **"Sync / Reconcile Analytics"** operational control.
- **Uniform Application Across Dashboard:**
  - KPI target indicators, performance color bands (green `>= target`, blue `>= intervention && < target`, amber/red `< intervention`), and the **"Needs Attention / Intervention"** list all read the **exact same configured thresholds** — eliminating all hardcoded contradictions.
  - Each student flagged in **Needs Attention** displays clear **reason badges** (`Fluency`, `Comprehension`, `Pre-reader`) so educators immediately know which area needs remediation.

### 7. Role-Tailored Information Architecture, UX, Filters & Export
- **Admin & Teacher Experience (`/reports/dashboard`):**
  - **Unified Server-Side Filter Bar** (applied uniformly to all KPIs, charts, tables, alerts, and CSV export):
    - **Admin:** School, Grade, Class, Exam, Reading Level, Date Range, and Student Search, plus Clear Filters and Refresh.
    - **Teacher:** Scoped School (when assigned >1), Grade, Class (authorized classes only), Exam, Reading Level, Date Range, and Student Search, plus Clear Filters and Refresh.
    - **CSV Export Button:** Stream a UTF-8 CSV directly from FastAPI (`StreamingResponse`, `media_type="text/csv; charset=utf-8"`, `Content-Disposition: attachment; filename="..."`, `Cache-Control: no-store`) with OWASP CWE-1236 formula neutralization (`helpers/data.py:sanitize_csv_cell`) and strict server-side role scoping — avoiding lingering student PII files in GCS. On the Frontend, forward `responseType` in `api.ts`'s `remakeRequest` (or consume UTF-8 `text` and trigger download via `new Blob(['\uFEFF' + csvText], { type: 'text/csv;charset=utf-8;' })`) so `401` token refreshes never corrupt downloads.
  - **TanStack Query v5 & Radix UI Contracts:** Use `placeholderData: keepPreviousData` (and `isPlaceholderData`) from `@tanstack/react-query 5.28.6` for smooth paginated/filtered transitions (v4's `keepPreviousData: true` was removed). Reuse existing Radix-backed `<Tabs>` (`@radix-ui/react-tabs 1.1.13`), `<Sheet>` (`@radix-ui/react-dialog 1.0.5`), and `<Select>` (`@radix-ui/react-select 2.0.0`, always mapping non-empty sentinel `"ALL"` instead of forbidden `<Select.Item value="">`), keeping `@radix-ui` `pnpm.overrides` intact (`tests/radix-react19-ref.test.cjs`).
  - **Top KPI Strip:** Oral Reading Fluency Avg (vs. configured target), Comprehension & Skills Avg (vs. configured target), Students Assessed (with filtered classes count), Exams Taken (distinct student-exam submissions + predominant Reading Level).
  - **3 Clean Tabs:**
    1. **Overview:** Ordered Reading Level Distribution (with semantically correct colors — Pre-readers in amber/orange/red, Beginner Reader in blue, Fluent in emerald), Skills Breakdown across Fluency + 4 Comprehension/Knowledge skills, Performance Trend over time, and actionable **Needs Attention / Intervention** list with reason badges (clicking a student opens their slide-over drawer).
    2. **Students:** Searchable, server-sorted, server-paginated Student Performance table (Student, School for Admins, Class/Grade, Exams Taken, Fluency %, Comprehension %, Latest Reading Level, Intervention flags, View Details action).
    3. **Exams & Cohorts:** Side-by-side comparison of Exams (grouped by `exam_uuid`, showing Fluency %, Comprehension %, and Students Assessed) and Cohort comparison (Schools & Classes for Admins; Classes for Teachers).
  - **Slide-Over Student Detail Drawer (replaces bottom-mounted inline panel):**
    - Displays student profile header, configured-threshold Fluency & Comprehension summaries, skill profile bars, and chronological Exam Timeline.
    - Each exam card expands to show its questions with **authoritative Backend scores** — Fluency hits/total + transcribed reading text for reading questions, and Correct/Incorrect badge + AI feedback for `MULTIPLE_CHOICE` and AI-graded questions (completely removing the contradictory client-side exact-word green/red re-matcher).
    - Includes a direct **"View Full Exam Result"** link to `/users/[user_id]/results/[exam_id]` for audio playback and the full `QuestionsVisor`.
- **Student Experience (`/reports/dashboard` for `user` role — "My Progress"):**
  - Dedicated, encouraging, student-friendly layout (not a stripped-down admin table) with lightweight **Date Range & Exam** filters.
  - **Reading Level Progression Ladder:** Visual ladder (`Pré-leitor 1 → 2 → 3 → 4 → Leitor Iniciante → Leitor Fluente`) highlighting current level and encouraging next milestone.
  - **Personal KPI Cards:** My Reading Fluency, My Comprehension & Skills, Exams Completed.
  - **My Skills Profile:** Visual breakdown across Reading Fluency, Text Comprehension, Critical Thinking, Communication & Problem Solving, and Specific Knowledge (highlighting strengths and practice areas in supportive language — never red "Intervention" alarm styling).
  - **My Progress Over Time:** Exam-by-exam growth visualization across completed exams.
  - **My Recent Exams:** Expandable exam cards with question-level feedback and direct links to `/users/[my_id]/results/[exam_id]`.
- **Localization & Design Quality:**
  - Replace hardcoded `DASHBOARD_LANG` with proper `next-intl` `3.26.5` JSON message files registered in `src/Frontend/src/libs/i18n/i18n-config.ts` across **all 3 locales** (`en-US`, `pt-BR`, `es-ES`), using standard ICU pluralization (`{count, plural, =1 {...} other {...}}`), localized Reading Level labels, skill names, intervention reason badges, Admin KPI settings labels, and parameterless Zod `FormMessage` keys in `toast.json`.
  - Replace all invalid Tailwind color classes (`slate-150`, `slate-350`, `slate-450`, `slate-455`, `slate-750`, `slate-850`, `green-55`, `blue-55`, `amber-55`, `red-550`, `blue-250`, `green-450`) with valid Tailwind CSS `3.4.3` palette shades (`50`–`950`) or AIRA theme tokens in `tailwind.config.ts`, supporting light and dark modes cleanly.

## Security & Operational Invariants

- **Strict Server-Side RBAC & Zero IDOR:** Every dashboard read/export endpoint authenticates via `Security(auth.get_token, scopes=[...])`, derives role scope strictly from live session + DB relations, compares UUIDs consistently as strings, and **fails closed** (empty results on empty teacher assignments or empty filter intersections; strict `student_uuid == session.user_id` for students).
- **Admin-Only Configuration & Sync:** KPI threshold mutations and BigQuery reconciliation sync endpoints require `scopes=["admin"]`.
- **Student Privacy Preserved:** Student dashboard responses never include peer data, class/school aggregates, or Reference Material metadata/content (`QuestionStudentBase` privacy invariant remains intact).
- **Parameterized BigQuery SQL & Safe CSV Export:** All BigQuery filter values use typed `ScalarQueryParameter` / `ArrayQueryParameter` bindings (never string interpolation); CSV exports neutralize formula-injection prefixes (`=`, `+`, `-`, `@`, tab/CR).
- **DB Pool Protection:** Keep PostgreSQL reads for KPI settings and reconciliation sync bounded within AIRA's `db-f1-micro` pool limits (`_DB_POOL_SIZE=2`, `_DB_MAX_OVERFLOW=2`); never nest `SessionFactory` lookups inside an open `UnitOfWork`.

## Scope Boundaries & Non-Goals (Out of Scope)

- **No changes to `src/Agent/`:** Keep `student_results` backward-compatible so existing ADK Agent BigQuery tools continue functioning unchanged.
- **No removal or redesign of legacy Looker embed code:** Leave `/api/v1/auth/dashboard` and `Looker.tsx` untouched in this release.
- **No Enrollment-Based Participation Rate:** Dashboard reports "Students Assessed" strictly from BigQuery results without cross-database enrollment joins or a companion roster table in BigQuery.
- **No new Cloud Scheduler Terraform resources:** Reconciliation runs via real-time writes + CLI backfill + Admin UI trigger.
- **No code or specification files yet:** This document captures confirmed intent only; technical specification and implementation follow in subsequent steps.

## Success Criteria

1. **Complete & Consistent Data Pipeline:**
   - All 8 question types (including `MULTIPLE_CHOICE` and all 4 AI-graded spoken types) write complete, accurate records to BigQuery `student_results` in real time, and PostgreSQL `MULTIPLE_CHOICE` rows store accurate `user_accuracy`/`total_accuracy`.
   - CLI backfill and Admin UI sync idempotently backfill historical PostgreSQL responses into BigQuery with zero duplicates and authoritative exam-level `user_rating`.
   - Dashboard numbers match `/users/[user_id]/results` (`ExamResult.tsx`) across all 4 skill sub-scores (using canonical prompt-word accuracy for Oral Reading Fluency and all-5-type correctness for Comprehension & Skills), and every widget on `/reports/dashboard` agrees under every filter combination with no 1,000-row truncation.
2. **Verified Role Isolation:**
   - Admins see all schools/classes/students and can drill into full exam results.
   - Teachers see strictly students in their assigned schools AND assigned classes (passing arbitrary `organizations`/`groups` query params or having empty assignments fails closed with zero leakage).
   - Students access `/reports/dashboard` and see strictly their own "My Progress" data with zero peer data or class averages.
3. **Admin-Configurable KPI Thresholds:**
   - Admins can view, edit, validate, and reset Fluency/Comprehension target & intervention thresholds and intervention Reading Levels on a dedicated Admin screen, and changes immediately drive dashboard KPI targets, status colors, and Intervention Needed alerts + reason badges.
4. **Engaging Revamped UX & 3-Locale Parity:**
   - Admin/Teacher 3-tab dashboard (Overview, Students + slide-over drawer, Exams & Cohorts + safe CSV export) and Student "My Progress" dashboard work cleanly in light/dark mode across `en-US`, `pt-BR`, and `es-ES` with zero hardcoded inline dictionaries or invalid Tailwind classes.

## Decision Log (`/grill-me` Resolutions)

| # | Design Branch | Confirmed Decision |
| --- | --- | --- |
| 1 | Primary analytical data store | Keep **BigQuery** (`student_results`) as the primary Dashboard data store (expanding schema, fixing all writers, adding `student_uuid` scoping, and backfilling from PostgreSQL). |
| 2 | BigQuery schema & deduplication | Expand existing `student_results` with backward-compatible nullable columns (`question_type`, `question_name`, `ai_is_correct`, `ai_feedback`, `user_accuracy`, `total_accuracy`, `exam_user_status`, `result_uuid`), write all 8 question types in real time, deduplicate in queries, and provide idempotent backfill + reconciliation. |
| 3 | Downstream consumers (`src/Agent/`, Looker) | Keep `student_results` 100% backward-compatible without modifying `src/Agent/` or legacy Looker embed code in this pass. |
| 4 | RBAC & isolation boundaries | Strict fail-closed: Admins see all; Teachers see ONLY data matching BOTH assigned schools AND assigned classes (0 assigned = empty dashboard); Students see strictly their own data only (zero peer data, zero class averages). |
| 5 | Assessment metric separation | Separate **Oral Reading Fluency** (`words`, `complex_words`, `phrases` — word accuracy % + Reading Level) from **Comprehension & Skills** (`multiple_choice`, `understanding_check`, `logical_situations`, `short_explanations`, `specific_knowledge` — % correct by the 4 skill areas matching `ExamResult.tsx`), never mixing them into one ratio. |
| 6 | Query & aggregation architecture | Dedicated server-side BigQuery SQL endpoints for KPIs, charts, filter options, paginated/sorted student table, exam/cohort comparisons, and on-demand student drill-down (eliminating `LIMIT 1000` truncation and cross-widget filter drift). |
| 7 | Intervention / Needs Attention criteria | Flag students meeting Fluency < intervention %, Comprehension < intervention %, OR Reading Level in configured Pre-reader levels — with clear reason badges — driven by Admin-configurable KPI thresholds (pre-populated with `< 50%` and `Pré-leitor 1–4`). |
| 8 | Admin KPI settings UX & granularity | Platform-wide configurable settings on a dedicated Admin screen under Admin navigation (Fluency target/intervention %, Comprehension target/intervention %, intervention Reading Levels; defaults: Target `>= 70%`, Intervention `< 50%`, `Pré-leitor 1–4`), applied uniformly across KPI targets, color bands, and alerts. |
| 9 | Role-tailored information architecture | Admin & Teacher: unified Filter Bar + Top KPI Strip + 3 tabs (**Overview**, **Students** + slide-over detail drawer, **Exams & Cohorts**). Student: dedicated encouraging **"My Progress"** view (Reading Level progression ladder, My Skills profile, Progress Over Time, Recent Exams). |
| 10 | Student drill-down detail | Exam-level summaries + expandable question list using authoritative Backend scores (Fluency hits/total + transcript; MC/AI Correct/Incorrect + AI feedback — removing contradictory client-side word re-matching) + direct link to `/users/[user_id]/results/[exam_id]` (authorizing Admin access). |
| 11 | Global filters & CSV export | Unified server-side filter bar tailored by role (Admin: School, Grade, Class, Exam, Reading Level, Date Range, Search; Teacher: scoped School/Grade/Class/Exam/Reading Level/Date Range/Search; Student: Date Range & Exam) + formula-safe CSV export for Admins & Teachers. |
| 12 | Backfill & reconciliation operations | Real-time BigQuery writes on all 8 question types + idempotent CLI backfill script + Admin-only **"Sync / Reconcile Analytics"** button on the Admin KPI Settings screen (no new Cloud Scheduler Terraform resources). |
| 13 | Enrollment participation metric | Show **"Students Assessed"** strictly from BigQuery results (clean, fast, zero cross-DB enrollment joins in this release). |

## Surfaced Conflicts Between Official Docs & Existing Code (Reconciled)

1. **BigQuery Streaming Buffer DML Lockout vs. Historical Reconciliation (`bigquery.py:44-50`)**
   - **Official docs (`cloud.google.com/bigquery/docs/streaming-data-into-bigquery`, `cloud.google.com/bigquery/docs/data-manipulation-language`):** Rows written via REST `tabledata.insertAll` (`insert_rows` / `insert_rows_json`) reside in the streaming buffer for ~30–90 minutes, during which DML (`UPDATE`, `DELETE`, `MERGE`, `TRUNCATE`) targeting those rows fails with `UPDATE or DELETE statement ... would affect rows in the streaming buffer, which is not supported`. Additionally, `row_ids` deduplication in `insert_rows_json` is best-effort only (streaming buffer window), and `load_table_from_json` (free batch load) performs no automatic deduplication.
   - **AIRA codebase (`src/Backend/src/api/adapters/google/bigquery.py:44-50`):** `BigQuery.save` currently calls `self.client.get_table(table_ref)` + `self.client.insert_rows(table, row)` with no `row_ids` and no query-time deduplication.
   - **Reconciliation:** Use `insert_rows_json(table_id, json_rows, row_ids=..., ignore_unknown_values=True, timeout=...)` for real-time writes (removing the extra `get_table` RPC), use **append-only** `load_table_from_json(..., LoadJobConfig(write_disposition=WRITE_APPEND, ignore_unknown_values=True))` with a nullable `synced_at` watermark for CLI/Admin backfill (never running DML against the live table), and deduplicate in **every** dashboard BigQuery query via `QUALIFY ROW_NUMBER() OVER (PARTITION BY student_uuid, exam_uuid, question_uuid ORDER BY COALESCE(synced_at, response_timestamp) DESC, response_timestamp DESC) = 1`.
2. **Terraform `google_bigquery_table` Schema Replacement Risk vs. `src/IAC/07-analytics.tf:35`**
   - **Official docs (`cloud.google.com/bigquery/docs/managing-table-schemas`, `registry.terraform.io/providers/hashicorp/google/latest/docs/resources/bigquery_table`):** BigQuery supports free, instantaneous, zero-data-loss in-place addition of appended `NULLABLE` columns (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`), whereas modifying the monolithic `schema` JSON in Terraform's `google_bigquery_table` can risk table recreation depending on diff classification.
   - **AIRA codebase (`src/IAC/07-analytics.tf:35`):** `google_bigquery_table.resultados_alunos` sets `deletion_protection = "false"`, meaning an accidental Terraform replacement plan would silently drop production `student_results` data.
   - **Reconciliation:** Append all new columns at the end of `src/IAC/bq/schema.json` with `"mode": "NULLABLE"`, run idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` in the backfill/sync routine for zero-downtime in-place evolution on live tables, and require `terraform plan` verification (`~` in-place only, never `-/+`) — recommending `deletion_protection = true` (or `lifecycle { ignore_changes = [schema] }`) before any `terraform apply`.
3. **Axios `api.ts` `401` Retry Dropping `responseType` vs. Binary Blob CSV Downloads (`src/Frontend/src/api/api.ts:30-55` & `helpers/data.py:263-326`)**
   - **Official docs (`fastapi.tiangolo.com/advanced/custom-response/#streamingresponse`, `axios-http.com/docs/req_config`):** FastAPI `StreamingResponse` streams `text/csv; charset=utf-8` with `Content-Disposition: attachment` and `Cache-Control: no-store` cleanly without writing temporary files to object storage.
   - **AIRA codebase (`src/Frontend/src/api/api.ts:30-55` vs `helpers/data.py:263-326`):** Existing exports (`users/export`, `groups/export`, `organizations/export`) write CSV files into GCS (`export/...` without lifecycle deletion) and return a signed URL; meanwhile `api.ts`'s `remakeRequest` forwards only `{ params, headers, _retry: true }` and drops `responseType` on `401` retry.
   - **Reconciliation:** Stream dashboard CSV directly via FastAPI `StreamingResponse` (using existing `helpers/data.py:sanitize_csv_cell` + `Cache-Control: no-store` + no lingering student PII in GCS) AND update `remakeRequest` in `api.ts` to preserve `responseType` (or request UTF-8 `text` and construct a BOM-prefixed `Blob` client-side) so `401` retries never corrupt CSV downloads.
4. **BigQuery `ArrayQueryParameter` & Python Truthiness Fail-Open Bug (`bigquery.py:118-129`, `users/endpoints.py:236-254`)**
   - **Official docs (`cloud.google.com/bigquery/docs/parameterized-queries`):** `ArrayQueryParameter("name", "STRING", values)` binds parameterized arrays safely into `col IN UNNEST(@name)`.
   - **AIRA codebase (`users/endpoints.py:236-254`, `bigquery.py:118-129`):** Comparing `uuid.UUID` against `str` query params produced `[]`, which `if groups:` / `if organizations:` treated as falsy and **omitted the `WHERE` predicate** (fail-open IDOR).
   - **Reconciliation:** Normalize all UUID comparisons to canonical lowercase `str`, short-circuit to empty results in the Backend whenever a non-admin Teacher has 0 assigned schools, 0 assigned classes, or an empty filter intersection (never issuing an unfiltered BigQuery query), and bind UTC date-range boundaries using `ScalarQueryParameter(..., "TIMESTAMP", dt)` with inclusive end-of-day (`< next_day 00:00:00Z`).
5. **TanStack Query v5 `keepPreviousData` & Radix UI `<Select>` Empty Value vs. Legacy Patterns (`Dashboard.tsx`)**
   - **Official docs (`tanstack.com/query/v5/docs/framework/react/guides/paginated-queries`, `radix-ui.com/primitives/docs/components/select`, `tailwindcss.com/docs/customizing-colors`):** TanStack Query v5 replaced `keepPreviousData: true` with `placeholderData: keepPreviousData` + `isPlaceholderData`; Radix `<Select.Item value="">` throws a runtime error; Tailwind CSS v3 default color scales contain only `50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950`.
   - **AIRA codebase (`Dashboard.tsx`):** Uses manual `useEffect`/`useState`, raw HTML `<select>`, inline `DASHBOARD_LANG`, and 12+ non-existent Tailwind shade names (`slate-150`, `green-55`, `red-550`, etc.).
   - **Reconciliation:** Adopt TanStack Query v5 (`placeholderData: keepPreviousData`), reuse AIRA's existing Radix UI primitives (`Tabs`, `Sheet`, `Select` with `"ALL"` sentinel mapped to `undefined`), migrate all copy to 3-locale `next-intl` JSON bundles with ICU plural syntax, and use only valid Tailwind 3 shades / `tailwind.config.ts` theme tokens.
6. **SQLAlchemy `2.0.37` `MappedAsDataclass` + PostgreSQL `JSONB` Defaults vs. `PlatformSetting` (`models/pedagogical_rubric.py:62-84`)**
   - **Official docs (`docs.sqlalchemy.org/en/20/orm/dataclasses.html`, `docs.sqlalchemy.org/en/20/dialects/postgresql.html`):** On `MappedAsDataclass`, columns with `server_default` (such as PostgreSQL `JSONB` `server_default=sa.text("'...'::jsonb")`) must set `init=False` or `default_factory` so Python instantiation stays aligned with database defaults, and columns with defaults must appear after required columns.
   - **Reconciliation:** Follow `PlatformSetting`'s singleton pattern (`id = 1`, `CheckConstraint`) with explicit `default_factory` + `server_default` and DB-level `CheckConstraint` (`0 <= intervention < target <= 100`, `jsonb_typeof(...) = 'array'`), plus Alembic `server_default` for zero-downtime migration of existing rows.

## Official Sources & Citations

- **Google Cloud BigQuery — Streaming (`insert_rows_json`), Batch Load (`load_table_from_json`), & Streaming Buffer DML Limits (`google-cloud-bigquery 3.27.0`)**
  - Docs: <https://cloud.google.com/bigquery/docs/streaming-data-into-bigquery>, <https://cloud.google.com/bigquery/docs/batch-loading-data>, <https://cloud.google.com/bigquery/docs/data-manipulation-language#limitations>, and <https://cloud.google.com/python/docs/reference/bigquery/latest/google.cloud.bigquery.client.Client>
    > `insert_rows_json` provides best-effort deduplication via `row_ids` (`insertId`) within the streaming buffer only and supports `ignore_unknown_values=True`. Rows written via `tabledata.insertAll` cannot be targeted by DML (`UPDATE`, `DELETE`, `MERGE`, `TRUNCATE`) while in the streaming buffer (~30–90 minutes). `load_table_from_json` runs free batch load jobs with `LoadJobConfig(write_disposition=WRITE_APPEND, ignore_unknown_values=True)` and performs no automatic deduplication.
  - Locally verified in Poetry venv (`google-cloud-bigquery 3.27.0`): `Client.insert_rows_json`, `Client.load_table_from_json`, `Client.update_table`, `LoadJobConfig`, `WriteDisposition.WRITE_APPEND`, `SchemaUpdateOption.ALLOW_FIELD_ADDITION`, `ArrayQueryParameter`, `ScalarQueryParameter`.
- **Google Cloud BigQuery — GoogleSQL (`QUALIFY`, `ROW_NUMBER`, `SAFE_DIVIDE`, `UNNEST`), Parameterized Queries, & Schema Evolution**
  - Docs: <https://cloud.google.com/bigquery/docs/reference/standard-sql/query-syntax#qualify_clause>, <https://cloud.google.com/bigquery/docs/reference/standard-sql/mathematical_functions#safe_divide>, <https://cloud.google.com/bigquery/docs/parameterized-queries>, and <https://cloud.google.com/bigquery/docs/managing-table-schemas#add_columns>
    > `QUALIFY` filters window function results (such as `ROW_NUMBER() OVER (...) = 1`) directly after `WHERE`/`GROUP BY`/`HAVING`. `SAFE_DIVIDE(x, y)` returns `NULL` on division by zero instead of failing the query. `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` adds appended `NULLABLE` columns instantaneously with zero data rewrite; `REQUIRED` columns cannot be added to populated tables.
- **Terraform Google Provider (`hashicorp/google 7.33.0`) — `google_bigquery_table` Schema Lifecycle**
  - Docs: <https://registry.terraform.io/providers/hashicorp/google/latest/docs/resources/bigquery_table> and <https://developer.hashicorp.com/terraform/language/meta-arguments/lifecycle#ignore_changes>
    > Updating `schema` on `google_bigquery_table` requires careful plan verification because destructive diffs can replace the table when `deletion_protection = false`; `lifecycle { ignore_changes = [schema] }` or verified in-place `ALTER TABLE` + `deletion_protection = true` protects production tables.
- **FastAPI (`0.115.6`) & Pydantic v1 (`1.10.19`) — `StreamingResponse`, `@root_validator`, & `Extra.forbid`**
  - Docs: <https://fastapi.tiangolo.com/advanced/custom-response/#streamingresponse>, <https://docs.pydantic.dev/1.10/usage/validators/#root-validators>, and <https://docs.pydantic.dev/1.10/usage/model_config/#options>
    > `StreamingResponse` streams CSV responses with `media_type="text/csv"` and custom `Content-Disposition` / `Cache-Control` headers. In Pydantic v1.10, `class Config: extra = Extra.forbid` rejects unknown input fields before `@root_validator(pre=False)` executes cross-field checks.
  - Locally verified in Poetry venv: `fastapi 0.115.6`, `pydantic 1.10.19` (`Extra.forbid`, `root_validator`).
- **SQLAlchemy (`2.0.37`) & Alembic (`1.14.0`) — `MappedAsDataclass`, PostgreSQL `JSONB`, `CheckConstraint`, & `server_default`**
  - Docs: <https://docs.sqlalchemy.org/en/20/orm/dataclasses.html> and <https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#sqlalchemy.dialects.postgresql.JSONB>
    > Columns using `server_default` on `MappedAsDataclass` require `init=False` or `default_factory`; PostgreSQL `JSONB` defaults cast literals via `sa.text("'...'::jsonb")` and support `jsonb_typeof(...)` inside `CheckConstraint`.
  - Locally verified in Poetry venv: `sqlalchemy 2.0.37`, `alembic 1.14.0`.
- **TanStack Query v5 (`@tanstack/react-query 5.28.6`) — Paginated / Filtered Queries**
  - Docs: <https://tanstack.com/query/v5/docs/framework/react/guides/paginated-queries> and <https://tanstack.com/query/v5/docs/framework/react/guides/migrating-to-v5>
    > TanStack Query v5 removed `keepPreviousData: true` in favor of `placeholderData: keepPreviousData` and renamed `isPreviousData` to `isPlaceholderData`.
  - Locally verified in `node_modules`: `keepPreviousData` exported as `function` in `@tanstack/react-query 5.28.6`.
- **Radix UI (`@radix-ui/react-tabs 1.1.13`, `@radix-ui/react-dialog 1.0.5`, `@radix-ui/react-select 2.0.0`)**
  - Docs: <https://www.radix-ui.com/primitives/docs/components/tabs>, <https://www.radix-ui.com/primitives/docs/components/dialog>, and <https://www.radix-ui.com/primitives/docs/components/select>
    > `Select.Item` must not use `value=""` (reserved for clearing selection / showing placeholder); use a non-empty sentinel token mapped cleanly on change. `Dialog` enforces modal focus trapping and `Tabs` implements roving `tabindex` keyboard navigation.
- **`next-intl` (`3.26.5`) — ICU Pluralization & Message Formatting**
  - Docs: <https://next-intl.dev/docs/usage/messages#plurals>
    > `next-intl` v3 formats pluralized and dynamic messages natively via ICU MessageFormat (`{count, plural, =0 {...} =1 {...} other {# ...}}`) using raw numeric inputs formatted through `Intl.NumberFormat`.
- **Tailwind CSS (`3.4.3`) — Default Color Palette Scale**
  - Docs: <https://v3.tailwindcss.com/docs/customizing-colors>
    > Default Tailwind CSS v3 color palettes define 11 shades (`50`, `100`, `200`, `300`, `400`, `500`, `600`, `700`, `800`, `900`, `950`); intermediate numbers like `55`, `150`, `350`, `450`, `550`, `750`, or `850` are not generated unless explicitly defined in `tailwind.config.ts`.

## Unverified Items (`UNVERIFIED`)

- **`UNVERIFIED` — Exact `hashicorp/google 7.33.0` diff behavior for `google_bigquery_table.schema` on appended `NULLABLE` columns:** While BigQuery natively supports adding `NULLABLE` columns in-place and older Terraform Google provider versions forced recreation on `schema` edits, exact `CustomizeDiff` behavior in locked provider `7.33.0` on AIRA's existing `student_results` state was not executed live (no `terraform plan` run against live state in this step). Must be verified via `terraform plan` (confirming `~` in-place update, never `-/+` replacement) before any `terraform apply`, and `deletion_protection` should be evaluated before applying.
- **`UNVERIFIED` — Exact BigQuery streaming-buffer flush window in `southamerica-east1`:** Official docs cite ~30 minutes (up to 90 minutes for certain operations) depending on workload; mitigated architecturally by avoiding DML entirely and using append-only `load_table_from_json` + `synced_at` + `QUALIFY ROW_NUMBER()`.
- **`UNVERIFIED` — `fastapi-injector 0.6.2` official external documentation:** No official external documentation site was fetched; DI usage (`fastapi_injector.Injected(...)` + `dependencies.py`) is verified against installed `0.6.2` and existing AIRA routers.
- **`UNVERIFIED` — Exact deep-link anchor fragments on external documentation sites:** Grounded web search returns summaries with redirect URLs rather than scraping raw HTML anchors on every page; canonical official documentation URLs are cited above, and installed library exports/signatures (`google-cloud-bigquery 3.27.0`, `pydantic 1.10.19`, `fastapi 0.115.6`, `sqlalchemy 2.0.37`, `@tanstack/react-query 5.28.6`) were verified directly in the local workspace.
