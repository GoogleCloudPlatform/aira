'use client';

import React, { useEffect } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useTranslations } from 'next-intl';
import { toast } from 'react-toastify';
import { AxiosError } from 'axios';
import { RefreshCw, RotateCcw, Save, ShieldAlert, SlidersHorizontal } from 'lucide-react';

import { useRBAC } from '@/context/rbac';
import { SCOPE_ADMIN } from '@/constants/rbac';
import {
    CANONICAL_READING_LEVELS,
    IDashboardSettingsUpdate,
} from '@/interfaces/dashboard';
import {
    getDashboardSettings,
    resetDashboardSettings,
    triggerDashboardSync,
    updateDashboardSettings,
} from '@/services/dashboard';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Checkbox } from '@/components/ui/checkbox';
import { Label } from '@/components/ui/label';
import Loading from '@/components/loading/Loading';

const settingsSchema = z
    .object({
        fluency_target_pct: z.coerce
            .number()
            .int('toast.errors.form.dashboard_threshold_range')
            .min(1, 'toast.errors.form.dashboard_threshold_range')
            .max(100, 'toast.errors.form.dashboard_threshold_range'),
        fluency_intervention_pct: z.coerce
            .number()
            .int('toast.errors.form.dashboard_threshold_range')
            .min(0, 'toast.errors.form.dashboard_threshold_range')
            .max(99, 'toast.errors.form.dashboard_threshold_range'),
        comprehension_target_pct: z.coerce
            .number()
            .int('toast.errors.form.dashboard_threshold_range')
            .min(1, 'toast.errors.form.dashboard_threshold_range')
            .max(100, 'toast.errors.form.dashboard_threshold_range'),
        comprehension_intervention_pct: z.coerce
            .number()
            .int('toast.errors.form.dashboard_threshold_range')
            .min(0, 'toast.errors.form.dashboard_threshold_range')
            .max(99, 'toast.errors.form.dashboard_threshold_range'),
        intervention_reading_levels: z.array(z.string()),
    })
    .refine((val) => val.fluency_intervention_pct < val.fluency_target_pct, {
        message: 'toast.errors.form.dashboard_intervention_lt_target',
        path: ['fluency_intervention_pct'],
    })
    .refine((val) => val.comprehension_intervention_pct < val.comprehension_target_pct, {
        message: 'toast.errors.form.dashboard_intervention_lt_target',
        path: ['comprehension_intervention_pct'],
    });

type TSettingsForm = z.infer<typeof settingsSchema>;

