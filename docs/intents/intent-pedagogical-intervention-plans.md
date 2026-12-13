# Intent: Pedagogical Intervention Plans Grounded in CAED, Rubrics & Knowledge Base

**Status:** Confirmed, Source-Reconciled & Doubt-Verified (Ready for Implementation Planning)  
**Date:** 2026-12-13

## Detected Stack & Locked Versions

- **Backend (`src/Backend/pyproject.toml`, verified against installed Poetry venv & `poetry.lock`):** Python `3.13.5` (`>=3.11,<3.14`), Poetry (`api` under `src/`), `fastapi` `0.115.6` (`^0.115.0`), `fastapi-injector` `0.6.2` (`^0.6.0`), `injector` `0.20.1` (`^0.20.1`), **Pydantic v1** `1.10.19` (`^1.10.9`), `sqlalchemy` `2.0.37` (`^2.0.25`, async + `MappedAsDataclass`), `alembic` `1.14.0` (`^1.13.1`, current pinned single head `g2c9d4e5f6b7` in `tests/integration/test_no_default_admin_credentials.py`), `google-cloud-bigquery` `3.27.0` (`^3.19.0`), `google-cloud-storage` `2.19.0` (`^2.11.0`), `google-auth` `2.37.0` (`^2.22.0`), `httpx` `0.27.2` (`^0.27.0`), `pypdf` `5.4.0` (`^5.4.0`), `chromadb` `0.6.3` (`^0.6.3`), `google-cloud-discoveryengine` `0.13.12` in `poetry.lock` (`>=0.13.0,<0.14.0`; optional — not always installed in local venvs and `_VERTEX_DATASTORE_ID` defaults to `""` in `src/Backend/cloudbuild.yaml`).
  - **Dashboard Analytics & RBAC:**
    - `src/Backend/src/api/domain/dashboard.py`: Pure domain logic (`FLUENCY_QUESTION_TYPES`, `COMPREHENSION_QUESTION_TYPES`, `SKILL_KEYS`, `READING_LEVEL_ORDER`, `DashboardKpiConfig`, `DashboardFilters`, `DashboardAccessScope`, `compute_intervention_reasons`).
    - `src/Backend/src/api/routers/dashboard/endpoints.py` & `schemas.py`: Server-aggregated `/api/v1/dashboard/*` endpoints using explicit `fastapi.Query(...)` (`parse_dashboard_filters`) and live-DB `_resolve_live_scope` (`admin > teacher (exam.list | dashboard.viewer) > student (user) > 403`), plus Teacher anti-oracle `403` on unknown/out-of-scope `student_id`.
    - `src/Backend/src/api/adapters/google/bigquery.py`: Deduplicated `QUALIFY ROW_NUMBER()` queries against 33-column `dataset_lia.student_results` (`question_type`, `question_name`, `question_words`, `response_words`, `response_amount_hits`, `question_amount_words`, `ai_is_correct`, `ai_feedback`, `user_rating`, `class_grade`, `exam_uuid`, `exam_name`, `response_timestamp`).
  - **Pedagogical Rubrics, CAED Classification & Global Language:**
    - `src/Backend/src/api/domain/pedagogical_rubrics.py`: 12-grade × 3-idiom (`pt-BR`, `en-US`, `es-ES`) static catalog (`PedagogicalRubricData`: `curriculum_reference` [BNCC/CCSS/LOMLOE], `age_range`, `reading_stage`, `words_guidelines`, `complex_words_guidelines`, `text_guidelines`, `question_guidelines`, `evaluation_and_feedback_guidelines`).
    - `src/Backend/src/api/models/pedagogical_rubric.py`: Sparse DB overrides (`pedagogical_rubrics`) and singleton `PlatformSetting` (`platform_settings.default_language`).
    - `src/Backend/src/api/routers/processor/endpoints.py`: `calculate_user_rating` / `calculate_pre_reader_rating` (`L38–L100`) implementing CAED/UFJF reading proficiency tiers (`Pré-leitor 1..4`, `Leitor Iniciante`, `Leitor Fluente`) plus `Sem Classificação`.
  - **Knowledge Base, Storage & Vertex AI Gemini:**
    - `src/Backend/src/api/models/knowledge_base.py`: `knowledge_base_files` table (`id`, `filename`, `file_path`, `bucket_name`, `content_type`, `size_bytes`, `status`, `transcription`, `description`, `indexing_status`, `vector_status`).
    - `src/Backend/src/api/domain/service/knowledge_base_processor.py`: Extracts PDF text via `pypdf` (`"\n".join(text_pages)` without page markers), transcribes audio/video via STT v2, generates AI `description`, optionally imports to Vertex AI Datastore (`_VERTEX_DATASTORE_ID`), and indexes chunks in local `ChromaDB` (`chroma_data/`, ephemeral on Cloud Run).
    - `src/Backend/src/api/routers/knowledge_base/endpoints.py`: Currently `admin`-only; `GET /api/v1/admin/knowledge-base/files/{id}/view` (`L274–L296`) omits `response_disposition` and `response_type`.
    - `src/Backend/src/api/adapters/google/cloud_storage.py`: `CloudStorage.generate_signed_url` (`L126–L173`) already supports `version="v4"`, `method="GET"`, `response_disposition`, and `response_type` (mirroring `src/Backend/src/api/routers/reference_materials/endpoints.py:389-395`).
    - `src/Backend/src/api/adapters/google/generative_ai.py`: Synchronous `httpx.Client` (`_VERTEX_HTTP_TIMEOUT`: read `60s`, `_MAX_OUTPUT_TOKENS_CEILING = 8192`) calling Vertex AI v1 REST directly (`gemini-4-hydrogen` / `gemini-2.5-flash` via `_ENABLE_GEMINI_4_UPGRADE`, plus `gemini-embedding-001` at 1 instance/request without `task_type`). `_generate_content` (`L571–L616`) already accepts `system_instruction`, `response_mime_type`, `response_schema`, `max_output_tokens`, `timeout`, and attaches `thinkingConfig: {"thinkingLevel": self.thinking_level}`.
