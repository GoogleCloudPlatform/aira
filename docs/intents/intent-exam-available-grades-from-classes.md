# Intent: Restrict Exam Grade Selection to Grades with Associated Classes

**Status:** Confirmed, Source-Reconciled & Doubt-Verified  
**Date:** 2026-12-12

## Detected Stack & Locked Versions

- **Backend (`src/Backend/pyproject.toml`, verified against installed Poetry venv):** Python `>=3.11,<3.14`, `fastapi` `0.115.6` (`^0.115.0`), `fastapi-injector` `0.6.2` (`^0.6.0`), `injector` `0.20.1` (`^0.20.1`), **Pydantic v1** `1.10.19` (`^1.10.9`), `sqlalchemy` `2.0.37` (`^2.0.25`, async + `MappedAsDataclass`), `alembic` `1.14.0` (`^1.13.1`), `pytest` `8.3.4`, `pytest-asyncio` `0.23.8` (`asyncio_mode = "strict"`).
  - Existing exam, group, and grade models:
    - `src/Backend/src/api/models/groups.py`: `Grades` (`StrEnum` with 12 canonical Brazilian grades: `1º Ano`–`9º Ano`, `1ª Série`–`3ª Série`) and `Group` (`groups.series_id -> series.id`, `index=True`, `nullable=False`).
    - `src/Backend/src/api/models/series.py`: `Series` (`series.name` `VARCHAR(50)`, `unique=True`, `nullable=False`).
    - `src/Backend/src/api/models/exams.py`: `Exam.grade` stored as PostgreSQL `ENUM(Grades)`.
  - Existing exam query/router/error surface:
    - `src/Backend/src/api/adapters/sqlalchemy/exam.py`: `_get_grade_mapping_case` joins `Exam.grade` to `Series.name` via `Group.series_id == Series.id`.
    - `src/Backend/src/api/routers/exams/{endpoints,schemas}.py`: `POST /api/v1/exams` (`L276-332`) and `PATCH /api/v1/exams/{exam_id}` (`L335-390`) (`Security(auth.get_token, scopes=["admin"])`), plus dynamic `GET /api/v1/exams/{exam_id}` (`L64-88`).
    - `src/Backend/src/api/errors.py` + `src/Backend/src/api/middleware.py:202-210`: `BaseError` subclasses serialize directly to `JSONResponse(status_code=exc.output["status_code"], content=exc.output)` with `{ "status_code", "message", "code" }`.
- **Frontend (`src/Frontend/package.json`, verified against `node_modules`):** `next` `15.5.29` (App Router), `react` `18.2.0` (Next bundles React 19 internally), TypeScript `^5`, Tailwind `^3.4.3`, `next-intl` `3.26.5` (`en-US`, `pt-BR`, `es-ES`), `react-hook-form` `7.51.0`, `zod` `3.22.4`, `@tanstack/react-query` `5.28.6`, `@radix-ui/react-select` `2.0.0`, `axios` `1.6.7`, `react-toastify` `10.0.4`, `pnpm@9.0.2`.
  - Existing exam authoring & cache surface:
    - `src/Frontend/src/components/app/App.tsx:15`: `new QueryClient()` (v5 defaults: `staleTime: 0`, `refetchOnMount: true`, `retry: 3`).
    - `src/Frontend/src/forms/exam/{FormCreateExam,FormEditExam,FormQuestions,schema}.tsx/.ts` (both forms currently populate the grade `<Select>` from static 12-item `ENUM_GRADE_OPTIONS`).
    - `src/Frontend/src/services/exam.ts`, `src/Frontend/src/api/api.ts`, `src/Frontend/src/constants/{endpoints,enums}.ts`.
    - `src/Frontend/src/forms/group/{FormCreateGroup,FormEditGroup,FormDeleteGroup,FormImportGroup}.tsx` (currently invalidate only `[CATEGORY_GROUPS]`).
    - `src/Frontend/src/components/{exams/Exams,user-exams/UserExams}.tsx` (mount `FormEditExam` in both edit and `preview` modes).
    - `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs` (guards 3-locale i18n parity and exam form/API invariants).

## Background & Motivation

