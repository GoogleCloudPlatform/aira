# Intent: Grade-Calibrated Exam Generation, Evaluation, & Multi-Idiom Pedagogical Rubrics

**Status:** Confirmed, Source-Reconciled & Doubt-Verified  
**Date:** 2026-12-12

## Detected Stack & Locked Versions

- **Backend (`src/Backend/pyproject.toml`, `src/Backend/poetry.lock`, `src/Backend/mypy.ini`):** Python `>=3.11,<3.14`, `fastapi` `0.115.6` (`^0.115.0`), `fastapi-injector` `0.6.2` (`^0.6.0`), `injector` `0.20.1` (`^0.20.1`), **Pydantic v1** `1.10.19` (`^1.10.9`), `sqlalchemy` `2.0.37` (`^2.0.25`, async + `MappedAsDataclass`), `alembic` `1.14.0` (`^1.13.1`), `httpx` `0.27.2` (`^0.27.0`), `google-auth` `2.37.0` (`^2.22.0`), `google-cloud-speech` `2.29.0` (`^2.21.0`), `phonemizer` `3.3.0` (`^3.2.1`, `espeak` backend in `python:3.11-slim-bookworm`), `pytest` `8.3.4`, `pytest-asyncio` `0.23.8` (`asyncio_mode = "strict"`), `ruff` `0.4.10`, `mypy` `1.13.0` (`strict = true`).
  - Existing exam & grade models: `src/api/models/groups.py` (`Grades` `StrEnum` with 12 Brazilian grades: `1º Ano`–`9º Ano`, `1ª Série`–`3ª Série`; PostgreSQL ENUM type name `grades` storing member names `'FIRST_FUND'`..`'THIRD_HS'` per `migrations/versions/2023_05_30_173335-09bcd5ecbf1d_moving_grade_to_enum.py:21-37`), `src/api/models/exams.py` (`Exam.grade` as PostgreSQL `ENUM(Grades)`, `QuestionType` with 8 types, `QuestionTheme` with 3 themes, `ExamUserQuestion.exam` joined relationship at `L241-246`), `src/api/models/series.py` (`Series` table).
  - Existing Gemini generation & evaluation surface: `src/api/ports/genai.py`, `src/api/adapters/google/generative_ai.py` (`generate_words`, `generate_text`, `generate_multiple_choice`, `generate_question`, `evaluate_test`, `get_exam_feedback`), `src/api/routers/processor/endpoints.py` (`L350-416`, `L653-728`), `src/api/routers/processor/schemas.py` (`L202-270`), `src/api/routers/exams/endpoints.py` (`L178-233`), `src/api/helpers/prompt_safety.py`.
  - Existing STT & phonetic scoring surface: `src/api/adapters/google/speech_to_text_v2.py` (`SpeechToTextV2`, `SpeechToTextV2Chirp`), `src/api/dependencies.py` (`get_speech_to_text`), `src/api/domain/service/phonemes.py` (`phonemize_data_list`), `src/api/domain/service/process_result.py`, `src/api/helpers/util.py` (`convert_number_to_written_text` — already contains `pt-BR`, `en-US`, and `es-ES` digit dictionaries at `L98-135`).
- **Frontend (`src/Frontend/package.json`):** `next` `15.5.29` (App Router, async `params` / `cookies()`), `react` `^18` (Next bundles React 19 internally), TypeScript `^5`, Tailwind `^3.4.3`, `next-intl` `^3.26.5` (`en-US`, `pt-BR`, `es-ES` registered in `src/libs/i18n/i18n-config.ts`), `react-hook-form` `^7.51.0`, `zod` `^3.22.4`, `@tanstack/react-query` `^5.28.6`, `@radix-ui/react-select` `^2.0.0`, `react-toastify` `^10.0.4`, `pnpm@9.0.2`.
  - Existing exam authoring surface: `src/forms/exam/{FormCreateExam,FormEditExam,FormQuestions,schema}.tsx/.ts`, `src/context/questions.tsx`, `src/components/visors/QuestionsEditor.tsx`, `src/components/text-editor/TextEditor.tsx`, `src/services/questions.ts`, `src/constants/{endpoints,enums}.ts`.
  - Existing admin CRUD routes: `src/app/[locale]/(signed)/admin/{exams,groups,knowledge-base,locations,organizations,series,shifts,users}/` (client components wrapped in `<Suspense>` + `<ErrorBoundary>` under `app/[locale]/layout.tsx` which already awaits `params: Promise<{ locale: string }>`).

## Background & Motivation

Currently, when administrators author an exam in AIRA and use Gemini to generate words, reference texts, or comprehension/logic questions, **no target grade is passed to the model**:

