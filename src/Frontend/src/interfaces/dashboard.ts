export type TDashboardRoleView = 'admin' | 'teacher' | 'student';

export type TDashboardSortBy =
    | 'name'
    | 'fluency'
    | 'comprehension'
    | 'exams'
    | 'latest_activity';

export type TDashboardSortDir = 'asc' | 'desc';

export type TInterventionReason = 'fluency' | 'comprehension' | 'pre_reader';

export interface IDashboardFilters {
    school_ids?: string[];
    class_ids?: string[];
    grade?: string;
    exam_id?: string;
    reading_level?: string;
    start_date?: string;
    end_date?: string;
    q?: string;
}

export interface IDashboardSettings {
    fluency_target_pct: number;
    fluency_intervention_pct: number;
    comprehension_target_pct: number;
    comprehension_intervention_pct: number;
    intervention_reading_levels: string[];
    updated_at?: string | null;
    last_sync_at?: string | null;
    last_sync_status?: string | null;
    last_sync_rows?: number | null;
    last_sync_error?: string | null;
}

export interface IDashboardSettingsUpdate {
    fluency_target_pct: number;
    fluency_intervention_pct: number;
    comprehension_target_pct: number;
    comprehension_intervention_pct: number;
    intervention_reading_levels: string[];
}

export interface IDashboardKpis {
    avg_fluency_pct: number | null;
    avg_comprehension_pct: number | null;
    students_assessed: number;
    classes_covered: number;
    exams_taken: number;
    predominant_rating: string | null;
}

export interface IReadingLevelBucket {
    level: string;
    count: number;
    percentage: number;
}

export interface ISkillBreakdownItem {
    skill_key:
        | 'oral_reading_fluency'
        | 'text_comprehension'
        | 'critical_thinking'
        | 'communication_problem_solving'
        | 'specific_knowledge'
        | string;
    score_pct: number | null;
    question_count: number;
}

export interface IProgressTimelinePoint {
    exam_uuid: string;
    exam_name: string;
    date: string;
    fluency_pct: number | null;
    comprehension_pct: number | null;
    students_count: number;
}

export interface IInterventionStudentItem {
    student_uuid: string;
    student_name: string;
    school_name: string;
    class_name: string;
    class_grade: string;
    fluency_pct: number | null;
    comprehension_pct: number | null;
    latest_rating: string;
    reasons: TInterventionReason[];
}

export interface IFilterOptionItem {
    id: string;
    name: string;
}

export interface IClassFilterOptionItem {
    id: string;
    name: string;
    grade: string;
    school_id: string;
}

export interface IDashboardFilterOptions {
    schools: IFilterOptionItem[];
    classes: IClassFilterOptionItem[];
    grades: string[];
    exams: IFilterOptionItem[];
    reading_levels: string[];
}

export interface IDashboardOverview {
    role_view: TDashboardRoleView;
    can_drill_down_full_result: boolean;
    kpi_settings: IDashboardSettings;
    kpis: IDashboardKpis;
    reading_level_distribution: IReadingLevelBucket[];
    skills_breakdown: ISkillBreakdownItem[];
    progress_timeline: IProgressTimelinePoint[];
    intervention_students: IInterventionStudentItem[];
    filter_options: IDashboardFilterOptions;
}

export interface IDashboardStudentRow {
    student_uuid: string;
    student_name: string;
    school_uuid: string;
    school_name: string;
    class_uuid: string;
    class_name: string;
    class_grade: string;
    exams_taken: number;
    fluency_pct: number | null;
    comprehension_pct: number | null;
    latest_rating: string;
    latest_activity: string;
    intervention_reasons: TInterventionReason[];
}

export interface IDashboardStudentsPage {
    items: IDashboardStudentRow[];
    total: number;
    page: number;
    page_size: number;
    pages: number;
}

export interface IStudentQuestionDetail {
    question_uuid: string;
    question_name: string | null;
    question_type: string | null;
    response_timestamp: string;
    hits: number | null;
    total_words: number | null;
    fluency_pct: number | null;
    response_text: string | null;
    ai_is_correct: boolean | null;
    ai_feedback: string | null;
}

export interface IStudentExamTimelineItem {
    exam_uuid: string;
    exam_name: string;
    exam_grade: string;
    completed_at: string;
    exam_status: string;
    has_full_result?: boolean;
    reading_level: string;
    fluency_pct: number | null;
    comprehension_pct: number | null;
    questions: IStudentQuestionDetail[];
}

export interface IDashboardStudentDetail {
    can_drill_down_full_result: boolean;
    student: IDashboardStudentRow | null;
    skills: ISkillBreakdownItem[];
    exams: IStudentExamTimelineItem[];
}

export interface IExamCohortItem {
    exam_uuid: string;
    exam_name: string;
    exam_grade: string;
    students_assessed: number;
    fluency_pct: number | null;
    comprehension_pct: number | null;
}

export interface IClassCohortItem {
    class_uuid: string;
    class_name: string;
    class_grade: string;
    school_name: string;
    students_assessed: number;
    exams_taken: number;
    fluency_pct: number | null;
    comprehension_pct: number | null;
}

export interface ISchoolCohortItem {
    school_uuid: string;
    school_name: string;
    classes_count: number;
    students_assessed: number;
    exams_taken: number;
    fluency_pct: number | null;
    comprehension_pct: number | null;
}

export interface IDashboardExamsCohorts {
    exams: IExamCohortItem[];
    classes: IClassCohortItem[];
    schools: ISchoolCohortItem[];
}

export interface IDashboardSyncResult {
    status: string;
    synced_rows: number;
    skipped_rows: number;
    synced_at: string;
}

export const CANONICAL_READING_LEVELS: readonly string[] = [
    'Pré-leitor 1',
    'Pré-leitor 2',
    'Pré-leitor 3',
    'Pré-leitor 4',
    'Leitor Iniciante',
    'Leitor Fluente',
    'Sem Classificação',
] as const;