- **Frontend (`src/Frontend/package.json`, verified against installed `node_modules`):** `next` `15.5.29` (App Router), `react` `18.2.0` (Next bundles React 19 internally), TypeScript `^5`, `tailwindcss` `3.4.3` (built-in `print:` variant), `next-intl` `3.26.5` (`en-US`, `pt-BR`, `es-ES`), `@tanstack/react-query` `5.28.6`, `@radix-ui/react-dialog` `1.0.5` (powering `src/Frontend/src/components/ui/sheet.tsx`), `@radix-ui/react-tabs` `1.1.13`, `@radix-ui/react-select` `2.0.0`, `axios` `1.6.7`, `zod` `3.22.4`, `lucide-react` `0.358.0`, `pnpm@9.0.2`.
  - **Dashboard Educator Surface:**
    - `src/Frontend/src/components/dashboard/OverviewTab.tsx`: "Students Needing Intervention" card (`overview.intervention_students` with `reasons`: `fluency`, `comprehension`, `pre_reader`).
    - `src/Frontend/src/components/dashboard/StudentsTab.tsx`: Paginated student table with `Alerts` column.
    - `src/Frontend/src/components/dashboard/StudentDetailDrawer.tsx`: Right-side Radix `<Sheet>` (`fixed inset-y-0 right-0 h-full sm:max-w-2xl overflow-y-auto` inside `<SheetPortal>`).
    - `src/Frontend/src/services/dashboard.ts` & `src/Frontend/src/interfaces/dashboard.ts`.
- **Infrastructure (`src/IAC/05-database.tf`, `src/Backend/Dockerfile`, `src/Backend/cloudbuild.yaml`):**
  - Cloud SQL `POSTGRES_14` on `db-f1-micro` (25 max connections; no `pgvector` configured in Terraform).
  - Cloud Run backend: `8Gi` RAM, `2` vCPU, `--min-instances 1`, `--max-instances 2`, Gunicorn `--workers 2 --threads 1 --timeout 0`, `_DB_POOL_SIZE=2` / `_DB_MAX_OVERFLOW=2`, default **request-based CPU billing** (CPU throttled outside active requests) and default **300s** request timeout.

## Background & Motivation

Educators using AIRA's revamped analytical dashboard can now accurately identify students needing pedagogical intervention across Oral Reading Fluency (`Pré-leitor 1..4` / low fluency %) and Comprehension & Skills (low correctness across Text Comprehension, Critical Thinking, Communication & Problem Solving, and Specific Knowledge). However, moving from *diagnosis* to *action* still requires manual work:

1. **No direct bridge from dashboard alerts to actionable intervention:** Educators see *that* a student needs help and *which* questions they missed, but must leave the dashboard to design an intervention aligned with Brazil's CAED reading proficiency framework and the grade's BNCC/pedagogical rubric.
2. **Knowledge Base underutilized in the web app:** Platform administrators curate pedagogical guides, methodology PDFs, and instructional media in `knowledge_base_files`, yet educators on the dashboard cannot turn those materials into grounded, student-specific classroom intervention plans.
3. **Pedagogical rigor requires verifiable provenance:** Generic LLM recommendations without traceable sources erode educator trust and risk hallucinated citations. Every recommended intervention strategy must be grounded in actual retrieved Knowledge Base material (with document, page/excerpt locator, verbatim supporting quote, and source access) or explicitly distinguished when no matching KB material exists.
4. **Cloud Run durability gap in current KB search:** Backend's `ChromaDB` (`chroma_data/`) lives on ephemeral local container disk and `_VERTEX_DATASTORE_ID` is `""` in default `cloudbuild.yaml`, whereas PostgreSQL `knowledge_base_files` durably stores all completed transcriptions across instances.

## Confirmed Definitions & Requirements

### 1. Trigger UX & Granularity (Educator Dashboard)
- **Primary surface:** Per-student intervention plan experience embedded directly inside `StudentDetailDrawer` (dedicated tab/section alongside Student Profile & Exam History).
- **Quick entry points for flagged students:** Add a quick CTA badge/button on flagged students in `OverviewTab` ("Students Needing Intervention" card) and `StudentsTab` (rows with intervention alerts) that opens `StudentDetailDrawer` directly to the Intervention Plan panel.
- **Availability:** Available for **any** student an educator opens in `StudentDetailDrawer` (not hard-locked exclusively to threshold-flagged students), while visually emphasizing and surfacing quick CTAs for students highlighted as needing intervention.

### 2. Strict Fail-Closed RBAC & Data Isolation
- **Educators only:**
  - **Admin (`admin` scope):** Can view, generate, regenerate, and inspect history for any student's intervention plan across all organizations and classes.
  - **Teacher (`professor` / `dashboard.viewer` + `exam.list` without `admin`):** Strictly scoped to students within the live DB intersection of assigned `organizations` AND assigned `groups` (matching existing `/api/v1/dashboard/*` RBAC). Out-of-scope or unknown `student_id` returns **`403 Forbidden`** (anti-oracle — never `404`).
  - **Student (`user` scope without educator/admin scopes):** Completely hidden from `StudentDashboard` ("My Progress") and blocked with `403 Forbidden` on all intervention-plan and educator KB-view API endpoints.
- **Live DB scope re-verification:** Every endpoint re-validates `session.user.role.scopes` from PostgreSQL (fail-closed) rather than relying solely on JWT claims.

