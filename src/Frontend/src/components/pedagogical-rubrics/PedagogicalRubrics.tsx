'use client';

import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { toast } from "react-toastify";
import { Globe, Pencil, RotateCcw } from "lucide-react";

import { useRBAC } from "@/context/rbac";
import { SCOPE_ADMIN } from "@/constants/rbac";
import {
    IPedagogicalRubric,
    SUPPORTED_LANGUAGES,
    TSupportedLanguage,
} from "@/interfaces/pedagogical-rubric";
import {
    getPlatformSettings,
    listPedagogicalRubrics,
    resetPedagogicalRubric,
    updatePlatformSettings,
} from "@/services/pedagogical-rubrics";

import { Button } from "@/components/ui/button";
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select";
import {
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
} from "@/components/ui/sheet";
import Loading from "@/components/loading/Loading";
import FormPedagogicalRubric from "./FormPedagogicalRubric";

const PedagogicalRubrics: React.FC = () => {
    const t = useTranslations();
    const queryClient = useQueryClient();
    const { hasScopePermission } = useRBAC();
    const isAdmin = hasScopePermission([SCOPE_ADMIN]);

    const [selectedPlatformLanguage, setSelectedPlatformLanguage] =
        useState<TSupportedLanguage>("pt-BR");
    const [viewLanguage, setViewLanguage] = useState<TSupportedLanguage | null>(null);
    const [editingRubric, setEditingRubric] = useState<IPedagogicalRubric | null>(null);

    const {
        data: settingsData,
        isLoading: isLoadingSettings,
        isError: isSettingsError,
    } = useQuery({
        queryKey: ["pedagogical-rubrics", "settings"],
        queryFn: getPlatformSettings,
        enabled: isAdmin,
        retry: false,
    });

    const activePlatformLanguage: TSupportedLanguage =
        settingsData?.default_language ?? "pt-BR";
    const activeViewLanguage: TSupportedLanguage =
        viewLanguage ?? activePlatformLanguage;

    useEffect(() => {
        if (settingsData?.default_language) {
            setSelectedPlatformLanguage(settingsData.default_language);
        }
    }, [settingsData?.default_language]);

    const {
        data: rubricsData,
        isLoading: isLoadingRubrics,
        isError: isRubricsError,
    } = useQuery({
        queryKey: ["pedagogical-rubrics", "list", activeViewLanguage],
        queryFn: () => listPedagogicalRubrics(activeViewLanguage),
        enabled: isAdmin,
        retry: false,
    });

    const updateLanguageMutation = useMutation({
        mutationFn: (language: TSupportedLanguage) =>
            updatePlatformSettings(language),
        onSuccess: (updated) => {
            setViewLanguage(updated.default_language);
            queryClient.invalidateQueries({ queryKey: ["pedagogical-rubrics"] });
            toast.success(t("toast.success.form.platform_language_updated"));
        },
        onError: () => {
            toast.error(t("toast.errors.form.platform_language_update_failed"));
        },
    });

    const quickResetMutation = useMutation({
        mutationFn: ({
            grade,
            language,
        }: {
            grade: string;
            language: TSupportedLanguage;
        }) => resetPedagogicalRubric(grade, language),
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ["pedagogical-rubrics"] });
            toast.success(t("toast.success.form.rubric_reset"));
        },
        onError: () => {
            toast.error(t("toast.errors.form.rubric_reset_failed"));
        },
    });

    if (!isAdmin) {
        return (
            <div className="sm:container pt-5 2xl:pt-10 text-slate-800 dark:text-slate-100">
                <div className="rounded-lg border border-red-300 bg-red-50 p-6 text-red-800 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200">
                    {t("pedagogical_rubrics.access_denied")}
                </div>
            </div>
        );
    }

    return (
        <div className="sm:container space-y-6 pb-10 pt-5 text-slate-800 dark:text-slate-100 2xl:pt-10">
            <div>
                <h1 className="mb-1 text-2xl font-semibold text-primary dark:text-white md:text-3xl">
                    {t("pedagogical_rubrics.title")}
                </h1>
                <p className="text-base text-slate-700 dark:text-slate-300 md:text-lg">
                    {t("pedagogical_rubrics.subtitle")}
                </p>
            </div>

            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-700 dark:bg-slate-900">
                <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
                    <div className="space-y-1">
                        <div className="flex items-center gap-2 text-lg font-semibold text-slate-900 dark:text-slate-100">
                            <Globe className="h-5 w-5 text-primary dark:text-blue-400" />
                            <h2>{t("pedagogical_rubrics.global_language_title")}</h2>
                        </div>
                        <p className="text-sm text-slate-600 dark:text-slate-300">
                            {t("pedagogical_rubrics.global_language_description")}
                        </p>
                    </div>

                    <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                        <div className="min-w-[220px] space-y-1">
                            <label className="text-xs font-medium text-slate-700 dark:text-slate-300">
                                {t("pedagogical_rubrics.global_language_label")}
                            </label>
                            <Select
                                value={selectedPlatformLanguage}
                                onValueChange={(value) =>
                                    setSelectedPlatformLanguage(
                                        value as TSupportedLanguage
                                    )
                                }
                                disabled={
                                    isLoadingSettings ||
                                    updateLanguageMutation.isPending
                                }
                            >
                                <SelectTrigger className="text-slate-900 dark:text-slate-100">
                                    <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                    {SUPPORTED_LANGUAGES.map((lang) => (
                                        <SelectItem key={lang.code} value={lang.code}>
                                            {lang.label} ({lang.code})
                                        </SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </div>

                        <Button
                            type="button"
                            variant="secondary"
                            disabled={
                                isLoadingSettings ||
                                updateLanguageMutation.isPending ||
                                selectedPlatformLanguage === activePlatformLanguage
                            }
                            onClick={() =>
                                updateLanguageMutation.mutate(
                                    selectedPlatformLanguage
                                )
                            }
                        >
                            {t("pedagogical_rubrics.save_language")}
                        </Button>
                    </div>
                </div>
            </section>

            <section className="space-y-4 rounded-lg border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-700 dark:bg-slate-900">
                <div className="flex flex-wrap items-center justify-between gap-3">
                    <span className="text-sm font-medium text-slate-700 dark:text-slate-200">
                        {t("pedagogical_rubrics.view_language_label")}
                    </span>

                    <div className="flex flex-wrap gap-2">
                        {SUPPORTED_LANGUAGES.map((lang) => {
                            const isSelected = activeViewLanguage === lang.code;
                            const isGlobalActive =
                                activePlatformLanguage === lang.code;
                            return (
                                <Button
                                    key={lang.code}
                                    type="button"
                                    size="sm"
                                    variant={isSelected ? "default" : "outline"}
                                    onClick={() => setViewLanguage(lang.code)}
                                    className="flex items-center gap-2"
                                >
                                    <span>{lang.label}</span>
                                    {isGlobalActive && (
                                        <span className="rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                                            {t("pedagogical_rubrics.active_badge")}
                                        </span>
                                    )}
                                </Button>
                            );
                        })}
                    </div>
                </div>

                {isSettingsError || isRubricsError ? (
                    <div className="rounded-md border border-red-300 bg-red-50 p-4 text-sm text-red-800 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200">
                        {t("pedagogical_rubrics.error_loading")}
                    </div>
                ) : isLoadingRubrics || !rubricsData ? (
                    <div className="flex justify-center py-10">
                        <Loading style="vertical" text={true} />
                    </div>
                ) : (
                    <div className="overflow-x-auto">
                        <table className="w-full border-collapse text-left text-sm text-slate-800 dark:text-slate-100">
                            <thead>
                                <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-600 dark:border-slate-700 dark:text-slate-300">
                                    <th className="px-3 py-3">
                                        {t("pedagogical_rubrics.col_grade")}
                                    </th>
                                    <th className="px-3 py-3">
                                        {t("pedagogical_rubrics.col_framework")}
                                    </th>
                                    <th className="px-3 py-3">
                                        {t("pedagogical_rubrics.col_word_range")}
                                    </th>
                                    <th className="px-3 py-3">
                                        {t("pedagogical_rubrics.col_status")}
                                    </th>
                                    <th className="px-3 py-3 text-right">
                                        {t("pedagogical_rubrics.col_actions")}
                                    </th>
                                </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
                                {rubricsData.items.map((rubric) => (
                                    <tr
                                        key={`${rubric.grade}-${rubric.language}`}
                                        className="hover:bg-slate-50 dark:hover:bg-slate-800/50"
                                    >
                                        <td className="whitespace-nowrap px-3 py-3 font-medium">
                                            {rubric.grade}
                                        </td>
                                        <td className="max-w-md px-3 py-3 text-slate-700 dark:text-slate-300">
                                            {rubric.curriculum_reference}
                                        </td>
                                        <td className="whitespace-nowrap px-3 py-3 text-slate-700 dark:text-slate-300">
                                            {rubric.target_text_word_count_min}–
                                            {rubric.target_text_word_count_max}
                                        </td>
                                        <td className="whitespace-nowrap px-3 py-3">
                                            <span
                                                className={
                                                    rubric.is_customized
                                                        ? "rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800 dark:bg-amber-900/50 dark:text-amber-200"
                                                        : "rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-200"
                                                }
                                            >
                                                {rubric.is_customized
                                                    ? t(
                                                        "pedagogical_rubrics.status_customized"
                                                    )
                                                    : t(
                                                        "pedagogical_rubrics.status_default"
                                                    )}
                                            </span>
                                        </td>
                                        <td className="whitespace-nowrap px-3 py-3 text-right">
                                            <div className="flex justify-end gap-2">
                                                <Button
                                                    type="button"
                                                    size="sm"
                                                    variant="outline"
                                                    onClick={() =>
                                                        setEditingRubric(rubric)
                                                    }
                                                    className="flex items-center gap-1"
                                                >
                                                    <Pencil className="h-3.5 w-3.5" />
                                                    {t(
                                                        "pedagogical_rubrics.edit_button"
                                                    )}
                                                </Button>
                                                {rubric.is_customized && (
                                                    <Button
                                                        type="button"
                                                        size="sm"
                                                        variant="destructive"
                                                        disabled={
                                                            quickResetMutation.isPending
                                                        }
                                                        onClick={() =>
                                                            quickResetMutation.mutate({
                                                                grade: rubric.grade,
                                                                language: rubric.language,
                                                            })
                                                        }
                                                        className="flex items-center gap-1"
                                                    >
                                                        <RotateCcw className="h-3.5 w-3.5" />
                                                        {t(
                                                            "pedagogical_rubrics.reset_button"
                                                        )}
                                                    </Button>
                                                )}
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>
                )}
            </section>

            <Sheet
                open={Boolean(editingRubric)}
                onOpenChange={(open) => {
                    if (!open) setEditingRubric(null);
                }}
            >
                <SheetContent className="w-full overflow-y-auto text-slate-800 dark:text-slate-100 sm:max-w-2xl">
                    <SheetHeader>
                        <SheetTitle className="text-slate-900 dark:text-slate-100">
                            {t("pedagogical_rubrics.sheet_title")}
                        </SheetTitle>
                        <SheetDescription>
                            {t("pedagogical_rubrics.sheet_subtitle")}
                        </SheetDescription>
                    </SheetHeader>
                    <div className="py-5">
                        {editingRubric && (
                            <FormPedagogicalRubric
                                rubric={editingRubric}
                                onClose={() => setEditingRubric(null)}
                            />
                        )}
                    </div>
                </SheetContent>
            </Sheet>
        </div>
    );
};

export default PedagogicalRubrics;
