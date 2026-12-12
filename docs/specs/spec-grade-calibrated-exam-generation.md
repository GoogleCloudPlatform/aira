# Spec: Grade-Calibrated Exam Generation, Evaluation, & Multi-Idiom Pedagogical Rubrics

**Status:** Draft (Doubt-Verified & Reconciled — Pending Human Approval)  
**Date:** 2026-12-12  
**Source Intent:** [`docs/intents/intent-grade-calibrated-exam-generation.md`](../intents/intent-grade-calibrated-exam-generation.md)  
**Scope Check (Phase 0):** Single coordinated feature change inside the existing AIRA system (Backend `(grade, language)` pedagogical rubric catalog + admin CRUD + global `default_language` setting + Gemini generation/evaluation/feedback calibration + Cloud STT v2 / `espeak` language alignment + Frontend grade-first exam authoring & admin rubrics UI). Every piece shares one `(grade, language)` domain contract and must ship coherently; no separate multi-module capability map is required.

---

## Assumptions Surfaced

1. **Global platform-level rubrics & idiom (no per-school `organization_id`):** In AIRA's schema, `organizations` represents individual schools while `Exam` is platform-global (`models/exams.py` has no `organization_id`). Both `pedagogical_rubrics` and `platform_settings.default_language` are global to the deploying institution, keyed by `(grade, language)` and singleton `id = 1` respectively.
2. **All 12 `models.Grades` enum values remain the canonical grade axis:** `Exam.grade` uses the existing PostgreSQL ENUM type `"grades"` (`FIRST_FUND`..`THIRD_HS` → `"1º Ano"`..`"3ª Série"`). Both `FormCreateExam` and `FormEditExam` must source the grade dropdown from the canonical 12-item `ENUM_GRADE_OPTIONS` (not paginated `getSeries()`, which currently truncates to 10 items and shares `usePaginationStore` with the Exams search bar). Custom `Series` rows outside `models.Grades` are not supported for exam generation or rubrics in this change.
3. **Live rubric lookup (no snapshot on `Exam`):** `evaluate_test` and `get_exam_feedback` always resolve the active rubric for `(exam.grade, platform_default_language)` at execution time. Editing a rubric immediately affects future generations, evaluations, and ungenerated exam feedbacks without altering previously persisted `ExamUserQuestion.ai_feedback` or `ExamUser.ai_exam_feedback`.
4. **No in-process cross-worker cache staleness:** Because Cloud Run runs `GUNICORN_WORKERS=2` (and up to 2 instances), `default_language` and `pedagogical_rubrics` overrides are read directly from PostgreSQL via indexed primary/unique keys on the existing `SessionFactory` (always **outside** any open `UnitOfWork` block so nested pool checkouts never deadlock the 4-connection pool).
5. **Backward-incompatible tightening on the 4 generation endpoints is intentional:** `POST /api/v1/processor/generate_words`, `GET /api/v1/processor/generate_text`, `POST /api/v1/processor/generate_multiple_choice`, and `POST /api/v1/processor/generate_question` require `grade: models.Grades` and return HTTP `422` if omitted or invalid. The AIRA Frontend and existing Backend integration tests (`test_vertex_rest_and_stt_upgrade.py`) will be updated in the same release.
6. **Three Portuguese themed source books stay as-is (`SPECIFIC_KNOWLEDGE`):** `src/Backend/src/api/adapters/google/themes/*.txt` remain in Portuguese; when `default_language` is `en-US` or `es-ES`, Gemini calibrates complexity and outputs questions/evaluations in `default_language` grounded in the retrieved chunks.

---

## 1. Objective

Calibrate AIRA's AI-assisted exam authoring, student audio transcription/scoring, open-ended answer evaluation, and exam-level motivational feedback to both the **selected target grade** (`1º Ano`–`9º Ano`, `1ª Série`–`3ª Série`) and the **institution's global idiom** (`pt-BR`, `en-US`, or `es-ES`), backed by built-in curriculum defaults (BNCC for `pt-BR`, phonics/Common Core for `en-US`, Spanish literacy for `es-ES`) that administrators can customize and reset via CRUD:

1. **Grade-First Exam Authoring (`src/Frontend`):** Require admins to select `grade` (from all 12 canonical `ENUM_GRADE_OPTIONS`) *before* adding or generating questions on Create; warn on user-initiated grade changes when questions exist; transmit the live selected `grade` on every Gemini generation request.
2. **Multi-Idiom Pedagogical Rubrics & Global Language Setting (`src/Backend` + `src/Frontend`):** Persist a singleton platform `default_language` (`pt-BR` | `en-US` | `es-ES`) and per-`(grade, language)` custom rubric overrides in PostgreSQL with full Admin CRUD (`/api/v1/pedagogical-rubrics` + `/admin/pedagogical-rubrics`), falling back transparently to rich built-in defaults in code.
3. **Calibrated Gemini Generation, Evaluation, & Feedback (`src/Backend`):** Require `grade` on all 4 `/api/v1/processor/generate_*` endpoints; inject sanitized `<pedagogical_rubric>` guidance and dynamic target language into all 6 `GenerativeAI` flows (`generate_words`, `generate_text`, `generate_multiple_choice`, `generate_question`, `evaluate_test`, `get_exam_feedback`) while preserving prompt-injection, XSS, and `(None, None)` transient-error invariants; localize `prompt_safety.py` fallbacks and `get_exam_feedback` metric labels across all 3 idioms.
4. **Multi-Idiom Cloud STT v2 & Phonetic Scoring (`src/Backend`):** Pass `default_language` into `SpeechToTextV2`, `SpeechToTextV2Chirp`, `SpeechToText` (including `KBProcessorService`), `phonemize_data_list` (`espeak`), `process_result.py` (including Spanish `¿`/`¡` punctuation and language-aware `clear_spelling_words`), and `convert_number_to_written_text`, fixing STT v2 recognizer discovery so recognizers are matched by both `model` and `language_codes`.

---

## 2. Tech Stack (Locked Versions in Scope)

- **Backend (`src/Backend/pyproject.toml`, `poetry.lock`, `mypy.ini`):**
  - Python `>=3.11,<3.14`, Poetry `2.x`, `fastapi` `0.115.6`, `fastapi-injector` `0.6.2`, `injector` `0.20.1`, **Pydantic v1** `1.10.19` (`^1.10.9`), `sqlalchemy` `2.0.37` (async + `MappedAsDataclass`), `alembic` `1.14.0`, `httpx` `0.27.2`, `google-auth` `2.37.0`, `google-cloud-speech` `2.29.0`, `phonemizer` `3.3.0` (`espeak`), `pytest` `8.3.4`, `pytest-asyncio` `0.23.8` (`asyncio_mode = "strict"`), `ruff` `0.4.10`, `mypy` `1.13.0` (`strict = true`).
  - **Zero new Backend packages added.**
- **Frontend (`src/Frontend/package.json`):**
  - `next` `15.5.29`, `react` `^18`, TypeScript `^5`, Tailwind `^3.4.3`, `next-intl` `^3.26.5` (`en-US`, `pt-BR`, `es-ES`), `react-hook-form` `^7.51.0`, `zod` `^3.22.4`, `@tanstack/react-query` `^5.28.6`, `@radix-ui/react-select` `^2.0.0`, `react-toastify` `^10.0.4`, `pnpm@9.0.2`.
  - **Zero new Frontend packages added.**

---

## 3. Where It Hooks In & Affected Project Structure

### Backend Hook-In Points (Hexagonal + CQRS-lite)

1. **New Built-in Catalog & Domain Types (`src/Backend/src/api/domain/pedagogical_rubrics.py`):**
   - Defines `SupportedLanguage(enum.StrEnum)`: `PT_BR = "pt-BR"`, `EN_US = "en-US"`, `ES_ES = "es-ES"`.
   - Defines immutable `PedagogicalRubricData` dataclass carrying all structured fields + `is_customized: bool` + `updated_at: datetime.datetime | None`.
   - Defines `DEFAULT_PEDAGOGICAL_RUBRICS: dict[tuple[models.Grades, SupportedLanguage], PedagogicalRubricData]` covering all `12 × 3 = 36` `(grade, language)` combinations:
     - `pt-BR`: BNCC-aligned year-by-year progression in `1º`–`5º Ano` and progressive bands across `6º`–`9º Ano` and `1ª`–`3ª Série`.
     - `en-US`: Science-of-Reading / phonics / Common-Core-aligned progression across all 12 grades.
     - `es-ES`: Spanish literacy / syllable / digraph / accentuation / comprehension progression across all 12 grades.
   - Helpers `get_default_rubric(grade, language)` and `LANGUAGE_DISPLAY_NAMES`.
