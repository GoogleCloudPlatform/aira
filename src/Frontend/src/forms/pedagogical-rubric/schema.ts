import { z } from "zod";

const requiredRubricText = (maxLen: number) =>
    z
        .string({ required_error: "toast.errors.form.required_field" })
        .trim()
        .min(1, { message: "toast.errors.form.required_field" })
        .max(maxLen, { message: "toast.errors.form.rubric_text_too_long" });

export const SchemaPedagogicalRubric = z
    .object({
        framework_reference: requiredRubricText(255),
        simple_words_guidance: requiredRubricText(2000),
        complex_words_guidance: requiredRubricText(2000),
        narrative_text_guidance: requiredRubricText(2000),
        narrative_text_min_words: z.coerce
            .number({ invalid_type_error: "toast.errors.form.rubric_min_words_range" })
            .int({ message: "toast.errors.form.rubric_min_words_range" })
            .min(20, { message: "toast.errors.form.rubric_min_words_range" })
            .max(1000, { message: "toast.errors.form.rubric_min_words_range" }),
        narrative_text_max_words: z.coerce
            .number({ invalid_type_error: "toast.errors.form.rubric_max_words_range" })
            .int({ message: "toast.errors.form.rubric_max_words_range" })
            .min(20, { message: "toast.errors.form.rubric_max_words_range" })
            .max(1000, { message: "toast.errors.form.rubric_max_words_range" }),
        questions_guidance: requiredRubricText(2000),
        evaluation_guidance: requiredRubricText(2000),
        feedback_guidance: requiredRubricText(2000),
    })
    .superRefine((data, ctx) => {
        if (data.narrative_text_min_words > data.narrative_text_max_words) {
            ctx.addIssue({
                code: z.ZodIssueCode.custom,
                message: "toast.errors.form.rubric_min_gt_max",
                path: ["narrative_text_min_words"],
            });
        }
    });

export type TPedagogicalRubricFormValues = z.infer<typeof SchemaPedagogicalRubric>;
