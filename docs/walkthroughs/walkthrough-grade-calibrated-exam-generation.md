# Grade-Calibrated Exam Generation, Pedagogical Rubrics CRUD & Multi-Idiom Parity — Implementation Walkthrough

This walkthrough documents the incremental, Test-Driven Development (TDD) implementation of [`docs/specs/spec-grade-calibrated-exam-generation.md`](../specs/spec-grade-calibrated-exam-generation.md) (sourced from [`docs/intents/intent-grade-calibrated-exam-generation.md`](../intents/intent-grade-calibrated-exam-generation.md)) on branch `exam-complexity-idiom-parity`.

---

## 1. Architecture Summary

| Surface | Implemented Behavior |
|---|---|
| **Built-in Rubric Catalog & Persistence** | Static 12-grade × 3-idiom (`pt-BR` BNCC, `en-US` Common Core/phonics, `es-ES` Spanish literacy) catalog (`api/domain/pedagogical_rubrics.py`) overlaid by sparse PostgreSQL overrides in `pedagogical_rubrics` and singleton `platform_settings.default_language` (`pt-BR` default), migrated via Alembic revision `e4a7c2b91f30` (reusing existing `"grades"` ENUM with `create_type=False`). |
| **Admin Rubrics & Idiom API** | Admin-only (`Security(auth.get_token, scopes=["admin"])`) routes under `/api/v1/pedagogical-rubrics`: `GET/PUT /settings`, `GET /`, `GET/PUT/DELETE /{grade}` with atomic PostgreSQL `ON CONFLICT DO UPDATE`, active HTML/script rejection (`422`), `20 <= min <= max <= 1000` validation, and idempotent reset-to-default requiring `?language`. |
| **Calibrated Gemini Pipeline** | All 4 `/api/v1/processor/generate_*` endpoints require `grade: models.Grades` (`422` when missing/invalid). `GenerativeAI` appends `<pedagogical_rubric>` after existing `user_parts` (subordinate to `_DATA_ONLY_POLICY` + `responseSchema`), enforces word-count bounds on `generate_text`, dynamically targets `default_language` across all 6 methods, and localizes `get_exam_feedback` metric labels and `prompt_safety.py` fallbacks across `pt-BR`/`en-US`/`es-ES`. `evaluate_test` (`_handle`) and `get_exam_feedback` (`get_user_exam`) perform live DB lookups outside open `UnitOfWork` blocks. |
| **Multi-Idiom STT, KB, Phonemes & Scoring** | `SpeechToTextV2` and `SpeechToTextV2Chirp` (including `KBProcessorService`) resolve `default_language` dynamically and match GCP recognizers by both `model` and `language_codes`. `phonemes.py` maps `pt-BR -> pt-br`, `en-US -> en-us`, `es-ES -> es`; `process_result.py` strips Spanish `¡`/`¿` punctuation; `util.py` guards non-ASCII digits/unknown locales and preserves valid English short words (`a`, `I`, `as`) in `clear_spelling_words`. |
| **Frontend `api.ts` & Grade-First Authoring** | Fixed `api.ts` 401 refresh (`PUT` support, `config.params` forwarding, returning the retried `AxiosResponse`). Fixed `'3ª Ano'` -> `'3º Ano'` in `enums.ts`. Reordered `FormCreateExam` / `FormEditExam` to render `grade` above `questions` using all 12 canonical `ENUM_GRADE_OPTIONS`, defaulted Create `grade` to `""`, gated question addition and all 4 AI generators on a selected grade via `useWatch`, added user-initiated grade-change warnings, wrapped `UserExams` in `ExamFormHandler`, and forwarded `grade` on all 4 generation calls. |
| **Frontend Admin Rubrics CRUD** | New `/[locale]/admin/pedagogical-rubrics` page + Admin sidebar menu item with RBAC guard (`SCOPE_ADMIN`), Global Platform Idiom selector, view-language tabs (`pt-BR`, `en-US`, `es-ES`), 12-grade status table (`Built-in Default` / `Customized`), wide scrollable Edit Sheet with Zod validation using parameterless root i18n keys, and one-click `Reset to Default` — localized across `en-US`, `pt-BR`, and `es-ES`. |

---

## 2. Incremental TDD Slices (`exam-complexity-idiom-parity`)