2. **New Models & Single Alembic Migration (`src/Backend/src/api/models/pedagogical_rubric.py` + `migrations/versions/`):**
   - `PedagogicalRubric(db.Base, db.DefaultColumns)` on table `pedagogical_rubrics`:
     - Reuses existing PostgreSQL ENUM `"grades"` via `psql.ENUM(Grades, name="grades", create_type=False)` (prevents `DuplicateObjectError` during Alembic migrations while `Exam.grade` continues owning the type in `Base.metadata`).
     - `UniqueConstraint("grade", "language", name="uq_pedagogical_rubric_grade_language")`.
     - `CheckConstraint("language IN ('pt-BR', 'en-US', 'es-ES')", name="ck_pedagogical_rubrics_language")`.
     - `CheckConstraint("target_text_word_count_min >= 20 AND target_text_word_count_max <= 1000 AND target_text_word_count_min <= target_text_word_count_max", name="ck_pedagogical_rubrics_word_count_range")`.
   - `PlatformSetting(db.Base)` on table `platform_settings`:
     - Singleton row compatible with `MappedAsDataclass` (all defaulted fields validly ordered; `updated_at` MUST NOT be a required field after defaulted fields):
       - `id: Mapped[int] = mapped_column(sa.SmallInteger, primary_key=True, default=1)` (`CheckConstraint("id = 1", name="ck_platform_settings_singleton")`)
       - `default_language: Mapped[str] = mapped_column(sa.String(10), nullable=False, default="pt-BR")` (`CheckConstraint("default_language IN ('pt-BR', 'en-US', 'es-ES')", name="ck_platform_settings_language")`)
       - `updated_at: Mapped[db.DateTime] = mapped_column(init=False, default_factory=time_now, onupdate=time_now, server_default=sa.func.now())`
   - Alembic migration (`down_revision = "c9f4e2a1b7d3"`) creates both tables cleanly; `downgrade()` drops both tables and **does NOT drop PostgreSQL ENUM `"grades"`**.
   - Export both models from `src/Backend/src/api/models/__init__.py`.
3. **Ports, SQLAlchemy Adapters, `UnitOfWork`, & DI (`ports/`, `adapters/sqlalchemy/`, `dependencies.py`):**
   - New port `src/Backend/src/api/ports/pedagogical_rubric.py` (exported from `ports/__init__.py`):
     - `GetPlatformLanguage`: returns `SupportedLanguage` (defaults to `SupportedLanguage.PT_BR` if no row exists).
     - `GetPedagogicalRubric`: `(grade, language)` returning merged `PedagogicalRubricData` (DB override if present, else built-in default).
     - `ListPedagogicalRubrics`: `(language)` returning all 12 `models.Grades` in canonical order merged with DB overrides.
     - `PedagogicalRubricRepository`: `upsert(rubric)` + `delete(grade, language) -> bool`.
     - `PlatformSettingsRepository`: `set_default_language(language) -> PlatformSetting`.
   - New SQLAlchemy adapter `src/Backend/src/api/adapters/sqlalchemy/pedagogical_rubric.py`:
     - **CRITICAL (`DefaultColumns` + Core `INSERT ... ON CONFLICT`):** Because `db.DefaultColumns` uses dataclass-only `default_factory` (no SQLAlchemy column `default`/`server_default`) and `ON CONFLICT DO UPDATE` does not trigger `onupdate`, Core `psql.insert(PedagogicalRubric).values(...)` MUST explicitly supply `id=uuid.uuid4()`, `created_at=now`, and `updated_at=now`, and explicitly update `updated_at=now` in `set_={...}`. Similarly, `PlatformSettingsRepository.set_default_language` MUST explicitly supply `id=1`, `default_language=language.value`, `updated_at=now` in `.values(...)` and `default_language=stmt.excluded.default_language, updated_at=now` in `set_={...}`.
   - Wire `pedagogical_rubric_repository` and `platform_settings_repository` onto `ports.UnitOfWork` and `adapters/sqlalchemy/unit_of_work.py`.
   - Bind `GetPlatformLanguage`, `GetPedagogicalRubric`, and `ListPedagogicalRubrics` in `SQLAlchemyModule` (`dependencies.py`).
4. **New Admin Router (`src/Backend/src/api/routers/pedagogical_rubrics/{__init__,endpoints,schemas}.py` + `factory.py`):**
   - Mounted in `src/Backend/src/api/factory.py` at `prefix="/api/v1/pedagogical-rubrics"`.
   - All routes guarded by `dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])]`.
   - **Route order:** Register static `/settings` (`GET`, `PUT`) **before** dynamic `/{grade}` (`GET`, `PUT`, `DELETE`).
5. **Processor & Exam Endpoints (`routers/processor/{endpoints,schemas}.py`, `routers/exams/endpoints.py`):**
   - `processor/schemas.py`: add required `grade: models.Grades` to `GenerateWord`, `GenerateMultipleChoice`, and `GenerateQuestion`.
   - `processor/endpoints.py`:
     - `generate_words` (`L653`), `generate_multiple_choice` (`L671`), `generate_text` (`L693`, adding required `grade: models.Grades = fastapi.Query(...)`, setting `subject: str = fastapi.Query(default="", max_length=500)`, fixing return type annotation to `-> fastapi.Response` with `media_type="text/plain"`), and `generate_question` (`L707`): inject `get_platform_language` + `get_pedagogical_rubric`, resolve `(language, rubric)`, and pass `rubric=rubric, language=language` to `gen_ai.*`.
     - `process` (`_handle`, `L310-421`):
       - Read `authoritative_exam_grade: models.Grades | None = pending_euq.exam.grade if pending_euq.exam is not None else None` inside the initial UoW block (guarding against orphaned `exam_id` since the `exams_users_questions_exam_id_fkey` FK was dropped in migration `2fa71d14d1f1` and `joinedload` is a `LEFT OUTER JOIN`).
       - **Outside** any open `UnitOfWork` block (avoiding nested DB pool checkout), resolve `platform_language = await get_platform_language()` and (if `authoritative_exam_grade` is present) `rubric = await get_pedagogical_rubric(grade=authoritative_exam_grade, language=platform_language)`. If `get_pedagogical_rubric` fails transiently after `platform_language` is known, fall back to `get_default_rubric(authoritative_exam_grade, platform_language)` (preserving `platform_language` rather than reverting to `pt-BR`).
       - Pass `language=platform_language.value` into `dependencies.get_speech_to_text(version, settings, storage, language=platform_language.value)`.
       - Pass `rubric=rubric, language=platform_language` into `gen_ai.evaluate_test(...)`, use `prompt_safety.get_injection_fallback(platform_language.value)` at `L402`, and pass `language=platform_language.value` into `prompt_safety.validate_evaluation_result(...)` at `L410`.
       - Pass `language=platform_language.value` into `process_result.get_right_count_user_result(...)` at `L418`.
   - `exams/endpoints.py` (`get_user_exam`, `L137-233`):
     - Inject `get_platform_language` and `get_pedagogical_rubric`.
     - **Prevent DB pool deadlock (`_DB_POOL_SIZE=2, _DB_MAX_OVERFLOW=2`):** Never call `SessionFactory`-backed query ports or run synchronous blocking Gemini calls while holding an open `UnitOfWork` connection. Check whether `ai_exam_feedback` already exists in a short `uow` (or from `exam_user` read), close that `uow`, resolve `platform_language` + `rubric` + call `gen_ai.get_exam_feedback(questions, rubric=rubric, language=platform_language)` outside `uow`, and persist `exam_user.ai_exam_feedback` in a brief write `uow`.
6. **Generative AI Port & Adapter (`ports/genai.py`, `adapters/google/generative_ai.py`, `helpers/prompt_safety.py`, `tests/conftest.py`):**
   - Update `ports.GenAI` signatures (and fix pre-existing `qty_words: int | str` & `-> list[str]` type mismatch on `generate_words` at `ports/genai.py:19,22`) to accept optional keyword parameters `rubric: PedagogicalRubricData | None = None, language: SupportedLanguage = SupportedLanguage.PT_BR` on `generate_words`, `generate_multiple_choice`, `generate_text`, `generate_question`, `evaluate_test`, and `get_exam_feedback`.
   - Inside `GenerativeAI`:
     - Rename local variable `rubric` at `generative_ai.py:901` (`evaluate_test`) to `eval_task_rubric` so it does not collide with the `rubric` parameter (and keep `retry_attempt: int = 0` compatible with existing callers).
     - When `rubric is None`, **omit** `<pedagogical_rubric>` from `user_parts` completely; when `rubric is not None`, **append** the sanitized `<pedagogical_rubric>` XML block **after** existing `user_parts` (never at index `0`, preserving existing `user_parts[0]` ordering and direct unit-test invariants in `test_prompt_injection_evaluate_test.py`).
     - Update `_DATA_ONLY_POLICY` (retaining `"REGRA DE SEGURANÇA OBRIGATÓRIA"` for compatibility) to explicitly carve out `<pedagogical_rubric>` as bounded pedagogical calibration guidance strictly subordinate to system security, anti-injection, XSS, and JSON schema rules, while all other XML tags remain strictly untrusted data.
     - Inject dynamic target output language (`LANGUAGE_DISPLAY_NAMES[language]`) across all 6 methods (removing hardcoded `"em português brasileiro"`, `"cerca de 140 palavras"`, `"alunos em fase inicial"`, and `"jovens em processo de alfabetização"`, while keeping `"múltipla escolha"` in the Portuguese task description when `language == PT_BR`).
     - In `generate_text`, if `subject.strip()` is empty, omit `<subject>` and instruct Gemini to choose a grade-appropriate narrative theme matching `<pedagogical_rubric>` and `target_text_word_count_min`–`target_text_word_count_max`.
     - In `evaluate_test`: localize `L912` (`prompt_safety.get_injection_fallback(language.value)`) and `L991` (`prompt_safety.get_empty_answer_fallback(language.value)`), and pass `language=language.value` into `prompt_safety.validate_evaluation_result(...)` at `L982`. **Preserve `L992`: return `(None, None)` on Vertex AI / malformed JSON exhaustion with substantive speech.**
     - In `get_exam_feedback`: localize `reading_labels`, `"Sem métricas registradas."`, `"[Comunicação e resolução de problemas]"`, and `"[Áreas da Indústria]"` across `pt-BR`, `en-US`, and `es-ES`.
   - In `helpers/prompt_safety.py`:
     - Add `pedagogical_rubric` to the XML tag breakout regex (`_PROMPT_INJECTION_PATTERNS`, `L123-128`) so student transcripts cannot forge `<pedagogical_rubric>` tags.
     - Add localized fallback helpers (`get_injection_fallback`, `get_empty_answer_fallback`, `get_echo_answer_fallback`, `get_generic_evaluation_fallback`) across `pt-BR`, `en-US`, and `es-ES`, plus `sanitize_rubric_text(value, max_length)` and optional `language: str = "pt-BR"` on `validate_evaluation_result(...)`, retaining existing `pt-BR` module constants unchanged.