1. **Uncalibrated Prompts:** `generate_words`, `generate_text`, `generate_multiple_choice`, and `generate_question` in `src/Backend/src/api/adapters/google/generative_ai.py` hardcode one-size-fits-all assumptions (e.g., `"alunos em fase inicial"`, `"cerca de 140 palavras"`, `"jovens em processo de alfabetização"`), producing identical complexity whether the exam targets `1º Ano` or `3ª Série`.
2. **Questions Before Grade in the UI:** In `FormCreateExam.tsx`, `FormEditExam.tsx`, and `schema.ts`, `questions` appears **before** `grade`, and `grade` silently defaults to `"3ª Série"` (`THIRD_HIGH_SCHOOL`), encouraging admins to generate content before choosing the target audience. Furthermore, `src/context/questions.tsx:83` reads `grade` via non-reactive `form.getValues()`.
3. **Uncalibrated Evaluation & Feedback:** `evaluate_test` and `get_exam_feedback` do not receive `exam.grade`, so grading strictness and motivational feedback tone are not adapted to the student's grade level.
4. **Hardcoded `pt-BR` Across AI & Audio Processing:** All Gemini prompts, `prompt_safety.py` fallback strings, Cloud Speech-to-Text (`SpeechToTextV2` / `SpeechToTextV2Chirp`), and `phonemizer` (`espeak`) default strictly to Portuguese (`pt-BR`), even though the platform UI supports `pt-BR`, `en-US`, and `es-ES` and `helpers/util.py` already has digit dictionaries for all 3 locales.
5. **No Way for Institutions to Tune Pedagogical Criteria:** Educational institutions cannot inspect or adjust the pedagogical calibration rubrics used by Gemini without modifying source code and redeploying.

## Confirmed Statement of Intent (Source-Reconciled)

### 1. Grade-First Exam Authoring UX (`src/Frontend`)
- **Reorder & Require Explicit Grade First:**
  - Move the `grade` selector **above** `questions` in both `FormCreateExam.tsx` and `FormEditExam.tsx` (matching key order in `SchemaCreateExamDefaultValues` / `SchemaEditExamDefaultValues`).
  - On exam creation (`SchemaCreateExamDefaultValues` and `QuestionsProvider`), remove the silent `THIRD_HIGH_SCHOOL` default so `grade` starts as `""` (empty string) with a clear localized placeholder. Remove the `data.grade || "5º Ano"` fallback in `FormEditExam.tsx:79`.
  - Follow `@radix-ui/react-select` controlled empty-value semantics: pass `value={field.value || ""}` on `<Select>` so an empty string displays `<SelectValue placeholder="..." />` cleanly on mount and after `form.reset(...)`, and **never** render a `<SelectItem value="">` (which throws a Radix runtime error).
  - Use `useWatch({ control: form.control, name: "grade" })` (from `react-hook-form` v7) for reactive UI gating — blocking adding questions and invoking any Gemini generation action until a non-empty `grade` is selected, with a localized helper message guiding the admin to choose the grade first.
- **Changing Grade After Questions Exist:**
  - Allow admins to change `grade` in Create or Edit even after questions have already been added or generated.
  - When `grade` changes while `questions.length > 0`, display a clear inline warning/toast stating that existing questions were authored for a different grade; apply the newly selected `grade` to all subsequent AI generations and regenerations.
- **Pass Live Grade on Every Generation Request:**
  - Inside `src/context/questions.tsx` generation callbacks (`generateWordsQuestion`, `generateTextQuestion`, `generateMultipleChoiceQuestion`, `generateQuestions`), read the latest grade via `form.getValues("grade")` at call time (avoiding stale closure values from non-reactive destructuring at `L83`) and pass it to `src/services/questions.ts`.
  - Update `src/services/questions.ts` to transmit `grade` on all 4 endpoints (`POST` JSON body for `generate_words`, `generate_multiple_choice`, `generate_question`; URL query parameter for `GET /processor/generate_text?subject=...&grade=...`).
- **Preserve Word-List Caps & Fix Grade Constant Typo:**
  - Keep the existing `schema.ts` word-list validation caps fixed at **60 words** for `WORDS` (Q1) and **40 words** for `COMPLEX_WORDS` (Q2).
  - Fix the pre-existing typo in `src/Frontend/src/constants/enums.ts:5` (`THIRD_ELEMENTARY_SCHOOL = '3ª Ano'` → `'3º Ano'`) and bind both `FormCreateExam` and `FormEditExam` grade `<Select>` dropdowns to the canonical 12-item `ENUM_GRADE_OPTIONS` (instead of paginated `getSeries()`, which truncates to 10 items and shares `usePaginationStore` with the Exams search bar).

### 2. Platform-Wide Idiom Setting (`pt-BR` | `en-US` | `es-ES`)
- **Persisted Global Idiom:**
  - Persist a platform-wide `default_language` setting in PostgreSQL (`pt-BR`, `en-US`, or `es-ES`, defaulting to `pt-BR` when no row exists) in a dedicated singleton `platform_settings` table (`id` integer primary key constrained by `CHECK (id = 1)`, `default_language VARCHAR(10)` constrained by `CHECK (default_language IN ('pt-BR', 'en-US', 'es-ES'))`, `updated_at`), written atomically via SQLAlchemy `2.0` `sqlalchemy.dialects.postgresql.insert(...).on_conflict_do_update(...)`.
  - Expose admin-only `GET` and `PUT` endpoints (`Security(auth.get_token, scopes=["admin"])`) and render the global idiom selector directly inside the **Pedagogical Rubrics** Admin page so administrators manage language and rubrics in one place.
