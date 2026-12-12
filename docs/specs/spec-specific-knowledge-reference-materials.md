# Spec: Dynamic Reference Materials for Specific Knowledge Questions

**Status:** Draft (Doubt-Verified & Reconciled — Pending Human Approval)  
**Date:** 2026-12-12  
**Source Intent:** [`docs/intents/intent-specific-knowledge-reference-materials.md`](../intents/intent-specific-knowledge-reference-materials.md)  
**Scope Check (Phase 0):** Single cohesive capability change inside the existing AIRA system (Reference Materials domain/library + hybrid extraction pipeline + Specific Knowledge exam/generation/grading integration + Admin/Exam UI). All slices share one canonical `reference_materials` contract and zero new external subsystems; a single scoped specification under `docs/specs/` is used rather than splitting into separate root capability specs.

---

## Assumptions Surfaced

1. **Zero new Python or npm dependencies are required:** Plain text/Markdown/HTML (`html.parser`), Office OOXML `.docx`/`.pptx` (hardened stdlib `zipfile` + `xml.etree.ElementTree` backed by `expat_2.7.4`), PDF text extraction & scanned-PDF page batching (`pypdf 5.4.0`), OCR (existing Vertex AI Gemini REST client via `httpx`), and audio/video (`ffmpeg-python 0.2.0` + `SpeechToTextV2`) are all supported by already-installed packages.
2. **Zero Terraform (`src/IAC/`) changes are required:**
   - Uploaded files reuse the existing private GCS bucket `_KB_BUCKET_PATH` (`${project_id}-aira-kb-files`) under isolated prefix `reference-materials/{material_id}/{material_id}.{ext}`.
   - All Gemini multimodal OCR requests (images `<= 14 MB`, and scanned/image-only PDFs split via `pypdf.PdfWriter` into batches of `<= 8` pages and `<= 10 MiB`) use **`inlineData` (base64)** — completely eliminating any requirement for `service-<PROJECT_NUMBER>@gcp-sa-aiplatform.iam.gserviceaccount.com` GCS bucket IAM grants in `src/IAC/04-storage.tf`.
   - Async OCR/media jobs reuse `_KB_PROCESSING_TOPIC` (`kb_processing_topic`) via an explicit message discriminator (`{"job_type": "reference_material", "material_id": "..."}`) handled synchronously (`await`) inside the existing OIDC-verified push endpoint.
3. **One Alembic migration is required:** Adds the `reference_materials` table and nullable FK `questions.reference_material_id -> reference_materials.id` (`ON DELETE RESTRICT`, indexed). Existing `questions.theme` (`questiontheme` PostgreSQL ENUM) stays untouched for legacy backward compatibility. Per repository rules, the pinned single-head revision in `src/Backend/tests/integration/test_no_default_admin_credentials.py` (`e4a7c2b91f30`) will be updated to the new head revision.
4. **Reference Materials are platform-global and strictly `admin`-only:** Like `exams` and `pedagogical_rubrics`, Reference Materials are not scoped by `organization_id`, and students must **never** see `reference_material_id`, metadata, signed URLs, or `extracted_text` on **any** student-accessible endpoint (both `GET /api/v1/users/{user_id}/exams/{exam_id}/questions` and `GET /api/v1/exams/{exam_id}/users/{user_id}`).
5. **Async dispatch is always via `ports.MessagePublisher`:** Both tests (`MockMessagePublisher`) and Cloud Run (`_ENV=dev` and `_ENV=prd`) publish to `_KB_PROCESSING_TOPIC`. An explicit opt-in local-only env flag `_INLINE_REFERENCE_MATERIAL_PROCESSING=true` (default `false`) may be used solely for local developer runs without Pub/Sub push; dispatch must **never** switch based on `_ENV != "prd"`.
6. **Media & scanned-PDF ceilings fit reliably within Cloud Run's default 300s timeout and `InlineOutputConfig`:** Scanned-PDF OCR is bounded at `<= 50 MB` and `<= 100` pages (text-layer PDFs up to `1,000` pages); audio is bounded at `<= 50 MB` and video at `<= 250 MB` (both `<= 30 min`).

---

## 1. Objective

Replace the 3 hardcoded Specific Knowledge reference themes (`Turma da Mônica - Água Boa`, `O Menino Maluquinho`, `The Little Prince`) with a reusable, administrator-managed **Reference Materials library** that grounds both AI question generation and AI student answer evaluation:

1. **Reference Materials Library & Hybrid Ingestion (Backend):** Provide an `admin`-only CRUD + upload + retry + archive/restore + signed-view API backed by a normalized `reference_materials` PostgreSQL table and private GCS object prefix. Pasted text and fast text-extractable documents (`TXT`, `MD`, `HTML`, `DOCX`, `PPTX`, text-layer `PDF`) become `ready` synchronously; images, scanned/image-only `PDF`s (batched Vertex AI Gemini multimodal `inlineData` OCR), and audio/video (`ffmpeg` + plain `SpeechToTextV2` batch transcription) process asynchronously with status tracking and Retry.
2. **Exam Write Enforcement & Legacy Compatibility (Backend):** Require exactly 1 `ready`, non-archived Reference Material on every new `specific_knowledge` question (`POST /api/v1/exams`, `PATCH /api/v1/exams/{exam_id}`, and `POST /api/v1/processor/generate_question`) strictly before Cloud STT phrase-set side effects, while preserving read/preview, unchanged edit, and grading fallback for existing legacy exams referencing `questions.theme`.
3. **Durable Size-Adaptive Grounding & Strict Student Privacy (Backend):** Ground both `generate_question` and `evaluate_test` on durable PostgreSQL `extracted_text` (no ephemeral local ChromaDB dependency across Cloud Run instances/restarts), passing full text up to `30,000` characters or deterministically selecting top relevant chunks for larger documents, while keeping Reference Materials completely absent from all student-accessible exam/result endpoints.
4. **Admin Management & Inline Authoring UX (Frontend):** Add a dedicated `admin`-guarded `/admin/reference-materials` sidebar page (create via paste/upload, inspect file & extracted text, edit title/extracted text while unlocked, archive/restore, retry, hard delete unused) and replace the hardcoded theme dropdown in `QuestionsEditor` with a Reference Material picker + inline collapsible quick upload/paste panel (no nested `<Dialog>`, no nested `<form>`) with resilient polling and ready-state submission gating across all 3 locales (`en-US`, `pt-BR`, `es-ES`).

---

## 2. Tech Stack (Locked Versions in Scope)

- **Backend (`src/Backend/`):** Python `>=3.11,<3.14` (`pyexpat` `expat_2.7.4`), Poetry, `fastapi 0.115.6`, `fastapi-injector 0.6.2`, `injector 0.20.1`, **Pydantic v1** `1.10.19`, `sqlalchemy 2.0.37` (async + `MappedAsDataclass`), `alembic 1.14.0`, `pypdf 5.4.0`, `httpx 0.27.2`, `google-cloud-storage 2.19.0`, `google-cloud-speech 2.29.0`, `google-cloud-pubsub 2.25.0`, `ffmpeg-python 0.2.0`, `python-multipart 0.0.29`, `pytest 8.3.4`, `pytest-asyncio 0.23.8` (`asyncio_mode = "strict"`), `ruff`, `mypy` (`strict = true`). **Zero new packages.**
- **Frontend (`src/Frontend/`):** `next 15.5.29`, `react 18.2.0` (Next bundles React 19 internally), TypeScript `^5`, Tailwind `^3.4.3`, `next-intl 3.26.5` (`en-US`, `pt-BR`, `es-ES`), `react-hook-form 7.51.0`, `zod 3.22.4`, `@tanstack/react-query 5.28.6`, `@radix-ui/react-select 2.0.0`, `@radix-ui/react-dialog 1.0.5`, `axios 1.6.7`, `react-toastify 10.0.4`, `pnpm 9.0.2`. **Zero new packages.**

---

## 3. Commands

Run all commands inside the target subsystem directory (no root task runner exists):

