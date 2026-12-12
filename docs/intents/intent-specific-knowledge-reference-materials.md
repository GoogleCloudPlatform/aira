# Intent: Dynamic Reference Materials for Specific Knowledge Questions

**Status:** Confirmed, Source-Reconciled & Doubt-Verified (Ready for Implementation Planning)  
**Date:** 2026-12-12

## Detected Stack & Locked Versions

- **Backend (`src/Backend/pyproject.toml`, verified against installed Poetry venv):** Python `>=3.11,<3.14` (bundled `pyexpat` `expat_2.7.4`), `fastapi` `0.115.6` (`^0.115.0`), `fastapi-injector` `0.6.2` (`^0.6.0`), `injector` `0.20.1` (`^0.20.1`), **Pydantic v1** `1.10.19` (`^1.10.9`), `sqlalchemy` `2.0.37` (`^2.0.25`, async + `MappedAsDataclass`), `alembic` `1.14.0` (`^1.13.1`, current pinned single head `e4a7c2b91f30`), `pypdf` `5.4.0` (`^5.4.0`), `httpx` `0.27.2` (`^0.27.0`), `google-cloud-storage` `2.19.0` (`^2.11.0`), `google-cloud-speech` `2.29.0` (`^2.21.0`), `google-cloud-pubsub` `2.25.0` (`^2.18.1`), `ffmpeg-python` `0.2.0` (`^0.2.0`), `python-multipart` `0.0.29` (`^0.0.29`).
  - **Current Specific Knowledge / Theme Surface:**
    - `src/Backend/src/api/models/exams.py`: `QuestionType.SPECIFIC_KNOWLEDGE = "specific_knowledge"`, `QuestionTheme` PostgreSQL ENUM (`monica_agua_boa`, `o_menino_maluquinho`, `o_pequeno_principe`), `Question.theme` (nullable ENUM), `Exam.questions` relationship (`lazy="joined"`).
    - `src/Backend/src/api/adapters/google/themes/*.txt`: 3 static files (`monica_agua_boa.txt`, `o_menino_maluquinho.txt`, `o_pequeno_principe.txt`).
    - `src/Backend/src/api/adapters/google/generative_ai.py`: `THEMES_DICT`, `_VERTEX_HTTP_TIMEOUT` (`read=60.0s`), `_load_txt_to_chroma` / `_process_collection` (local ephemeral ChromaDB on Cloud Run with `--max-instances=2`), `generate_question`, `evaluate_test`, `_get_themed_short_explanation_query`, `_evaluate_themed_short_explanations`.
    - `src/Backend/src/api/adapters/google/cloud_storage.py`: `CloudStorage.generate_signed_url` (V4 signed URLs; binds `content_type` on `PUT`, supports `response_disposition` and `response_type` on `GET`; `_SAFE_MIMETYPE_RE` allows `type/subtype` only, no `; charset=...` parameters).
    - `src/Backend/src/api/adapters/google/speech_to_text_v2.py`: `SpeechToTextV2.process` (`BatchRecognize` with `InlineOutputConfig`, plus reading-fluency `_rerun_audio` silence slicing when `depth < 2` and `util.convert_number_to_written_text`).
    - `src/Backend/src/api/helpers/prompt_safety.py`: XML escaping (`wrap_untrusted_xml`), `MAX_REFERENCE_MATERIAL_LENGTH` (currently `12000`), prompt-injection defenses and localized fallbacks (`pt-BR`, `en-US`, `es-ES`).
    - `src/Backend/src/api/routers/exams/{endpoints,schemas}.py`: `POST /api/v1/exams` and `PATCH /api/v1/exams/{exam_id}` (`Security(auth.get_token, scopes=["admin"])`).
    - `src/Backend/src/api/routers/processor/{endpoints,schemas}.py`: `POST /api/v1/processor/generate_question` and Pub/Sub handler loading authoritative `Question` from PostgreSQL before calling `gen_ai.evaluate_test(...)`.
    - `src/Backend/src/api/routers/users/endpoints.py`: Student exam question listing (`GET /api/v1/users/{user_id}/exams/{exam_id}/questions`) and answer submission (`POST .../questions/{question_id}`).
  - **Existing Private Upload & Async Processing Surface (Reusable Infrastructure):**
    - `src/IAC/04-storage.tf`: Private GCS bucket `${project_id}-aira-kb-files` (`_KB_BUCKET_PATH`) with `public_access_prevention = "enforced"`, `uniform_bucket_level_access = true`, CORS configured for frontend/local origins, and `google_storage_bucket_iam_binding.backend_kb_objectAdmin` granting `roles/storage.objectAdmin` to `service_account_backend` and `service_account_gcs`.
    - `src/IAC/06-message_service.tf`: `kb_processing_topic` pushing OIDC-authenticated messages (`ack_deadline_seconds = 600`) to `${var.backend_url}/api/v1/admin/knowledge-base/process-message`.
    - `src/Backend/cloudbuild.yaml`: Cloud Run deployed with `--memory 8Gi`, `--cpu 2`, `--min-instances 1`, `--max-instances 2` (default request-based CPU allocation and default 300s request timeout — neither `--no-cpu-throttling` nor `--timeout` is set).
    - `src/Backend/src/api/routers/knowledge_base/endpoints.py` & `src/Backend/src/api/domain/service/knowledge_base_processor.py`: Signed PUT/GET URL flow, `pypdf` extraction, and `ffmpeg` + Cloud STT v2 audio/video transcription respecting `platform_settings.default_language`.
