"""Pure domain rules for CAED- and rubric-aligned Pedagogical Intervention Plans."""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import math
import re
import typing
import unicodedata

from api import models
from api.domain import dashboard as dashboard_domain
from api.domain.pedagogical_rubrics import PedagogicalRubricData, SupportedLanguage
from api.helpers import prompt_safety

# Operational bounds (aligned with spec-pedagogical-intervention-plans.md)
DEFAULT_COOLDOWN_SECONDS: int = 45
MAX_COOLDOWN_SECONDS: int = 300
DEFAULT_LOCK_STALE_SECONDS: int = 180
DEFAULT_VERTEX_TIMEOUT_SECONDS: int = 55
EMBED_QUERY_TIMEOUT_SECONDS: int = 10
DISCOVERY_ENGINE_TIMEOUT_SECONDS: int = 8

MAX_EXAMS_FOR_DEFICIT: int = 5
MAX_ERROR_SAMPLES: int = 12
MAX_ERROR_TEXT_CHARS: int = 300

CHUNK_SIZE_CHARS: int = 1200
CHUNK_OVERLAP_CHARS: int = 150
MAX_CHUNKS_PER_KB_FILE: int = 120
MAX_EMBEDDED_CHUNKS_PER_KB_FILE: int = 60
MAX_LEGACY_FILES_FALLBACK: int = 10
MAX_LEGACY_TRANSCRIPTION_CHARS: int = 50_000

LEXICAL_CANDIDATE_CAP: int = 30
MAX_KB_CHUNKS_IN_PROMPT: int = 8
MAX_KB_CHUNKS_PER_FILE: int = 3
MAX_KB_CONTEXT_CHARS: int = 12_000
MAX_QUOTE_CHARS: int = 320
MAX_OUTPUT_TOKENS: int = 8192

MIN_LEXICAL_RELEVANCE: float = 0.15
MIN_HYBRID_RELEVANCE: float = 0.45

GroundingStatus = typing.Literal["grounded", "partial", "ungrounded_fallback"]

_TOKEN_RE = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ]+", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")
_PUNCT_FOLD_RE = re.compile(r"[^0-9a-z\s]+")

_STOPWORDS: frozenset[str] = frozenset(
    {
        # pt-BR
        "a",
        "ao",
        "as",
        "com",
        "como",
        "da",
        "das",
        "de",
        "do",
        "dos",
        "e",
        "em",
        "na",
        "nas",
        "no",
        "nos",
        "o",
        "os",
        "ou",
        "para",
        "por",
        "que",
        "se",
        "sem",
        "um",
        "uma",
        # en-US
        "and",
        "are",
        "for",
        "from",
        "has",
        "in",
        "is",
        "of",
        "on",
        "or",
        "the",
        "to",
        "with",
        # es-ES
        "con",
        "del",
        "el",
        "en",
        "la",
        "las",
        "los",
        "sin",
        "un",
        "una",
        "y",
    }
)

_GRADE_ALIASES: dict[str, models.Grades] = {
    "3ª ano": models.Grades.THIRD_FUND,
    "3a ano": models.Grades.THIRD_FUND,
}

_CANONICAL_GRADES_BY_FOLDED: dict[str, models.Grades] = {
    grade.value.strip().lower(): grade for grade in models.Grades
}


@dataclasses.dataclass(frozen=True)
class CaedTierDescriptor:
    """Canonical CAED/UFJF Reading Fluency proficiency descriptor."""

    rating_label: str
    caed_tier_code: str
    next_target_tier: str
    official_descriptor: str
    core_pedagogical_focus: str
    progression_criteria: str
    search_keywords: tuple[str, ...]