- **Backend (`cd src/Backend`):**
  - Apply migration locally: `make migrate` (runs `poetry run alembic upgrade head`)
  - Targeted tests: `poetry run pytest tests/integration/test_reference_materials.py tests/integration/test_specific_knowledge_grounding.py tests/integration/test_no_default_admin_credentials.py tests/integration/test_pedagogical_rubrics_and_calibration.py tests/integration/test_vertex_rest_and_stt_upgrade.py -vvv`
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
| `src/api/models/reference_material.py` *(new)* | Define `ReferenceMaterialSourceType` (`text`, `file`), `ReferenceMaterialStatus` (`registering`, `processing`, `ready`, `failed`), and `ReferenceMaterial(db.Base, db.DefaultColumns)` with required non-default fields first (`title: Mapped[str]`, `source_type: Mapped[str]`, `status: Mapped[str]`), followed by defaulted optional fields (`description`, `bucket_name`, `file_path`, `original_filename`, `content_type`, `size_bytes`, `error_message`, `extracted_text: Mapped[str | None] = mapped_column(sa.Text, nullable=True, default=None, deferred=True)`, `archived_at: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True), nullable=True, default=None)` — **not** `db.DateTime`, which is a non-nullable `Annotated` alias). Export from `src/api/models/__init__.py`. |
| `src/api/models/exams.py` | Add nullable FK column on `Question` **after** required non-default fields (per `MappedAsDataclass`): `reference_material_id: Mapped[uuid.UUID | None] = mapped_column(sa.ForeignKey("reference_materials.id", ondelete="RESTRICT"), index=True, nullable=True, default=None)`. Do **not** add an eager `lazy="joined"` relationship to `ReferenceMaterial`. Leave `Question.theme` (`psql.ENUM(QuestionTheme)`) intact. |
| `migrations/versions/<ts>-<rev>_add_reference_materials.py` *(new)* | Create `reference_materials` table (with indexes on `(status, archived_at)` and `created_at`), add nullable `questions.reference_material_id` UUID FK (`ON DELETE RESTRICT`) + index `ix_questions_reference_material_id`. Downgrade drops FK/column/table cleanly without touching existing `questiontheme` or `grades` ENUMs. |
| `src/api/errors.py` | Add dedicated `BaseError` subclasses (see Section 5 Error Response Contract): `ReferenceMaterialNotFound` (`404`), `ReferenceMaterialRequired` (`422`), `ReferenceMaterialNotReady` (`422`), `ReferenceMaterialArchived` (`422`), `ReferenceMaterialInUse` (`409`), `ReferenceMaterialLocked` (`409`), `ReferenceMaterialInvalidForQuestionType` (`422`), `UnsupportedReferenceMaterialFormat` (`400`), `ReferenceMaterialTooLarge` (`400`), `ReferenceMaterialExtractionError` (`422`), `ReferenceMaterialInvalidState` (`409`). |
| `src/api/domain/reference_materials.py` *(new)* | Pure domain helpers: canonical extension↔MIME allow-list & alias normalization (`audio/mp3` → `audio/mpeg`, `audio/x-wav` → `audio/wav`, `audio/x-m4a` → `audio/mp4`, `text/x-markdown` → `text/markdown`, empty/`application/octet-stream` from extension); magic-byte / archive verification; filename sanitizer for `Content-Disposition` (strict ASCII `[A-Za-z0-9._-]`); hardened stdlib extractors (`TXT`/`MD`, `HTML` via `html.parser` stripping `<script>`/`<style>`, `DOCX`/`PPTX` via `zipfile` + `xml.etree.ElementTree` with `<!DOCTYPE`/`<!ENTITY` rejection & streamed cumulative byte/entry caps, text-layer `PDF` via `pypdf 5.4.0` with `is_encrypted` handling + scanned-PDF `PdfWriter` page-batch splitter `<= 8` pages & `<= 10 MiB`/batch); deterministic size-adaptive chunk selector (`select_grounding_material(extracted_text, query_text, max_chars=30000)`). |
| `src/api/domain/service/reference_material_processor.py` *(new)* | `ReferenceMaterialProcessorService`: executes synchronous fast extraction on `confirm-upload` (for `TXT`/`MD`/`HTML`/`DOCX`/`PPTX`/text-layer `PDF`; verifies magic bytes via `storage.read_blob_prefix(...)` for async media so a 250 MB video is **never** downloaded synchronously during `confirm-upload`; auto-transitions scanned/image-only `PDF` to `processing` + publishes Pub/Sub job) and asynchronous heavy extraction (images & scanned `PDF` page batches via `gen_ai.extract_text_from_media(...)` using `inlineData`; audio/video via `ffprobe` audio-stream & duration check + `ffmpeg` 16 kHz mono WAV + `speech.transcribe_media(...)` respecting `platform_settings.default_language`), cleaning up `/tmp` files in `finally` (handling `upload_by_file` removal safely), stripping `\x00` NUL bytes, and updating DB status idempotently. |
| `src/api/ports/reference_material.py` *(new)* | Define `ReferenceMaterialRepository` (`create`, `get`, `get_with_text`, `delete`, `count_question_references`, `has_started_referencing_exam`, `get_many_by_ids`), `ListReferenceMaterials` query port (supports `page`, `page_size` including `-1` capped at `500` for picker queries, `q`, `status`, `include_archived`; returns metadata + `reference_count` + `is_content_locked` without loading `extracted_text`), and `GetReferenceMaterial` query port (loads `undefer(extracted_text)` + usage metadata). Export from `src/api/ports/__init__.py`. |
| `src/api/ports/unit_of_work.py` | Add `reference_material_repository: reference_material.ReferenceMaterialRepository` on `UnitOfWork`. |
| `src/api/ports/storage.py` & `src/api/adapters/google/cloud_storage.py` | Add `async def delete_blob(self, path: str) -> None` and `async def read_blob_prefix(self, path: str, max_bytes: int = 8192) -> bytes` to `ports.Storage` and `CloudStorage` (running blocking GCS SDK calls via `asyncio.to_thread`, and wrapping `get_blob_content_type` / `get_blob_size` in `asyncio.to_thread` as well). Strict `mypy` compliant — never access `.client` on `ports.Storage`. |
| `src/api/ports/genai.py` | Extend `generate_question` and `evaluate_test` with optional keyword-only `reference_material_text: str | None = None`, and add `async def extract_text_from_media(self, *, mime_type: str, file_bytes: bytes, language: SupportedLanguage = SupportedLanguage.PT_BR) -> str` for Gemini multimodal `inlineData` OCR. |
| `src/api/ports/speech.py`, `src/api/adapters/google/speech_to_text.py`, & `src/api/adapters/google/speech_to_text_v2.py` | Add `async def transcribe_media(self, *, path: str, sample_rate: int = 16000, channels: int = 1, timeout_seconds: float = 240.0) -> str` on `ports.SpeechToText` (with concrete implementations on `SpeechToTextV2`, plus explicit `NotImplementedError` stubs on v1 `SpeechToText` and `SpeechToTextV2Chirp` so all 3 subclasses remain instantiable and strict-`mypy` clean). `SpeechToTextV2.transcribe_media` runs `BatchRecognize` cleanly **without** `_rerun_audio` 5-second silence re-slicing and **without** `convert_number_to_written_text` rewriting, checks `file_result.error`, and passes `timeout=timeout_seconds` to `await operation.result(...)`. |
| `src/api/adapters/sqlalchemy/reference_material.py` *(new)* | SQLAlchemy 2.0 implementations of `ReferenceMaterialRepository`, `ListReferenceMaterials` (single query with left-join reference counts & `has_started_exam` EXISTS; never loads deferred `extracted_text`), and `GetReferenceMaterial` (uses `.options(sa.orm.undefer(models.ReferenceMaterial.extracted_text))`). |
| `src/api/adapters/sqlalchemy/unit_of_work.py` | Instantiate `self.reference_material_repository = reference_material.ReferenceMaterialRepository(session)`. |
| `src/api/adapters/memory/reference_material.py` *(new)* & `src/api/adapters/memory/unit_of_work.py` | Implement in-memory `ReferenceMaterialRepository` and attach to `memory.UnitOfWork` so `memory.UnitOfWorkBuilder` stays concrete and instantiable. |
| `src/api/adapters/google/generative_ai.py` | 1. Extend `_post_vertex_json` with optional per-request `timeout: httpx.Timeout | None = None`, and implement `async def extract_text_from_media(...)` offloading blocking HTTP via `asyncio.to_thread(...)` with `httpx.Timeout(connect=10.0, read=180.0, write=60.0, pool=10.0)` and `inlineData` (base64), strict OCR-only `system_instruction` + `_DATA_ONLY_POLICY`.<br>2. Update `generate_question` and `evaluate_test`: when `question_type == SPECIFIC_KNOWLEDGE` and `reference_material_text` is provided, run `select_grounding_material(...)` (up to `MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH = 30000` chars) and wrap in `<reference_material>` (bypassing ChromaDB); fall back to legacy `THEMES_DICT` + ChromaDB **only** when `reference_material_text is None` and `question_theme` is a legacy enum.<br>3. Update `_get_themed_short_explanation_query(has_user_input: bool)` so omitted `user_input` does not reference a missing `<topic_input>`, and tighten `_evaluate_themed_short_explanations()` to grade strictly grounded in `<reference_material>` while tolerating STT noise and grade-appropriate paraphrasing. |
| `src/api/helpers/prompt_safety.py` | Keep `MAX_REFERENCE_MATERIAL_LENGTH = 12000` **unchanged** (avoiding collateral expansion of `<reference_text>` in `generate_multiple_choice`/`generate_question`), and add a dedicated `MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH = 30000` constant used exclusively for `<reference_material>` wrapping. |
| `src/api/dependencies.py` | Bind `ListReferenceMaterials`, `GetReferenceMaterial`, and `ReferenceMaterialProcessorService` in **`SQLAlchemyModule`** (matching existing `KBProcessorService` at `:217-236`; note there is no `ApplicationModule`). |
| `src/api/routers/reference_materials/{__init__,schemas,endpoints}.py` *(new)* | Admin-only router mounted at `/api/v1/admin/reference-materials` (static routes `/text`, `/register-upload` declared before `/{material_id}`; always resolve GCS via `storage_factory(material.bucket_name)`, never default `_BUCKET_PATH` `ports.Storage`; XSS-safe signed `GET /view`; DB commit before GCS delete on `DELETE` catching `sa.exc.IntegrityError` → `409`). Export in `src/api/routers/__init__.py` and mount in `src/api/factory.py`. |
| `src/api/routers/knowledge_base/endpoints.py` | In OIDC-verified `POST /api/v1/admin/knowledge-base/process-message`: inject `ReferenceMaterialProcessorService` (via `fastapi_injector.Injected`); if decoded Pub/Sub JSON has `payload.get("job_type") == "reference_material"`, validate `material_id` UUID and **`await ref_processor.process_material(material_id)` directly before returning `200`** (never `BackgroundTasks`; return `500` on transient errors for Pub/Sub retry; mark `failed` + return `200` on permanent errors). Existing `file_id` KB path remains untouched. |
| `src/api/routers/exams/{schemas,endpoints,crud}.py` | 1. **Student-safe schema split (`schemas.py`):** Introduce `QuestionStudentBase` (shared fields **without** `reference_material_id` / `reference_material`) inherited by `QuestionListStatusless` → `QuestionList` (student questions) and `QuestionWithResultData` (`GET /api/v1/exams/{exam_id}/users/{user_id}`, which allows `"user"` scope!). Add `QuestionAdminInput(QuestionStudentBase)` (with `reference_material_id: uuid.UUID | None = None`) for `ExamCreate`/`ExamPatch` and `QuestionAdminGet(QuestionStudentBase)` (with `id`, `reference_material_id`, and `reference_material: ReferenceMaterialSummary | None = None`) for admin `ExamGet`. Update `crud.build_question_phrase` parameter type annotation to `schemas.QuestionStudentBase` for strict `mypy`.<br>2. **Write validation & metadata hydration (`endpoints.py`):** Inside `POST ""` and `PATCH "/{exam_id}"` `UnitOfWork`, **before** `get_speech_to_text("v1", ...)` or phrase-set creation/deletion: validate every `specific_knowledge` question's `reference_material_id` (404 if UUID doesn't exist, 422 if missing/not `ready`/archived); reject `reference_material_id` on non-`specific_knowledge` (`422`); clear `theme = None` when `reference_material_id` is set. On `PATCH`, use exact **multiset counts** of existing exam questions' `(legacy theme)` and `(archived reference_material_id)` so existing legacy/archived rows can be preserved without allowing an admin to add brand-new questions referencing legacy themes or archived materials. Populate `reference_material` summaries on `GET`, `POST`, and `PATCH` `ExamGet` responses via one batched `get_many_by_ids` metadata lookup (never loading `extracted_text`). |
| `src/api/routers/processor/{schemas,endpoints}.py` | 1. `GenerateQuestion`: add `reference_material_id: uuid.UUID | None = None` (keep `question_theme: models.QuestionTheme | None = None` for legacy edits).<br>2. `POST /api/v1/processor/generate_question`: run `specific_knowledge` validation **before** the existing `400` check (`L817-825`) and include `body.reference_material_id` in that check so `reference_material_id`-only requests (without optional `user_input`) succeed and missing/unready/unknown materials return `422`/`404` consistently.<br>3. `POST /api/v1/processor/_handle`: load authoritative `authoritative_question.reference_material_id`; when present, load `extracted_text` via `GetReferenceMaterial` (outside open `UnitOfWork`); if the material is unexpectedly missing/empty, log an error and record a localized generic fallback (`ai_is_correct=False` or `None` per safe error path) + ACK `200` rather than raising `404` into an infinite Pub/Sub retry loop. |
| `tests/conftest.py`, `tests/integration/test_pedagogical_rubrics_and_calibration.py`, & `tests/integration/test_vertex_rest_and_stt_upgrade.py` | Keep existing suites green: add `delete_blob` & `read_blob_prefix` to `MockStorage` (`conftest.py`), add `extract_text_from_media` + `reference_material_text` kwarg to `MockGenAI`, `_RecordingGenAI`, and `_CharacterizationGenAI`, and bind a mock `ports.GetReferenceMaterial` in `_build_lightweight_app` and `_build_lightweight_processor_app`. |
| `tests/integration/test_no_default_admin_credentials.py` | Update pinned single-head Alembic revision assertion from `e4a7c2b91f30` to the new migration revision ID. |
| `tests/integration/test_reference_materials.py` *(new)* & `tests/integration/test_specific_knowledge_grounding.py` *(new)* | Full integration & unit test coverage (see Section 7). |