Currently, when administrators create or edit an exam in AIRA (`FormCreateExam.tsx` and `FormEditExam.tsx`), the `grade` dropdown loads all 12 static canonical grades from `ENUM_GRADE_OPTIONS` (`1º Ano`–`9º Ano`, `1ª Série`–`3ª Série`) regardless of whether the institution actually has any classes (`Group`) registered for those grades.

This misleads administrators into authoring and scheduling exams for grades that have no classes (and therefore no students who can take the exam).

## Confirmed Definitions & Requirements (Source-Reconciled)

### 1. Eligibility Rule
- A grade is eligible for exam creation/selection if and only if:
  1. **At least one class (`Group`) exists** in the database linked to a `Series` row (`Group.series_id == Series.id`) whose `Series.name` matches that grade, **AND**
  2. The matched `Series.name` is a valid canonical `models.Grades` enum value (`1º Ano`–`9º Ano`, `1ª Série`–`3ª Série`).
- **No student-enrollment join is required:** A grade becomes eligible as soon as at least one class (`Group`) is created for it, allowing administrators to prepare exams right after creating classes and before importing students.
- **Non-canonical `Series.name` rows** (free-form custom series names that do not correspond to any `models.Grades` member) are excluded because `Exam.grade` is constrained to the PostgreSQL `grades` ENUM.
- **Ordering:** Eligible grades must be returned in **canonical pedagogical order** (`1º Ano`, `2º Ano`, …, `9º Ano`, `1ª Série`, `2ª Série`, `3ª Série`) — ordered by `models.Grades` enum definition order in Python after querying distinct `Series.name` values — rather than alphabetical SQL order (which sorts `"1ª Série"` before `"2º Ano"`).

### 2. Backend Read Endpoint (`GET /api/v1/exams/available-grades`)
- **Route & Ordering (FastAPI `0.115.6`):** Add a dedicated static endpoint `GET /api/v1/exams/available-grades` under the `exams` router, declared **before** dynamic `/{exam_id}` routes so FastAPI never attempts to match `"available-grades"` as a `uuid.UUID` `exam_id`.
- **Auth:** Guard with `fastapi.Security(auth.get_token, scopes=["admin"])` (matching exam authoring permissions; non-admin and unauthenticated callers are rejected).
- **Architecture (Hexagonal + CQRS-lite):** Follow the repository's read-port convention (`ports.ListAvailableExamGrades` + SQLAlchemy 2.0 query adapter backed by `SessionFactory`, wired in `dependencies.py` and injected via `fastapi_injector.Injected(...)`).
  - Query uses SQLAlchemy 2.0 `select(models.Series.name).join(models.Group, models.Group.series_id == models.Series.id).distinct()` executed asynchronously with `await session.execute(stmt)` and `.scalars().all()` (no deprecated `distinct(*expr)` arguments).
- **Response Schema (Pydantic v1 `1.10.19`):** Return canonical grade values only (no class counts):
  ```json
  {
    "items": ["1º Ano", "2º Ano", "5º Ano"]
  }
  ```
  - `items: list[models.Grades]` (deduplicated, filtered to canonical `Grades`, sorted in canonical pedagogical order). Verified against installed `fastapi 0.115.6` + `pydantic 1.10.19`: `list[models.Grades]` serializes directly to raw JSON strings (`["1º Ano", "1ª Série"]`).
  - Completely decoupled from `GET /api/v1/series` pagination (`usePaginationStore`).

### 3. Backend Write-Path Validation (`POST /api/v1/exams` & `PATCH /api/v1/exams/{exam_id}`)
- **Dedicated `BaseError` Subclass (`src/Backend/src/api/errors.py`):**
  - Introduce `GradeWithoutGroups(BaseError)` returning `status_code: 422`, `code: "grade_without_groups"`, and a descriptive `message`.
  - Verified against `src/Backend/src/api/middleware.py:202-210` and `src/Frontend/src/api/api.ts:88-159`: `error_handler` returns `{ "status_code": 422, "message": "...", "code": "grade_without_groups" }` (no `detail` key), which `api.ts` rejects directly as an `AxiosError`.
