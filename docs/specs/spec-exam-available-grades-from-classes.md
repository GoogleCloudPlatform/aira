# Spec: Restrict Exam Grade Selection to Grades with Associated Classes

**Status:** Draft (Doubt-Verified & Reconciled — Pending Human Approval)  
**Date:** 2026-12-12  
**Source Intent:** [`docs/intents/intent-exam-available-grades-from-classes.md`](../intents/intent-exam-available-grades-from-classes.md)  
**Scope Check (Phase 0):** Single cohesive capability change inside the existing AIRA system (Backend available-grades query + exam write validation + Frontend exam form selector & group cache invalidation). All pieces share one canonical grade-availability contract; no separate multi-module capability map is required.

---

## Assumptions Surfaced

1. **Class existence (not student enrollment) defines grade eligibility:** A grade becomes available for exam authoring as soon as at least one `Group` row references a `Series` row whose `Series.name` matches a canonical `models.Grades` enum value (`1º Ano`–`9º Ano`, `1ª Série`–`3ª Série`), even if the class has `0` enrolled students.
2. **Exams remain platform-global and `admin`-only:** Neither `Exam` nor `GET /api/v1/exams/available-grades` is scoped by `organization_id`.
3. **No database schema changes or Alembic migrations are needed:** `groups.series_id` (`models/groups.py:65-69`) is already indexed (`index=True`), `series.name` (`models/series.py:14`) already has a `UNIQUE` index, and `exams.grade` remains PostgreSQL `ENUM(Grades)`.
4. **Legacy-grade preservation in Edit/Preview is intentional:** Existing exams whose grade later loses all associated classes can still be opened, previewed, and saved with edits as long as `grade` is not changed to another classless grade.
5. **Group batch imports commit synchronously on the Backend:** `PUT /api/v1/groups/batch` (`groups/endpoints.py:226-286`) downloads the CSV, upserts `Group` rows, executes `await uow.commit()`, and returns `201` synchronously, so invalidating `['exam-available-grades']` in `FormImportGroup` immediately reflects imported classes.

---

## 1. Objective

Prevent administrators from authoring or scheduling exams for grades that have no classes (`Group`) registered in AIRA:

1. **Backend Read Query (`GET /api/v1/exams/available-grades`):** Expose an admin-only endpoint returning distinct canonical `models.Grades` values that have at least one associated `Group`, ordered in canonical pedagogical order (`1º Ano` → `9º Ano`, `1ª Série` → `3ª Série`), excluding non-canonical `Series.name` rows.
2. **Backend Write Enforcement (`POST /api/v1/exams`, `PATCH /api/v1/exams/{exam_id}`):** Reject creating an exam—or changing an existing exam's `grade`—to a grade with no associated classes (`422` `GradeWithoutGroups`), strictly before any Cloud Speech-to-Text client initialization or phrase-set creation/deletion side effects occur, while still permitting `PATCH` edits that leave an existing legacy grade unchanged (or omit `grade`).
3. **Frontend Exam Forms (`FormCreateExam`, `FormEditExam`):** Replace the static 12-item `ENUM_GRADE_OPTIONS` dropdown with live results from `GET /api/v1/exams/available-grades`, fail closed on loading, empty (`0` grades), and fetch error states (with Retry), preserve an existing exam's grade in Edit/Preview with a subtle warning when editable and lacking active classes, reconcile stale `field.value` on `grade_without_groups` submit rejections, and invalidate cache cleanly on Group mutations.

---

## 2. Tech Stack (Locked Versions in Scope)

- **Backend (`src/Backend/`):** Python `>=3.11,<3.14`, Poetry, `fastapi 0.115.6`, `fastapi-injector 0.6.2`, `injector 0.20.1`, **Pydantic v1** `1.10.19` (`^1.10.9`), `sqlalchemy 2.0.37` (async), `pytest 8.3.4`, `pytest-asyncio 0.23.8` (`asyncio_mode = "strict"`), `ruff`, `mypy` (`strict = true`). **Zero new packages.**
- **Frontend (`src/Frontend/`):** `next 15.5.29`, `react 18.2.0` (Next bundles React 19 internally), TypeScript `^5`, Tailwind `^3.4.3`, `next-intl 3.26.5` (`en-US`, `pt-BR`, `es-ES`), `react-hook-form 7.51.0`, `zod 3.22.4`, `@tanstack/react-query 5.28.6`, `@radix-ui/react-select 2.0.0`, `axios 1.6.7`, `react-toastify 10.0.4`, `pnpm 9.0.2`. **Zero new packages.**

