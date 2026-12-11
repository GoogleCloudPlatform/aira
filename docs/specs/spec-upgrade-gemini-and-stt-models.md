# Spec: Upgrade Platform Gemini Models to `gemini-4-hydrogen` (`global`) and Speech-to-Text Chirp to `chirp_3` (`us`)

**Status:** Implemented (Feature-Flagged via `_ENABLE_GEMINI_4_UPGRADE` / `ENABLE_GEMINI_4_UPGRADE`)  
**Date:** 2026-12-11  
**Source Intent:** [`docs/intents/intent-upgrade-gemini-and-stt-models.md`](../intents/intent-upgrade-gemini-and-stt-models.md)  
**Scope Check (Phase 0):** Coordinated single-initiative platform model upgrade inside the existing AIRA system (Backend Gemini REST + `gemini-embedding-001` REST + STT `chirp_3` + Agent Vertex AI `global` routing). All four surfaces share the same Vertex AI/STT upgrade contract, config-override rollback convention, and zero-IAC-change boundary; no separate capability-map decomposition is required.

---

## Assumptions Surfaced

1. **Global & US multi-region data processing is acceptable:** Routing Gemini to Vertex AI `locations/global` (`aiplatform.googleapis.com`), standard Cloud STT v2 to `locations/global` (`speech.googleapis.com`), and Chirp 3 to `locations/us` (`us-speech.googleapis.com`) does not guarantee single-region data residency. Operators who later require regional pinning can override `_GCP_LOCATION`, `_STT_CHIRP_LOCATION`, or `VERTEX_LOCATION` via environment/Cloud Build config without code edits.
2. **Backend stays on Pydantic v1 (`^1.10.9`):** Because `google-genai` `2.13.0` requires `pydantic >=2.12.5,<3.0.0`, `src/Backend` adopts direct Vertex AI v1 REST via already-locked `httpx` (`0.27.2`) + `google-auth` (`2.37.0`) rather than migrating Backend schemas to Pydantic v2.
3. **Cloud Run Backend IAM is already provisioned in Terraform; Agent Engine Vertex AI IAM must be verified on staging:** `src/IAC/01-Apis.tf:19` enables `aiplatform.googleapis.com` and `speech.googleapis.com`, and `src/IAC/02-sa_and_iam.tf:79` grants `roles/aiplatform.user` and `roles/speech.admin` to the Cloud Run Backend SA (`sa-${project_number}-back-engine`). However, `02-sa_and_iam.tf:114` is the GCS signing SA (not Agent Engine), and `02-sa_and_iam.tf:153-158` grants only `roles/secretmanager.secretAccessor` on `public_key` to the Agent Engine service agent (`service-${project_number}@gcp-sa-aiplatform-re.iam.gserviceaccount.com`). Removing `GEMINI_API_KEY` makes Agent Engine's Vertex AI inference permissions newly load-bearing (`UNVERIFIED` in live GCP; ask before adding a Terraform binding in `02-sa_and_iam.tf` if staging returns `403`).
4. **Local `chroma_data/` re-indexing is manual; Cloud Run `chroma_data/` is ephemeral:** Upgrading `VertexAIEmbeddingFunction` from `text-embedding-004` to `gemini-embedding-001` (`outputDimensionality=768`) changes the vector embedding space. Cloud Run's local `./chroma_data` resets per container lifecycle; local developers with an existing `pedagogical_kb` collection must clear `src/Backend/chroma_data/` and re-index.
5. **1-instance-per-request KB embedding latency is an accepted trade-off:** `gemini-embedding-001` online `:predict` enforces a hard maximum of 1 input text instance per HTTP request (vs. legacy `text-embedding-004`'s 20-doc batches), increasing KB indexing round-trips inside `fastapi.BackgroundTasks` (`routers/knowledge_base/endpoints.py:361`). This is mitigated by pooled HTTP keep-alive connections on `httpx.Client`; changing Cloud Run `--no-cpu-throttling` or re-architecting KB background workers is out of scope.
6. **Existing `test_prompt_injection_evaluate_test.py` SDK-specific assertions will be adapted to REST payload dicts while keeping 100% of security invariants intact:** Beyond `L25` (`Content` import) and `L100` (`GenerativeModel` stub), test bodies at `L234-237`, `L255-262`, `L475-477`, and `L536-537` inspect SDK shapes (`isinstance(system_instruction, list)`, `.to_dict()`, snake_case `response_mime_type`/`response_schema`, and `temperature == 0.0`). Those assertions will be updated to validate the REST payload (`systemInstruction.parts[0].text`, camelCase `responseMimeType`/`responseSchema`, `"temperature" not in generation_config`, and `thinkingConfig.thinkingLevel`) with zero reduction in prompt-injection, XML-isolation, retry-bound, or XSS coverage.

---

## 1. Objective

Upgrade AIRA's generative AI, text-embedding, and Speech-to-Text model usage across `src/Backend` and `src/Agent` to current-generation GCP endpoints while eliminating Backend's dependency on the deprecated/removed `vertexai.generative_models` / `vertexai.language_models` SDK namespaces:

- **Backend Generative AI (`src/Backend/src/api/adapters/google/generative_ai.py`, `dependencies.py`):** Move from `gemini-2.5-flash` on `us-central1` via `google-cloud-aiplatform` `1.91.0` to **`gemini-4-hydrogen`** on Vertex AI **`global`** via direct Vertex AI v1 REST (`httpx` + `google-auth`), with explicit `thinkingLevel="LOW"`, raised `maxOutputTokens=2048` on evaluation/feedback calls, deprecated `temperature` removed, defensive `thought: true` part filtering, and `ValueError` + `finishReason` logging on empty/blocked candidates.
- **Backend Embeddings (`VertexAIEmbeddingFunction` in `generative_ai.py`):** Move from `text-embedding-004` (retiring April 1, 2027, via `vertexai.language_models`, 20-doc batching) to **`gemini-embedding-001`** on regional **`us-central1`** via Vertex AI v1 REST `:predict` (**1 instance per request**, `outputDimensionality=768`, `autoTruncate=true`), and remove `google-cloud-aiplatform` from `src/Backend`.
- **Backend Speech-to-Text (`src/Backend/src/api/adapters/google/speech_to_text_v2.py`, `dependencies.py`, `routers/processor/endpoints.py`):** Upgrade `SpeechToTextV2Chirp` (used for `WORDS` and `COMPLEX_WORDS`) from legacy `chirp` (v1) on `us-central1` to **`chirp_3`** on the **`us` multi-region** (`us-speech.googleapis.com`), fix its `transcript_stt.results[0]` truncation bug safely (hoisting the tail-gap `_rerun_audio` check outside the segment loop), and keep `SpeechToTextV2` (`latest_long`/`latest_short`) on `global`.
- **Agent Generative AI (`src/Agent/agent.py`, `deploy/deploy.py.example`):** Upgrade from `gemini-3.5-flash` (with `temperature=0.1` and `GEMINI_API_KEY`) to **`gemini-4-hydrogen`** routed to Vertex AI **`global`** via ADK `Gemini(client_kwargs={"vertexai": True, "project": ..., "location": "global", ...})` (IAM/ADC in production, optional local service-account JSON via `GCP_CREDENTIALS_PATH`/`_GCP_STORAGE_CREDENTIALS`, keeping Agent Engine regional) + `BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MEDIUM))`, retaining an optional local-dev `GEMINI_API_KEY` fallback when `GOOGLE_GENAI_USE_VERTEXAI=false` or no GCP project is configured.

**Target Users:** Students completing oral reading and comprehension assessments, educators authoring exams and consuming AI feedback or Agent pedagogical recommendations, and operators deploying AIRA on Cloud Run and Vertex AI Agent Engine.

---

## 2. Tech Stack (Locked Versions in Scope)

- **Backend (`src/Backend/pyproject.toml`, `poetry.lock`, `mypy.ini`):** Python `>=3.11,<3.14`, Poetry `2.x` (`lock-version = "2.1"`), `fastapi` `0.115.6`, `pydantic` `1.10.19` (`^1.10.9`), `httpx` `0.27.2` (`^0.27.0`), `google-auth` `2.37.0` (`^2.22.0`), `google-cloud-speech` `2.29.0` (`^2.21.0`), `google-cloud-bigquery` `^3.19.0`, `chromadb` `0.6.3`, `pytest` `8.3.4`, `pytest-asyncio` `0.23.8` (`asyncio_mode = "strict"`), `ruff` `0.4.10`, `mypy` `1.13.0` (`strict = true`).
- **Removed Backend Dependency:** `google-cloud-aiplatform` `1.91.0` (`^1.75.0` at `pyproject.toml:55`) and its exclusive transitive dependencies (`docstring-parser`, `google-cloud-resource-manager`, `shapely`) via `poetry remove google-cloud-aiplatform`.
- **Agent (`src/Agent/pyproject.toml`, `poetry.lock`):** Python `>=3.11,<3.14`, Poetry `2.x`, `google-adk` `2.5.0`, `google-genai` `2.13.0`, `google-cloud-aiplatform` `1.162.0` (retained for Agent Engine deployment), `pydantic` `2.13.4`, `httpx` `0.28.1`, `pytest` `8.4.2`, `pytest-asyncio` `0.23.8`.
- **Deployment Configs (`src/Backend/cloudbuild.yaml`, `env.example`, `docker-compose.yaml`, `src/Agent/deploy/deploy.py.example`):** Cloud Build -> Cloud Run (`us-central1`) and ADK `to_agent_engine` (`us-central1`).

---

## 3. Where It Hooks In & Affected Project Structure

### System Hook-In Points

1. **Backend DI Container & Settings Wiring (`src/Backend/src/api/dependencies.py`):**
   - `SettingsModule.provide_settings` (`L44-67`) strips leading `_` and lowercases keys from `.env` + environment.
   - `GoogleModule.provide_generative_ai` (`L616-630`) and `InternetlessModule.provide_generative_ai` (`L769-783`) are the **sole production factories** constructing `google.GenerativeAI`. Both are updated to pass:
     - `model_version=settings.get("model_version") or "gemini-4-hydrogen"`
     - `location=settings.get("gcp_location") or "global"`
     - `thinking_level=settings.get("thinking_level") or "LOW"`
     - `embedding_model=settings.get("embedding_model") or "gemini-embedding-001"`
     - `embedding_location=settings.get("embedding_location") or "us-central1"`
     - Credential selection stays unchanged: `creds_path=""` (ADC) when `settings.get("env", "local") == "prd"`, else `settings.get("gcp_storage_credentials", "")`.
   - `get_speech_to_text` (`L934-965`) constructs `google.SpeechToTextV2Chirp` for `version == "v2chirp"`; updated to pass `region=settings.get("stt_chirp_location") or "us"` and `model_type=settings.get("stt_chirp_model") or "chirp_3"`. `"v2"` (`SpeechToTextV2`) and `"v1"` (`SpeechToText`) wiring stay unchanged.
2. **Backend Generative AI & Embeddings Adapter (`src/Backend/src/api/adapters/google/generative_ai.py`):**
   - Implements `ports.GenAI` (`src/Backend/src/api/ports/genai.py:11-103`) — **zero changes to `ports.GenAI` method signatures or return types**.
   - **Callers hooked via `fastapi_injector.Injected(ports.GenAI)` (all 7 routes are `async def`; none require interface changes):**
     - `POST /api/v1/processor/_handle` (`routers/processor/endpoints.py:402`) -> `gen_ai.evaluate_test(...)`
     - `POST /api/v1/processor/generate_words` (`endpoints.py:663`) -> `gen_ai.generate_words(...)`
     - `POST /api/v1/processor/generate_multiple_choice` (`endpoints.py:682`) -> `gen_ai.generate_multiple_choice(...)`
     - `GET /api/v1/processor/generate_text` (`endpoints.py:700`) -> `gen_ai.generate_text(...)`
     - `POST /api/v1/processor/generate_question` (`endpoints.py:717`) -> `gen_ai.generate_question(...)`
     - `GET /api/v1/exams/{exam_id}/users/{user_id}` (`routers/exams/endpoints.py:217`) -> `gen_ai.get_exam_feedback(questions)`
     - `DELETE /api/v1/admin/knowledge-base/files/{id}` (`routers/knowledge_base/endpoints.py:203-204,236`) -> `await gen_ai.delete_document(str(id))`
     - `KBProcessorService.process_file` (`domain/service/knowledge_base_processor.py:117,187`) -> `await self.gen_ai.generate_description(...)` and `await self.gen_ai.index_document(...)` (`process_file` is an `async def` coroutine awaited by `fastapi.BackgroundTasks` at `routers/knowledge_base/endpoints.py:361`, while `generate_description` and `index_document` internally offload blocking work via `asyncio.to_thread` at `generative_ai.py:975,1052`).
   - **Internal transport replacement inside `generative_ai.py`:**
     - Remove `import vertexai`, `from vertexai.generative_models import ...`, and `from vertexai.language_models import TextEmbeddingModel`.
     - Add `_VertexAuthProvider` (resolving `service_account.Credentials.from_service_account_file(creds_path, scopes=_CLOUD_PLATFORM_SCOPES)` or `google.auth.default(scopes=_CLOUD_PLATFORM_SCOPES)` **lazily on first `auth_headers()` call** under a `threading.Lock`, matching legacy `vertexai.init(credentials=None)` laziness so ADC-less unit tests do not fail on `__init__`).
     - Add `_build_vertex_endpoint_url(project_id, location, model_name, action)` validating non-empty safe `project_id`, normalized lowercase `location`, and safe `model_name`.
     - Add optional dependency-injection kwargs to `GenerativeAI.__init__` (`http_client: httpx.Client | None = None`, `auth_provider: _VertexAuthProvider | None = None`, `chroma_client: typing.Any | None = None`) and a `close() -> None` method closing only self-owned `httpx.Client` and `_VertexAuthProvider` (`self._auth_request.session`) instances (preventing `PytestUnraisableExceptionWarning` and `./chroma_data/` creation in tests).
     - Replace `GenerativeModel.generate_content(...)` with `_generate_content(system_instruction, user_parts, *, max_output_tokens=None, response_mime_type=None, response_schema=None) -> str`, posting to `{base_url}/v1/projects/{project_id}/locations/{location}/publishers/google/models/{model_version}:generateContent` with explicit `httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)`, verifying `isinstance(payload, dict)` before parsing `candidates[0].content.parts`, skipping any part where `part.get("thought") is True`, logging a warning when `finishReason` is non-`STOP` (without PII), and raising `ValueError` when no non-thought text parts are returned (matching legacy `response.text` semantics).
     - Update `VertexAIEmbeddingFunction` to inherit `chromadb.EmbeddingFunction[Embeddable]` (importing `from chromadb.api.types import Embeddable`, resolving the 4 pre-existing `mypy --strict` `[arg-type]` errors on `get_collection`/`create_collection`), accept explicit `(__init__(self, *, project_id: str, location: str, model_name: str = "gemini-embedding-001", auth_provider: _VertexAuthProvider, http_client: httpx.Client, output_dimensionality: int = 768))`, and make **1-instance-per-request** `:predict` calls with `{"instances": [{"content": text}], "parameters": {"autoTruncate": True, "outputDimensionality": 768}}`, bounded `429`/`503` retries, and returning `chromadb.Embeddings`.
3. **Backend Speech-to-Text v2 Chirp Adapter (`src/Backend/src/api/adapters/google/speech_to_text_v2.py` & `routers/processor/endpoints.py`):**
   - `SpeechToTextV2Chirp.__init__` (`L299-323`): accept `region: str = "us"` and `model_type: str = "chirp_3"`; strip/lowercase and validate `region` (`^[a-z0-9-]+$`). Explicitly annotate `self.options: client_options.ClientOptions | None`; when `self.region == "global"`, set `self.options = None` and **omit the `client_options` kwarg** on **both** `speech.SpeechAsyncClient` (`L315`) and `speech.SpeechClient` (`L335`); otherwise assign `client_options.ClientOptions(api_endpoint=f"{self.region}-speech.googleapis.com")` (removing the pre-existing unused `# type: ignore[no-untyped-call]` at `L312`).
   - `_RECOGNIZER_CACHE` key (`L296,327`) becomes `(self.project_id, self.region, language, self.model_type)` so cached recognizers never collide across model upgrades; `_get_recognizer` matches `recognizer.model == self.model_type` and creates with `model=self.model_type`.
   - `SpeechToTextV2Chirp.process` (`L394,425-475`):
     - Update stale parameter default at `L394` from `model_type: str = "chirp"` to `model_type: str = "chirp_3"` (noting `process()` continues using `self.recognizer_name`, which is bound to `self.model_type`).
     - Replace `if result := transcript_stt.results[0]:` (`L427`) with `for result in transcript_stt.results:` for word extraction **only**, and **hoist** the tail-gap `_rerun_audio` block (`L460-474`) **outside** the `for` loop guarded by `if transcript_stt.results and depth < 2 and (total_time - last_time).total_seconds() >= 5.0:` so multi-segment recordings never duplicate remaining audio on segment 1 and empty `results` returns `""` without triggering `_rerun_audio`.
     - In `_rerun_audio` (`L523`), pass `model_type=self.model_type` instead of hardcoded `"latest_short"`.
   - `routers/processor/endpoints.py:365-371`: set `model_type = settings.get("stt_chirp_model") or "chirp_3"` when `authoritative_question_type in {WORDS, COMPLEX_WORDS}`.
4. **Agent Model & Planner Configuration (`src/Agent/agent.py` & `deploy/deploy.py.example`):**
   - Extract pure helper builders `_build_agent_model()` and `_build_agent_planner()` in `src/Agent/agent.py` and wire them into `root_agent`:
     - `model`:
       - Read `model_name = (os.getenv("MODEL_VERSION") or "").strip() or "gemini-4-hydrogen"`.
       - Read `use_vertex_raw = (os.getenv("GOOGLE_GENAI_USE_VERTEXAI") or "").strip().lower()`; if explicitly `"false"` or `"0"`, return `model_name` string (local-dev `GEMINI_API_KEY` opt-out that still allows `GCP_PROJECT_ID` to stay set for BigQuery/Auth tools).
       - Otherwise, if a GCP project env var (`GCP_PROJECT_ID`, `GOOGLE_CLOUD_PROJECT`, or `_PROJECT_ID`) is non-empty: normalize `vertex_location = ((os.getenv("VERTEX_LOCATION") or "").strip() or "global").lower()` and validate against `^[a-z0-9-]+$`; build `client_kwargs: dict[str, Any] = {"vertexai": True, "project": project_id, "location": vertex_location}`; if `_resolve_local_credentials_path()` resolves an existing file on disk (checking `raw`, `agent_dir/raw`, `agent_dir/../Backend/raw`, `agent_dir/../../src/Backend/raw`, and `os.path.abspath(raw)`, returning `None` if absent — matching `bq_query.py:46-61` and `db_auth.py:130-148`), load `service_account.Credentials.from_service_account_file(creds_path, scopes=["https://www.googleapis.com/auth/cloud-platform"])` and set `client_kwargs["credentials"] = creds`; return `Gemini(model=model_name, client_kwargs=client_kwargs)`.
       - If no GCP project env var is set, return `model_name` string (local-dev `GEMINI_API_KEY` fallback, never mixing `project`/`location` with `api_key`).
     - `planner`: `BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level=resolved_level))` (`THINKING_LEVEL`, default `"MEDIUM"`).
     - `generate_content_config`: `types.GenerateContentConfig(max_output_tokens=8192)` (remove `temperature=0.1`).
   - `src/Agent/deploy/deploy.py.example`: remove `GEMINI_API_KEY` from production `env_content`, default `MODEL_VERSION = "gemini-4-hydrogen"`, add `VERTEX_LOCATION = "global"` and `THINKING_LEVEL = "MEDIUM"` to `env_content` (leave `req_content` untouched aside from any strictly required changes).
5. **Backend Deployment & Local Config (`cloudbuild.yaml`, `env.example`, `docker-compose.yaml`) + `AGENTS.md`:**
   - Add Cloud Build substitutions and `--set-env-vars` entries for `_MODEL_VERSION`, `_GCP_LOCATION`, `_THINKING_LEVEL`, `_EMBEDDING_MODEL`, `_EMBEDDING_LOCATION`, `_STT_CHIRP_MODEL`, `_STT_CHIRP_LOCATION`.
   - Update `src/Backend/env.example`, `src/Backend/docker-compose.yaml`, and `AGENTS.md` model-default notes. **Keep `_GEMINI_API_KEY`** in `env.example` and `docker-compose.yaml` because `src/Backend/fixture.py:358-360` checks `os.getenv("_GEMINI_API_KEY")` and raises `Exception("api key vazia")` if unset during `make fixture` / Docker Compose startup.

### Affected Files Map

```text
src/Backend/
├── pyproject.toml                                                # Modify (via poetry remove google-cloud-aiplatform)
├── poetry.lock                                                   # Modify (via poetry remove google-cloud-aiplatform)
├── cloudbuild.yaml                                               # Modify: update _MODEL_VERSION & add _GCP_LOCATION, _THINKING_LEVEL, _EMBEDDING_*, _STT_CHIRP_*
├── env.example                                                   # Modify: document new defaults & override vars (keep _GEMINI_API_KEY for fixture.py)
├── docker-compose.yaml                                           # Modify: pass through new _MODEL_VERSION/_GCP_LOCATION/_THINKING_LEVEL/_EMBEDDING_*/_STT_CHIRP_* vars (keep _GEMINI_API_KEY)
├── src/api/
│   ├── dependencies.py                                           # Modify: wire new Gemini/embedding/STT-Chirp settings in GoogleModule, InternetlessModule, get_speech_to_text
│   ├── adapters/google/
│   │   ├── generative_ai.py                                      # Modify: replace vertexai SDK with httpx+google-auth Vertex AI v1 REST (:generateContent & 1-instance :predict)
│   │   └── speech_to_text_v2.py                                  # Modify: upgrade SpeechToTextV2Chirp to chirp_3/us, key cache by model_type, fix multi-result loop + hoist tail-gap rerun
│   └── routers/processor/endpoints.py                            # Modify: pass configured stt_chirp_model instead of hardcoded "chirp"
└── tests/integration/
    ├── test_prompt_injection_evaluate_test.py                    # Modify: adapt SDK stubs & payload-shape assertions to REST dicts (preserve 100% of security invariants)
    ├── test_gcp_credentials_selection.py                         # Modify: update SpeechToTextV2Chirp assertions to chirp_3/us & verify provide_generative_ai defaults/overrides
    └── test_vertex_rest_and_stt_upgrade.py                       # Add: unit/integration tests for REST URL routing, auth scope/lazy lock, thinkingLevel, empty/thought handling, 1-instance predict, 429 retry, multi-result & empty chirp_3

src/Agent/
├── agent.py                                                      # Modify: default gemini-4-hydrogen, scoped Vertex global Gemini client (+ local creds & opt-out), BuiltInPlanner(MEDIUM), drop temperature
├── deploy/deploy.py.example                                      # Modify: remove GEMINI_API_KEY, add VERTEX_LOCATION=global & THINKING_LEVEL=MEDIUM, default gemini-4-hydrogen
└── tests/
    └── test_agent_model_config.py                                # Add: isolated tests for model defaults, Vertex global client_kwargs, local creds & opt-out fallback, BuiltInPlanner, no temperature

AGENTS.md                                                         # Modify: update Backend/Agent model-default bullet after code lands
docs/
├── intents/intent-upgrade-gemini-and-stt-models.md               # Reference intent (reconciled)
└── specs/spec-upgrade-gemini-and-stt-models.md                   # This specification
```

---

## 4. Configuration & Limits

### Environment Variables & Defaults

#### Backend (`_`-prefixed, stripped/lowercased by `SettingsModule`)

| Env Var | `settings` Key | Default | Allowed / Expected Values | Purpose |
|---|---|---|---|---|
| `_ENABLE_GEMINI_4_UPGRADE` | `enable_gemini_4_upgrade` | `false` in code (`true` in `cloudbuild.yaml`, `env.example`, `docker-compose.yaml`) | `true`/`1`/`yes` vs `false` | Master feature flag activating `gemini-4-hydrogen` (`global`, `thinkingLevel=LOW`, `maxOutputTokens=2048`), `gemini-embedding-001`, and `chirp_3` (`us`); setting `false` rolls back defaults without rebuild |
| `_MODEL_VERSION` | `model_version` | `gemini-4-hydrogen` (when flag enabled; else `gemini-2.5-flash`) | Safe Vertex AI model ID (`^[A-Za-z0-9._-]+$`) | Primary Backend LLM (`:generateContent`) |
| `_GCP_LOCATION` | `gcp_location` | `global` | Case-insensitive normalized lowercase: `global`, `us`, `eu`, or single GCP region (`^[a-z0-9-]+$`) | Vertex AI endpoint location for Gemini |
| `_THINKING_LEVEL` | `thinking_level` | `LOW` | `LOW`, `MEDIUM`, `HIGH`, `XHIGH` *(reject `MINIMAL`)* | `generationConfig.thinkingConfig.thinkingLevel` |
| `_EMBEDDING_MODEL` | `embedding_model` | `gemini-embedding-001` | Safe Vertex AI embedding model ID (`^[A-Za-z0-9._-]+$`) | ChromaDB `pedagogical_kb` embedding model (`:predict`) |
| `_EMBEDDING_LOCATION` | `embedding_location` | `us-central1` | Regional Vertex AI location (`^[a-z0-9-]+$`; do not set `global` for `gemini-embedding-001`) | Dedicated regional location for `:predict` embeddings |
| `_STT_CHIRP_MODEL` | `stt_chirp_model` | `chirp_3` | Valid Cloud STT v2 Chirp model ID (e.g., `chirp_3`) | Model used by `SpeechToTextV2Chirp` for `WORDS`/`COMPLEX_WORDS` |
| `_STT_CHIRP_LOCATION` | `stt_chirp_location` | `us` | Normalized lowercase `us`, `eu`, or supported regional STT v2 location (`^[a-z0-9-]+$`; not `global` for `chirp_3`) | Endpoint/parent location for `SpeechToTextV2Chirp` |

- **Credential selection (unchanged):**
  - `_ENV=prd`: Gemini & embeddings use ADC (`google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])`); STT uses `_GCP_STT_CREDENTIALS` if set, otherwise ADC.
  - `_ENV != prd`: Gemini & embeddings load `_GCP_STORAGE_CREDENTIALS` with explicit `scopes=["https://www.googleapis.com/auth/cloud-platform"]` (falling back to ADC if unset); STT falls back to `_GCP_STORAGE_CREDENTIALS` when `_GCP_STT_CREDENTIALS` is unset.
- **Cloud Build (`src/Backend/cloudbuild.yaml`):** Expose all 7 variables as substitutions (`_MODEL_VERSION: "gemini-4-hydrogen"`, `_GCP_LOCATION: "global"`, `_THINKING_LEVEL: "LOW"`, `_EMBEDDING_MODEL: "gemini-embedding-001"`, `_EMBEDDING_LOCATION: "us-central1"`, `_STT_CHIRP_MODEL: "chirp_3"`, `_STT_CHIRP_LOCATION: "us"`) and pass all 7 in `--set-env-vars`.

#### Agent (unprefixed preferred, fallback to `_PROJECT_ID` / `_GCP_STORAGE_CREDENTIALS`)

| Env Var | Default | Allowed / Expected Values | Purpose |
|---|---|---|---|
| `ENABLE_GEMINI_4_UPGRADE` | `false` in code (`true` in `deploy.py.example`) | `true`/`1`/`yes` vs `false` | Master feature flag activating `gemini-4-hydrogen` + scoped Vertex `global` + `BuiltInPlanner(MEDIUM)` (setting `false` rolls back to `gemini-3.5-flash` + `temperature=0.1`) |
| `MODEL_VERSION` | `gemini-4-hydrogen` (when flag enabled; else `gemini-3.5-flash`) | Valid Gemini model ID | Agent `LlmAgent` model |
| `VERTEX_LOCATION` | `global` | Normalized lowercase `global`, `us`, `eu`, or single GCP region (`^[a-z0-9-]+$`) | Passed exclusively inside `Gemini(client_kwargs={"location": ...})` (never sets `GOOGLE_CLOUD_LOCATION`) |
| `THINKING_LEVEL` | `MEDIUM` | `LOW`, `MEDIUM`, `HIGH` *(all in `google-genai` `2.13.0` `ThinkingLevel` enum; reject `MINIMAL`)* | Passed to `BuiltInPlanner(thinking_config=types.ThinkingConfig(thinking_level=...))` |
| `GOOGLE_GENAI_USE_VERTEXAI` | *(unset -> Vertex AI when project set)* | `"false"` / `"0"` opts out to `GEMINI_API_KEY` | Lets local devs use `GEMINI_API_KEY` while keeping `GCP_PROJECT_ID` set for BigQuery/Auth tools |
| `GCP_PROJECT_ID` (or `GOOGLE_CLOUD_PROJECT` / `_PROJECT_ID`) | *(unset locally; set in `deploy.py.example`)* | GCP project ID | Enables Vertex AI routing via `client_kwargs` |
| `GCP_CREDENTIALS_PATH` (or `_GCP_STORAGE_CREDENTIALS`) | *(unset in prod -> ADC)* | Path to local service-account JSON | Loaded with `cloud-platform` scope into `client_kwargs["credentials"]` for local ADK Playground |

### Operational & Protocol Limits

| Area | Limit / Rule | Source / Rationale |
|---|---|---|
| Vertex AI REST host routing | `global` -> `https://aiplatform.googleapis.com`; `us`/`eu` -> `https://aiplatform.{loc}.rep.googleapis.com`; single region -> `https://{loc}-aiplatform.googleapis.com` | Verified in official Vertex AI docs & `google-genai` `2.13.0` `BaseApiClient.__init__` |
| Backend `httpx.Client` timeout | `connect=10.0s`, `read=60.0s`, `write=10.0s`, `pool=10.0s` | Overrides `httpx` `0.27.2` default `5.0s` timeout which would abort thinking requests |
| Backend `maxOutputTokens` | `evaluate_test`: **`2048`** (up from `512`); `get_exam_feedback`: **`2048`** (up from `512`); other Backend methods: unset (model default) | Thinking tokens count toward `maxOutputTokens`; `512` risks `MAX_TOKENS` JSON truncation |
| Agent `max_output_tokens` | **`8192`** (unchanged) | Sufficient headroom for `MEDIUM` thinking + full Markdown student tables |
| Sampling (`temperature`, `top_p`, `top_k`) | **Omitted** on both Backend and Agent | Ignored on `gemini-4-hydrogen`; penalty params (`frequency_penalty`, `presence_penalty`) must never be sent (HTTP `400`) |
| `thinkingLevel` validation | Backend accepts `{"LOW", "MEDIUM", "HIGH", "XHIGH"}` (normalized uppercase); Agent accepts `{"LOW", "MEDIUM", "HIGH"}`; raise `ValueError` on invalid values such as `"MINIMAL"` | Prevents silent runtime HTTP `400` from `gemini-4-hydrogen` |
| `evaluate_test` retry bound | `_MAX_EVALUATE_ATTEMPTS = 2` (unchanged) | Prevents retry cost amplification under injection or malformed JSON |
| `generate_words` HTTP `429`/`503` retry | Initial call: 1 retry after `2s` on `429`/`503`; refill loop: max `3` iterations with exponential backoff (`1s`, `2s`, `4s`), breaking on `429`/`503`/exception | Preserves existing retry envelope while migrating off `google.api_core.exceptions.ResourceExhausted` |
| `gemini-embedding-001` `:predict` batch limit | **1 input text instance per HTTP request** (`{"instances": [{"content": text}], "parameters": {"autoTruncate": true, "outputDimensionality": 768}}`), up to 2 retries with backoff (`1s`, `2s`) on `429`/`503` | Official Vertex AI online `:predict` hard limit for `gemini-embedding-001` is 1 instance/request |
| `chirp_3` word-offset audio duration | Max **20 minutes** per file when `enable_word_time_offsets=True` | Safe for ~60s student `WORDS`/`COMPLEX_WORDS` recordings; up-to-1-hour KB audio stays on `SpeechToTextV2` (`latest_long` on `global`) |
| Existing prompt-safety caps (unchanged) | `MAX_PROMPT_DATA_LENGTH=4000`, `MAX_REFERENCE_MATERIAL_LENGTH=12000`, `MAX_KB_DESCRIPTION_INPUT_LENGTH=15000`, `MAX_QUESTION_FEEDBACK_LENGTH=1000`, `MAX_EXAM_FEEDBACK_LENGTH=900`, `MAX_GENERATED_TEXT_LENGTH=4000` | Defined in `src/Backend/src/api/helpers/prompt_safety.py:12-17` |

---

## 5. Error Responses & Failure Handling Contract

### Configuration Validation Errors

| Condition | When Triggered & Behavior |
|---|---|
| Invalid `_THINKING_LEVEL` (Backend, e.g., `MINIMAL` or typo) | `GenerativeAI.__init__` raises `ValueError` upon first `ports.GenAI` DI resolution (note: `injector.Injector` resolves `@injector.provider` lazily on first request, not during `create_container()`/`create_app()`). |
| Invalid `project_id`, `location`, `embedding_location`, `model_version`, or `embedding_model` (Backend) | `_build_vertex_endpoint_url` raises `ValueError` in `GenerativeAI.__init__` (prevents empty project IDs or malformed URL path/host injection). |
| Invalid `_STT_CHIRP_LOCATION` (Backend) | `SpeechToTextV2Chirp.__init__` raises `ValueError`. |
| Invalid `THINKING_LEVEL` or `VERTEX_LOCATION` (Agent) | `_build_agent_planner()` / `_build_agent_model()` raises `ValueError` at module import/startup. |

### Runtime Upstream Errors (Vertex AI REST & Cloud STT v2)

| Caller / Endpoint | Upstream Failure | HTTP Status / Behavior | Response / Persistence |
|---|---|---|---|
| `POST /api/v1/processor/_handle` -> `gen_ai.evaluate_test(...)` | Vertex AI HTTP `4xx`/`5xx`, `httpx.TimeoutException`, `ValueError` (empty/blocked/thought-only candidate), or malformed JSON across `_MAX_EVALUATE_ATTEMPTS=2` attempts | Endpoint stays `200` (`processor/endpoints.py:435,512,552`); **no unhandled exception** | Logs `finishReason` / warning (no PII); returns `(False, EMPTY_ANSWER_FALLBACK_FEEDBACK)` if no substantive speech, else `(None, None)` — identical to current `generative_ai.py:644-674`. |
| `POST /api/v1/processor/generate_words` | HTTP `429`/`503` on initial call -> 1 retry after `2s`; persistent `4xx`/`5xx`, timeout, or empty/blocked candidate (`ValueError`) | `500 Internal Server Error` via `middleware.default_error_handler` | `{"status_code": 500, "code": "unexpected_server_error", "message": "There was an unexpected server error."}` (no raw upstream body or Bearer token leaked). |
| `POST /api/v1/processor/generate_multiple_choice` | Upstream `4xx`/`5xx`/timeout, empty/blocked candidate, or invalid JSON/schema after `_parse_json_object` | `500 Internal Server Error` via `middleware.default_error_handler` | `{"status_code": 500, "code": "unexpected_server_error", "message": "There was an unexpected server error."}` (invalid request input `not (user_input or text_data)` remains `400`). |
| `GET /api/v1/processor/generate_text` | Upstream `4xx`/`5xx`, timeout, or empty/blocked candidate (`ValueError`) | `500 Internal Server Error` via `middleware.default_error_handler` | `{"status_code": 500, "code": "unexpected_server_error", "message": "There was an unexpected server error."}` |
| `POST /api/v1/processor/generate_question` | Invalid `question_type` or `question_theme` -> `errors.NotFound`; upstream `4xx`/`5xx`/timeout/empty candidate -> `500` | `404 Not Found` (`errors.NotFound` via `middleware.error_handler`) or `500` (`default_error_handler`) | Preserves exact existing `errors.NotFound` and `400` validation responses. |
| `GET /api/v1/exams/{exam_id}/users/{user_id}` -> `gen_ai.get_exam_feedback(...)` | Upstream `4xx`/`5xx`, timeout, or empty/blocked candidate (`ValueError`) when `ai_exam_feedback` not yet persisted | `500 Internal Server Error` via `middleware.default_error_handler` | `ai_exam_feedback` is not written; subsequent retries can regenerate once upstream recovers. |
| `KBProcessorService.process_file` -> `gen_ai.generate_description(...)` | Upstream `4xx`/`5xx`, timeout, or empty/blocked candidate (`ValueError`) | Caught at `knowledge_base_processor.py:118-120` | Logs warning and stores fallback `"Failed to generate AI description."`; pipeline continues to indexing. |
| `KBProcessorService.process_file` -> `gen_ai.index_document(...)` (`:predict` embeddings) | HTTP `429`/`503` -> up to 2 retries; persistent failure or `400`/`404` | Caught at `knowledge_base_processor.py:213-221` | Marks `kb_file.status = "failed"`, `kb_file.indexing_status = "failed"`, and `kb_file.vector_status = "failed"` (`L218-220`); logs exception without leaking auth tokens. |
| `POST /api/v1/processor/_handle` -> `SpeechToTextV2Chirp.process(...)` | STT v2 `4xx`/`5xx` or recognizer error | Propagates to Pub/Sub push handler (`500`) so Pub/Sub exponential retry backoff (`src/IAC/06-message_service.tf`) retries the message | `result_id` remains pending until transcription succeeds. Empty `transcript_stt.results` returns `""` without triggering `_rerun_audio`. |
| `src/Agent` (`root_agent`) | Vertex AI or tool error | Handled by Agent system instructions (`agent.py:71-73`) | Friendly non-technical message in active language (`pt-br`/`en`/`es`); never exposes model names, endpoints, tokens, or stack traces. |

- **Logging safety invariant:** Never log `Authorization` headers, Bearer access tokens, service-account key contents, or raw student transcripts on REST error handling; log only HTTP status code, endpoint location/model, `finishReason`, and safe error summary.

---

## 6. What Must Not Change (System Invariants)

1. **Public HTTP API Paths, Schemas, & Auth Guards:** Zero changes to any FastAPI route URL, HTTP method, Pydantic v1 request/response schema, `Security(auth.get_token, scopes=[...])`, or Pub/Sub/Scheduler OIDC verification.
2. **`ports.GenAI` & `ports.SpeechToText` Interfaces (`src/Backend/src/api/ports/{genai,speech}.py`):** Abstract method names, parameters, and return types remain unchanged.
3. **Prompt-Injection & XSS Security Defenses (`helpers/prompt_safety.py`, `generative_ai.py`):** `_DATA_ONLY_POLICY`, XML escaping (`wrap_untrusted_xml`), deterministic pre-check (`detect_prompt_injection`), post-validation (`validate_evaluation_result`), output sanitization (`sanitize_feedback_text`), and `_MAX_EVALUATE_ATTEMPTS = 2` remain strictly enforced on every Gemini workflow.
4. **Database Schema, Alembic Migrations, `fixture.py`, & DB Pool Bounds:** Zero Alembic revisions, SQLAlchemy model changes, or `fixture.py` edits; keep `_GEMINI_API_KEY` in `env.example`/`docker-compose.yaml` so `fixture.py:358-360` stays unbroken; Cloud SQL `db-f1-micro` pool bounds (`_DB_POOL_SIZE=2`, `_DB_MAX_OVERFLOW=2`, Gunicorn workers `2`, Cloud Run `--max-instances=2`) remain unchanged.
5. **Pydantic v1 Compatibility in `src/Backend`:** `pydantic` stays at `1.10.19` (`^1.10.9`); no Pydantic v2 syntax or upgrades in `src/Backend`.
6. **`SpeechToTextV2` (`latest_long`/`latest_short` on `global`) & Legacy STT `v1` (`exams/endpoints.py`):** `SpeechToTextV2` remains on default `speech.googleapis.com` (`locations/global`) with in-memory recognizer caching; `SpeechToText` (`speech_to_text.py`) and `exams/endpoints.py:264,319` v1 `PhraseSet` calls remain untouched.
7. **Agent Security & Dual Imports (`src/Agent/`):** Every tool (`bq_query.py`, `pedagogical_recommendations.py`) continues calling `db_auth.authenticate_tool_context`; dual `try: from .tools... except ImportError: from tools...` imports remain intact; `GOOGLE_CLOUD_LOCATION` is never mutated globally. (Note: `deploy.py.example` `req_content` already omits `chromadb` intentionally for Agent Engine deployment and stays untouched.)
8. **Untouched Subsystems:** Zero changes to `src/IAC/`, `src/Frontend/`, or unrelated locked packages in `src/Backend/poetry.lock` and `src/Agent/poetry.lock`.

---

## 7. Code Style & Reference Patterns

### Backend: Vertex AI v1 REST Host Resolution, Candidate Parsing, & Lazy Scoped Auth (`src/Backend/src/api/adapters/google/generative_ai.py`)

All new functions and classes must pass `mypy --strict` (using `# type: ignore[no-untyped-call]` where `google-auth` `2.37.0` lacks type annotations):

```python
import logging
import re
import threading
import typing

import chromadb
import google.auth
import httpx
from chromadb.api.types import Embeddable
from google.auth.transport import requests as google_requests
from google.oauth2 import service_account

logger = logging.getLogger(__name__)

_CLOUD_PLATFORM_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/cloud-platform",
)
_MULTI_REGIONAL_LOCATIONS: frozenset[str] = frozenset({"us", "eu"})
_VALID_LOCATION_RE = re.compile(r"^[a-z0-9-]+$")
_VALID_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_VALID_PROJECT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]*$")
_VALID_THINKING_LEVELS: frozenset[str] = frozenset({"LOW", "MEDIUM", "HIGH", "XHIGH"})
_VERTEX_HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=60.0, write=10.0, pool=10.0)


def _build_vertex_endpoint_url(
    project_id: str,
    location: str,
    model_name: str,
    action: str,
) -> str:
    proj = project_id.strip()
    if not proj or not _VALID_PROJECT_RE.fullmatch(proj):
        raise ValueError(f"Invalid Vertex AI project_id: {project_id!r}")
    loc = location.strip().lower()
    if not loc or not _VALID_LOCATION_RE.fullmatch(loc):
        raise ValueError(f"Invalid Vertex AI location: {location!r}")
    model = model_name.strip()
    if not model or not _VALID_IDENTIFIER_RE.fullmatch(model):
        raise ValueError(f"Invalid Vertex AI model_name: {model_name!r}")
    if loc == "global":
        host = "https://aiplatform.googleapis.com"
    elif loc in _MULTI_REGIONAL_LOCATIONS:
        host = f"https://aiplatform.{loc}.rep.googleapis.com"
    else:
        host = f"https://{loc}-aiplatform.googleapis.com"
    return (
        f"{host}/v1/projects/{proj}/locations/{loc}"
        f"/publishers/google/models/{model}:{action}"
    )


def _extract_candidate_text(payload: dict[str, typing.Any]) -> str:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        block_reason = (
            payload.get("promptFeedback", {}).get("blockReason")
            if isinstance(payload.get("promptFeedback"), dict)
            else None
        )
        logger.warning(
            "Vertex AI response contained no candidates (blockReason=%s).",
            block_reason,
        )
        raise ValueError("Vertex AI response contained no candidates.")
    first = candidates[0] if isinstance(candidates[0], dict) else {}
    finish_reason = first.get("finishReason")
    if finish_reason and finish_reason != "STOP":
        logger.warning(
            "Vertex AI candidate finished with non-STOP finishReason=%s.",
            finish_reason,
        )
    content = first.get("content") if isinstance(first.get("content"), dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    chunks = (
        [
            part["text"]
            for part in parts
            if isinstance(part, dict)
            and part.get("thought") is not True
            and isinstance(part.get("text"), str)
        ]
        if isinstance(parts, list)
        else []
    )
    text = "".join(chunks)
    if not text:
        raise ValueError(
            "Vertex AI candidate returned no text parts "
            f"(finishReason={finish_reason})."
        )
    return text


class _VertexAuthProvider:
    def __init__(self, creds_path: str | None = None) -> None:
        self._creds_path = (creds_path or "").strip()
        self._lock = threading.Lock()
        self._credentials: typing.Any = None
        self._auth_request: typing.Any = None

    def _ensure_credentials(self) -> typing.Any:
        if self._credentials is None:
            if self._creds_path:
                creds: typing.Any = (
                    service_account.Credentials.from_service_account_file(  # type: ignore[no-untyped-call]
                        self._creds_path,
                        scopes=list(_CLOUD_PLATFORM_SCOPES),
                    )
                )
            else:
                creds, _ = google.auth.default(  # type: ignore[no-untyped-call]
                    scopes=list(_CLOUD_PLATFORM_SCOPES)
                )
            self._auth_request = google_requests.Request()  # type: ignore[no-untyped-call]
            self._credentials = creds
        return self._credentials

    def auth_headers(self, method: str, url: str) -> dict[str, str]:
        headers: dict[str, str] = {}
        with self._lock:
            creds = self._ensure_credentials()
            creds.before_request(self._auth_request, method, url, headers)
        return headers

    def close(self) -> None:
        with self._lock:
            if self._auth_request is not None:
                session = getattr(self._auth_request, "session", None)
                if session is not None:
                    session.close()
                self._auth_request = None
```

### Backend: `VertexAIEmbeddingFunction` Typing (`chromadb` `0.6.3` + `mypy --strict`)

```python
class VertexAIEmbeddingFunction(chromadb.EmbeddingFunction[Embeddable]):
    def __init__(
        self,
        *,
        project_id: str,
        location: str,
        model_name: str = "gemini-embedding-001",
        auth_provider: _VertexAuthProvider,
        http_client: httpx.Client,
        output_dimensionality: int = 768,
    ) -> None:
        self.model_name = model_name
        self._url = _build_vertex_endpoint_url(
            project_id, location, model_name, "predict"
        )
        self._auth_provider = auth_provider
        self._http_client = http_client
        self._output_dimensionality = output_dimensionality

    def __call__(self, input: Embeddable) -> chromadb.Embeddings:
        vectors: list[list[float]] = []
        for item in input:
            text = str(item)
            # 1 instance per :predict request (gemini-embedding-001 hard limit)
            vectors.append(self._embed_single(text))
        # chromadb.EmbeddingFunction.__init_subclass__ wraps __call__ with
        # validate_embeddings(normalize_embeddings(result)) at runtime.
        return typing.cast(chromadb.Embeddings, vectors)
```

### Backend: `SpeechToTextV2Chirp.process` Multi-Segment Loop & Hoisted Tail-Gap Rerun (`speech_to_text_v2.py`)

```python
            if file_result := response.results.get(path):
                transcript_stt = file_result.transcript
                for result in transcript_stt.results:
                    if result.alternatives and (alternative := result.alternatives[0]):
                        for word_obj in alternative.words:
                            ...
                if (
                    transcript_stt.results
                    and depth < 2
                    and (total_time - last_time).total_seconds() >= 5.0
                ):
                    new_transcript = await self._rerun_audio(
                        path,
                        desired,
                        start_time=last_time,
                        last_time=total_time,
                        phrases=phrases_id,
                        words=words,
                        duration=duration,
                        i=i,
                        depth=depth + 1,
                        sample_rate=sample_rate,
                        channels=channels,
                    )
                    transcript_arr.extend(new_transcript.split(" "))
```

### Agent: Scoped Vertex AI `global` Client + Local Creds/Opt-Out + `BuiltInPlanner` (`src/Agent/agent.py`)

```python
import os
import re
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.models.google_llm import Gemini
from google.adk.planners import BuiltInPlanner
from google.genai import types
from google.oauth2 import service_account

_CLOUD_PLATFORM_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/cloud-platform",
)
_VALID_LOCATION_RE = re.compile(r"^[a-z0-9-]+$")
_VALID_AGENT_THINKING_LEVELS: dict[str, types.ThinkingLevel] = {
    "LOW": types.ThinkingLevel.LOW,
    "MEDIUM": types.ThinkingLevel.MEDIUM,
    "HIGH": types.ThinkingLevel.HIGH,
}


def _resolve_local_credentials_path() -> str | None:
    raw = (
        os.getenv("GCP_CREDENTIALS_PATH")
        or os.getenv("_GCP_STORAGE_CREDENTIALS")
        or ""
    ).strip()
    if not raw:
        return None
    if os.path.isabs(raw):
        return raw if os.path.exists(raw) else None
    agent_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = (
        raw,
        os.path.join(agent_dir, raw),
        os.path.join(agent_dir, "../Backend", raw),
        os.path.join(agent_dir, "../../src/Backend", raw),
        os.path.abspath(raw),
    )
    for candidate in candidates:
        if os.path.exists(candidate):
            return candidate
    return None


def _build_agent_model() -> Gemini | str:
    model_name = (os.getenv("MODEL_VERSION") or "").strip() or "gemini-4-hydrogen"
    use_vertex_raw = (os.getenv("GOOGLE_GENAI_USE_VERTEXAI") or "").strip().lower()
    if use_vertex_raw in {"false", "0"}:
        return model_name

    project_id = (
        os.getenv("GCP_PROJECT_ID")
        or os.getenv("GOOGLE_CLOUD_PROJECT")
        or os.getenv("_PROJECT_ID")
        or ""
    ).strip()
    if project_id:
        vertex_location = (
            (os.getenv("VERTEX_LOCATION") or "").strip() or "global"
        ).lower()
        if not _VALID_LOCATION_RE.fullmatch(vertex_location):
            raise ValueError(f"Invalid VERTEX_LOCATION: {vertex_location!r}")
        client_kwargs: dict[str, Any] = {
            "vertexai": True,
            "project": project_id,
            "location": vertex_location,
        }
        creds_path = _resolve_local_credentials_path()
        if creds_path:
            client_kwargs["credentials"] = (
                service_account.Credentials.from_service_account_file(
                    creds_path,
                    scopes=list(_CLOUD_PLATFORM_SCOPES),
                )
            )
        return Gemini(model=model_name, client_kwargs=client_kwargs)
    return model_name


def _build_agent_planner() -> BuiltInPlanner:
    raw_level = ((os.getenv("THINKING_LEVEL") or "").strip() or "MEDIUM").upper()
    if raw_level not in _VALID_AGENT_THINKING_LEVELS:
        raise ValueError(
            f"Unsupported THINKING_LEVEL {raw_level!r}; expected one of "
            f"{sorted(_VALID_AGENT_THINKING_LEVELS)}"
        )
    return BuiltInPlanner(
        thinking_config=types.ThinkingConfig(
            thinking_level=_VALID_AGENT_THINKING_LEVELS[raw_level]
        )
    )
```

---

## 8. Commands

Run commands inside each target subsystem (there is no root task runner):

```bash
# --- Backend (src/Backend) ---
cd /Users/fabriciols/Repos/aira/src/Backend

# 1. Remove google-cloud-aiplatform and prune exclusive transitive deps (Poetry 2.x)
poetry remove google-cloud-aiplatform
poetry check --lock

# 2. Lint & strict type-check new/clean test files (must report 0 errors)
poetry run ruff check \
  tests/integration/test_prompt_injection_evaluate_test.py \
  tests/integration/test_gcp_credentials_selection.py \
  tests/integration/test_vertex_rest_and_stt_upgrade.py

MYPYPATH=src poetry run mypy --config-file=mypy.ini --follow-imports=silent \
  tests/integration/test_prompt_injection_evaluate_test.py \
  tests/integration/test_gcp_credentials_selection.py \
  tests/integration/test_vertex_rest_and_stt_upgrade.py

# 3. Verify zero NEW diagnostics on modified legacy production files
# Recorded HEAD baselines:
#   dependencies.py: 4 ruff / 3 mypy (pre-existing StorageFactory & InternetlessModule)
#   generative_ai.py: 0 ruff / 14 mypy (drops to <=6 mypy after removing vertexai imports, SA untyped call, & EmbeddingFunction arg-type)
#   speech_to_text_v2.py: 0 ruff / 3 mypy (drops to <=2 mypy; do not regress)
#   routers/processor/endpoints.py: 1 ruff / 3 mypy (pre-existing sync_database / ports.GenAI)
poetry run ruff check \
  src/api/dependencies.py \
  src/api/adapters/google/generative_ai.py \
  src/api/adapters/google/speech_to_text_v2.py \
  src/api/routers/processor/endpoints.py

MYPYPATH=src poetry run mypy --config-file=mypy.ini --follow-imports=silent \
  src/api/dependencies.py \
  src/api/adapters/google/generative_ai.py \
  src/api/adapters/google/speech_to_text_v2.py \
  src/api/routers/processor/endpoints.py

# 4. Run targeted Backend tests (DB tests require db-test on :5433 or _DATABASE_TEST_URI)
poetry run pytest \
  tests/integration/test_vertex_rest_and_stt_upgrade.py \
  tests/integration/test_gcp_credentials_selection.py \
  tests/integration/test_prompt_injection_evaluate_test.py -vvv
make test

# 5. Static checks confirming zero remaining vertexai imports anywhere and zero legacy model defaults in production/config files
! grep -rnE 'import vertexai|from vertexai' src tests
! grep -rnE 'google-cloud-aiplatform|gemini-2\.5-flash|text-embedding-004|model_type: str = "chirp"|model_type = "chirp"|recognizer\.model == "chirp"' \
  src pyproject.toml poetry.lock cloudbuild.yaml env.example docker-compose.yaml

# --- Agent (src/Agent) ---
cd /Users/fabriciols/Repos/aira/src/Agent
PYTHONPATH=. poetry run pytest -vvv
```

---

## 9. Testing Strategy

All verification runs offline with mocked HTTP/RPC transports (no live paid GCP calls in CI):

1. **New Backend Suite — `src/Backend/tests/integration/test_vertex_rest_and_stt_upgrade.py`:**
   - **Host URL routing & validation:** Verify `_build_vertex_endpoint_url` produces `https://aiplatform.googleapis.com/v1/...` for `global` (and `"GLOBAL"` normalized), `https://aiplatform.us.rep.googleapis.com/v1/...` and `https://aiplatform.eu.rep.googleapis.com/v1/...` for multi-regions, `https://us-central1-aiplatform.googleapis.com/v1/...` for single regions, and raises `ValueError` on empty/malformed `project_id`, `location`, or `model_name`.
   - **Lazy scoped auth & timeout:** Verify `_VertexAuthProvider` does **not** invoke `google.auth.default()` during `__init__`, passes `scopes=["https://www.googleapis.com/auth/cloud-platform"]` on first `auth_headers()` call for both service-account file and `google.auth.default()`, calls `before_request`, and `GenerativeAI` builds `httpx.Client` with `read >= 60.0s` (not default `5.0s`) and closes cleanly via `close()`.
   - **Thinking config, output cap, no `temperature`, thought filtering, & empty candidate handling:** Using `httpx.MockTransport` + injected stub auth/chroma clients (no `./chroma_data/` created on disk), assert `evaluate_test` and `get_exam_feedback` omit `temperature`, send `thinkingConfig: {"thinkingLevel": "LOW"}`, set `maxOutputTokens: 2048`, skip candidate parts where `"thought": True`, raise `ValueError` when a candidate has zero non-thought text parts (and `evaluate_test` catches/retries and falls back to `(None, None)` while `generate_text`/`generate_question` propagate `ValueError`), and reject invalid `_THINKING_LEVEL="MINIMAL"` with `ValueError`.
   - **HTTP `429`/`503` retry:** Verify `generate_words` retries once after `429` (`httpx.HTTPStatusError`) without importing `google.api_core.exceptions.ResourceExhausted`.
   - **Embeddings (`gemini-embedding-001`):** Verify `VertexAIEmbeddingFunction(["chunk 1", "chunk 2", "chunk 3"])` makes **3 separate `:predict` POST requests** (1 instance each) to `https://us-central1-aiplatform.googleapis.com/v1/.../models/gemini-embedding-001:predict` with `parameters: {"autoTruncate": True, "outputDimensionality": 768}`, retries on `429`, and passes `chromadb.EmbeddingFunction` validation.
   - **`SpeechToTextV2Chirp` multi-segment, empty-results, & `global` override:** Verify `process()` concatenates words across **multiple** `transcript_stt.results` entries **without** duplicating `_rerun_audio` on segment 1 (calling `_rerun_audio` at most once after the final segment when `total_time - last_time >= 5.0`), returns `""` with zero `_rerun_audio` calls when `transcript_stt.results` is empty, omits `client_options` on **both** `SpeechAsyncClient` and `SpeechClient` if overridden to `global`, and caches recognizers per `(project_id, region, language, model_type)`.
   - **Dependency removal:** Assert `importlib.util.find_spec("vertexai") is None`.
2. **Updated Backend Suite — `src/Backend/tests/integration/test_gcp_credentials_selection.py`:**
   - Update `test_speech_to_text_v2_chirp_uses_regional_endpoint_and_caches_recognizer` for `model="chirp_3"`, `us-speech.googleapis.com`, and `projects/test-project/locations/us`, plus override test for `_STT_CHIRP_LOCATION` / `_STT_CHIRP_MODEL`.
   - Extend `test_provide_generative_ai_skips_storage_key_in_prd` to assert default `model_version="gemini-4-hydrogen"`, `location="global"`, `thinking_level="LOW"`, `embedding_model="gemini-embedding-001"`, and `embedding_location="us-central1"` (plus env override propagation in both `GoogleModule` and `InternetlessModule`).
3. **Adapted Backend Security Suite — `src/Backend/tests/integration/test_prompt_injection_evaluate_test.py`:**
   - Remove `from vertexai.generative_models import Content` (`L25`), adapt `_make_stubbed_genai` / `_extract_user_part_texts` to intercept the REST request payload, and update the SDK-shape assertions (`L234-237`, `L255-262`, `L475-477`, `L536-537`) to assert REST `systemInstruction.parts[0].text`, camelCase `responseMimeType`/`responseSchema`, `"temperature" not in generation_config`, and `thinkingConfig.thinkingLevel == "LOW"` while keeping **100% of existing prompt-injection, grade-forgery, second-order injection, retry-bound, and stored-XSS assertions** green.
4. **New Agent Suite — `src/Agent/tests/test_agent_model_config.py`:**
   - Clear all relevant env vars via `monkeypatch.delenv(..., raising=False)` (`MODEL_VERSION`, `VERTEX_LOCATION`, `THINKING_LEVEL`, `GCP_PROJECT_ID`, `GOOGLE_CLOUD_PROJECT`, `_PROJECT_ID`, `GCP_CREDENTIALS_PATH`, `_GCP_STORAGE_CREDENTIALS`, `GOOGLE_GENAI_USE_VERTEXAI`, `GEMINI_API_KEY`) in every test so local `src/Agent/.env` and `conftest.py`'s `autouse` fixture never pollute assertions.
   - Test `_build_agent_model()` directly for: (a) defaults (`gemini-4-hydrogen`, `global`) when `GCP_PROJECT_ID` is set (asserting `os.environ.get("GOOGLE_CLOUD_LOCATION")` is untouched and `"api_key"` is absent from `client_kwargs`); (b) uppercase `VERTEX_LOCATION="GLOBAL"` normalized to `"global"` and invalid location raising `ValueError`; (c) local `GCP_CREDENTIALS_PATH` loading scoped `service_account.Credentials` into `client_kwargs["credentials"]`; (d) `GOOGLE_GENAI_USE_VERTEXAI="false"` returning `"gemini-4-hydrogen"` string even when `GCP_PROJECT_ID` is set; (e) no project env var returning `"gemini-4-hydrogen"` string.
   - Test `_build_agent_planner()` for default `ThinkingLevel.MEDIUM`, `LOW`/`HIGH` overrides, and `ValueError` on `MINIMAL`.
   - Assert `root_agent.generate_content_config.temperature is None` and `root_agent.generate_content_config.max_output_tokens == 8192`.
   - Confirm existing `test_agent_auth_bypass.py` and `test_pedagogical_recommendations.py` pass unchanged.

---

## 10. Boundaries

- **Always:**
  - Restrict edits strictly to the files listed in Section 3.
  - Use Poetry 2.x `poetry remove google-cloud-aiplatform` so unrelated locked versions in `src/Backend/poetry.lock` do not drift.
  - Maintain **0 `ruff` and 0 `mypy --strict` errors** on new/clean test files and **zero new** diagnostics relative to the recorded baselines in Section 8 on modified legacy production files; keep all `src/Agent` pytest suites green.
  - Preserve every security invariant in `helpers/prompt_safety.py`, `test_prompt_injection_evaluate_test.py`, `test_gcp_credentials_selection.py`, and `test_agent_auth_bypass.py`.
- **Ask first:**
  - Modifying any file under `src/IAC/` (including adding `roles/aiplatform.user` to the Agent Engine service agent if staging requires it) or `src/Frontend/`.
  - Migrating `src/Backend` to Pydantic v2 or introducing new Python dependencies.
  - Modifying `ports/genai.py`, `fixture.py`, legacy STT `v1` (`speech_to_text.py` or `exams/endpoints.py` `PhraseSet` calls), or wiring STT v2 inline `PhraseSet` adaptation.
  - Changing Cloud Run CPU throttling (`--no-cpu-throttling`), worker/instance limits, or Cloud SQL pool settings.
- **Never:**
  - Read, log, or commit `.env`, `src/Backend/{aira-sa-local-access-key.json,service-full.json}`, `src/IAC/{terraform.tfstate*,terraform.tfvars,backend.tf,variables.tf}`, `src/Agent/deploy/deploy.py`, or `local_pubsub_forwarder.py`.
  - Log OAuth Bearer tokens, `Authorization` headers, or raw student PII/transcripts on HTTP error handling.
  - Send `temperature`, `thinkingBudget`, or `thinkingLevel="MINIMAL"` to `gemini-4-hydrogen`, or send >1 instance per `:predict` request to `gemini-embedding-001`.
  - Set process-wide `GOOGLE_CLOUD_LOCATION=global` inside `src/Agent` or pass both `project`/`location` and `api_key` to `google.genai.Client`.

---

## 11. Success Criteria

- [ ] `src/Backend` calls `gemini-4-hydrogen` on Vertex AI `global` (`https://aiplatform.googleapis.com/v1/...:generateContent`) via `httpx` + `google-auth` (lazy `cloud-platform`-scoped auth with locked refresh, explicit 60s read timeout, `close()` hook, `thinkingLevel="LOW"`, `maxOutputTokens=2048` on `evaluate_test`/`get_exam_feedback`, no `temperature`, `thought: true` parts filtered, `ValueError` + `finishReason` logging on empty/blocked candidates, HTTP `429`/`503` retry in `generate_words`).
- [ ] `VertexAIEmbeddingFunction` inherits `chromadb.EmbeddingFunction[Embeddable]` (`from chromadb.api.types import Embeddable`) and calls `gemini-embedding-001` on regional `us-central1` (`:predict`) with **1 instance per request**, `outputDimensionality=768`, and `autoTruncate=true`.
- [ ] `google-cloud-aiplatform` and its exclusive transitive dependencies are removed from `src/Backend/pyproject.toml` and `src/Backend/poetry.lock`; `poetry check --lock` passes; zero `vertexai` imports remain in `src/Backend`.
- [ ] `SpeechToTextV2Chirp` defaults to `chirp_3` on `us` (`us-speech.googleapis.com`, `locations/us`), keys `_RECOGNIZER_CACHE` by `(project_id, region, language, model_type)`, iterates all `transcript_stt.results` segments with tail-gap rerun hoisted outside the loop and guarded by `if transcript_stt.results:`, omits `client_options` on both clients if overridden to `global`, and honors `_STT_CHIRP_MODEL` / `_STT_CHIRP_LOCATION` overrides; `SpeechToTextV2` stays on `latest_long`/`latest_short` in `global`; legacy STT `v1` is untouched.
- [ ] `src/Agent` defaults to `gemini-4-hydrogen` routed to Vertex AI `global` via `Gemini(client_kwargs={"vertexai": True, "project": ..., "location": "global", ...})` (with local `GCP_CREDENTIALS_PATH`/`_GCP_STORAGE_CREDENTIALS` support and `GOOGLE_GENAI_USE_VERTEXAI=false` opt-out) + `BuiltInPlanner(thinking_config=ThinkingConfig(thinking_level=ThinkingLevel.MEDIUM))`, omits `temperature`, retains `max_output_tokens=8192`, and removes `GEMINI_API_KEY` from `src/Agent/deploy/deploy.py.example`.
- [ ] All 7 Backend config vars and Agent config vars are wired and documented across `dependencies.py`, `cloudbuild.yaml`, `env.example`, `docker-compose.yaml`, `deploy.py.example`, and `AGENTS.md` (preserving `_GEMINI_API_KEY` in `env.example`/`docker-compose.yaml` for `fixture.py`).
- [ ] All Backend tests (`test_vertex_rest_and_stt_upgrade.py`, `test_gcp_credentials_selection.py`, `test_prompt_injection_evaluate_test.py`, `make test`) and Agent tests (`PYTHONPATH=. poetry run pytest`) pass; new/clean test files report **0** `ruff`/`mypy --strict` errors and modified legacy production files introduce **zero new** diagnostics relative to recorded baselines.

---

## 12. Open Questions & Post-Deploy Manual Checks

No blocking specification questions remain — all design decisions were resolved in [`intent-upgrade-gemini-and-stt-models.md`](../intents/intent-upgrade-gemini-and-stt-models.md) and reconciled via fresh-context adversarial review. The following `UNVERIFIED` items require a manual staging smoke check after implementation & deployment:

1. **Agent Engine Vertex AI IAM (`service-${project_number}@gcp-sa-aiplatform-re.iam.gserviceaccount.com`):** Confirm Agent Engine inference against Vertex AI `global` succeeds without `GEMINI_API_KEY`; if staging returns `403 PERMISSION_DENIED`, ask before adding a `roles/aiplatform.user` binding in `src/IAC/02-sa_and_iam.tf`.
2. **Live GCP model access & quotas:** Confirm `gemini-4-hydrogen` (`global`), `gemini-embedding-001` (`us-central1`), and `chirp_3` (`us`) succeed under the staging project's IAM/quotas.
3. **Live `responseSchema` acceptance on `gemini-4-hydrogen` (`/v1/`):** Sanity-check `evaluate_test` and `generate_multiple_choice` with the existing uppercase OpenAPI schema types (`"OBJECT"`, `"BOOLEAN"`, `"STRING"`, `"ARRAY"`).
4. **Live ADK `2.5.0` multi-turn tool calls with `gemini-4-hydrogen` + `BuiltInPlanner(MEDIUM)`:** Sanity-check `query_reading_proficiency` and `query_pedagogical_recommendations` thought-signature round-tripping in ADK Playground / Agent Engine.
5. **Private deployment files & local state:** Mirror the new env vars into gitignored `src/Agent/deploy/deploy.py` and `.env` files, and clear local `src/Backend/chroma_data/` before re-indexing `pedagogical_kb` with `gemini-embedding-001`.