- **Enforce server-side on `POST /api/v1/exams`:**
  - Verify that `body.grade` currently has at least one associated `Group` using SQLAlchemy 2.0 `sa.select(sa.exists(sa.select(1).select_from(models.Group).join(models.Series, models.Group.series_id == models.Series.id).where(models.Series.name == grade.value)))` (`scalar_one()`).
  - Run this validation **before** entering `async with uow_builder() as uow:` (via a `SessionFactory` query port) or as the very first query inside `uow` — strictly **before** calling `crud.build_question_phrase(...)` so a rejected `422` never creates orphaned Cloud STT phrase sets.
- **Enforce server-side on `PATCH /api/v1/exams/{exam_id}`:**
  - Move `dependencies.get_speech_to_text("v1", settings, storage)` after validation (and only when `body.questions is not None`) so rejected requests never construct a live Cloud STT gRPC client.
  - Load `exam` inside the existing `UnitOfWork`, verify `util.time_now() < exam.start_date`, and if `body.grade is not None and body.grade != exam.grade`, verify via the **same UoW session** (`uow.group_repository.has_groups_for_grade`, implemented on both SQLAlchemy and `adapters/memory/group.py`, **never** a separate `SessionFactory` port inside the open `UnitOfWork` block) that the newly requested `body.grade` has at least one associated `Group` — strictly **before** deleting existing STT phrase sets (`L366-370`) or mutating `exam.questions`.
  - Use `body.dict(exclude_unset=True, exclude_none=True)` and guard `if body.questions is not None:` so leaving `body.grade` unchanged (`body.grade == exam.grade`) or omitting it (`None`) **allows saving the edit** cleanly without overwriting `exam.grade` with `None` (`NotNullViolationError`).
- **DB Pool Safety:** Never invoke a `SessionFactory` query port inside an open `UnitOfWork` block, protecting the bounded 4-connection Cloud SQL pool (`_DB_POOL_SIZE=2`, `_DB_MAX_OVERFLOW=2`).

### 4. Frontend Exam Forms (`FormCreateExam` & `FormEditExam`)
- **Endpoint, Service, & TanStack Query v5 Integration:**
  - Add `ENDPOINT_EXAMS_AVAILABLE_GRADES = 'exams/available-grades'` in `src/Frontend/src/constants/endpoints.ts`.
  - Add a typed `async/await` fetcher `getAvailableExamGrades(): Promise<string[]>` in `src/Frontend/src/services/exam.ts` (following the modern `services/pedagogical-rubrics.ts` pattern — no `new Promise` wrapper, throwing real errors cleanly and guarding against undefined/empty responses).
  - Fetch available grades via TanStack Query v5 single-object syntax under a standalone root key `['exam-available-grades']` (avoiding prefix-invalidation collisions with `['exams']` search/pagination updates):
    ```ts
    useQuery({
        queryKey: ['exam-available-grades'],
        queryFn: getAvailableExamGrades,
        refetchOnMount: 'always',
        retry: 1,
        enabled: !preview && isEditable, // in FormEditExam only
    })
    ```
    - `retry: 1` avoids the default ~7s 3-retry backoff so the fail-closed error UI and Retry button appear promptly on failure.
    - `enabled: !preview && isEditable` in `FormEditExam` prevents unnecessary calls to the `admin`-only endpoint in read-only `preview` mode or within the 30-minute read-only cutoff.
    - Gate rendered active grades strictly on `isSuccess && !isError && !isFetching` (and treat `isPending || isFetching` as loading) so stale cached data is never exposed during a failed refetch or mount refresh.
    - Invalidate `{ queryKey: ['exam-available-grades'] }` in all 4 group mutation handlers (`FormCreateGroup.tsx`, `FormEditGroup.tsx`, `FormDeleteGroup.tsx`, `FormImportGroup.tsx`) alongside `[CATEGORY_GROUPS]`. Because `refetchOnMount: 'always'` refetches on sheet open, newly created/deleted classes (including via `/admin/series` or `/admin/shifts`) immediately reflect in exam forms.