- **Frontend (`src/Frontend/package.json`, verified against installed `node_modules`):** `next` `15.5.29` (App Router), `react` `18.2.0` (Next bundles React 19 internally), TypeScript `^5`, Tailwind `^3.4.3`, `next-intl` `3.26.5` (`en-US`, `pt-BR`, `es-ES`), `react-hook-form` `7.51.0`, `zod` `3.22.4`, `@tanstack/react-query` `5.28.6`, `@radix-ui/react-select` `2.0.0`, `@radix-ui/react-dialog` `1.0.5`, `axios` `1.6.7`, `pnpm@9.0.2`.
  - **Current Specific Knowledge UI Surface:**
    - `src/Frontend/src/components/visors/QuestionsEditor.tsx`: Renders the hardcoded `QuestionTheme` `<Select>` dropdown when `question_type === QuestionType.IndustryAreas` (`specific_knowledge`).
    - `src/Frontend/src/components/text-editor/TextEditor.tsx`, `src/Frontend/src/context/questions.tsx`, `src/Frontend/src/forms/exam/{FormQuestions,FormCreateExam,FormEditExam,schema}.tsx/.ts`, `src/Frontend/src/services/questions.ts`, `src/Frontend/src/constants/enums.ts`.
    - `src/Frontend/src/components/menu/Menu.tsx`: Admin sidebar navigation (`exams`, `knowledge_base`, `pedagogical_rubrics`, etc.).

## Background & Motivation

When creating or editing an exam and adding a **Specific Knowledge** (`specific_knowledge`) question, AIRA currently displays a dropdown populated with three hardcoded reference materials (`Turma da Mônica - Água Boa`, `O Menino Maluquinho`, `The Little Prince`) backed by static `.txt` files checked into the repository and a PostgreSQL ENUM (`questiontheme`).

Administrators cannot provide their own curricular texts, documents, images, or multimedia lessons to ground Specific Knowledge questions without editing code, adding `.txt` files, and running an Alembic ENUM migration (`docs/adding-new-themes.md`). Moreover, dynamic content cannot rely on Cloud Run's ephemeral local ChromaDB disk across container restarts or multiple instances (`--max-instances=2`).

This initiative replaces hardcoded themes in exam authoring with a **reusable, administrator-managed Reference Materials library** so that Specific Knowledge questions can be generated from — and student spoken answers strictly corrected and graded against — custom instructional content attached by administrators.

## Confirmed Definitions & Requirements

### 1. Reusable Platform-Wide Reference Materials Library (Decoupled from Pedagogical Knowledge Base)
- Introduce a **dedicated, platform-wide Reference Materials library** decoupled from the existing Pedagogical Knowledge Base (`/admin/knowledge-base`, which stores teacher remediation guides for the ADK Agent and indexes into `pedagogical_kb` / Vertex AI Datastore).
- Reference Materials have their own PostgreSQL table (`reference_materials`), Hexagonal ports/adapters (`src/api/{models,ports,adapters/sqlalchemy,adapters/memory}/`), admin-only REST router (e.g., `/api/v1/admin/reference-materials`), and admin management UI.
- Materials created either from the standalone management screen **or** inline inside the Specific Knowledge question editor live in the same reusable library and can be attached to questions across any exam (and reused across multiple questions within the same exam).