CAED_MATRIX: dict[str, CaedTierDescriptor] = {
    models.UserRating.PRE_READER_ONE.value: CaedTierDescriptor(
        rating_label=models.UserRating.PRE_READER_ONE.value,
        caed_tier_code="PRE_READER_1",
        next_target_tier=models.UserRating.PRE_READER_TWO.value,
        official_descriptor=(
            "CAED Pré-leitor Nível 1: Não realiza a leitura do item/texto proposto, "
            "ou reconhece apenas letras isoladas sem associá-las à pauta sonora "
            "(ausência de correspondência grafema-fonema)."
        ),
        core_pedagogical_focus=(
            "Consciência fonológica inicial, reconhecimento do alfabeto e "
            "correspondência grafema-fonema (associação letra-som)."
        ),
        progression_criteria=(
            "Reconhecer e nomear letras com associação sonora inicial para "
            "avançar ao Nível 2 (Pré-leitor 2)."
        ),
        search_keywords=(
            "consciência fonológica",
            "consciência fonêmica",
            "alfabeto",
            "grafema",
            "fonema",
            "pré-leitor",
            "phonemic awareness",
            "letter sound",
        ),
    ),
    models.UserRating.PRE_READER_TWO.value: CaedTierDescriptor(
        rating_label=models.UserRating.PRE_READER_TWO.value,
        caed_tier_code="PRE_READER_2",
        next_target_tier=models.UserRating.PRE_READER_THREE.value,
        official_descriptor=(
            "CAED Pré-leitor Nível 2: Nomeia letras isoladas e realiza leitura "
            "soletrada sem conseguir fundir grafemas em sílabas ou palavras."
        ),
        core_pedagogical_focus=(
            "Fusão fonêmica, formação de sílabas canônicas (CV) e "
            "transição da soletração para a decodificação silábica."
        ),
        progression_criteria=(
            "Fundir consoantes e vogais em sílabas simples (CV) de forma "
            "consistente para avançar ao Nível 3 (Pré-leitor 3)."
        ),
        search_keywords=(
            "soletração",
            "consciência fonêmica",
            "sílabas simples",
            "grafema-fonema",
            "pré-leitor",
            "blending",
            "phonics",
        ),
    ),
    models.UserRating.PRE_READER_THREE.value: CaedTierDescriptor(
        rating_label=models.UserRating.PRE_READER_THREE.value,
        caed_tier_code="PRE_READER_3",
        next_target_tier=models.UserRating.PRE_READER_FOUR.value,
        official_descriptor=(
            "CAED Pré-leitor Nível 3: Lê de maneira estritamente silabada, "
            "com pausas longas e alto esforço de decodificação, sem integrar "
            "a palavra como unidade lexical."
        ),
        core_pedagogical_focus=(
            "Síntese silábica, leitura global de palavras dissílabas e "
            "trissílabas familiares e ampliação do repertório ortográfico."
        ),
        progression_criteria=(
            "Ler palavras familiares inteiras sem pausa entre sílabas "
            "(até 10 palavras corretas em 60s) para avançar ao Pré-leitor 4."
        ),
        search_keywords=(
            "silabação",
            "síntese silábica",
            "decodificação",
            "palavras simples",
            "pré-leitor",
            "syllabic synthesis",
            "decoding",
        ),
    ),
    models.UserRating.PRE_READER_FOUR.value: CaedTierDescriptor(
        rating_label=models.UserRating.PRE_READER_FOUR.value,
        caed_tier_code="PRE_READER_4",
        next_target_tier=models.UserRating.READER.value,
        official_descriptor=(
            "CAED Pré-leitor Nível 4: Lê corretamente um quantitativo restrito "
            "(até 10 palavras e/ou até 5 pseudopalavras em 60s), ainda com "
            "trocas, omissões, inserções de fonemas/sílabas ou alteração de tonicidade."
        ),
        core_pedagogical_focus=(
            "Consolidação da decodificação ortográfica, estruturas silábicas "
            "CVC/CCV/dígrafos, precisão e redução de trocas/omissões fonêmicas."
        ),
        progression_criteria=(
            "Ler 11 ou mais palavras simples e 6 ou mais palavras complexas/"
            "pseudopalavras corretamente em 60s para atingir Leitor Iniciante."
        ),
        search_keywords=(
            "decodificação",
            "automatização",
            "dígrafos",
            "encontros consonantais",
            "leitura de palavras",
            "word recognition",
            "orthographic",
        ),
    ),
    models.UserRating.READER.value: CaedTierDescriptor(
        rating_label=models.UserRating.READER.value,
        caed_tier_code="BEGINNER_READER",
        next_target_tier=models.UserRating.FLUENT.value,
        official_descriptor=(
            "CAED Leitor Iniciante: Apropriou-se do código alfabético (>= 11 palavras "
            "e >= 6 palavras complexas/pseudopalavras), mas ainda lê textos abaixo de "
            "65 palavras/minuto ou com precisão < 90%, demandando mediação em "
            "prosódia e estruturas complexas."
        ),
        core_pedagogical_focus=(
            "Automatização da leitura, fluência textual (ritmo, velocidade e "
            "prosódia), respeito à pontuação e compreensão literal/inferencial."
        ),
        progression_criteria=(
            "Ler > 65 palavras em texto narrativo em 60s com precisão >= 90%, "
            "entonação adequada e compreensão autônoma (Leitor Fluente)."
        ),
        search_keywords=(
            "fluência leitora",
            "prosódia",
            "automatização",
            "leitura em voz alta",
            "compreensão leitora",
            "reading fluency",
            "prosody",
        ),
    ),
    models.UserRating.FLUENT.value: CaedTierDescriptor(
        rating_label=models.UserRating.FLUENT.value,
        caed_tier_code="FLUENT_READER",
        next_target_tier=models.UserRating.FLUENT.value,
        official_descriptor=(
            "CAED Leitor Fluente: Lê > 65 palavras em 60s com precisão >= 90%, "
            "prosódia natural e automatização. Quando sinalizado, o foco concentra-se "
            "em compreensão inferencial, pensamento crítico, comunicação e "
            "conhecimento específico."
        ),
        core_pedagogical_focus=(
            "Compreensão leitora profunda (inferência, ideia central, relação "
            "causa-efeito), pensamento crítico, expressão oral e domínio temático."
        ),
        progression_criteria=(
            "Manter fluência consolidada (>= 90% precisão) e elevar acertos em "
            "compreensão e habilidades cognitivas acima da meta da rede."
        ),
        search_keywords=(
            "compreensão leitora",
            "inferência",
            "pensamento crítico",
            "interpretação de texto",
            "reading comprehension",
            "critical thinking",
        ),
    ),
    models.UserRating.NO_RATING.value: CaedTierDescriptor(
        rating_label=models.UserRating.NO_RATING.value,
        caed_tier_code="UNCLASSIFIED",
        next_target_tier=models.UserRating.READER.value,
        official_descriptor=(
            "Sem Classificação CAED: Ainda não há evidência suficiente de leitura "
            "oral classificada nos exames filtrados; recomenda-se diagnóstico oral "
            "guiado integrado às habilidades avaliadas."
        ),
        core_pedagogical_focus=(
            "Diagnóstico inicial de fluência leitora (palavras, pseudopalavras e "
            "texto) aliado ao reforço das habilidades de compreensão avaliadas."
        ),
        progression_criteria=(
            "Concluir avaliação diagnóstica completa de fluência oral e "
            "compreensão para estabelecer perfil CAED e metas de progressão."
        ),
        search_keywords=(
            "avaliação diagnóstica",
            "fluência leitora",
            "consciência fonológica",
            "compreensão leitora",
            "diagnostic reading",
        ),
    ),
}


def get_caed_context(rating_value: str | None) -> CaedTierDescriptor:
    """Resolve canonical CAED descriptor for a student's normalized rating."""
    normalized = dashboard_domain.normalize_reading_level(rating_value)
    return CAED_MATRIX.get(
        normalized, CAED_MATRIX[models.UserRating.NO_RATING.value]
    )