- **Legacy Grade Preservation in Edit & Preview (`FormEditExam`):**
  - Keep `available-grades` query state **independent** from the `SkeletonSheet` gate (`FormEditExam.tsx:102`) so loading/failing `available-grades` never hides an existing exam or blocks `form.reset(...)`.
  - Always derive the rendered `<SelectItem>` list by merging `availableGrades` with `exam.grade` (when non-empty and absent from `availableGrades`), ensuring Radix `<Select value={field.value || ""}>` **always** has a matching `<SelectItem>` for `exam.grade` (while loading, in preview mode, on fetch error, or when classes for that grade were deleted) and never renders blank.
  - When `available-grades` succeeds and `exam.grade` is not among the returned active grades, render a subtle localized indicator/warning noting that the exam's current grade currently has no associated classes, while allowing the admin to save edits with the unchanged grade or switch to an active eligible grade.
- **Empty State & Error Handling (Fail Closed):**
  - **Loading state:** In Create, disable the grade `<Select>` (and submit button) with a localized loading placeholder until the query settles; never pre-populate with all 12 static `ENUM_GRADE_OPTIONS`.
  - **0 eligible grades (empty state):**
    - In Create: disable the grade `<Select>` and Submit button, display a clear localized inline notice explaining that no grades have registered classes yet and guiding the administrator to create a class first, and keep question addition and AI generation blocked (compatible with existing grade-first `useWatch` gating and Radix `<Select value={field.value || ""}>` with zero `<SelectItem value="">`).
    - In Edit (when 0 active grades exist besides the preserved legacy grade): show the preserved legacy grade with its no-active-classes notice (admin can still edit fields/questions keeping that legacy grade, but cannot switch to another inactive grade).
  - **API / network error:** Fail closed — **do not** fall back to the 12 static `ENUM_GRADE_OPTIONS`. Disable the grade selector and Submit button in Create (and disable switching grades in Edit), and render an inline localized error notice with a **Retry** button invoking `refetch()`.
- **Submit Error Handling (`axios.isAxiosError` Reconciliation):**
  - Update `createExam` and `updateExamById` in `src/Frontend/src/services/exam.ts` so they **rethrow/reject the actual `error`** (instead of `reject(null)`) and suppress the generic `'error_api'` alert when `axios.isAxiosError(error) && error.response?.data?.code === 'grade_without_groups'`.
  - In `FormCreateExam.onSubmit` and `FormEditExam.onSubmit`, inspect `axios.isAxiosError(error) && error.response?.data?.code === 'grade_without_groups'`: surface a single specific localized toast message, reset/revert the stale `grade` field (`""` on Create, `data.grade` on Edit) so Radix `<Select>` never goes blank, and call `queryClient.invalidateQueries({ queryKey: ['exam-available-grades'] })` so the dropdown immediately reflects the latest server state.
- **Localization (3-Locale Parity):**
  - Add all new UI copy (empty-state notice, error notice + Retry button label, loading placeholder, legacy-grade no-classes notice, and `grade_without_groups` submit error toast) across **all 3 locales** (`en-US`, `pt-BR`, `es-ES`), keeping any Zod `FormMessage` keys in `toast.json` parameterless.

## Scope Boundaries & Non-Goals (Out of Scope)

- **No changes to `/api/v1/processor/generate_*`:** AI generation endpoints continue accepting any canonical `models.Grades` enum value (so admins editing a preserved legacy-grade exam can still generate or regenerate questions).
- **No changes to other admin screens:**
  - `/admin/pedagogical-rubrics` continues showing all 12 canonical grades so administrators can configure rubrics proactively.
  - `/admin/groups` (`FormCreateGroup`, `FormEditGroup`) and `/admin/series` remain unchanged so administrators can create classes for any grade/series.
- **No student-level filtering:** Grades with classes that have 0 enrolled students remain eligible.
- **No database schema or Alembic migration changes:** Existing `groups`, `series`, and `exams` tables already hold all required relationships (`groups.series_id` is already indexed, `series.name` is already unique).
- **No organization-level exam scoping:** Exams remain platform-global (`admin`-only).
- **No changes to `src/Agent/` or `src/IAC/`.**

## Success Criteria