Each slice followed **RED -> GREEN -> VERIFY -> COMMIT** with isolated atomic commits:

### Docs Baseline (`343445b`)
- **Files:** `AGENTS.md`, `docs/intents/intent-grade-calibrated-exam-generation.md`, `docs/specs/spec-grade-calibrated-exam-generation.md`
- **Summary:** Authored repo conventions, source-verified intent, and doubt-verified specification (reconciling 24 findings across Backend and Frontend before modifying code).

### Slice 1 — Characterization Tests Pinning Baseline Behavior (`b28f943`)
- **Files:** `src/Backend/tests/integration/test_pedagogical_rubrics_and_calibration.py`
- **Changes:** Pinned pre-change behavior of processor `generate_*` routes, `GenerativeAI` prompt/fallback shapes, `util.convert_number_to_written_text`, and `process_result.get_right_count_user_result`.
- **Verification:** `3 passed`; `ruff` and strict `mypy` `0` errors.

### Slice 2 — Built-in 12×3 Rubric Catalog, Models, Migration, Adapters & Admin CRUD API (`7116d7d`)
- **Files:** `src/Backend/src/api/domain/pedagogical_rubrics.py`, `src/Backend/src/api/models/pedagogical_rubric.py`, `src/Backend/migrations/versions/2026_12_12_112000-e4a7c2b91f30_add_pedagogical_rubrics_and_platform_settings.py`, `src/Backend/src/api/ports/pedagogical_rubric.py`, `src/Backend/src/api/adapters/sqlalchemy/pedagogical_rubric.py`, `src/Backend/src/api/routers/pedagogical_rubrics/{__init__,schemas,endpoints}.py`, plus DI/router wiring (`models/__init__.py`, `ports/__init__.py`, `ports/unit_of_work.py`, `adapters/sqlalchemy/unit_of_work.py`, `dependencies.py`, `routers/__init__.py`, `factory.py`) and integration tests.
- **TDD Cycle:**
  - **Red:** Added tests asserting 36 built-in `(grade, language)` defaults, admin-only RBAC (`403` unauthenticated, `401` non-admin), `/settings` lifecycle, and `/pedagogical-rubrics` CRUD + HTML/`min > max`/missing-`?language` `422` validation.
  - **Green:** Implemented models (`MappedAsDataclass`-safe `PlatformSetting.updated_at`), single-head migration (`down_revision="c9f4e2a1b7d3"`, never dropping `"grades"`), Core `ON CONFLICT DO UPDATE` adapter explicitly setting `id`/`created_at`/`updated_at`, and router registering `/settings` before `/{grade}`.
- **Verification:** `7 passed`; `ruff` and strict `mypy` `0` errors on all 8 new files.

### Slice 3 — Calibrated Gemini Generation, Evaluation, Feedback & Localized Prompt Safety (`f42a019`)
- **Files:** `src/Backend/src/api/helpers/prompt_safety.py`, `src/Backend/src/api/ports/genai.py`, `src/Backend/src/api/adapters/google/generative_ai.py`, `src/Backend/src/api/routers/processor/{schemas,endpoints}.py`, `src/Backend/src/api/routers/exams/endpoints.py`, `src/Backend/tests/conftest.py`, `src/Backend/tests/integration/{test_pedagogical_rubrics_and_calibration,test_vertex_rest_and_stt_upgrade,test_prompt_injection_evaluate_test}.py`
- **TDD Cycle:**
  - **Red:** Added tests verifying required `grade` (`422` on omission/invalid value across all 4 `generate_*` endpoints), `1º Ano` vs. `3ª Série` `<pedagogical_rubric>` differentiation & word-count bounds, empty `subject` handling, multi-idiom language directives and localized feedback labels/fallbacks, `<pedagogical_rubric>` breakout detection, and preserved `(None, None)` transient Vertex AI fallback.
  - **Green:** Wired rubric/language resolution across processor generation, Pub/Sub `_handle` (with `pending_euq.exam is None` guard), and `get_user_exam` (strictly outside open `UnitOfWork`); updated `prompt_safety.py`, `generative_ai.py`, and `MockGenAI` return shapes in `conftest.py`.
- **Verification:** `99 passed` across all 4 affected integration test files; `0` new `ruff`/`mypy` diagnostics.

