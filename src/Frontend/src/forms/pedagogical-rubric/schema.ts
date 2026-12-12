import { z } from "zod";

const requiredRubricText = (maxLen: number) =>
    z
        .string({ required_error: "toast.errors.form.required_field" })
        .trim()
        .min(1, { message: "toast.errors.form.required_field" })
        .max(maxLen, { message: "toast.errors.form.rubric_text_too_long" });

export const SchemaPedagogicalRubric = z
    .object({
        curriculum_reference: requiredRubricText(300),
        age_range: requiredRubricText(50),
        reading_stage: requiredRubricText(150),
        words_guidelines: requiredRubricText(1500),
        complex_words_guidelines: requiredRubricText(1500),
        text_guidelines: requiredRubricText(1500),
        target_text_word_count_min: z.coerce
            .number({ invalid_type_error: "toast.errors.form.rubric_min_words_range" })
            .int({ message: "toast.errors.form.rubric_min_words_range" })
            .min(20, { message: "toast.errors.form.rubric_min_words_range" })
            .max(1000, { message: "toast.errors.form.rubric_min_words_range" }),
        target_text_word_count_max: z.coerce
            .number({ invalid_type_error: "toast.errors.form.rubric_max_words_range" })
            .int({ message: "toast.errors.form.rubric_max_words_range" })
            .min(20, { message: "toast.errors.form.rubric_max_words_range" })
            .max(1000, { message: "toast.errors.form.rubric_max_words_range" }),
        question_guidelines: requiredRubricText(2000),
        evaluation_and_feedback_guidelines: requiredRubricText(1500),
    })
    .superRefine((data, ctx) => {
        if (data.target_text_word_count_min > data.target_text_word_count_max) {
            ctx.addIssue({
                code: z.ZodIssueCode.custom,
                message: "toast.errors.form.rubric_min_gt_max",
                path: ["target_text_word_count_min"],
            });
        }
    });

export type TPedagogicalRubricFormValues = z.infer<typeof SchemaPedagogicalRubric>;