1. **Backend Endpoint & Validation:**
   - `GET /api/v1/exams/available-grades` requires `admin` scope (`401`/`403` otherwise), routes cleanly ahead of `/{exam_id}`, returns only distinct canonical `models.Grades` that have ≥1 associated `Group` (excluding empty grades and non-canonical `Series.name` values), and returns them in canonical pedagogical order (`1º Ano` → `3ª Série`).
   - `POST /api/v1/exams` rejects grades with no associated classes (`422` `GradeWithoutGroups`, `code: "grade_without_groups"`) before creating STT phrase sets, and succeeds when ≥1 class exists.
   - `PATCH /api/v1/exams/{exam_id}` rejects changing `grade` to one without classes (`422` `GradeWithoutGroups`) before deleting existing STT phrase sets, allows changing to a grade with classes, and allows saving edits when an existing legacy grade with 0 classes is left unchanged.
2. **Frontend Authoring UX:**
   - `FormCreateExam` and `FormEditExam` populate the grade `<Select>` from `GET /api/v1/exams/available-grades` (with `FormEditExam` skipping the fetch when `preview || !isEditable`).
   - `FormEditExam` always preserves an existing exam's grade with a subtle warning when editable and its classes no longer exist, never rendering a blank selector.
   - Empty state (0 grades) and fetch error both fail closed with localized helper/error notices (and a Retry action on error) across `en-US`, `pt-BR`, and `es-ES`.
   - Group create/edit/delete/import actions invalidate `['exam-available-grades']`; `grade_without_groups` submit errors show a single specific localized toast, reset/revert stale `grade`, and refresh `['exam-available-grades']`.
3. **Quality Gates:**
   - Backend integration tests cover endpoint auth, pedagogical ordering, non-canonical `Series.name` exclusion, `POST`/`PATCH` enforcement, no STT phrase-set side effects on `422`, and legacy-grade `PATCH` preservation; touched Backend files pass `ruff check` and strict `mypy`.
   - Frontend tests (`pnpm test`, including 3-locale parity and contract checks), `pnpm lint`, `pnpm exec tsc --noEmit`, and `pnpm build` pass cleanly.

## Surfaced Conflicts Between Official Docs & Existing Code (Reconciled)