### Slice 4 — Multi-Idiom Cloud STT v2, KB STT, `espeak` Phonemes & Scoring (`7de1026`)
- **Files:** `src/Backend/src/api/adapters/google/speech_to_text_v2.py`, `src/Backend/src/api/dependencies.py`, `src/Backend/src/api/domain/service/{knowledge_base_processor,phonemes,process_result}.py`, `src/Backend/src/api/helpers/util.py`, `src/Backend/src/api/routers/processor/endpoints.py`, `src/Backend/tests/integration/{test_pedagogical_rubrics_and_calibration,test_vertex_rest_and_stt_upgrade,test_gcp_credentials_selection,test_pubsub_push_auth_and_integrity,test_no_default_admin_credentials}.py`
- **TDD Cycle:**
  - **Red:** Added tests verifying `SpeechToTextV2`/`SpeechToTextV2Chirp` never reuse a `pt-BR` recognizer for `en-US`/`es-ES`, `KBProcessorService` forwards `default_language` to `get_speech_to_text`, `resolve_espeak_language` maps `pt-BR`/`en-US`/`es-ES` -> `pt-br`/`en-us`/`es`, Spanish `¿`/`¡` stripping, English `clear_spelling_words` preserving `"a"`/`"as"`, and ASCII/unknown-locale guards in `convert_number_to_written_text`.
  - **Green:** Implemented recognizer `language_codes` matching, `KBProcessorService` platform-language injection, `espeak` mapping, punctuation/spelling updates, adapted existing STT/scoring test stubs, and updated single-head Alembic assertion in `test_no_default_admin_credentials.py` to `e4a7c2b91f30`.
- **Verification:** `51 passed` targeted (`471 passed` full Backend suite); `ruff` and strict `mypy` `0` errors on clean files.

### Slice 5 — Frontend `api.ts` 401 Retry Fix & Grade-First Exam Authoring (`29227e8`)
- **Files:** `src/Frontend/src/api/api.ts`, `src/Frontend/src/constants/enums.ts`, `src/Frontend/src/services/questions.ts`, `src/Frontend/src/forms/exam/{schema,FormCreateExam,FormEditExam,FormQuestions}.tsx`, `src/Frontend/src/context/questions.tsx`, `src/Frontend/src/components/visors/QuestionsEditor.tsx`, `src/Frontend/src/components/text-editor/TextEditor.tsx`, `src/Frontend/src/components/{exams/Exams,user-exams/UserExams}.tsx`, `src/Frontend/src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{form,text-editor,toast}.json`, `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`
- **TDD Cycle:**
  - **Red:** Created `tests/pedagogical-rubrics-i18n.test.cjs` asserting `THIRD_ELEMENTARY_SCHOOL = '3º Ano'`, `api.ts` `PUT`/params/response retry handling, and all new exam i18n keys across 3 locales. Confirmed `3 failed`.
  - **Green:** Fixed `api.ts` 401 refresh, fixed `'3º Ano'` enum typo, switched exam grade `<Select>` from paginated `getSeries()` to canonical 12-item `ENUM_GRADE_OPTIONS`, tightened Zod grade validation, reordered `grade` above `questions` with empty `""` Create default, gated question creation & all 4 AI generators via `useWatch`, added user-initiated grade-change warning toast + inline banner, fixed `questions.tsx` live `getValues()`/word-list indexing/error toasts, wrapped `UserExams` in `<ExamFormHandler key={options.mode}>`, and localized all keys across `en-US`, `pt-BR`, and `es-ES`.