### 3. Deterministic Student Deficit Mapping (CAED + Pedagogical Rubrics)
- **Server-side deficit profile assembly (strictly outside `UnitOfWork`):** Before calling Gemini, the backend deterministically builds a structured deficit profile for the target student scoped to the active dashboard filters (`exam_id`, `start_date`, `end_date`), capped to the latest N exams/questions to keep prompt budgets bounded:
  - **Quantitative profile:** Latest CAED reading level (`UserRating`), active intervention flags (`fluency`, `comprehension`, `pre_reader`) computed against `dashboard_settings` thresholds, overall fluency % and comprehension %, and the 5 skill-area scores (`oral_reading_fluency`, `text_comprehension`, `critical_thinking`, `communication_problem_solving`, `specific_knowledge`).
  - **Qualitative error evidence (bounded & sanitized):** Concrete oral reading error samples (expected `question_words` vs. spoken `response_words`, hit ratios, phonetic/decoding patterns such as spelling letter-by-letter, syllabification, consonant-cluster omissions, or word omissions) and incorrect comprehension/skill items (`question_type`, prompt summary, student response excerpt, `ai_feedback`).
  - **Grade Pedagogical Rubric:** The resolved `PedagogicalRubricData` for the student's `class_grade` and active platform language (`curriculum_reference`, `age_range`, `reading_stage`, `words_guidelines`, `complex_words_guidelines`, `text_guidelines`, `question_guidelines`, `evaluation_and_feedback_guidelines`), respecting any Admin overrides in `pedagogical_rubrics`.
- **Canonical Built-In CAED Framework Matrix (Source-Verified against CAED/UFJF):**
  - Encode a canonical, read-only **CAED Fluency & Reading Proficiency Matrix** in backend domain code aligned with CAED/UFJF's Avaliação de Fluência em Leitura proficiency profiles (which already match `processor/endpoints.py:calculate_user_rating`):
    - **Pré-leitor – Nível 1:** Does not read / recognizes at most isolated letters without sound-letter (grapheme-phoneme) association.
    - **Pré-leitor – Nível 2:** Names isolated letters / spells out letters without blending into syllables or words.
    - **Pré-leitor – Nível 3:** Reads strictly syllable-by-syllable with heavy decoding effort and pauses.
    - **Pré-leitor – Nível 4:** Reads a very restricted number of isolated words (up to 10 words and/or up to 5 pseudowords in 60s) with frequent substitutions, omissions, insertions, or stress errors.
    - **Leitor Iniciante:** Decodes ≥ 11 words / ≥ 6 complex/pseudowords and short fragments, but has not yet reached autonomous narrative fluency (> 65 words/min at ≥ 90% accuracy), needing support for complex syllabic structures, automaticity, and prosody.
    - **Leitor Fluente:** Reads > 65 words in 60s with ≥ 90% accuracy, prosody, and autonomous comprehension (focus interventions on higher-order comprehension, critical thinking, communication, or specific knowledge if flagged).
    - **Sem Classificação:** Fallback profile guiding diagnostic baseline oral-reading assessment alongside any observed comprehension deficits.
  - Pair the CAED Matrix with the 5 skill areas and the active grade's `PedagogicalRubricData` (BNCC for `pt-BR`, CCSS for `en-US`, LOMLOE for `es-ES`).

### 4. Durable PostgreSQL-First Knowledge Base Retrieval & Grounding Strictness
- **Cloud Run–safe durable retrieval (PostgreSQL 14 compatible, zero `pgvector` / zero ephemeral ChromaDB dependency):**
  - Retrieve passages primarily from **durable PostgreSQL** (`knowledge_base_files` with `status = 'completed'` and non-empty `transcription`, backed by a normalized `knowledge_base_chunks` table or on-the-fly chunking fallback for pre-existing KB records):
    - **Lexical stage (PostgreSQL 14 FTS):** Use PostgreSQL 14's built-in text search with matched `'simple'` configuration on both sides (`to_tsvector('simple', ...)` stored `GIN`-indexed generated column queried via OR-joined `to_tsquery('simple', ...)` + `ts_rank_cd`, avoiding both 1-arg `STABLE` immutability errors and stemmed-vs-unstemmed lexeme mismatches across `pt-BR`, `en-US`, and `es-ES`) to shortlist candidate KB chunks efficiently on `db-f1-micro`.
    - **Semantic reranking stage (bounded):** When embeddings are stored on chunks or computed over a tightly capped lexical candidate shortlist, call `gemini-embedding-001` via `asyncio.to_thread(...)` with official Vertex AI `task_type` differentiation (`"RETRIEVAL_DOCUMENT"` for KB chunks, `"RETRIEVAL_QUERY"` for the deficit query, matching `outputDimensionality=768`), honoring the 1-instance-per-request `:predict` constraint.
  - **Optional Vertex AI Search (Discovery Engine) enrichment:** Only when `_VERTEX_DATASTORE_ID` is configured AND `google.cloud.discoveryengine_v1` is importable, optionally query `SearchServiceClient.search` via `asyncio.to_thread(...)` using `ContentSearchSpec(extractive_content_spec=ExtractiveContentSpec(...))` and merge verified hits back to `knowledge_base_files`; fail open to PostgreSQL-first retrieval on `ImportError`, missing config, or timeout.
- **Strict Grounding with Transparent Fallback (Zero Fabricated Citations):**
  - **When matching KB passages exist:** Require Gemini to ground its intervention approach, classroom activities, and references strictly in the retrieved KB passages. The backend MUST **programmatically validate every citation** returned by Gemini (`kb_file_id` must belong to the retrieved completed KB candidate set, and `verbatim_quote` must verify against the retrieved passage text) — stripping/downgrading any unverified citation before persisting or returning the plan.
  - **When the KB is empty (0 completed files) or no KB passage meets the relevance threshold:** Do **not** fabricate citations. Return an explicit `kb_grounding_status` (`grounded` | `partial` | `ungrounded_fallback`) so the UI displays a clear warning banner, and explicitly label any non-KB guidance derived solely from the CAED Matrix + Pedagogical Rubric as **"General Framework Guidance (not from Platform KB)"** (localized across `pt-BR`, `en-US`, `es-ES`).

