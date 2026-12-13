'use client';

import React from 'react';
import { useTranslations } from 'next-intl';
import { Award, CheckCircle2, Sparkles } from 'lucide-react';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

const LADDER_STAGES = [
    'Pré-leitor 1',
    'Pré-leitor 2',
    'Pré-leitor 3',
    'Pré-leitor 4',
    'Leitor Iniciante',
    'Leitor Fluente',
] as const;

interface ReadingLevelLadderProps {
    currentLevel: string | null;
}

const ReadingLevelLadder: React.FC<ReadingLevelLadderProps> = ({ currentLevel }) => {
    const t = useTranslations('dashboard');
    const normalized = currentLevel === 'Leitor' ? 'Leitor Iniciante' : currentLevel;
    const activeIndex = normalized ? LADDER_STAGES.indexOf(normalized as (typeof LADDER_STAGES)[number]) : -1;

    const getEncouragement = (): string => {
        if (normalized === 'Leitor Fluente') return t('student_view.encouragement_fluent');
        if (normalized === 'Leitor Iniciante') return t('student_view.encouragement_reader');
        if (activeIndex >= 0) return t('student_view.encouragement_pre_reader');
        return t('student_view.encouragement_default');
    };

    return (
        <Card className="border-indigo-200 bg-gradient-to-br from-indigo-50 via-white to-sky-50 dark:border-indigo-900/60 dark:from-indigo-950/40 dark:via-slate-900 dark:to-sky-950/30">
            <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                        <Sparkles className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
                        <CardTitle className="text-lg font-bold text-slate-900 dark:text-slate-100">
                            {t('student_view.ladder_title')}
                        </CardTitle>
                    </div>
                    {normalized && (
                        <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-600 px-3 py-1 text-xs font-semibold text-white dark:bg-indigo-500">
                            <Award className="h-3.5 w-3.5" />
                            {t(`reading_levels.${normalized}`)}
                        </span>
                    )}
                </div>
                <CardDescription className="text-sm text-slate-700 dark:text-slate-300">
                    {getEncouragement()}
                </CardDescription>
            </CardHeader>
            <CardContent>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
                    {LADDER_STAGES.map((stage, idx) => {
                        const isReached = activeIndex >= 0 && idx <= activeIndex;
                        const isCurrent = idx === activeIndex;
                        return (
                            <div
                                key={stage}
                                className={`flex flex-col items-center justify-between gap-2 rounded-xl border p-3 text-center transition-all ${
                                    isCurrent
                                        ? 'border-indigo-500 bg-indigo-600 text-white shadow-md dark:border-indigo-400 dark:bg-indigo-500'
                                        : isReached
                                            ? 'border-emerald-200 bg-emerald-50 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200'
                                            : 'border-slate-200 bg-white/80 text-slate-500 dark:border-slate-800 dark:bg-slate-900/60 dark:text-slate-400'
                                }`}
                            >
                                <div className="flex items-center gap-1 text-xs font-semibold">
                                    {isReached ? (
                                        <CheckCircle2 className="h-4 w-4 shrink-0" />
                                    ) : (
                                        <span className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-current text-[10px]">
                                            {idx + 1}
                                        </span>
                                    )}
                                </div>
                                <span className="text-xs font-semibold leading-tight">
                                    {t(`reading_levels.${stage}`)}
                                </span>
                                {isCurrent && (
                                    <span className="rounded-full bg-white/20 px-2 py-0.5 text-[10px] font-medium">
                                        {t('student_view.current_stage')}
                                    </span>
                                )}
                            </div>
                        );
                    })}
                </div>
            </CardContent>
        </Card>
    );
};

export default ReadingLevelLadder;