- **Dynamic End-to-End Language Alignment:**
  - **Gemini Output Language:** All 6 Gemini flows (`generate_words`, `generate_text`, `generate_multiple_choice`, `generate_question`, `evaluate_test`, `get_exam_feedback`) dynamically generate content, evaluations, and feedback in the institution's active `default_language` — never hardcoding `pt-BR`.
  - **Prompt-Safety Fallbacks:** Localize fallback evaluation messages in `src/Backend/src/api/helpers/prompt_safety.py` (injection detected, empty answer, echoed question, generic evaluation fallback) across `pt-BR`, `en-US`, and `es-ES` via language-aware helper lookup while retaining existing `pt-BR` module constants for backward compatibility.
  - **Cloud Speech-to-Text (`SpeechToTextV2` & `SpeechToTextV2Chirp`):**
    - Pass the active `default_language` (`pt-BR` / `en-US` / `es-ES`) through `dependencies.get_speech_to_text(version, settings, storage, language=...)` into `SpeechToTextV2`, `SpeechToTextV2Chirp`, and `SpeechToText` (v1) across both exam audio processing (`processor/endpoints.py`) and Knowledge Base audio/video processing (`KBProcessorService`).
    - **Fix recognizer discovery & caching in `speech_to_text_v2.py`:** Both `SpeechToTextV2._get_recognizer` (`L92-98`) and `SpeechToTextV2Chirp._get_recognizer` (`L373-376`) MUST match an existing recognizer only when **`recognizer.model == model_type` AND `language in recognizer.language_codes`** (and only populate `_RECOGNIZER_CACHE` for `(project_id, region, lang, recognizer.model)` where `lang in recognizer.language_codes`), creating a dedicated recognizer with `language_codes=[language]` if none exists.
    - Keep `SpeechToTextV2` (`latest_long`/`latest_short` on `global`) and `SpeechToTextV2Chirp` (`chirp_3` on `us` multi-region) on their verified endpoints — official Google Cloud docs confirm all three locales (`pt-BR`, `en-US`, `es-ES`) are supported on both model families.
  - **Phonetic & Number Normalization (`process_result.py`, `phonemes.py`, `util.py`):**
    - Wire `default_language` into `process_result.get_right_count_user_result(...)` and `phonemes.phonemize_data_list(...)`, mapping AIRA BCP-47 locales explicitly to `espeak` voice codes: `{"pt-BR": "pt-br", "en-US": "en-us", "es-ES": "es"}` (note: eSpeak uses `"es"`, not `"es-es"`).
    - `helpers/util.py:98-147` (`convert_number_to_written_text`) already defines digit maps for `pt-BR`, `en-US`, and `es-ES` and `SpeechToTextV2.process` (`L210`) already passes `self.language`; ensure `SpeechToTextV2Chirp.process` and any other callers also pass `self.language` safely with a fallback to `word` if an unknown language key is ever encountered.

### 3. Built-in Multi-Idiom Pedagogical Rubrics + Admin CRUD
- **Keying & Built-in Defaults:**
  - Key pedagogical rubrics by **`(grade, language)`**, covering all **12 `models.Grades`** (`1º Ano`–`9º Ano`, `1ª Série`–`3ª Série`) × **3 supported idioms** (`pt-BR`, `en-US`, `es-ES`).
  - Ship rich, built-in default rubrics in a dedicated Backend domain/catalog module:
    - **`pt-BR`:** Aligned to Brazilian **BNCC** literacy and reading-fluency progression (fine-grained year-by-year progression across `1º`–`5º Ano`, progressive complexity across `6º`–`9º Ano` and `1ª`–`3ª Série`).
    - **`en-US`:** Phonics / Science-of-Reading and Common-Core-aligned progression (CVC/sight words through multi-syllabic morphology, inferential comprehension, and analytical prompts).
    - **`es-ES`:** Spanish literacy & orthographic progression (direct CV syllables, digraphs `ch`/`ll`/`rr`/`ñ`, diphthongs, accentuation, through analytical comprehension).
  - Switching the platform `default_language` automatically loads the matching language's defaults and isolates custom overrides per `(grade, language)`.
- **Structured Rubric Schema (One Record per `(grade, language)`):**
  - `grade: models.Grades` (reusing the existing PostgreSQL `grades` ENUM with **`create_type=False`** in both the ORM model and Alembic migration so `alembic upgrade head` never hits `DuplicateObjectError`!)
  - `language: SupportedLanguage` (`pt-BR` | `en-US` | `es-ES`, stored as `VARCHAR(10)` with a PostgreSQL `CHECK` constraint rather than a new PostgreSQL `ENUM` so future locales never require `ALTER TYPE` locks)
  - `curriculum_reference: str` (bounded max length, e.g., ≤ 300 chars)
  - `age_range: str` (e.g., ≤ 50 chars)
  - `reading_stage: str` (e.g., ≤ 150 chars)
  - `words_guidelines: str` (bounded, e.g., ≤ 1500 chars)
  - `complex_words_guidelines: str` (bounded, e.g., ≤ 1500 chars)
  - `text_guidelines: str` (bounded, e.g., ≤ 1500 chars)
  - `target_text_word_count_min: int` & `target_text_word_count_max: int` (Pydantic v1 `Field(ge=20, le=1000)` + `@pydantic.root_validator` enforcing `min <= max`, plus DB `CHECK (target_text_word_count_min <= target_text_word_count_max)`)
  - `question_guidelines: str` (bounded, e.g., ≤ 2000 chars — covers `MULTIPLE_CHOICE`, `UNDERSTANDING_CHECK`, `LOGICAL_SITUATIONS`, `SHORT_EXPLANATIONS`, `SPECIFIC_KNOWLEDGE`)
  - `evaluation_and_feedback_guidelines: str` (bounded, e.g., ≤ 1500 chars — covers `evaluate_test` and `get_exam_feedback`)
  - Response metadata: `is_customized: bool`, `updated_at: datetime | None`
  - **SQLAlchemy `MappedAsDataclass` ordering:** Declare all required columns before columns with defaults on the ORM model (inheriting `db.Base, db.DefaultColumns`), with `UniqueConstraint("grade", "language", name="uq_pedagogical_rubric_grade_language")`.