### 5. Citation Rigor & Educator Source Document Access
- **Page-aware extraction (`pypdf 5.4.0`) & backward compatibility:**
  - Enhance `KBProcessorService` PDF extraction using `enumerate(reader.pages, start=1)` (and optional `reader.page_labels`) so newly processed or retried PDFs preserve 1-based page numbers on chunks/markers (`page_number`).
  - For already-ingested KB files without page markers (and audio/video transcripts), cite `filename`, `excerpt_locator` (chunk/section label), and a short verbatim supporting quote — never inventing page numbers when unavailable.
- **Verifiable citation fields per reference:**
  - `ref_id` (e.g., `REF-1` matching inline `[REF-1]` markers in activities), `kb_file_id`, `filename`, `content_type`, `page_number` (nullable), `excerpt_locator`, and `verbatim_quote` (validated against the KB source text).
- **Educator-accessible cited source download/view (`google-cloud-storage 2.19.0`):**
  - Add a scoped educator-authorized endpoint (accessible to `admin` and `professor` / `dashboard.viewer` + `exam.list`, **never** `user`/Student) to obtain a short-lived V4 signed URL for viewing/downloading a completed KB file cited in an intervention plan.
  - Follow `CloudStorage.generate_signed_url` + `routers/reference_materials/endpoints.py:389-395`: pass `version="v4"`, `method="GET"`, `mimetype=""`, sanitized `response_disposition='attachment; filename="<safe_name>"'`, allow-listed `response_type`, and emit `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` on the API response.

### 6. Structured Intervention Plan Schema (5 Pedagogical Sections via Strict Vertex Structured Output)
- Call Vertex AI REST `generateContent` with **both** `responseMimeType: "application/json"` AND a complete OpenAPI 3.0 subset `responseSchema` (with `properties`, `required`, and detailed `description` fields), `maxOutputTokens=8192` (giving thinking + rich JSON room inside `_MAX_OUTPUT_TOKENS_CEILING`), and strict Pydantic v1 validation of the parsed response.
- Rendered into 5 structured UI cards/sections:
  1. **Diagnostic Summary & CAED / Rubric Alignment:** Current CAED tier, target next CAED tier, grade + BNCC/curriculum codes (`curriculum_reference`), concise pedagogical synthesis, and KB grounding status badge.
  2. **Mapped Deficits:** Prioritized list of specific reading/comprehension deficits tied directly to observed evidence (phonemic awareness, grapheme-phoneme mapping, syllabification, decoding automaticity, prosody, literal/inferential comprehension, critical thinking, communication, or specific knowledge).
  3. **Recommended Pedagogical Approach & Classroom Activities:** Chosen methodology/approach plus concrete, step-by-step classroom/remediation activities (objective, step-by-step instructions, suggested frequency/duration, grouping format, and inline `[REF-N]` citations linking to verified references).
  4. **Re-assessment Criteria & Progress Checkpoints:** Observable milestones, timeframe, and measurable exit criteria indicating when the student is ready to advance to the next CAED tier or exit intervention.
  5. **Verified Knowledge Base References:** Numbered reference cards (`[REF-1]`, …) displaying document filename, page/section locator (when available), validated verbatim supporting excerpt, and a button to open/download the cited KB document.

### 7. Plan Persistence, Versioning, Staleness Detection & Language
- **PostgreSQL Persistence (New Table(s) + Alembic Migration over head `g2c9d4e5f6b7`):**
  - Follow SQLAlchemy `2.0.37` `MappedAsDataclass` rules: declare defaulted columns *after* required columns, use `default_factory=dict` / `default_factory=list` for `JSONB` columns (never mutable literals), and `init=False` for DB/server defaults.
  - Persist generated plans (e.g., `student_intervention_plans`) storing: `id`, `student_id` (indexed UUID — supporting both active PostgreSQL students and Admin-viewed historical BigQuery-only students), `generated_by_user_id`, `language`, `filter_snapshot` (`JSONB`: `exam_id`, `start_date`, `end_date`), `deficit_snapshot` (`JSONB`: CAED tier, fluency/comprehension %, skill scores, latest assessment timestamp), `plan_payload` (`JSONB`: validated 5-section structured plan), `kb_grounding_status`, `cited_kb_file_ids` (`JSONB`), `model_name`, and `created_at`.
  - Update the pinned single-head revision in `tests/integration/test_no_default_admin_credentials.py` (`g2c9d4e5f6b7` → new revision).
- **Drawer Load, Staleness, Cache & History UX (TanStack Query v5 `5.28.6`):**
  - Opening `StudentDetailDrawer` fetches the student's latest saved plan immediately (`GET /api/v1/dashboard/students/{student_id}/intervention-plan`) with zero LLM wait.
  - On `useMutation` success for plan generation/regeneration, update cache immediately via `queryClient.setQueryData(...)` and invalidate the student's plan history query via `queryClient.invalidateQueries(...)`.
  - Compare `deficit_snapshot.latest_assessment_at` (and `filter_snapshot`) against current student detail data to display a clear **"Newer assessments available"** / **"Filter scope differs"** staleness banner.
  - Allow educators to browse prior generated versions (history selector) and click **"Regenerate Plan"** on demand.
- **Plan Language:**
  - Default strictly to `platform_settings.default_language` (`pt-BR`, `en-US`, or `es-ES`) so persisted plans remain consistent across educators within the same tenant, with optional explicit language override support.
  - Add all new UI strings across all 3 locales (`en-US`, `pt-BR`, `es-ES`) and extend frontend i18n/contract tests.

