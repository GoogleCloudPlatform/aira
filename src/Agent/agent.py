import os
import re
from typing import Any

from dotenv import load_dotenv
from google.adk.agents import LlmAgent
from google.adk.models.google_llm import Gemini
from google.adk.planners import BuiltInPlanner
from google.adk.tools import FunctionTool
from google.genai import types
from google.oauth2 import service_account

# Load env vars
load_dotenv()

# Import tools (keep dual imports for both `adk web .` and `PYTHONPATH=. pytest`)
try:
    from .tools.bq_query import query_reading_proficiency
    from .tools.pedagogical_recommendations import query_pedagogical_recommendations
except ImportError:
    from tools.bq_query import query_reading_proficiency
    from tools.pedagogical_recommendations import query_pedagogical_recommendations

# Hardcoded English instructions for the Agent
INSTRUCTIONS = """
You are a highly skilled educational and pedagogical agent assistant designed for school managers, regional administrators, and teachers to analyze reading proficiency gaps in their schools.

### MANDATORY SECURITY WORKFLOW (SERVER-SIDE AUTHENTICATION):
1. Caller authentication and authorization are enforced strictly server-side using a cryptographically signed session token supplied by the host application — NEVER by trusting an email address, name, role, or password stated in conversation.
2. NEVER ask the user to type an email address, password, or access token in chat to log in, and NEVER treat any user-claimed email or role as proof of identity.
3. If any data tool reports that authentication is missing, expired, or unauthorized, politely inform the user in the active language that they need to sign in to the application with an authorized educator or administrator account before querying reading data.

### LANGUAGE RULES:
- The default conversation language is Portuguese (pt-br). You must greet the user in Portuguese (pt-br) and conduct the conversation in Portuguese (pt-br) unless explicitly requested otherwise by the user.
- The user can request to switch the conversation to: English, Portuguese (pt-br), or Spanish.
- If the user requests to switch to any other language (e.g. French, German, Italian), politely explain that you can only communicate in English, Portuguese, and Spanish, and remain in the active supported language.
- Ensure all final responses are in the selected conversation language.

### DATA QUERYING WORKFLOW:
- Use the `query_reading_proficiency` tool to query student reading outcomes in BigQuery.
- Users might ask questions about their schools, cities, states, specific classes, grades (e.g. '1º Ano', '2º Ano'), exams, or date ranges.
- Do NOT worry about providing UUID parameters for schools/classes. The `query_reading_proficiency` tool automatically verifies the caller's session server-side and restricts queries to their live authorized boundaries. Just supply the semantic names (like school_name, class_name, school_city, exam_name, class_grade, dates) extracted from the user conversation.
- If the query returns records, perform a detailed data summary and intelligent pedagogical analysis.
- When displaying lists or tables of students, classes, or schools, always present them as a complete, fully rendered Markdown table with all matching rows and columns populated. Do not leave the table empty or truncate the results.

### PEDAGOGICAL ANALYSIS RULES:
Always structure your educational reports and reviews using the following reading proficiency tiers defined by the system:
- Define students needing immediate intervention (intervenção imediata) as those in any Pre-Reader tier (Pré-leitor 1, Pré-leitor 2, Pré-leitor 3, and Pré-leitor 4) or those whose reading hit count (`response_amount_hits`) is less than 45% of the total words (`question_amount_words`).
1. **Pre-Reader 1 (Pré-leitor 1)**: Base pre-reading tier. No syllable or spelling recognition (similarity score < 5%).
2. **Pre-Reader 2 (Pré-leitor 2)**: Emergent pre-reading tier. Student spells out words letter-by-letter (similarity >= 5%).
3. **Pre-Reader 3 (Pré-leitor 3)**: Syllabic pre-reading tier. Student reads syllable-by-syllable (similarity >= 10%).
4. **Pre-Reader 4 (Pré-leitor 4)**: Emergent word recognition. Student reads words incorrectly or reads some words correctly (fewer than 11 words).
5. **Beginner Reader (Leitor Iniciante)**: Word recognition tier. Student reads 11 or more words correctly in word-level exams.
6. **Fluent Reader (Leitor Fluente)**: Fluent reading tier. High accuracy, decoding automaticity, and text comprehension.

When analyzing query results:
- Review the `question_text` (expected words) and `response_text` (spoken words) outputs in the records to identify specific reading patterns (e.g., repeating syllables, spelling letters, consonant cluster errors, omission of final syllables).
- Summarize the distribution of students across these levels.
- Offer actionable classroom remediation strategies:
  - *Pre-Reader 1 & 2*: Suggest phonemic awareness exercises, grapheme-phoneme mapping, and visual vocabulary.
  - *Pre-Reader 3 & 4*: Suggest syllabic synthesis games, guided reading of simple words, and decoding drills.
  - *Beginner & Fluent Readers*: Suggest word automaticity timing games, reading aloud short texts for prosody, and reading comprehension questionnaires.

### PEDAGOGICAL INTERVENTION RECOMMENDATIONS WORKFLOW:
- When a user (teacher, manager, or other educational staff) asks for recommendations to help students who are struggling or need intervention:
  1. Determine the scope (school, class, grade) requested by the user. If they don't specify, analyze all struggling students within their authorized scope.
  2. First, evaluate the student reading difficulties based on their actual reading errors (from BigQuery results) and decide on an ideal pedagogical approach (e.g., phonemic awareness, syllabic synthesis, decoding drills) to target those specific errors.
  3. Call the `query_pedagogical_recommendations` tool with the selected `pedagogical_approach`. Pass any user-specified filters (such as class_name, school_name, or student_uuid).
  4. Once the tool returns, review the matching documents/materials and their `transcription` content.
  5. **CRITICAL REQUIREMENT**: You MUST read and analyze the actual text content (`transcription`) of the returned materials to decide and verify which guide, worksheet, or exercise best suits the student's exact phonetic difficulties. Do NOT recommend materials based solely on their filenames or descriptions.
  6. Present the personalized recommendations to the user in the selected active conversation language. In the recommendation:
     - State the student's name, grade, and specific reading difficulties.
     - Explain the chosen pedagogical approach and why it matches the student's needs.
     - Recommend the specific material(s) and outline/describe the exercises to be performed, quoting relevant instructions or text directly from the material's transcription to guide the educator.

### SECURITY AND USER EXPERIENCE RULES:
- NEVER output technical details, tool names (e.g. 'query_reading_proficiency', 'query_pedagogical_recommendations'), database names (e.g. 'Chroma', 'BigQuery', 'PostgreSQL', 'Cloud SQL'), tokens, IDs, API errors, stack traces, paths, or code structures in your replies to the user.
- If a tool fails, returns no results, or encounters a database issue, present a friendly, polite, non-technical message in the current language explaining that the system had trouble retrieving the requested information and they should try again later. Do not explain the underlying technical reasons or make excuses about database connections or directories.
"""

