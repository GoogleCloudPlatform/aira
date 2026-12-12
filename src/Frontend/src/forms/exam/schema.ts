import { z } from "zod";
import { isEmpty } from "lodash";
import { addDays } from "date-fns";
import { IAnswer } from "@/interfaces/question";
import { ENUM_GRADE, QuestionTheme, QuestionType } from "@/constants/enums";

const GradeEnumSchema = z.enum(ENUM_GRADE as [string, ...string[]], {
    errorMap: () => ({ message: "toast.errors.form.required_field" })
});

export const SchemaQuestionsCreation = z.object({
    order: z.number(),
    name: z.nativeEnum(QuestionType),
    type: z.nativeEnum(QuestionType),
    data: z.string({ required_error: "toast.errors.form.required_field" }).min(1, { message: "toast.errors.form.required_field" }),
    formatted_data: z.string(),
    theme: z.nativeEnum(QuestionTheme).nullable(),
    reference_material_id: z.string().uuid().nullable().optional(),
    reference_material: z.any().nullable().optional(),
    answers: z.union([
        z.undefined(),
        z.array(z.object({
            answer: z.string(),
            is_correct: z.boolean()
        }))
    ])
});

export const SchemaQuestionsEdition = z.object({
    id: z.string().uuid().optional(),
    order: z.number(),
    name: z.nativeEnum(QuestionType),
    type: z.nativeEnum(QuestionType),
    data: z.string({ required_error: "toast.errors.form.required_field" }).min(1, { message: "toast.errors.form.required_field" }),
    formatted_data: z.string(),
    theme: z.nativeEnum(QuestionTheme).nullable(),
    reference_material_id: z.string().uuid().nullable().optional(),
    reference_material: z.any().nullable().optional(),
    answers: z.union([
        z.null(),
        z.undefined(),
        z.array(z.object({
            answer: z.string(),
            is_correct: z.boolean()
        }))
    ])
});

export const SchemaCreateExam = z.object({
    name: z.string().min(1, { message: "toast.errors.form.required_field" }),
    grade: GradeEnumSchema,
    questions: z.array(SchemaQuestionsCreation),
    start_date: z.date(),
    end_date: z.date(),
}).superRefine((data, ctx) => {
    if (data.end_date <= data.start_date) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.end_date_cannot_be_earlier",
            path: ["end_date"],
        })
    }

    const questionOneMaxSize = data?.questions[0]?.data.trim().split(' ').length
    if (data?.questions[0]?.type === QuestionType.Words && questionOneMaxSize > 60) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.question_one_max_size",
            path: ["questions"],
        })
    }

    const questionTwoMaxSize = data?.questions[1]?.data.trim().split(' ').length
    if (data?.questions[1]?.type === QuestionType.ComplexWords && questionTwoMaxSize > 40) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.question_two_max_size",
            path: ["questions"],
        })
    }

    const hasEmptyQuestions = data.questions.some(question => isEmpty(question.data));
    if (hasEmptyQuestions) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.empty_questions",
            path: ["questions"],
        })
    }

    const hasEmptyAnswers = data.questions.some(question => {
        if (question.type === QuestionType.MultipleChoice && !question.answers) return true
        if (question.type === QuestionType.MultipleChoice && question.answers && question.answers?.length < 2) return true
        return false
    });
    
    if (hasEmptyAnswers) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.empty_answers",
            path: ["questions"],
        })
    }
    
    const missingTrue = data.questions.some(question => {
        if (question.type !== QuestionType.MultipleChoice) return false
        if (!question.answers) return false

        const check = question.answers.some((item: IAnswer) => item.is_correct === true )
        if (!check) return true

        return false
    });

    if (missingTrue) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.missing_true",
            path: ["questions"],
        })
    }

    const missingRefMaterial = data.questions.some(
        (question) =>
            question.type === QuestionType.IndustryAreas &&
            !question.reference_material_id
    );
    if (missingRefMaterial) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.reference_material_required",
            path: ["questions"],
        });
    }

    const unreadyRefMaterial = data.questions.some(
        (question) =>
            question.type === QuestionType.IndustryAreas &&
            Boolean(question.reference_material_id) &&
            Boolean(question.reference_material?.status) &&
            question.reference_material.status !== "ready"
    );
    if (unreadyRefMaterial) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.reference_material_not_ready",
            path: ["questions"],
        });
    }
})

export const SchemaEditExam = z.object({
    id: z.string().uuid(),
    name: z.string().min(1, { message: "toast.errors.form.required_field" }),
    grade: GradeEnumSchema,
    questions: z.array(SchemaQuestionsEdition),
    start_date: z.date(),
    end_date: z.date(),
}).superRefine((data, ctx) => {
    if (data.end_date <= data.start_date) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.end_date_cannot_be_earlier",
            path: ["end_date"],
        })
    }
    
    const questionOneMaxSize = data?.questions[0]?.data.trim().split(' ').length
    if (data?.questions[0]?.type === QuestionType.Words && questionOneMaxSize > 60) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.question_one_max_size",
            path: ["questions"],
        })
    }

    const questionTwoMaxSize = data?.questions[1]?.data.trim().split(' ').length
    if (data?.questions[1]?.type === QuestionType.ComplexWords && questionTwoMaxSize > 40) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.question_two_max_size",
            path: ["questions"],
        })
    }

    const hasEmptyQuestions = data.questions.some(question => isEmpty(question.data));
    if (hasEmptyQuestions) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.empty_questions",
            path: ["questions"],
        })
    }

    const hasEmptyAnswers = data.questions.some(question => {
        if (question.type === QuestionType.MultipleChoice && !question.answers) return true
        if (question.type === QuestionType.MultipleChoice && question.answers && question.answers?.length < 2) return true
        return false
    });
    
    if (hasEmptyAnswers) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.empty_answers",
            path: ["questions"],
        })
    }
    
    const missingTrue = data.questions.some(question => {
        if (question.type !== QuestionType.MultipleChoice) return false
        if (!question.answers) return false

        const check = question.answers.some((item: IAnswer) => item.is_correct === true )
        if (!check) return true

        return false
    });

    if (missingTrue) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.missing_true",
            path: ["questions"],
        })
    }

    const missingRefMaterial = data.questions.some(
        (question) =>
            question.type === QuestionType.IndustryAreas &&
            !question.reference_material_id &&
            !question.theme
    );
    if (missingRefMaterial) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.reference_material_required",
            path: ["questions"],
        });
    }

    const unreadyRefMaterial = data.questions.some(
        (question) =>
            question.type === QuestionType.IndustryAreas &&
            Boolean(question.reference_material_id) &&
            Boolean(question.reference_material?.status) &&
            question.reference_material.status !== "ready"
    );
    if (unreadyRefMaterial) {
        ctx.addIssue({
            code: "custom",
            message: "toast.errors.form.reference_material_not_ready",
            path: ["questions"],
        });
    }

    return ctx.path
})

export const SchemaCreateExamDefaultValues : z.infer<typeof SchemaCreateExam> = {
    name: '',
    grade: '',
    questions: [],
    start_date: addDays(new Date(), 1),
    end_date: addDays(new Date(), 8),
}

export const SchemaEditExamDefaultValues : z.infer<typeof SchemaEditExam> & { id: string, created_at: string, updated_at: string } = {
    id: '',
    name: '',
    grade: '',
    questions: [],
    start_date: addDays(new Date(), 1),
    end_date: addDays(new Date(), 8),
    created_at: '',
    updated_at: ''
}