7. **Cloud STT v2, KB Audio Transcription, & Phonetic Scoring (`dependencies.py`, `adapters/google/speech_to_text_v2.py`, `domain/service/{knowledge_base_processor,phonemes,process_result}.py`, `helpers/util.py`):**
   - `dependencies.get_speech_to_text(version, settings, storage, language: str = "pt-BR")`: forward `language=language` to `SpeechToTextV2`, `SpeechToTextV2Chirp`, and `SpeechToText`.
   - `KBProcessorService` (`domain/service/knowledge_base_processor.py:96-98` + `dependencies.py:191-206`): inject `get_platform_language` and pass `language=(await self.get_platform_language()).value` into `dependencies.get_speech_to_text("v2", self.settings, storage, language=...)` so KB audio/video transcription also matches the platform idiom.
   - `speech_to_text_v2.py`:
     - `SpeechToTextV2._get_recognizer` (`L92-98`): match only recognizers where `recognizer.model in {"latest_long", "latest_short"}` **and** `language in (getattr(recognizer, "language_codes", None) or ())`; cache `(project, region, lang, recognizer.model)` only for `lang` values actually present in `recognizer.language_codes`.
     - `SpeechToTextV2Chirp._get_recognizer` (`L373-376`): match only recognizers where `recognizer.model == self.model_type` **and** `language in (getattr(recognizer, "language_codes", None) or ())`.
     - *(Note: `SpeechToTextV2.process:210` and `SpeechToTextV2Chirp.process:489-495` already call `util.convert_number_to_written_text(word_data, self.language)`.)*
   - `domain/service/phonemes.py`: add `BCP47_TO_ESPEAK_LANGUAGE = {"pt-BR": "pt-br", "en-US": "en-us", "es-ES": "es"}` (fallback `"pt-br"`) and map incoming `language` before calling `phonemize(..., backend="espeak")`.
   - `domain/service/process_result.py`:
     - Accept `language: str = "pt-BR"` on `get_right_count_user_result(...)`, forward it to `phonemes.phonemize_data_list(..., language=language)` and `util.clear_spelling_words(..., language=language)`.
     - Strip Spanish inverted punctuation (`¿`, `¡`) in addition to `.`, `,`, `!`, `?` when splitting `tts_words`.
   - `helpers/util.py`:
     - `convert_number_to_written_text`: guard `word.isascii()`, look up `lang_map = word_dict.get(language)`, and return `[word]` if `not lang_map` or any character is missing from `lang_map` (prevents `KeyError` on non-ASCII Unicode digits like `'٢'` or unknown locales).
     - `clear_spelling_words(sentence, language="pt-BR")`: apply Portuguese article filtering (`{"os", "as"}`) only for `pt-BR`; preserve valid 1-letter/short words in `en-US` (`"a"`, `"i"`, `"as"`) and `es-ES` (`"a"`, `"y"`, `"o"`, `"e"`, `"u"`).

### Frontend Hook-In Points (`src/Frontend/src/`)

1. **HTTP Interceptor Fix (`src/Frontend/src/api/api.ts`):**
   - Fix `remakeRequest` (`api.ts:26-48`) to add `case "PUT": return api.put(url, data, { params: config.params });` and forward `{ params: config.params }` on `"GET"`, `"PATCH"`, `"POST"`, and `"DELETE"`.
   - Fix `api.ts:118-121`: replace the broken `if (!data) Promise.reject(); return Promise.resolve();` with `if (!retryResponse) return Promise.reject(error); return retryResponse;` so retried `PUT`/`GET`/`POST`/`DELETE` requests return their real `AxiosResponse` instead of resolving `undefined`.
2. **Exam Authoring Flow (`forms/exam/`, `context/questions.tsx`, `services/questions.ts`, `components/visors/QuestionsEditor.tsx`, `components/text-editor/TextEditor.tsx`, `components/exams/Exams.tsx`, `components/user-exams/UserExams.tsx`, `constants/enums.ts`):**
   - `constants/enums.ts:5`: fix `THIRD_ELEMENTARY_SCHOOL = '3º Ano'`.
   - `forms/exam/schema.ts`:
     - Tighten `grade` in **both** `SchemaCreateExam` and `SchemaEditExam` from `z.string().min(1)` to `z.enum(ENUM_GRADE as [string, ...string[]], { errorMap: () => ({ message: "toast.errors.form.required_field" }) })` so only the 12 canonical `models.Grades` values pass client validation.
     - Reorder keys in `SchemaCreateExamDefaultValues` (`name`, `grade`, `questions`, `start_date`, `end_date`) and `SchemaEditExamDefaultValues` (`id`, `name`, `grade`, `questions`, `start_date`, `end_date`, `created_at`, `updated_at`) so `grade` renders **above** `questions`.
     - Set **both** `SchemaCreateExamDefaultValues.grade = ''` and `SchemaEditExamDefaultValues.grade = ''` (remove `THIRD_HIGH_SCHOOL` default).
   - `context/questions.tsx`:
     - On Create initialization (`L54-60`): always start with `grade: ''` when `questions` is empty (do **not** inherit stale `'3ª Série'` from `localStorage['crud-storage']` left over by prior sessions!); update `resetForm()` to reset `grade: ''`.
     - Replace non-reactive `form.getValues()` at `L83` with `useWatch({ control, name: 'grade' })` exposed as `selectedGrade: string` on `QuestionsContext`, and read live `form.getValues('questions')` inside the 4 mutation handlers (`L107-144`) and `generateWordsQuestion` (`L157-190`, fixing unguarded `questions[0]`/`questions[1]` indexing and `includedWords` overwrite).
     - Inside all 4 generation callbacks (`generateWordsQuestion`, `generateTextQuestion`, `generateMultipleChoiceQuestion`, `generateQuestions`): read live `const currentGrade = form.getValues('grade')` **before** calling `setLoading(true)`; if `!currentGrade`, show `toast.error(t('toast.errors.form.select_grade_first'))` and return early without locking `LoadingContext`. On API failure in `catch`, show a localized `toast.error(...)` instead of silently calling `console.error`.
   - `forms/exam/FormCreateExam.tsx` & `FormEditExam.tsx`:
     - **Switch grade `<Select>` options from `seriesData?.items` (`getSeries()`) to `ENUM_GRADE_OPTIONS`** (already imported at `FormCreateExam.tsx:30` and `FormEditExam.tsx:34`!); remove the `getSeries()` query and `isLoadingSeries` loading gate so all 12 canonical grades always render regardless of `usePaginationStore` search/page state.
     - Fix broken `FormCreateExam.tsx:49`: replace `const { questions } = form.watch('questions')` (which was always `undefined`) with `const questions = useWatch({ control: form.control, name: 'questions' }) ?? []`.
     - In `FormEditExam.tsx`:
       - Key the edit query by exam identifier (or `['exam', formData.examId ?? 'current']`), remove debug `console.log` at `L58-59`, remove unreachable `|| "5º Ano"` at `L79`, remove `key={field.value}` and redundant `defaultValue` on `<Select>` (`L184-186`), lock grade when `!isEditable` (`disabled={!isEditable || field.disabled || preview}`), and fix label key `L182` to `form.exam.edit.grade`.
     - Bind `<Select value={field.value || ''} onValueChange={handleGradeChange}>` (never render `<SelectItem value="">`).
     - Trigger the mid-authoring grade-change warning (`toast.warning(...)` + Tailwind-styled inline warning banner — no nonexistent `ui/alert` component) **exclusively inside the user's `onValueChange` callback** when `prevGrade && nextGrade !== prevGrade && questions.length > 0` (never in a `useEffect`, preventing false warnings on Edit load).
   - `components/exams/Exams.tsx` & `components/user-exams/UserExams.tsx`:
     - Key `<ExamFormHandler key={options.mode} ...>` in `Exams.tsx` so `QuestionsProvider` remounts cleanly across Create/Edit/View modes without switching `control` on `useWatch`/`useController`.
     - Wrap `FormCreateExam`/`FormEditExam` in `UserExams.tsx:214-216` with `<ExamFormHandler>` (matching `Exams.tsx:270`) so `useQuestions()` always has a valid provider context.
   - `forms/exam/FormQuestions.tsx`, `components/visors/QuestionsEditor.tsx`, `components/text-editor/TextEditor.tsx`:
     - In `FormQuestions.tsx`: disable **both** the question-type `<Select>` and the Add Question `<Button>` when `!hasGrade || !isEditable || preview`, and show the localized `"Select a grade first"` helper message in place of `"Select a question type..."` when `!hasGrade`.
     - In `QuestionsEditor.tsx`: pass `preview` into `QuestionsEditorWords`, disable Generate Words when `preview || loading || !hasGrade || quantity < 1 || quantity > 200`, and gate `TextEditor` generation when `!hasGrade`.
   - `services/questions.ts`:
     - Add required `grade: string` parameter to all 4 functions; send `grade` in JSON body for the 3 `POST` endpoints and via `getURL(ENDPOINT_PROCESSOR_GENERATE_TEXT, { subject: subject || '', grade })` for `GET`.