1. **Axios Error Propagation (`axios 1.6.7`) vs. `src/Frontend/src/services/exam.ts` (`reject(null)` + duplicate error toast)**
   - **Official docs (`axios-http.com/docs/handling_errors`):** Non-2xx responses reject with an `AxiosError` carrying `error.response.status` and `error.response.data`, narrowed via `axios.isAxiosError(error)`.
   - **AIRA codebase (`src/Frontend/src/services/exam.ts:56-91`):** `createExam` and `updateExamById` catch all errors inside a `new Promise` wrapper, unconditionally fire `AlertInstance.alert(ALERT_ERROR, 'error_api')`, and call `reject(null)` — discarding `error.response.data.code` and causing `FormCreateExam`/`FormEditExam` to fire a second generic toast.
   - **Reconciliation:** Implement `getAvailableExamGrades()` as clean `async`/`await` (matching `services/pedagogical-rubrics.ts`, guarding against `api.ts`'s `404 → undefined` interceptor), and update `createExam` / `updateExamById` to reject the real `error` (suppressing the generic `'error_api'` alert for `code === 'grade_without_groups'`) so forms can show one specific localized toast, reset/revert stale `grade`, and invalidate `['exam-available-grades']`.
2. **TanStack Query v5 (`5.28.6`) Default Retry & Query Invalidation vs. `App.tsx` / `FormEditExam.tsx` / Group Forms**
   - **Official docs (`tanstack.com/query/v5`):** `new QueryClient()` defaults to `staleTime: 0`, `refetchOnMount: true`, and `retry: 3`; v5 uses single-object options (`invalidateQueries({ queryKey: [...] })`) and prefix matching (so nesting under `['exams']` would accidentally invalidate on `Exams.tsx:53` search/page-size changes). `useQuery` removed inline `onError`/`onSuccess` callbacks, and `data` remains populated on failed refetches while `isPending` is `false` during `isFetching`.
   - **AIRA codebase:** `App.tsx:15` uses default `new QueryClient()`; all 4 group forms (`FormCreateGroup`, `FormEditGroup`, `FormDeleteGroup`, `FormImportGroup`) currently invalidate only `[CATEGORY_GROUPS]`; `FormEditExam.tsx:102` blocks rendering with `<SkeletonSheet/>` on `isLoading || isFetching`; and `UserExams.tsx` can open `FormEditExam` in `preview` mode.
   - **Reconciliation:** Use standalone root key `['exam-available-grades']`, keep it separate from `FormEditExam`'s `<SkeletonSheet/>` gate, set `enabled: !preview && isEditable` in `FormEditExam`, gate active options on `isSuccess && !isError && !isFetching` (and loading on `isPending || isFetching`), set `retry: 1` and `refetchOnMount: 'always'`, and invalidate `['exam-available-grades']` across all 4 group forms.
3. **Radix UI Select (`@radix-ui/react-select 2.0.0`) Dynamic Value Matching vs. Async Grade Loading in `FormEditExam`**
   - **Official docs (`radix-ui.com/primitives/docs/components/select`):** `<Select.Item value="">` throws a runtime error (`value=""` on `<Select.Root>` clears selection to show `<Select.Value placeholder />`), and `<Select.Value>` renders the text of the matching `<Select.Item>` inside `<Select.Content>`.
   - **AIRA codebase (`FormEditExam.tsx:55-76, 186-203`):** Previously rendered all 12 static `ENUM_GRADE_OPTIONS` synchronously so `form.reset(newData)` always found a matching `<SelectItem>`. With async `available-grades`, `exam.grade` can arrive before `available-grades` finishes (or may not exist in `available-grades` at all).
   - **Reconciliation:** Always synthesize a `<SelectItem>` for `exam.grade` when `exam.grade` is non-empty and not in `availableGrades` so Radix never renders a blank trigger during loading, preview, fetch failure, or legacy-grade editing.
4. **SQLAlchemy `2.0.37` Async Sessions vs. AIRA's Bounded 4-Connection Pool & STT Side Effects in `exams/endpoints.py`**
   - **Official docs (`docs.sqlalchemy.org/en/20`):** `select(...).distinct()` (with zero positional arguments — positional `distinct(*expr)` is deprecated) and `select(exists(select(1)...))` are the canonical 2.0 Core/ORM constructs; each `async_sessionmaker()` block checks out a DB connection.
   - **AIRA codebase (`exams/endpoints.py:301-389`):** `POST /api/v1/exams` builds Cloud STT phrase sets inside `uow_builder()` (`L304-305`), and `PATCH /api/v1/exams/{exam_id}` deletes old STT phrase sets (`L366-370`) inside `uow_builder()`.
   - **Reconciliation:** Perform the `exists(...)` check **before** any STT phrase-set creation/deletion, and on `PATCH` run it through the **already-open UoW session** (never nesting a `SessionFactory` query port inside `async with uow_builder() as uow:`).

## Official Sources & Citations

- **FastAPI `0.115.6` — Path Parameter Route Ordering (`Order matters`)**
  - Docs: <https://fastapi.tiangolo.com/tutorial/path-params/#order-matters>
    > Path operations are evaluated in declaration order; fixed paths (`/available-grades`) must be declared before dynamic parameterized paths (`/{exam_id}`) so `"available-grades"` is not parsed as a UUID `exam_id`.
  - Locally verified against installed `fastapi 0.115.6` + `pydantic 1.10.19` via `TestClient`: static `/exams/available-grades` declared above `/exams/{exam_id: uuid.UUID}` returned `200 {"items": ["1º Ano", "1ª Série"]}` while `/exams/<uuid>` routed to `get_exam` (`200`).
- **Pydantic v1 `1.10.19` — `Enum` / `StrEnum` Validation & Serialization (`use_enum_values`)**
  - Docs: <https://docs.pydantic.dev/1.10/usage/types/#enums-and-choices> and <https://docs.pydantic.dev/1.10/usage/model_config/>
    > Pydantic v1.10 validates enum members and raw values natively, serializes `Enum` values to JSON primitives via `.json()` / FastAPI JSON encoding, and preserves enum instances in `.dict()` unless `Config.use_enum_values = True`.
  - Locally verified against installed `pydantic 1.10.19` with `models.Grades` (`enum.StrEnum`): `AvailableGrades(items=[Grades.FIRST_FUND, Grades.FIRST_HS])` serialized cleanly to `{"items": ["1º Ano", "1ª Série"]}` in FastAPI responses.
- **SQLAlchemy `2.0.37` — Async `select().distinct()`, `join()`, and `exists()`**
  - Docs: <https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html>, <https://docs.sqlalchemy.org/en/20/core/selectable.html#sqlalchemy.sql.expression.Select.distinct>, and <https://docs.sqlalchemy.org/en/20/core/selectable.html#sqlalchemy.sql.expression.exists>
    > 2.0-style `select()` executes asynchronously via `await session.execute(stmt)` + `.scalars().all()` / `.scalar_one()`. Zero-argument `.distinct()` emits `SELECT DISTINCT` (passing positional args to `distinct()` is deprecated in favor of dialect `distinct_on()`); `sa.exists(select(1)...)` emits `SELECT EXISTS (SELECT 1 ...)`.
  - Locally verified against installed `sqlalchemy 2.0.37` with `postgresql.dialect()`:
    - `SELECT DISTINCT series.name FROM series JOIN groups ON groups.series_id = series.id`
    - `SELECT EXISTS (SELECT 1 FROM groups JOIN series ON groups.series_id = series.id WHERE series.name = %(name_1)s) AS anon_1`
- **TanStack Query v5 (`@tanstack/react-query` `5.28.6`) — `useQuery`, Defaults, `refetchOnMount`, `invalidateQueries`, & Manual `refetch`**
  - Docs: <https://tanstack.com/query/v5/docs/framework/react/guides/important-defaults>, <https://tanstack.com/query/v5/docs/framework/react/guides/query-invalidation>, and <https://tanstack.com/query/v5/docs/framework/react/reference/useQuery>
    > v5 enforces single-object signatures, removes `onSuccess`/`onError` callbacks from `useQuery`, defaults to `staleTime: 0` and `refetchOnMount: true`, and supports prefix-matching `queryClient.invalidateQueries({ queryKey: [...] })` (marking matching queries stale immediately, overriding `staleTime`, and refetching active queries). `refetchOnMount: 'always'` always refetches on mount; manual `refetch()` retries failed queries.
- **Radix UI Select (`@radix-ui/react-select` `2.0.0`) — Controlled Empty Value, Placeholder, & Disabled State**
  - Docs: <https://www.radix-ui.com/primitives/docs/components/select>
    > `<Select.Item>` forbids `value=""` (throws a runtime error) because `<Select.Root value="">` clears the selection and displays `<Select.Value placeholder="..." />`; `disabled` on `<Select.Root>` disables interaction.
- **Axios (`1.6.7`) — Error Handling & Type Narrowing (`axios.isAxiosError`)**
  - Docs: <https://axios-http.com/docs/handling_errors>
    > Non-2xx server responses reject with an `AxiosError` exposing `error.response.status` and `error.response.data`, narrowed safely in TypeScript with `axios.isAxiosError(error)`.

## Unverified Items (`UNVERIFIED`)

- **`UNVERIFIED` — `fastapi-injector` `0.6.2` official external documentation:** No official external documentation page for `fastapi-injector` was fetched; DI usage (`fastapi_injector.Injected(ports.ListAvailableExamGrades)` + `dependencies.py` singleton binding) is verified only against the installed package version (`0.6.2`) and existing AIRA conventions (`src/Backend/src/api/routers/exams/endpoints.py`, `src/Backend/src/api/dependencies.py`).
- **`UNVERIFIED` — Exact deep-link anchor fragments on external documentation sites:** Official documentation content was verified via grounded web search summaries (which return redirect URLs) rather than raw HTML scraping of every anchor fragment; canonical official doc URLs are cited above, and all Backend runtime/compilation claims (`fastapi 0.115.6`, `pydantic 1.10.19`, `sqlalchemy 2.0.37`) were verified directly against the installed Poetry virtualenv.
- **`UNVERIFIED` — Live PostgreSQL `EXPLAIN ANALYZE` query plans under production data volumes:** Compiled PostgreSQL SQL and existing schema indexes (`groups.series_id` index, `series.name` unique index) were verified locally, but live query planner execution on Cloud SQL `db-f1-micro` cannot be measured until executed against PostgreSQL in integration/staging tests.