def resolve_grade_for_rubric(
    class_grade: str | None,
    exams: typing.Sequence[dict[str, typing.Any]],
) -> models.Grades | None:
    """Safely map free-form BigQuery grade strings to canonical models.Grades."""
    candidates: list[str] = []
    if class_grade:
        candidates.append(str(class_grade))
    for exam in exams:
        eg = exam.get("exam_grade")
        if eg:
            candidates.append(str(eg))

    for raw in candidates:
        cleaned = raw.strip()
        if not cleaned or cleaned.lower() == "none":
            continue
        folded = cleaned.lower()
        if folded in _GRADE_ALIASES:
            return _GRADE_ALIASES[folded]
        if folded in _CANONICAL_GRADES_BY_FOLDED:
            return _CANONICAL_GRADES_BY_FOLDED[folded]
    return None


def compute_scope_key(scope: dashboard_domain.DashboardAccessScope) -> str:
    """Return deterministic RBAC isolation key preventing cross-scope plan leaks."""
    if scope.role_view == "admin":
        return "admin"
    orgs = sorted(
        {
            str(o).strip().lower()
            for o in (
                scope.rbac_organizations
                if scope.rbac_organizations is not None
                else (scope.allowed_organizations or [])
            )
            if o
        }
    )
    groups = sorted(
        {
            str(g).strip().lower()
            for g in (
                scope.rbac_groups
                if scope.rbac_groups is not None
                else (scope.allowed_groups or [])
            )
            if g
        }
    )
    payload = f"{scope.role_view}|orgs:{','.join(orgs)}|groups:{','.join(groups)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:48]


def filters_to_snapshot(
    filters: dashboard_domain.DashboardFilters,
) -> dict[str, str | None]:
    """Serialize active intervention-plan filter scope into a stable JSON dict."""
    return {
        "exam_id": str(filters.exam_id) if filters.exam_id else None,
        "start_date": filters.start_date.isoformat() if filters.start_date else None,
        "end_date": filters.end_date.isoformat() if filters.end_date else None,
    }


def has_filter_mismatch(
    plan_filter_snapshot: dict[str, typing.Any] | None,
    active_filters: dashboard_domain.DashboardFilters,
) -> bool:
    """Return True if active request filters differ from the saved plan snapshot."""
    saved = plan_filter_snapshot or {}
    current = filters_to_snapshot(active_filters)
    return any(
        (saved.get(k) or None) != (current.get(k) or None)
        for k in ("exam_id", "start_date", "end_date")
    )


@dataclasses.dataclass(frozen=True)
class StudentDeficitProfile:
    """Strictly PII-free deterministic deficit profile assembled from analytics."""

    caed_tier: str
    class_grade: str | None
    fluency_pct: float | None
    comprehension_pct: float | None
    intervention_reasons: tuple[str, ...]
    skill_scores: tuple[dict[str, typing.Any], ...]
    error_samples: tuple[dict[str, typing.Any], ...]
    exams_analyzed_count: int
    latest_assessment_at: str | None
    curriculum_reference: str | None
    reading_stage: str | None
    language: SupportedLanguage

    def to_snapshot(self) -> dict[str, typing.Any]:
        """Persistable, PII-free snapshot stored in student_intervention_plans."""
        return {
            "caed_tier": self.caed_tier,
            "class_grade": self.class_grade,
            "fluency_pct": self.fluency_pct,
            "comprehension_pct": self.comprehension_pct,
            "intervention_reasons": list(self.intervention_reasons),
            "skill_scores": list(self.skill_scores),
            "exams_analyzed_count": self.exams_analyzed_count,
            "latest_assessment_at": self.latest_assessment_at,
            "curriculum_reference": self.curriculum_reference,
            "reading_stage": self.reading_stage,
        }

    def to_prompt_text(self) -> str:
        """Format PII-free structured deficit evidence for XML-wrapped Gemini prompt."""
        lines: list[str] = [
            f"CAED Reading Tier: {self.caed_tier}",
            f"Grade Level: {self.class_grade or 'Not specified'}",
            (
                f"Oral Reading Fluency: {self.fluency_pct:.1f}%"
                if self.fluency_pct is not None
                else "Oral Reading Fluency: N/A"
            ),
            (
                f"Comprehension & Skills: {self.comprehension_pct:.1f}%"
                if self.comprehension_pct is not None
                else "Comprehension & Skills: N/A"
            ),
            (
                f"Intervention Triggers: {', '.join(self.intervention_reasons)}"
                if self.intervention_reasons
                else "Intervention Triggers: none (preventive/enrichment review)"
            ),
            f"Exams Analyzed: {self.exams_analyzed_count}",
        ]
        if self.skill_scores:
            lines.append("Skill Breakdown:")
            for sk in self.skill_scores:
                score = sk.get("score_pct")
                score_str = f"{float(score):.1f}%" if score is not None else "N/A"
                lines.append(
                    f"  - {sk.get('skill')}: {score_str} "
                    f"(assessed={sk.get('assessed_count', 0)})"
                )
        if self.error_samples:
            lines.append("Observed Error Patterns (anonymized samples):")
            for sample in self.error_samples:
                q_type = sample.get("question_type", "unknown")
                if sample.get("kind") == "fluency":
                    missed = ", ".join(sample.get("missed_words") or [])
                    spoken = sample.get("spoken_excerpt") or ""
                    lines.append(
                        f"  - [{q_type}] hits={sample.get('hits')}/"
                        f"{sample.get('total_words')} "
                        f"({sample.get('fluency_pct')}%) | "
                        f"missed_words=[{missed}] | spoken='{spoken}'"
                    )
                else:
                    lines.append(
                        f"  - [{q_type}] correct={sample.get('ai_is_correct')} | "
                        f"response='{sample.get('response_excerpt', '')}' | "
                        f"feedback='{sample.get('ai_feedback', '')}'"
                    )
        return "\n".join(lines)