3. **New Pedagogical Rubrics & Global Idiom Admin CRUD:**
   - `constants/endpoints.ts`: add `ENDPOINT_PEDAGOGICAL_RUBRICS = 'pedagogical-rubrics'` and `ENDPOINT_PEDAGOGICAL_RUBRICS_SETTINGS = 'pedagogical-rubrics/settings'`.
   - `interfaces/pedagogical-rubric.ts`: TypeScript contracts (`SupportedLanguage`, `IPedagogicalRubric`, `IPedagogicalRubricUpdate`, `IPlatformLanguageSetting`).
   - `services/pedagogical-rubrics.ts`: Axios wrappers building query strings via `getURL(...)` and encoding `{grade}` via `encodeURIComponent(grade)`.
   - `forms/pedagogical-rubric/schema.ts`: Zod schema matching Backend limits; **every Zod error message MUST be a registered parameterless root `next-intl` key** because `components/ui/form.tsx:148-151` passes `error.message` directly to root `t()`!
   - `components/pedagogical-rubrics/{PedagogicalRubrics,FormPedagogicalRubric}.tsx` (exported from `components/index.ts`):
     - Enforce explicit `hasScopePermission([SCOPE_ADMIN])` guard (`enabled: isAdmin`, `retry: false` on all queries, matching `Exams.tsx:68` / `Series.tsx:53`).
     - Share `['pedagogical-rubrics', ...]` query-key prefix across both settings (`['pedagogical-rubrics', 'settings']`) and list (`['pedagogical-rubrics', 'list', viewLanguage]`) so `invalidateQueries({ queryKey: ['pedagogical-rubrics'] })` refreshes both cleanly.
     - Explicit light/dark foreground text classes (`text-slate-800 dark:text-slate-100`, overriding `<main className="text-white">` in `(signed)/layout.tsx:8`).
     - Top bar includes **both** (a) the **Global Platform Idiom** selector (`default_language` + Save button) and (b) a **Rubric Language View switcher** (`pt-BR` / `en-US` / `es-ES` tabs) so admins can inspect/customize rubrics for another idiom before switching the live platform idiom.
     - 12-grade table with `Built-in Default` vs. `Customized` badge, Edit sheet (`SheetContent className="overflow-y-auto w-full sm:max-w-2xl"`), and `Reset to Default` button for customized grades.
   - `app/[locale]/(signed)/admin/pedagogical-rubrics/page.tsx`: App Router page matching `admin/series/page.tsx`.
   - `components/menu/Menu.tsx`: add `pedagogical_rubrics` admin submenu item (`order: 12`, `route: '/admin/pedagogical-rubrics'`, `icon: ICON_BOOK_OPEN` or existing icon constant from `constants/icons.ts`, `render: hasScopePermission([SCOPE_ADMIN])`).
   - `libs/i18n/languages/{en-US,pt-BR,es-ES}/{common,form,text-editor,toast,dialog}.json` (plus optional `rubrics.json` registered in `libs/i18n/i18n-config.ts`): add all new keys (including `form.exam.create.grade_placeholder`, `form.exam.edit.grade_placeholder`, `text-editor.json` grade-required helper, and all parameterless Zod validation keys) across **all 3 locales**.

### Affected Files Map

```text
src/Backend/
├── migrations/versions/
│   └── <timestamp>-<rev>_add_pedagogical_rubrics_and_platform_settings.py   # Add (down_revision="c9f4e2a1b7d3")
├── src/api/
│   ├── domain/
│   │   ├── pedagogical_rubrics.py                                            # Add: SupportedLanguage, PedagogicalRubricData, 12x3 built-in catalog
│   │   └── service/
│   │       ├── knowledge_base_processor.py                                   # Modify: pass platform default_language to get_speech_to_text
│   │       ├── phonemes.py                                                   # Modify: BCP-47 -> espeak language map
│   │       └── process_result.py                                             # Modify: accept language, strip ¿/¡, forward to phonemes & clear_spelling_words
│   ├── models/
│   │   ├── __init__.py                                                       # Modify: export PedagogicalRubric, PlatformSetting
│   │   └── pedagogical_rubric.py                                             # Add: PedagogicalRubric (create_type=False on grades), PlatformSetting (valid MappedAsDataclass)
│   ├── ports/
│   │   ├── __init__.py                                                       # Modify: export rubric/settings ports
│   │   ├── genai.py                                                          # Modify: add optional rubric & language kwargs on 6 methods; fix generate_words typing
│   │   ├── pedagogical_rubric.py                                             # Add: query & repository ports
│   │   └── unit_of_work.py                                                   # Modify: expose pedagogical_rubric_repository, platform_settings_repository
│   ├── adapters/
│   │   ├── google/
│   │   │   ├── generative_ai.py                                              # Modify: sanitized <pedagogical_rubric>, dynamic language, localized eval/feedback, preserve (None, None)
│   │   │   └── speech_to_text_v2.py                                          # Modify: match language_codes on recognizer lookup/cache
│   │   └── sqlalchemy/
│   │       ├── pedagogical_rubric.py                                         # Add: SQLAlchemy queries + explicit-column PostgreSQL ON CONFLICT upserts
│   │       └── unit_of_work.py                                               # Modify: instantiate new repositories
│   ├── helpers/
│   │   ├── prompt_safety.py                                                  # Modify: localized fallbacks (pt-BR/en-US/es-ES), pedagogical_rubric breakout regex, rubric sanitizer
│   │   └── util.py                                                           # Modify: ASCII/safe convert_number_to_written_text, language-aware clear_spelling_words
│   ├── routers/
│   │   ├── __init__.py                                                       # Modify: export pedagogical_rubrics_router
│   │   ├── pedagogical_rubrics/{__init__,endpoints,schemas}.py               # Add: admin CRUD + /settings routes (/settings before /{grade})
│   │   ├── processor/{endpoints,schemas}.py                                  # Modify: require grade on 4 generate_*; live lookup outside UoW on process()
│   │   └── exams/endpoints.py                                                # Modify: live rubric/language lookup outside UoW on get_user_exam()
│   ├── dependencies.py                                                       # Modify: bind rubric/settings query ports; wire KBProcessorService; pass language in get_speech_to_text
│   └── factory.py                                                            # Modify: mount pedagogical_rubrics_router at /api/v1/pedagogical-rubrics
└── tests/
    ├── conftest.py                                                           # Modify: update MockGenAI signatures & valid return shapes (words list, MC dict)
    └── integration/
        ├── test_pedagogical_rubrics_and_calibration.py                       # Add: CRUD, auth, 422 grade, calibration, prompt safety, STT language_codes, DB teardown
        ├── test_vertex_rest_and_stt_upgrade.py                               # Modify: bind rubric/lang ports, pass grade in characterization test, add language_codes to STT stubs
        ├── test_gcp_credentials_selection.py                                 # Modify: add language_codes=["pt-BR"] to STT recognizer stubs
        ├── test_pubsub_push_auth_and_integrity.py                            # Modify: accept language kwarg in get_speech_to_text & get_right_count_user_result stubs
        └── test_prompt_injection_evaluate_test.py                            # Modify: accept rubric/language kwargs in test monkeypatches; assert localized fallbacks

src/Frontend/
├── src/
│   ├── api/api.ts                                                            # Modify: support PUT + params in remakeRequest; return retried response instead of Promise.resolve()
│   ├── app/[locale]/(signed)/admin/pedagogical-rubrics/page.tsx              # Add: Admin rubrics & global idiom page
│   ├── components/
│   │   ├── index.ts                                                          # Modify: export PedagogicalRubrics
│   │   ├── exams/Exams.tsx                                                   # Modify: key ExamFormHandler by options.mode
│   │   ├── user-exams/UserExams.tsx                                          # Modify: render FormCreateExam/FormEditExam via ExamFormHandler (with QuestionsProvider)
│   │   ├── menu/Menu.tsx                                                     # Modify: add /admin/pedagogical-rubrics link (admin scope)
│   │   ├── pedagogical-rubrics/{PedagogicalRubrics,FormPedagogicalRubric}.tsx # Add: idiom switcher, view-language tabs, 12-grade table, wide edit drawer, reset action
│   │   ├── text-editor/TextEditor.tsx                                        # Modify: gate generation on selectedGrade
│   │   └── visors/QuestionsEditor.tsx                                        # Modify: gate word generation on selectedGrade, pass preview, clamp quantity 1..200
│   ├── constants/{endpoints,enums}.ts                                        # Modify: add rubric endpoints; fix '3ª Ano' -> '3º Ano'
│   ├── context/questions.tsx                                                 # Modify: useWatch grade, default '', ignore stale localStorage grade when questions empty, error toasts, fix words indexing
│   ├── forms/
│   │   ├── exam/{FormCreateExam,FormEditExam,FormQuestions,schema}.tsx/.ts   # Modify: ENUM_GRADE_OPTIONS, grade above questions, z.enum grade, fix FormCreateExam.tsx:49, !isEditable lock, onValueChange warning
│   │   └── pedagogical-rubric/schema.ts                                      # Add: Zod validation with parameterless root i18n keys
│   ├── interfaces/pedagogical-rubric.ts                                      # Add: TypeScript contracts
│   ├── libs/i18n/
│   │   ├── i18n-config.ts                                                    # Modify (if adding rubrics.json)
│   │   └── languages/{en-US,pt-BR,es-ES}/*.json                              # Modify: add all new keys across common, form, text-editor, toast, dialog (and rubrics if split)
│   └── services/{questions,pedagogical-rubrics}.ts                           # Modify/Add: send grade on generate_*; rubric & settings CRUD client via getURL + encodeURIComponent
└── tests/
    └── pedagogical-rubrics-i18n.test.cjs                                     # Add: plain CommonJS Node test checking enums.ts '3º Ano' + 3-locale i18n key parity
```