- **Global Platform-Level Scoping & Override Semantics:**
  - Rubrics are global to the deploying institution (no `organization_id` added to `Exam` or `pedagogical_rubrics`).
  - Table `pedagogical_rubrics` stores only customized overrides; when no override row exists for `(grade, language)`, the resolver returns the built-in default from code. Resetting to default deletes the override row.
- **Dedicated Admin CRUD (Backend + Frontend):**
  - **Backend (`/api/v1/pedagogical-rubrics`, `scopes=["admin"]`):** Follows the canonical Hexagonal + CQRS-lite `shifts` slice (`models` → Alembic migration in `migrations/versions/` → `ports` → `adapters/sqlalchemy` → `UnitOfWork` → `dependencies.py` → `routers` → `factory.py`).
    - **Critical FastAPI route order (verified against FastAPI `0.115.6` docs & `TestClient`):** Register static `/settings` routes **before** dynamic `/{grade}` routes so `/api/v1/pedagogical-rubrics/settings` is never captured as `grade="settings"`:
      - `GET /api/v1/pedagogical-rubrics/settings` — returns current `default_language`.
      - `PUT /api/v1/pedagogical-rubrics/settings` — upserts `default_language` (`pt-BR` | `en-US` | `es-ES`).
      - `GET /api/v1/pedagogical-rubrics?language=...` — lists all 12 grades merged with active overrides (`is_customized`) for the requested (or active platform) language.
      - `GET /api/v1/pedagogical-rubrics/{grade}?language=...` — returns the effective rubric for `(grade, language)`.
      - `PUT /api/v1/pedagogical-rubrics/{grade}` — atomic upsert (`postgresql.insert(...).on_conflict_do_update(...)`) of the custom override for `(grade, language)` using Pydantic v1 validation (`.dict()`, `from_orm()`, `orm_mode = True`).
      - `DELETE /api/v1/pedagogical-rubrics/{grade}?language=...` — deletes the override row, resetting `(grade, language)` to built-in defaults (`204 No Content` or effective default returned).
    - Frontend callers MUST URL-encode `{grade}` via `encodeURIComponent(grade)` (verified: FastAPI `0.115.6` decodes `/1%C2%BA%20Ano` → `Grades.FIRST_FUND` and `/1%C2%AA%20S%C3%A9rie` → `Grades.FIRST_HS`, and rejects unknown values with `422`).
  - **Frontend (`/admin/pedagogical-rubrics`):**
    - Dedicated Admin route (`src/app/[locale]/(signed)/admin/pedagogical-rubrics/page.tsx`) matching existing admin page patterns (`<ErrorBoundary>` + `<Suspense>` + client view), using TanStack Query v5 object syntax (`useQuery`, `useMutation`, `queryClient.invalidateQueries({ queryKey: [...] })`).
    - Displays the global idiom selector (`pt-BR`, `en-US`, `es-ES`), all 12 grades with `Built-in Default` vs. `Customized` badges, an Edit drawer/form for all structured rubric fields (with `zod` client validation matching Backend limits), and a `Reset to Default` button for customized grades.
    - All new UI copy added across all 3 locale message bundles (`en-US`, `pt-BR`, `es-ES`).

### 4. Strict Generation API Contract & Live Evaluation/Feedback Lookup
- **4 Exam-Generation Endpoints Require `grade`:**
  - `POST /api/v1/processor/generate_words` (`GenerateWord`): add required `grade: models.Grades`.
  - `GET /api/v1/processor/generate_text`: add required query parameter `grade: models.Grades` alongside optional `subject` (keeping `GET` to minimize transport churn; remove hardcoded Portuguese `"infantil"` default when `subject` is empty or align fallback subject to `default_language`).
  - `POST /api/v1/processor/generate_multiple_choice` (`GenerateMultipleChoice`): add required `grade: models.Grades`.
  - `POST /api/v1/processor/generate_question` (`GenerateQuestion`): add required `grade: models.Grades`.
  - Omitting or sending an invalid `grade` fails fast with HTTP `422`.
  - Each handler resolves the active `(grade, platform_default_language)` rubric and passes both the resolved rubric and target language into `ports.GenAI`.
