export type TSupportedLanguage = 'pt-BR' | 'en-US' | 'es-ES';

export const SUPPORTED_LANGUAGES: Array<{ code: TSupportedLanguage; label: string }> = [
    { code: 'pt-BR', label: 'Português (Brasil)' },
    { code: 'en-US', label: 'English (US)' },
    { code: 'es-ES', label: 'Español' },
];

export interface IPlatformSettings {
    default_language: TSupportedLanguage;
    updated_at: string | null;
}

export interface IPedagogicalRubric {
    grade: string;
    language: TSupportedLanguage;
    curriculum_reference: string;
    age_range: string;
    reading_stage: string;
    words_guidelines: string;
    complex_words_guidelines: string;
    text_guidelines: string;
    target_text_word_count_min: number;
    target_text_word_count_max: number;
    question_guidelines: string;
    evaluation_and_feedback_guidelines: string;
    is_customized: boolean;
    updated_at: string | null;
}

export interface IPedagogicalRubricUpdate {
    language: TSupportedLanguage;
    curriculum_reference: string;
    age_range: string;
    reading_stage: string;
    words_guidelines: string;
    complex_words_guidelines: string;
    text_guidelines: string;
    target_text_word_count_min: number;
    target_text_word_count_max: number;
    question_guidelines: string;
    evaluation_and_feedback_guidelines: string;
}

export interface IPedagogicalRubricListResponse {
    language: TSupportedLanguage;
    default_language: TSupportedLanguage;
    items: IPedagogicalRubric[];
}