---

## 4. Configuration, Data Model, & Limits

### Persisted Database Schema (PostgreSQL)

#### Table `platform_settings` (Singleton)
| Column | Type | Constraints | Default |
|---|---|---|---|
| `id` | `SMALLINT` | `PRIMARY KEY`, `CHECK (id = 1)` | `1` |
| `default_language` | `VARCHAR(10)` | `NOT NULL`, `CHECK (default_language IN ('pt-BR', 'en-US', 'es-ES'))` | `'pt-BR'` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | `now()` (explicitly set on Core upserts) |

#### Table `pedagogical_rubrics` (Sparse Overrides)
| Column | Type | Constraints |
|---|---|---|
| `id` | `UUID` | `PRIMARY KEY` (`DefaultColumns`, explicitly passed in Core upserts) |
| `grade` | `ENUM('grades', create_type=False)` | `NOT NULL` |
| `language` | `VARCHAR(10)` | `NOT NULL`, `CHECK (language IN ('pt-BR', 'en-US', 'es-ES'))` |
| `curriculum_reference` | `VARCHAR(300)` | `NOT NULL` |
| `age_range` | `VARCHAR(50)` | `NOT NULL` |
| `reading_stage` | `VARCHAR(150)` | `NOT NULL` |
| `words_guidelines` | `TEXT` | `NOT NULL` |
| `complex_words_guidelines` | `TEXT` | `NOT NULL` |
| `text_guidelines` | `TEXT` | `NOT NULL` |
| `target_text_word_count_min` | `SMALLINT` | `NOT NULL`, `CHECK (>= 20)` |
| `target_text_word_count_max` | `SMALLINT` | `NOT NULL`, `CHECK (<= 1000 AND target_text_word_count_min <= target_text_word_count_max)` |
| `question_guidelines` | `TEXT` | `NOT NULL` |
| `evaluation_and_feedback_guidelines` | `TEXT` | `NOT NULL` |
| `created_at`, `updated_at` | `TIMESTAMPTZ` | `NOT NULL` (`DefaultColumns`, explicitly set on Core upserts) |
| **Unique** | `(grade, language)` | `UNIQUE (grade, language)` (`uq_pedagogical_rubric_grade_language`) |

### Validation & Runtime Limits

| Parameter / Field | Limit | Enforced At |
|---|---|---|
| `grade` | Must be one of the 12 `models.Grades` enum values | FastAPI/Pydantic v1 (`422`), Frontend Zod `z.enum(ENUM_GRADE)` |
| `language` / `default_language` | `"pt-BR"`, `"en-US"`, or `"es-ES"` | Pydantic v1 (`422`), DB `CHECK`, Frontend Zod |
| `curriculum_reference` | `1..300` chars (trimmed, non-blank) | Pydantic v1 + Frontend Zod |
| `age_range` | `1..50` chars (trimmed, non-blank) | Pydantic v1 + Frontend Zod |
| `reading_stage` | `1..150` chars (trimmed, non-blank) | Pydantic v1 + Frontend Zod |
| `words_guidelines`, `complex_words_guidelines`, `text_guidelines`, `evaluation_and_feedback_guidelines` | `1..1500` chars each (control chars & dangerous HTML rejected/stripped) | Pydantic v1 + `prompt_safety` + Frontend Zod |
| `question_guidelines` | `1..2000` chars (control chars & dangerous HTML rejected/stripped) | Pydantic v1 + `prompt_safety` + Frontend Zod |
| `target_text_word_count_min` / `max` | `20 <= min <= max <= 1000` | Pydantic v1 `@root_validator` + DB `CHECK` + Frontend Zod |
| Exam Q1 (`WORDS`) / Q2 (`COMPLEX_WORDS`) form caps | Fixed at `60` / `40` words (unchanged) | `src/Frontend/src/forms/exam/schema.ts` |
| `generate_words.qty_words` | `1..200` (unchanged) | `GenerateWord` schema + Frontend `QuestionsEditorWords` guard |
| `generate_multiple_choice.qty_options` | `2..10` (unchanged) | `GenerateMultipleChoice` schema |
| `generate_text.subject` | `0..500` chars, optional (`default=""`) | `processor/endpoints.py` |

### Language Mapping Table

| Platform `default_language` | Gemini Output Directive | Cloud STT v2 `language_codes` | `espeak` (`phonemizer`) | `util.word_dict` |
|---|---|---|---|---|
| `pt-BR` (default) | Brazilian Portuguese (`pt-BR`) | `["pt-BR"]` | `"pt-br"` | `"pt-BR"` |
| `en-US` | American English (`en-US`) | `["en-US"]` | `"en-us"` | `"en-US"` |
| `es-ES` | Spanish (`es-ES`) | `["es-ES"]` | `"es"` | `"es-ES"` |

### Built-in Target Reference-Text Word-Count Progression (Default Catalog Baseline)
- `1º Ano`: `40–70` · `2º Ano`: `70–110` · `3º Ano`: `100–140` · `4º Ano`: `130–180` · `5º Ano`: `160–220`
- `6º–7º Ano`: `200–270` · `8º–9º Ano`: `240–320` · `1ª–3ª Série` (High School): `280–400`

### API Endpoint Contracts (Summary)

