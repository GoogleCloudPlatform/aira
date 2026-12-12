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
    framework_reference: string;
    simple_words_guidance: string;
    complex_words_guidance: string;
    narrative_text_guidance: string;
    narrative_text_min_words: number;
    narrative_text_max_words: number;
    questions_guidance: string;
    evaluation_guidance: string;
    feedback_guidance: string;
    is_customized: boolean;
    updated_at: string | null;
}

export interface IPedagogicalRubricUpdate {
    language: TSupportedLanguage;
    framework_reference: string;
    simple_words_guidance: string;
    complex_words_guidance: string;
    narrative_text_guidance: string;
    narrative_text_min_words: number;
    narrative_text_max_words: number;
    questions_guidance: string;
    evaluation_guidance: string;
    feedback_guidance: string;
}

export interface IPedagogicalRubricListResponse {
    language: TSupportedLanguage;
    items: IPedagogicalRubric[];
}
