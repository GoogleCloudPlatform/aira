'use client';

import React from 'react';
import { useTranslations } from 'next-intl';
import { AlertTriangle, ChevronRight, Sparkles, TrendingUp } from 'lucide-react';
import {
    IDashboardOverview,
    TInterventionReason,
} from '@/interfaces/dashboard';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import SkillProfileBars from './SkillProfileBars';

interface OverviewTabProps {
    overview: IDashboardOverview;
    activeReadingLevel?: string;
    onSelectReadingLevel: (level?: string) => void;
    onSelectStudent: (studentId: string) => void;
    onOpenInterventionPlan?: (studentId: string) => void;
}

const LEVEL_BAR_COLORS: Record<string, string> = {
    'Pré-leitor 1': 'bg-rose-500 dark:bg-rose-400',
    'Pré-leitor 2': 'bg-orange-500 dark:bg-orange-400',
    'Pré-leitor 3': 'bg-amber-500 dark:bg-amber-400',
    'Pré-leitor 4': 'bg-yellow-500 dark:bg-yellow-400',
    'Leitor Iniciante': 'bg-sky-500 dark:bg-sky-400',
    'Leitor Fluente': 'bg-emerald-500 dark:bg-emerald-400',
    'Sem Classificação': 'bg-slate-400 dark:bg-slate-600',
};