- **Verification:** `pnpm test` (`7/7`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

### Slice 6 — Frontend Admin Pedagogical Rubrics & Global Idiom CRUD (`24493eb`)
- **Files:** `src/Frontend/src/constants/endpoints.ts`, `src/Frontend/src/interfaces/pedagogical-rubric.ts`, `src/Frontend/src/services/pedagogical-rubrics.ts`, `src/Frontend/src/forms/pedagogical-rubric/schema.ts`, `src/Frontend/src/components/pedagogical-rubrics/{PedagogicalRubrics,FormPedagogicalRubric}.tsx`, `src/Frontend/src/app/[locale]/(signed)/admin/pedagogical-rubrics/page.tsx`, `src/Frontend/src/components/{index.ts,menu/Menu.tsx}`, `src/Frontend/src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{common,toast}.json`, `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`
- **TDD Cycle:**
  - **Red:** Extended `tests/pedagogical-rubrics-i18n.test.cjs` asserting new endpoints, admin route file, and full 3-locale parity + parameterless Zod error messages for all rubric UI and toast keys. Confirmed `1 failed`.
  - **Green:** Built `/[locale]/admin/pedagogical-rubrics` with `SCOPE_ADMIN` RBAC guard (`enabled: isAdmin`, `retry: false`), Global Platform Idiom card, view-language tabs (`pt-BR`, `en-US`, `es-ES`) with active badge, 12-grade table, wide scrollable Edit Sheet (`sm:max-w-2xl`) with Zod validation & TanStack Query v5 mutations invalidating `['pedagogical-rubrics']`, quick + in-sheet `Reset to Default`, explicit light/dark foreground classes, and sidebar menu entry (`order: 12`).
- **Verification:** `pnpm test` (`8/8`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`, route `/[locale]/admin/pedagogical-rubrics` compiled at `5.85 kB`).

---

## 3. Security & Reliability Verification Checklist

- **Admin-only RBAC:** Every `/api/v1/pedagogical-rubrics` route requires `fastapi.Security(auth.get_token, scopes=["admin"])`; verified `403` without credentials and `401` for non-admin scopes. Frontend page enforces `hasScopePermission([SCOPE_ADMIN])` and disables queries (`enabled: isAdmin`, `retry: false`) for non-admins.
- **Prompt Injection & XSS Defense:** `<pedagogical_rubric>` is appended inside `user_parts` as calibration data explicitly subordinate to `_DATA_ONLY_POLICY` + `responseSchema`; student transcripts attempting `<pedagogical_rubric>` tag breakout are caught by `detect_prompt_injection`; rubric write schemas reject `<script>` / active HTML (`422`) and sanitize control characters.
- **Database Pool & Transaction Safety:** All live rubric/language lookups (`get_user_exam`, `process`) execute via `SessionFactory` strictly outside open `UnitOfWork` transactions to protect the bounded 4-connection Cloud SQL pool (`_DB_POOL_SIZE=2`, `_DB_MAX_OVERFLOW=2`).
- **Untouched Scope Boundaries:** `exams`/`questions`/`exams_users`/`exams_users_questions`/`groups`/`organizations`/`series` schemas, Pub/Sub payload schemas, `src/Agent/`, `src/IAC/`, `src/Backend/src/api/adapters/google/themes/*.txt`, and `@radix-ui` `pnpm.overrides` remain untouched.

---

## 4. Final Verification Results

- **Backend Full Test Suite (`cd src/Backend && poetry run pytest -q`):** **`471 passed`** (`0` failures, `92.76s`).
- **Backend `ruff check` & `mypy --strict`** across all 11 new/clean files (`domain/pedagogical_rubrics.py`, `models/pedagogical_rubric.py`, `ports/pedagogical_rubric.py`, `adapters/sqlalchemy/pedagogical_rubric.py`, `routers/pedagogical_rubrics/{schemas,endpoints}.py`, `helpers/prompt_safety.py`, `domain/service/{phonemes,process_result}.py`, `helpers/util.py`, `tests/integration/test_pedagogical_rubrics_and_calibration.py`): **`All checks passed!`** and **`Success: no issues found in 11 source files`**.
- **Frontend Tests (`cd src/Frontend && pnpm test`):** **`8 passed`** (`0` failures), including React 19 `@radix-ui` ref safety, `enums.ts` `'3º Ano'`, `api.ts` 401 refresh contract, and 3-locale i18n key parity.
- **Frontend Lint (`pnpm lint`):** **`0` errors** (only 2 pre-existing `react-hooks/exhaustive-deps` warnings in untouched `Menu.tsx` / `MicrophoneTester.tsx`).
- **Frontend Type-Check (`pnpm exec tsc --noEmit`):** **`0` errors**.
- **Frontend Production Build (`pnpm build`):** **`exit 0`**, all App Router pages compiled cleanly including `/[locale]/admin/pedagogical-rubrics`.

---

## 5. Post-Deploy Manual Checks (Staging / Production)

1. **Docker `espeak` Voice Verification:** Build the Backend Docker image and run `phonemize --list-languages --backend espeak` inside the container to verify `pt-br`, `en-us`, and `es` voices are installed.
2. **Staging Multi-Idiom Cloud STT v2 Smoke Test:** Switch the Global Platform Idiom to `en-US` and `es-ES` in `/admin/pedagogical-rubrics` and submit sample word and phrase recordings to verify live `chirp_3` (`us`) and `latest_long` (`global`) recognizer creation and word-time offsets.
3. **Staging Live `gemini-4-hydrogen` Calibration Check:** Create sample `1º Ano` and `3ª Série` exams across `pt-BR`, `en-US`, and `es-ES` to validate age-appropriate lexical/syntactic differentiation and confirm custom rubric text cannot override system safety constraints.

---

## 6. Post-Implementation Code Review & Security Hardening

A dual five-axis code review (`code-review-and-quality`) and STRIDE/OWASP audit (`security-and-hardening`) over `origin/main..HEAD` caught and resolved two critical functional defects and multiple input-limit/error-path hardening gaps in two focused ~100-net-line commits:

- **`bd2f122` — Backend security limits, error paths & `en-US`/`es-ES` prompt parity (+93 net production lines):**
  - Removed contradictory `"em português brasileiro"` and `"desafiadora"` phrases from all 4 `GenerativeAI.generate_question` prompt helpers (`generative_ai.py:1342-1388`), fixed the `"Modulate"` typo (`L615`), validated `_build_pedagogical_rubric_xml` sections, and collapsed newlines in single-line rubric metadata fields.
  - Hardened `prompt_safety.py`: fixed `_DANGEROUS_URI_SCHEME_RE` (`data:text/html,` / `image/svg+xml` / `text/javascript`), stripped all Unicode `Cf`/`Cs`/`Zl`/`Zp`/invisible fillers (including NFKC-decomposed Hangul fillers `\u115f`/`\u1160`), tightened `contains_dangerous_markup` against all HTML tags / `on*=` handlers / tab-split URI schemes, added `subject`/`response_status`/`requested_count`/`user`/`model`/`developer` to XML breakout detection, and made fallback locale lookup case-insensitive.
  - Hardened `pedagogical_rubrics/schemas.py` & `endpoints.py`: added pre-NFKC raw length ceiling (`4000`), rejected `detect_prompt_injection` on persisted rubrics, collapsed newlines in single-line metadata fields, and logged admin `actor_session_id` on mutations.
  - Hardened `processor/schemas.py` & `endpoints.py` (`text_data <= 12000`, `user_input <= 4000`, whitespace-only rejection, `X-Content-Type-Options: nosniff` on `generate_text`) and validated `language` against `SupportedLanguage` in `SpeechToTextV2` / `SpeechToTextV2Chirp`.
  - **Verified:** `77 passed` across rubric/calibration, prompt-injection, Vertex REST/STT, and GCP credentials suites; `ruff` and strict `mypy` `0` errors.
- **`b9bacdc` — Frontend rubric contract parity & `api.ts` 401 retry loop guard (+95 net production lines):**
  - Aligned `interfaces/pedagogical-rubric.ts`, `forms/pedagogical-rubric/schema.ts` (matching Backend limits `300/50/150/1500/2000`), `PedagogicalRubrics.tsx`, `FormPedagogicalRubric.tsx`, and 3-locale `common.json` keys to Backend's canonical `PedagogicalRubricGet` / `PedagogicalRubricUpsert` contract (`curriculum_reference`, `age_range`, `reading_stage`, `words_guidelines`, `complex_words_guidelines`, `text_guidelines`, `target_text_word_count_min/max`, `question_guidelines`, `evaluation_and_feedback_guidelines`).
  - Hardened `api.ts` 401 refresh with `_retry` loop guard, `ENDPOINT_AUTH_TOKEN` exclusion, header preservation across retried mutations, `try/catch` around `JSON.parse(cookiedUser)`, `typeof window` guard, and `unwrapData` empty-response guard in `services/pedagogical-rubrics.ts`.
  - Keyed `FormEditExam` `useQuery` and `ExamFormHandler` by exam `id` (passed from `Exams.tsx` / `UserExams.tsx`) and allowed empty `subject` for `QuestionType.Phrases` in `TextEditor.tsx`.
  - Added Backend↔Frontend contract-parity and `_retry` regression tests in `tests/pedagogical-rubrics-i18n.test.cjs`.
  - **Verified:** `pnpm test` (`9/9`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

