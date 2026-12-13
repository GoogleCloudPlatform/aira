'use client';

import React, { useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useTranslations } from 'next-intl';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import {
    Award,
    BookOpen,
    CheckCircle2,
    ChevronDown,
    ChevronUp,
    ClipboardCheck,
    ExternalLink,
    RotateCcw,
    TrendingUp,
    XCircle,
} from 'lucide-react';

import { useAuth } from '@/context/auth';
import { IDashboardFilters } from '@/interfaces/dashboard';
import {
    getDashboardOverview,
    getDashboardStudentDetail,
} from '@/services/dashboard';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from '@/components/ui/select';
import Loading from '@/components/loading/Loading';
import ReadingLevelLadder from './ReadingLevelLadder';
import SkillProfileBars from './SkillProfileBars';

const ALL_VALUE = '__all__';

const StudentDashboard: React.FC = () => {
    const t = useTranslations('dashboard');
    const { user } = useAuth();
    const params = useParams();
    const locale = String(params?.locale ?? 'pt-BR');
    const studentId = user?.user_id;

    const [filters, setFilters] = useState<
        Pick<IDashboardFilters, 'exam_id' | 'start_date' | 'end_date'>
    >({});
    const [expandedExams, setExpandedExams] = useState<Record<string, boolean>>({});

    const hasDateError = Boolean(
        filters.start_date && filters.end_date && filters.start_date > filters.end_date
    );

    const overviewQuery = useQuery({
        queryKey: ['dashboard', 'overview', 'student', studentId, filters],
        queryFn: () => getDashboardOverview(filters),
        enabled: Boolean(studentId) && !hasDateError,
        placeholderData: keepPreviousData,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const detailQuery = useQuery({
        queryKey: ['dashboard', 'student-detail', studentId, filters],
        queryFn: () => getDashboardStudentDetail(studentId as string, filters),
        enabled: Boolean(studentId) && !hasDateError,
        placeholderData: keepPreviousData,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const toggleExam = (examId: string) => {
        setExpandedExams((prev) => ({ ...prev, [examId]: !prev[examId] }));
    };

    const hasActiveFilters = Boolean(
        filters.exam_id || filters.start_date || filters.end_date
    );

    if ((overviewQuery.isLoading || detailQuery.isLoading) && !overviewQuery.data) {
        return (
            <div className="flex h-64 w-full items-center justify-center text-slate-900 dark:text-slate-100">
                <Loading style="vertical" text={true} />
            </div>
        );
    }

    if (overviewQuery.isError && !overviewQuery.data) {
        return (
            <div className="mx-auto max-w-2xl p-6 text-slate-900 dark:text-slate-100">
                <Card className="border-amber-200 bg-amber-50 dark:border-amber-900 dark:bg-amber-950/30">
                    <CardContent className="flex flex-col items-start gap-4 p-6">
                        <p className="text-sm font-medium text-slate-800 dark:text-slate-200">
                            {t('error_loading')}
                        </p>
                        <Button variant="outline" onClick={() => overviewQuery.refetch()}>
                            {t('retry')}
                        </Button>
                    </CardContent>
                </Card>
            </div>
        );
    }

    const overview = overviewQuery.data;
    const detail = detailQuery.data;
    const kpis = overview?.kpis;
    const exams = detail?.exams ?? [];
    const currentLevel = detail?.student?.latest_rating ?? kpis?.predominant_rating ?? null;

    return (
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 p-4 md:p-6 text-slate-900 dark:text-slate-100">
            <div className="flex flex-col gap-1">
                <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
                    {t('student_title')}
                </h1>
                <p className="text-sm text-slate-600 dark:text-slate-400">
                    {t('student_subtitle')}
                </p>
            </div>

            <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
                    <Select
                        value={filters.exam_id ?? ALL_VALUE}
                        onValueChange={(value) =>
                            setFilters((prev) => ({
                                ...prev,
                                exam_id: value === ALL_VALUE ? undefined : value,
                            }))
                        }
                    >
                        <SelectTrigger className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
                            <SelectValue placeholder={t('filters.all_exams')} />
                        </SelectTrigger>
                        <SelectContent>
                            <SelectItem value={ALL_VALUE}>{t('filters.all_exams')}</SelectItem>
                            {(overview?.filter_options.exams ?? []).map((exam) => (
                                <SelectItem key={exam.id} value={exam.id}>
                                    {exam.name}
                                </SelectItem>
                            ))}
                        </SelectContent>
                    </Select>

                    <Input
                        type="date"
                        aria-label={t('filters.start_date')}
                        value={filters.start_date ?? ''}
                        onChange={(e) =>
                            setFilters((prev) => ({
                                ...prev,
                                start_date: e.target.value || undefined,
                            }))
                        }
                        className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                    />

                    <Input
                        type="date"
                        aria-label={t('filters.end_date')}
                        value={filters.end_date ?? ''}
                        onChange={(e) =>
                            setFilters((prev) => ({
                                ...prev,
                                end_date: e.target.value || undefined,
                            }))
                        }
                        className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                    />

                    <div className="flex items-center">
                        {hasActiveFilters && (
                            <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                onClick={() => setFilters({})}
                                className="gap-1.5 border-slate-300 text-slate-800 dark:border-slate-700 dark:text-slate-200"
                            >
                                <RotateCcw className="h-3.5 w-3.5" />
                                {t('clear_filters')}
                            </Button>
                        )}
                    </div>
                </div>

                {hasDateError && (
                    <p className="text-xs font-medium text-amber-700 dark:text-amber-400">
                        {t('filters.invalid_date_range')}
                    </p>
                )}
            </div>

            <ReadingLevelLadder currentLevel={currentLevel} />

            {kpis && (
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                        <CardContent className="p-4">
                            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                <span>{t('kpis.my_fluency')}</span>
                                <TrendingUp className="h-4 w-4 text-sky-600 dark:text-sky-400" />
                            </div>
                            <p className="mt-2 text-2xl font-bold text-sky-700 dark:text-sky-400">
                                {kpis.avg_fluency_pct !== null
                                    ? `${kpis.avg_fluency_pct.toFixed(1)}%`
                                    : t('na')}
                            </p>
                        </CardContent>
                    </Card>

                    <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                        <CardContent className="p-4">
                            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                <span>{t('kpis.my_comprehension')}</span>
                                <BookOpen className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                            </div>
                            <p className="mt-2 text-2xl font-bold text-emerald-700 dark:text-emerald-400">
                                {kpis.avg_comprehension_pct !== null
                                    ? `${kpis.avg_comprehension_pct.toFixed(1)}%`
                                    : t('na')}
                            </p>
                        </CardContent>
                    </Card>

                    <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                        <CardContent className="p-4">
                            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                <span>{t('kpis.my_exams')}</span>
                                <ClipboardCheck className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                            </div>
                            <p className="mt-2 text-2xl font-bold text-slate-900 dark:text-slate-100">
                                {kpis.exams_taken}
                            </p>
                        </CardContent>
                    </Card>

                    <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                        <CardContent className="p-4">
                            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                <span>{t('kpis.my_reading_level')}</span>
                                <Award className="h-4 w-4 text-amber-600 dark:text-amber-400" />
                            </div>
                            <p className="mt-2 truncate text-base font-bold text-indigo-700 dark:text-indigo-300">
                                {currentLevel ? t(`reading_levels.${currentLevel}`) : t('na')}
                            </p>
                        </CardContent>
                    </Card>
                </div>
            )}

            <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                <SkillProfileBars
                    skills={overview?.skills_breakdown ?? []}
                    kpiSettings={overview?.kpi_settings}
                    title={t('student_view.skills_title')}
                    studentMode={true}
                />

                <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                    <CardHeader className="pb-3">
                        <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100">
                            {t('student_view.timeline_title')}
                        </CardTitle>
                        <CardDescription className="text-xs text-slate-600 dark:text-slate-400">
                            {t('charts.progress_timeline_desc')}
                        </CardDescription>
                    </CardHeader>
                    <CardContent className="flex flex-col gap-4">
                        {(overview?.progress_timeline ?? []).length === 0 ? (
                            <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                                {t('no_data_student')}
                            </p>
                        ) : (
                            (overview?.progress_timeline ?? []).map((pt) => (
                                <div key={pt.exam_uuid} className="flex flex-col gap-1.5">
                                    <div className="flex items-center justify-between text-xs">
                                        <span className="truncate font-semibold text-slate-800 dark:text-slate-200">
                                            {pt.exam_name}
                                        </span>
                                        <span className="shrink-0 text-slate-500 dark:text-slate-400">
                                            {pt.date}
                                        </span>
                                    </div>
                                    <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                                        <div className="flex items-center gap-2">
                                            <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
                                                <div
                                                    className="h-full rounded-full bg-sky-500 dark:bg-sky-400"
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
            </div>

            <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                <CardHeader className="pb-3">
                    <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100">
                        {t('student_view.recent_exams_title')}
                    </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col gap-3">
                    {detailQuery.isError ? (
                        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 dark:border-rose-900 dark:bg-rose-950/30">
                            <p className="text-sm font-medium text-rose-700 dark:text-rose-300">
                                {t('error_loading')}
                            </p>
                            <Button
                                size="sm"
                                variant="outline"
                                onClick={() => detailQuery.refetch()}
                            >
                                {t('retry')}
                            </Button>
                        </div>
                    ) : exams.length === 0 ? (
                        <p className="py-6 text-center text-sm text-slate-500 dark:text-slate-400">
                            {t('no_data_student')}
                        </p>
                    ) : (
                        exams.map((exam) => {
                            const isExpanded = Boolean(expandedExams[exam.exam_uuid]);
                            return (
                                <div
                                    key={exam.exam_uuid}
                                    className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-950/50"
                                >
                                    <div className="flex flex-wrap items-center justify-between gap-3">
                                        <div>
                                            <h3 className="font-semibold text-slate-900 dark:text-slate-100">
                                                {exam.exam_name}
                                            </h3>
                                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                                {exam.exam_grade} • {new Date(exam.completed_at).toLocaleDateString()} •{' '}
                                                {t(`reading_levels.${exam.reading_level}`)}
                                            </p>
                                        </div>

                                        <div className="flex flex-wrap items-center gap-2">
                                            <span className="rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold text-sky-800 dark:bg-sky-950 dark:text-sky-300">
                                                {t('charts.fluency_series')}:{' '}
                                                {exam.fluency_pct !== null
                                                    ? `${exam.fluency_pct.toFixed(1)}%`
                                                    : t('na')}
                                            </span>
                                            <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                                                {t('charts.comprehension_series')}:{' '}
                                                {exam.comprehension_pct !== null
                                                    ? `${exam.comprehension_pct.toFixed(1)}%`
                                                    : t('na')}
                                            </span>

                                            {exam.exam_status === 'finished' &&
                                                exam.has_full_result === true &&
                                                studentId && (
                                                <Link
                                                    href={`/${encodeURIComponent(locale)}/users/${encodeURIComponent(studentId)}/results?exam_id=${encodeURIComponent(exam.exam_uuid)}`}
                                                    className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-indigo-700"
                                                >
                                                    {t('drawer.view_full_result')}
                                                    <ExternalLink className="h-3 w-3" />
                                                </Link>
                                            )}

                                            <Button
                                                type="button"
                                                variant="ghost"
                                                size="sm"
                                                onClick={() => toggleExam(exam.exam_uuid)}
                                                className="gap-1 text-xs text-slate-700 dark:text-slate-300"
                                            >
                                                {isExpanded
                                                    ? t('student_view.collapse_questions')
                                                    : t('student_view.expand_questions')}
                                                {isExpanded ? (
                                                    <ChevronUp className="h-4 w-4" />
                                                ) : (
                                                    <ChevronDown className="h-4 w-4" />
                                                )}
                                            </Button>
                                        </div>
                                    </div>

                                    {isExpanded && (
                                        <div className="mt-3 flex flex-col gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
                                            {exam.questions.map((q) => (
                                                <div
                                                    key={q.question_uuid}
                                                    className="rounded-lg border border-slate-200 bg-white p-3 text-xs dark:border-slate-800 dark:bg-slate-900"
                                                >
                                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                                        <span className="font-semibold text-slate-800 dark:text-slate-200">
                                                            {q.question_name || t('drawer.question_fallback')}
                                                        </span>
                                                        <div className="flex items-center gap-2">
                                                            {q.hits !== null && q.total_words !== null && (
                                                                <span className="rounded bg-slate-100 px-2 py-0.5 font-medium text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                                                                    {t('drawer.words_hit', {
                                                                        hits: q.hits,
                                                                        total: q.total_words,
                                                                    })}
                                                                </span>
                                                            )}
                                                            {q.ai_is_correct === true && (
                                                                <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 font-medium text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                                                                    <CheckCircle2 className="h-3.5 w-3.5" />
                                                                    {t('drawer.correct')}
                                                                </span>
                                                            )}
                                                            {q.ai_is_correct === false && (
                                                                <span className="inline-flex items-center gap-1 rounded bg-amber-100 px-2 py-0.5 font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-300">
                                                                    <XCircle className="h-3.5 w-3.5" />
                                                                    {t('drawer.incorrect')}
                                                                </span>
                                                            )}
                                                        </div>
                                                    </div>
                                                    {q.ai_feedback && (
                                                        <p className="mt-1.5 rounded bg-indigo-50 p-2 text-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-200">
                                                            <strong>{t('drawer.feedback_label')} </strong>
                                                            {q.ai_feedback}
                                                        </p>
                                                    )}
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            );
                        })
                    )}
                </CardContent>
            </Card>
        </div>
    );
};

export default StudentDashboard;
