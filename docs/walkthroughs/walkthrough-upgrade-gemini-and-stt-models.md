# Upgrade Platform Gemini Models (`gemini-4-hydrogen` / `global`) & Speech-to-Text (`chirp_3` / `us`) — Implementation Walkthrough

This walkthrough documents the incremental, Test-Driven Development (TDD) implementation of [`docs/specs/spec-upgrade-gemini-and-stt-models.md`](../specs/spec-upgrade-gemini-and-stt-models.md) (sourced from [`docs/intents/intent-upgrade-gemini-and-stt-models.md`](../intents/intent-upgrade-gemini-and-stt-models.md)) on branch `upgrade-gemini-models`.

---

## 1. Architecture Summary & Feature-Flag Rollout Contract

All upgraded behaviors are gated behind a safe-by-default feature flag (`_ENABLE_GEMINI_4_UPGRADE` in Backend, `ENABLE_GEMINI_4_UPGRADE` in Agent) that defaults to **`false`** in code (preserving characterization/rollback defaults) and is enabled (**`true`**) in deployment templates (`cloudbuild.yaml`, `env.example`, `docker-compose.yaml`, `src/Agent/deploy/deploy.py.example`):

| Surface | Flag OFF (`false`, safe code default) | Flag ON (`true`, enabled in deploy configs) |
|---|---|---|
| **Backend Gemini (`generative_ai.py`)** | `gemini-2.5-flash` on `us-central1` via Vertex AI v1 REST (`httpx` + `google-auth`), legacy `temperature`, `maxOutputTokens=512`, no `thinkingConfig` | `gemini-4-hydrogen` on `global` (`https://aiplatform.googleapis.com/v1/...`), `thinkingConfig.thinkingLevel="LOW"`, `maxOutputTokens=2048` on `evaluate_test`/`get_exam_feedback`, `temperature` omitted |
| **Backend Embeddings (`VertexAIEmbeddingFunction`)** | `text-embedding-004` on regional `us-central1` via Vertex AI v1 REST `:predict` (1 instance/request) | `gemini-embedding-001` on regional `us-central1` via Vertex AI v1 REST `:predict` (**1 instance/request**, `autoTruncate=true`, `outputDimensionality=768`) |
| **Backend SDK Dependency** | `google-cloud-aiplatform` (`vertexai`) completely removed — Backend stays on Pydantic v1 (`^1.10.9`) for both flag states | Same (zero `vertexai` imports anywhere in `src/Backend`) |
| **Backend STT Chirp (`SpeechToTextV2Chirp`)** | `chirp` on `us-central1` (`us-central1-speech.googleapis.com`) | `chirp_3` on `us` multi-region (`us-speech.googleapis.com`, `locations/us`), cache keyed by `(project_id, region, language, model_type)`, multi-segment loop fixed with hoisted tail-gap rerun |
| **Backend STT Standard (`SpeechToTextV2`) & Legacy `v1`** | Unchanged (`latest_long`/`latest_short` on `global`; legacy `v1` phrase sets untouched) | Unchanged |
| **Agent (`src/Agent/agent.py`)** | `gemini-3.5-flash`, `temperature=0.1`, `planner=None`, `max_output_tokens=8192` | `gemini-4-hydrogen` via scoped `Gemini(client_kwargs={"vertexai": True, "project": ..., "location": "global", ...})` + `BuiltInPlanner(ThinkingLevel.MEDIUM)`, `temperature` omitted, `max_output_tokens=8192` (plus local `GCP_CREDENTIALS_PATH` support & `GOOGLE_GENAI_USE_VERTEXAI=false` opt-out) |

Setting `_ENABLE_GEMINI_4_UPGRADE=false` (Backend) or `ENABLE_GEMINI_4_UPGRADE=false` (Agent) rolls model/endpoint/thinking defaults back immediately via configuration without rebuilding images.

---

## 2. Incremental TDD Slices (`upgrade-gemini-models`)

Each slice followed **RED -> GREEN -> VERIFY -> COMMIT** with isolated atomic commits:

### Slice 1 — Characterization Tests Pinning Current Behavior (`b15538d`)
- **Files:** `src/Backend/tests/integration/test_vertex_rest_and_stt_upgrade.py`, `src/Agent/tests/test_agent_model_config.py`
- **Changes:**
  - Pinned pre-upgrade Backend `GoogleModule`/`InternetlessModule` `provide_generative_ai` defaults (`gemini-2.5-flash`, `us-central1`), `get_speech_to_text("v2chirp")` defaults (`chirp`, `us-central1`), and DB-free HTTP contracts for `/api/v1/processor/generate_words`, `/generate_multiple_choice`, `/generate_text`, and `/generate_question`.
  - Pinned pre-upgrade Agent `root_agent` defaults (`gemini-3.5-flash`, `temperature=0.1`, `planner=None`, `max_output_tokens=8192`) with isolated environment cleanup.
- **Verification:** `3 passed` (Backend, `0` ruff / `0` mypy), `1 passed` (Agent).

### Slice 2 — Backend Vertex AI v1 REST Transport & `gemini-embedding-001` Behind Feature Flag (`bf937bc`)
- **Files:** `src/Backend/src/api/adapters/google/generative_ai.py`, `src/Backend/src/api/dependencies.py`, `src/Backend/tests/integration/test_vertex_rest_and_stt_upgrade.py`, `src/Backend/tests/integration/test_prompt_injection_evaluate_test.py`
- **TDD Cycle:**
  - **Red:** Added 8 tests covering `_build_vertex_endpoint_url` (`global`, `GLOBAL`, `us`/`eu` multi-region, `us-central1`, injection validation), `_extract_candidate_text` (`thought: true` stripping, non-`STOP` logging, `ValueError` on empty/blocked candidates), `_VertexAuthProvider` (lazy credential resolution, mandatory `cloud-platform` scope, locked `before_request`, `close()`), flag-ON `gemini-4-hydrogen` REST payloads (`thinkingLevel=LOW`, `maxOutputTokens=2048`, no `temperature`), flag-OFF legacy REST payloads, `generate_words` HTTP `429` retry + 60s `httpx.Timeout`, `VertexAIEmbeddingFunction` 1-instance-per-request `:predict`, and DI flag wiring. Confirmed `8 failed, 3 passed`.
  - **Green:** Replaced `vertexai.generative_models` and `vertexai.language_models` with direct Vertex AI v1 REST over `httpx` + `google-auth`, typed `VertexAIEmbeddingFunction` against `chromadb.EmbeddingFunction[Embeddable]` (`from chromadb.api.types import Embeddable`), wired `_ENABLE_GEMINI_4_UPGRADE` + overrides in `dependencies.py`, and migrated `test_prompt_injection_evaluate_test.py` off `vertexai.generative_models.Content` onto REST payload dicts while keeping all security invariants intact. Confirmed `11 passed`, `16 passed`, and `25 passed` (non-DB security suite); `generative_ai.py` mypy baseline dropped from `14` to `6`.

### Slice 3 — Backend `SpeechToTextV2Chirp` Upgrade (`chirp_3` / `us`) & Multi-Segment Fix Behind Feature Flag (`a57add1`)
- **Files:** `src/Backend/src/api/adapters/google/speech_to_text_v2.py`, `src/Backend/src/api/dependencies.py`, `src/Backend/src/api/routers/processor/endpoints.py`, `src/Backend/tests/integration/test_vertex_rest_and_stt_upgrade.py`, `src/Backend/tests/integration/test_gcp_credentials_selection.py`
- **TDD Cycle:**
  - **Red:** Added prove-it tests reproducing multi-segment `SpeechToTextV2Chirp.process` truncation/tail-rerun duplication, empty `results=[]` handling, flag-ON `chirp_3`/`us` defaults, and `global` override omitting `client_options` on both `SpeechAsyncClient` and `SpeechClient`. Confirmed `3 failed, 1 passed`.
  - **Green:** Upgraded `SpeechToTextV2Chirp` defaults to `region="us"` / `model_type="chirp_3"`, keyed `_RECOGNIZER_CACHE` by `(project_id, region, language, model_type)`, validated `region`, omitted `client_options` on both clients when `region == "global"`, iterated all `transcript_stt.results` segments while hoisting the tail-gap `_rerun_audio` check outside the loop guarded by `if transcript_stt.results:`, updated `dependencies.py` and `routers/processor/endpoints.py` behind `_ENABLE_GEMINI_4_UPGRADE`, and left `SpeechToTextV2` (`latest_long`/`latest_short` on `global`) untouched. Confirmed `30 passed` and `speech_to_text_v2.py` mypy baseline dropped from `3` to `2`.