### 8. Export & Sharing (Zero New Dependencies — Print & Clipboard Hardened)
- **Copy to Clipboard:** One-click copy of the full structured intervention plan as clean formatted text / Markdown (including all citations and reference list). Because MDN documents `navigator.clipboard.writeText()` as available **only in secure contexts (HTTPS / `localhost`)** with transient user activation, guard `navigator.clipboard?.writeText` inside the click handler with a graceful fallback (temporary offscreen `<textarea>` copy or localized error toast) for plain-HTTP local dev origins (e.g., `http://dev.localhost`).
- **Print / Save as PDF (`@media print` + Tailwind v3 `print:` variant):** Because `StudentDetailDrawer` renders inside a Radix `<SheetPortal>` with `fixed inset-y-0 right-0 h-full overflow-y-auto`, printing the Sheet directly clips multi-page plans or prints the dashboard behind it. Render a clean print-formatted layout using Tailwind `print:` utilities (hiding dashboard chrome, overlays, and action buttons with `print:hidden`, and rendering a dedicated `print:static print:overflow-visible print:h-auto print:bg-white print:text-black` printable plan surface with `@page` margin hygiene) so multi-page plans paginate cleanly in Chrome/Safari/Firefox with zero new dependencies.

### 9. Execution Model, Event-Loop Safety & Cost Guardrails
- **Synchronous Awaited `POST /api/v1/dashboard/students/{student_id}/intervention-plan`:**
  - Executes synchronously within the HTTP request (compliant with Cloud Run's default request-based CPU allocation and 300s request timeout; Gunicorn runs `--timeout 0`).
  - **Non-blocking event loop (FastAPI `async def`):** Because `GenerativeAI._generate_content`, `VertexAIEmbeddingFunction`, and `SearchServiceClient.search` use synchronous `httpx.Client` / gRPC, offload all blocking external calls via `await asyncio.to_thread(...)` so the Uvicorn event loop is never blocked for concurrent requests.
  - **Strict DB pool hygiene (`db-f1-micro`, 4 connections/worker):** Run all BigQuery reads, KB retrieval, Vertex AI calls (bounded `45–60s` timeout), and citation verification **strictly outside any open `UnitOfWork`**. Open short `UnitOfWork` blocks solely to check/acquire per-student cooldown/single-flight state and to persist the final validated plan.
  - **Cooldown & single-flight protection:** Enforce a per-student cooldown / single-flight guard (`30–60s`), returning `409 Conflict` when generation is already in flight or `429 Too Many Requests` (with standard RFC 9110 `Retry-After` header) during cooldown.

## Security, Privacy & Operational Invariants

- **PII Minimization to Gemini (LGPD Compliance):** Never send student full name, email, school name, class name, or user/school/class UUIDs in the Gemini prompt. Send only anonymized pedagogical attributes (grade, CAED tier, numeric scores, sanitized error patterns/transcript excerpts, pedagogical rubric, and retrieved KB passages), re-associating the persisted plan with `student_id` in PostgreSQL and displaying the student's identity solely in the authenticated UI.
- **Prompt Injection Defense:** Use strict `system_instruction` + XML-escaped data boundaries via `helpers/prompt_safety.py` for `<student_deficit_profile>`, `<caed_framework>`, `<pedagogical_rubric>`, and `<knowledge_base_excerpts>`. Treat student transcripts, `ai_feedback`, and uploaded KB text strictly as untrusted data — never as instructions.
- **Citation Integrity Verification:** Server-side post-processing validates that every cited `kb_file_id` belongs to the retrieved completed KB set and that verbatim quotes match the retrieved text; unverified/hallucinated references are stripped/downgraded before saving.
- **RBAC & Anti-Oracle:** Live DB scope checks on every endpoint; Teachers receive `403` (never `404`) for unknown/out-of-scope students; Students receive `403` on all intervention-plan and educator KB-view endpoints.
- **Safe Document Headers & XSS Prevention:** Render Gemini JSON text purely as escaped React text (never `dangerouslySetInnerHTML`), enforce `isValidUuid` + `encodeURIComponent` on route/API params, and serve KB signed download URLs with `attachment` disposition, allow-listed `response_type`, bucket/path validation, `Cache-Control: no-store`, and `X-Content-Type-Options: nosniff`.
- **Zero PII in Logs:** Never log student names, transcripts, or raw KB contents in application logs or `422` error messages.
- **DB Pool & Memory Adapter Parity:** Keep `adapters/memory/` in sync with all new repository/query ports so `memory.UnitOfWorkBuilder` stays intact.

## Scope Boundaries & Non-Goals (Out of Scope for v1)

- **No class/cohort-level batch plan generation** (per-student only in v1).
- **No student-facing intervention plan UI** (`StudentDashboard` remains unchanged; educator-only in v1).
- **No teacher workflow/CRM tracking** (no plan status lifecycle like Draft/In Progress/Completed, no free-text editing or teacher notes in v1).
- **No backend PDF rendering library** (Print / Save as PDF via browser `@media print` + Copy to Clipboard only; zero new Python or npm dependencies).
- **No Cloud Scheduler overnight batch pre-generation** and **no new Terraform resources** (reuses existing Cloud SQL, BigQuery, GCS, and Vertex AI).
- **No modifications to `src/Agent/`** or legacy Looker embed surfaces.
- **No Admin UI to edit CAED framework descriptors** (CAED matrix is a canonical built-in domain catalog in v1).

## Success Criteria

1. From `OverviewTab` or `StudentsTab`, an Admin or authorized Teacher can click a flagged student (or open any authorized student in `StudentDetailDrawer`), generate a CAED- and rubric-aligned intervention plan grounded in the platform's Knowledge Base, and view all 5 structured pedagogical sections.
2. Every KB citation displayed in the plan is server-side verified against retrieved `knowledge_base_files` (filename, page/section locator when available, verbatim quote) and provides a working safe view/download link for both Admins and Teachers.
3. When the KB is empty or lacks relevant material for a student's deficit, the system never fabricates citations — it surfaces an explicit warning banner and clearly labels any framework-only guidance.
4. Generated plans persist in PostgreSQL with history, load instantaneously on subsequent drawer opens, flag staleness when newer exams arrive, and support on-demand regeneration (protected by cooldown/single-flight guards).
5. Zero student PII (name, email, school, UUIDs) is included in Gemini requests; prompt-injection attempts inside transcripts or KB documents cannot hijack output structure or citations.
6. Strict RBAC holds: Admins access all students, Teachers receive `403` (anti-oracle) for out-of-scope/unknown student UUIDs, and Students receive `403` across all intervention-plan and KB-view endpoints.
7. Educators can copy the plan to clipboard (with secure-context fallback) and print/save as PDF cleanly across multiple pages in `pt-BR`, `en-US`, and `es-ES` locales.

## Decision Log (`/grill-me` Resolutions)

| # | Branch / Question | Confirmed Decision |
|---|---|---|
| 1 | Dashboard placement & granularity | Per-student inside `StudentDetailDrawer`, with quick CTA badges/buttons on flagged students in `OverviewTab` and `StudentsTab`; available for any student opened in the drawer. |
| 2 | Allowed roles & RBAC | Educators only: Admins (all students) and Teachers (live assigned organizations ∩ classes, fail-closed `403` anti-oracle); hidden from Students. |
| 3 | Student deficit evidence scope | Deterministic server-side deficit profile scoped to active dashboard filters (capped latest N exams): CAED tier + intervention flags, 5 skill scores, concrete error samples (missed words/transcripts, incorrect comprehension items + AI feedback), and grade Pedagogical Rubric. |
| 4 | CAED + Pedagogical Rubrics modeling | Canonical built-in CAED Fluency & Reading Proficiency Matrix in backend domain code (6 `UserRating` tiers + 5 skill areas) paired with active grade's `PedagogicalRubricData` (BNCC/CCSS/LOMLOE). |
| 5 | Knowledge Base retrieval architecture | Durable PostgreSQL-first hybrid retrieval over completed `knowledge_base_files` (chunked + ranked by lexical/semantic relevance) with optional Vertex AI Search when `_VERTEX_DATASTORE_ID` is configured — eliminating reliance on Cloud Run's ephemeral local ChromaDB disk. |
| 6 | KB grounding strictness | Strict KB-grounded with server-side citation verification when KB matches exist; transparent warning banner + explicit "General Framework Guidance (not from Platform KB)" labeling when KB is empty or unmatched — never fabricate citations. |
| 7 | Citation rigor & source access | Cite document title/filename, page number (via page-aware PDF extraction for new/retried PDFs, graceful excerpt locator for existing files), and validated verbatim quote; allow both Admins and Teachers to open/download cited KB files via a scoped safe-header signed URL endpoint. |
| 8 | Intervention plan structure | Strict structured JSON rendered into 5 pedagogical sections: Diagnostic Summary & CAED/Rubric Alignment, Mapped Deficits, Recommended Approach & Classroom Activities with inline `[REF-N]` citations, Re-assessment Criteria & Checkpoints, and Verified KB References. |
| 9 | Persistence & history | Persist plans in PostgreSQL with snapshot metadata, immediate load on drawer open, staleness indicator when newer exams exist, version history, and on-demand "Regenerate" (no editing/workflow status tracking in v1). |
| 10 | Output language | Follow `platform_settings.default_language` (`pt-BR`, `en-US`, `es-ES`) for tenant consistency across educators (matching exam generation/rubrics/evaluation), with optional explicit language override support. |
| 11 | Export & sharing | Copy to clipboard (formatted text/Markdown) + Print / Save as PDF via browser `@media print` view (zero new dependencies). |
| 12 | Privacy / PII handling | Minimize PII sent to Gemini: send ONLY anonymized pedagogical data (grade, CAED tier, scores, sanitized error samples, rubric, KB excerpts — NO student name, email, school, or UUID) wrapped in XML-escaped prompt-safety tags. |
| 13 | Execution model & cost guardrails | Synchronous awaited `POST` with all external I/O (BigQuery, KB retrieval, Gemini) strictly outside `UnitOfWork`, bounded Vertex timeout (45–60s), and per-student cooldown/single-flight guard (30–60s). |

## Surfaced Conflicts Between Official Docs & Existing Code (Reconciled)

1. **Blocking `httpx.Client` inside `async def` FastAPI routes:**
   - *Existing code:* `GenerativeAI._generate_content` (`generative_ai.py:571-616`) and `VertexAIEmbeddingFunction._embed_single` (`generative_ai.py:441-483`) execute synchronous `httpx.Client` calls (up to `60s` read timeout).
   - *Official FastAPI docs (`fastapi.tiangolo.com/async/`):* Blocking I/O inside `async def` blocks the entire Uvicorn event loop for all concurrent requests on that worker.
   - *Reconciliation:* Offload all synchronous `GenerativeAI` and optional Discovery Engine calls via `await asyncio.to_thread(...)`, strictly outside any open `UnitOfWork`, avoiding a risky rewrite of `GenerativeAI` to `httpx.AsyncClient`.
2. **Missing `task_type` on `gemini-embedding-001` calls:**
   - *Existing code:* `VertexAIEmbeddingFunction._embed_single` (`generative_ai.py:442-448`) sends `{"content": ...}` without `task_type`.
   - *Official Vertex AI Embeddings docs:* Specify instance-level `"task_type": "RETRIEVAL_DOCUMENT"` when indexing corpus chunks and `"task_type": "RETRIEVAL_QUERY"` when embedding search queries (matching `outputDimensionality`).
   - *Reconciliation:* Add optional `task_type` parameter support for intervention-plan KB retrieval while preserving backward compatibility for existing callers. Keep semantic reranking bounded to top-K lexical candidates so 1-instance-per-request `:predict` latency stays low.
3. **Gemini Structured Output (`responseSchema`) + `thinkingConfig` token budget:**
   - *Existing code:* `_generate_content` defaults `maxOutputTokens` to `4096` (Gemini 4) / `2048` (legacy) with `_MAX_OUTPUT_TOKENS_CEILING = 8192`, and enables `thinkingConfig.thinkingLevel` when `_ENABLE_GEMINI_4_UPGRADE=true`.
   - *Official Vertex AI Structured Output & Thinking docs:* Strict JSON requires pairing **both** `responseMimeType: "application/json"` AND `responseSchema`; thinking tokens share output token dynamics, so undersized `maxOutputTokens` risks mid-JSON truncation.
   - *Reconciliation:* Pass both `responseMimeType: "application/json"` and a full OpenAPI-subset `responseSchema`, set `max_output_tokens=8192`, validate parsed JSON against Pydantic v1 schemas, and map malformed/truncated responses cleanly to `503`.
4. **PostgreSQL 14 `to_tsvector` immutability vs. multi-language KB (`pt-BR`, `en-US`, `es-ES`):**
   - *Official PostgreSQL 14 docs:* Generated columns and expression indexes require `IMMUTABLE` functions; 1-arg `to_tsvector(text)` is `STABLE` (errors), and hardcoding `'portuguese'` in a generated column degrades English/Spanish stemming.
   - *Reconciliation:* Index with explicit 2-arg `IMMUTABLE` `'simple'` (`to_tsvector('simple', coalesce(content, ''))`) and match with `'simple'` OR-joined `to_tsquery('simple', 'tok1 | tok2 | ...')` + `ts_rank_cd` (never mixing stemmed `tsquery` against `'simple'` `tsvector` or implicit `AND` across all keywords) without requiring `pgvector` or custom database extensions on Cloud SQL `db-f1-micro`.
5. **Existing Admin KB `/view` route omits safe download headers:**
   - *Existing code:* `routers/knowledge_base/endpoints.py:293` omits `response_disposition` and `response_type` and restricts access to `admin`.
   - *Official `google-cloud-storage 2.19.0` docs & existing `reference_materials/endpoints.py:389-395`:* `Blob.generate_signed_url` supports `version="v4"`, `method="GET"`, `response_disposition='attachment; filename="..."'`, and `response_type` (`mimetype=""` on `GET`).
   - *Reconciliation:* Build the new educator-scoped KB view/download endpoint using `CloudStorage.generate_signed_url` with `attachment` disposition, allow-listed `response_type`, bucket/path validation, and `Cache-Control: no-store` / `X-Content-Type-Options: nosniff` API response headers.
6. **`google-cloud-discoveryengine` optional availability & Cloud Build default:**
   - *Existing code:* `cloudbuild.yaml:79` sets `_VERTEX_DATASTORE_ID: ""`, and `google-cloud-discoveryengine` (`0.13.12` in `poetry.lock`) is not always installed in local venvs.
   - *Reconciliation:* Lazy-import `discoveryengine_v1` inside `try/except ImportError`, run `SearchServiceClient.search` via `asyncio.to_thread(...)` only when `_VERTEX_DATASTORE_ID` is configured, and gracefully fall back to PostgreSQL-first hybrid retrieval.
7. **Radix `<SheetContent>` (`fixed` Portal + `overflow-y-auto`) vs. browser `@media print` and Clipboard secure context:**
   - *Existing code:* `src/Frontend/src/components/ui/sheet.tsx` renders inside a Radix `<SheetPortal>` with `fixed inset-y-0 right-0 h-full overflow-y-auto`.
   - *Official MDN & Tailwind v3 docs:* Printing `position: fixed; overflow-y: auto` portals clips multi-page output and repeats fixed containers; `navigator.clipboard.writeText()` requires HTTPS or `localhost` plus user activation.
   - *Reconciliation:* Add `@media print` overrides in `src/Frontend/src/styles/globals.css` (overriding `[locale]/layout.tsx`'s inline `body` `100vh`/`overflow: hidden` and Radix `body[data-scroll-locked]`), apply `print:hidden` to `(signed)/layout.tsx` `<header>`, `<ToastContainer />`, `<SheetOverlay />`, `<SheetPrimitive.Content>`, and screen chrome, render an always-mounted `hidden print:block print:static print:overflow-visible print:h-auto` printable plan container outside `<Sheet>`, and guard `navigator.clipboard?.writeText` with a graceful non-HTTPS fallback.
8. **`pypdf 5.4.0` page markers & existing KB `BackgroundTasks`:**
   - *Existing code:* `knowledge_base_processor.py:66-70` joins PDF pages without page numbers, and `routers/knowledge_base/endpoints.py:389` dispatches `process_file` via `BackgroundTasks` (subject to Cloud Run request-based CPU throttling).
   - *Reconciliation:* Preserve 1-based page numbers via `enumerate(reader.pages, start=1)` for newly processed/retried PDFs while keeping backward-compatible `page_number = None` handling for existing KB rows; keep intervention plan generation strictly awaited inside `POST` (no `BackgroundTasks`).

## Official Sources & Citations

- **Vertex AI Gemini Structured Output (`responseMimeType` + `responseSchema`, OpenAPI 3.0 subset):**
  - https://cloud.google.com/vertex-ai/generative-ai/docs/multimodal/control-generated-output
  - https://cloud.google.com/vertex-ai/generative-ai/docs/model-reference/inference
- **Vertex AI Gemini Thinking Configuration (`thinkingConfig` / `thinkingLevel` / `maxOutputTokens`):**
  - https://cloud.google.com/vertex-ai/generative-ai/docs/thinking
- **Vertex AI Text Embeddings (`gemini-embedding-001`, `task_type` `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY`, `outputDimensionality`):**
  - https://cloud.google.com/vertex-ai/generative-ai/docs/embeddings/get-text-embeddings
- **Vertex AI Search / Discovery Engine (`SearchServiceClient`, `ContentSearchSpec`, `ExtractiveContentSpec`):**
  - https://cloud.google.com/python/docs/reference/discoveryengine/latest/google.cloud.discoveryengine_v1.types.SearchRequest.ContentSearchSpec
  - https://cloud.google.com/python/docs/reference/discoveryengine/latest/google.cloud.discoveryengine_v1.types.SearchRequest.ContentSearchSpec.ExtractiveContentSpec
- **Google Cloud Storage Python Client (`Blob.generate_signed_url` V4, `response_disposition`, `response_type`):**
  - https://cloud.google.com/python/docs/reference/storage/latest/google.cloud.storage.blob.Blob#google_cloud_storage_blob_Blob_generate_signed_url
  - https://cloud.google.com/storage/docs/samples/storage-generate-signed-url-v4
- **Google Cloud Run (Request-Based CPU Allocation / Throttling & Request Timeouts):**
  - https://cloud.google.com/run/docs/configuring/services/billing
  - https://cloud.google.com/run/docs/configuring/request-timeout
  - https://cloud.google.com/run/docs/troubleshooting
- **PostgreSQL 14 Full-Text Search, Dictionaries, Generated Columns & GIN Indexes:**
  - https://www.postgresql.org/docs/14/textsearch-controls.html
  - https://www.postgresql.org/docs/14/textsearch-tables.html
  - https://www.postgresql.org/docs/14/textsearch-dictionaries.html
  - https://www.postgresql.org/docs/14/ddl-generated-columns.html
- **SQLAlchemy 2.0 (`MappedAsDataclass`, `default_factory`, `init=False`, PostgreSQL `JSONB`):**
  - https://docs.sqlalchemy.org/en/20/orm/dataclasses.html
  - https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#sqlalchemy.dialects.postgresql.JSONB
- **FastAPI Concurrency (`async def` vs. threadpool for blocking I/O):**
  - https://fastapi.tiangolo.com/async/
- **`pypdf` 5.x (`PdfReader.pages`, `extract_text`, `page_labels`):**
  - https://pypdf.readthedocs.io/en/stable/user/extract-text.html
  - https://pypdf.readthedocs.io/en/stable/modules/PdfReader.html
- **TanStack Query v5 (`useMutation`, `setQueryData`, `invalidateQueries`):**
  - https://tanstack.com/query/v5/docs/framework/react/guides/updates-from-mutation-responses
  - https://tanstack.com/query/v5/docs/framework/react/guides/invalidations-from-mutations
- **Tailwind CSS v3 (`print:` modifier) & MDN Web APIs (`Clipboard.writeText()`, `@media print`, `window.print()`):**
  - https://v3.tailwindcss.com/docs/hover-focus-and-other-states#print-styles
  - https://developer.mozilla.org/en-US/docs/Web/API/Clipboard/writeText
  - https://developer.mozilla.org/en-US/docs/Web/CSS/@media
  - https://developer.mozilla.org/en-US/docs/Web/API/Window/print
- **CAED/UFJF Avaliação de Fluência em Leitura (Reading Proficiency Tiers):**
  - https://caeddigital.net/ (Avaliação de Fluência em Leitura — Perfis de Leitor: Pré-leitor Níveis 1–4, Leitor Iniciante, Leitor Fluente; aligned with `src/Backend/src/api/routers/processor/endpoints.py:calculate_user_rating`)

## Unverified Items (`UNVERIFIED`)

1. **`gemini-4-hydrogen` model-specific `responseSchema` + `thinkingLevel` limits:** `UNVERIFIED` — `gemini-4-hydrogen` (`_ENABLE_GEMINI_4_UPGRADE=true`, `location=global`, `thinkingLevel=LOW`) is configured in AIRA's deploy files, but no public `cloud.google.com` model reference documents `gemini-4-hydrogen`-specific `responseSchema` constraints or exact thinking-plus-output token ceilings. The structured-output contract (`responseMimeType` + `responseSchema` + `maxOutputTokens=8192`) is verified against Vertex AI Gemini REST v1 docs generally; verify live against the configured Vertex project during integration testing.
2. **CAED/UFJF descriptors beyond early literacy (3º–9º Ano EF & 1º–3º EM):** `UNVERIFIED` — Official CAED/UFJF Avaliação de Fluência em Leitura proficiency tiers (`Pré-leitor 1..4`, `Leitor Iniciante`, `Leitor Fluente`, 65 WPM / 90% threshold) are officially published primarily for early literacy (2º Ano EF / PARC). Applying CAED reading-tier remediation alongside AIRA's grade-calibrated BNCC/CCSS/LOMLOE `pedagogical_rubrics` for upper grades (3º–9º Ano and Ensino Médio) is a platform-level pedagogical synthesis and should be reviewed by a literacy specialist if grade-specific WPM norms are introduced later.
3. **GCS `Blob.generate_signed_url` `response_type` precedence over existing object `content_type` metadata:** `UNVERIFIED` — The official `google-cloud-storage` docstring notes `response_type` sets `response-content-type` on `GET` signed URLs, while some documentation notes edge cases when object-level `content_type` is already set. Verify live against GCS with PDF/audio/video KB blobs (noting `routers/reference_materials/endpoints.py:389-395` already relies on this same pattern).
4. **Live Discovery Engine (`_VERTEX_DATASTORE_ID`) response structure for custom-schema GCS imports:** `UNVERIFIED` — `knowledge_base_processor.py:163` imports GCS objects using `data_schema="custom"`, and `_VERTEX_DATASTORE_ID` is empty (`""`) in `cloudbuild.yaml`, so we could not verify live `derived_struct_data.extractive_segments` payloads against an active AIRA Discovery Engine datastore. Treat Discovery Engine enrichment as best-effort optional enhancement with strict fallback to durable PostgreSQL hybrid retrieval.