### 2. Legacy Hardcoded Themes Backward Compatibility
- **Remove the 3 hardcoded themes from new authoring UI:** When adding a new Specific Knowledge question (or changing a question's reference material), the selector lists **only** Reference Materials from the library — never `Turma da Mônica - Água Boa`, `O Menino Maluquinho`, or `The Little Prince`.
- **Preserve existing exams in PostgreSQL:** Keep the nullable `questions.theme` column and existing `themes/*.txt` fallback strictly for **existing legacy exams** where `question.theme IS NOT NULL` and `question.reference_material_id IS NULL`:
  - Legacy exams continue to load cleanly in Edit and Preview mode (displaying a read-only legacy indicator for the old theme so selectors never render blank) and continue to save unchanged edits.
  - Legacy student responses continue to be evaluated/graded using the legacy theme fallback if `reference_material_id` is absent.
  - If an administrator attaches a new Reference Material to a legacy question (before exam `start_date`), `reference_material_id` takes precedence (clearing `theme` to `None`).

### 3. Supported Input Formats, Creation Modes & Extraction Engines
Administrators can add a Reference Material in two ways:
1. **Direct Pasted / Typed Plain Text:** Provide a title (and optional description) plus plain text content directly in the form — immediately marked `ready` with no file upload required.
2. **File Upload (All Document, Image, Audio & Video Formats):**
   - **Plain & Markup Text:** `.txt`, `.md`, `.html` / `.htm` (strip scripts/styles/tags safely to plain text).
   - **Office Documents:** `.docx`, `.pptx` (extract text from document/slide XML safely with ZIP-bomb & XXE guards).
   - **PDF Documents (`.pdf`):** Extract embedded text via `pypdf`; when a PDF has no extractable text layer (scanned/image-only PDF or below a minimal text threshold), **automatically trigger OCR** via Vertex AI Gemini multimodal.
   - **Images:** Common raster image formats (e.g., `.png`, `.jpg`/`.jpeg`, `.webp`) processed via **automatic OCR** using Vertex AI Gemini multimodal.
   - **Audio & Video:** Common audio (e.g., `.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`) and video (e.g., `.mp4`, `.webm`, `.mov`) formats transcribed via existing **`ffmpeg` + Cloud Speech-to-Text v2** (matching `KBProcessorService` and respecting active `platform_settings.default_language`).
- **Extraction Engine Choices & Source-Verified Constraints:**
  - **OCR (images & scanned PDFs):** Vertex AI Gemini multimodal REST API (`generateContent`) via **`inlineData` (base64)**, avoiding `tesseract-ocr` / `poppler-utils` system binaries in `src/Backend/Dockerfile`, eliminating any Vertex AI Service Agent (`gcp-sa-aiplatform`) GCS bucket IAM dependency in `src/IAC/04-storage.tf`, and preventing `generative_ai.py`'s `8192`-token output ceiling from truncating large scanned documents:
    - Images (`<= 14 MB`) are sent directly via `inlineData`.
    - Scanned/image-only PDFs (`<= 50 MB`, `<= 100` pages for OCR; text-layer PDFs still support up to `1,000` pages) are split via `pypdf.PdfWriter` into batches of `<= 8` pages and `<= 10 MiB` and sent sequentially via `inlineData` using `asyncio.to_thread(...)` and a per-request `httpx.Timeout(connect=10.0, read=180.0, write=60.0, pool=10.0)`.
    - Check `reader.is_encrypted` in `pypdf 5.4.0` before deciding on OCR fallback: attempt `reader.decrypt("")` for permission-only locks and fail fast with a clear error for password-protected PDFs instead of falling through to OCR.
  - **Audio / Video Transcription:** Existing `ffmpeg` (`ffprobe` stream & duration check to fail cleanly on audio-less videos + 16 kHz mono WAV extraction) + dedicated plain batch transcription method (`SpeechToTextV2.transcribe_media`) bypassing student-reading-fluency silence-rerun slicing (`_rerun_audio`) and `convert_number_to_written_text`, checking `file_result.error`, and setting an explicit timeout on `operation.result(...)`. Enforce safe upload/duration caps (`audio <= 50 MB`, `video <= 250 MB`, duration `<= 30 min`) to fit reliably inside `InlineOutputConfig` and Cloud Run's default 300s timeout.
  - **Text / Markup / Office / Text-Layer PDF:** Zero new external dependencies required — use `pypdf 5.4.0` for text-layer PDFs, Python stdlib `html.parser` for `.html`/`.htm` (stripping `<script>`/`<style>`), and hardened stdlib `zipfile` + `xml.etree.ElementTree` (backed by installed `expat_2.7.4` with entity-amplification protection, plus explicit `<!DOCTYPE`/`<!ENTITY` rejection and streamed cumulative uncompressed-byte/entry-count caps) for `.docx` and `.pptx`.
  - **Browser `File.type` Normalization & Server-Side Magic-Byte Validation:** Because browsers frequently report `""`, `application/octet-stream`, or non-canonical aliases (`audio/mp3`, `audio/x-wav`, `audio/x-m4a`, `text/x-markdown`), both Frontend and Backend normalize canonical MIME types from allow-listed extensions, bind that exact canonical `Content-Type` into the GCS V4 `PUT` signature (with Frontend sending the server-returned `content_type` on `axios.put`), and verify file magic bytes / ZIP structure / `ffprobe` streams on the Backend via byte-prefix reads (`read_blob_prefix`).

### 4. Hybrid Upload & Processing Pipeline (Zero New Terraform Resources)
- **Zero Terraform Changes (`src/IAC/`):**
  - Store uploaded Reference Material binaries under a dedicated object prefix **`reference-materials/{material_id}/{material_id}.{ext}`** inside the **existing private GCS bucket** (`_KB_BUCKET_PATH` / `{project_id}-aira-kb-files`, which already enforces private access, CORS for frontend/local origins, and backend SA `objectAdmin`).
  - Browser uploads files directly to GCS via **V4 signed `PUT` URLs** using raw `axios.put(signedUrl, file, { headers: { 'Content-Type': canonicalContentType } })` (never the app's `api` client, which attaches `Authorization: Bearer ...` and breaks V4 signatures), cleanly bypassing Cloud Run's hard **32 MiB** HTTP/1.1 request body limit.
- **Hybrid Synchronous + Asynchronous Processing:**
  - **Immediate (`status = "ready"`):**
    - Pasted/typed plain text (`POST` directly saves extracted text and returns `ready`).
    - Fast text-extractable files (`TXT`, `MD`, `HTML`, `DOCX`, `PPTX`, and text-layer `PDF` within synchronous size/time bounds) are extracted synchronously on `confirm-upload` and return `status = "ready"` immediately so inline exam authoring can invoke AI question generation without waiting.
  - **Asynchronous (`status = "processing"` → `"ready"` | `"failed"`):**
    - Heavy extraction — **images (OCR)**, **scanned/image-only PDFs (automatic OCR fallback detected on `confirm-upload`)**, **audio**, and **video** — transitions to `processing` and is processed asynchronously.
    - Dispatch via the **existing Pub/Sub processing topic** (`kb_processing_topic` / existing OIDC-verified push handler using a typed job discriminator, with safe local/dev fallback), avoiding any new Terraform topic/subscription provisioning.
    - **Cloud Run CPU-Throttling Compliance:** Inside the OIDC-verified Pub/Sub push handler, **`await` Reference Material extraction directly before returning `200`** (do **not** offload to FastAPI `BackgroundTasks` and return `200` immediately, because Cloud Run's default request-based CPU allocation throttles CPU once the response finishes and prematurely ACKs Pub/Sub). Implement idempotency (skip if already `ready`), return `500` on transient failures for Pub/Sub retry, and mark `failed` + return `200` on permanent errors (corrupt/encrypted/unsupported files) to prevent poison-pill loops.
    - Expose material status (`registering`, `processing`, `ready`, `failed`, plus sanitized `error_message`), live UI polling via TanStack Query v5 `refetchInterval: (query) => ...` while `processing`, and an admin **Retry** action for `failed` materials.

### 5. Database Schema, Normalization & Lifecycle / Referential Integrity
- **Normalized Storage (`reference_materials` table + `questions.reference_material_id` FK):**
  - Store `title`, optional `description`, `source_type` (`text` | `file`), optional GCS metadata (`bucket_name`, `file_path`, `original_filename`, `content_type`, `size_bytes`), `status` (`registering` | `processing` | `ready` | `failed`), `error_message`, `extracted_text` (`TEXT`, nullable while processing), `archived_at` (nullable timestamp), and standard `DefaultColumns` (`id`, `created_at`, `updated_at`).
  - Add nullable FK `questions.reference_material_id -> reference_materials.id` (`ON DELETE RESTRICT`, indexed) on `questions`.
  - **Do NOT duplicate/snapshot `extracted_text` onto `questions`:** `Exam.questions` uses `lazy="joined"` on a `db-f1-micro` Cloud SQL instance; keep `extracted_text` normalized on `reference_materials` with SQLAlchemy 2.0 `deferred=True` (and explicitly `.options(sa.orm.undefer(models.ReferenceMaterial.extracted_text))` in detail/generation/grading queries so async access never triggers `MissingGreenlet` on `db.Base`, which does not mix in `AsyncAttrs`). Place nullable `Question.reference_material_id` (`default=None`) after required columns on `Question` per `MappedAsDataclass` ordering rules, with no eager `lazy="joined"` relationship to `ReferenceMaterial`.
  - Note: Update the pinned Alembic single-head revision assertion in `src/Backend/tests/integration/test_no_default_admin_credentials.py` when adding the migration.
- **Edit, Archive & Delete Rules:**
  - **Metadata (`title`, `description`):** Editable by admins at any time.
  - **Content (`extracted_text` edits or file replacement):** Editable by admins **only while 0 referencing exams have started** (`exam.start_date <= now`). Once any referencing exam has started, content mutations fail closed with `409 Conflict` so historical/active grading remains immutable and auditable.
  - **Archive / Restore (Soft-Delete):** Supported at any time (even when referenced by exams). Archived materials are excluded from new-question dropdowns/pickers, while remaining intact in PostgreSQL so existing exams can still be previewed and student answers graded.
  - **Hard Delete (DB + GCS):** Allowed **only when 0 `Question` rows reference the material**. Attempting to hard-delete a referenced material returns `409 Conflict` (reporting reference usage and guiding the admin to Archive instead).

### 6. Specific Knowledge Question Rules & Backend Write Enforcement
- **Cardinality & Requiredness:**
  - Every new **Specific Knowledge** (`specific_knowledge`) question must attach **exactly 1 `ready`, non-archived Reference Material**.
  - A `ready` Reference Material is **mandatory** both to invoke AI question generation (`POST /api/v1/processor/generate_question`) and to save an exam (`POST /api/v1/exams` and `PATCH /api/v1/exams/{exam_id}`), except for unchanged legacy questions that retain a valid `questions.theme` (`reference_material_id = None`).
  - **Manual Authoring Preserved:** Administrators can still write or edit the Specific Knowledge question text manually (without clicking AI Generate) after attaching a Reference Material; the attached material is still stored on the question and used to ground AI grading of student spoken answers.
- **Server-Side Validation & Pool Safety:**
  - Validate `reference_material_id` existence, `status == "ready"`, and non-archived status (allowing an already-linked archived material on `PATCH` if unchanged on that question) inside the active `UnitOfWork` strictly **before** Cloud STT client initialization or phrase-set creation/deletion (preserving AIRA's 4-connection DB pool invariant and zero orphan STT side effects).
  - Non-`specific_knowledge` questions must not carry a `reference_material_id` (rejected or cleared consistently).
  - Keep `src/Backend/src/api/adapters/memory/` in sync with any new/updated repository port methods.

### 7. Durable Size-Adaptive Gemini Grounding (Generation & Student Answer Grading)
- **Eliminate Ephemeral Local ChromaDB for Dynamic Materials:**
  - Both question generation (`POST /api/v1/processor/generate_question`) and student answer evaluation (`evaluate_test` in `processor/_handle`) load the authoritative `extracted_text` from **PostgreSQL** via `reference_material_id` — guaranteeing consistency across Cloud Run restarts and multiple instances (`--max-instances=2`).
- **Size-Adaptive Grounding Strategy:**
  - **Within Prompt Budget (~30,000 characters):** Pass the **entire** sanitized `extracted_text` directly inside `<reference_material>` for 100% document fidelity with zero retrieval misses and zero extra embedding calls.
  - **Above Prompt Budget (large documents / long audio-video transcripts):** Deterministically split `extracted_text` into overlapping chunks and select the top relevant chunks up to the prompt budget, keyed by:
    - the administrator's `user_input` topic (or representative spread if omitted) during **question generation**;
    - the authoritative `question_text` (and optionally key terms from the question) during **student answer evaluation**.
- **Strict Grounding & Pedagogical Calibration:**
  - **Generation (`_get_themed_short_explanation_query`):** Generate a concise, verbal-response Specific Knowledge question grounded exclusively in `<reference_material>`, directed by `<topic_input>` when supplied, avoiding `<blocked_questions>`, and calibrated by `<pedagogical_rubric>` and active `platform_settings.default_language`.
  - **Grading (`evaluate_test`):** Evaluate the student's spoken transcript (`<student_response>`) **strictly grounded in `<reference_material>`** — factual claims must align with the attached material, while tolerating Speech-to-Text transcription noise and grade-appropriate paraphrasing, and producing concise motivational feedback in the active platform language calibrated by `<pedagogical_rubric>`.
  - **Prompt Safety:** Treat `<reference_material>` strictly as untrusted data wrapped via `prompt_safety.wrap_untrusted_xml(...)` under `_DATA_ONLY_POLICY`; never allow instructions embedded inside uploaded documents/transcripts to override grading rules, JSON schema, or safety policies.

### 8. Student Privacy & Visibility
- Reference Materials (files, signed URLs, titles, descriptions, and `extracted_text`) are **completely hidden from students**.
- Student exam endpoints (`GET /api/v1/users/{user_id}/exams/{exam_id}/questions`, etc.) must **never** return `reference_material_id`, material metadata, signed download URLs, or `extracted_text`.
- All Reference Material endpoints require `Security(auth.get_token, scopes=["admin"])` (except the OIDC-verified Pub/Sub push worker).

### 9. Admin Management UI & Inline Question Authoring UX
- **Dedicated Admin Sidebar Page (`/admin/reference-materials`):**
  - Admin-only navigation entry in `src/Frontend/src/components/menu/Menu.tsx` alongside `exams` and `pedagogical_rubrics`.
  - Full library management:
    - List with search/pagination, status badges (`ready`, `processing`, `failed`, `archived`), source type/format indicator, and exam reference count.
    - Create via **Paste Text** or **Upload File** (with client-side MIME/extension validation, upload progress, and automatic polling for async OCR/audio/video jobs).
    - **Inspect & Edit:** View original file via admin-only signed `GET` URL (with safe `response_disposition` and `response_type` overrides — forcing `attachment` and `text/plain` or `application/octet-stream` for `.html`/`.htm` to prevent stored XSS while respecting `cloud_storage.py`'s `_SAFE_MIMETYPE_RE`), read full `extracted_text`, and edit title/description or correct OCR/transcription typos in `extracted_text` (with content editing disabled and clearly explained once any referencing exam has started).
    - **Lifecycle Actions:** Retry failed processing, Archive/Restore, and Hard Delete (disabled or clearly explained when referenced by exams).
- **Inline Specific Knowledge Question Editor (`QuestionsEditor.tsx`):**
  - Replace the hardcoded 3-theme dropdown with a compact **Reference Material picker** (listing `ready`, non-archived materials via TanStack Query v5) **plus** an inline collapsible panel / mode toggle inside the existing `QuestionsEditor` modal (supporting quick file upload or paste text right inside the dialog — avoiding nested Radix `<Dialog>` focus-trap conflicts).
  - If an inline upload triggers async OCR/audio/video processing, display live status polling (`useQuery` with TanStack Query v5 `refetchInterval: (query) => ...`, returning `false` once `status` is `ready` or `failed`) inside the question modal, keeping **Generate Question** and **Exam Submit** gated until the selected material reaches `status === "ready"` (fail closed on loading/error/processing states, with Retry).
  - Allow quick preview of the attached material's title/status (and inline expandable text preview) from the question modal.
  - When editing/previewing an existing exam whose Specific Knowledge question uses an **archived material** or a **legacy `theme`**, always synthesize a matching non-empty `<SelectItem>` so Radix `<Select>` (which forbids `<SelectItem value="">`) never renders blank.
- **3-Locale i18n Parity:** Add all new UI labels, status messages, error notices, and parameterless Zod `FormMessage` keys across all 3 locales (`en-US`, `pt-BR`, `es-ES`), guarded by `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`.

## Security & Operational Invariants

- **Admin RBAC & OIDC Fail-Closed:** All Reference Material CRUD/upload/view/retry endpoints require `Security(auth.get_token, scopes=["admin"])`; async Pub/Sub push endpoint verifies OIDC and fails closed; students can never access material content or signed URLs.
- **GCS Bucket/Prefix Allow-Lists & Upload Validation:** Enforce strict prefix allow-list (`reference-materials/{id}/...`), content-type & file-size caps on register/confirm, filename sanitization (no path traversal), and GCS blob existence/size verification before extraction.
- **Parser Hardening:** Defend OOXML (`.docx`, `.pptx`) extraction against ZIP bombs (decompressed entry size/count limits) and XML entity expansion (XXE), strip `<script>`/`<style>` from `.html`, strip NUL bytes (`\x00`) before PostgreSQL writes, and clean up `/tmp` artifacts in `finally` blocks.
- **Prompt Injection Defense:** Wrap extracted material in XML delimiters under `_DATA_ONLY_POLICY` (`prompt_safety.py`) for both generation and grading; sanitize generated questions and evaluation feedback.
- **DB Pool & Memory Bounds:** Keep `extracted_text` out of list queries and `Exam.questions` eager joins; never run `SessionFactory` lookups inside an open `UnitOfWork` block (`_DB_POOL_SIZE=2`, `_DB_MAX_OVERFLOW=2`).

## Scope Boundaries & Non-Goals (Out of Scope)

- **No changes to `/admin/knowledge-base` or `src/Agent/`:** The Pedagogical Knowledge Base and ADK Agent remediation workflow remain completely independent and untouched (aside from any minimal shared job-discriminator routing if reusing the existing Pub/Sub push endpoint).
- **No Terraform changes (`src/IAC/`):** Reuse existing private GCS bucket (`_KB_BUCKET_PATH`) under prefix `reference-materials/` and existing Pub/Sub processing queue.
- **No student-facing reference material viewer:** Reference Materials are strictly server-side/admin-side grounding artifacts.
- **No multi-material attachment per question:** Exactly 1 Reference Material per Specific Knowledge question.
- **No code or specification files yet:** This document captures confirmed intent only; the technical specification and implementation will follow in subsequent steps.

## Success Criteria

1. **Reference Materials Library & Ingestion:**
   - Admins can create Reference Materials via direct pasted text (immediately `ready`), fast document uploads (`TXT`, `MD`, `HTML`, `DOCX`, `PPTX`, text-layer `PDF` — immediately `ready` on confirm), and heavy media/OCR uploads (images, scanned/image-only `PDF`s via Gemini multimodal OCR, audio & video via `ffmpeg` + Cloud STT v2 — async `processing` → `ready`/`failed` with Retry).
   - Admins can inspect original files (signed `GET` URL) and `extracted_text`, edit title/description anytime, edit `extracted_text` while no referencing exam has started (`409` after start), archive/restore referenced materials, and hard-delete unreferenced materials (`409` when referenced).
2. **Exam Authoring & Grounded Generation/Grading:**
   - The 3 hardcoded themes no longer appear when creating new Specific Knowledge questions; admins pick from ready library materials or upload/paste inline.
   - `POST /api/v1/processor/generate_question` and `POST`/`PATCH /api/v1/exams` enforce a `ready` Reference Material for new Specific Knowledge questions (blocking save/generation until ready, while supporting manual question writing after attachment).
   - `evaluate_test()` grades student spoken answers strictly grounded in the question's PostgreSQL-backed Reference Material (using size-adaptive full text or deterministic chunk selection) with no ephemeral local ChromaDB dependency.
   - Legacy exams with `questions.theme` continue to preview, edit (unchanged), and grade cleanly.
3. **Privacy, Localization & Quality Gates:**
   - Student endpoints never expose Reference Material files, URLs, metadata, or extracted text.
   - Full 3-locale i18n parity (`en-US`, `pt-BR`, `es-ES`), Backend integration tests (`pytest`), `ruff`, strict `mypy`, and Frontend `pnpm test && pnpm lint && pnpm exec tsc --noEmit && pnpm build` pass cleanly.

## Decision Log (`/grill-me` Resolutions)

| # | Design Branch | Confirmed Decision |
| --- | --- | --- |
| 1 | Attachment model | Reusable platform-wide Reference Materials library (managed independently or inline, pickable across exams). |
| 2 | Relation to Knowledge Base | Dedicated Reference Materials library decoupled from `/admin/knowledge-base`, with standalone admin screen + inline question modal create/pick. |
| 3 | Legacy 3 hardcoded themes | Remove from new authoring UI; keep backward-compatible preview/edit/grading fallback for existing DB rows with `questions.theme`. |
| 4 | Input formats | Direct pasted/typed text + PDF (with automatic OCR fallback for scanned PDFs), TXT, MD, HTML, DOCX, PPTX, images (automatic OCR), audio, and video. |
| 5 | Upload, processing & IAC | Hybrid processing + zero new Terraform: signed GCS `PUT` URLs under `reference-materials/{id}/` in existing private bucket; immediate `ready` for pasted text & text-extractable docs; async processing + polling + Retry for OCR/audio/video. |
| 6 | Extraction engines | Vertex AI Gemini multimodal (`gs://`) for OCR (images & scanned PDFs), existing `ffmpeg` + Cloud STT v2 for audio/video, lightweight Python parsers for text/HTML/DOCX/PPTX/text PDF. |
| 7 | Gemini grounding strategy | Durable PostgreSQL `extracted_text` (no ephemeral ChromaDB) + size-adaptive grounding (full text up to ~30k chars; deterministic chunk selection by topic/question when larger). |
| 8 | Lifecycle & referential integrity | Normalized `reference_materials` (not copied onto `questions`); hard delete only when unused (`409` if referenced); Archive/Restore hides from new pickers while keeping existing exams gradable; lock content edits once any referencing exam has started. |
| 9 | Cardinality & requiredness | Exactly 1 `ready` Reference Material required per Specific Knowledge question (mandatory for AI generation & exam save; manual question editing still allowed). |
| 10 | Student visibility & grading | Completely hidden from students (server-side only); strictly grounded grading tolerating STT transcription noise and grade-appropriate paraphrasing. |
| 11 | Admin UI & text editing | Dedicated `/admin/reference-materials` sidebar page (view original file & extracted text, edit title/extracted text while unlocked, archive/restore, retry, hard delete unused) + compact inline picker & quick upload/paste in `QuestionsEditor`. |

## Surfaced Conflicts Between Official Docs & Existing Code (Reconciled)

1. **Vertex AI `fileData` (`gs://`) IAM & Output Token Ceiling vs. `src/IAC/04-storage.tf:142-149` & `generative_ai.py:42, 47`**
   - **Official docs (`cloud.google.com/vertex-ai/generative-ai/docs/multimodal/document-understanding`):** Passing GCS URIs via `fileData: { mimeType, fileUri }` requires the Vertex AI Service Agent (`service-<PROJECT_NUMBER>@gcp-sa-aiplatform.iam.gserviceaccount.com`) to have `storage.objects.get` on the bucket; `inlineData` (base64) requires no GCS Service Agent IAM.
   - **AIRA codebase (`src/IAC/04-storage.tf:142-149`, `src/Backend/src/api/adapters/google/generative_ai.py:42, 47, 584-586`):** `backend_kb_objectAdmin` does not grant bucket IAM to `gcp-sa-aiplatform`, `_MAX_OUTPUT_TOKENS_CEILING` caps responses at `8192` tokens (which would silently truncate large single-call scanned PDFs), and `_VERTEX_HTTP_TIMEOUT` caps `read=60.0s` / `write=10.0s` on a synchronous `httpx.Client`.
   - **Reconciliation:** Send all images (`<= 14 MB`) and `pypdf.PdfWriter`-split scanned PDF page batches (`<= 8` pages & `<= 10 MiB` per batch, up to `100` scanned pages) via **`inlineData`** offloaded through `asyncio.to_thread(...)` with per-request `httpx.Timeout(connect=10.0, read=180.0, write=60.0, pool=10.0)` — guaranteeing zero IAC changes and preventing output truncation.
2. **Cloud Run Request-Based CPU Throttling vs. `knowledge_base/endpoints.py:361` (`BackgroundTasks` + Immediate `200`)**
   - **Official docs (`cloud.google.com/run/docs/configuring/cpu-allocation`, `cloud.google.com/run/quotas`, `cloud.google.com/pubsub/docs/push`):** Cloud Run enforces a hard **32 MiB** HTTP/1.1 request body limit, throttles CPU immediately after returning an HTTP response unless `--no-cpu-throttling` is configured, and defaults to a **300s** request timeout; Pub/Sub push relies on HTTP `2xx` after work completes to ACK messages and retries on non-`2xx`.
   - **AIRA codebase (`src/Backend/cloudbuild.yaml`, `src/Backend/src/api/routers/knowledge_base/endpoints.py:361`):** `cloudbuild.yaml` uses default request-based CPU allocation (no `--no-cpu-throttling`), while `knowledge_base/endpoints.py:361` schedules `background_tasks.add_task(...)` and returns `200` immediately.
   - **Reconciliation:** For Reference Material Pub/Sub push messages, `await` extraction directly inside the push handler before returning `200` (with idempotency for already-`ready` rows), return `500` on transient errors for Pub/Sub retry, and mark `failed` + return `200` on terminal errors (corrupt/encrypted/invalid files) to prevent infinite poison-pill retries.
3. **GCS Signed `GET` URL Stored XSS Risk on `.html` Uploads vs. `knowledge_base/endpoints.py:293-295` & `cloud_storage.py:16`**
   - **Official docs (`cloud.google.com/storage/docs/access-control/signing-urls-with-helpers`):** `GET` V4 signed URLs support `response_disposition` and `response_type` overrides to force download (`attachment`) and override served MIME type.
   - **AIRA codebase (`src/Backend/src/api/adapters/google/cloud_storage.py:16, 165-169`, `knowledge_base/endpoints.py:293-295`):** `CloudStorage.generate_signed_url` already implements both parameters, with `_SAFE_MIMETYPE_RE` allowing bare `type/subtype` only (no `; charset=...`), whereas `knowledge_base/endpoints.py` omits both on `/view`.
   - **Reconciliation:** On `GET /api/v1/admin/reference-materials/{id}/view`, force `response_disposition="attachment; filename=\"...\""` and `response_type="text/plain"` (or `"application/octet-stream"`) for `.html`/`.htm` (and safe attachment headers for downloadable document types) so uploaded HTML can never execute inline in a browser.
4. **`SpeechToTextV2.process()` Reading-Fluency Rerun Loop vs. Reference Material Audio/Video Transcription**
   - **Official docs (`cloud.google.com/speech-to-text/v2/docs/batch-recognize`) & AIRA codebase (`src/Backend/src/api/adapters/google/speech_to_text_v2.py:188-253`):** `SpeechToTextV2.process()` uses `BatchRecognize` with `InlineOutputConfig()`, recursively re-slices pauses `>= 5s` via `_rerun_audio` when `depth < 2`, and converts decimal digits into spoken words via `util.convert_number_to_written_text` (even when `depth=2`), while ignoring `file_result.error` and passing no timeout to `operation.result()`.
   - **Reconciliation:** Implement a dedicated `transcribe_media(...)` method across `ports.SpeechToText` subclasses (plain `BatchRecognize` with no silence-rerun slicing and no number-to-words rewriting, checking `file_result.error` and `operation.result(timeout=...)`), verify audio stream & duration via `ffprobe`, and bound media to `<= 30 min` (`audio <= 50 MB`, `video <= 250 MB`) to fit reliably within `InlineOutputConfig` and Cloud Run's default 300s timeout.
5. **SQLAlchemy `2.0.37` `deferred=True` in Async Mode vs. AIRA's `db.Base` (`MappedAsDataclass` without `AsyncAttrs`)**
   - **Official docs (`docs.sqlalchemy.org/en/20/orm/queryguide/columns.html`, `extensions/asyncio.html`):** Accessing a `deferred=True` attribute on an async ORM instance without `AsyncAttrs` or eager `undefer(...)` raises `MissingGreenlet`.
   - **Reconciliation:** Declare `ReferenceMaterial.extracted_text` with `deferred=True` (or exclude in list queries via `load_only`), explicitly `.options(sa.orm.undefer(models.ReferenceMaterial.extracted_text))` on detail/generation/grading queries, and keep `Question.reference_material_id` as a plain nullable FK (`default=None`, ordered after required fields) with no eager `lazy="joined"` relationship to `ReferenceMaterial`.
6. **MDN `File.type` Empty Strings & `api.ts` Header Injection vs. GCS V4 Signed `PUT` URLs**
   - **Official docs (`developer.mozilla.org/en-US/docs/Web/API/File/type`, `cloud.google.com/storage/docs/access-control/signing-urls-with-helpers`):** Browsers derive `File.type` from OS extension maps (not byte streams) and return `""` for unrecognized extensions (commonly `.md`, sometimes `.docx`/`.pptx`/`.mov`); GCS V4 `PUT` signed URLs require an exact `Content-Type` match and reject unexpected `Authorization` headers.
   - **AIRA codebase (`src/Frontend/src/api/api.ts:62-70`, `KnowledgeBase.tsx:251, 290`):** `api.ts` injects `Authorization: Bearer ...` and resolves `404` as `undefined`; `KnowledgeBase.tsx:251` sends raw `f.file.type` (which would fail `_is_safe_mimetype` when `""`) and uses raw `axios.put` for GCS.
   - **Reconciliation:** Normalize canonical MIME type from allow-listed extension when `file.type` is empty/generic, send that exact canonical `Content-Type` on both `/register-upload` and raw `axios.put(...)`, validate magic bytes/structure server-side after download, and guard `if (!response?.data)` on all `api.ts` service calls.
7. **TanStack Query v5 `refetchInterval` Signature & Radix Nested `<Dialog>` Focus Traps**
   - **Official docs (`tanstack.com/query/v5/docs/framework/react/reference/useQuery`, `radix-ui.com/primitives/docs/components/dialog` & `select`):** TanStack Query v5 `refetchInterval` takes `(query) => number | false` (reading `query.state.data`), not v4's `(data, query)`. Stacking a second modal Radix `<Dialog>` inside `QuestionsEditor`'s modal `<Dialog>` risks focus-trap/ARIA-hidden conflicts; `<Select.Item value="">` throws a runtime error.
   - **Reconciliation:** Use `refetchInterval: (query) => (query.state.data?.status === 'processing' ? 3000 : false)`, render inline quick-upload/paste as a collapsible panel / mode toggle inside the existing `QuestionsEditor` dialog (not a nested modal `<Dialog>`), and always synthesize a non-empty `<SelectItem>` for archived materials or legacy themes in Edit/Preview.

## Official Sources & Citations

- **Vertex AI Gemini Multimodal REST API (`generateContent`, `fileData`, `inlineData`, PDF & Image Limits)**
  - Docs: <https://cloud.google.com/vertex-ai/generative-ai/docs/multimodal/document-understanding> and <https://cloud.google.com/vertex-ai/generative-ai/docs/model-reference/inference>
    > PDF inputs support up to **50 MB** and **1,000 pages** per document; GCS references use `fileData: { fileUri: "gs://...", mimeType: "..." }` and require `roles/storage.objectViewer` (`storage.objects.get`) for the Vertex AI service identity on the bucket; `inlineData` passes base64 bytes directly in the request body.
- **Google Cloud Run Quotas, CPU Allocation & Pub/Sub Push Delivery**
  - Docs: <https://cloud.google.com/run/quotas>, <https://cloud.google.com/run/docs/configuring/cpu-allocation>, and <https://cloud.google.com/pubsub/docs/push>
    > Cloud Run enforces a hard **32 MiB** HTTP/1.1 inbound/outbound request size limit. With default request-based CPU allocation, CPU is throttled once an HTTP response is returned, so background work after `200` is unreliable; Pub/Sub push handlers should complete work before returning `2xx` and be idempotent under at-least-once delivery.
- **Google Cloud Storage V4 Signed URLs (`google-cloud-storage 2.19.0`)**
  - Docs: <https://cloud.google.com/storage/docs/access-control/signing-urls-with-helpers> and <https://cloud.google.com/python/docs/reference/storage/latest/google.cloud.storage.blob.Blob#google_cloud_storage_blob_Blob_generate_signed_url>
    > V4 `PUT` signed URLs bind `content_type` into the signature (requiring an exact matching `Content-Type` header on the client `PUT`); `GET` signed URLs support `response_disposition` and `response_type` overrides to control download filename and content type.
- **Google Cloud Speech-to-Text v2 (`google-cloud-speech 2.29.0`)**
  - Docs: <https://cloud.google.com/speech-to-text/v2/docs/batch-recognize>
    > `BatchRecognize` asynchronously transcribes GCS-hosted audio files; AIRA's `SpeechToTextV2` (`src/Backend/src/api/adapters/google/speech_to_text_v2.py`) wraps `BatchRecognize` with `InlineOutputConfig()`.
- **SQLAlchemy `2.0.37` (`MappedAsDataclass`, Deferred Columns, `ondelete="RESTRICT"`, AsyncIO)**
  - Docs: <https://docs.sqlalchemy.org/en/20/orm/dataclasses.html>, <https://docs.sqlalchemy.org/en/20/orm/queryguide/columns.html#deferred-column-loading>, <https://docs.sqlalchemy.org/en/20/core/constraints.html#on-update-and-on-delete>, and <https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html>
    > `MappedAsDataclass` requires columns with defaults after required columns; `deferred=True` excludes heavy columns from default `SELECT`s and requires explicit `options(undefer(...))` in async sessions lacking `AsyncAttrs` to avoid `MissingGreenlet`; `ForeignKey(..., ondelete="RESTRICT")` enforces referential deletion locks at the PostgreSQL level.
  - Locally verified against installed `sqlalchemy 2.0.37` in Poetry venv.
- **Python Standard Library Security (`xml.etree.ElementTree`, `zipfile`, `html.parser`) & `pypdf 5.4.0`**
  - Docs: <https://docs.python.org/3/library/xml.html#xml-vulnerabilities>, <https://docs.python.org/3/library/zipfile.html#zipfile.ZipInfo.file_size>, <https://docs.python.org/3/library/html.parser.html>, and <https://pypdf.readthedocs.io/en/stable/user/extract-text.html>
    > `pypdf` extracts embedded text layers only (not OCR) and requires checking `reader.is_encrypted` / `reader.decrypt(...)`; Python's XML docs warn about entity-expansion attacks (mitigated by Expat `>= 2.4.1`) and archive extraction requires bounding uncompressed bytes rather than blindly extracting untrusted ZIP entries.
  - Locally verified in Poetry venv: `pyexpat.EXPAT_VERSION == "expat_2.7.4"`, `pypdf.__version__ == "5.4.0"`.
- **MDN Web Docs (`File.type`)**
  - Docs: <https://developer.mozilla.org/en-US/docs/Web/API/File/type>
    > `File.type` is derived from OS/browser extension mappings (not file bytes), returns `""` when unrecognized, and must not be relied upon alone for security validation.
- **TanStack Query v5 (`@tanstack/react-query 5.28.6`) — Dynamic Polling (`refetchInterval`)**
  - Docs: <https://tanstack.com/query/v5/docs/framework/react/reference/useQuery>
    > In v5, `refetchInterval: (query) => number | false` receives the `Query` instance (`query.state.data`) and stops polling when returning `false`.
- **Radix UI Primitives (`@radix-ui/react-dialog 1.0.5`, `@radix-ui/react-select 2.0.0`)**
  - Docs: <https://www.radix-ui.com/primitives/docs/components/dialog> and <https://www.radix-ui.com/primitives/docs/components/select>
    > Modal dialogs trap focus (avoid stacking nested modal dialogs inside `QuestionsEditor`); `<Select.Item value="">` throws a runtime error because `value=""` on `<Select.Root>` clears selection to show `<Select.Value placeholder />`.
- **Axios (`1.6.7`) — Error Handling & Raw Signed-URL `PUT`**
  - Docs: <https://axios-http.com/docs/handling_errors>
    > Non-2xx responses reject with an `AxiosError` narrowed via `axios.isAxiosError(error)`; GCS signed `PUT` requests must use a clean `axios.put` call without `api.ts`'s `Authorization` interceptor.

## Unverified Items (`UNVERIFIED`)

- **`UNVERIFIED` — Model-specific multimodal `inlineData` OCR latency/ceilings for `gemini-4-hydrogen`:** While `inlineData` PDF/image support is verified from GA Vertex AI Gemini documentation (2.0/2.5), exact latency and output-token behavior for `gemini-4-hydrogen` (`_ENABLE_GEMINI_4_UPGRADE=true`) on an 8-page scanned PDF batch could not be fetched from public docs and must be empirically verified on the target Vertex AI project.
- **`UNVERIFIED` — `SpeechToTextV2` `BatchRecognize` `InlineOutputConfig` transcript size on 25–30 min recordings in `google-cloud-speech 2.29.0`:** While bounding media to `<= 30 min` is conservative relative to `BatchRecognize`'s 480-minute ceiling, exact `InlineOutputConfig` response sizes depend on speech density and word timestamps and should be verified in staging.
- **`UNVERIFIED` — `fastapi-injector 0.6.2` official external documentation:** No official external documentation site was fetched; DI bindings (`fastapi_injector.Injected(...)` + `dependencies.py`) are verified against installed `0.6.2` and existing AIRA routers.
- **`UNVERIFIED` — Exact deep-link anchor fragments on external documentation sites:** External docs were verified via grounded web search summaries (which return redirect URLs) rather than raw HTML scraping of every anchor; canonical official documentation URLs are cited above, and installed package versions/runtime behavior (`expat_2.7.4`, `pypdf 5.4.0`, `sqlalchemy 2.0.37`) were verified directly in the local environment.