### Slice 4 — Remove Deprecated `google-cloud-aiplatform` From `src/Backend` (`a160629`)
- **Files:** `src/Backend/pyproject.toml`, `src/Backend/poetry.lock`, `src/Backend/tests/integration/test_vertex_rest_and_stt_upgrade.py`
- **TDD Cycle:**
  - **Red:** Added `test_vertexai_sdk_removed_from_backend_environment` asserting `importlib.util.find_spec("vertexai") is None`; confirmed `1 failed`.
  - **Green:** Uninstalled `google-cloud-aiplatform` and its 3 exclusive transitive dependencies (`docstring-parser 0.17.0`, `google-cloud-resource-manager 1.14.0`, `shapely 2.1.2`) and updated `pyproject.toml`/`poetry.lock` via `poetry remove --lock google-cloud-aiplatform` (preserving `google-cloud-bigquery` and all unrelated locked versions). Confirmed `15 passed` and `poetry check --lock` clean.

### Slice 5 — Agent `gemini-4-hydrogen` on Vertex AI `global` + `BuiltInPlanner` Behind Feature Flag (`e199dda`)
- **Files:** `src/Agent/agent.py`, `src/Agent/deploy/deploy.py.example`, `src/Agent/tests/test_agent_model_config.py`
- **TDD Cycle:**
  - **Red:** Added 4 tests covering flag-ON `Gemini(client_kwargs={"vertexai": True, "project": ..., "location": "global"})`, `BuiltInPlanner(ThinkingLevel.MEDIUM)`, omitted `temperature`, whitespace/uppercase normalization & validation, local `GCP_CREDENTIALS_PATH` resolution + missing-file ADC fallback, and `GOOGLE_GENAI_USE_VERTEXAI=false` / no-project local-dev fallback. Confirmed `4 failed, 1 passed`.
  - **Green:** Implemented `_is_gemini_4_upgrade_enabled`, `_resolve_local_credentials_path`, `_build_agent_model`, `_build_agent_planner`, and `_build_generate_content_config` in `src/Agent/agent.py` (never mutating `GOOGLE_CLOUD_LOCATION` or mixing `api_key` with `project`/`location`), and updated `src/Agent/deploy/deploy.py.example` to enable `ENABLE_GEMINI_4_UPGRADE="true"`, `MODEL_VERSION="gemini-4-hydrogen"`, `VERTEX_LOCATION="global"`, `THINKING_LEVEL="MEDIUM"`, removing `GEMINI_API_KEY`. Confirmed `42 passed` across the entire Agent test suite.

### Slice 6 — Deployment Configs, Spec Sync, & `AGENTS.md` (`462bcb7`)
- **Files:** `src/Backend/cloudbuild.yaml`, `src/Backend/env.example`, `src/Backend/docker-compose.yaml`, `AGENTS.md`, `docs/intents/intent-upgrade-gemini-and-stt-models.md`, `docs/specs/spec-upgrade-gemini-and-stt-models.md`
- **Changes:**
  - Wired `_ENABLE_GEMINI_4_UPGRADE=true`, `_MODEL_VERSION=gemini-4-hydrogen`, `_GCP_LOCATION=global`, `_THINKING_LEVEL=LOW`, `_EMBEDDING_MODEL=gemini-embedding-001`, `_EMBEDDING_LOCATION=us-central1`, `_STT_CHIRP_MODEL=chirp_3`, and `_STT_CHIRP_LOCATION=us` across `cloudbuild.yaml`, `env.example`, and `docker-compose.yaml` (preserving `_GEMINI_API_KEY` in `env.example`/`docker-compose.yaml` for `fixture.py:358-360`).
  - Synced `AGENTS.md` and `spec-upgrade-gemini-and-stt-models.md` with the feature flag.
  - Validated `cloudbuild.yaml` and `docker-compose.yaml` YAML parsing (`YAML OK`).

---

## 3. Security Verification Checklist

