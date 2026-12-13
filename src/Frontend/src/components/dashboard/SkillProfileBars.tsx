'use client';

import React from 'react';
import { useTranslations } from 'next-intl';
import { IDashboardSettings, ISkillBreakdownItem } from '@/interfaces/dashboard';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

interface SkillProfileBarsProps {
    skills: ISkillBreakdownItem[];
    kpiSettings?: IDashboardSettings;
    title?: string;
    description?: string;
    studentMode?: boolean;
}

const SkillProfileBars: React.FC<SkillProfileBarsProps> = ({
    skills,
    kpiSettings,
    title,
    description,
    studentMode = false,
}) => {
    const t = useTranslations('dashboard');

    const getBarColor = (skillKey: string, score: number | null): string => {
        if (score === null) return 'bg-slate-300 dark:bg-slate-700';
        const isFluency = skillKey === 'oral_reading_fluency';
        const target = isFluency
            ? (kpiSettings?.fluency_target_pct ?? 70)
            : (kpiSettings?.comprehension_target_pct ?? 70);
        const intervention = isFluency
            ? (kpiSettings?.fluency_intervention_pct ?? 50)
            : (kpiSettings?.comprehension_intervention_pct ?? 50);

        if (score >= target) return 'bg-emerald-500 dark:bg-emerald-400';
        if (score < intervention) {
            return studentMode
                ? 'bg-sky-500 dark:bg-sky-400'
                : 'bg-rose-500 dark:bg-rose-400';
        }
        return 'bg-amber-500 dark:bg-amber-400';
    };

    const getScoreBadgeClass = (skillKey: string, score: number | null): string => {
        if (score === null) {
            return 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400';
        }
        const isFluency = skillKey === 'oral_reading_fluency';
        const target = isFluency
            ? (kpiSettings?.fluency_target_pct ?? 70)
            : (kpiSettings?.comprehension_target_pct ?? 70);
        const intervention = isFluency
            ? (kpiSettings?.fluency_intervention_pct ?? 50)
            : (kpiSettings?.comprehension_intervention_pct ?? 50);

        if (score >= target) {
            return 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300';
        }
        if (score < intervention) {
            return studentMode
                ? 'bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300'
                : 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300';
        }
        return 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300';
    };

    return (
        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
            <CardHeader className="pb-3">
                <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100">
                    {title ?? t('charts.skills_breakdown')}
                </CardTitle>
                {description !== '' && (
                    <CardDescription className="text-xs text-slate-600 dark:text-slate-400">
                        {description ?? t('charts.skills_breakdown_desc')}
                    </CardDescription>
                )}
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
                {skills.map((item) => {
                    const widthPct = item.score_pct !== null ? Math.max(2, Math.min(100, item.score_pct)) : 0;
                    return (
                        <div key={item.skill_key} className="flex flex-col gap-1.5">
                            <div className="flex items-center justify-between gap-2 text-sm">
                                <span className="font-medium text-slate-800 dark:text-slate-200">
                                    {t(`skills.${item.skill_key}`)}
                                </span>
                                <div className="flex items-center gap-2 shrink-0">
                                    <span className="text-xs text-slate-500 dark:text-slate-400">
                                        {t('charts.questions_count', { count: item.question_count })}
                                    </span>
                                    <span
                                        className={`inline-flex min-w-[3.5rem] justify-center rounded-full px-2 py-0.5 text-xs font-semibold ${getScoreBadgeClass(item.skill_key, item.score_pct)}`}
                                    >
                                        {item.score_pct !== null ? `${item.score_pct.toFixed(1)}%` : t('na')}
                                    </span>
                                </div>
                            </div>
                            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                                <div
                                    className={`h-full rounded-full transition-all duration-300 ${getBarColor(item.skill_key, item.score_pct)}`}
                                    style={{ width: `${widthPct}%` }}
                                />
                            </div>
                        </div>
                    );
                })}
            </CardContent>
        </Card>
    );
};

export default SkillProfileBars;