- **Live Lookup for Evaluation & Exam Feedback (No `exams` Schema Change):**
  - `processor/endpoints.py` (`evaluate_test` call at `L404`): reads authoritative `pending_euq.exam.grade` from PostgreSQL (already eagerly joined on `ExamUserQuestion.exam`, never trusting Pub/Sub payload), resolves the live active `(exam.grade, platform_default_language)` rubric, and passes it to `gen_ai.evaluate_test(...)`.
  - `exams/endpoints.py` (`get_exam_feedback` call at `L217`): uses already-loaded `exam.grade`, resolves the live active `(exam.grade, platform_default_language)` rubric, and passes it to `gen_ai.get_exam_feedback(...)`.
  - No schema changes to `exams` and no Pub/Sub message schema changes.

### 5. Security & Prompt-Safety Invariants
- **Vertex AI Instruction Hierarchy & Strict Precedence Over Admin-Editable Rubrics:**
  - Follow Google Cloud Vertex AI's official `systemInstruction` + XML delimiter + native `responseSchema` (Controlled Generation) pattern, while preserving AIRA's `gemini-4-hydrogen` configuration (`thinkingConfig.thinkingLevel = "LOW"`, omitting deprecated `temperature` when `_ENABLE_GEMINI_4_UPGRADE=true`).
  - Keep core task directives, required JSON schemas (`_MULTIPLE_CHOICE_RESPONSE_SCHEMA`, `_EVALUATE_RESPONSE_SCHEMA`), target output language enforcement, XSS/HTML prohibitions, and `_DATA_ONLY_POLICY` fixed in `system_instruction` with explicit precedence stating that safety, anti-injection, and output-format rules **always override** `<pedagogical_rubric>`.
  - Sanitize all admin-editable rubric fields (strip control/invisible chars and dangerous HTML/script via `helpers/prompt_safety.py`, enforce strict length caps) on both write and prompt assembly, and wrap them inside XML delimiters (`<pedagogical_rubric>`) rather than raw unchecked concatenation.
- **Auth & Auditability:**
  - Guard all new rubric and platform-settings endpoints with `fastapi.Security(auth.get_token, scopes=["admin"])`.
  - Log rubric and `default_language` mutations with structured metadata (`grade`, `language`, `action`) without logging PII or secrets.
- **No Regression on Existing Security Tests:**
  - `test_prompt_injection_evaluate_test.py`, `test_pubsub_push_auth_and_integrity.py`, `test_vertex_rest_and_stt_upgrade.py`, and all other integration suites remain green.

## Target Users & Value
- **Administrators & Pedagogical Coordinators:** Author grade-appropriate exams by selecting the target grade first, customize pedagogical rubrics to match institutional curricula (defaulting to BNCC / Common Core / Spanish literacy standards), and configure the institution's global language without code deployments.
- **Students & Educators:** Receive reading lists, reference passages, comprehension/logic questions, audio transcription, phonetic scoring, answer grading, and motivational feedback properly calibrated to both the student's grade level and the institution's language.

## Success Criteria
1. **Frontend Authoring Flow:**
   - `grade` renders above `questions` in `FormCreateExam` and `FormEditExam`; Create starts with `grade: ""` (placeholder visible, no `<SelectItem value="">`) and blocks adding/generating questions until a grade is chosen (`useWatch`).
   - Changing `grade` after questions exist shows a warning/toast and passes the latest `form.getValues("grade")` to subsequent AI generation calls.
   - Every AI generation call sends the selected `grade`; `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build` pass cleanly with all 3 i18n locales updated.
2. **Backend Rubric CRUD & Platform Idiom:**
   - Alembic migration creates `pedagogical_rubrics` (reusing PostgreSQL `grades` ENUM with `create_type=False`) and `platform_settings` (`id = 1` singleton) cleanly with zero changes to `exams`.
   - `/api/v1/pedagogical-rubrics` CRUD supports listing all 12 grades per language, upserting custom overrides (`on_conflict_do_update`), resetting to built-in defaults, and getting/updating global `default_language` (with `/settings` registered before `/{grade}`); non-admin callers receive `401`/`403`.
3. **Grade- & Idiom-Calibrated Gemini + STT + Phonetic Pipeline:**
   - All 4 `/api/v1/processor/generate_*` endpoints reject missing/invalid `grade` with `422` and include the active `(grade, language)` rubric (including `target_text_word_count_min`–`max` for `generate_text`) and target output language in Vertex AI REST requests.
   - `evaluate_test` and `get_exam_feedback` resolve the live active `(exam.grade, default_language)` rubric from DB/defaults and localize prompt-safety fallback feedback.
   - `SpeechToTextV2` and `SpeechToTextV2Chirp` use `default_language`, match existing GCP recognizers by both `model` and `language_codes`, and `process_result.py` passes the mapped `espeak` voice (`pt-br` / `en-us` / `es`) and locale to `phonemize_data_list` and `convert_number_to_written_text`.
