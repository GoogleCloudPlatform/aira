# Dynamic Reference Materials for Specific Knowledge Questions — Implementation Walkthrough

This walkthrough documents the incremental, Test-Driven Development (TDD) implementation of [`docs/specs/spec-specific-knowledge-reference-materials.md`](../specs/spec-specific-knowledge-reference-materials.md) (sourced from [`docs/intents/intent-specific-knowledge-reference-materials.md`](../intents/intent-specific-knowledge-reference-materials.md)) on branch `dynamic-specific-knowledge`.

---

## 1. Architecture Summary

| Surface | Implemented Behavior |
|---|---|
| **Database & Domain Foundation** | Added `reference_materials` table (Alembic revision `f1b8c3d4e5a6`, single head over `e4a7c2b91f30`) with `extracted_text` (`deferred=True`), `archived_at` (`sa.DateTime(timezone=True)`), and `questions.reference_material_id` FK (`ON DELETE RESTRICT`). Added `api/domain/reference_materials.py` with canonical MIME alias normalization, per-format size limits, ASCII `Content-Disposition` filename sanitization, magic-byte validation, hardened `TXT`/`MD`/`HTML` (`<script>`/`<style>` stripping), hardened `DOCX`/`PPTX` OOXML (`zipfile` + `xml.etree.ElementTree` with `<!DOCTYPE`/`<!ENTITY` and ZIP-bomb guards), `pypdf` encrypted/scanned PDF inspection + `PdfWriter` batching (`<= 8` pages / `<= 10 MiB`, max `100` pages), and deterministic size-adaptive grounding (`select_grounding_material`, full text `<= 30,000` chars or deterministic TF-IDF chunking `> 30,000` chars). |
| **Admin API & Hybrid Sync/Async Processor** | Added admin-only `/api/v1/admin/reference-materials` router (`Security(auth.get_token, scopes=["admin"])`, static `/text` and `/register-upload` declared above `/{material_id}`), supporting pasted text creation, direct GCS V4 signed `PUT` registration/confirmation (resolved via `storage_factory(material.bucket_name)`), synchronous extraction for fast docs (`TXT`, `MD`, `HTML`, `DOCX`, `PPTX`, text-layer PDFs `<= 15 MiB`), and async Pub/Sub dispatch (`job_type: "reference_material"` on `_KB_PROCESSING_TOPIC`) for scanned/large PDFs (`inlineData` OCR batches), images (`<= 14 MB`, Gemini `inlineData` OCR), and audio/video (`<= 30 min`, `ffprobe` + `ffmpeg` + `SpeechToTextV2.transcribe_media`). Enforced XSS-safe signed `GET /view` (`attachment` + `text/plain` for `.html`), `is_content_locked` edit lock once a referencing exam starts, archive/restore, retry, and DB-commit-first hard delete (`409 reference_material_in_use` on referenced materials without deleting GCS blobs). |
| **Exam Validation, Student Privacy & Grounded AI** | Split `QuestionStudentBase` from admin `Question` / `QuestionAdminGet` so neither `GET /api/v1/users/{user_id}/exams/{exam_id}/questions` nor `GET /api/v1/exams/{exam_id}/users/{user_id}` ever exposes `reference_material_id`, material summaries, signed URLs, or `extracted_text`. `POST /api/v1/exams` and `PATCH /api/v1/exams/{exam_id}` validate Specific Knowledge `reference_material_id` (`404`/`422`) inside the active `UnitOfWork` strictly before Cloud STT client/phrase-set calls, enforce multiset preservation for existing legacy themes and archived materials on `PATCH`, and hydrate lightweight `reference_material` summaries on `GET`/`POST`/`PATCH`. `POST /api/v1/processor/generate_question` and `POST /api/v1/processor/_handle` (`evaluate_test`) ground strictly on durable PostgreSQL `extracted_text` (`<reference_material>` XML-escaped under `_DATA_ONLY_POLICY`, `MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH = 30000`), with legacy `questions.theme` fallback preserved for historical rows and graceful non-retrying fallback if a material is unexpectedly missing during grading. |
| **Frontend Admin Library & Specific Knowledge Exam Authoring** | Added `services/reference-materials.ts` (raw `axios.put` with server `content_type`, MIME alias normalization, `if (!response)` guard for `204` delete, `if (!response?.data)` for JSON, orphan cleanup on PUT failure), excluded `isReferenceMaterialError` from duplicate `'error_api'` toasts in `services/exam.ts`, and added RBAC-guarded (`useRBAC()` `isAdmin`) `/admin/reference-materials` management page with polling, inspect/edit drawer (`sm:max-w-2xl`), signed view link, lock banner, retry, archive/restore, and delete guard. Replaced the 3 hardcoded themes in `FormQuestions` and `QuestionsEditor` with a dynamic `['reference-materials-picker']` selector (`page_size: -1`, `enabled: !preview && isEditable && isAdmin`) + collapsible non-`<form>` inline upload/paste panel, moved polling to `QuestionDialog` so it survives dialog close/reopen, gated AI question generation / completion checkmarks / exam submission on ready materials, and delivered 100% 3-locale i18n parity (`en-US`, `pt-BR`, `es-ES`). |