def _compute_missed_words(
    expected_words: list[str], spoken_words: list[str], *, limit: int = 12
) -> list[str]:
    spoken_folded = {_fold_text(w) for w in spoken_words if str(w).strip()}
    missed: list[str] = []
    seen: set[str] = set()
    for word in expected_words:
        cleaned = str(word).strip()
        folded = _fold_text(cleaned)
        if cleaned and folded and folded not in spoken_folded and folded not in seen:
            seen.add(folded)
            missed.append(cleaned)
            if len(missed) >= limit:
                break
    return missed


def _sanitize_student_excerpt(raw: str, *, max_length: int) -> str:
    cleaned = prompt_safety.strip_control_and_invisible(raw).strip()
    if not cleaned:
        return ""
    if prompt_safety.detect_prompt_injection(cleaned):
        return "[redacted]"
    return cleaned[:max_length]


def build_deficit_profile(
    detail: dict[str, typing.Any],
    rubric: PedagogicalRubricData | None,
    language: SupportedLanguage,
) -> StudentDeficitProfile:
    """Deterministically build a strictly PII-free StudentDeficitProfile."""
    student = detail.get("student") or {}
    exams: list[dict[str, typing.Any]] = list(detail.get("exams") or [])
    recent_exams = exams[:MAX_EXAMS_FOR_DEFICIT]

    caed_tier = dashboard_domain.normalize_reading_level(
        student.get("latest_rating")
    )
    raw_grade = student.get("class_grade")
    class_grade = (
        str(raw_grade).strip()
        if raw_grade and str(raw_grade).strip().lower() != "none"
        else None
    )
    if not class_grade and recent_exams:
        eg = recent_exams[0].get("exam_grade")
        if eg and str(eg).strip().lower() != "none":
            class_grade = str(eg).strip()

    fluency_raw = student.get("fluency_pct")
    comp_raw = student.get("comprehension_pct")
    fluency_pct = round(float(fluency_raw), 1) if fluency_raw is not None else None
    comp_pct = round(float(comp_raw), 1) if comp_raw is not None else None

    reasons = tuple(str(r) for r in (student.get("intervention_reasons") or []))
    skills = tuple(
        {
            "skill": str(s.get("skill_key") or s.get("skill") or ""),
            "score_pct": (
                round(float(s["score_pct"]), 1)
                if s.get("score_pct") is not None
                else None
            ),
            "assessed_count": int(
                s["question_count"]
                if s.get("question_count") is not None
                else (s.get("assessed_count") or 0)
            ),
        }
        for s in (detail.get("skills") or [])
    )

    fluency_samples: list[tuple[float, dict[str, typing.Any]]] = []
    comp_samples: list[dict[str, typing.Any]] = []
    for exam in recent_exams:
        for q in exam.get("questions") or []:
            raw_q_type = q.get("question_type")
            if dashboard_domain.is_fluency_question_type(raw_q_type):
                q_type = str(raw_q_type or "fluency")
                q_fluency = q.get("fluency_pct")
                hits = q.get("hits")
                total = q.get("total_words")
                expected_words = [
                    str(w) for w in (q.get("question_words") or []) if str(w).strip()
                ]
                spoken_words = [
                    str(w) for w in (q.get("response_words") or []) if str(w).strip()
                ]
                if not spoken_words and q.get("response_text"):
                    spoken_words = str(q["response_text"]).split()
                missed = _compute_missed_words(expected_words, spoken_words)
                spoken_excerpt = _sanitize_student_excerpt(
                    " ".join(spoken_words), max_length=MAX_ERROR_TEXT_CHARS
                )
                pct_val = float(q_fluency) if q_fluency is not None else 0.0
                if pct_val < 90.0 or missed:
                    fluency_samples.append(
                        (
                            pct_val,
                            {
                                "kind": "fluency",
                                "question_type": q_type,
                                "hits": hits,
                                "total_words": total,
                                "fluency_pct": round(pct_val, 1),
                                "missed_words": missed,
                                "spoken_excerpt": spoken_excerpt,
                            },
                        )
                    )
            elif q.get("ai_is_correct") is False:
                q_type = str(raw_q_type or "")
                resp_excerpt = _sanitize_student_excerpt(
                    str(q.get("response_text") or ""),
                    max_length=MAX_ERROR_TEXT_CHARS,
                )
                feedback_excerpt = _sanitize_student_excerpt(
                    str(q.get("ai_feedback") or ""),
                    max_length=MAX_ERROR_TEXT_CHARS,
                )
                comp_samples.append(
                    {
                        "kind": "comprehension",
                        "question_type": q_type,
                        "ai_is_correct": False,
                        "response_excerpt": resp_excerpt,
                        "ai_feedback": feedback_excerpt,
                    }
                )

    fluency_samples.sort(key=lambda item: item[0])
    # Interleave up to half fluency + half comprehension within MAX_ERROR_SAMPLES
    max_fluency = MAX_ERROR_SAMPLES // 2
    chosen_fluency = [item[1] for item in fluency_samples[:max_fluency]]
    remaining = MAX_ERROR_SAMPLES - len(chosen_fluency)
    chosen_comp = comp_samples[:remaining]
    if len(chosen_fluency) + len(chosen_comp) < MAX_ERROR_SAMPLES:
        extra_needed = MAX_ERROR_SAMPLES - (len(chosen_fluency) + len(chosen_comp))
        chosen_fluency.extend(
            item[1]
            for item in fluency_samples[max_fluency : max_fluency + extra_needed]
        )

    latest_activity = student.get("latest_activity")
    latest_iso = (
        latest_activity.isoformat()
        if isinstance(latest_activity, datetime.datetime)
        else (str(latest_activity) if latest_activity else None)
    )

    return StudentDeficitProfile(
        caed_tier=caed_tier,
        class_grade=class_grade,
        fluency_pct=fluency_pct,
        comprehension_pct=comp_pct,
        intervention_reasons=reasons,
        skill_scores=skills,
        error_samples=tuple(chosen_fluency + chosen_comp),
        exams_analyzed_count=len(recent_exams),
        latest_assessment_at=latest_iso,
        curriculum_reference=rubric.curriculum_reference if rubric else None,
        reading_stage=rubric.reading_stage if rubric else None,
        language=language,
    )


