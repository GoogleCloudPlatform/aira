'use client';

import React from 'react';
import { useTranslations } from 'next-intl';
import { ArrowUpDown, ChevronLeft, ChevronRight, Sparkles } from 'lucide-react';
import {
    IDashboardSettings,
    IDashboardStudentsPage,
    TDashboardSortBy,
    TDashboardSortDir,
    TInterventionReason,
} from '@/interfaces/dashboard';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@/components/ui/table';
import Loading from '@/components/loading/Loading';

interface StudentsTabProps {
    data?: IDashboardStudentsPage;
    kpiSettings?: IDashboardSettings;
    isLoading: boolean;
    isError?: boolean;
    isPlaceholderData: boolean;
    page: number;
    sortBy: TDashboardSortBy;
    sortDir: TDashboardSortDir;
    onPageChange: (nextPage: number) => void;
    onSortChange: (column: TDashboardSortBy) => void;
    onSelectStudent: (studentId: string) => void;
    onOpenInterventionPlan?: (studentId: string) => void;
    onRetry?: () => void;
}

const StudentsTab: React.FC<StudentsTabProps> = ({
    data,
    kpiSettings,
    isLoading,
    isError,
    isPlaceholderData,
    page,
    sortBy,
    sortDir,
    onPageChange,
    onSortChange,
    onSelectStudent,
    onOpenInterventionPlan,
    onRetry,
}) => {
    const t = useTranslations('dashboard');

    const getScoreClass = (
        score: number | null,
        target: number,
        intervention: number
    ): string => {
        if (score === null) return 'text-slate-500 dark:text-slate-400';
        if (score >= target) return 'font-semibold text-emerald-700 dark:text-emerald-400';
        if (score < intervention) return 'font-semibold text-rose-700 dark:text-rose-400';
        return 'font-semibold text-amber-700 dark:text-amber-400';
    };

    const getReasonLabel = (reason: TInterventionReason): string => {
        if (reason === 'fluency') return t('intervention.reason_fluency');
        if (reason === 'comprehension') return t('intervention.reason_comprehension');
        return t('intervention.reason_pre_reader');
    };

    const renderSortButton = (column: TDashboardSortBy, label: string) => (
        <button
            type="button"
            onClick={() => onSortChange(column)}
            className="inline-flex items-center gap-1 font-semibold text-slate-700 hover:text-slate-900 dark:text-slate-300 dark:hover:text-slate-100"
        >
            <span>{label}</span>
            <ArrowUpDown
                className={`h-3.5 w-3.5 ${
                    sortBy === column ? 'text-blue-600 dark:text-blue-400' : 'text-slate-400'
                }`}
            />
            {sortBy === column && (
                <span className="sr-only">{sortDir}</span>
            )}
        </button>
    );

    if (isLoading && !data) {
        return (
            <div className="flex h-48 items-center justify-center">
                <Loading style="vertical" text={true} />
            </div>
        );
    }

    if (isError) {
        return (
            <Card className="border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/30">
                <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                    <p className="text-sm font-medium text-rose-700 dark:text-rose-300">
                        {t('error_loading')}
                    </p>
                    {onRetry && (
                        <Button size="sm" variant="outline" onClick={onRetry}>
                            {t('retry')}
                        </Button>
                    )}
                </CardContent>
            </Card>
        );
    }

    const items = data?.items ?? [];
    const total = data?.total ?? 0;
    const pages = data?.pages ?? 1;
    const pageSize = data?.page_size ?? 20;
    const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
    const to = Math.min(total, page * pageSize);

    return (
        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
            <CardContent className={`p-0 transition-opacity ${isPlaceholderData ? 'opacity-70' : 'opacity-100'}`}>
                <Table>
                    <TableHeader>
                        <TableRow className="border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-950">
                            <TableHead>{renderSortButton('name', t('students_table.student'))}</TableHead>
                            <TableHead className="text-slate-700 dark:text-slate-300">
                                {t('students_table.school')} / {t('students_table.class')}
                            </TableHead>
                            <TableHead>{renderSortButton('exams', t('students_table.exams'))}</TableHead>
                            <TableHead>{renderSortButton('fluency', t('students_table.fluency'))}</TableHead>
                            <TableHead>
                                {renderSortButton('comprehension', t('students_table.comprehension'))}
                            </TableHead>
                            <TableHead className="text-slate-700 dark:text-slate-300">
                                {t('students_table.reading_level')}
                            </TableHead>
                            <TableHead className="text-slate-700 dark:text-slate-300">
                                {t('students_table.alerts')}
                            </TableHead>
                            <TableHead>
                                {renderSortButton('latest_activity', t('students_table.latest_activity'))}
                            </TableHead>
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {items.length === 0 ? (
                            <TableRow>
                                <TableCell
                                    colSpan={8}
                                    className="py-10 text-center text-sm text-slate-500 dark:text-slate-400"
                                >
                                    {t('no_data')}
                                </TableCell>
                            </TableRow>
                        ) : (
                            items.map((row) => (
                                <TableRow
                                    key={row.student_uuid}
                                    onClick={() => onSelectStudent(row.student_uuid)}
                                    className="cursor-pointer border-slate-200 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/50"
                                >
                                    <TableCell className="font-medium text-slate-900 dark:text-slate-100">
                                        {row.student_name}
                                    </TableCell>
                                    <TableCell className="text-xs text-slate-600 dark:text-slate-400">
                                        <p className="font-medium text-slate-800 dark:text-slate-200">
                                            {row.school_name}
                                        </p>
                                        <p>
                                            {row.class_name} ({row.class_grade})
                                        </p>
                                    </TableCell>
                                    <TableCell className="text-slate-900 dark:text-slate-100">
                                        {row.exams_taken}
                                    </TableCell>
                                    <TableCell
                                        className={getScoreClass(
                                            row.fluency_pct,
                                            kpiSettings?.fluency_target_pct ?? 70,
                                            kpiSettings?.fluency_intervention_pct ?? 50
                                        )}
                                    >
                                        {row.fluency_pct !== null ? `${row.fluency_pct.toFixed(1)}%` : t('na')}
                                    </TableCell>
                                    <TableCell
                                        className={getScoreClass(
                                            row.comprehension_pct,
                                            kpiSettings?.comprehension_target_pct ?? 70,
                                            kpiSettings?.comprehension_intervention_pct ?? 50
                                        )}
                                    >
                                        {row.comprehension_pct !== null
                                            ? `${row.comprehension_pct.toFixed(1)}%`
                                            : t('na')}
                                    </TableCell>
                                    <TableCell>
                                        <span className="inline-flex rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200">
                                            {t(`reading_levels.${row.latest_rating}`)}
                                        </span>
                                    </TableCell>
                                    <TableCell>
                                        {row.intervention_reasons.length === 0 ? (
                                            <span className="inline-flex rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                                                {t('students_table.on_track')}
                                            </span>
                                        ) : (
                                            <div className="flex flex-wrap items-center gap-1">
                                                {row.intervention_reasons.map((reason) => (
                                                    <span
                                                        key={reason}
                                                        className="inline-flex rounded-full bg-rose-100 px-2 py-0.5 text-[11px] font-medium text-rose-800 dark:bg-rose-950 dark:text-rose-300"
                                                    >
                                                        {getReasonLabel(reason)}
                                                    </span>
                                                ))}
                                                <button
                                                    type="button"
                                                    onClick={(e) => {
                                                        e.stopPropagation();
                                                        (onOpenInterventionPlan ?? onSelectStudent)(
                                                            row.student_uuid
                                                        );
                                                    }}
                                                    aria-label={`${t('intervention_plan.quick_cta')} - ${row.student_name}`}
                                                    className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 transition-colors hover:bg-indigo-100 dark:border-indigo-800 dark:bg-indigo-950/60 dark:text-indigo-200 dark:hover:bg-indigo-900/70"
                                                >
                                                    <Sparkles className="h-3 w-3" />
                                                    <span>{t('intervention_plan.quick_cta')}</span>
                                                </button>
                                            </div>
                                        )}
                                    </TableCell>
                                    <TableCell className="text-xs text-slate-600 dark:text-slate-400">
                                        {new Date(row.latest_activity).toLocaleDateString()}
                                    </TableCell>
                                </TableRow>
                            ))
                        )}
                    </TableBody>
                </Table>

                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-4 py-3 text-xs text-slate-600 dark:border-slate-800 dark:text-slate-400">
                    <span>{t('students_table.showing', { from, to, total })}</span>
                    <div className="flex items-center gap-2">
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={page <= 1}
                            onClick={() => onPageChange(page - 1)}
                            className="gap-1 border-slate-300 text-slate-800 dark:border-slate-700 dark:text-slate-200"
                        >
                            <ChevronLeft className="h-4 w-4" />
                            {t('students_table.previous')}
                        </Button>
                        <span className="px-2 font-medium text-slate-900 dark:text-slate-100">
                            {t('students_table.page_of', { page, pages })}
                        </span>
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            disabled={page >= pages}
                            onClick={() => onPageChange(page + 1)}
                            className="gap-1 border-slate-300 text-slate-800 dark:border-slate-700 dark:text-slate-200"
                        >
                            {t('students_table.next')}
                            <ChevronRight className="h-4 w-4" />
                        </Button>
                    </div>
                </div>
            </CardContent>
        </Card>
    );
};

export default StudentsTab;