---

## 2. Incremental TDD Slices (`dynamic-specific-knowledge`)

Each slice followed **RED → GREEN → VERIFY → COMMIT** with isolated atomic commits:

### Docs Baseline (`c386a74`)
- **Files:** `AGENTS.md`, `docs/intents/intent-specific-knowledge-reference-materials.md`, `docs/specs/spec-specific-knowledge-reference-materials.md`
- **Summary:** Captured product decisions via `/grill-me`, verified stack contracts against official docs (`source-driven-development`), and reconciled all 25 fresh-context adversarial findings (`doubt-driven-development`: 12 Backend + 13 Frontend) before writing production code.

### Slice 1 — Backend Characterization Tests (`4886904`)
- **Files:** `src/Backend/tests/integration/test_specific_knowledge_grounding.py`
- **Changes:** Pinned legacy Specific Knowledge `GET /api/v1/exams/{exam_id}`, `POST /api/v1/processor/generate_question` with legacy `monica_agua_boa`, and student privacy invariants across both `GET /api/v1/users/{id}/exams/{id}/questions` and `GET /api/v1/exams/{id}/users/{id}`.
- **Verification:** `2 passed`; `ruff check` and strict `mypy` `0` errors.

### Slice 2 — Backend Foundation: Domain, Model, Migration, Ports, Adapters & Test Doubles (`9b02c94`)
- **Files:** `src/Backend/src/api/errors.py`, `src/Backend/src/api/domain/reference_materials.py`, `src/Backend/src/api/models/{reference_material,exams,__init__}.py`, `src/Backend/migrations/versions/2026_12_12_180000-f1b8c3d4e5a6_add_reference_materials.py`, `src/Backend/src/api/ports/{reference_material,storage,genai,speech,unit_of_work,__init__}.py`, `src/Backend/src/api/adapters/{sqlalchemy,memory}/{reference_material,unit_of_work}.py`, `src/Backend/src/api/adapters/google/{cloud_storage,speech_to_text,speech_to_text_v2,generative_ai}.py`, `src/Backend/src/api/helpers/prompt_safety.py`, `src/Backend/src/api/dependencies.py`, `src/Backend/tests/{conftest.py,unit/test_reference_materials_domain.py}`, `src/Backend/tests/integration/{test_pedagogical_rubrics_and_calibration,test_vertex_rest_and_stt_upgrade,test_no_default_admin_credentials}.py`
- **Changes:** Implemented domain parsers/validators/chunking, ORM + Alembic migration (`f1b8c3d4e5a6`), SQLAlchemy & memory repositories, `Storage.delete_blob`/`read_blob_prefix`, `SpeechToText.transcribe_media`, `GenAI.extract_text_from_media` (`inlineData` OCR + `asyncio.to_thread` + extended timeout) + grounded `generate_question`/`evaluate_test`, `MAX_DYNAMIC_REFERENCE_MATERIAL_LENGTH = 30000`, and updated existing test doubles + pinned single-head assertion.
- **Verification:** `83 passed` (including `8` unit tests in `test_reference_materials_domain.py`); `ruff check` and strict `mypy` `0` errors.

