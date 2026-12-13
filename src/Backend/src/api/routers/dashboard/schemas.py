"""Pydantic v1 schemas for /api/v1/dashboard endpoints."""

from __future__ import annotations

import datetime
import typing
import uuid

import pydantic

from api.domain import dashboard as dashboard_domain


class DashboardSettingsResponse(pydantic.BaseModel):
    """Platform-wide KPI thresholds and (admin-only) last sync metadata."""

    fluency_target_pct: int
    fluency_intervention_pct: int
    comprehension_target_pct: int
    comprehension_intervention_pct: int
    intervention_reading_levels: list[str]
    updated_at: datetime.datetime | None = None
    last_sync_at: datetime.datetime | None = None
    last_sync_status: str | None = None
    last_sync_rows: int | None = None
    last_sync_error: str | None = None


class DashboardSettingsUpdate(pydantic.BaseModel):
    """Strict write schema for updating platform-wide KPI thresholds."""

    fluency_target_pct: int = pydantic.Field(..., ge=1, le=100)
    fluency_intervention_pct: int = pydantic.Field(..., ge=0, le=99)
    comprehension_target_pct: int = pydantic.Field(..., ge=1, le=100)
    comprehension_intervention_pct: int = pydantic.Field(..., ge=0, le=99)
    intervention_reading_levels: list[pydantic.constr(max_length=64)] = pydantic.Field(  # type: ignore[valid-type]
        ..., max_items=len(dashboard_domain.VALID_READING_LEVEL_VALUES)
    )

    class Config:
        extra = pydantic.Extra.forbid

    @pydantic.validator("intervention_reading_levels")
    @classmethod
    def validate_reading_levels(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        normalized: list[str] = []
        for item in value:
            if item not in dashboard_domain.VALID_READING_LEVEL_VALUES:
                raise ValueError("Invalid reading level.")
            if item not in seen:
                seen.add(item)
                normalized.append(item)
        return normalized

    @pydantic.root_validator
    @classmethod
    def validate_threshold_ordering(
        cls, values: dict[str, typing.Any]
    ) -> dict[str, typing.Any]:
        f_target = values.get("fluency_target_pct")
        f_interv = values.get("fluency_intervention_pct")
        if f_target is not None and f_interv is not None and f_interv >= f_target:
            raise ValueError(
                "fluency_intervention_pct must be less than fluency_target_pct."
            )
        c_target = values.get("comprehension_target_pct")
        c_interv = values.get("comprehension_intervention_pct")
        if c_target is not None and c_interv is not None and c_interv >= c_target:
            raise ValueError(
                "comprehension_intervention_pct must be strictly less than "
                "comprehension_target_pct."
            )
        return values


class DashboardKpis(pydantic.BaseModel):
    avg_fluency_pct: float | None = None
    avg_comprehension_pct: float | None = None
    students_assessed: int = 0
    classes_covered: int = 0
    exams_taken: int = 0
    predominant_rating: str | None = None


class ReadingLevelBucket(pydantic.BaseModel):
    level: str
    count: int
    percentage: float


class SkillBreakdownItem(pydantic.BaseModel):
    skill_key: str
    score_pct: float | None = None
    question_count: int = 0


class ProgressTimelinePoint(pydantic.BaseModel):
    exam_uuid: str
    exam_name: str
    date: str
    fluency_pct: float | None = None
    comprehension_pct: float | None = None
    students_count: int = 0


class InterventionStudentItem(pydantic.BaseModel):
    student_uuid: str
    student_name: str
    school_name: str
    class_name: str
    class_grade: str
    fluency_pct: float | None = None
    comprehension_pct: float | None = None
    latest_rating: str
    reasons: list[str]


class FilterOptionItem(pydantic.BaseModel):
    id: str
    name: str


class ClassFilterOptionItem(pydantic.BaseModel):
    id: str
    name: str
    grade: str
    school_id: str


class DashboardFilterOptions(pydantic.BaseModel):
    schools: list[FilterOptionItem] = pydantic.Field(default_factory=list)
    classes: list[ClassFilterOptionItem] = pydantic.Field(default_factory=list)
    grades: list[str] = pydantic.Field(default_factory=list)
    exams: list[FilterOptionItem] = pydantic.Field(default_factory=list)
    reading_levels: list[str] = pydantic.Field(default_factory=list)


class DashboardOverviewResponse(pydantic.BaseModel):
    role_view: typing.Literal["admin", "teacher", "student"]
    can_drill_down_full_result: bool = True
    kpi_settings: DashboardSettingsResponse
    kpis: DashboardKpis
    reading_level_distribution: list[ReadingLevelBucket]
    skills_breakdown: list[SkillBreakdownItem]
    progress_timeline: list[ProgressTimelinePoint]
    intervention_students: list[InterventionStudentItem]
    filter_options: DashboardFilterOptions


class DashboardStudentRow(pydantic.BaseModel):
    student_uuid: str
    student_name: str
    school_uuid: str
    school_name: str
    class_uuid: str
    class_name: str
    class_grade: str
    exams_taken: int
    fluency_pct: float | None = None
    comprehension_pct: float | None = None
    latest_rating: str
    latest_activity: datetime.datetime
    intervention_reasons: list[str]


class DashboardStudentsPageResponse(pydantic.BaseModel):
    items: list[DashboardStudentRow]
    total: int
    page: int
    page_size: int
    pages: int


class StudentQuestionDetailItem(pydantic.BaseModel):
    question_uuid: str
    question_name: str | None = None
    question_type: str | None = None
    response_timestamp: datetime.datetime
    hits: int | None = None
    total_words: int | None = None
    fluency_pct: float | None = None
    response_text: str | None = None
    ai_is_correct: bool | None = None
    ai_feedback: str | None = None


class StudentExamTimelineItem(pydantic.BaseModel):
    exam_uuid: str
    exam_name: str
    exam_grade: str
    completed_at: datetime.datetime
    exam_status: str
    has_full_result: bool = False
    reading_level: str
    fluency_pct: float | None = None
    comprehension_pct: float | None = None
    questions: list[StudentQuestionDetailItem]


class DashboardStudentDetailResponse(pydantic.BaseModel):
    can_drill_down_full_result: bool = True
    student: DashboardStudentRow | None = None
    skills: list[SkillBreakdownItem]
    exams: list[StudentExamTimelineItem]


class ExamCohortItem(pydantic.BaseModel):
    exam_uuid: str
    exam_name: str
    exam_grade: str
    students_assessed: int
    fluency_pct: float | None = None
    comprehension_pct: float | None = None


class ClassCohortItem(pydantic.BaseModel):
    class_uuid: str
    class_name: str
    class_grade: str
    school_name: str
    students_assessed: int
    exams_taken: int
    fluency_pct: float | None = None
    comprehension_pct: float | None = None


class SchoolCohortItem(pydantic.BaseModel):
    school_uuid: str
    school_name: str
    classes_count: int
    students_assessed: int
    exams_taken: int
    fluency_pct: float | None = None
    comprehension_pct: float | None = None


class DashboardExamsCohortsResponse(pydantic.BaseModel):
    exams: list[ExamCohortItem]
    classes: list[ClassCohortItem]
    schools: list[SchoolCohortItem]


class DashboardSyncResponse(pydantic.BaseModel):
    status: str
    synced_rows: int
    skipped_rows: int
    synced_at: datetime.datetime


class InterventionPlanGenerateRequest(pydantic.BaseModel):
    exam_id: uuid.UUID | None = None
    start_date: datetime.date | None = None
    end_date: datetime.date | None = None
    language: pydantic.constr(max_length=16) | None = None  # type: ignore[valid-type]

    class Config:
        extra = pydantic.Extra.forbid


class InterventionPlanDiagnosticSummary(pydantic.BaseModel):
    current_caed_tier: str
    target_caed_tier: str
    curriculum_reference: str
    synthesis: str
    priority_focus: str


class InterventionPlanMappedDeficit(pydantic.BaseModel):
    domain: str
    severity: str
    description: str
    observed_evidence: str


class InterventionPlanActivity(pydantic.BaseModel):
    title: str
    objective: str
    steps: list[str]
    frequency_and_duration: str
    grouping_format: str
    grounding_source: str
    citation_refs: list[str]


class InterventionPlanApproach(pydantic.BaseModel):
    methodology_name: str
    rationale: str
    activities: list[InterventionPlanActivity]


class InterventionPlanCheckpoint(pydantic.BaseModel):
    milestone: str
    observable_indicator: str
    target_threshold: str


class InterventionPlanReassessment(pydantic.BaseModel):
    recommended_timeframe: str
    checkpoints: list[InterventionPlanCheckpoint]
    exit_criteria: str


class InterventionPlanReference(pydantic.BaseModel):
    ref_id: str
    kb_file_id: str
    filename: str
    content_type: str
    page_number: int | None = None
    excerpt_locator: str
    verbatim_quote: str
    relevance_note: str


class InterventionPlanPayload(pydantic.BaseModel):
    diagnostic_summary: InterventionPlanDiagnosticSummary
    mapped_deficits: list[InterventionPlanMappedDeficit]
    pedagogical_approach: InterventionPlanApproach
    reassessment_criteria: InterventionPlanReassessment
    references: list[InterventionPlanReference]


class InterventionPlanDetail(pydantic.BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    language: str
    kb_grounding_status: str
    model_name: str
    filter_snapshot: dict[str, typing.Any]
    deficit_snapshot: dict[str, typing.Any]
    plan_payload: InterventionPlanPayload
    cited_kb_file_ids: list[str]
    created_at: datetime.datetime
    completed_at: datetime.datetime | None = None
    cooldown_remaining_seconds: int = 0


class InterventionPlanHistoryItem(pydantic.BaseModel):
    id: uuid.UUID
    created_at: datetime.datetime
    completed_at: datetime.datetime | None = None
    kb_grounding_status: str
    language: str
    model_name: str
    caed_tier: str | None = None
    filter_snapshot: dict[str, typing.Any]


class InterventionPlanResponse(pydantic.BaseModel):
    latest_plan: InterventionPlanDetail | None = None
    history: list[InterventionPlanHistoryItem]
    filter_mismatch: bool = False
    cooldown_remaining_seconds: int = 0


class EducatorKbFileViewResponse(pydantic.BaseModel):
    url: str
    filename: str
    content_type: str
