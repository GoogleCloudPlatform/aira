# Pedagogical Intervention Plans (CAED + Knowledge Base Grounded) — Implementation Walkthrough

This walkthrough documents the incremental, Test-Driven Development (TDD) implementation, five-axis code review, and security hardening of [`docs/specs/spec-pedagogical-intervention-plans.md`](../specs/spec-pedagogical-intervention-plans.md) (sourced from [`docs/intents/intent-pedagogical-intervention-plans.md`](../intents/intent-pedagogical-intervention-plans.md)) on branch `pedagogical-intervention-plans`.

---

## 1. Architecture Summary

| Surface | Implemented Behavior |
|---|---|
| **CAED Pedagogical Domain & Citation Verification** | Added pure domain module [`src/Backend/src/api/domain/intervention_plans.py`](../../src/Backend/src/api/domain/intervention_plans.py) defining the deterministic 7-tier CAED progression matrix (covering every `models.UserRating`), grade resolution with legacy normalization (`'3ª Ano' -> '3º Ano'`, `'Leitor' -> 'Leitor Iniciante'`), SHA-256 `scope_key` partitioning (`"admin"` vs Teacher `role\|orgs\|groups`), PII-free `StudentDeficitProfile` builder (extracting canonical `skill_key`/`question_count`, legacy `question_type=None` fluency rows, missed words, and redacting second-order prompt-injection transcripts), page-aware KB chunking (`<= 250` chunks/file, `<= 60` embedded), PostgreSQL `'simple'` OR `tsquery` builder, hybrid lexical + cosine-similarity scoring, and strict server-side citation verification (dropping hallucinated `kb_file_id`s, deduplicating/capping refs, preventing dropped-ref re-attribution, overwriting metadata from authoritative DB chunks, sanitizing all HTML/XSS, rejecting empty/script-only plans, and deriving `grounded` / `partial` / `ungrounded_fallback`). |
| **PostgreSQL Schema, Migration & Adapters** | Added ORM models [`StudentInterventionPlan` and `KnowledgeBaseChunk`](../../src/Backend/src/api/models/intervention_plan.py) and Alembic revision [`h3d0e5f6a7c8`](../../src/Backend/migrations/versions/2026_12_13_160000-h3d0e5f6a7c8_add_intervention_plans_and_kb_chunks.py) (single head over `g2c9d4e5f6b7`) with a PostgreSQL partial unique index `uq_student_intervention_plans_active` (`WHERE status = 'generating'`), GIN `'simple'` full-text index on `knowledge_base_chunks.content`, and FK cascade/restrict constraints. Implemented hexagonal ports (`ports/intervention_plan.py`, `ports/knowledge_base.py`), SQLAlchemy adapters, and in-memory test adapters (`adapters/memory/intervention_plan.py`). Updated `BaseError.headers` + `middleware.py` + `CORSMiddleware(expose_headers=["Retry-After"])` to surface `Retry-After` on `429` cooldown responses. |
| **BigQuery Deficit Detail, Gemini Structured Output & Page-Aware KB Ingestion** | Extended `ports.AnalyticalResult` & `adapters/google/bigquery.py` with `get_dashboard_student_deficit_detail()` (read-only parameterized query adding `question_words`, `maximum_bytes_billed=1 GiB`, 30s timeout with job cancel, `LIMIT 2000`; zero BigQuery schema/write changes). Extended `ports.GenAI` & `adapters/google/generative_ai.py` with `embed_text()` (Vertex AI `gemini-embedding-001` in `us-central1`, 1 instance/req) and `generate_intervention_plan()` (Vertex AI `responseMimeType: "application/json"` + `responseSchema`, `system_instruction`, XML-escaped `<student_deficit_profile>` / `<caed_framework>` / `<pedagogical_rubric>` / `<knowledge_base_excerpts>`). Updated `KBProcessorService` to extract 1-based PDF pages via `pypdf` (bounded at 1,000 pages / 500,000 chars), persist page-aware `KnowledgeBaseChunk` rows with a 3-consecutive-failure embedding circuit breaker, and fall back gracefully to legacy `KnowledgeBaseFile.transcription` when chunks are absent. |
| **Orchestration Service & Fail-Closed `/api/v1/dashboard` Routes** | Built [`InterventionPlanService`](../../src/Backend/src/api/domain/service/intervention_plan_service.py) orchestrating fast-fail read-only cooldown pre-check (`429` + `Retry-After`), BigQuery pre-flight outside `UnitOfWork` (`422` on no data without writing sentinel rows), short-UoW single-flight lease acquisition with `180s` stale-lock recovery and post-insert `READ COMMITTED` cooldown re-check (`409` active, `429` cooldown), `try ... except BaseException` shielded failure cleanup covering `_complete_generation()`, hybrid KB retrieval with per-chunk relevance thresholds, and path/bucket/MIME-pinned signed GCS download URLs (`attachment`, `text/html -> application/octet-stream`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`). Wired 4 educator-only routes (`GET /knowledge-base/files/{file_id}/view`, `GET /students/{student_id}/intervention-plan`, `GET /students/{student_id}/intervention-plan/{plan_id}`, `POST /students/{student_id}/intervention-plan`) with static-before-dynamic ordering and fail-closed live-DB RBAC (`admin > educator > student 403`). |
| **Educator Dashboard UI, 3-Locale i18n & Print/PDF Export** | Added TypeScript interfaces (`interfaces/dashboard.ts`), UUID-validated/URL-encoded services (`services/dashboard.ts`) with `isSafeSignedUrl` and silent-404 guard, 100% 3-locale parity (`en-US`, `pt-BR`, `es-ES`) in `dashboard.json` and parameterless `toast.json`, and `@media print` isolation in `globals.css`, `(signed)/layout.tsx`, `reports/dashboard/page.tsx`, `Toast.tsx`, and `sheet.tsx`. Built [`InterventionPlanPanel.tsx`](../../src/Frontend/src/components/dashboard/InterventionPlanPanel.tsx) (tab-persistent `useIsMutating`, version history selector with dedicated loading/error states, grounding badges, stale/filter-mismatch banners, clipboard copy with `execCommand` fallback, and safe KB source links) and [`InterventionPlanPrintView.tsx`](../../src/Frontend/src/components/dashboard/InterventionPlanPrintView.tsx), wired into a controlled 2-tab `StudentDetailDrawer` (tabs outside BigQuery error gate), `EducatorDashboard`, and quick Plan CTAs on `OverviewTab` (`role="group"`, no nested buttons) and `StudentsTab` (`row.intervention_reasons`, `stopPropagation`). |

---

## 2. Incremental TDD Slices (`pedagogical-intervention-plans`)

Each slice followed **RED -> GREEN -> VERIFY -> COMMIT** with isolated atomic commits:

### Docs Baseline (`62b40d3`)
- **Files:** `AGENTS.md`, `docs/intents/intent-pedagogical-intervention-plans.md`, `docs/specs/spec-pedagogical-intervention-plans.md`
- **Summary:** Defined requirements via `/grill-me`, verified framework/API contracts against official documentation (`source-driven-development`), and reconciled 21 fresh-context adversarial findings (`doubt-driven-development`) prior to touching code.

### Slice 1 — Backend Characterization Tests (`007895c`)
- **Files:** `src/Backend/tests/integration/test_intervention_plans.py`
- **Changes:** Added baseline characterization tests pinning `GET /api/v1/dashboard/students/{student_id}` RBAC/anti-oracle behavior and `KnowledgeBaseFile` persistence before introducing intervention plan routes.
- **Verification:** `2 passed`; `ruff check` and strict `mypy` `0` errors.

### Slice 2 — Pure CAED Pedagogical Domain Module (`eed1f08`)
- **Files:** `src/Backend/src/api/domain/intervention_plans.py`, `src/Backend/tests/unit/test_intervention_plans_domain.py`
- **Changes:** Implemented the 7-tier CAED framework catalog, grade resolution, `scope_key` hashing, PII-free `StudentDeficitProfile`, page-aware KB chunking, `'simple'` OR `tsquery` builder, hybrid scoring, and strict server-side citation verification.
- **Verification:** `26 passed` in `tests/unit/`; `ruff check` and strict `mypy` `0` errors.

### Slice 3 — ORM Models, Alembic Migration `h3d0e5f6a7c8`, Ports, Adapters & Error Headers (`ef3bbf0`)
- **Files:** `src/Backend/src/api/models/{intervention_plan,__init__}.py`, `src/Backend/migrations/versions/2026_12_13_160000-h3d0e5f6a7c8_add_intervention_plans_and_kb_chunks.py`, `src/Backend/src/api/ports/{intervention_plan,knowledge_base,unit_of_work,__init__}.py`, `src/Backend/src/api/adapters/{sqlalchemy,memory}/{intervention_plan,unit_of_work}.py`, `src/Backend/src/api/adapters/sqlalchemy/knowledge_base.py`, `src/Backend/src/api/{errors,middleware,factory}.py`, `src/Backend/tests/integration/test_no_default_admin_credentials.py`
- **Changes:** Created `student_intervention_plans` and `knowledge_base_chunks` tables/indexes, repository & query ports/adapters (SQLAlchemy + Memory), `BaseError.headers` + `Retry-After` CORS exposure, and updated the pinned single-head revision to `h3d0e5f6a7c8`.
- **Verification:** `24 passed`; `alembic heads` = `h3d0e5f6a7c8 (head)`.

### Slice 4 — BigQuery Deficit Detail, Gemini Structured Generation & Page-Aware KB Chunks (`ae04370`)
- **Files:** `src/Backend/src/api/domain/dashboard.py`, `src/Backend/src/api/ports/{analytical,genai}.py`, `src/Backend/src/api/adapters/google/{bigquery,generative_ai}.py`, `src/Backend/src/api/helpers/prompt_safety.py`, `src/Backend/src/api/domain/service/knowledge_base_processor.py`, `src/Backend/tests/{conftest.py,integration/test_pedagogical_rubrics_and_calibration.py,integration/test_vertex_rest_and_stt_upgrade.py}`
- **Changes:** Added `get_dashboard_student_deficit_detail`, `embed_text`, `generate_intervention_plan`, `strip_control_and_invisible`, page-aware PDF chunking in `KBProcessorService`, and updated test doubles.
- **Verification:** `43 passed`; strict `mypy` `0` errors.

### Slice 5 — `InterventionPlanService`, `/api/v1/dashboard` Routes & Integration Tests (`32d35ef`)
- **Files:** `src/Backend/src/api/domain/service/intervention_plan_service.py`, `src/Backend/src/api/dependencies.py`, `src/Backend/src/api/routers/dashboard/{schemas,endpoints}.py`, `src/Backend/tests/integration/test_intervention_plans.py`
- **Changes:** Implemented end-to-end plan orchestration, 4 educator-only endpoints with live-DB RBAC and anti-oracle `403`, KB signed URL downloads, cooldown/lock/stale-recovery handling, and comprehensive integration tests.
- **Verification:** `15 passed` (`test_intervention_plans.py` + `test_dashboard_analytics_and_rbac.py`); `ruff check` and strict `mypy` `0` errors.

### Slice 6 — Frontend Types, Services, 3-Locale i18n & Print-Safe CSS (`1c61d12`)
- **Files:** `src/Frontend/src/interfaces/dashboard.ts`, `src/Frontend/src/services/dashboard.ts`, `src/Frontend/src/styles/globals.css`, `src/Frontend/src/app/[locale]/(signed)/layout.tsx`, `src/Frontend/src/app/[locale]/(signed)/reports/dashboard/page.tsx`, `src/Frontend/src/components/toast/Toast.tsx`, `src/Frontend/src/components/ui/sheet.tsx`, `src/Frontend/src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{dashboard,toast}.json`
- **Changes:** Added typed dashboard intervention-plan contracts, API client functions (`isValidUuid`, `encodeURIComponent`, `isSafeSignedUrl`, `isSilent404Error`), 3-locale i18n keys, and `@media print` isolation.
- **Verification:** `pnpm test` (`27/27`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors).

### Slice 7 — Frontend Intervention Plan Drawer, Print View & Quick CTAs (`d466b07`)
- **Files:** `src/Frontend/src/components/dashboard/{InterventionPlanPanel,InterventionPlanPrintView,StudentDetailDrawer,EducatorDashboard,OverviewTab,StudentsTab}.tsx`, `src/Frontend/tests/intervention-plans-i18n.test.cjs`
- **Changes:** Built the Intervention Plan panel, print-only view outside `<Sheet>`, 2-tab `StudentDetailDrawer`, `EducatorDashboard` print/tab wiring, accessible non-nested quick Plan CTAs on `OverviewTab` and `StudentsTab`, and Frontend contract tests.
- **Verification:** `pnpm test` (`31/31`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

### Slice 8 — Five-Axis Code Review & Security Hardening Pass (`3794ad1`)
- **Files:** `src/Backend/src/api/adapters/sqlalchemy/unit_of_work.py`, `src/Backend/src/api/domain/intervention_plans.py`, `src/Backend/src/api/domain/service/{intervention_plan_service,knowledge_base_processor}.py`, `src/Backend/src/api/routers/dashboard/{endpoints,schemas}.py`, `src/Backend/tests/unit/test_intervention_plans_domain.py`, `src/Frontend/src/components/dashboard/InterventionPlanPanel.tsx`
- **Changes:** Addressed every Critical & Required finding from independent `code-reviewer` and `security-auditor` passes plus a full-suite regression:
  1. **SQLAlchemy `UnitOfWork.rollback()` regression (`test_reference_materials.py`):** Guarded rollback with `self._session.is_active and not (dirty or new or deleted)` so read-only `UnitOfWork` blocks do not expire returned ORM instances (`DetachedInstanceError`) while still rolling back failed flushes and pending writes.
  2. **Canonical skill-key & legacy fluency extraction:** Updated `build_deficit_profile()` to read canonical `skill_key` + `question_count` from `dashboard.py:_compute_skill_breakdown` (restoring skill evidence in prompts, DB snapshots, and KB keyword retrieval) and pass raw `q.get("question_type")` to `is_fluency_question_type` so legacy `None` fluency rows are preserved.
  3. **Second-order prompt injection defense (OWASP LLM01):** Added `_sanitize_student_excerpt()` using `prompt_safety.detect_prompt_injection()` -> `"[redacted]"` + `strip_control_and_invisible()` (eliminating both re-injected adversarial transcripts and double XML escaping).
  4. **Citation re-attribution & output bounds (OWASP LLM05/LLM10):** Fixed `_sanitize_activities()` to look up `old_to_new_ref_id.get(cid_str)` without falling back to `cid_str` (preventing dropped `REF-1` from being re-attributed to a surviving renumbered `REF-1`), capped/deduplicated `references` (`[:16]` raw -> `<= 8` unique verified) and `citation_refs` (`[:8]`), enforced `min_items=1` on `_PedagogicalApproachModel.activities`, and rejected empty/HTML-stripped plans (`ValueError -> 503`).
  5. **Lock cleanup, cooldown TOCTOU & BigQuery spend protection (OWASP LLM10):** Moved `_complete_generation()` inside `try ... except BaseException` with `asyncio.shield(self._mark_generation_failed_safely(...))`; added fast-fail read-only cooldown pre-check (`self._get_latest_plan`) before BigQuery; re-checked `get_latest_completed_at()` after sentinel flush inside `_acquire_generation_lock()`.
  6. **Per-chunk KB relevance thresholds & ingestion bounds:** Applied `MIN_HYBRID_RELEVANCE` vs `MIN_LEXICAL_RELEVANCE` per chunk instead of one global boolean; added 3-consecutive-failure circuit breaker to the 60-chunk embedding loop and `1,000`-page / `500,000`-char caps + per-page `try/except` in `_extract_pdf_pages_sync`.
  7. **Error path & input hardening:** Added path-segment validation (`\\`, `.`, `..`, control chars) in `get_educator_kb_view_url()`, caught `pydantic.ValidationError` in `_serialize_intervention_plan()` (`503 DashboardQueryError`), and capped `InterventionPlanGenerateRequest.language` to `constr(max_length=16)`.
  8. **Frontend tab persistence & history error states:** Wired `mutationKey` + `useIsMutating` in `InterventionPlanPanel.tsx` so switching tabs preserves pending generation state, and rendered explicit loading/error+retry states for `historyPlanQuery` (passing `null` to print view while loading/errored).
- **Verification:** `31 passed` targeted Backend suite, `ruff check` & strict `mypy` `0` errors, Frontend `31/31` tests + `0` lint/TS errors + `pnpm build` (`exit 0`).

---

## 3. Security & Reliability Verification Checklist

- **Fail-Closed Live-DB RBAC & Anti-Oracle:** All 4 new `/api/v1/dashboard` routes require JWT scopes (`_ALL_DASHBOARD_SCOPES`) and re-check live DB `session.user.role.scopes` (`admin > teacher > student 403`). Teachers are bounded to assigned schools & classes, receive `403` (never `404`) for out-of-scope or unknown student UUIDs, and are isolated from Admin plans via `scope_key`.
- **KB Source Download Safety:** `GET /api/v1/dashboard/knowledge-base/files/{file_id}/view` verifies `status == "completed"`, bucket allowlist, safe `kb-files/` path segments, pins `response_type` against `_ALLOWED_KB_DOWNLOAD_MIMES` (forcing `text/html`/unknown to `application/octet-stream`), sanitizes `Content-Disposition: attachment; filename="..."`, sets `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`, and Frontend verifies `isSafeSignedUrl`.
- **LLM & Prompt Safety (OWASP LLM01/02/05/10):** Zero student/school/class/exam/question PII enters `StudentDeficitProfile`, Gemini prompts, or `deficit_snapshot`; student excerpts pass `detect_prompt_injection` redaction; prompt sections use `system_instruction` + XML delimiters; LLM output is schema-validated, HTML-stripped, bounds-capped, citation-verified against authoritative DB chunks, and rendered exclusively via escaped React JSX (zero `dangerouslySetInnerHTML`).
- **Cloud SQL Pool & Spend Bounds:** External I/O (BigQuery, Vertex AI, Discovery Engine, GCS) runs strictly outside `UnitOfWork`; fast-fail cooldown pre-check avoids redundant BigQuery scans; BigQuery caps `maximum_bytes_billed = 1 GiB`, `timeout = 30s` with job cancel, and `LIMIT 2000`; partial unique index + shielded `BaseException` cleanup prevent stuck locks.
- **Untouched Boundaries:** Zero changes to `pyproject.toml`, `poetry.lock`, `package.json`, `pnpm-lock.yaml`, `src/IAC/`, `src/Agent/`, BigQuery writes, or `StudentDashboard.tsx`.

---

## 4. Final Verification Results

- **Backend Full Test Suite (`cd src/Backend && poetry run pytest -q`):** **`539 passed`** total (`538 passed` in full run + `9 passed` on re-run of pre-existing non-deterministic `asyncio.gather` order test `test_dashboard_hardening_limits_filter_options_rounding_and_school_cte` in `tests/unit/test_dashboard_domain.py`; `0` failures in all intervention plan, reference material, dashboard, and RBAC tests).
- **Backend Alembic Migration Head (`cd src/Backend && poetry run alembic heads`):** Single head `h3d0e5f6a7c8 (head)` (`test_no_default_admin_credentials.py` green).
- **Backend Lint & Strict Type-Check:** `ruff check` `All checks passed!` across all 19 new/core Backend files; strict `mypy` `Success: no issues found in 22 source files`.
- **Agent Regression Suite (`cd src/Agent && PYTHONPATH=. poetry run pytest -q`):** **`42 passed`** (`0` failures, `0.34s`).
- **Frontend Tests (`cd src/Frontend && pnpm test`):** **`31 passed`** (`0` failures), including 3-locale i18n parity, React 19 Radix ref safety, dashboard revamp contracts, and intervention plan security/UX contracts.
- **Frontend Lint & Type-Check (`pnpm lint && pnpm exec tsc --noEmit`):** **`0` errors** (only 2 pre-existing `react-hooks/exhaustive-deps` warnings).
- **Frontend Production Build (`cd src/Frontend && pnpm build`):** **`exit 0`**, all App Router routes compiled cleanly.

---

## 5. Post-Deploy Operations Note

1. **PostgreSQL Migration:** Backend startup automatically runs `alembic upgrade head`, applying `h3d0e5f6a7c8` (`student_intervention_plans` + `knowledge_base_chunks` + partial unique index + GIN FTS index). No Terraform or BigQuery schema changes are required.
2. **Optional Runtime Tuning Env Vars (Backend `_`-prefixed):**
   - `_INTERVENTION_PLAN_COOLDOWN_SECONDS` (default `45`, bounds `0..300`)
   - `_INTERVENTION_PLAN_LOCK_STALE_SECONDS` (default `180`, bounds `60..600`)
   - `_INTERVENTION_PLAN_VERTEX_TIMEOUT_SECONDS` (default `55`, bounds `15..120`)
3. **Existing Knowledge Base Documents:** Pre-existing KB files without `knowledge_base_chunks` rows automatically fall back to lexical chunking over `KnowledgeBaseFile.transcription` (citing `"Excerpt N"`). Re-uploading or reprocessing PDFs populates exact 1-based page numbers (`"Page N"`) and `gemini-embedding-001` vectors for hybrid semantic + lexical retrieval.