4. **Tests & Quality Gates:**
   - New Backend integration tests cover: required `grade` validation (`422`), rubric resolution (built-in default vs. DB override vs. reset), admin-only rubric/settings auth (`unauthenticated_client` + non-admin rejection), `/settings` vs. URL-encoded Unicode `/{grade}` routing, prompt-safety isolation of custom rubric fields, grade-calibrated `generate_*` / `evaluate_test` / `get_exam_feedback` prompt payloads across multiple grades and all 3 languages, and STT recognizer `language_codes` matching + `espeak` voice mapping.
   - Touched Backend files pass `poetry run ruff check` and strict `MYPYPATH=src poetry run mypy --config-file=mypy.ini --follow-imports=silent`, and existing Backend + Frontend test suites pass with zero regressions.

## Constraints
- Keep `src/Backend` on **Pydantic v1** (`^1.10.9`) — `.dict()`, `from_orm()`, `class Config: orm_mode = True`, `@pydantic.validator`, `@pydantic.root_validator`.
- Keep Cloud SQL connection pool bounds untouched (`db-f1-micro`); avoid extra per-request DB connections beyond existing UoW/query patterns (if adding an in-process TTL cache for `default_language` / rubrics, keep TTL short and invalidate on writes — note Gunicorn runs 2 workers on Cloud Run, so direct indexed PK/unique lookup via existing `SessionFactory` is already multi-worker consistent without cross-worker stale cache risk).
- Preserve all security invariants documented in `AGENTS.md` (auth scopes, IDOR protection, OIDC fail-closed Pub/Sub, XML-escaped untrusted content, no PII logging).
- Keep `FormCreateExam` / `FormEditExam` word-list validation caps fixed at `60` (`WORDS`) and `40` (`COMPLEX_WORDS`).

## Out of Scope
- Adding `organization_id` (per-school) scoping to `Exam` or `pedagogical_rubrics`.
- Snapshotting rubrics onto `Exam` rows at creation time.
- Migrating `Exam.grade` off the fixed 12-value PostgreSQL `ENUM(Grades)` to arbitrary custom `Series` rows.
- Migrating Cloud STT v2 off custom cached recognizers to the wildcard default recognizer `_`.
- Translating or replacing the 3 Portuguese themed reference books (`src/Backend/src/api/adapters/google/themes/*.txt` for `SPECIFIC_KNOWLEDGE`); when generating `SPECIFIC_KNOWLEDGE` questions in `en-US` or `es-ES`, Gemini will still calibrate complexity and output in `default_language` grounded in the available reference material, while localized theme books remain a separate content task.
- Modifying `src/Agent/` prompts/tools or `src/IAC/` Terraform resources.

## Surfaced Conflicts Between Official Docs & Existing Code (Reconciled)

1. **Generic Vertex AI Prompt-Safety Docs (`temperature=0.0`) vs. AIRA's `gemini-4-hydrogen` Config (`generative_ai.py`)**
   - **Official docs:** General Vertex AI prompt-injection examples recommend pairing `system_instruction`, XML delimiters, and `response_schema` with `temperature=0.0`.
   - **AIRA codebase (`gemini-4-hydrogen`):** `gemini-4-hydrogen` ignores `temperature` and relies on explicit `thinkingConfig.thinkingLevel = "LOW"` (verified in `docs/intents/intent-upgrade-gemini-and-stt-models.md` and `generative_ai.py`).
   - **Reconciliation:** Adopt Vertex AI's `systemInstruction` + XML delimiter (`<pedagogical_rubric>`) + `responseSchema` controlled-generation architecture while keeping `gemini-4-hydrogen`'s `thinkingLevel` config and omitting `temperature` when `_ENABLE_GEMINI_4_UPGRADE=true`.
2. **SQLAlchemy `2.0` `postgresql.ENUM` Default (`create_type=True`) vs. Reusing Existing `grades` ENUM**
   - **Official docs & local introspection (`sqlalchemy 2.0.37`):** `postgresql.ENUM.__init__` defaults to `create_type=True`. Reusing an existing PostgreSQL ENUM type in a new table without `create_type=False` causes Alembic/PostgreSQL to emit `CREATE TYPE grades` and fail with `DuplicateObjectError`.
   - **AIRA codebase (`migrations/versions/2023_05_30_173335-09bcd5ecbf1d_moving_grade_to_enum.py:21-37`):** PostgreSQL type `"grades"` already exists (storing enum member names `'FIRST_FUND'`..`'THIRD_HS'`).
   - **Reconciliation:** Pass `create_type=False` on `postgresql.ENUM(..., name="grades", create_type=False)` in both the new `pedagogical_rubrics` ORM column and its Alembic migration, and never drop `"grades"` in `downgrade()`. Store `language` as `VARCHAR(10)` with a `CHECK` constraint instead of a new PostgreSQL `ENUM`.