### Slice 3 — Backend Reference Materials API & Hybrid Processor (`58239da`)
- **Files:** `src/Backend/src/api/domain/service/reference_material_processor.py`, `src/Backend/src/api/routers/reference_materials/{__init__,schemas,endpoints}.py`, `src/Backend/src/api/routers/{__init__,knowledge_base/endpoints}.py`, `src/Backend/src/api/{factory,dependencies}.py`, `src/Backend/tests/integration/test_reference_materials.py`
- **Changes:** Built `/api/v1/admin/reference-materials` CRUD/lifecycle endpoints, sync + async Pub/Sub processor (`ReferenceMaterialProcessorService`), synchronous `await` handling for `job_type == "reference_material"` inside OIDC-verified `POST /api/v1/admin/knowledge-base/process-message`, and full integration tests (RBAC, text CRUD, upload sync HTML + XSS-safe view, scanned PDF async OCR + retry, memory UoW).
- **Verification:** `5 passed` in `test_reference_materials.py`; `ruff check` and strict `mypy` `0` errors.

### Slice 4 — Backend Exam Validation, Student-Safe Schema Split & Grounded Generation/Grading (`cadadd5`)
- **Files:** `src/Backend/src/api/routers/exams/{schemas,crud,endpoints}.py`, `src/Backend/src/api/routers/processor/{schemas,endpoints}.py`, `src/Backend/tests/integration/test_specific_knowledge_grounding.py`
- **Changes:** Split `QuestionStudentBase` from admin schemas, enforced pre-STT `reference_material_id` validation & `PATCH` multiset preservation, hydrated `ReferenceMaterialSummary` on `GET`/`POST`/`PATCH`, wired `POST /api/v1/processor/generate_question` (`reference_material_id`-only allowed, `text_data=None` for `specific_knowledge`) and `POST /api/v1/processor/_handle` (`evaluate_test` grounded in PostgreSQL `extracted_text` outside open `UnitOfWork` with safe fallback).
- **Verification:** `500 passed` full Backend suite (`15 passed` after final lint refactor); `ruff check` `All checks passed!`, strict `mypy` `Success: no issues found in 6 source files`.