const DashboardSettings: React.FC = () => {
    const t = useTranslations();
    const queryClient = useQueryClient();
    const { hasScopePermission } = useRBAC();
    const isAdmin = hasScopePermission([SCOPE_ADMIN]);

    const {
        data: settingsData,
        isLoading,
        isError,
        refetch,
    } = useQuery({
        queryKey: ['dashboard', 'settings'],
        queryFn: getDashboardSettings,
        enabled: isAdmin,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const {
        register,
        handleSubmit,
        reset,
        watch,
        setValue,
        formState: { errors, isDirty },
    } = useForm<TSettingsForm>({
        resolver: zodResolver(settingsSchema),
        defaultValues: {
            fluency_target_pct: 70,
            fluency_intervention_pct: 50,
            comprehension_target_pct: 70,
            comprehension_intervention_pct: 50,
            intervention_reading_levels: [
                'Pré-leitor 1',
                'Pré-leitor 2',
                'Pré-leitor 3',
                'Pré-leitor 4',
            ],
        },
    });

    useEffect(() => {
        if (settingsData) {
            reset({
                fluency_target_pct: settingsData.fluency_target_pct,
                fluency_intervention_pct: settingsData.fluency_intervention_pct,
                comprehension_target_pct: settingsData.comprehension_target_pct,
                comprehension_intervention_pct: settingsData.comprehension_intervention_pct,
                intervention_reading_levels: settingsData.intervention_reading_levels ?? [],
            });
        }
    }, [settingsData, reset]);

    const selectedLevels = watch('intervention_reading_levels') ?? [];

    const toggleReadingLevel = (level: string, checked: boolean) => {
        const next = checked
            ? Array.from(new Set([...selectedLevels, level]))
            : selectedLevels.filter((item) => item !== level);
        setValue('intervention_reading_levels', next, { shouldDirty: true, shouldValidate: true });
    };

    const updateMutation = useMutation({
        mutationFn: (payload: IDashboardSettingsUpdate) => updateDashboardSettings(payload),
        onSuccess: (updated) => {
            reset({
                fluency_target_pct: updated.fluency_target_pct,
                fluency_intervention_pct: updated.fluency_intervention_pct,
                comprehension_target_pct: updated.comprehension_target_pct,
                comprehension_intervention_pct: updated.comprehension_intervention_pct,
                intervention_reading_levels: updated.intervention_reading_levels ?? [],
            });
            queryClient.invalidateQueries({ queryKey: ['dashboard'] });
            toast.success(t('toast.success.form.dashboard_settings_updated'));
        },
        onError: () => {
            toast.error(t('toast.errors.form.dashboard_settings_update_failed'));
        },
    });

    const resetMutation = useMutation({
        mutationFn: resetDashboardSettings,
        onSuccess: (restored) => {
            reset({
                fluency_target_pct: restored.fluency_target_pct,
                fluency_intervention_pct: restored.fluency_intervention_pct,
                comprehension_target_pct: restored.comprehension_target_pct,
                comprehension_intervention_pct: restored.comprehension_intervention_pct,
                intervention_reading_levels: restored.intervention_reading_levels ?? [],
            });
            queryClient.invalidateQueries({ queryKey: ['dashboard'] });
            toast.success(t('toast.success.form.dashboard_settings_reset'));
        },
        onError: () => {
            toast.error(t('toast.errors.form.dashboard_settings_reset_failed'));
        },
    });

    const syncMutation = useMutation({
        mutationFn: triggerDashboardSync,
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['dashboard'] });
            toast.success(t('toast.success.form.dashboard_sync_completed'));
        },
        onError: (err: unknown) => {
            const axiosErr = err as AxiosError<{ code?: string }>;
            const status = axiosErr?.response?.status;
            const code = axiosErr?.response?.data?.code;
            if (status === 409 || code === 'dashboard_sync_in_progress') {
                toast.warn(t('toast.errors.form.dashboard_sync_in_progress'));
                return;
            }
            if (status === 429 || code === 'dashboard_sync_cooldown') {
                toast.warn(t('toast.errors.form.dashboard_sync_cooldown'));
                return;
            }
            toast.error(t('toast.errors.form.dashboard_sync_failed'));
        },
    });

    const onSubmit = (values: TSettingsForm) => {
        updateMutation.mutate({
            fluency_target_pct: values.fluency_target_pct,
            fluency_intervention_pct: values.fluency_intervention_pct,
            comprehension_target_pct: values.comprehension_target_pct,
            comprehension_intervention_pct: values.comprehension_intervention_pct,
            intervention_reading_levels: values.intervention_reading_levels,
        });
    };

    const resolveSyncStatusLabel = (status?: string | null): string => {
        if (status === 'completed') return t('dashboard.settings.status_completed');
        if (status === 'running') return t('dashboard.settings.status_running');
        if (status === 'failed') return t('dashboard.settings.status_failed');
        return t('dashboard.settings.never_synced');
    };

    if (!isAdmin) {
        return (
            <div className="mx-auto max-w-2xl p-6 text-slate-900 dark:text-slate-100">
                <Card className="border-amber-200 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/30">
                    <CardContent className="flex items-center gap-3 p-6">
                        <ShieldAlert className="h-6 w-6 shrink-0 text-amber-600 dark:text-amber-400" />
                        <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                            {t('dashboard.settings.access_denied')}
                        </p>
                    </CardContent>
                </Card>
            </div>
        );
    }

    if (isLoading) {
        return (
            <div className="flex h-64 w-full items-center justify-center text-slate-900 dark:text-slate-100">
                <Loading style="vertical" text={true} />
            </div>
        );
    }

    if (isError) {
        return (
            <div className="mx-auto max-w-2xl p-6 text-slate-900 dark:text-slate-100">
                <Card className="border-red-200 bg-red-50 dark:border-red-900 dark:bg-red-950/30">
                    <CardContent className="flex flex-col items-start gap-4 p-6">
                        <p className="text-sm font-medium text-red-700 dark:text-red-300">
                            {t('dashboard.settings.error_loading')}
                        </p>
                        <Button variant="outline" onClick={() => refetch()}>
                            {t('dashboard.retry')}
                        </Button>
                    </CardContent>
                </Card>
            </div>
        );
    }

    return (
        <div className="mx-auto flex w-full max-w-4xl flex-col gap-6 p-4 md:p-6 text-slate-900 dark:text-slate-100">
            <div className="flex flex-col gap-1">
                <div className="flex items-center gap-2">
                    <SlidersHorizontal className="h-6 w-6 text-blue-600 dark:text-blue-400" />
                    <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
                        {t('dashboard.settings.title')}
                    </h1>
                </div>
                <p className="text-sm text-slate-600 dark:text-slate-400">
                    {t('dashboard.settings.subtitle')}
                </p>
            </div>

            <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-6">
                <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                    <CardHeader>
                        <CardTitle className="text-lg text-slate-900 dark:text-slate-100">
                            {t('dashboard.settings.thresholds_title')}
                        </CardTitle>
                        <CardDescription className="text-slate-600 dark:text-slate-400">
                            {t('dashboard.settings.thresholds_desc')}
                        </CardDescription>
                    </CardHeader>
                    <CardContent className="grid grid-cols-1 gap-6 md:grid-cols-2">
                        <div className="flex flex-col gap-2">
                            <Label htmlFor="fluency_target_pct" className="text-slate-900 dark:text-slate-100">
                                {t('dashboard.settings.fluency_target_label')}
                            </Label>
                            <Input
                                id="fluency_target_pct"
                                type="number"
                                step={1}
                                min={1}
                                max={100}
                                className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                                {...register('fluency_target_pct')}
                            />
                            {errors.fluency_target_pct?.message && (
                                <p className="text-xs text-red-600 dark:text-red-400">
                                    {t(errors.fluency_target_pct.message)}
                                </p>
                            )}
                        </div>

                        <div className="flex flex-col gap-2">
                            <Label htmlFor="fluency_intervention_pct" className="text-slate-900 dark:text-slate-100">
                                {t('dashboard.settings.fluency_intervention_label')}
                            </Label>
                            <Input
                                id="fluency_intervention_pct"
                                type="number"
                                step={1}
                                min={0}
                                max={99}
                                className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                                {...register('fluency_intervention_pct')}
                            />
                            {errors.fluency_intervention_pct?.message && (
                                <p className="text-xs text-red-600 dark:text-red-400">
                                    {t(errors.fluency_intervention_pct.message)}
                                </p>
                            )}
                        </div>

                        <div className="flex flex-col gap-2">
                            <Label htmlFor="comprehension_target_pct" className="text-slate-900 dark:text-slate-100">
                                {t('dashboard.settings.comprehension_target_label')}
                            </Label>
                            <Input
                                id="comprehension_target_pct"
                                type="number"
                                step={1}
                                min={1}
                                max={100}
                                className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                                {...register('comprehension_target_pct')}
                            />
                            {errors.comprehension_target_pct?.message && (
                                <p className="text-xs text-red-600 dark:text-red-400">
                                    {t(errors.comprehension_target_pct.message)}
                                </p>
                            )}
                        </div>

                        <div className="flex flex-col gap-2">
                            <Label htmlFor="comprehension_intervention_pct" className="text-slate-900 dark:text-slate-100">
                                {t('dashboard.settings.comprehension_intervention_label')}
                            </Label>
                            <Input
                                id="comprehension_intervention_pct"
                                type="number"
                                step={1}
                                min={0}
                                max={99}
                                className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                                {...register('comprehension_intervention_pct')}
                            />
                            {errors.comprehension_intervention_pct?.message && (
                                <p className="text-xs text-red-600 dark:text-red-400">
                                    {t(errors.comprehension_intervention_pct.message)}
                                </p>
                            )}
                        </div>
                    </CardContent>
                </Card>

                <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                    <CardHeader>
                        <CardTitle className="text-lg text-slate-900 dark:text-slate-100">
                            {t('dashboard.settings.levels_title')}
                        </CardTitle>
                        <CardDescription className="text-slate-600 dark:text-slate-400">
                            {t('dashboard.settings.levels_desc')}
                        </CardDescription>
                    </CardHeader>
                    <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        {CANONICAL_READING_LEVELS.map((level) => {
                            const isChecked = selectedLevels.includes(level);
                            return (
                                <label
                                    key={level}
                                    className="flex cursor-pointer items-center gap-3 rounded-lg border border-slate-200 p-3 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/50"
                                >
                                    <Checkbox
                                        checked={isChecked}
                                        onCheckedChange={(checked) =>
                                            toggleReadingLevel(level, checked === true)
                                        }
                                    />
                                    <span className="text-sm font-medium text-slate-900 dark:text-slate-100">
                                        {t(`dashboard.reading_levels.${level}`)}
                                    </span>
                                </label>
                            );
                        })}
                    </CardContent>
                </Card>

                <div className="flex flex-wrap items-center justify-end gap-3">
                    <Button
                        type="button"
                        variant="outline"
                        disabled={resetMutation.isPending || updateMutation.isPending}
                        onClick={() => resetMutation.mutate()}
                        className="gap-2 border-slate-300 text-slate-900 dark:border-slate-700 dark:text-slate-100"
                    >
                        <RotateCcw className="h-4 w-4" />
                        {resetMutation.isPending
                            ? t('dashboard.settings.resetting')
                            : t('dashboard.settings.reset')}
                    </Button>
                    <Button
                        type="submit"
                        disabled={!isDirty || updateMutation.isPending}
                        className="gap-2 bg-blue-600 text-white hover:bg-blue-700"
                    >
                        <Save className="h-4 w-4" />
                        {updateMutation.isPending
                            ? t('dashboard.settings.saving')
                            : t('dashboard.settings.save')}
                    </Button>
                </div>
            </form>

            <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                <CardHeader>
                    <CardTitle className="text-lg text-slate-900 dark:text-slate-100">
                        {t('dashboard.settings.sync_title')}
                    </CardTitle>
                    <CardDescription className="text-slate-600 dark:text-slate-400">
                        {t('dashboard.settings.sync_desc')}
                    </CardDescription>
                </CardHeader>
                <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
                    <div className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-3 sm:gap-6">
                        <div>
                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                {t('dashboard.settings.last_sync_status')}
                            </p>
                            <p className="font-semibold text-slate-900 dark:text-slate-100">
                                {resolveSyncStatusLabel(settingsData?.last_sync_status)}
                            </p>
                        </div>
                        <div>
                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                {t('dashboard.settings.last_sync_at')}
                            </p>
                            <p className="font-semibold text-slate-900 dark:text-slate-100">
                                {settingsData?.last_sync_at
                                    ? new Date(settingsData.last_sync_at).toLocaleString()
                                    : t('dashboard.settings.never_synced')}
                            </p>
                        </div>
                        <div>
                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                {t('dashboard.settings.last_sync_rows')}
                            </p>
                            <p className="font-semibold text-slate-900 dark:text-slate-100">
                                {settingsData?.last_sync_rows ?? 0}
                            </p>
                        </div>
                    </div>

                    <Button
                        type="button"
                        disabled={syncMutation.isPending}
                        onClick={() => syncMutation.mutate()}
                        className="gap-2 bg-emerald-600 text-white hover:bg-emerald-700"
                    >
                        <RefreshCw
                            className={`h-4 w-4 ${syncMutation.isPending ? 'animate-spin' : ''}`}
                        />
                        {syncMutation.isPending
                            ? t('dashboard.settings.syncing')
                            : t('dashboard.settings.sync_button')}
                    </Button>
                </CardContent>
            </Card>
        </div>
    );
};

export default DashboardSettings;
