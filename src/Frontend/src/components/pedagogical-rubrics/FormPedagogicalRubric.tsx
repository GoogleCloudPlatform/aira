'use client';

import React, { useEffect } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { toast } from "react-toastify";

import { IPedagogicalRubric } from "@/interfaces/pedagogical-rubric";
import {
    SchemaPedagogicalRubric,
    TPedagogicalRubricFormValues,
} from "@/forms/pedagogical-rubric/schema";
import {
    resetPedagogicalRubric,
    upsertPedagogicalRubric,
} from "@/services/pedagogical-rubrics";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
    Form,
    FormControl,
    FormField,
    FormItem,
    FormLabel,
    FormMessage,
} from "@/components/ui/form";

interface FormPedagogicalRubricProps {
    rubric: IPedagogicalRubric;
    onClose: () => void;
}

const FormPedagogicalRubric: React.FC<FormPedagogicalRubricProps> = ({
    rubric,
    onClose,
}) => {
    const t = useTranslations();
    const queryClient = useQueryClient();

    const form = useForm<TPedagogicalRubricFormValues>({
        resolver: zodResolver(SchemaPedagogicalRubric),
        defaultValues: {
            framework_reference: rubric.framework_reference,
            simple_words_guidance: rubric.simple_words_guidance,
            complex_words_guidance: rubric.complex_words_guidance,
            narrative_text_guidance: rubric.narrative_text_guidance,
            narrative_text_min_words: rubric.narrative_text_min_words,
            narrative_text_max_words: rubric.narrative_text_max_words,
            questions_guidance: rubric.questions_guidance,
            evaluation_guidance: rubric.evaluation_guidance,
            feedback_guidance: rubric.feedback_guidance,
        },
    });

    useEffect(() => {
        form.reset({
            framework_reference: rubric.framework_reference,
            simple_words_guidance: rubric.simple_words_guidance,
            complex_words_guidance: rubric.complex_words_guidance,
            narrative_text_guidance: rubric.narrative_text_guidance,
            narrative_text_min_words: rubric.narrative_text_min_words,
            narrative_text_max_words: rubric.narrative_text_max_words,
            questions_guidance: rubric.questions_guidance,
            evaluation_guidance: rubric.evaluation_guidance,
            feedback_guidance: rubric.feedback_guidance,
        });
    }, [rubric, form]);

    const saveMutation = useMutation({
        mutationFn: (values: TPedagogicalRubricFormValues) =>
            upsertPedagogicalRubric(rubric.grade, {
                language: rubric.language,
                ...values,
            }),
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ["pedagogical-rubrics"] });
            toast.success(t("toast.success.form.rubric_updated"));
            onClose();
        },
        onError: () => {
            toast.error(t("toast.errors.form.rubric_update_failed"));
        },
    });

    const resetMutation = useMutation({
        mutationFn: () => resetPedagogicalRubric(rubric.grade, rubric.language),
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ["pedagogical-rubrics"] });
            toast.success(t("toast.success.form.rubric_reset"));
            onClose();
        },
        onError: () => {
            toast.error(t("toast.errors.form.rubric_reset_failed"));
        },
    });

    const isSubmitting = saveMutation.isPending || resetMutation.isPending;

    const onSubmit = (values: TPedagogicalRubricFormValues) => {
        saveMutation.mutate(values);
    };

    const textareaFields: Array<{
        name: keyof Pick<
            TPedagogicalRubricFormValues,
            | "simple_words_guidance"
            | "complex_words_guidance"
            | "narrative_text_guidance"
            | "questions_guidance"
            | "evaluation_guidance"
            | "feedback_guidance"
        >;
        labelKey: string;
    }> = [
        {
            name: "simple_words_guidance",
            labelKey: "pedagogical_rubrics.field_simple_words",
        },
        {
            name: "complex_words_guidance",
            labelKey: "pedagogical_rubrics.field_complex_words",
        },
        {
            name: "narrative_text_guidance",
            labelKey: "pedagogical_rubrics.field_narrative_text",
        },
        {
            name: "questions_guidance",
            labelKey: "pedagogical_rubrics.field_questions",
        },
        {
            name: "evaluation_guidance",
            labelKey: "pedagogical_rubrics.field_evaluation",
        },
        {
            name: "feedback_guidance",
            labelKey: "pedagogical_rubrics.field_feedback",
        },
    ];

    return (
        <Form {...form}>
            <form
                onSubmit={form.handleSubmit(onSubmit)}
                className="space-y-4 text-slate-800 dark:text-slate-100"
            >
                <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded-full bg-slate-100 px-3 py-1 font-semibold text-slate-800 dark:bg-slate-800 dark:text-slate-100">
                        {rubric.grade}
                    </span>
                    <span className="rounded-full bg-blue-100 px-3 py-1 font-semibold text-blue-800 dark:bg-blue-900/50 dark:text-blue-200">
                        {rubric.language}
                    </span>
                    <span
                        className={
                            rubric.is_customized
                                ? "rounded-full bg-amber-100 px-3 py-1 font-semibold text-amber-800 dark:bg-amber-900/50 dark:text-amber-200"
                                : "rounded-full bg-emerald-100 px-3 py-1 font-semibold text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-200"
                        }
                    >
                        {rubric.is_customized
                            ? t("pedagogical_rubrics.status_customized")
                            : t("pedagogical_rubrics.status_default")}
                    </span>
                </div>

                <FormField
                    control={form.control}
                    name="framework_reference"
                    render={({ field }) => (
                        <FormItem className="space-y-1.5">
                            <FormLabel className="text-slate-800 dark:text-slate-100">
                                {t("pedagogical_rubrics.field_framework_reference")}
                            </FormLabel>
                            <FormControl>
                                <Input
                                    {...field}
                                    disabled={isSubmitting}
                                    className="text-slate-900 dark:text-slate-100"
                                />
                            </FormControl>
                            <FormMessage />
                        </FormItem>
                    )}
                />

                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <FormField
                        control={form.control}
                        name="narrative_text_min_words"
                        render={({ field }) => (
                            <FormItem className="space-y-1.5">
                                <FormLabel className="text-slate-800 dark:text-slate-100">
                                    {t("pedagogical_rubrics.field_min_words")}
                                </FormLabel>
                                <FormControl>
                                    <Input
                                        {...field}
                                        type="number"
                                        min={20}
                                        max={1000}
                                        disabled={isSubmitting}
                                        className="text-slate-900 dark:text-slate-100"
                                    />
                                </FormControl>
                                <FormMessage />
                            </FormItem>
                        )}
                    />

                    <FormField
                        control={form.control}
                        name="narrative_text_max_words"
                        render={({ field }) => (
                            <FormItem className="space-y-1.5">
                                <FormLabel className="text-slate-800 dark:text-slate-100">
                                    {t("pedagogical_rubrics.field_max_words")}
                                </FormLabel>
                                <FormControl>
                                    <Input
                                        {...field}
                                        type="number"
                                        min={20}
                                        max={1000}
                                        disabled={isSubmitting}
                                        className="text-slate-900 dark:text-slate-100"
                                    />
                                </FormControl>
                                <FormMessage />
                            </FormItem>
                        )}
                    />
                </div>

                {textareaFields.map(({ name, labelKey }) => (
                    <FormField
                        key={name}
                        control={form.control}
                        name={name}
                        render={({ field }) => (
                            <FormItem className="space-y-1.5">
                                <FormLabel className="text-slate-800 dark:text-slate-100">
                                    {t(labelKey)}
                                </FormLabel>
                                <FormControl>
                                    <Textarea
                                        {...field}
                                        rows={3}
                                        disabled={isSubmitting}
                                        className="text-slate-900 dark:text-slate-100"
                                    />
                                </FormControl>
                                <FormMessage />
                            </FormItem>
                        )}
                    />
                ))}

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4 dark:border-slate-700">
                    <div>
                        {rubric.is_customized && (
                            <Button
                                type="button"
                                variant="destructive"
                                disabled={isSubmitting}
                                onClick={() => resetMutation.mutate()}
                            >
                                {t("pedagogical_rubrics.reset_button")}
                            </Button>
                        )}
                    </div>
                    <div className="flex items-center gap-2">
                        <Button
                            type="button"
                            variant="outline"
                            disabled={isSubmitting}
                            onClick={onClose}
                        >
                            {t("pedagogical_rubrics.cancel")}
                        </Button>
                        <Button
                            type="submit"
                            variant="secondary"
                            disabled={isSubmitting}
                        >
                            {t("pedagogical_rubrics.save_rubric")}
                        </Button>
                    </div>
                </div>
            </form>
        </Form>
    );
};

export default FormPedagogicalRubric;