- **`GET /api/v1/pedagogical-rubrics/settings`** (`admin`) → `200`: `{"default_language": "pt-BR", "updated_at": "..."}`
- **`PUT /api/v1/pedagogical-rubrics/settings`** (`admin`) — body `{"default_language": "en-US"}` → `200`: `{"default_language": "en-US", "updated_at": "..."}`
- **`GET /api/v1/pedagogical-rubrics?language=pt-BR`** (`admin`; `language` optional, defaults to active `default_language`) → `200`: `{"language": "pt-BR", "default_language": "pt-BR", "items": [PedagogicalRubricGet × 12]}`
- **`GET /api/v1/pedagogical-rubrics/{grade}?language=pt-BR`** (`admin`; `language` optional, defaults to active `default_language`) → `200`: `PedagogicalRubricGet`
- **`PUT /api/v1/pedagogical-rubrics/{grade}`** (`admin`) — body `PedagogicalRubricUpsert` (`language` required + all structured rubric fields) → `200`: `PedagogicalRubricGet` (`is_customized: true`)
- **`DELETE /api/v1/pedagogical-rubrics/{grade}?language=pt-BR`** (`admin`; `language` **required** query param so a missing query param never accidentally resets the wrong language's override) → `200`: `PedagogicalRubricGet` (restored built-in default with `is_customized: false`)
- **`POST /api/v1/processor/generate_words`** (`admin`) — body `{qty_words, question_type, words?, grade}` → `200`: `{words: [...]}`
- **`GET /api/v1/processor/generate_text?subject=...&grade=...`** (`admin`) → `200` (`media_type="text/plain"`): generated text
- **`POST /api/v1/processor/generate_multiple_choice`** (`admin`) — body `{qty_options, text_data?, user_input?, block_questions?, grade}` → `200`: `{question, answers}`
- **`POST /api/v1/processor/generate_question`** (`admin`) — body `{question_type, user_input?, text_data?, block_questions?, question_theme?, grade}` → `200`: `{question}`

---

## 5. Error Responses & Failure Handling Contract

| Scenario | HTTP Status | Response Shape / Behavior (Verified Against `helpers/auth.py` & `middleware.py`) |
|---|---|---|
| Missing `Authorization` header on any rubric/settings or `generate_*` route | `403` | FastAPI `HTTPBearer(auto_error=True)` (`helpers/auth.py:70`): `{"detail": "Not authenticated"}` |
| Expired/malformed JWT token | `401` | `errors.TokenExpired` (`helpers/auth.py:232`): `{"status_code": 401, "code": "token_expired_or_invalid", "message": ...}` |
| Authenticated non-admin caller (scope mismatch) or revoked/missing session | `401` | `helpers/auth.py:218-240`: `fastapi.HTTPException(status_code=401, detail="You don't have enough permission to do it.")` |
| Missing or invalid `grade` on any of the 4 `/api/v1/processor/generate_*` endpoints or `/{grade}` path param, or missing `language` on `DELETE /{grade}` | `422` | Standard FastAPI / Pydantic v1 validation error (`{"detail": [...]}`) |
| Invalid `language` / `default_language`, empty/over-length rubric text, `target_text_word_count_min > target_text_word_count_max`, or active HTML/script markup (`<script>`, `javascript:`) | `422` | Standard FastAPI / Pydantic v1 validation error (`{"detail": [...]}`) |
| `DELETE /api/v1/pedagogical-rubrics/{grade}?language=...` when already using built-in default | `200` (idempotent reset) | Returns effective built-in default (`is_customized: false`) — never `404` (avoiding `api.ts:124-132` silent `undefined`) |
| Transient DB error during `evaluate_test` or `get_exam_feedback` rubric lookup | Fail-safe fallback | Log warning (no PII); preserve already-resolved `platform_language` (or default `pt-BR` if language lookup itself failed) and fall back to `get_default_rubric(exam.grade, platform_language)` |
| Orphaned `pending_euq.exam is None` in `processor/endpoints.py:process` | Fail-safe fallback | Log warning (no PII) and proceed with `rubric=None` + `platform_language` rather than raising `AttributeError` |
| Gemini Vertex AI call fails or returns malformed JSON in `evaluate_test` | Preserved existing contract | Returns **`(None, None)`** for substantive speech (`generative_ai.py:992`, `prompt_safety.py:298-300` — never fabricates a failing `False` verdict); returns `(False, get_empty_answer_fallback(language))` for empty speech (`L990-991`) |
| Suspected prompt injection or echoed student audio in `evaluate_test` | Existing fail-closed defense | Returns `(False, localized_fallback)` via `prompt_safety.get_injection_fallback(language)` / `validate_evaluation_result(..., language=language)` |
| Frontend admin attempts Generate without selecting a grade | Blocked in UI + pre-loading guard | Controls disabled while `!selectedGrade`; callback checks `!currentGrade` **before** `setLoading(true)` and shows `toast.error(...)` |
| Frontend admin changes `grade` while `questions.length > 0` | Non-blocking warning (user-initiated `onValueChange` only) | Shows `toast.warning(...)` + inline Tailwind banner; keeps questions intact; subsequent generations send the new `grade` |

---

## 6. What Must Not Change (System Invariants)

1. **No changes to `exams`, `questions`, `exams_users`, `exams_users_questions`, `groups`, `organizations`, or `series` table schemas** (and never drop or alter the shared PostgreSQL `"grades"` ENUM in `downgrade()`).
2. **No changes to Pub/Sub message schemas** (`QuestionMessage`, `ReprocessedMessage`, `PubsubData`) or Pub/Sub OIDC verification (`test_pubsub_push_auth_and_integrity.py`). `evaluate_test` derives `exam.grade` strictly from PostgreSQL (`pending_euq.exam.grade`), never from Pub/Sub payload fields.
3. **No changes to Backend Pydantic v1 (`^1.10.9`) or Vertex AI v1 REST transport (`httpx` + `google-auth`, `gemini-4-hydrogen` on `global`, `thinkingLevel="LOW"`, omitting `temperature` when `_ENABLE_GEMINI_4_UPGRADE=true`)**.
4. **No weakening of prompt-injection, XSS, `(None, None)` transient-error, or auth invariants:**
   - `_DATA_ONLY_POLICY` (keeping `"REGRA DE SEGURANÇA OBRIGATÓRIA"`), `prompt_safety.detect_prompt_injection`, `prompt_safety.validate_evaluation_result`, `prompt_safety.sanitize_feedback_text`, `responseSchema` controlled generation, and XML escaping remain intact and take strict precedence over `<pedagogical_rubric>`.
   - `user_parts` ordering is preserved (never insert `<pedagogical_rubric>` at index `0`; omit it entirely when `rubric is None`).
5. **No changes to Cloud SQL connection pool bounds** (`_DB_POOL_SIZE=2`, `_DB_MAX_OVERFLOW=2`, Gunicorn workers `2`, Cloud Run `--max-instances=2`), and **never** nest `SessionFactory` queries inside an open `UnitOfWork`.
6. **No changes to Frontend Q1 (`60` words) / Q2 (`40` words) exam validation limits** or `@radix-ui` `pnpm.overrides` (`tests/radix-react19-ref.test.cjs`).
7. **No changes to `src/Agent/`, `src/IAC/`, or `src/Backend/src/api/adapters/google/themes/*.txt`**.
8. **No touching or reading of private/gitignored files** (`.env`, service account JSONs, Terraform state/tfvars, `deploy.py`, `local_pubsub_forwarder.py`).

---

## 7. Code Style & Reference Patterns

### Backend — `PlatformSetting` & `PedagogicalRubric` Models + Explicit Core Upsert
```python
# Source: https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#using-enum-with-array
# Source: https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#insert-on-conflict-upsert
class PlatformSetting(db.Base):
    __tablename__ = "platform_settings"
    __table_args__ = (
        sa.CheckConstraint("id = 1", name="ck_platform_settings_singleton"),
        sa.CheckConstraint(
            "default_language IN ('pt-BR', 'en-US', 'es-ES')",
            name="ck_platform_settings_language",
        ),
    )

    id: Mapped[int] = mapped_column(sa.SmallInteger, primary_key=True, default=1)
    default_language: Mapped[str] = mapped_column(sa.String(10), nullable=False, default="pt-BR")
    updated_at: Mapped[db.DateTime] = mapped_column(
        init=False,
        default_factory=time_now,
        onupdate=time_now,
        server_default=sa.func.now(),
    )

# In SQLAlchemy repository upsert (explicitly pass id/created_at/updated_at since DefaultColumns uses dataclass default_factory):
now = time_now()
stmt = psql.insert(models.PedagogicalRubric).values(
    id=uuid.uuid4(),
    grade=grade,
    language=language.value,
    created_at=now,
    updated_at=now,
    **payload_fields,
)
upsert_stmt = stmt.on_conflict_do_update(
    index_elements=[models.PedagogicalRubric.grade, models.PedagogicalRubric.language],
    set_={**{k: getattr(stmt.excluded, k) for k in payload_fields}, "updated_at": now},
)
```

### Backend — FastAPI Route Ordering
```python
# Source: https://fastapi.tiangolo.com/tutorial/path-params/#order-matters
@router.get("/settings", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])])
async def get_settings(...) -> schemas.PlatformLanguageGet: ...

@router.put("/settings", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])])
async def update_settings(...) -> schemas.PlatformLanguageGet: ...

@router.get("/{grade}", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])])
async def get_rubric(grade: models.Grades = fastapi.Path(...), ...) -> schemas.PedagogicalRubricGet: ...
```

### Backend — Cloud STT v2 Recognizer Matching by Model + Language
```python
# Source: https://cloud.google.com/speech-to-text/v2/docs/supported-languages
for recognizer in recognizers:
    lang_codes = getattr(recognizer, "language_codes", None) or ()
    if recognizer.model == self.model_type and language in lang_codes:
        self._RECOGNIZER_CACHE[cache_key] = recognizer.name
        return recognizer.name
```

### Frontend — Canonical `ENUM_GRADE_OPTIONS`, `useWatch`, & Controlled Radix Select
```tsx
// Source: https://react-hook-form.com/docs/usewatch
// Source: https://www.radix-ui.com/primitives/docs/components/select
const selectedGrade = useWatch({ control: form.control, name: 'grade' });
const questions = useWatch({ control: form.control, name: 'questions' }) ?? [];
const hasGrade = Boolean(selectedGrade && selectedGrade.trim().length > 0);

// User-initiated grade change warning only inside onValueChange (never in useEffect):
const handleGradeChange = (nextGrade: string) => {
    const prevGrade = form.getValues('grade');
    if (prevGrade && nextGrade !== prevGrade && questions.length > 0) {
        setGradeChangedWarning(true);
        toast.warning(t('toast.warnings.form.exam_grade_changed'));
    }
    field.onChange(nextGrade);
};

// Always source from canonical 12-item ENUM_GRADE_OPTIONS (never paginated getSeries()):
<Select value={field.value || ''} onValueChange={handleGradeChange} disabled={!isEditable || field.disabled || preview}>
    <FormControl>
        <SelectTrigger>
            <SelectValue placeholder={t('form.exam.create.grade_placeholder')} />
        </SelectTrigger>
    </FormControl>
    <SelectContent>
        {ENUM_GRADE_OPTIONS.map((option) => (
            <SelectItem key={option.value} value={option.value}>
                {option.name}
            </SelectItem>
        ))}
    </SelectContent>
</Select>
```

---

## 8. Commands

- **Backend (`src/Backend/`):**
  - Migrate: `make migrate` (or `poetry run alembic upgrade head`)
  - Targeted tests: `poetry run pytest tests/integration/test_pedagogical_rubrics_and_calibration.py tests/integration/test_prompt_injection_evaluate_test.py tests/integration/test_vertex_rest_and_stt_upgrade.py tests/integration/test_gcp_credentials_selection.py tests/integration/test_pubsub_push_auth_and_integrity.py -vvv`
  - Full backend tests: `make test`
  - Lint & strict type-check (**0 errors on all new files; 0 new diagnostics relative to baseline on modified legacy files**):
    `poetry run ruff check <touched_files> && MYPYPATH=src poetry run mypy --config-file=mypy.ini --follow-imports=silent <touched_files>`
- **Frontend (`src/Frontend/`):**
  - Validate all gates: `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`
  - Dev server: `pnpm dev`

---

## 9. Testing Strategy

1. **Backend Integration & Unit Tests (`src/Backend/tests/integration/test_pedagogical_rubrics_and_calibration.py`, `@pytest.mark.asyncio`):**
   - **Mandatory DB teardown:** Use a fixture/teardown that resets `platform_settings.default_language = "pt-BR"` and deletes test overrides in `pedagogical_rubrics` after every test (preventing session-scoped DB contamination of downstream tests such as `test_prompt_injection_evaluate_test.py`).
   - **Built-in Catalog Completeness:** Assert `DEFAULT_PEDAGOGICAL_RUBRICS` covers all `12 × 3 = 36` `(Grades, SupportedLanguage)` pairs with `20 <= min <= max <= 1000`.
   - **Rubrics & Settings CRUD + Auth:**
     - `unauthenticated_client` (missing header) receives `403 {"detail": "Not authenticated"}`; authenticated non-admin receives `401`.
     - `GET /settings` defaults to `pt-BR`; `PUT /settings` persists `en-US`/`es-ES` atomically; invalid language returns `422`.
     - `GET /pedagogical-rubrics` returns 12 grades (`is_customized: false`); `PUT /{grade}` (URL-encoded `1%C2%BA%20Ano`, `1%C2%AA%20S%C3%A9rie`) upserts (`is_customized: true`); `DELETE /{grade}?language=...` restores default (`200`, idempotent); omitting `?language` on `DELETE`, setting `min > max`, or submitting `<script>` returns `422`.
   - **Strict Generation Endpoints & Calibration:**
     - Missing or invalid `grade` on all 4 `/api/v1/processor/generate_*` endpoints returns `422`.
     - Mocked `httpx.Client` tests verify `1º Ano` vs. `3ª Série` emit distinct `<pedagogical_rubric>` payloads and word-count bounds (`generate_text`), empty `subject` omits `<subject>`, switching `default_language` updates output language directives across all 6 `GenerativeAI` methods and metric labels in `get_exam_feedback`, and `<pedagogical_rubric>` is appended *after* existing `user_parts` (and omitted when `rubric is None`).
     - Prompt-safety tests verify adversarial `<pedagogical_rubric>` content stays subordinate to `_DATA_ONLY_POLICY` + `responseSchema`, student transcripts containing `<pedagogical_rubric>` trigger `detect_prompt_injection`, localized fallbacks return `pt-BR`/`en-US`/`es-ES`, and transient Vertex AI error in `evaluate_test` still returns `(None, None)`.
   - **Live Evaluation/Feedback & Multi-Idiom STT/Phonemes:**
     - Verify `process` (`_handle`) passes DB `exam.grade` (safely handling `pending_euq.exam is None`) and `default_language` to `evaluate_test`, `get_speech_to_text`, and `process_result.get_right_count_user_result`.
     - Verify `get_user_exam` resolves rubric/language outside any open `UnitOfWork` and passes them to `get_exam_feedback`.
     - Verify `KBProcessorService` passes `default_language` into `get_speech_to_text`.
     - Verify `SpeechToTextV2` & `SpeechToTextV2Chirp` never reuse a `pt-BR` recognizer when initialized with `en-US` or `es-ES`.
     - Verify `phonemes.py` (`pt-br`/`en-us`/`es`), `process_result.py` (`¿`/`¡` stripping), `util.clear_spelling_words` (preserving `"a"`, `"I"`, `"as"` in `en-US`), and `util.convert_number_to_written_text` (ASCII/unknown-locale guard).
2. **Updated Existing Integration Suites:** Adapt the 4 affected test suites listed in the Affected Files Map (`test_vertex_rest_and_stt_upgrade.py`, `test_gcp_credentials_selection.py`, `test_pubsub_push_auth_and_integrity.py`, `test_prompt_injection_evaluate_test.py`) without reducing security coverage.
3. **Frontend Validation:**
   - Run `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`.
   - Add `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs` (plain CommonJS Node ≥20, no TS transpiler) asserting `THIRD_ELEMENTARY_SCHOOL = '3º Ano'` in `src/constants/enums.ts` and key parity across `en-US`, `pt-BR`, and `es-ES` JSON message bundles for all newly added keys.

---

## 10. Boundaries

- **Always:**
  - Keep Backend schemas on Pydantic v1 (`orm_mode = True`, `.dict()`, `from_orm()`).
  - Guard all new routes with `fastapi.Security(auth.get_token, scopes=["admin"])`, and register static `/settings` before dynamic `/{grade}`.
  - Use `create_type=False` when referencing PostgreSQL `"grades"` ENUM in new tables/migrations; pass `id`, `created_at`, `updated_at` explicitly on Core `ON CONFLICT` upserts.
  - Resolve `SessionFactory` query ports **outside** open `UnitOfWork` blocks.
  - Use `ENUM_GRADE_OPTIONS` (all 12 canonical grades) on exam forms, `useWatch` for reactive gating, parameterless root i18n keys on all Zod validators, and 4-space ESLint indentation.
  - Add every new Frontend translation key to all 3 locales (`en-US`, `pt-BR`, `es-ES`).
- **Ask first:**
  - Before running `alembic upgrade head` against a production/staging Cloud SQL instance or any destructive SQL operation.
  - Before adding any new Python/Node package or modifying `src/IAC/` Terraform files.
  - Before changing `exams` table schema or `QuestionTheme` `.txt` files.
- **Never:**
  - Read, log, or commit `.env`, service-account JSONs, Terraform state/tfvars, `deploy.py`, or `local_pubsub_forwarder.py`.
  - Drop or alter the shared PostgreSQL `"grades"` ENUM in `downgrade()`.
  - Render `<SelectItem value="">` in Radix UI Select.
  - Fabricate `ai_is_correct=False` on transient Vertex AI errors in `evaluate_test`, trust Pub/Sub payloads for `exam.grade`, or allow `<pedagogical_rubric>` to weaken `_DATA_ONLY_POLICY` / `responseSchema`.

---

## 11. Success Criteria

- [ ] `FormCreateExam` and `FormEditExam` render `grade` above `questions` using all 12 canonical `ENUM_GRADE_OPTIONS`; Create starts with `grade: ""` (ignoring stale `localStorage['crud-storage']` grades when `questions` is empty) and disables adding/generating questions until a grade is selected; user-initiated grade changes with existing questions show a warning toast + inline banner and apply the new grade to subsequent generations.
- [ ] `api.ts` 401 refresh retries `PUT` requests, forwards `config.params`, and returns the retried `AxiosResponse`.
- [ ] All 4 `/api/v1/processor/generate_*` endpoints require `grade: models.Grades` (`422` when missing/invalid) and modulate Gemini output via the active `(grade, default_language)` rubric.
- [ ] `evaluate_test` (preserving `(None, None)` on transient errors) and `get_exam_feedback` (resolving outside `UnitOfWork`) use the live active `(exam.grade, default_language)` rubric, and `prompt_safety.py` fallbacks + `get_exam_feedback` labels are localized across `pt-BR`, `en-US`, and `es-ES`.
- [ ] `/api/v1/pedagogical-rubrics` CRUD + `/settings` global idiom endpoints work end-to-end with admin-only auth, built-in 12×3 defaults, atomic PostgreSQL upserts, and idempotent reset-to-default (requiring `?language`), exposed via `/admin/pedagogical-rubrics` with global idiom control + view-language tabs localized in `en-US`, `pt-BR`, and `es-ES`.
- [ ] Cloud STT v2 (`SpeechToTextV2`, `SpeechToTextV2Chirp`, including `KBProcessorService`), `phonemize_data_list` (`espeak`), `process_result.py`, and `util.py` dynamically honor `default_language` and match GCP recognizers by both `model` and `language_codes`.
- [ ] All new & existing Backend and Frontend tests, `ruff`, strict `mypy` (0 errors on new files, 0 new diagnostics on modified legacy files), `eslint`, `tsc --noEmit`, and `next build` pass with zero regressions.

---

## 12. Open Questions & Post-Deploy Manual Checks

No blocking product or architectural questions remain open. Before promoting to production, execute these post-implementation / staging checks covering the items flagged `UNVERIFIED` in the source-reconciled intent:

1. **Docker `espeak` Voice Verification:** Run `docker build` on `src/Backend` and execute `phonemize --list-languages --backend espeak` inside the Debian Bookworm container to confirm `pt-br`, `en-us`, and `es` voices are present.
2. **Staging Multi-Idiom Cloud STT v2 Smoke Test:** Switch `default_language` to `en-US` and `es-ES` in staging and submit sample word + phrase recordings to confirm live `chirp_3` (`us`) and `latest_long` (`global`) recognizer creation, `enable_word_time_offsets`, and transcript quality.
3. **Staging Live `gemini-4-hydrogen` Calibration & Rubric-Precedence Check:** Generate sample `1º Ano` vs. `3ª Série` exams across `pt-BR`, `en-US`, and `es-ES`, and verify both age-appropriate complexity differentiation and resistance to instruction-like text in a custom rubric.

---

## 13. Doubt-Driven Reconciliation Log (Cycle 1 — Single-Model Fresh-Context Review)

*(Cross-model second opinion offered to user and skipped per user choice; proceeding with single-model findings verified directly against source files.)*

| ID | Finding Summary | Classification | Resolution Applied in Spec |
|---|---|---|---|
| B1 | `PlatformSetting` `updated_at: Mapped[db.DateTime]` after defaulted fields crashes at import time under `MappedAsDataclass` (`db.py:35-44`) | **Valid + actionable** | Declared `updated_at` with `init=False, default_factory=time_now, onupdate=time_now, server_default=sa.func.now()` (§3, §7) |
| B2 | Core `psql.insert(...).on_conflict_do_update` omits `DefaultColumns` `id`/`created_at`/`updated_at` (`NotNullViolationError`) & skips `onupdate` | **Valid + actionable** | Explicitly supply `id`, `created_at`, `updated_at` in `.values(...)` and `updated_at` in `set_={...}` (§3, §7) |
| B3 | `evaluate_test` returns `(None, None)` on Vertex AI error (`generative_ai.py:992`, `prompt_safety.py:298-300`), not `(False, GENERIC_EVALUATION_FALLBACK_FEEDBACK)`; `L912`/`L991` hardcoded `pt-BR` | **Valid + actionable** | Preserved `(None, None)` in §5/§6 and added localization at `generative_ai.py:912,991` (§3) |
| B4 | 4 existing Backend integration test suites break unless updated & `user_parts` ordering preserved | **Valid + actionable** | Added all 4 test files to Affected Files Map (§3), mandated appending `<pedagogical_rubric>` after existing parts & omitting when `rubric is None` (§3, §6) |
| B5 | Auth error shapes in §5 didn't match `auth.py:70,218-241` (`HTTPBearer` → `403`, scope mismatch → `401`) | **Valid + actionable** | Corrected §5 & §9 to exact `auth.py` status codes and JSON payloads |
| B6 | Session-scoped DB tests (`conftest.py`) risk contaminating `test_prompt_injection_evaluate_test.py` via singleton `platform_settings` | **Valid + actionable** | Mandated per-test teardown restoring `pt-BR` and deleting rubric overrides (§9) |
| B7 | Nested `SessionFactory` query inside open `uow` in `exams/endpoints.py:214-232` risks deadlocking 4-connection pool | **Valid + actionable** | Mandated resolving `platform_language`/`rubric` and calling Gemini outside open `UnitOfWork` blocks (§3, §6, §10) |
| B8 | `_DATA_ONLY_POLICY` contradicted `<pedagogical_rubric>` in `user_parts`, and `_PROMPT_INJECTION_PATTERNS` lacked `pedagogical_rubric` | **Valid + actionable** | Added explicit carve-out in `_DATA_ONLY_POLICY` (keeping `"REGRA DE SEGURANÇA OBRIGATÓRIA"`) and added `pedagogical_rubric` to breakout regex (§3) |
| B9 | Missed `get_speech_to_text` caller in `KBProcessorService` (`knowledge_base_processor.py:96-98`) | **Valid + actionable** | Wired `get_platform_language` into `KBProcessorService` (§3) |
| B10 | Dropped FK on `ExamUserQuestion.exam_id` (`2fa71d14d1f1`) means `pending_euq.exam` can be `None` | **Valid + actionable** | Added explicit `None` guard in `processor/endpoints.py:process` (§3, §5) |
| B11 | `MockGenAI` in `conftest.py:150-166` returned invalid shapes (`"word"`, `{}`) for HTTP endpoint tests | **Valid + actionable** | Updated `conftest.py` spec to return valid `["word"]` and MC dict (§3) |
| B12 | Multi-idiom edge cases (`¿`/`¡`, `clear_spelling_words` `"a"`/`"I"`/`"as"`, Unicode digits, empty `subject`, `evaluate_test` local `rubric` collision, Portuguese metric labels, `generate_text` `media_type`) | **Valid + actionable** | Resolved all 7 edge cases explicitly in §3 & §9 |
| B13 | Pre-existing `mypy` (15) & `ruff` (5) errors on touched legacy files | **Valid trade-off** | Scoped gate in §8/§11 to 0 errors on new files & 0 new diagnostics vs. baseline on modified legacy files |
| B-Low | Minor typos (`get_fallback_feedback`, handler names `process`/`get_user_exam`, `DELETE` `?language`, transient fallback preserving `platform_language`) | **Valid + actionable** | Corrected across §3, §4, §5 |
| F1 | Exam grade `<Select>` bound to paginated `getSeries()` (`PAGE_SIZE=10`, shared `usePaginationStore`) truncates 2 of 12 grades & breaks on search | **Valid + actionable** | Switched `FormCreateExam` & `FormEditExam` to canonical `ENUM_GRADE_OPTIONS` (§3, §7) |
| F2 | `api.ts:26-48,118-121` 401 refresh lacks `case "PUT"`, drops `config.params`, and discards `data` | **Valid + actionable** | Added `api.ts` fix to §3 & Affected Files Map + `getURL` query encoding |
| F3 | `localStorage['crud-storage']` persists stale `'3ª Série'`, plus `questions.tsx:165,170` unsafe indexing & `control` switching | **Valid + actionable** | Forced `grade: ''` on Create when `questions` empty, fixed words indexing, keyed `ExamFormHandler` by `options.mode` (§3) |
| F4 | `FormCreateExam.tsx:49` `const { questions } = form.watch('questions')` is always `undefined` | **Valid + actionable** | Replaced with `useWatch({ control, name: 'questions' }) ?? []` (§3, §7) |
| F5 | `FormEditExam.tsx` static `['exam']` cache key, `<Select key={field.value}>`, missing `!isEditable`, `SchemaEditExamDefaultValues.grade = THIRD_HIGH_SCHOOL` | **Valid + actionable** | Fixed all 5 hazards; warning fires exclusively in user `onValueChange` (§3, §7) |
| F6 | `UserExams.tsx:214-216` renders `FormCreateExam`/`FormEditExam` without `QuestionsProvider` | **Valid + actionable** | Wrapped via `<ExamFormHandler>` in `UserExams.tsx` (§3) |
| F7 | `SchemaCreateExam`/`SchemaEditExam` accepted any non-empty string instead of 12 `ENUM_GRADE` values | **Valid + actionable** | Tightened both Zod schemas to `z.enum(ENUM_GRADE)` (§3, §4) |
| F8 | `components/ui/form.tsx:148-151` passes every Zod error straight to root `next-intl` `t()` | **Valid + actionable** | Mandated registered parameterless root i18n keys on all Zod validators (§3, §10) |
| F9 | Silent generation error swallowing & `!currentGrade` guard risking permanent `setLoading(true)` lockout | **Valid + actionable** | Moved `!currentGrade` guard before `setLoading(true)` and added `toast.error` on catch (§3, §5) |
| F10 | Missing `text-editor.json`, `grade_placeholder`, `Alert` primitive, `FormQuestions` `<Select>` / `QuestionsEditorWords` `preview`+`quantity` gating, `/admin/pedagogical-rubrics` RBAC/`retry: false`/view-language tabs/light-mode text/Sheet width/icon | **Valid + actionable** | Incorporated all UI, RBAC, TanStack Query, styling, and i18n requirements into §3 |
| F11 | `pnpm test` (`node --test tests/*.test.cjs`) has no TypeScript transpiler | **Valid + actionable** | Specified plain CommonJS `.test.cjs` test parsing `enums.ts` and importing JSON bundles directly (§3, §9) |