# ---------------------------------------------------------------------------
# Knowledge Base Chunking, Lexical & Hybrid Scoring
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class KbChunkDraft:
    """Chunk produced by page-aware PDF extraction or legacy text chunking."""

    chunk_index: int
    page_number: int | None
    excerpt_locator: str
    content: str


@dataclasses.dataclass(frozen=True)
class RetrievedKbChunk:
    """Authoritative KB chunk candidate passed into Gemini & citation verifier."""

    kb_file_id: str
    filename: str
    content_type: str
    page_number: int | None
    excerpt_locator: str
    content: str
    score: float


def _split_text_windows(
    text: str,
    *,
    chunk_size: int = CHUNK_SIZE_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[str]:
    cleaned = _WHITESPACE_RE.sub(" ", text.replace("\x00", " ")).strip()
    if not cleaned:
        return []
    windows: list[str] = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(cleaned):
        end = min(start + chunk_size, len(cleaned))
        segment = cleaned[start:end].strip()
        if segment:
            windows.append(segment)
        if end >= len(cleaned):
            break
        start += step
    return windows


def chunk_kb_pages(
    pages: typing.Sequence[tuple[int, str]],
    *,
    max_chunks: int = MAX_CHUNKS_PER_KB_FILE,
    chunk_size: int = CHUNK_SIZE_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[KbChunkDraft]:
    """Chunk page-numbered PDF text while preserving 1-based page numbers."""
    drafts: list[KbChunkDraft] = []
    idx = 0
    for page_num, page_text in pages:
        for window in _split_text_windows(
            page_text, chunk_size=chunk_size, overlap=overlap
        ):
            if idx >= max_chunks:
                return drafts
            drafts.append(
                KbChunkDraft(
                    chunk_index=idx,
                    page_number=page_num,
                    excerpt_locator=f"Page {page_num}",
                    content=window,
                )
            )
            idx += 1
    return drafts


def chunk_kb_legacy_text(
    text: str,
    *,
    max_chunks: int = MAX_CHUNKS_PER_KB_FILE,
    chunk_size: int = CHUNK_SIZE_CHARS,
    overlap: int = CHUNK_OVERLAP_CHARS,
) -> list[KbChunkDraft]:
    """Chunk unpaged legacy KB transcription with Section N locators."""
    trimmed = text[:MAX_LEGACY_TRANSCRIPTION_CHARS]
    drafts: list[KbChunkDraft] = []
    for idx, window in enumerate(
        _split_text_windows(trimmed, chunk_size=chunk_size, overlap=overlap)[
            :max_chunks
        ]
    ):
        drafts.append(
            KbChunkDraft(
                chunk_index=idx,
                page_number=None,
                excerpt_locator=f"Section {idx + 1}",
                content=window,
            )
        )
    return drafts


def _fold_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_marks = "".join(
        ch for ch in decomposed if not unicodedata.combining(ch)
    )
    return _WHITESPACE_RE.sub(" ", _PUNCT_FOLD_RE.sub(" ", without_marks)).strip()


_REASON_KEYWORDS: dict[str, tuple[str, ...]] = {
    "fluency": ("fluência", "decodificação", "palavras", "fluency"),
    "comprehension": ("compreensão", "texto", "interpretação", "comprehension"),
    "pre_reader": ("alfabetização", "fonológica", "silábica", "phonics"),
}

_SKILL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "critical_thinking": ("lógico", "inferência", "crítico"),
    "communication_problem_solving": ("oralidade", "comunicação", "argumentação"),
    "specific_knowledge": ("vocabulário", "conceitos", "conhecimento"),
}


def extract_search_keywords(
    profile: StudentDeficitProfile,
    caed: CaedTierDescriptor,
    *,
    max_tokens: int = 16,
) -> list[str]:
    """Extract deterministic, sanitized keywords for PostgreSQL 'simple' FTS."""
    raw_phrases: list[str] = [
        *caed.search_keywords,
        caed.core_pedagogical_focus,
    ]
    if profile.reading_stage:
        raw_phrases.append(profile.reading_stage)
    for reason in profile.intervention_reasons:
        raw_phrases.extend(_REASON_KEYWORDS.get(reason, ()))
    for sk in profile.skill_scores:
        score = sk.get("score_pct")
        if score is not None and float(score) < 70.0:
            raw_phrases.extend(_SKILL_KEYWORDS.get(str(sk.get("skill") or ""), ()))

    tokens: list[str] = []
    seen: set[str] = set()
    for phrase in raw_phrases:
        for match in _TOKEN_RE.findall(phrase.lower()):
            for candidate in (match, _fold_text(match)):
                if (
                    candidate
                    and len(candidate) >= 3
                    and candidate not in _STOPWORDS
                    and candidate not in seen
                ):
                    seen.add(candidate)
                    tokens.append(candidate)
                    if len(tokens) >= max_tokens:
                        return tokens
    return tokens


def build_simple_or_tsquery(terms: typing.Sequence[str]) -> str:
    """Build a safe OR-joined PostgreSQL to_tsquery('simple', ...) string."""
    safe_tokens: list[str] = []
    seen: set[str] = set()
    for term in terms:
        for tok in _TOKEN_RE.findall(str(term).lower()):
            if len(tok) < 2 or tok in _STOPWORDS or tok in seen:
                continue
            seen.add(tok)
            safe_tokens.append(tok)
            if len(safe_tokens) >= 24:
                break
        if len(safe_tokens) >= 24:
            break
    return " | ".join(safe_tokens)


def score_lexical_overlap(
    keywords: typing.Sequence[str], content: str
) -> float:
    """Compute bounded [0.0, 1.0] absolute lexical overlap without min-max inflation."""
    if not keywords or not content:
        return 0.0
    content_tokens = set(_fold_text(content).split())
    if not content_tokens:
        return 0.0
    folded_keywords = {
        tok
        for kw in keywords
        for tok in _fold_text(str(kw)).split()
        if len(tok) >= 3 and tok not in _STOPWORDS
    }
    if not folded_keywords:
        return 0.0
    matched = sum(1 for kw in folded_keywords if kw in content_tokens)
    denom = min(len(folded_keywords), 6)
    return min(1.0, matched / max(1, denom))


def cosine_similarity(
    vec_a: typing.Sequence[float], vec_b: typing.Sequence[float]
) -> float:
    """Compute bounded [0.0, 1.0] cosine similarity for two float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=False))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    sim = dot / (norm_a * norm_b)
    return max(0.0, min(1.0, sim))


def fuse_hybrid_score(
    *,
    lexical_score: float,
    query_embedding: typing.Sequence[float] | None,
    chunk_embedding: typing.Sequence[float] | None,
    chunk_embedding_model: str | None,
    active_embedding_model: str | None,
) -> float:
    """Fuse lexical + semantic scores only when embedding models match."""
    bounded_lex = max(0.0, min(1.0, float(lexical_score)))
    if (
        query_embedding
        and chunk_embedding
        and chunk_embedding_model
        and active_embedding_model
        and chunk_embedding_model.strip() == active_embedding_model.strip()
        and len(query_embedding) == len(chunk_embedding)
    ):
        sem = cosine_similarity(query_embedding, chunk_embedding)
        return round(0.45 * bounded_lex + 0.55 * sem, 4)
    return round(bounded_lex, 4)


def select_diverse_kb_chunks(
    scored_chunks: typing.Sequence[RetrievedKbChunk],
    *,
    has_semantic: bool = False,
) -> list[RetrievedKbChunk]:
    """Select top diverse KB chunks within prompt count, per-file, and char caps."""
    min_score = MIN_HYBRID_RELEVANCE if has_semantic else MIN_LEXICAL_RELEVANCE
    ranked = sorted(scored_chunks, key=lambda c: c.score, reverse=True)
    selected: list[RetrievedKbChunk] = []
    per_file_counts: dict[str, int] = {}
    total_chars = 0
    for chunk in ranked:
        if chunk.score < min_score:
            continue
        if len(selected) >= MAX_KB_CHUNKS_IN_PROMPT:
            break
        if per_file_counts.get(chunk.kb_file_id, 0) >= MAX_KB_CHUNKS_PER_FILE:
            continue
        if total_chars + len(chunk.content) > MAX_KB_CONTEXT_CHARS and selected:
            continue
        selected.append(chunk)
        per_file_counts[chunk.kb_file_id] = (
            per_file_counts.get(chunk.kb_file_id, 0) + 1
        )
        total_chars += len(chunk.content)
    return selected


# ---------------------------------------------------------------------------
# Strict Server-Side Citation Verification & Recursive Output Sanitization
# ---------------------------------------------------------------------------


def _quote_matches_content(quote: str, content: str) -> bool:
    folded_q = _fold_text(quote)
    folded_c = _fold_text(content)
    if not folded_q or not folded_c or len(folded_q) < 8:
        return False
    if folded_q in folded_c:
        return True
    q_tokens = folded_q.split()
    c_tokens = folded_c.split()
    if len(q_tokens) < 3 or not c_tokens:
        return False
    # Check >= 80% token overlap within a sliding window of len(q_tokens) + 4
    window_size = min(len(c_tokens), len(q_tokens) + 4)
    q_set = set(q_tokens)
    threshold = max(2, math.ceil(len(q_set) * 0.8))
    for i in range(0, max(1, len(c_tokens) - window_size + 1)):
        window_set = set(c_tokens[i : i + window_size])
        if len(q_set.intersection(window_set)) >= threshold:
            return True
    return False


def _extract_fallback_excerpt(content: str, *, max_chars: int = MAX_QUOTE_CHARS) -> str:
    cleaned = _WHITESPACE_RE.sub(" ", content).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    cutoff = cleaned[: max_chars - 1].rsplit(" ", 1)[0]
    return f"{cutoff}…" if cutoff else cleaned[:max_chars]


def _sanitize_text_field(value: typing.Any, *, max_length: int = 1200) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    return prompt_safety.sanitize_feedback_text(raw, max_length=max_length)


def _verify_references(
    raw_refs: typing.Sequence[typing.Any],
    candidates_by_file: dict[str, list[RetrievedKbChunk]],
) -> tuple[list[dict[str, typing.Any]], dict[str, str], list[str]]:
    verified_refs: list[dict[str, typing.Any]] = []
    old_to_new_ref_id: dict[str, str] = {}
    cited_file_ids: list[str] = []
    seen_file_ids: set[str] = set()
    seen_ref_keys: dict[tuple[str, str, str], str] = {}

    for raw_ref in list(raw_refs)[:16]:
        if len(verified_refs) >= MAX_KB_CHUNKS_IN_PROMPT:
            break
        if not isinstance(raw_ref, dict):
            continue
        kb_file_id = str(raw_ref.get("kb_file_id") or "").strip()
        if kb_file_id not in candidates_by_file:
            continue
        file_chunks = candidates_by_file[kb_file_id]
        raw_quote = str(raw_ref.get("verbatim_quote") or "").strip()[
            : MAX_QUOTE_CHARS * 2
        ]

        matched_chunk = next(
            (ch for ch in file_chunks if _quote_matches_content(raw_quote, ch.content)),
            None,
        )
        if matched_chunk is not None:
            verified_quote = _sanitize_text_field(
                raw_quote, max_length=MAX_QUOTE_CHARS
            )
        else:
            matched_chunk = max(file_chunks, key=lambda c: c.score)
            verified_quote = _sanitize_text_field(
                _extract_fallback_excerpt(matched_chunk.content),
                max_length=MAX_QUOTE_CHARS,
            )
        if not verified_quote:
            continue

        old_ref_id = str(raw_ref.get("ref_id") or "").strip()
        dedup_key = (
            matched_chunk.kb_file_id,
            matched_chunk.excerpt_locator,
            verified_quote,
        )
        if dedup_key in seen_ref_keys:
            if old_ref_id:
                old_to_new_ref_id[old_ref_id] = seen_ref_keys[dedup_key]
            continue

        new_ref_id = f"REF-{len(verified_refs) + 1}"
        seen_ref_keys[dedup_key] = new_ref_id
        if old_ref_id:
            old_to_new_ref_id[old_ref_id] = new_ref_id

        verified_refs.append(
            {
                "ref_id": new_ref_id,
                "kb_file_id": matched_chunk.kb_file_id,
                "filename": matched_chunk.filename,
                "content_type": matched_chunk.content_type,
                "page_number": matched_chunk.page_number,
                "excerpt_locator": matched_chunk.excerpt_locator,
                "verbatim_quote": verified_quote,
                "relevance_note": _sanitize_text_field(
                    raw_ref.get("relevance_note"), max_length=400
                ),
            }
        )
        if matched_chunk.kb_file_id not in seen_file_ids:
            seen_file_ids.add(matched_chunk.kb_file_id)
            cited_file_ids.append(matched_chunk.kb_file_id)

    return verified_refs, old_to_new_ref_id, cited_file_ids


def _sanitize_activities(
    raw_activities: typing.Sequence[typing.Any],
    old_to_new_ref_id: dict[str, str],
    valid_ref_ids: set[str],
) -> tuple[list[dict[str, typing.Any]], int]:
    activities: list[dict[str, typing.Any]] = []
    kb_grounded_count = 0
    for act in list(raw_activities)[:6]:
        if not isinstance(act, dict):
            continue
        remapped_refs: list[str] = []
        for raw_cid in list(act.get("citation_refs") or [])[:8]:
            cid_str = str(raw_cid).strip()
            mapped = old_to_new_ref_id.get(cid_str)
            if mapped and mapped in valid_ref_ids and mapped not in remapped_refs:
                remapped_refs.append(mapped)

        grounding_source = (
            "knowledge_base" if remapped_refs else "general_framework"
        )
        if remapped_refs:
            kb_grounded_count += 1

        steps = [
            _sanitize_text_field(s, max_length=400)
            for s in (act.get("steps") or [])[:8]
            if str(s or "").strip()
        ]
        activities.append(
            {
                "title": _sanitize_text_field(act.get("title"), max_length=200),
                "objective": _sanitize_text_field(
                    act.get("objective"), max_length=500
                ),
                "steps": steps,
                "frequency_and_duration": _sanitize_text_field(
                    act.get("frequency_and_duration"), max_length=200
                ),
                "grouping_format": _sanitize_text_field(
                    act.get("grouping_format"), max_length=200
                ),
                "grounding_source": grounding_source,
                "citation_refs": remapped_refs,
            }
        )
    return activities, kb_grounded_count


def verify_and_finalize_plan(
    raw_plan: dict[str, typing.Any],
    candidates: typing.Sequence[RetrievedKbChunk],
) -> tuple[dict[str, typing.Any], GroundingStatus, list[str]]:
    """Sanitize LLM output, verify citations against KB chunks, and derive status."""
    candidates_by_file: dict[str, list[RetrievedKbChunk]] = {}
    for ch in candidates:
        candidates_by_file.setdefault(ch.kb_file_id, []).append(ch)

    verified_refs, old_to_new_ref_id, cited_file_ids = _verify_references(
        raw_plan.get("references") or [], candidates_by_file
    )
    valid_ref_ids = {r["ref_id"] for r in verified_refs}

    raw_diag = raw_plan.get("diagnostic_summary") or {}
    diag = {
        "current_caed_tier": _sanitize_text_field(
            raw_diag.get("current_caed_tier"), max_length=120
        ),
        "target_caed_tier": _sanitize_text_field(
            raw_diag.get("target_caed_tier"), max_length=120
        ),
        "curriculum_reference": _sanitize_text_field(
            raw_diag.get("curriculum_reference"), max_length=240
        ),
        "synthesis": _sanitize_text_field(raw_diag.get("synthesis"), max_length=1500),
        "priority_focus": _sanitize_text_field(
            raw_diag.get("priority_focus"), max_length=400
        ),
    }

    allowed_severities = {"high", "medium", "low"}
    deficits: list[dict[str, typing.Any]] = []
    for item in (raw_plan.get("mapped_deficits") or [])[:6]:
        if not isinstance(item, dict):
            continue
        sev = str(item.get("severity") or "medium").strip().lower()
        deficits.append(
            {
                "domain": _sanitize_text_field(item.get("domain"), max_length=100),
                "severity": sev if sev in allowed_severities else "medium",
                "description": _sanitize_text_field(
                    item.get("description"), max_length=600
                ),
                "observed_evidence": _sanitize_text_field(
                    item.get("observed_evidence"), max_length=600
                ),
            }
        )

    raw_approach = raw_plan.get("pedagogical_approach") or {}
    activities, kb_grounded_count = _sanitize_activities(
        raw_approach.get("activities") or [], old_to_new_ref_id, valid_ref_ids
    )
    approach = {
        "methodology_name": _sanitize_text_field(
            raw_approach.get("methodology_name"), max_length=240
        ),
        "rationale": _sanitize_text_field(
            raw_approach.get("rationale"), max_length=1200
        ),
        "activities": activities,
    }

    raw_reassess = raw_plan.get("reassessment_criteria") or {}
    checkpoints = [
        {
            "milestone": _sanitize_text_field(cp.get("milestone"), max_length=240),
            "observable_indicator": _sanitize_text_field(
                cp.get("observable_indicator"), max_length=400
            ),
            "target_threshold": _sanitize_text_field(
                cp.get("target_threshold"), max_length=240
            ),
        }
        for cp in (raw_reassess.get("checkpoints") or [])[:6]
        if isinstance(cp, dict)
    ]
    reassessment = {
        "recommended_timeframe": _sanitize_text_field(
            raw_reassess.get("recommended_timeframe"), max_length=200
        ),
        "checkpoints": checkpoints,
        "exit_criteria": _sanitize_text_field(
            raw_reassess.get("exit_criteria"), max_length=600
        ),
    }

    if not diag["synthesis"] or not any(
        act["title"] and act["objective"] for act in activities
    ):
        raise ValueError(
            "Intervention plan missing required content after sanitization."
        )

    if not verified_refs:
        grounding_status: GroundingStatus = "ungrounded_fallback"
    elif activities and kb_grounded_count == len(activities):
        grounding_status = "grounded"
    else:
        grounding_status = "partial"

    verified_plan: dict[str, typing.Any] = {
        "diagnostic_summary": diag,
        "mapped_deficits": deficits,
        "pedagogical_approach": approach,
        "reassessment_criteria": reassessment,
        "references": verified_refs,
    }
    return verified_plan, grounding_status, cited_file_ids


# ---------------------------------------------------------------------------
# OpenAPI 3.0 Subset Schema for Vertex AI Gemini Structured Output
# ---------------------------------------------------------------------------

INTERVENTION_PLAN_RESPONSE_SCHEMA: dict[str, typing.Any] = {
    "type": "OBJECT",
    "properties": {
        "diagnostic_summary": {
            "type": "OBJECT",
            "description": (
                "Concise pedagogical diagnosis aligned with CAED and rubric."
            ),
            "properties": {
                "current_caed_tier": {"type": "STRING"},
                "target_caed_tier": {"type": "STRING"},
                "curriculum_reference": {"type": "STRING"},
                "synthesis": {"type": "STRING"},
                "priority_focus": {"type": "STRING"},
            },
            "required": [
                "current_caed_tier",
                "target_caed_tier",
                "curriculum_reference",
                "synthesis",
                "priority_focus",
            ],
        },
        "mapped_deficits": {
            "type": "ARRAY",
            "description": "Prioritized specific deficits observed in student data.",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "domain": {"type": "STRING"},
                    "severity": {
                        "type": "STRING",
                        "enum": ["high", "medium", "low"],
                    },
                    "description": {"type": "STRING"},
                    "observed_evidence": {"type": "STRING"},
                },
                "required": [
                    "domain",
                    "severity",
                    "description",
                    "observed_evidence",
                ],
            },
        },
        "pedagogical_approach": {
            "type": "OBJECT",
            "description": "Recommended intervention methodology and activities.",
            "properties": {
                "methodology_name": {"type": "STRING"},
                "rationale": {"type": "STRING"},
                "activities": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "title": {"type": "STRING"},
                            "objective": {"type": "STRING"},
                            "steps": {
                                "type": "ARRAY",
                                "items": {"type": "STRING"},
                            },
                            "frequency_and_duration": {"type": "STRING"},
                            "grouping_format": {"type": "STRING"},
                            "grounding_source": {
                                "type": "STRING",
                                "enum": ["knowledge_base", "general_framework"],
                            },
                            "citation_refs": {
                                "type": "ARRAY",
                                "items": {"type": "STRING"},
                            },
                        },
                        "required": [
                            "title",
                            "objective",
                            "steps",
                            "frequency_and_duration",
                            "grouping_format",
                            "grounding_source",
                            "citation_refs",
                        ],
                    },
                },
            },
            "required": ["methodology_name", "rationale", "activities"],
        },
        "reassessment_criteria": {
            "type": "OBJECT",
            "description": (
                "Progress checkpoints and exit criteria for CAED advancement."
            ),
            "properties": {
                "recommended_timeframe": {"type": "STRING"},
                "checkpoints": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "milestone": {"type": "STRING"},
                            "observable_indicator": {"type": "STRING"},
                            "target_threshold": {"type": "STRING"},
                        },
                        "required": [
                            "milestone",
                            "observable_indicator",
                            "target_threshold",
                        ],
                    },
                },
                "exit_criteria": {"type": "STRING"},
            },
            "required": ["recommended_timeframe", "checkpoints", "exit_criteria"],
        },
        "references": {
            "type": "ARRAY",
            "description": (
                "Verified references strictly citing kb_file_id values provided in "
                "<knowledge_base_excerpts>. Empty array if no KB excerpts provided."
            ),
            "items": {
                "type": "OBJECT",
                "properties": {
                    "ref_id": {"type": "STRING"},
                    "kb_file_id": {"type": "STRING"},
                    "verbatim_quote": {"type": "STRING"},
                    "relevance_note": {"type": "STRING"},
                },
                "required": [
                    "ref_id",
                    "kb_file_id",
                    "verbatim_quote",
                    "relevance_note",
                ],
            },
        },
    },
    "required": [
        "diagnostic_summary",
        "mapped_deficits",
        "pedagogical_approach",
        "reassessment_criteria",
        "references",
    ],
}