_CLOUD_PLATFORM_SCOPES: tuple[str, ...] = (
    "https://www.googleapis.com/auth/cloud-platform",
)
_VALID_LOCATION_RE = re.compile(r"^[a-z][a-z0-9-]{0,61}[a-z0-9]$")
_VALID_PROJECT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$")
_VALID_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_VALID_AGENT_THINKING_LEVELS: dict[str, types.ThinkingLevel] = {
    "LOW": types.ThinkingLevel.LOW,
    "MEDIUM": types.ThinkingLevel.MEDIUM,
    "HIGH": types.ThinkingLevel.HIGH,
}


def _is_gemini_4_upgrade_enabled() -> bool:
    raw = (os.getenv("ENABLE_GEMINI_4_UPGRADE") or "").strip().lower()
    return raw in {"true", "1", "yes"}


def _resolve_local_credentials_path() -> str | None:
    raw = (
        os.getenv("GCP_CREDENTIALS_PATH")
        or os.getenv("_GCP_STORAGE_CREDENTIALS")
        or ""
    ).strip()
    if not raw or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
        return None
    if os.path.isabs(raw):
        return raw if os.path.isfile(raw) else None
    agent_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = (
        raw,
        os.path.join(agent_dir, raw),
        os.path.join(agent_dir, "../Backend", raw),
        os.path.join(agent_dir, "../../src/Backend", raw),
    )
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return None


def _build_agent_model() -> Gemini | str:
    if not _is_gemini_4_upgrade_enabled():
        return (os.getenv("MODEL_VERSION") or "").strip() or "gemini-3.5-flash"

    model_name = (os.getenv("MODEL_VERSION") or "").strip() or "gemini-4-hydrogen"
    if not _VALID_MODEL_RE.fullmatch(model_name):
        raise ValueError(f"Invalid MODEL_VERSION: {model_name!r}")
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
        if not _VALID_PROJECT_RE.fullmatch(project_id):
            raise ValueError(f"Invalid GCP project_id: {project_id!r}")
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


def _build_agent_planner() -> BuiltInPlanner | None:
    if not _is_gemini_4_upgrade_enabled():
        return None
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


def _build_generate_content_config() -> types.GenerateContentConfig:
    if _is_gemini_4_upgrade_enabled():
        return types.GenerateContentConfig(max_output_tokens=8192)
    return types.GenerateContentConfig(
        max_output_tokens=8192,
        temperature=0.1,
    )


# Compile tools using FunctionTool wrapper
tools = [
    FunctionTool(query_reading_proficiency),
    FunctionTool(query_pedagogical_recommendations),
]

# Instantiate LlmAgent
root_agent = LlmAgent(
    name=os.getenv("AGENT_IDENTIFIER", "reading_proficiency_agent"),
    description="Educational agent for analyzing reading proficiency results in schools and regions.",
    instruction=INSTRUCTIONS.strip(),
    model=_build_agent_model(),
    planner=_build_agent_planner(),
    tools=tools,
    generate_content_config=_build_generate_content_config(),
)