const OverviewTab: React.FC<OverviewTabProps> = ({
    overview,
    activeReadingLevel,
    onSelectReadingLevel,
    onSelectStudent,
    onOpenInterventionPlan,
}) => {
    const t = useTranslations('dashboard');

    const getReasonBadge = (reason: TInterventionReason): { label: string; className: string } => {
        if (reason === 'fluency') {
            return {
                label: t('intervention.reason_fluency'),
                className: 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300',
            };
        }
        if (reason === 'comprehension') {
            return {
                label: t('intervention.reason_comprehension'),
                className: 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300',
            };
        }
        return {
            label: t('intervention.reason_pre_reader'),
            className: 'bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300',
        };
    };

    return (
        <div className="flex flex-col gap-6">
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                    <CardHeader className="pb-3">
                        <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100">
                            {t('charts.reading_level_distribution')}
                        </CardTitle>
                        <CardDescription className="text-xs text-slate-600 dark:text-slate-400">
                            {t('charts.reading_level_distribution_desc')}
                        </CardDescription>
                    </CardHeader>
                    <CardContent className="flex flex-col gap-3">
                        {overview.reading_level_distribution.length === 0 ? (
                            <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                                {t('no_data')}
                            </p>
                        ) : (
                            overview.reading_level_distribution.map((bucket) => {
                                const isSelected = activeReadingLevel === bucket.level;
                                const barColor =
                                    LEVEL_BAR_COLORS[bucket.level] ?? 'bg-blue-500 dark:bg-blue-400';
                                return (
                                    <button
                                        key={bucket.level}
                                        type="button"
                                        onClick={() =>
                                            onSelectReadingLevel(isSelected ? undefined : bucket.level)
                                        }
                                        className={`flex w-full flex-col gap-1.5 rounded-lg border p-2.5 text-left transition-colors ${
                                            isSelected
                                                ? 'border-blue-500 bg-blue-50/70 dark:border-blue-400 dark:bg-blue-950/30'
                                                : 'border-transparent hover:bg-slate-50 dark:hover:bg-slate-800/50'
                                        }`}
                                    >
                                        <div className="flex items-center justify-between text-sm">
                                            <span className="font-medium text-slate-900 dark:text-slate-100">
                                                {t(`reading_levels.${bucket.level}`)}
                                            </span>
                                            <span className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                                                {bucket.count} ({bucket.percentage.toFixed(1)}%)
                                            </span>
                                        </div>
                                        <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                                            <div
                                                className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                                                style={{
                                                    width: `${Math.max(2, Math.min(100, bucket.percentage))}%`,
                                                }}
                                            />
                                        </div>
                                    </button>
                                );
                            })
                        )}
                    </CardContent>
                </Card>

                <SkillProfileBars
                    skills={overview.skills_breakdown}
                    kpiSettings={overview.kpi_settings}
                />
            </div>

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                    <CardHeader className="pb-3">
                        <div className="flex items-center justify-between gap-2">
                            <div>
                                <CardTitle className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-slate-100">
                                    <TrendingUp className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                                    {t('charts.progress_timeline')}
                                </CardTitle>
                                <CardDescription className="text-xs text-slate-600 dark:text-slate-400">
                                    {t('charts.progress_timeline_desc')}
                                </CardDescription>
                            </div>
                            <div className="flex items-center gap-3 text-xs font-medium text-slate-600 dark:text-slate-400">
                                <span className="inline-flex items-center gap-1">
                                    <span className="h-2.5 w-2.5 rounded-full bg-blue-500" />
                                    {t('charts.fluency_series')}
                                </span>
                                <span className="inline-flex items-center gap-1">
                                    <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
                                    {t('charts.comprehension_series')}
                                </span>
                            </div>
                        </div>
                    </CardHeader>
                    <CardContent className="flex flex-col gap-4">
                        {overview.progress_timeline.length === 0 ? (
                            <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                                {t('no_data')}
                            </p>
                        ) : (
                            overview.progress_timeline.map((pt) => (
                                <div key={pt.exam_uuid} className="flex flex-col gap-1.5">
                                    <div className="flex items-center justify-between gap-2 text-xs">
                                        <span className="truncate font-semibold text-slate-800 dark:text-slate-200">
                                            {pt.exam_name}
                                        </span>
                                        <span className="shrink-0 text-slate-500 dark:text-slate-400">
                                            {pt.date} • {t('charts.students_count', { count: pt.students_count })}
                                        </span>
                                    </div>
                                    <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                                        <div className="flex items-center gap-2">
                                            <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                                                <div
                                                    className="h-full rounded-full bg-blue-500 dark:bg-blue-400"
                                                    style={{ width: `${pt.fluency_pct ?? 0}%` }}
                                                />
                                            </div>
                                            <span className="w-12 text-right text-xs font-medium text-slate-700 dark:text-slate-300">
                                                {pt.fluency_pct !== null ? `${pt.fluency_pct.toFixed(1)}%` : t('na')}
                                            </span>
                                        </div>
                                        <div className="flex items-center gap-2">
                                            <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                                                <div
                                                    className="h-full rounded-full bg-emerald-500 dark:bg-emerald-400"
                                                    style={{ width: `${pt.comprehension_pct ?? 0}%` }}
                                                />
                                            </div>
                                            <span className="w-12 text-right text-xs font-medium text-slate-700 dark:text-slate-300">
                                                {pt.comprehension_pct !== null
                                                    ? `${pt.comprehension_pct.toFixed(1)}%`
                                                    : t('na')}
                                            </span>
                                        </div>
                                    </div>
                                </div>
                            ))
                        )}
                    </CardContent>
                </Card>

                <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                    <CardHeader className="pb-3">
                        <CardTitle className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-slate-100">
                            <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400" />
                            {t('intervention.title')}
                        </CardTitle>
                        <CardDescription className="text-xs text-slate-600 dark:text-slate-400">
                            {t('intervention.subtitle')}
                        </CardDescription>
                    </CardHeader>
                    <CardContent className="flex max-h-96 flex-col gap-2 overflow-y-auto">
                        {overview.intervention_students.length === 0 ? (
                            <p className="py-8 text-center text-sm text-emerald-700 dark:text-emerald-400">
                                {t('intervention.none')}
                            </p>
                        ) : (
                            overview.intervention_students.map((stu) => (
                                <div
                                    key={stu.student_uuid}
                                    role="group"
                                    aria-label={stu.student_name}
                                    className="flex w-full items-center gap-2 rounded-lg border border-slate-200 p-2.5 transition-colors hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/60"
                                >
                                    <button
                                        type="button"
                                        onClick={() => onSelectStudent(stu.student_uuid)}
                                        className="flex min-w-0 flex-1 items-center justify-between gap-3 text-left"
                                    >
                                        <div className="min-w-0 flex-1">
                                            <p className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100">
                                                {stu.student_name}
                                            </p>
                                            <p className="truncate text-xs text-slate-500 dark:text-slate-400">
                                                {stu.school_name} • {stu.class_name} ({stu.class_grade})
                                            </p>
                                            <div className="mt-1.5 flex flex-wrap gap-1.5">
                                                {stu.reasons.map((reason) => {
                                                    const badge = getReasonBadge(reason);
                                                    return (
                                                        <span
                                                            key={reason}
                                                            className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${badge.className}`}
                                                        >
                                                            {badge.label}
                                                        </span>
                                                    );
                                                })}
                                            </div>
                                        </div>
                                        <div className="flex shrink-0 items-center gap-2 text-right text-xs">
                                            <div>
                                                <p className="font-semibold text-slate-900 dark:text-slate-100">
                                                    {stu.fluency_pct !== null ? `${stu.fluency_pct.toFixed(1)}%` : t('na')}
                                                </p>
                                                <p className="text-slate-500 dark:text-slate-400">
                                                    {stu.comprehension_pct !== null
                                                        ? `${stu.comprehension_pct.toFixed(1)}%`
                                                        : t('na')}
                                                </p>
                                            </div>
                                            <ChevronRight className="h-4 w-4 text-slate-400" />
                                        </div>
                                    </button>
                                    <button
                                        type="button"
                                        onClick={() =>
                                            (onOpenInterventionPlan ?? onSelectStudent)(stu.student_uuid)
                                        }
                                        aria-label={`${t('intervention_plan.quick_cta')} - ${stu.student_name}`}
                                        className="inline-flex shrink-0 items-center gap-1 rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 text-xs font-medium text-indigo-700 transition-colors hover:bg-indigo-100 dark:border-indigo-800 dark:bg-indigo-950/60 dark:text-indigo-200 dark:hover:bg-indigo-900/70"
                                    >
                                        <Sparkles className="h-3.5 w-3.5" />
                                        <span>{t('intervention_plan.quick_cta')}</span>
                                    </button>
                                </div>
                            ))
                        )}
                    </CardContent>
                </Card>
            </div>
        </div>
    );
};

export default OverviewTab;