3. **Cloud STT v2 Multi-Language Recognizers vs. Existing `speech_to_text_v2.py` Discovery Loops**
   - **Official docs & local introspection (`google-cloud-speech 2.29.0`):** `Recognizer` exposes `language_codes` alongside `model`, and both `chirp_3` (`us`) and `latest_long`/`latest_short` (`global`) support `pt-BR`, `en-US`, and `es-ES`.
   - **AIRA codebase (`speech_to_text_v2.py:92-98`, `L373-376`):** Both `SpeechToTextV2._get_recognizer` and `SpeechToTextV2Chirp._get_recognizer` currently match existing recognizers by `recognizer.model` alone without checking `language in recognizer.language_codes`.
   - **Reconciliation:** Update both recognizer lookup loops and cache insertions to require `language in recognizer.language_codes` in addition to `recognizer.model == model_type` (keeping AIRA's custom cached recognizer architecture rather than migrating to the `_` default recognizer).
4. **React Hook Form v7 Reactive Reads (`useWatch`) vs. Existing `context/questions.tsx:83` (`form.getValues()`)**
   - **Official docs (`react-hook-form` v7):** `getValues()` is a pull-only snapshot that never subscribes to field updates or triggers re-renders; `useWatch` provides isolated reactive subscriptions.
   - **AIRA codebase (`src/Frontend/src/context/questions.tsx:83`):** Currently destructures `{ name, questions, grade, start_date, end_date } = form.getValues()` at render time.
   - **Reconciliation:** Use `useWatch({ control: form.control, name: "grade" })` in components that gate UI or detect mid-authoring grade changes, and call `form.getValues("grade")` inside async generation callbacks at invocation time to eliminate stale closures.
5. **Radix UI Select Empty-Value Contract vs. Existing Exam Form Defaults**
   - **Official docs (`@radix-ui/react-select` `^2.0.0`):** `<SelectItem value="">` throws a runtime error because Radix reserves `value=""` on `<Select>` to clear selection and render `<SelectValue placeholder="..." />`.
   - **AIRA codebase (`schema.ts:197`, `FormEditExam.tsx:79`):** Currently defaults `grade` to `THIRD_HIGH_SCHOOL` (`"3ª Série"`) on Create and falls back to `"5º Ano"` on Edit.
   - **Reconciliation:** Default Create `grade` to `""`, bind controlled `<Select value={field.value || ""}>`, never emit `<SelectItem value="">`, and remove the `"5º Ano"` fallback in `FormEditExam`.
6. **eSpeak / `phonemizer` Spanish Voice Code (`es`) vs. BCP-47 (`es-ES`)**
   - **Official docs (`phonemizer 3.3.0` / eSpeak):** eSpeak expects `"pt-br"`, `"en-us"`, and `"es"` (not `"es-es"`).
   - **AIRA codebase (`domain/service/phonemes.py:8`, `process_result.py:19-20`):** Currently defaults strictly to `"pt-br"` without passing a locale parameter.
   - **Reconciliation:** Introduce an explicit BCP-47 → eSpeak voice map (`{"pt-BR": "pt-br", "en-US": "en-us", "es-ES": "es"}`) in `phonemes.py` / `process_result.py`, while passing full BCP-47 codes (`pt-BR`, `en-US`, `es-ES`) to Cloud STT v2 and `helpers/util.py:convert_number_to_written_text` (which already maps all three BCP-47 codes at `util.py:98-135`).

## Official Sources & Citations

- **Google Cloud Speech-to-Text v2 — `chirp_3`, `latest_long`, `latest_short`, Supported Languages, & `BatchRecognize`**
  - Docs: <https://cloud.google.com/speech-to-text/v2/docs/supported-languages> and <https://cloud.google.com/speech-to-text/v2/docs/chirp_3-model>
    > Confirms `pt-BR`, `en-US`, and `es-ES` are supported by `chirp_3` (regional/multi-regional endpoints such as `us-speech.googleapis.com`) and by `latest_long` / `latest_short` (including `global`) across `BatchRecognize` with `enable_word_time_offsets`.
  - Installed `google-cloud-speech` `2.29.0` (`src/Backend`): introspected `cloud_speech.Recognizer._meta.fields` (includes `model`, `language_codes`, `default_recognition_config`) and `cloud_speech.RecognitionConfig._meta.fields` (includes `model`, `language_codes`, `features`).
- **Google Cloud Vertex AI — `systemInstruction`, XML Delimiters, & Controlled Generation (`responseSchema`)**
  - Docs: <https://cloud.google.com/vertex-ai/generative-ai/docs/learn/prompts/system-instructions> and <https://cloud.google.com/vertex-ai/generative-ai/docs/multimodal/control-generated-output>
    > Recommends separating persistent developer directives in `systemInstruction`, delimiting structured/untrusted segments with XML tags, and using native `responseSchema` (`responseMimeType: "application/json"`) so constrained decoding enforces structural validity even under prompt-injection attempts.
- **SQLAlchemy `2.0.37` & Alembic `1.14.0` — PostgreSQL `ENUM(create_type=False)` & `INSERT ... ON CONFLICT DO UPDATE`**
  - Docs: <https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#using-enum-with-array> and <https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#insert-on-conflict-upsert>
    > `sqlalchemy.dialects.postgresql.ENUM(..., create_type=False)` prevents redundant `CREATE TYPE` DDL when referencing an existing PostgreSQL ENUM; `sqlalchemy.dialects.postgresql.insert(...).on_conflict_do_update(index_elements=[...], set_={...})` with `stmt.excluded` provides atomic async upserts via `await session.execute(...)`.
  - Installed `sqlalchemy` `2.0.37` (`src/Backend`): verified `psql.ENUM.__init__` defaults to `create_type: bool = True` and `psql.insert` is exported from `sqlalchemy.dialects.postgresql`.
- **FastAPI `0.115.6` & Pydantic v1 `1.10.19` — Route Ordering, `StrEnum` Validation, & v1 Schema APIs**
  - FastAPI docs: <https://fastapi.tiangolo.com/tutorial/path-params/#order-matters> and <https://fastapi.tiangolo.com/tutorial/path-params/#predefined-values>
    > Static path operations (`/settings`) must be declared before dynamic path parameters (`/{grade}`); `Enum`/`StrEnum` parameters automatically validate and return HTTP `422` on invalid values.
  - Installed `fastapi` `0.115.6` (`src/Backend`): verified via `TestClient` that static `/settings` registered before `/{grade: Grades}` routes cleanly, URL-encoded Unicode grades (`/1%C2%BA%20Ano`, `/1%C2%AA%20S%C3%A9rie`) decode to `Grades` enum members, and invalid strings return `422`.
  - Pydantic v1.10 docs: <https://docs.pydantic.dev/1.10/usage/models/#orm-mode-aka-arbitrary-class-instances> and <https://docs.pydantic.dev/1.10/usage/validators/#root-validators>
    > Confirms `Config.orm_mode = True`, `.from_orm()`, `.dict()`, `Field(...)`, `@validator`, and `@root_validator` for Pydantic `1.10.19`.
- **`phonemizer` `3.3.0` (`espeak` Backend)**
  - Docs: <https://bootphon.github.io/phonemizer/cli.html> and <https://bootphon.github.io/phonemizer/python_api.html>
    > Documents eSpeak language codes (`en-us`, `es`, `pt-br`) and `phonemize --list-languages --backend espeak` for environment verification.
- **Frontend Stack (`Next.js 15.5.29`, `next-intl ^3.26.5`, `react-hook-form ^7.51.0`, `@radix-ui/react-select ^2.0.0`, `@tanstack/react-query ^5.28.6`)**
  - Next.js 15 docs: <https://nextjs.org/docs/app/guides/upgrading/version-15#async-request-apis-breaking-change> (`params` is a `Promise`, already awaited in `src/Frontend/src/app/[locale]/layout.tsx:16-17`).
  - `next-intl` docs: <https://next-intl.dev/docs/getting-started/app-router> (`NextIntlClientProvider` + `useTranslations` / `getTranslations`).
  - React Hook Form v7 docs: <https://react-hook-form.com/docs/usewatch> and <https://react-hook-form.com/docs/useform/getvalues> (`useWatch` for isolated reactive subscriptions vs. `getValues` for non-reactive event-handler reads).
  - Radix UI Select docs: <https://www.radix-ui.com/primitives/docs/components/select> (`<Select.Item>` forbids `value=""`; `<Select value="">` displays `<Select.Value placeholder="..." />`).
  - TanStack Query v5 docs: <https://tanstack.com/query/v5/docs/framework/react/guides/invalidations-from-mutations> (object-only syntax `useMutation({ mutationFn, onSuccess })` and `queryClient.invalidateQueries({ queryKey: [...] })`).

## Unverified Items (`UNVERIFIED`)

- **`UNVERIFIED` — Debian Bookworm `espeak` runtime voice list (`pt-br`, `en-us`, `es`) inside the Backend Docker image:** Local macOS host does not have `libespeak` installed (`EspeakBackend.supported_languages()` raised `RuntimeError: failed to find espeak library`), whereas `src/Backend/Dockerfile:42` installs `espeak` on `python:3.11-slim-bookworm`. Run `phonemize --list-languages --backend espeak` inside the built Backend container before shipping to confirm exact voice identifiers (`pt-br`, `en-us`, `es`) are present.
- **`UNVERIFIED` — Live GCP Cloud STT v2 feature parity (`BatchRecognize` + `enable_word_time_offsets` + `enable_word_confidence`) for `en-US` and `es-ES` on `chirp_3` (`us`) and `latest_long`/`latest_short` (`global`):** Official documentation confirms model/language support for `pt-BR`, `en-US`, and `es-ES`, but live recognizer creation, per-locale `enable_word_time_offsets` behavior, and GCP project quotas cannot be verified offline. Execute a staging smoke test for all 3 locales (and confirm whether Latin American Spanish deployments need `es-ES` only or future `es-419`/`es-US` support).
- **`UNVERIFIED` — Live `gemini-4-hydrogen` prompt-hierarchy robustness against adversarial/conflicting custom rubric text:** Official Vertex AI docs recommend `systemInstruction` + XML delimiters + `responseSchema`, but live model compliance when an admin enters poorly worded or instruction-like text inside `<pedagogical_rubric>` (e.g., attempting to alter JSON fields or relax grading rules) must be validated against live `gemini-4-hydrogen` in staging in addition to unit tests.
- **`UNVERIFIED` — Exact deep-link anchor fragments on external documentation sites:** Official doc content was verified via grounded web search (which resolves via redirect summaries) rather than raw HTML scraping of every anchor fragment; canonical official doc URLs are cited above, while all Backend Python package signatures and routing behaviors were verified directly against the installed Poetry virtualenv (`fastapi 0.115.6`, `pydantic 1.10.19`, `sqlalchemy 2.0.37`, `google-cloud-speech 2.29.0`).