### Frontend Hook-In Points (`src/Frontend/`)

| File | Change |
|---|---|
| `src/constants/endpoints.ts` | Add `ENDPOINT_REFERENCE_MATERIALS = 'admin/reference-materials'` (plus subpaths `/text`, `/register-upload`, `/confirm-upload`, `/retry`, `/archive`, `/restore`, `/view`). |
| `src/constants/icons.ts` & `src/hooks/useIcon.tsx` | Ensure sidebar icon constant for `reference_materials` is registered and mapped in `useIcon.tsx` (or reuse an existing registered icon constant such as `ICON_DOCUMENT_DUPLICATE` / `ICON_BOOK_OPEN` / new Lucide icon). |
| `src/interfaces/reference-material.ts` *(new)* | Define `IReferenceMaterialSummary`, `IReferenceMaterialDetail`, `IReferenceMaterialsListResponse`, `ReferenceMaterialStatus`, `ReferenceMaterialSourceType`. |
| `src/interfaces/question.ts` & `src/interfaces/exam.ts` | Add optional `reference_material_id?: string | null` and `reference_material?: IReferenceMaterialSummary | null` to `IQuestionEditor` and `IQuestion` (used by `IExamResponse.questions` in `FormEditExam.tsx:91`) so `tsc --noEmit` passes cleanly. |
| `src/services/reference-materials.ts` *(new)* | Typed `async`/`await` API client (`listReferenceMaterials`, `getReferenceMaterialById`, `createTextReferenceMaterial`, `registerReferenceMaterialUpload`, `uploadFileToSignedUrl` via raw `axios.put` sending **authoritative `registerResponse.content_type`** + progress callback, `confirmReferenceMaterialUpload`, `updateReferenceMaterial`, `archiveReferenceMaterial`, `restoreReferenceMaterial`, `retryReferenceMaterial`, `deleteReferenceMaterial`, `getReferenceMaterialViewUrl`). Guard `if (!response?.data)` on JSON endpoints and **`if (!response)`** on `204 No Content` `deleteReferenceMaterial`. Include MIME alias normalization (`""`, `application/octet-stream`, `audio/mp3`, `audio/x-wav`, `audio/x-m4a`, `text/x-markdown`). Export `isReferenceMaterialError(error)` helper. |
| `src/services/exam.ts` | Update `createExam` (`L91`) and `updateExamById` (`L109`) to exclude `isReferenceMaterialError(error)` alongside `isGradeWithoutGroupsError(error)` so forms never emit duplicate `'error_api'` + specific toasts on `reference_material_*` `422`/`404` rejections. |
| `src/services/questions.ts` | Update `getQuestions(...)` to accept optional `reference_material_id?: string | null`, guard `if (!response?.data)`, and rethrow real `error` (removing `reject(null)`) so `context/questions.tsx` can surface `reference_material_required` / `reference_material_not_ready` errors cleanly. |
| `src/components/menu/Menu.tsx` | Add admin-only sidebar nav item `reference_materials` (`route: '/admin/reference-materials'`, `render: hasScopePermission([SCOPE_ADMIN])`, `order: 13`, label key `sidebar.options.reference_materials`). |
| `src/app/[locale]/(signed)/admin/reference-materials/page.tsx` *(new)* & `src/components/reference-materials/ReferenceMaterials.tsx` *(new)* | Dedicated admin management screen guarded by `useRBAC()` `isAdmin` (`enabled: isAdmin` on queries + localized `access_denied` fallback, matching `PedagogicalRubrics.tsx:44-123` so non-admins never trigger `api.ts` 401 refresh loops). Explicit light/dark text color (`text-slate-800 dark:text-slate-100`, overriding `(signed)/layout.tsx:8`'s `text-white`) and widened Inspect/Edit `SheetContent` (`sm:max-w-2xl`). Includes search/status/archived filters, paginated table, Paste Text & Upload File creation (with best-effort `deleteReferenceMaterial(id)` cleanup if GCS `PUT` fails), automatic TanStack Query v5 polling for `processing` items, signed `GET` view link, `extracted_text` viewer/editor (locked with clear banner when `is_content_locked`), Retry, Archive/Restore, and Hard Delete (disabled/explained when `reference_count > 0`). |
| `src/forms/exam/schema.ts` | Add `reference_material_id: z.string().uuid().nullable().optional()` and optional `reference_material: z.any().nullable().optional()` to `SchemaQuestionsCreation` and `SchemaQuestionsEdition`. In `SchemaCreateExam.superRefine` and `SchemaEditExam.superRefine`: require every `specific_knowledge` question to have a valid `reference_material_id` (or legacy `theme` on Edit) and emit `path: ["questions"]` so `FormQuestions.tsx:146-148` (`errors.questions.message`) renders the validation message cleanly. |
| `src/forms/exam/FormQuestions.tsx` | Remove default `QuestionTheme.MonicaAguaBoa`; default `theme: null` and inherit `lastReferenceMaterialId` **only** when the previous `specific_knowledge` question's material is `status === 'ready'` and `archived_at == null` (otherwise `null`). |
| `src/forms/exam/question-dialog/QuestionDialog.tsx` | 1. Forward `isEditable={isEditable}` to `<QuestionsEditor>` (currently dropped at `L23, 68-73`).<br>2. For `specific_knowledge` questions, show the green completion checkmark (`LucideCircleCheck`) only when `!isEmpty(question.data)` **AND** a `ready` `reference_material_id` (or legacy `theme`) is attached; show an amber/spinner indicator while `processing` or red `LucideCircleX` when missing/`failed`. |
| `src/forms/exam/FormEditExam.tsx` & `src/forms/exam/FormCreateExam.tsx` | 1. Map `reference_material_id` and `reference_material` on Edit reset; strip UI-only `reference_material` summary object before `POST`/`PATCH` payload submission.<br>2. Gate Submit button disabled state when any `specific_knowledge` question references a material whose known status is `processing`/`registering`/`failed` (in addition to Zod requiredness).<br>3. Surface `reference_material_*` `422`/`404` rejections with specific localized toasts (single toast, no duplicate `'error_api'`) and invalidate `['reference-materials-picker']`. |
| `src/context/questions.tsx` | Add `handleChangeQuestionReferenceMaterial(materialId: string | null, value, order, summary?: IReferenceMaterialSummary | null)` (sets `reference_material_id` & `reference_material`, clears legacy `theme = null`). Update `handleChangeQuestionType` to clear `reference_material_id = null`, `reference_material = null`, and `theme = null` when switching away from `specific_knowledge`. Update `generateQuestions` to accept `referenceMaterialId?: string | null`, send `text_data: ''` (never leaking `Phrases` `reference` text into `specific_knowledge` generation!), pass `reference_material_id`, and map `422` error codes to specific toasts. |
| `src/components/visors/QuestionsEditor.tsx` & `src/components/text-editor/TextEditor.tsx` | 1. Accept `isEditable?: boolean` on `QuestionsEditor`; query `['reference-materials-picker']` with `enabled: !preview && isEditable && isAdmin` (`page_size=-1`, `status=ready`, `include_archived=false`, `refetchOnMount: 'always'`, `retry: 1`, `refetchOnWindowFocus: false`).<br>2. Replace hardcoded `Object.values(QuestionTheme)` `<Select>` with Reference Material `<Select>` (always synthesizing a non-empty `<SelectItem>` from `question.reference_material` or legacy `question.theme` whenever absent from picker items; disabled when `preview || !isEditable`).<br>3. Add an inline collapsible **"Add new material"** panel inside `QuestionsEditor` using plain controlled inputs + `type="button"` buttons (**never** `<form>` and **never** a nested modal Radix `<Dialog>`), with best-effort cleanup if GCS `PUT` fails and a "Replace file" path on `422` extraction failure.<br>4. Poll `['reference-material', question.reference_material_id]` whenever `question.reference_material_id` is set and not yet present as `ready` in the picker (survives `QuestionDialog` close/reopen!), syncing updated summary/status back to form state and invalidating `['reference-materials-picker']` on `ready`.<br>5. Add `referenceMaterialId?: string | null` and `isReferenceMaterialReady?: boolean` to `TextEditorProps`; disable AI **Generate Question** for `specific_knowledge` until `isReferenceMaterialReady` (or legacy `theme`) is true, and update placeholder copy in `text-editor.json`. |
| `src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{common,form,toast,text-editor,reference-materials}.json` & `src/libs/i18n/i18n-config.ts` | Register `reference-materials.json` (wrapped under top-level `"reference_materials"` namespace to prevent root key collisions in `i18n-config.ts`), add `sidebar.options.reference_materials` in `common.json`, add `text-editor.json` prompt/disabled hints, add `form.exam.*` keys, and add all `toast.errors.form.*` & `toast.success.form.*` keys (parameterless) across **all 3 locales** (`en-US`, `pt-BR`, `es-ES`). |
| `tests/pedagogical-rubrics-i18n.test.cjs` | Extend tests to verify 3-locale parity across all new keys (`reference-materials.json`, `common.json`, `form.json`, `toast.json`, `text-editor.json`), `services/reference-materials.ts` (`204` `if (!response)` guard, raw `axios.put` with server `content_type`, MIME alias normalization), `services/exam.ts` `isReferenceMaterialError`, removal of hardcoded `QuestionTheme` picker/defaults, `QuestionDialog` `isEditable` forwarding, and `useRBAC()` `isAdmin` guard on `/admin/reference-materials`. |

---

## 5. Configuration, Limits, & Error Responses

### Configuration
- **New Environment Variables:** None required. Reuses:
  - `_KB_BUCKET_PATH` (defaults to `${_PROJECT_ID}-aira-kb-files`, prefix `reference-materials/{material_id}/`)
  - `_KB_PROCESSING_TOPIC` (defaults to `kb_processing_topic`, message payload `{"job_type": "reference_material", "material_id": "<uuid>"}`)
  - Optional local-dev-only flag: `_INLINE_REFERENCE_MATERIAL_PROCESSING=false` (default `false`; never keyed on `_ENV != "prd"`).
- **Code Defaults / Tuning Constants:**
  - `MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH = 30_000` chars (separate from `prompt_safety.MAX_REFERENCE_MATERIAL_LENGTH = 12_000`).
  - `SYNC_TEXT_PDF_MAX_BYTES = 15 * 1024 * 1024` (15 MiB synchronous `pypdf` threshold on `confirm-upload`).
  - `OCR_PDF_MAX_PAGES = 100`, `OCR_PDF_BATCH_PAGES = 8`, `OCR_PDF_BATCH_MAX_BYTES = 10 * 1024 * 1024` (10 MiB per `inlineData` batch).
  - `GEMINI_OCR_TIMEOUT = httpx.Timeout(connect=10.0, read=180.0, write=60.0, pool=10.0)`.
  - `MIN_PDF_TEXT_CHARS_FOR_NON_SCANNED = 40` non-whitespace chars.
  - `LIST_REFERENCE_MATERIALS_UNPAGINATED_MAX = 500` (ceiling when `page_size=-1`).
- **TanStack Query v5 Keys (Frontend):**
  - `['reference-materials', page, pageSize, q, status, includeArchived]` — admin management table (`enabled: isAdmin`).
  - `['reference-material', id]` — detail drawer & inline polling (`refetchInterval` returns `3000` while `status` is `processing`/`registering` or while `data` is undefined and `errorUpdateCount < 5`, and `false` once `ready`/`failed` or `errorUpdateCount >= 5`).
  - `['reference-materials-picker']` — standalone root key for `QuestionsEditor` active-ready selector (`page_size=-1&status=ready&include_archived=false`, `enabled: !preview && isEditable && isAdmin`, `refetchOnMount: 'always'`, `retry: 1`, `refetchOnWindowFocus: false`).
- **New i18n Keys (all 3 locales: `en-US`, `pt-BR`, `es-ES`):**
  - `common.json` under `sidebar.options`: `reference_materials`.
  - `reference-materials.json` under top-level `"reference_materials"` namespace: page title/subtitle, filters, status badges, source labels, create modal, inspect/edit drawer, locked-content notice, archive/restore/retry/delete dialogs, `access_denied`.
  - `text-editor.json`: updated `input.reference` placeholder & `button.select_reference_material_first`.
  - `form.json` under `form.exam`: `reference_material`, `select_reference_material`, `reference_materials_loading`, `no_reference_materials`, `reference_materials_load_error`, `retry_load_reference_materials`, `add_new_reference_material`, `replace_file`, `processing_reference_material`, `reference_material_failed`, `legacy_theme_readonly_notice`, `archived_material_readonly_notice`, `preview_extracted_text`.
  - `toast.json` (parameterless — no `{...}` placeholders):
    - `toast.errors.form`: `reference_material_required`, `reference_material_not_ready`, `reference_material_archived`, `reference_material_in_use`, `reference_material_locked`, `reference_material_not_found`, `reference_material_invalid_for_question_type`, `reference_material_upload_failed`, `reference_material_unsupported_format`, `reference_material_too_large`, `reference_material_extraction_error`.
    - `toast.success.form`: `reference_material_created`, `reference_material_updated`, `reference_material_archived`, `reference_material_restored`, `reference_material_deleted`, `reference_material_retried`.

### Supported Formats, Canonical MIME Normalization & Limits

| Category | Extensions | Canonical MIME Type(s) (+ Aliases Normalized) | Max File Size / Bounds | Extraction Mode & Engine | Signed `GET /view` Override |
|---|---|---|---|---|---|
| Pasted Text | *(none)* | `text/plain` | `200,000` chars (`min 10` non-ws) | Immediate (`ready`) on `POST` | *(N/A)* |
| Plain / Markdown | `.txt`, `.md` | `text/plain`, `text/markdown` (`text/x-markdown`, `""`) | `10 MB` | Sync UTF-8 decode on `confirm-upload` | `attachment`, `text/plain` |
| HTML | `.html`, `.htm` | `text/html` | `10 MB` | Sync `html.parser` (strip `<script>`/`<style>`) | **`attachment`, `text/plain`** *(stored XSS guard)* |
| Office Docs | `.docx`, `.pptx` | OOXML canonical MIMEs (`application/octet-stream`, `""`) | `25 MB` (decompressed cap `50 MB`, max `500` entries) | Sync hardened stdlib `zipfile` + `xml.etree.ElementTree` | `attachment`, canonical MIME |
| PDF | `.pdf` | `application/pdf` | `50 MB` (`<= 1,000` pages text PDF; `<= 100` pages scanned OCR) | Hybrid: sync `pypdf` (`<= 15 MiB`, `is_encrypted` check); if `< 40` non-ws chars or `> 15 MiB` → **async** (`pypdf` first; if scanned, `PdfWriter` batches `<= 8` pages / `<= 10 MiB` via Gemini `inlineData` OCR) | `inline`, `application/pdf` |
| Images (OCR) | `.png`, `.jpg`, `.jpeg`, `.webp` | `image/png`, `image/jpeg`, `image/webp` | `14 MB` | Async **Gemini multimodal `inlineData` OCR** | `inline`, canonical MIME |
| Audio | `.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac` | `audio/mpeg` (`audio/mp3`), `audio/wav` (`audio/x-wav`), `audio/mp4` (`audio/x-m4a`), `audio/ogg`, `audio/flac` | `50 MB` (`<= 30` min) | Async `ffprobe` + `ffmpeg` 16 kHz mono WAV + `SpeechToTextV2.transcribe_media` | `inline`, canonical MIME |
| Video | `.mp4`, `.webm`, `.mov` | `video/mp4`, `video/webm`, `video/quicktime` | `250 MB` (`<= 30` min) | Async `ffprobe` (verify audio stream & duration) + `ffmpeg` WAV + `SpeechToTextV2.transcribe_media` | `inline`, canonical MIME |

- **Metadata & text bounds (Pydantic v1):** `title` `1–255` chars (stripped, non-empty); `description` `<= 1000` chars; `extracted_text` stored cap `<= 500,000` chars; manual `PATCH` edit requires `status == "ready"`, `not is_content_locked`, and `10 <= len(stripped) <= 200_000`.
- **Size-adaptive grounding (`select_grounding_material`):**
  - `len(extracted_text) <= 30_000`: pass full `extracted_text`.
  - `len(extracted_text) > 30_000`: split into `2,000`-char chunks (`200`-char overlap), score deterministically by normalized token overlap against `query_text` (`user_input` on generation, `question_text` on grading; even positional sampling when `query_text` is blank), return top chunks in document order up to `30,000` chars.

### API & Error Response Contract

All `/api/v1/admin/reference-materials` routes require `Security(auth.get_token, scopes=["admin"])` (missing credentials → `403`, non-admin token → `401`). Declare static paths (`/text`, `/register-upload`) **before** dynamic `/{material_id}` routes.

| Endpoint | Purpose / Condition | HTTP Status | JSON Body / Behavior |
|---|---|---|---|
| `GET /api/v1/admin/reference-materials` | List (`page`, `page_size` incl. `-1` up to `500`, `q`, `status`, `include_archived`) | `200` | `{ "items": [ReferenceMaterialListItem], "total", "pages", "current_page" }` (`Cache-Control: no-store`; omits `extracted_text`, includes `reference_count` & `is_content_locked`) |
| `POST /api/v1/admin/reference-materials/text` | Create from pasted plain text | `201` | `ReferenceMaterialDetail` (`status: "ready"`) |
| `POST /api/v1/admin/reference-materials/register-upload` | Validate metadata/MIME/size, create `registering` row, return V4 signed `PUT` URL | `201` | `{ "id", "title", "content_type", "signed_url", "status": "registering" }` |
| `POST /api/v1/admin/reference-materials/register-upload` | Disallowed extension/MIME or size > limit | `400` | `{"status_code": 400, "code": "unsupported_reference_material_format" \| "reference_material_too_large", "message": "..."}` |
| `POST /api/v1/admin/reference-materials/{material_id}/confirm-upload` | Verify GCS blob exists/size & leading magic bytes (`read_blob_prefix`); run sync extraction or dispatch async Pub/Sub job | `200` | `ReferenceMaterialDetail` (`status: "ready"` for fast docs; `status: "processing"` for OCR/audio/video/large PDFs) |
| `POST /api/v1/admin/reference-materials/{material_id}/confirm-upload` | Corrupt/encrypted PDF, spoofed magic bytes, empty text (non-OCR), or invalid state | `422` / `409` | `{"status_code": 422, "code": "reference_material_extraction_error", ...}` (marks `failed`) or `409 reference_material_invalid_state` |
| `GET /api/v1/admin/reference-materials/{material_id}` | Fetch full detail (`undefer(extracted_text)`, `reference_count`, `is_content_locked`) | `200` / `404` | `ReferenceMaterialDetail` or `{"status_code": 404, "code": "reference_material_not_found", ...}` |
| `PATCH /api/v1/admin/reference-materials/{material_id}` | Update `title`/`description` (always allowed) or `extracted_text` (only when `status == "ready"`, `not is_content_locked`, `>= 10` non-ws chars) | `200` | Updated `ReferenceMaterialDetail` |
| `PATCH /api/v1/admin/reference-materials/{material_id}` | Modify `extracted_text` when `is_content_locked` OR when `status != "ready"` | `409` | `{"status_code": 409, "code": "reference_material_locked" \| "reference_material_invalid_state", ...}` |
| `POST /api/v1/admin/reference-materials/{material_id}/archive` | Soft-delete (`archived_at = now()`) | `200` | Updated `ReferenceMaterialDetail` |
| `POST /api/v1/admin/reference-materials/{material_id}/restore` | Unarchive (`archived_at = None`) | `200` | Updated `ReferenceMaterialDetail` |
| `POST /api/v1/admin/reference-materials/{material_id}/retry` | Retry a `failed` file-backed material (resets to `processing` and publishes Pub/Sub job) | `200` / `409` | `ReferenceMaterialDetail` (`409 reference_material_invalid_state` or `reference_material_locked`) |
| `GET /api/v1/admin/reference-materials/{material_id}/view` | Admin-only V4 signed `GET` URL via `storage_factory(material.bucket_name)` with XSS-safe overrides & ASCII-sanitized filename | `200` / `400` | `{"url": "https://storage.googleapis.com/..."}` (`400` if `source_type == "text"`) |
| `DELETE /api/v1/admin/reference-materials/{material_id}` | Commit DB delete first (catching `IntegrityError` → `409`), then best-effort delete GCS blob via `storage_factory(material.bucket_name).delete_blob(...)` | `204` / `409` | Empty body (`204`) or `{"status_code": 409, "code": "reference_material_in_use", ...}` |
| `POST /api/v1/exams` & `PATCH /api/v1/exams/{exam_id}` | `specific_knowledge` referencing unknown UUID (`404`), missing/unready/archived material (`422`), or non-`specific_knowledge` supplying `reference_material_id` (`422`) | `404` / `422` | `reference_material_not_found`, `reference_material_required`, `reference_material_not_ready`, `reference_material_archived`, `reference_material_invalid_for_question_type` (strictly before STT calls) |
| `POST /api/v1/processor/generate_question` | `specific_knowledge` unknown UUID (`404`), missing material/legacy theme (`422`), or material not `ready` (`422`) | `404` / `422` | `reference_material_not_found`, `reference_material_required`, `reference_material_not_ready` |

---

## 6. Code Style & Canonical Implementation Patterns

### Backend — Deferred `extracted_text`, `storage_factory`, & Pub/Sub Synchronous `await`
```python
# Source: https://docs.sqlalchemy.org/en/20/orm/queryguide/columns.html#deferred-column-loading
# Source: https://docs.sqlalchemy.org/en/20/core/constraints.html#on-update-and-on-delete
class ReferenceMaterial(db.Base, db.DefaultColumns):
    __tablename__ = "reference_materials"

    title: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(sa.String(20), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(30), nullable=False)
    extracted_text: Mapped[str | None] = mapped_column(
        sa.Text, nullable=True, default=None, deferred=True
    )
    archived_at: Mapped[datetime.datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True, default=None
    )

# Signed GET /view URL — resolve bucket via storage_factory, force attachment + text/plain for HTML
# Source: https://cloud.google.com/storage/docs/access-control/signing-urls-with-helpers
storage = storage_factory(material.bucket_name)
safe_filename = sanitize_disposition_filename(material.original_filename or "material")
is_html = material.content_type == "text/html"
signed_url = await storage.generate_signed_url(
    path=material.file_path,
    mimetype="",
    method="GET",
    response_disposition=(
        f'attachment; filename="{safe_filename}"'
        if is_html or material.content_type in _ATTACHMENT_ONLY_MIMES
        else f'inline; filename="{safe_filename}"'
    ),
    response_type="text/plain" if is_html else None,
)

# Inside OIDC-verified Pub/Sub push handler — await directly (no BackgroundTasks on Cloud Run)
# Source: https://cloud.google.com/run/docs/configuring/cpu-allocation
if payload.get("job_type") == "reference_material":
    await ref_processor.process_material(uuid.UUID(payload["material_id"]))
    return fastapi.Response(status_code=200)
```

### Frontend — Resilient TanStack Query v5 Polling, `204` Guard, & Raw `axios.put`
```tsx
// Source: https://tanstack.com/query/v5/docs/framework/react/reference/useQuery
const { data: activeMaterial } = useQuery<IReferenceMaterialDetail>({
    queryKey: ['reference-material', question.reference_material_id],
    queryFn: () => getReferenceMaterialById(question.reference_material_id!),
    enabled: Boolean(question.reference_material_id) && !isKnownReadyInPicker,
    refetchInterval: (query) => {
        if (query.state.errorUpdateCount >= 5) return false;
        const status = query.state.data?.status;
        return !status || status === 'processing' || status === 'registering' ? 3000 : false;
    },
});

// Direct binary upload to GCS V4 signed PUT URL using server-authoritative content_type
// Source: https://cloud.google.com/storage/docs/access-control/signing-urls-with-helpers
await axios.put(registered.signed_url, file, {
    headers: { 'Content-Type': registered.content_type },
    onUploadProgress: (event) => onProgress?.(event),
});

// 204 No Content delete guard (response.data is "" on 204, response is undefined on api.ts 404)
export async function deleteReferenceMaterial(id: string): Promise<void> {
    const response = await api.delete(`${ENDPOINT_REFERENCE_MATERIALS}/${encodeURIComponent(id)}`);
    if (!response) {
        throw new Error('Reference material not found');
    }
}
```

- **Backend style:** Pydantic v1 only (`.dict()`, `from_orm()`, `orm_mode = True`), `fastapi_injector.Injected(...)` for DI, `errors.BaseError` subclasses, strict `mypy`, `ruff` clean on all touched files.
- **Frontend style:** 4-space indentation (`.eslintrc.json`), `@/*` imports, no `<SelectItem value="">`, no nested modal `<Dialog>` or nested `<form>` inside `QuestionsEditor`, explicit `type="button"` on inline buttons, 3-locale i18n parity.

---

## 7. Testing Strategy

### Backend (`src/Backend/tests/integration/` & unit tests)
Run with `@pytest.mark.asyncio` (`asyncio_mode = "strict"`), using UUIDs and explicit cleanup for session-scoped DB isolation:

1. **Reference Material CRUD, Auth & Lifecycle (`test_reference_materials.py`):**
   - RBAC: unauthenticated (`403`) and non-admin tokens (`401`) rejected across all `/api/v1/admin/reference-materials` endpoints.
   - Text creation (`201`, immediately `ready`), paginated list (`page_size=10` and `page_size=-1`, search `q`, `include_archived`, verifies `extracted_text` is omitted from list payload), detail fetch (`undefer(extracted_text)`), title/description update (`200`), `extracted_text` update (`200` when `ready` and unlocked with `>= 10` chars; `409 reference_material_locked` once a referencing exam's `start_date <= now`; `409 reference_material_invalid_state` while `processing`/`failed`; `422` if blank).
   - Archive/Restore (`200`), Hard Delete (`204` DB commit first then GCS `delete_blob` when `reference_count == 0`; `409 reference_material_in_use` on referenced material without deleting GCS blob).
   - Signed `GET /view` URL: asserts `response_disposition="attachment; filename=\"...\""` (with sanitized filename) and `response_type="text/plain"` for `.html` uploads; `400` for text-only materials.
2. **Upload Validation, Parsers & Hybrid Sync/Async Pipeline (`test_reference_materials.py`):**
   - Disallowed MIME/extension & oversized file rejected (`400`); browser MIME aliases (`""`, `audio/mp3`, `audio/x-wav`, `audio/x-m4a`, `text/x-markdown`) normalized canonically.
   - Synchronous extraction on `confirm-upload` for `.txt`, `.md`, `.html` (`<script>`/`<style>` stripped), `.docx`, `.pptx`, and text-layer `.pdf` (`<= 15 MiB`) → immediately `ready`.
   - Security parser unit tests: reject `.docx`/`.pptx` ZIP bomb (oversized decompressed stream / >500 entries), reject `<!DOCTYPE`/`<!ENTITY` XML payloads, handle `is_encrypted` PDFs cleanly, strip `\x00` NUL bytes, reject spoofed magic bytes via `read_blob_prefix` (verifying 250 MB video is NOT downloaded synchronously during `confirm-upload`).
   - Automatic scanned-PDF OCR fallback (`pypdf` `< 40` chars → `processing` + publishes `job_type: "reference_material"` to `MockMessagePublisher`; verifies multi-page scanned PDF `PdfWriter` batching `<= 8` pages via `inlineData`), image `inlineData` OCR, audio/video transcription (`ffprobe` audio-stream & 30-min cap + `SpeechToTextV2.transcribe_media` without silence-rerun or number-to-words), OIDC Pub/Sub push handler (`await`s completion, idempotent on duplicate delivery, `500` on transient error, `failed` + `200` on permanent error), and `POST /retry`.
3. **Exam Validation, Grounded Generation/Grading, Legacy Fallback & Student Privacy (`test_specific_knowledge_grounding.py`):**
   - `POST /api/v1/exams` and `PATCH /api/v1/exams/{exam_id}` return `404` for nonexistent `reference_material_id`, `422` for missing/unready/archived material or non-`specific_knowledge` material — strictly **before** `get_speech_to_text` or phrase-set mutations.
   - `PATCH` multiset enforcement: allows preserving unchanged legacy `theme` and already-linked archived material (`200`), while rejecting newly added questions reusing a legacy `theme` or archived material (`422`). `GET`, `POST`, and `PATCH` `ExamGet` responses all hydrate `reference_material` summaries without `extracted_text`.
   - `POST /api/v1/processor/generate_question` accepts `reference_material_id` with or without `user_input`, rejects missing/unready/unknown material (`422`/`404`), and tests `select_grounding_material` for both `<= 30k` full text and `> 30k` deterministic chunk selection.
   - `evaluate_test` via `processor/_handle` grounds strictly in PostgreSQL `extracted_text` (`<reference_material>` XML-escaped), gracefully handles unexpectedly empty/missing material without infinite `404` Pub/Sub retries, and still grades legacy `questions.theme` rows.
   - **Student Privacy Assertions (BOTH student endpoints):** Verify neither `GET /api/v1/users/{user_id}/exams/{exam_id}/questions` nor `GET /api/v1/exams/{exam_id}/users/{user_id}` exposes `reference_material_id`, `reference_material`, `extracted_text`, or signed URLs.
   - **Memory Adapter, Existing Suites & Migration Head:** `memory.ReferenceMaterialRepository` + `memory.UnitOfWorkBuilder` instantiate cleanly; `test_pedagogical_rubrics_and_calibration.py`, `test_vertex_rest_and_stt_upgrade.py`, and `test_no_default_admin_credentials.py` (with updated single head) all pass.

### Frontend (`src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`)
Extend existing Node test suite (`pnpm test`) to assert:
- `ENDPOINT_REFERENCE_MATERIALS`, `reference-materials.json` (wrapped under `"reference_materials"`) registered in `i18n-config.ts`, `sidebar.options.reference_materials` in `common.json`, and 100% 3-locale parity across all new keys (`reference-materials.json`, `common.json`, `form.json`, `text-editor.json`, parameterless `toast.json`).
- `services/reference-materials.ts` uses raw `axios.put` with `registered.content_type`, normalizes MIME aliases, guards `if (!response)` on `204` delete and `if (!response?.data)` on JSON responses; `services/exam.ts` excludes `isReferenceMaterialError` from `'error_api'`.
- `QuestionsEditor.tsx` & `FormQuestions.tsx` remove `QuestionTheme.MonicaAguaBoa` defaults, use inline non-`<form>` panel (not nested `<Dialog>`), poll resiliently with TanStack Query v5 `refetchInterval`, gate `['reference-materials-picker']` with `!preview && isEditable && isAdmin`, and never emit `<SelectItem value="">`.
- `QuestionDialog.tsx` forwards `isEditable` to `QuestionsEditor`; `ReferenceMaterials.tsx` enforces `useRBAC()` `isAdmin` guard.
- Full Frontend validation: `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build`.

---

## 8. Boundaries & What Must Not Change

### Boundaries
- **Always:**
  - Guard all `/api/v1/admin/reference-materials` endpoints with `Security(auth.get_token, scopes=["admin"])` and keep static routes above `/{material_id}`.
  - Resolve GCS bucket via `storage_factory(material.bucket_name)` (never default `_BUCKET_PATH` `ports.Storage`).
  - Validate `reference_material_id` inside the active `UnitOfWork` before any Cloud STT client/phrase-set side effects.
  - Keep `adapters/memory/`, `MockStorage`, `MockGenAI`, `_RecordingGenAI`, `_CharacterizationGenAI`, and all 3 `ports.SpeechToText` subclasses in sync.
  - `await` Reference Material extraction directly inside the OIDC-verified Pub/Sub push handler (never `BackgroundTasks`).
  - Commit DB deletion first (catching `IntegrityError` → `409`) before deleting GCS blobs.
  - Wrap `<reference_material>` via `prompt_safety.wrap_untrusted_xml(...)` under `_DATA_ONLY_POLICY` and strip `\x00` before PostgreSQL writes.
  - Run targeted `ruff check` + strict `mypy` on all touched Backend files and full Backend + Frontend validation suites.
- **Ask First:**
  - Adding any new Python (`pyproject.toml`) or npm (`package.json`) package dependency (none planned).
  - Running `terraform apply` or modifying `src/IAC/` (zero IAC changes planned).
  - Modifying production Cloud Run flags (e.g., `--timeout=600` in `cloudbuild.yaml`).
  - Destructive SQL/GCS operations against production data.
- **Never:**
  - Expose `reference_material_id`, material metadata, signed URLs, or `extracted_text` on `GET /api/v1/users/{user_id}/exams/{exam_id}/questions` OR `GET /api/v1/exams/{exam_id}/users/{user_id}`.
  - Duplicate `extracted_text` onto `questions` or eagerly join `extracted_text` on list queries.
  - Serve uploaded `.html`/`.htm` files inline from GCS signed `GET` URLs.
  - Use `api.ts` (which attaches `Authorization: Bearer ...`) for GCS V4 signed `PUT` uploads.
  - Rely on local ephemeral ChromaDB disk for dynamic Reference Materials.
  - Emit `<SelectItem value="">`, stack a nested modal `<Dialog>`, or render a nested `<form>` inside `QuestionsEditor`.
  - Read, log, or commit `.env` files, service account JSONs, Terraform state/vars, or real student PII.

### What Must Not Change
1. **Pedagogical Knowledge Base (`/admin/knowledge-base`) & ADK Agent (`src/Agent/`):** Existing `knowledge_base_files` table, KB CRUD/upload UI, `KBProcessorService`, `pedagogical_kb` ChromaDB collection, Vertex AI Datastore indexing, and `src/Agent/` remain functionally untouched (only a clean `job_type == "reference_material"` branch at the top of `process-message` dispatches new jobs without altering existing `file_id` messages).
2. **Infrastructure (`src/IAC/`):** Zero Terraform changes.
3. **Legacy Hardcoded Themes for Existing Exams:** `questions.theme` (`questiontheme` Postgres ENUM), `THEMES_DICT`, and `src/Backend/src/api/adapters/google/themes/*.txt` stay intact solely as a backward-compatible fallback for legacy DB rows (`theme IS NOT NULL AND reference_material_id IS NULL`).
4. **Student Reading-Fluency Pipeline:** Existing `SpeechToTextV2.process` silence-rerun slicing and `convert_number_to_written_text` behavior for student exam recordings (`WORDS`, `COMPLEX_WORDS`, `PHRASES`, etc.) remains completely unchanged.
5. **Existing Prompt Budget for Non-Reference Text:** `prompt_safety.MAX_REFERENCE_MATERIAL_LENGTH` (`12000`) stays untouched for `<reference_text>`.
6. **Active-Class Exam Grade Selection & Pedagogical Rubrics:** `GET /api/v1/exams/available-grades`, `GradeWithoutGroups`, `['exam-available-grades']` fail-closed UX/cache invalidation, `/admin/pedagogical-rubrics`, and global `platform_settings.default_language` remain intact.
7. **Frontend Core Invariants:** `src/Frontend/src/api/api.ts` 401/404 behavior, `@radix-ui` `pnpm.overrides` + `tests/radix-react19-ref.test.cjs`, `ENUM_GRADE` (`'3º Ano'`), and 4-space ESLint indentation remain untouched.
8. **Existing Security Tests:** All auth, IDOR, Pub/Sub OIDC, prompt-safety, signed-upload, CSV-export, and no-PII-logging tests remain green.

---

## 9. Success Criteria

1. Administrators can manage reusable Reference Materials at `/admin/reference-materials` (guarded by `useRBAC()` `isAdmin`, create via pasted text or file upload across `TXT`, `MD`, `HTML`, `DOCX`, `PPTX`, `PDF` with automatic batched Gemini `inlineData` OCR fallback, images `<= 14 MB` with Gemini `inlineData` OCR, and audio/video `<= 30 min` via `ffmpeg` + `SpeechToTextV2.transcribe_media`; inspect original file via XSS-safe signed `GET` URL and full `extracted_text`; edit title/description anytime and `extracted_text` when `ready` and unlocked; archive/restore; retry failed jobs; hard-delete unused materials while blocking hard-delete of referenced ones with `409` without deleting GCS blobs).
2. `QuestionsEditor` replaces the 3 hardcoded themes with a dynamic Reference Material picker (`page_size=-1`, `enabled: !preview && isEditable && isAdmin`) + inline collapsible non-`<form>` quick upload/paste panel, with polling that survives `QuestionDialog` close/reopen, gating AI question generation, `QuestionDialog` completion checkmarks, and Exam submission until a `ready` material is attached while preserving manual question editing and legacy/archived display on Edit/Preview.
3. `POST /api/v1/exams`, `PATCH /api/v1/exams/{exam_id}`, and `POST /api/v1/processor/generate_question` enforce a `ready`, non-archived Reference Material on new `specific_knowledge` questions strictly before Cloud STT side effects, preserve unchanged legacy/archived references on `PATCH` via multiset matching, and hydrate `reference_material` summaries on `GET`/`POST`/`PATCH`.
4. Both `generate_question` and `evaluate_test` ground strictly on durable PostgreSQL `extracted_text` (size-adaptive full text `<= 30,000` chars or deterministic chunk selection) with zero ephemeral ChromaDB dependency for dynamic materials and full XML prompt-injection isolation.
5. Neither `GET /api/v1/users/{user_id}/exams/{exam_id}/questions` nor `GET /api/v1/exams/{exam_id}/users/{user_id}` exposes `reference_material_id`, metadata, signed URLs, or `extracted_text`.
6. All Backend (`pytest`, `ruff`, strict `mypy` on touched files, single Alembic head check) and Frontend (`pnpm test`, `pnpm lint`, `pnpm exec tsc --noEmit`, `pnpm build`) quality gates pass cleanly with 100% 3-locale i18n parity.

---

## 10. Doubt-Driven Reconciliation Log & Trade-Offs

A fresh-context adversarial review (`doubt-driven-development`, single-model — cross-model skipped by user) surfaced **25 concrete findings** (12 Backend/IAC + 13 Frontend) against the actual repository source code. Every finding was independently verified and reconciled:

### Backend Findings Reconciled (12/12 `Valid + actionable`)
1. `mapped_column(db.DateTime, ...)` crashes at import time (`db.py:35-41` is an `Annotated` alias) → switched to `mapped_column(sa.DateTime(timezone=True), nullable=True, default=None)`.
2. Non-existent `ApplicationModule` (`dependencies.py:217-236, 960-968`) → bound all providers in `SQLAlchemyModule`.
3. Student privacy leak via `Question -> QuestionListStatusless -> QuestionList` AND `QuestionWithResultData` on `GET /api/v1/exams/{exam_id}/users/{user_id}` (`scopes=["exam.list", "user"]`), plus `POST`/`PATCH` missing `reference_material` hydration → split `QuestionStudentBase` vs `QuestionAdminInput`/`QuestionAdminGet`, hydrated summaries on `GET`/`POST`/`PATCH`, and added privacy tests for **both** student endpoints.
4. `ExamPatch.questions` lacks question `id` (breaking "unchanged legacy theme" enforcement) + missing `404 reference_material_not_found` on exam/generate → specified exact multiset-count preservation on `PATCH` and added `404` explicitly to the contract.
5. Zero Terraform changes refuted by `04-storage.tf:142-149` (no `gcp-sa-aiplatform` bucket IAM for `fileData` `gs://`) AND `_MAX_OUTPUT_TOKENS_CEILING = 8192` / sync `httpx.Client` / `10s` write timeout (`generative_ai.py:42, 47, 584-586`) → switched all OCR (images `<= 14 MB` and `pypdf.PdfWriter`-batched scanned PDFs `<= 8` pages / `<= 10 MiB` per batch, max `100` pages) to **`inlineData`** via `asyncio.to_thread` + per-request `httpx.Timeout(read=180.0, write=60.0)`, achieving true zero-IAC compatibility and avoiding `8192`-token truncation.
6. `ports.SpeechToText` 3 subclasses (`speech_to_text.py`, `SpeechToTextV2`, `SpeechToTextV2Chirp`), `depth=2` still running `convert_number_to_written_text`, missing `file_result.error`/timeout, and 60-min/500 MB vs Cloud Run 300s timeout → added dedicated `transcribe_media(...)` across port/subclasses (dropping the broken `depth=2` shortcut) and bounded media to `<= 30 min`, `audio <= 50 MB`, `video <= 250 MB`.
7. Existing test doubles & lightweight apps (`conftest.py`, `test_pedagogical_rubrics_and_calibration.py`, `test_vertex_rest_and_stt_upgrade.py`) missing from Section 4 → added explicitly.
8. `POST /api/v1/processor/generate_question` `400` guard (`endpoints.py:817-825`) & `_get_themed_short_explanation_query()` assuming `<topic_input>` → placed `specific_knowledge` validation ahead of `L817-825` and parameterized `_get_themed_short_explanation_query(has_user_input: bool)`.
9. `ports.Storage` missing `delete_blob` & `read_blob_prefix`, wrong `storage` vs `storage_factory`, blocking `get_blob_*`, `upload_by_file` `os.remove` side effect, and `Content-Disposition` filename quote injection → added `ports/storage.py` & `cloud_storage.py` updates, `storage_factory(material.bucket_name)`, and strict ASCII filename sanitization.
10. Assumption 5 (`_ENV != "prd"` inline fallback) breaks pytest (`env="local"`) and staging Cloud Run (`_ENV=dev`) → always publish via `ports.MessagePublisher` with explicit opt-in `_INLINE_REFERENCE_MATERIAL_PROCESSING=true` (default `false`).
11. State-machine, TOCTOU, & collateral edge cases → restricted `PATCH extracted_text` to `status == "ready"` (`>= 10` chars), mandated DB commit before GCS delete on `DELETE` (catching `IntegrityError` → `409`), added safe fallback on empty/missing material in `processor/_handle`, and kept `MAX_REFERENCE_MATERIAL_LENGTH = 12000` untouched via separate `MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH = 30000`.

### Frontend Findings Reconciled (12 `Valid + actionable`, 1 `Valid trade-off`)
1. `if (!response?.data)` breaks `DELETE` `204 No Content` → `deleteReferenceMaterial` guards `if (!response)` while JSON endpoints guard `if (!response?.data)`.
2. `src/services/exam.ts` missing from Section 4 (`createExam`/`updateExamById` emitting duplicate `'error_api'`) → added `isReferenceMaterialError(error)` exclusion in `services/exam.ts`.
3. `QuestionsEditor` unmounts on `QuestionDialog` close (killing polling & stranding `processing`/`failed` selections), transient poll error stopping polling, and Submit not gated on `ready` → added `QuestionDialog.tsx` hook-in, drove polling from `question.reference_material_id` with 5-retry transient error tolerance, reflected ready state in `QuestionDialog` checkmarks, and gated Exam Submit on all attached materials being `ready`.
4. Missing `enabled: !preview && isEditable && isAdmin` on picker, `QuestionDialog` dropping `isEditable`, and missing `useRBAC()` `isAdmin` guard on `/admin/reference-materials` → added all three guards.
5. `['reference-materials-picker']` missing `page_size=-1` → specified `page_size=-1` (server-capped at `500`) + synthesized `<SelectItem>` fallback from `question.reference_material`.
6. GCS `PUT` MIME mismatch & non-empty browser MIME aliases → send `registered.content_type` on `axios.put` and normalize `audio/mp3`, `audio/x-wav`, `audio/x-m4a`, `text/x-markdown`, `application/octet-stream`, `""`.
7. `services/questions.ts` `reject(null)` + `useReference` leaking `Phrases` `text_data` into `specific_knowledge` → rethrow real `AxiosError`, guard `if (!response?.data)`, and send `text_data: ''` for `specific_knowledge`.
8. Nested `<form>` synthetic event bubbling from Radix Portal → explicitly prohibited `<form>` inside `QuestionsEditor` inline panel and required `type="button"` on all inline buttons.
9. `FormQuestions.tsx` `lastReferenceMaterialId` inheriting archived/failed material + Zod `superRefine` missing `path: ["questions"]` → filter `lastReferenceMaterialId` to `ready && !archived_at` and require `path: ["questions"]`.
10. `TextEditor.tsx` props, `text-editor.json`, `IQuestion`/`IExamResponse` types, `sidebar.options.reference_materials`, icon registration, `"reference_materials"` namespace wrapper, missing toast keys, GCS `PUT` failure orphan cleanup, and `text-slate-800 dark:text-slate-100` / `sm:max-w-2xl` styling → added across Sections 4–5.
11. **Valid trade-off (`api.ts` `404` auto-toast):** Because `src/Frontend/src/api/api.ts:150` must not change (per Section 8), any `404` response already triggers `api.ts`'s fallback toast before resolving `undefined`. Callers of `reference-materials` services catching `undefined`/404 errors must avoid emitting a duplicate second toast.

### Open Questions & Pre-Production Empirical Checks
- **Open Product Questions:** None.
- **Pre-Production Staging Check:** Empirically validate `gemini-4-hydrogen` (`_ENABLE_GEMINI_4_UPGRADE=true`) `inlineData` OCR latency/output on an 8-page scanned PDF batch and `SpeechToTextV2.transcribe_media` `InlineOutputConfig` transcript size on a 25–30 min recording in staging.
