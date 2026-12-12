# Restrict Exam Grade Selection to Grades with Associated Classes — Implementation Walkthrough

This walkthrough documents the incremental, Test-Driven Development (TDD) implementation of [`docs/specs/spec-exam-available-grades-from-classes.md`](../specs/spec-exam-available-grades-from-classes.md) (sourced from [`docs/intents/intent-exam-available-grades-from-classes.md`](../intents/intent-exam-available-grades-from-classes.md)) on branch `loading-grades-with-associated-class`.

---

## 1. Architecture Summary

| Surface | Implemented Behavior |
|---|---|
| **Backend Read API** | Added admin-only (`Security(auth.get_token, scopes=["admin"])`) `GET /api/v1/exams/available-grades` declared before dynamic `/{exam_id}`, backed by `ports.ListAvailableExamGrades` + SQLAlchemy 2.0 `SELECT DISTINCT series.name FROM series JOIN groups ON groups.series_id = series.id`. Filters to canonical `models.Grades` values, excludes non-canonical custom `Series.name` rows, includes classes with `0` enrolled students, and returns results in canonical pedagogical order (`1º Ano` → `9º Ano`, `1ª Série` → `3ª Série`). |
| **Backend Write Enforcement & Memory Adapter** | Added `errors.GradeWithoutGroups` (`422`, `code: "grade_without_groups"`), `ports.GroupRepository.has_groups_for_grade`, SQLAlchemy `SELECT EXISTS (...)` implementation, and `adapters/memory/group.py` concrete implementation. `POST /api/v1/exams` and `PATCH /api/v1/exams/{exam_id}` (when `body.grade is not None and body.grade != exam.grade`) validate class existence on the active `UnitOfWork` session strictly before Cloud STT client initialization or phrase-set creation/deletion. `PATCH` uses `body.dict(exclude_unset=True, exclude_none=True)` and guards `if body.questions is not None:` so unchanged or omitted legacy grades save cleanly (`200`). |
| **Frontend Service & Exam Forms** | Added `ENDPOINT_EXAMS_AVAILABLE_GRADES` and `getAvailableExamGrades()` (explicitly guarding against `api.ts`'s `404 → undefined` interceptor); updated `createExam` and `updateExamById` to propagate real `AxiosError` objects and suppress duplicate generic toasts on `grade_without_groups`. `FormCreateExam` and `FormEditExam` query `['exam-available-grades']` (`refetchOnMount: 'always'`, `retry: 1`, `enabled: !preview && isEditable` on Edit), gate active options on `isSuccess && !isError && !isFetching`, fail closed on loading/empty/error states (with Retry), preserve legacy `exam.grade` in Edit/Preview with a subtle warning when editable, and reset/revert stale `grade` via `form.setValue` on `grade_without_groups` rejections. |
| **Cache Invalidation & 3-Locale i18n** | All 4 group mutation forms (`FormCreateGroup`, `FormEditGroup`, `FormDeleteGroup`, `FormImportGroup`) invalidate `['exam-available-grades']` alongside `[CATEGORY_GROUPS]`. All new UI notices, placeholders, Retry label, and parameterless submit error toast are localized across `en-US`, `pt-BR`, and `es-ES`. |

---

## 2. Incremental TDD Slices (`loading-grades-with-associated-class`)

Each slice followed **RED → GREEN → VERIFY → COMMIT** with isolated atomic commits:

### Docs Baseline (`9b3f45a`)
- **Files:** `AGENTS.md`, `docs/intents/intent-exam-available-grades-from-classes.md`, `docs/specs/spec-exam-available-grades-from-classes.md`
- **Summary:** Updated repository conventions in `AGENTS.md`, captured interview definitions + official doc citations in the intent file, and reconciled 10 fresh-context adversarial (`doubt-driven-development`) findings in the specification before writing production code.

### Slice 1 — Characterization Tests Pinning Exam CRUD Baseline (`1df8051`)
- **Files:** `src/Backend/tests/integration/test_exam_available_grades.py`
- **Changes:** Pinned existing behavior of `POST /api/v1/exams` (`start_date_error`, creation with STT phrase set, admin-only `403`/`401` auth), `GET /api/v1/exams/{exam_id}`, and `PATCH /api/v1/exams/{exam_id}` (future update + `cant_edit_after_start_date` `400`).
- **Verification:** `2 passed`; `ruff check` and strict `mypy` `0` errors.

### Slice 2 — Backend `GET /api/v1/exams/available-grades` (`d0a1c79`)
- **Files:** `src/Backend/src/api/ports/{exam,__init__}.py`, `src/Backend/src/api/adapters/sqlalchemy/exam.py`, `src/Backend/src/api/dependencies.py`, `src/Backend/src/api/routers/exams/{schemas,endpoints}.py`, `src/Backend/tests/integration/test_exam_available_grades.py`
- **TDD Cycle:**
  - **Red:** Added tests asserting `403`/`401` auth, `{"items": []}` with orphan `Series`, deduplication, 0-student class inclusion, non-canonical `Series.name` exclusion, and pedagogical ordering (`1º Ano` → `2º Ano` → `1ª Série` → `3ª Série`). Confirmed `2 failed` (`422` from `/{exam_id}` capturing `"available-grades"`).
  - **Green:** Implemented `ListAvailableExamGrades` port/adapter/DI binding, `AvailableExamGrades` schema, and static `/available-grades` route above `/{exam_id}`.
- **Verification:** `5 passed`; `ruff check` and strict `mypy` `0` errors on clean files.

### Slice 3 — Backend Write-Path Validation & Memory Adapter (`5b5a349`)
- **Files:** `src/Backend/src/api/errors.py`, `src/Backend/src/api/ports/group.py`, `src/Backend/src/api/adapters/{sqlalchemy,memory}/group.py`, `src/Backend/src/api/routers/exams/endpoints.py`, `src/Backend/tests/integration/test_exam_available_grades.py`
- **TDD Cycle:**
  - **Red:** Added tests asserting `422 grade_without_groups` on `POST` and grade-changing `PATCH` before any `get_speech_to_text` invocation, `200` on switching to an active grade, `200` on preserving an unchanged or omitted (`None`) legacy grade (with omitted `questions`), and concrete `memory.GroupRepository` / `memory.UnitOfWorkBuilder`. Confirmed `4 failed`.
  - **Green:** Added `errors.GradeWithoutGroups`, `has_groups_for_grade` on `ports.GroupRepository` + SQLAlchemy + Memory adapters, moved `get_speech_to_text` after validation inside `update_exam`, switched `PATCH` to `body.dict(exclude_unset=True, exclude_none=True)` with `if body.questions is not None:`, and enforced `has_groups_for_grade` inside the active `UnitOfWork` session.
- **Verification:** `9 passed`; `ruff check` `All checks passed!`, strict `mypy` `0` new errors.

### Slice 4 — Frontend Dynamic Exam Grades, Fail-Closed UX, Cache Invalidation & 3-Locale i18n (`34ef86c`)
- **Files:** `src/Frontend/src/constants/endpoints.ts`, `src/Frontend/src/services/exam.ts`, `src/Frontend/src/forms/exam/{FormCreateExam,FormEditExam}.tsx`, `src/Frontend/src/forms/group/{FormCreateGroup,FormEditGroup,FormDeleteGroup,FormImportGroup}.tsx`, `src/Frontend/src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{form,toast}.json`, `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`
- **TDD Cycle:**
  - **Red:** Extended `tests/pedagogical-rubrics-i18n.test.cjs` asserting `ENDPOINT_EXAMS_AVAILABLE_GRADES`, `getAvailableExamGrades` + error propagation in `services/exam.ts`, `['exam-available-grades']` usage and `setValue` reconciliation in `FormCreateExam`/`FormEditExam`, `enabled: !preview && isEditable` in Edit, invalidation in all 4 group forms, and 3-locale i18n parity. Confirmed `1 failed`.
  - **Green:** Implemented service, exam forms with fail-closed loading/empty/error + Retry UI and legacy-grade preservation, group cache invalidations, and localized copy across `en-US`, `pt-BR`, and `es-ES`.
- **Verification:** `pnpm test` (`10/10`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

---

## 3. Security & Reliability Verification Checklist

- **Admin-Only RBAC:** `GET /api/v1/exams/available-grades`, `POST /api/v1/exams`, and `PATCH /api/v1/exams/{exam_id}` enforce `Security(auth.get_token, scopes=["admin"])`, verified with real non-admin bearer tokens (`401`) and unauthenticated requests (`403`). `FormEditExam` gates the query with `enabled: !preview && isEditable` so read-only preview never hits the admin endpoint.
- **Fail-Closed UX & API:** `getAvailableExamGrades()` rejects empty/`undefined` responses (covering `api.ts`'s `404 → undefined` interceptor); Exam forms never fall back to static `ENUM_GRADE_OPTIONS` or leak stale cached grades during `isError`/`isFetching`.
- **DB Pool & External Side-Effect Safety:** `POST`/`PATCH` run `uow.group_repository.has_groups_for_grade(...)` inside the already-open `UnitOfWork` session (0 extra pool checkouts against the 4-connection Cloud SQL limit) and strictly before `dependencies.get_speech_to_text(...)` or Cloud STT phrase-set operations.
- **Untouched Boundaries:** `/api/v1/processor/generate_*`, `/admin/pedagogical-rubrics`, `/admin/series`, `/admin/shifts`, DB schema / Alembic single-head revision `e4a7c2b91f30`, `ENUM_GRADE` / `ENUM_GRADE_OPTIONS` (`'3º Ano'`), `api.ts` 401/404 behavior, `@radix-ui` `pnpm.overrides`, `src/Agent/`, and `src/IAC/` remain untouched.

---

## 4. Final Verification Results

- **Backend Full Test Suite (`cd src/Backend && poetry run pytest -q`):** **`481 passed`** (`0` failures, `101.52s`), including all 9 tests in `tests/integration/test_exam_available_grades.py` running cleanly inside the session-scoped database suite.
- **Backend Lint & Strict Type-Check:** `ruff check` `All checks passed!` across all new/clean files; strict `mypy` `0` errors on all new/modified code.
- **Frontend Tests (`cd src/Frontend && pnpm test`):** **`10 passed`** (`0` failures).
- **Frontend Lint (`pnpm lint`):** **`0` errors** (only 2 pre-existing `react-hooks/exhaustive-deps` warnings in untouched `Menu.tsx` / `MicrophoneTester.tsx`).
- **Frontend Type-Check (`pnpm exec tsc --noEmit`):** **`0` errors**.
- **Frontend Production Build (`pnpm build`):** **`exit 0`**, all App Router pages compiled cleanly.

---

## 5. Post-Implementation Code Review & Security Hardening

A dual five-axis code review (`code-review-and-quality`) and STRIDE/OWASP audit (`security-and-hardening`) over `main..HEAD` identified input-limit, date-validation, cache-behavior, and error-path hardening gaps resolved in a focused **+79 net production lines** (`125 insertions(+), 46 deletions(-)`) follow-up commit:

- **Backend hardening (`adapters/sqlalchemy/exam.py`, `helpers/util.py`, `routers/exams/{schemas,endpoints}.py`, `tests/integration/test_exam_available_grades.py`):**
  - Pushed the 12-value canonical `models.Grades` filter into SQL (`Series.name.in_(...)`) in `ListAvailableExamGrades` and added `Cache-Control: no-store` on `GET /api/v1/exams/available-grades`.
  - Added UTC-normalized `start_date <= end_date` enforcement on `PATCH /api/v1/exams/{exam_id}` strictly before Cloud STT client/phrase-set calls, and converted `ExamCreate.validate_dates` from fragile `pre=True` string comparison to `pre=False` UTC-normalized `datetime` validation (preventing timezone bypasses and `500` `KeyError` on missing dates).
  - Enforced Pydantic v1 input bounds matching DB column limits (`name` `1–50`, `questions` `<= 50`, `data`/`formatted_data` `<= 20000`, `order` `0–32767`, `answers` `<= 20`), replaced dynamic `setattr` with explicit field updates on `PATCH`, hoisted `get_speech_to_text` outside the `POST` question loop, gated empty-to-empty `PATCH` STT init, logged `type(e).__name__` instead of raw GCP exception strings, and fixed `util.words_recursion` `RecursionError` DoS on delimiter-free `>=100`-char segments.
- **Frontend hardening (`services/exam.ts`, `forms/exam/{FormCreateExam,FormEditExam}.tsx`, `tests/pedagogical-rubrics-i18n.test.cjs`):**
  - Enforced canonical `ENUM_GRADE` allowlist + deduplication in `getAvailableExamGrades()` (preventing `""` Radix Select runtime crashes or untrusted strings reaching AI generators), guarded `if (!response?.data)` before emitting success toasts in `createExam`/`updateExamById` (closing the `api.ts` `404 → undefined` false-success-toast bug), URL-encoded `id` in `updateExamById`, and extracted shared `isGradeWithoutGroupsError(error)`.
  - Added `refetchOnWindowFocus: false` on both `['exam-available-grades']` queries, stale-selection cleanup `useEffect` + `isGradeSelectionBlocked` submit guard in `FormCreateExam`, `isGradesError && watchedGrade !== currentExamGrade` submit guard in `FormEditExam`, cleared `gradeChangedWarning` on `422` rollback, and moved `invalidateQueries({ queryKey: ['exams'] })` inside `try`.
- **Tracked Follow-Up (Deferred Outside ~100-Line Budget):** Pre-existing `POST`/`PATCH /api/v1/exams` handlers still hold an open `UnitOfWork` across external Cloud STT v1 phrase-set RPCs (and delete old phrase sets before `uow.commit()` on `PATCH`); refactoring the STT transaction boundary with compensating cleanup can be tackled in a dedicated follow-up.
- **Verification:** Backend `24 passed` (`test_exam_available_grades.py` + `test_pedagogical_rubrics_and_calibration.py`), `ruff` & strict `mypy` `0` errors; Frontend `pnpm test` (`10/10`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).