---

## 3. Commands

Run all commands inside the target subsystem directory (no root task runner exists):

- **Backend (`cd src/Backend`):**
  - Targeted tests: `poetry run pytest tests/integration/test_exam_available_grades.py -vvv`
  - Full test suite: `poetry run pytest -q`
  - Lint & strict type-check (**touched files only**):
    `poetry run ruff check <touched_files> && MYPYPATH=src poetry run mypy --config-file=mypy.ini --follow-imports=silent <touched_files>`
- **Frontend (`cd src/Frontend`):**
  - Unit/contract tests: `pnpm test`
  - Lint: `pnpm lint`
  - Type-check: `pnpm exec tsc --noEmit`
  - Production build: `pnpm build`
  - Combined validation: `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`

---

## 4. Where It Hooks In & Affected Project Structure

### Backend Hook-In Points (`src/Backend/`)

| File | Change |
|---|---|
| `src/api/errors.py` | Add `GradeWithoutGroups(BaseError)` (`status_code=422`, `code="grade_without_groups"`, `message="There are no classes associated with the selected grade."`). |
| `src/api/ports/exam.py` | Add `ListAvailableExamGrades(abc.ABC)` query port returning `list[models.Grades]`. |
| `src/api/ports/group.py` | Add `has_groups_for_grade(self, grade: models.Grades) -> bool` abstract method to `GroupRepository` (reuses the active `UnitOfWork` session on `POST`/`PATCH`). |
| `src/api/ports/__init__.py` | Export `ListAvailableExamGrades` in imports and `__all__`. |
| `src/api/adapters/sqlalchemy/exam.py` | Implement `ListAvailableExamGrades` backed by `SessionFactory`: query `sa.select(models.Series.name).join(models.Group, models.Group.series_id == models.Series.id).distinct()`, intersect with canonical `models.Grades`, and sort in `models.Grades` enum declaration order (`1º Ano` → `3ª Série`). |
| `src/api/adapters/sqlalchemy/group.py` | Implement `GroupRepository.has_groups_for_grade(self, grade: models.Grades) -> bool` using `sa.select(sa.exists(sa.select(1).select_from(models.Group).join(models.Series, models.Group.series_id == models.Series.id).where(models.Series.name == grade.value)))` (`scalar_one()`). |
| `src/api/adapters/memory/group.py` | Implement `GroupRepository.has_groups_for_grade(self, grade: models.Grades) -> bool` (`return any(item.grade == grade.value for item in self._items)`) so `memory.GroupRepository` and `memory.UnitOfWorkBuilder` remain concrete and instantiable. |
| `src/api/dependencies.py` | Bind `provide_list_available_exam_grades(self, session_factory: SessionFactory) -> ports.ListAvailableExamGrades` in `SQLAlchemyModule`. |
| `src/api/routers/exams/schemas.py` | Add Pydantic v1 schema `AvailableExamGrades(pydantic.BaseModel)` with `items: list[models.Grades]`. |
| `src/api/routers/exams/endpoints.py` | 1. Declare `@router.get("/available-grades", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])], response_model=schemas.AvailableExamGrades)` **before** `@router.get("/{exam_id}", ...)`.<br>2. In `create` (`POST ""`): inside `uow_builder()` **before** the `for question in body.questions:` STT client/phrase-set loop, check `if not await uow.group_repository.has_groups_for_grade(body.grade): raise errors.GradeWithoutGroups()`.<br>3. In `update_exam` (`PATCH "/{exam_id}"`):<br>&nbsp;&nbsp;a. **Move `speech = dependencies.get_speech_to_text("v1", settings, storage)` out of `L359`** so it is only instantiated **after** `exam_repository.get`, `CantEditExam`, and `has_groups_for_grade` succeed (and only when `body.questions is not None`).<br>&nbsp;&nbsp;b. Check `if body.grade is not None and body.grade != exam.grade:` and `if not await uow.group_repository.has_groups_for_grade(body.grade): raise errors.GradeWithoutGroups()` before any phrase-set deletion/rebuilding.<br>&nbsp;&nbsp;c. Use `body_data = body.dict(exclude_unset=True, exclude_none=True)` and `body_data.pop("questions", None)` (and guard `if body.questions is not None:` around question replacement) so omitting `grade` or `questions` on `PATCH` never overwrites `exam.grade` with `None` (`NotNullViolationError` HTTP 500) or crashes on `for question in None`. |
| `tests/integration/test_exam_available_grades.py` | New integration test suite covering read endpoint, auth, pedagogical ordering, non-canonical `Series.name` exclusion, `POST`/`PATCH` enforcement, omitted `grade` on `PATCH`, and zero STT client/phrase-set side effects on `422` (with explicit `groups` table cleanup for session-scoped DB isolation). |