- **Input validation & URL safety:** `_build_vertex_endpoint_url` strictly allow-lists `project_id`, `location`, and `model_name` via regex (`^[a-zA-Z0-9][a-zA-Z0-9._:-]*$`, `^[a-z0-9-]+$`, `^[A-Za-z0-9][A-Za-z0-9._-]*$`), preventing malformed host/path injection from misconfigured env vars. `SpeechToTextV2Chirp` and Agent `_build_agent_model` validate `region`/`VERTEX_LOCATION` identically.
- **Auth & least privilege:** Backend REST client requests explicit `https://www.googleapis.com/auth/cloud-platform` scope via ADC in `prd` and `_GCP_STORAGE_CREDENTIALS` outside `prd`, synchronized behind a `threading.Lock`; Agent routes production inference via Vertex AI IAM/ADC instead of static `GEMINI_API_KEY`.
- **Prompt-injection & XSS invariants preserved:** All 25 unit/adapter tests in `test_prompt_injection_evaluate_test.py` remain green (`_DATA_ONLY_POLICY`, `wrap_untrusted_xml`, `detect_prompt_injection`, `validate_evaluation_result`, `sanitize_feedback_text`, `_MAX_EVALUATE_ATTEMPTS = 2`); `thought: true` blocks are stripped from candidate output.
- **No secret/PII leakage in logs:** Error handlers and `finishReason` warnings never log `Authorization` headers, Bearer tokens, credentials, or raw student transcripts.
- **Untouched security boundaries:** `src/IAC/`, `src/Frontend/`, `ports/genai.py`, `ports/speech.py`, `SpeechToText` (`v1`), and `db_auth.authenticate_tool_context` in `src/Agent/tools/` were not weakened or altered.

---

## 4. Verification Results

- **Backend `poetry check --lock`:** Passed (`exit 0`).
- **Backend `ruff check` (`test_vertex_rest_and_stt_upgrade.py`, `test_gcp_credentials_selection.py`, `test_prompt_injection_evaluate_test.py`, `generative_ai.py`, `speech_to_text_v2.py`):** **All checks passed!** (`0` errors).
- **Backend `mypy --strict` on test files:** **Success: no issues found in 3 source files** (`0` errors).
- **Backend `mypy --strict` on modified legacy production files:** Zero new diagnostics (`generative_ai.py`: `6` pre-existing, down from `14`; `speech_to_text_v2.py`: `2` pre-existing, down from `3`; `dependencies.py`: `3` pre-existing; `routers/processor/endpoints.py`: `3` pre-existing).
- **Backend `pytest`:**
  - `tests/integration/test_vertex_rest_and_stt_upgrade.py`: **15 passed**
  - `tests/integration/test_gcp_credentials_selection.py`: **16 passed**
  - `tests/integration/test_prompt_injection_evaluate_test.py -k "not processor_handle and not exam_details"`: **25 passed** *(3 DB-backed tests require local PostgreSQL outside the sandbox; run `make test` with `db-test` on `:5433` to exercise them live)*.
- **Backend static scans:** Zero `import vertexai` / `from vertexai` in `src/` or `tests/`; zero `google-cloud-aiplatform` or hardcoded legacy `chirp` defaults in `src/`, `pyproject.toml`, `poetry.lock`, `cloudbuild.yaml`, `env.example`, or `docker-compose.yaml`.
- **Agent `PYTHONPATH=. poetry run pytest`:** **42 passed** (`0` failures).
- **Frontend `pnpm test`:** **4 passed** (`0` failures; untouched).

---

## 5. Post-Deploy Manual Checks (Unverified Offline)

1. Verify live GCP quotas and IAM permissions for `gemini-4-hydrogen` (`global`), `gemini-embedding-001` (`us-central1`), and `chirp_3` (`us`) — especially Agent Engine's service agent (`service-${project_number}@gcp-sa-aiplatform-re.iam.gserviceaccount.com`), where `src/IAC/02-sa_and_iam.tf:153-158` only grants `roles/secretmanager.secretAccessor`.
2. Smoke-test `evaluate_test` and `generate_multiple_choice` against live `gemini-4-hydrogen` `/v1/` `responseSchema` validation, and smoke-test live ADK multi-turn tool calls (`query_reading_proficiency`, `query_pedagogical_recommendations`) with `BuiltInPlanner(MEDIUM)`.
3. Mirror the new env vars into private/gitignored `src/Agent/deploy/deploy.py` and local `.env` files, and clear local `src/Backend/chroma_data/` before re-indexing `pedagogical_kb` with `gemini-embedding-001`.