### Slice 5 — Frontend Services, Types, 3-Locale i18n & Admin `/admin/reference-materials` Page (`5107a8e`)
- **Files:** `src/Frontend/src/constants/{endpoints,icons}.ts`, `src/Frontend/src/hooks/useIcon.tsx`, `src/Frontend/src/interfaces/{reference-material,question}.ts`, `src/Frontend/src/services/{reference-materials,exam,questions}.ts`, `src/Frontend/src/libs/i18n/i18n-config.ts`, `src/Frontend/src/libs/i18n/languages/{en-US,pt-BR,es-ES}/{reference-materials,common,form,text-editor,toast}.json`, `src/Frontend/src/components/menu/Menu.tsx`, `src/Frontend/src/components/reference-materials/ReferenceMaterials.tsx`, `src/Frontend/src/app/[locale]/(signed)/admin/reference-materials/page.tsx`, `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`
- **Changes:** Implemented typed Reference Materials service, MIME alias normalization, raw `axios.put` direct GCS upload with orphan cleanup, `204` delete guard, `isReferenceMaterialError` duplicate-toast exclusion in `services/exam.ts`, `getQuestions` error propagation, 3-locale i18n bundles (parameterless `toast.json` keys), admin sidebar item, and RBAC-guarded `/admin/reference-materials` management page.
- **Verification:** `pnpm test` (`11/11`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

### Slice 6 — Frontend Specific Knowledge Exam Authoring (`a8c5612`)
- **Files:** `src/Frontend/src/forms/exam/{schema,FormQuestions,FormCreateExam,FormEditExam}.tsx` (`schema.ts`), `src/Frontend/src/forms/exam/question-dialog/QuestionDialog.tsx`, `src/Frontend/src/context/questions.tsx`, `src/Frontend/src/components/visors/QuestionsEditor.tsx`, `src/Frontend/src/components/text-editor/TextEditor.tsx`, `src/Frontend/tests/pedagogical-rubrics-i18n.test.cjs`
- **Changes:** Removed `QuestionTheme.MonicaAguaBoa` defaults and hardcoded `Object.values(QuestionTheme)` dropdown; added dynamic `['reference-materials-picker']` selector (`page_size: -1`, `enabled: !preview && isEditable && isAdmin`) with legacy/archived fallback synthesis, collapsible non-`<form>` inline upload/paste panel, resilient TanStack Query v5 polling in `QuestionDialog` (surviving dialog close/reopen + live completion checkmark updates), ready-material gating on AI generation and Exam submission, UI-only `reference_material` payload stripping, and Zod `path: ["questions"]` validation.
- **Verification:** `pnpm test` (`12/12`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).

---

## 3. Security & Reliability Verification Checklist

- **Admin-Only RBAC & Zero Non-Admin Polling:** All `/api/v1/admin/reference-materials` routes require `Security(auth.get_token, scopes=["admin"])` (`403` unauthenticated, `401` non-admin). `/admin/reference-materials` and `QuestionsEditor` gate queries behind `useRBAC()` `isAdmin` (`enabled: isAdmin` / `enabled: !preview && isEditable && isAdmin`).
- **Student Privacy Isolation:** Both `GET /api/v1/users/{user_id}/exams/{exam_id}/questions` and `GET /api/v1/exams/{exam_id}/users/{user_id}` serialize via `QuestionStudentBase`, verified in integration tests to omit `reference_material_id`, `reference_material`, `extracted_text`, and signed URLs.
- **XSS, XML/ZIP-Bomb & Prompt-Injection Hardening:** `.html` signed `GET /view` URLs force `Content-Disposition: attachment` + `Content-Type: text/plain` with ASCII-sanitized filenames; OOXML parsers reject `<!DOCTYPE`/`<!ENTITY` and enforce decompressed byte (`50 MB`) and entry (`500`) caps; `read_blob_prefix` validates magic bytes without buffering large videos; `\x00` NUL bytes are stripped before PostgreSQL writes; `<reference_material>` is XML-escaped under `_DATA_ONLY_POLICY`.
- **DB Pool, Transaction & Cloud Run Safety:** `SessionFactory` lookups (`GetReferenceMaterial`) never run inside an open `UnitOfWork`; exam validation runs strictly before Cloud STT calls; Pub/Sub push handler `await`s extraction directly (no `BackgroundTasks`); `DELETE` commits DB deletion before GCS blob deletion.
- **Untouched Boundaries:** Zero new Python or npm dependencies; zero Terraform (`src/IAC/`) changes; `src/Agent/`, `/admin/knowledge-base` KB workflow, `src/Frontend/src/api/api.ts`, `@radix-ui` `pnpm.overrides`, `prompt_safety.MAX_REFERENCE_MATERIAL_LENGTH = 12000`, and legacy `questions.theme` fallback remain intact.

---

## 4. Final Verification Results

- **Backend Full Test Suite (`cd src/Backend && poetry run pytest -q`):** **`500 passed`** (`0` failures, `114.62s`), plus targeted re-run (`15 passed`, `10.99s`) after final lint extraction.
- **Backend Alembic Migration Head (`cd src/Backend && poetry run alembic heads`):** Single head `f1b8c3d4e5a6` (`test_no_default_admin_credentials.py` green).
- **Backend Lint & Strict Type-Check:** `ruff check` `All checks passed!` and strict `mypy` `0` errors across all touched Backend files.
- **Frontend Tests (`cd src/Frontend && pnpm test`):** **`12 passed`** (`0` failures), including 3-locale i18n parity, React 19 Radix ref safety, and Specific Knowledge authoring invariants.
- **Frontend Lint (`cd src/Frontend && pnpm lint`):** **`0` errors** (only 2 pre-existing `react-hooks/exhaustive-deps` warnings in untouched code).
- **Frontend Type-Check (`cd src/Frontend && pnpm exec tsc --noEmit`):** **`0` errors**.
- **Frontend Production Build (`cd src/Frontend && pnpm build`):** **`exit 0`**, all App Router routes (including `/[locale]/admin/reference-materials`) compiled cleanly.

---

## 5. Post-Implementation Local Bug Fixes, Code Review & Security Hardening

### Local Runtime Fixes
- **`8fb5597` — Register-upload field mismatch (`422`):** Aligned `registerReferenceMaterialUpload` in `src/Frontend/src/services/reference-materials.ts` to send `size_bytes` (matching `ReferenceMaterialRegisterUpload`) instead of `file_size`, and added a cross-boundary contract test in `tests/pedagogical-rubrics-i18n.test.cjs`.
- **`d580138` — Stuck `processing` locally & stale retry:** Added automatic in-process `asyncio.Task` async extraction when not running on Cloud Run (`K_SERVICE` absent) so local uploads complete without the Pub/Sub OIDC emulator, allowed retrying stale `processing` rows, and added `test_local_dev_async_processing_and_stale_processing_retry`.
- **`a415556` — Missing `specific_knowledge` i18n keys:** Added missing `specific_knowledge` labels to `preview.json` and `form.json` (`create`/`edit`/`preview`) across `en-US`, `pt-BR`, and `es-ES`, plus a 3-locale completeness guard.
- **`d0d2e22` — Sidebar truncation for localized labels:** Widened `.sidebar-open` to `320px` in `src/Frontend/src/components/sidebar/sidebar.css` and added `shrink-0` / `overflow-x-hidden` (`Sidebar.tsx`) and `min-w-0 truncate shrink-0` + `title` tooltip (`Menu.tsx`) with a regression test.

### Code Review & Security Hardening Pass (`537c745`)
Executed dual fresh-context reviews (`code-reviewer` + `security-auditor`) across `main..HEAD` and fixed all Critical/High/Required findings:
- **Backend Parsing, Limits & TOCTOU Hardening (`domain/reference_materials.py`, `reference_material_processor.py`):**
  - Switched `_check_magic_predicate` to fail-closed default and removed dead `_MAGIC_VALIDATORS`; replaced regex OOXML DOCTYPE check with encoding-agnostic `xml.parsers.expat` entity/DOCTYPE rejection (blocking UTF-16/UTF-32 payloads); added early-stop character budget (`MAX_STORED_EXTRACTED_TEXT_LENGTH + 10_000`) to `inspect_and_extract_pdf_text`.
  - Re-verified GCS blob size and magic bytes inside `process_material` prior to download (closing TOCTOU & retry bypass), best-effort deleted rejected blobs on `confirm_upload` failure, re-checked `status == REGISTERING` inside UoW #2, offloaded sync doc extraction / file reads via `asyncio.to_thread`, and enabled retrying sync-format files in `_extract_async_payload`.
  - Moved `K_SERVICE` check above explicit local override in `_should_process_locally()`, bounded local background tasks via `asyncio.Semaphore(2)`, sanitized failure `error_message`, raised `STALE_PROCESSING_RETRY_SECONDS` to `270s` (above 240s STT timeout), and moved `/tmp` WAV & GCS `temp_audio.wav` cleanup into `_transcribe_audio_or_video`'s `finally` block with unique `run_id` suffixes, finite `ffprobe` duration validation, and `ffmpeg` `-t`/`-fs`/timeout/WAV-size caps.
- **Backend API, Error Paths & AI OCR (`routers/reference_materials/{schemas,endpoints}.py`, `routers/processor/endpoints.py`, `adapters/google/generative_ai.py`):**
  - Added `Extra.forbid` write base schema, stripped control/invisible chars (`\x00`), rejected dangerous markup on title/description, and raised `ReferenceMaterialPatch.extracted_text` `max_length` to `MAX_STORED_EXTRACTED_TEXT_LENGTH` (`500_000`).
  - Bounded `page` (`1..10000`), typed `status` query param as `ReferenceMaterialStatus | None`, sanitized decoded filenames, added `Cache-Control: no-store` on `GET /view`, replaced raw `HTTPException` with `UnsupportedReferenceMaterialFormat`, rejected `REGISTERING` (`409`), forced `attachment` + `application/octet-stream` for non-`READY` materials, and rejected stray `reference_material_id` on non-`SPECIFIC_KNOWLEDGE` `generate_question` (`422`).
  - Added `inlineData` untrusted-data framing + control-char stripping on Gemini OCR output, skipped blank PDF batches cleanly, and translated blocked/safety or non-retryable 4xx Vertex errors into `ReferenceMaterialExtractionError` (preventing infinite Pub/Sub 500 retry loops).
- **Frontend Safety & UX Guards (`services/reference-materials.ts`, `ReferenceMaterials.tsx`, `QuestionsEditor.tsx`):**
  - Enforced `isSafeSignedUrl` (`https:` or localhost `http:`) on upload/view signed URLs plus `timeout: 300_000`, split 0-byte empty file error handling, aligned `STALE_PROCESSING_MS = 270_000`, added a polling circuit breaker (`errorUpdateCount >= 5`), prevented Upload Dialog dismissal while uploading, added error + retry state to the Detail Sheet, hid View Original for `registering`, gated `['reference-materials-picker']` on `isSpecificKnowledge &&`, removed dead `inlineDescription` state, and invalidated `['reference-materials']` on upload errors.

### Deferred Structural Follow-Ups (Tracked)
1. **UI decomposition:** Split `ReferenceMaterials.tsx` (~1,180 lines) into Table / TextModal / UploadModal / DetailSheet + shared upload hook, and extract `SpecificKnowledgeMaterialPicker` out of `QuestionsEditor.tsx` (~910 lines).
2. **Read-only summary query port:** Replace the short `UnitOfWork` summary lookup in `GET /api/v1/exams/{exam_id}` with a dedicated `SessionFactory` query port for strict CQRS-lite separation.
3. **Row-level atomic confirmation:** Use an atomic `UPDATE ... WHERE status = 'registering'` lock in `confirm_upload` if multi-instance concurrency requires DB-level serialization.
4. **Dead-code check:** Confirm whether `handleChangeQuestionTheme` in `src/Frontend/src/context/questions.tsx` can be removed now that the static theme dropdown is gone.

### Post-Hardening Verification
- **Backend Tests:** `53 passed` across domain unit, reference materials integration, Specific Knowledge grounding, Vertex REST/STT, and pedagogical rubric suites (`15 passed` in fast unit + integration re-run after formatting).
- **Backend Lint & Strict Type-Check:** `ruff check` `All checks passed!` and strict `mypy` `0` errors across all modified reference-materials/processor/test files (only pre-existing legacy issues remain on untouched lines in `generative_ai.py`).
- **Frontend Validation:** `pnpm test` (`15 passed`), `pnpm lint` (`0` errors), `pnpm exec tsc --noEmit` (`0` errors), `pnpm build` (`exit 0`).