### Frontend Hook-In Points (`src/Frontend/`)

| File | Change |
|---|---|
| `src/constants/endpoints.ts` | Add `export const ENDPOINT_EXAMS_AVAILABLE_GRADES = 'exams/available-grades';`. |
| `src/services/exam.ts` | 1. Add `getAvailableExamGrades(): Promise<string[]>` using `async`/`await` against `ENDPOINT_EXAMS_AVAILABLE_GRADES`; explicitly guard `if (!response || !Array.isArray(response.data?.items)) throw new Error('Invalid available grades response')` so `api.ts`'s `404 → undefined` interceptor fails closed (`isError`) instead of returning `[]` or throwing a vague `TypeError`.<br>2. Update `createExam` and `updateExamById` to reject the real `error` (not `reject(null)`) and suppress the generic `AlertInstance.alert(ALERT_ERROR, 'error_api')` toast when `axios.isAxiosError(error) && error.response?.data?.code === 'grade_without_groups'`. |
| `src/forms/exam/FormCreateExam.tsx` | 1. Query `['exam-available-grades']` via `useQuery({ queryKey: ['exam-available-grades'], queryFn: getAvailableExamGrades, refetchOnMount: 'always', retry: 1 })`.<br>2. Derive `isLoadingGrades = isPending || isFetching` and `activeGrades = isSuccess && !isError && !isFetching ? data : []` so stale cached grades are **never** shown during a mount refetch or failed retry.<br>3. Fail closed on `isLoadingGrades`, `isGradesError` (inline localized error notice + Retry button disabled while `isFetching`, calling `refetch()`), and `activeGrades.length === 0` (inline localized empty-state notice guiding admin to create a class first). Disable `<Select>` and Submit button in all three states.<br>4. In `onSubmit` `catch`: if `axios.isAxiosError(error) && error.response?.data?.code === 'grade_without_groups'`, show `toast.error(t('toast.errors.form.grade_without_groups'))`, reset stale `grade` via `form.setValue('grade', '', { shouldValidate: true })` (preventing blank Radix trigger / blind resubmission), and call `queryClient.invalidateQueries({ queryKey: ['exam-available-grades'] })`. |
| `src/forms/exam/FormEditExam.tsx` | 1. Query `['exam-available-grades']` independently from the exam `SkeletonSheet` gate with `enabled: !preview && isEditable`, `refetchOnMount: 'always'`, `retry: 1`.<br>2. Derive `isLoadingGrades = !preview && isEditable && (isPending || isFetching)` and `activeGrades = isSuccess && !isError && !isFetching ? data : []` (dropping stale cached options during refetch/error).<br>3. Merge `exam.grade` (`data.grade`) into the rendered `<SelectItem>` options whenever `data.grade` is non-empty and absent from `activeGrades` so Radix `<Select>` never renders blank in loading, preview, `!isEditable`, error, or legacy-grade states.<br>4. Grade `<Select>` disabled condition: `disabled={!isEditable || field.disabled || preview || isLoadingGrades || isGradesError}`. Submit button disabled condition: `disabled={loading || preview || !isEditable}` (so even if `/available-grades` fails transiently, the admin can still save edits that keep the exam's unchanged `data.grade`).<br>5. Show `legacy_grade_no_classes_warning` only when `!preview && isEditable && isSuccess && !isFetching && data.grade && !activeGrades.includes(data.grade)`.<br>6. On `!preview && isEditable && isGradesError`, render inline error notice + Retry button (`disabled={isFetching}`, calling `refetch()`).<br>7. In `onSubmit` `catch`: if `grade_without_groups`, show specific localized toast, revert stale `grade` to `form.setValue('grade', data.grade || '', { shouldValidate: true })` so Radix `<Select>` stays valid and non-blank, and invalidate `['exam-available-grades']`. |
| `src/forms/group/{FormCreateGroup,FormEditGroup,FormDeleteGroup,FormImportGroup}.tsx` | Also call `queryClient.invalidateQueries({ queryKey: ['exam-available-grades'] })` alongside existing `[CATEGORY_GROUPS]` invalidation. |
| `src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{form,toast}.json` | Add all new UI/toast keys across all 3 locales with 100% parity (see Section 5 for exact key list). |
| `tests/pedagogical-rubrics-i18n.test.cjs` | Extend tests to assert `ENDPOINT_EXAMS_AVAILABLE_GRADES`, `getAvailableExamGrades` + error preservation in `services/exam.ts`, `['exam-available-grades']` usage in `FormCreateExam`/`FormEditExam` (no static `ENUM_GRADE_OPTIONS` fallback, `enabled: !preview && isEditable` in Edit), `['exam-available-grades']` invalidation in all 4 group forms, and 3-locale parity for all new i18n keys. |

---

## 5. Configuration, Limits, & Error Responses

### Configuration
- **Environment variables:** None added or changed.
- **Feature flags:** None required.
- **TanStack Query v5 query configuration:**
  - `queryKey`: `['exam-available-grades']` — deliberately a **distinct root key** (not nested under `['exams']`) so `Exams.tsx:53` search/page-size invalidations (`queryKey: [CATEGORY_EXAMS]`) and post-`try/catch` `invalidateQueries({ queryKey: ['exams'] })` never trigger spurious or duplicate refetches.
  - `refetchOnMount: 'always'` — ensures fresh data whenever the Create/Edit sheet mounts (including after `/admin/groups`, `/admin/series`, or `/admin/shifts` changes).
  - `retry: 1` — fast fail-closed transition into the inline error + Retry UI instead of the ~7s default 3-retry backoff.
  - `enabled: !preview && isEditable` in `FormEditExam` — avoids calling an `admin`-only endpoint in read-only preview mode or past the 30-minute edit cutoff.
- **New i18n keys (all 3 locales: `en-US`, `pt-BR`, `es-ES`):**
  - `form.json` under `form.exam`:
    - `grades_loading` (e.g., `"Loading available grades..."`)
    - `no_available_grades` (e.g., `"No grades have registered classes yet. Create a class before creating an assessment."`)
    - `grades_load_error` (e.g., `"Could not load available grades. Please try again."`)
    - `retry_load_grades` (e.g., `"Retry"`)
    - `legacy_grade_no_classes_warning` (e.g., `"This assessment's current grade currently has no associated classes. You can keep it unchanged or select an active grade."`)
  - `toast.json` under `toast.errors.form` (parameterless — no `{...}` placeholders):
    - `grade_without_groups` (e.g., `"The selected grade has no associated classes. Create a class for this grade before saving."`)

### Limits & Resource Bounds
- **Maximum items returned by `GET /api/v1/exams/available-grades`:** At most **12** strings (bounded strictly by `len(models.Grades)`). No pagination needed.
- **Database connection pool (`db-f1-micro`, 25 max connections; `_DB_POOL_SIZE=2`, `_DB_MAX_OVERFLOW=2`):**
  - `GET /api/v1/exams/available-grades` uses 1 short `SessionFactory` read query.
  - `POST /api/v1/exams` and `PATCH /api/v1/exams/{exam_id}` run `uow.group_repository.has_groups_for_grade(...)` on the **same already-open `UnitOfWork` session** (0 extra pool checkouts; never nest a `SessionFactory` port inside `uow_builder()`).
- **External API side effects (Cloud STT v1 client & phrase sets):**
  - `has_groups_for_grade` MUST execute **before** `dependencies.get_speech_to_text(...)`, `crud.build_question_phrase(...)`, and `speech.delete_phrase_set(...)` on both `POST` and `PATCH`, guaranteeing zero GCP gRPC client construction, zero `DefaultCredentialsError`, and zero orphaned/deleted phrase sets when validation rejects with `422`.
- **Existing form limits preserved:** `WORDS` ≤ 60 words, `COMPLEX_WORDS` ≤ 40 words, exam edit cutoff = 30 minutes before `start_date` in UI and `util.time_now() >= exam.start_date` in Backend.

### Error Response Contract

| Endpoint | Condition | HTTP Status | JSON Body |
|---|---|---|---|
| `GET /api/v1/exams/available-grades` | Missing credentials | `403` (FastAPI `HTTPBearer` / auth dep) | Standard FastAPI auth error |
| `GET /api/v1/exams/available-grades` | Valid token without `"admin"` scope | `401` (`auth.get_token`) | Standard scope auth error |
| `GET /api/v1/exams/available-grades` | Valid `"admin"` token, 0 classes | `200` | `{"items": []}` |
| `GET /api/v1/exams/available-grades` | Valid `"admin"` token, classes exist | `200` | `{"items": ["1º Ano", "5º Ano", "1ª Série"]}` (canonical order) |
| `POST /api/v1/exams` | `body.grade` is not a valid `models.Grades` enum | `422` (FastAPI/Pydantic) | Standard Pydantic `{"detail": [...]}` |
| `POST /api/v1/exams` | `body.grade` valid enum, 0 associated `Group` rows | `422` (`errors.GradeWithoutGroups`) | `{"status_code": 422, "code": "grade_without_groups", "message": "There are no classes associated with the selected grade."}` |
| `POST /api/v1/exams` | `body.start_date > body.end_date` | `400` (`errors.StartDateError`) | Unchanged (`{"status_code": 400, "code": "start_date_error", ...}`) |
| `PATCH /api/v1/exams/{exam_id}` | `util.time_now() >= exam.start_date` | `400` (`errors.CantEditExam`) | Unchanged (`{"status_code": 400, "code": "cant_edit_after_start_date", ...}`) |
| `PATCH /api/v1/exams/{exam_id}` | `body.grade` changed to a grade with 0 associated `Group` rows | `422` (`errors.GradeWithoutGroups`) | `{"status_code": 422, "code": "grade_without_groups", "message": "There are no classes associated with the selected grade."}` |
| `PATCH /api/v1/exams/{exam_id}` | `body.grade` unchanged (or omitted / `None`) on an exam whose legacy grade now has 0 classes | `200` | Updated `ExamGet` (allowed; `exclude_unset=True, exclude_none=True` prevents overwriting `exam.grade` with `None`) |

---

## 6. Code Style & Canonical Implementation Patterns

### Backend — SQLAlchemy 2.0 Query, Lazy STT Client, & FastAPI Route Order
```python
# Source: https://docs.sqlalchemy.org/en/20/core/selectable.html#sqlalchemy.sql.expression.Select.distinct
# Source: https://docs.sqlalchemy.org/en/20/core/selectable.html#sqlalchemy.sql.expression.exists
class ListAvailableExamGrades(ports.ListAvailableExamGrades):
    def __init__(self, session_factory: typings.SessionFactory) -> None:
        self._session_factory = session_factory

    async def __call__(self) -> list[models.Grades]:
        stmt = (
            sa.select(models.Series.name)
            .join(models.Group, models.Group.series_id == models.Series.id)
            .distinct()
        )
        async with self._session_factory() as session:
            result = await session.execute(stmt)
            active_names = set(result.scalars().all())
        return [grade for grade in models.Grades if grade.value in active_names]


# Inside SQLAlchemy GroupRepository (reuses open UnitOfWork session):
async def has_groups_for_grade(self, grade: models.Grades) -> bool:
    stmt = sa.select(
        sa.exists(
            sa.select(1)
            .select_from(models.Group)
            .join(models.Series, models.Group.series_id == models.Series.id)
            .where(models.Series.name == grade.value)
        )
    )
    result = await self._session.execute(stmt)
    return bool(result.scalar_one())


# Inside PATCH /api/v1/exams/{exam_id} (validate before STT client init/mutations):
async with uow_builder() as uow:
    exam = await uow.exam_repository.get(exam_id=exam_id)
    if util.time_now() >= exam.start_date:
        raise errors.CantEditExam
    if body.grade is not None and body.grade != exam.grade:
        if not await uow.group_repository.has_groups_for_grade(body.grade):
            raise errors.GradeWithoutGroups()
    body_data = body.dict(exclude_unset=True, exclude_none=True)
    body_data.pop("questions", None)
    if body.questions is not None:
        speech = dependencies.get_speech_to_text("v1", settings, storage)
        # delete old phrase sets and rebuild questions...
    for k, v in body_data.items():
        setattr(exam, k, v)
    await uow.commit()
```

### Frontend — TanStack Query v5 + Radix Select + Axios Error Narrowing
```tsx
// Source: https://tanstack.com/query/v5/docs/framework/react/reference/useQuery
// Source: https://www.radix-ui.com/primitives/docs/components/select
// Source: https://axios-http.com/docs/handling_errors
const {
    data: rawAvailableGrades = [],
    isPending: isPendingGrades,
    isFetching: isFetchingGrades,
    isError: isGradesError,
    isSuccess: isGradesSuccess,
    refetch: refetchGrades,
} = useQuery<string[]>({
    queryKey: ['exam-available-grades'],
    queryFn: getAvailableExamGrades,
    refetchOnMount: 'always',
    retry: 1,
    enabled: !preview && isEditable, // FormEditExam only
});

const isLoadingGrades = isPendingGrades || isFetchingGrades;
const activeGrades =
    isGradesSuccess && !isGradesError && !isFetchingGrades
        ? rawAvailableGrades
        : [];

// In FormCreateExam onSubmit catch (4-space indent per .eslintrc.json):
if (
    axios.isAxiosError(error) &&
    error.response?.data?.code === 'grade_without_groups'
) {
    toast.error(t('toast.errors.form.grade_without_groups'));
    form.setValue('grade', '', { shouldValidate: true });
    queryClient.invalidateQueries({ queryKey: ['exam-available-grades'] });
} else {
    toast.error(t('toast.errors.form.create_exam'));
}
```

- **Backend style:** Pydantic v1 only (`.dict()`, `from_orm()`, `orm_mode = True`), `fastapi_injector.Injected(...)` for DI, `errors.BaseError` subclasses, strict `mypy` annotations, `ruff` clean on all touched files.
- **Frontend style:** 4-space indentation (`.eslintrc.json`), `@/*` imports, no `<SelectItem value="">`, `useWatch` for reactive grade gating, 3-locale i18n parity.

---

## 7. Testing Strategy

### Backend (`src/Backend/tests/integration/test_exam_available_grades.py`)
Run with `@pytest.mark.asyncio` (`asyncio_mode = "strict"`). Because `tests/conftest.py:320-335` drops/recreates tables once per pytest session with no per-test rollback and other integration suites commit persistent `Group` rows without cleanup, `test_exam_available_grades.py` MUST use an explicit DB-isolation fixture (clearing pre-existing `groups` rows via `DELETE FROM groups` before empty-state / exact-list tests and cleaning up its own fixtures) so tests pass reliably in both isolated and full-suite runs:

1. **Auth & Routing:**
   - `unauthenticated_client` calling `GET /api/v1/exams/available-grades` returns `403`.
   - Non-admin scoped token (e.g., `["exam.list"]` or `["user"]`) returns `401`.
   - Static `/available-grades` does not conflict with `GET /api/v1/exams/{exam_id}` for valid UUIDs.
2. **Eligibility, Deduplication, Filtering, & Ordering:**
   - Returns `{"items": []}` when no `Group` rows exist (even if `Series` rows exist without groups).
   - Multiple groups sharing the same `Series` produce a single deduplicated grade entry.
   - Groups linked to a class with `0` enrolled users (`users_groups` empty) still make that grade eligible.
   - Groups linked to a non-canonical custom `Series.name` (e.g., `"EJA Especial"`) are excluded.
   - Mixed grades (e.g., `3ª Série`, `1ª Série`, non-canonical custom series, `2º Ano`, `1º Ano`) are returned in strict pedagogical order: `["1º Ano", "2º Ano", "1ª Série", "3ª Série"]`.
3. **Write Enforcement, Omitted `grade` on `PATCH`, & Zero STT Side Effects:**
   - `POST /api/v1/exams` with a grade that has no groups returns `422` (`code == "grade_without_groups"`) and does **not** invoke `dependencies.get_speech_to_text` or `crud.build_question_phrase`.
   - `POST /api/v1/exams` with a grade that has ≥1 group returns `200` and persists the exam.
   - `PATCH /api/v1/exams/{exam_id}` changing `grade` to a grade with no groups returns `422` (`code == "grade_without_groups"`) and does **not** invoke `dependencies.get_speech_to_text`, delete existing STT phrase sets, or mutate `exam.questions`.
   - `PATCH /api/v1/exams/{exam_id}` changing `grade` to another grade that has ≥1 group succeeds (`200`).
   - `PATCH /api/v1/exams/{exam_id}` saving edits while leaving an existing exam's legacy grade unchanged—**both when `body.grade == exam.grade` and when `body.grade` is omitted (`None`)**—succeeds (`200`) without crashing.
4. **Memory Adapter Compatibility:**
   - Unit test verifying `memory.GroupRepository` and `memory.UnitOfWorkBuilder` instantiate cleanly and `has_groups_for_grade` returns expected booleans.

### Frontend (`src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`)
Extend existing Node test suite (`pnpm test`) to assert:
- `ENDPOINT_EXAMS_AVAILABLE_GRADES = 'exams/available-grades'` in `endpoints.ts`.
- `getAvailableExamGrades` exported from `services/exam.ts` with empty/undefined response guard, and `createExam` / `updateExamById` preserve `grade_without_groups` errors without `reject(null)`.
- `FormCreateExam.tsx` and `FormEditExam.tsx` query `['exam-available-grades']` (no static `ENUM_GRADE_OPTIONS` dropdown fallback; `FormEditExam` gates with `!preview && isEditable`; both guard against stale `data` during `isFetching`/`isError` and reset/revert `grade` on `grade_without_groups`).
- All 4 group forms (`FormCreateGroup`, `FormEditGroup`, `FormDeleteGroup`, `FormImportGroup`) invalidate `['exam-available-grades']`.
- All new `form.json` and `toast.json` keys exist and are non-empty across `en-US`, `pt-BR`, and `es-ES` (with parameterless `toast.json` keys).
- Full Frontend verification: `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`.

---

## 8. Boundaries & What Must Not Change

### Boundaries
- **Always:**
  - Guard `GET /api/v1/exams/available-grades` with `Security(auth.get_token, scopes=["admin"])`.
  - Keep `/available-grades` declared above `/{exam_id}` in `routers/exams/endpoints.py`.
  - Keep `adapters/memory/group.py` in sync whenever adding abstract methods to `ports.GroupRepository`.
  - Run Backend `ruff check` + strict `mypy` on all touched files and full Backend + Frontend test/lint/typecheck/build suites before completion.
  - Keep 3-locale (`en-US`, `pt-BR`, `es-ES`) i18n parity and 4-space Frontend ESLint indentation.
- **Ask First:**
  - Any database schema or Alembic migration change (none is planned or permitted for this spec).
  - Adding any new Backend or Frontend package dependency.
  - Changing CI/CD or Cloud Build configs.
- **Never:**
  - Fall back to static `ENUM_GRADE_OPTIONS` on API error or empty state in Exam forms.
  - Leak stale cached `available-grades` during `isError` or `isFetching`.
  - Nest a `SessionFactory` query inside an open `UnitOfWork` block.
  - Emit `<SelectItem value="">` in Radix Select.
  - Read, log, or commit `.env` files, service account JSONs, Terraform state/vars, or real student PII.
  - Remove or weaken existing security/integration tests.

### What Must Not Change
1. **AI generation endpoints (`/api/v1/processor/generate_*`):** Must continue accepting any canonical `models.Grades` enum value (required so admins can edit/regenerate questions on legacy exams whose grade was preserved).
2. **Other admin grade/series surfaces:**
   - `/admin/pedagogical-rubrics` continues displaying and managing all 12 canonical grades across all 3 idioms.
   - `/admin/groups` (`FormCreateGroup`, `FormEditGroup`), `/admin/series`, and `/admin/shifts` remain functionally unchanged (except adding the `['exam-available-grades']` cache invalidation call on the 4 group forms).
3. **Database schema & Alembic chain:** Zero migrations added; `exams`, `groups`, `series`, `users_groups`, `pedagogical_rubrics`, and `platform_settings` schemas remain untouched, and the pinned single-head revision `e4a7c2b91f30` in `tests/integration/test_no_default_admin_credentials.py` stays unchanged.
4. **Frontend shared invariants:**
   - `ENUM_GRADE` and `ENUM_GRADE_OPTIONS` in `src/Frontend/src/constants/enums.ts` (including canonical `'3º Ano'`) stay intact for Exam Zod validation (`forms/exam/schema.ts`) and `tests/pedagogical-rubrics-i18n.test.cjs`.
   - `src/Frontend/src/api/api.ts` 401 refresh (`_retry` loop guard) and 404 resolution behavior remain untouched.
   - `@radix-ui` `pnpm.overrides` in `src/Frontend/package.json` and `tests/radix-react19-ref.test.cjs` remain untouched.
   - Grade-first exam authoring (`grade` above `questions`, `useWatch` gating on Create, grade-change warning when `questions.length > 0`, word-list caps `60`/`40`) remains intact.
5. **Subsystems outside scope:** `src/Agent/` and `src/IAC/` remain untouched.
6. **Existing security invariants:** All existing auth, IDOR, Pub/Sub OIDC, prompt-safety, signed-upload, CSV-export, and no-PII-logging tests remain green.

---

## 9. Success Criteria

1. `GET /api/v1/exams/available-grades` returns `403` unauthenticated, `401` for non-admin scopes, `{"items": []}` when no classes exist, and deduplicated canonical grades in pedagogical order (`1º Ano` → `3ª Série`) when classes exist—excluding non-canonical `Series.name` rows and including classes with `0` enrolled students.
2. `POST /api/v1/exams` returns `422` (`code: "grade_without_groups"`) without initializing Cloud STT or creating phrase sets when `body.grade` has no associated classes, and succeeds (`200`) when ≥1 class exists.
3. `PATCH /api/v1/exams/{exam_id}` returns `422` (`code: "grade_without_groups"`) without initializing Cloud STT or deleting/rebuilding phrase sets when changing `grade` to one without classes, succeeds when changing to a grade with classes, and succeeds (`200`) when saving edits with an unchanged or omitted (`None`) legacy grade that has `0` classes.
4. `FormCreateExam` and `FormEditExam` load options dynamically from `GET /api/v1/exams/available-grades` under `['exam-available-grades']`; `FormEditExam` skips the fetch when `preview || !isEditable`, never exposes stale cached options on `isError`/`isFetching`, and always displays `exam.grade` (showing a subtle no-classes warning in editable mode when absent from active grades).
5. Create form fails closed (disabled selector + Submit + localized notice) during loading, when `0` grades qualify, or on API error (with Retry button disabled while refetching), without ever falling back to all 12 grades.
6. Group create/edit/delete/import forms invalidate `['exam-available-grades']`, and `grade_without_groups` submit rejections show a single specific localized toast, reset/revert stale `grade` so Radix `<Select>` never goes blank, and refresh `['exam-available-grades']`.
7. All Backend (`pytest`, `ruff`, strict `mypy` on touched files) and Frontend (`pnpm test`, `pnpm lint`, `pnpm exec tsc --noEmit`, `pnpm build`) verification gates pass with zero regressions.

---

## 10. Doubt-Driven Reconciliation Log & Trade-Offs

A fresh-context adversarial review (`doubt-driven-development`, single-model — cross-model skipped by user) surfaced 10 findings against the source code. Every finding was independently verified and reconciled:

- **9 `Valid + actionable` findings folded into this spec:**
  1. `PATCH /api/v1/exams/{exam_id}` `body.dict()` overwrite bug (`endpoints.py:364, 386-387`) → switched to `exclude_unset=True, exclude_none=True` + guarded `body.questions is not None`.
  2. `adapters/memory/group.py:11-97` missing abstract `has_groups_for_grade` → added to Backend Hook-In Points & tests.
  3. Premature `dependencies.get_speech_to_text("v1", ...)` before `uow_builder()` in `update_exam` (`endpoints.py:359`) → moved after validation and inside `if body.questions is not None:`.
  4. TanStack Query v5 stale `data` during `isError` & `isPending === false` during mount refetch/Retry → gated `activeGrades` on `isSuccess && !isError && !isFetching` and derived `isLoadingGrades = isPending || isFetching`.
  5. Stale `field.value` after `422 grade_without_groups` + refetch leaving Radix `<Select>` blank → reset to `""` (Create) or revert to `data.grade` (Edit) via `form.setValue`.
  6. Prefix-invalidation collision of `['exams', 'available-grades']` with `Exams.tsx:53` search/pagination invalidations → switched to standalone root key `['exam-available-grades']`.
  7. `FormEditExam` `!isEditable` (30-min cutoff) & explicit Select/Submit disable rules → gated query on `enabled: !preview && isEditable`, suppressed editable warning when `!isEditable`, and explicitly specified Select vs. Submit disable conditions.
  8. Three factual inaccuracies corrected (`PUT /api/v1/groups/batch` is synchronous `201`; `ENUM_GRADE_OPTIONS` is unused in Group forms / not imported in Rubrics; explicit guard in `getAvailableExamGrades()` for `api.ts`'s `404 → undefined` interceptor).
  9. Session-scoped test DB pollution (`conftest.py:320-335` + other integration suites committing `Group` rows without cleanup) → required explicit `groups` cleanup fixture in `test_exam_available_grades.py`.
- **1 `Valid trade-off` documented explicitly:**
  - **Series rename/delete (`PUT/DELETE /api/v1/series/{series_id}`) and Shift delete (`DELETE /api/v1/shifts/{shift_id}`):** Both can mutate or `ON DELETE CASCADE` `Group` rows (`models/groups.py:65-74`). Rather than expanding scope into `/admin/series` and `/admin/shifts` UI components (which are separate routes never mounted concurrently with the Exam sheet), `refetchOnMount: 'always'` on `['exam-available-grades']` guarantees a fresh database read whenever the admin subsequently opens Create/Edit Exam.
- **Open Questions:** None.
- **Pre-Merge Runtime Check:** Confirm live PostgreSQL execution of the `DISTINCT` and `EXISTS` queries during Backend integration tests.
