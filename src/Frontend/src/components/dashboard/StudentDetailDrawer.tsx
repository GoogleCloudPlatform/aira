'use client';

import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslations } from 'next-intl';
import { useParams } from 'next/navigation';
import Link from 'next/link';
import { CheckCircle2, ExternalLink, Sparkles, XCircle } from 'lucide-react';

import {
    IDashboardSettings,
    IDashboardStudentRow,
    IInterventionPlanDetail,
    TInterventionFilters,
    TStudentDrawerTab,
} from '@/interfaces/dashboard';
import { getDashboardStudentDetail } from '@/services/dashboard';
import {
    Sheet,
    SheetContent,
    SheetDescription,
    SheetHeader,
    SheetTitle,
} from '@/components/ui/sheet';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { Button } from '@/components/ui/button';
import Loading from '@/components/loading/Loading';
import SkillProfileBars from './SkillProfileBars';
import InterventionPlanPanel from './InterventionPlanPanel';

interface StudentDetailDrawerProps {
    studentId: string | null;
    filters: TInterventionFilters;
    kpiSettings?: IDashboardSettings;
    activeTab?: TStudentDrawerTab;
    onTabChange?: (tab: TStudentDrawerTab) => void;
    onPrintableStateChange?: (state: {
        plan: IInterventionPlanDetail | null;
        student: IDashboardStudentRow | null;
    }) => void;
    onRequestPrint?: () => void;
    onClose: () => void;
}

const StudentDetailDrawer: React.FC<StudentDetailDrawerProps> = ({
    studentId,
    filters,
    kpiSettings,
    activeTab = 'profile',
    onTabChange,
    onPrintableStateChange,
    onRequestPrint,
    onClose,
}) => {
    const t = useTranslations('dashboard');
    const params = useParams();
    const locale = String(params?.locale ?? 'pt-BR');
    const [activePlan, setActivePlan] = useState<IInterventionPlanDetail | null>(null);

    const hasDateError = Boolean(
        filters.start_date && filters.end_date && filters.start_date > filters.end_date
    );

    const { data, isLoading, isError, refetch } = useQuery({
        queryKey: ['dashboard', 'student-detail', studentId, filters],
        queryFn: () => getDashboardStudentDetail(studentId as string, filters),
        enabled: Boolean(studentId) && !hasDateError,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const student = data?.student ?? null;
    const canDrillDown = Boolean(data?.can_drill_down_full_result);

    useEffect(() => {
        setActivePlan(null);
    }, [studentId]);

    useEffect(() => {
        if (!studentId) {
            onPrintableStateChange?.({ plan: null, student: null });
            return;
        }
        onPrintableStateChange?.({ plan: activePlan, student });
    }, [activePlan, onPrintableStateChange, student, studentId]);

    return (
        <Sheet open={Boolean(studentId)} onOpenChange={(open) => !open && onClose()}>
            <SheetContent
                side="right"
                className="w-full sm:max-w-2xl overflow-y-auto border-slate-200 bg-white text-slate-900 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-100"
            >
                <SheetHeader className="pb-4 text-left">
                    <SheetTitle className="text-xl font-bold text-slate-900 dark:text-slate-100">
                        {student?.student_name ?? t('drawer.title')}
                    </SheetTitle>
                    <SheetDescription className="text-sm text-slate-600 dark:text-slate-400">
                        {student
                            ? `${student.school_name} • ${student.class_name} (${student.class_grade})`
                            : t('drawer.subtitle')}
                    </SheetDescription>
                </SheetHeader>

                <Tabs
                    value={activeTab}
                    onValueChange={(value) =>
                        onTabChange?.(value as TStudentDrawerTab)
                    }
                    className="w-full"
                >
                    <TabsList className="mb-4 grid w-full grid-cols-2 rounded-lg bg-slate-100 p-1 dark:bg-slate-800">
                        <TabsTrigger
                            value="profile"
                            className="rounded-md text-slate-700 data-[state=active]:bg-white data-[state=active]:text-slate-900 data-[state=active]:shadow-sm dark:text-slate-300 dark:data-[state=active]:bg-slate-950 dark:data-[state=active]:text-slate-100"
                        >
                            {t('intervention_plan.tab_profile')}
                        </TabsTrigger>
                        <TabsTrigger
                            value="intervention"
                            className="inline-flex items-center justify-center gap-1.5 rounded-md text-slate-700 data-[state=active]:bg-white data-[state=active]:text-slate-900 data-[state=active]:shadow-sm dark:text-slate-300 dark:data-[state=active]:bg-slate-950 dark:data-[state=active]:text-slate-100"
                        >
                            <Sparkles className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400" />
                            <span>{t('intervention_plan.tab_plan')}</span>
                        </TabsTrigger>
                    </TabsList>

                    <TabsContent value="profile" className="mt-0">
                        {isLoading && (
                            <div className="flex h-48 items-center justify-center">
                                <Loading style="vertical" text={true} />
                            </div>
                        )}

                        {isError && (
                            <div className="flex flex-col items-start gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 dark:border-rose-900 dark:bg-rose-950/30">
                                <p className="text-sm font-medium text-rose-700 dark:text-rose-300">
                                    {t('drawer.error')}
                                </p>
                                <Button size="sm" variant="outline" onClick={() => refetch()}>
                                    {t('retry')}
                                </Button>
                            </div>
                        )}

                        {!isLoading && !isError && data && (
                            <div className="flex flex-col gap-5 pb-8">
                                {student && (
                                    <div className="grid grid-cols-3 gap-3">
                                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900">
                                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                                {t('students_table.fluency')}
                                            </p>
                                            <p className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">
                                                {student.fluency_pct !== null
                                                    ? `${student.fluency_pct.toFixed(1)}%`
                                                    : t('na')}
                                            </p>
                                        </div>
                                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900">
                                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                                {t('students_table.comprehension')}
                                            </p>
                                            <p className="mt-1 text-lg font-bold text-slate-900 dark:text-slate-100">
                                                {student.comprehension_pct !== null
                                                    ? `${student.comprehension_pct.toFixed(1)}%`
                                                    : t('na')}
                                            </p>
                                        </div>
                                        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900">
                                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                                {t('students_table.reading_level')}
                                            </p>
                                            <p className="mt-1 text-sm font-bold text-indigo-700 dark:text-indigo-300">
                                                {t(`reading_levels.${student.latest_rating}`)}
                                            </p>
                                        </div>
                                    </div>
                                )}

                                <SkillProfileBars
                                    skills={data.skills}
                                    kpiSettings={kpiSettings}
                                    description=""
                                />

                                <div className="flex flex-col gap-3">
                                    <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                                        {t('drawer.exam_history')}
                                    </h3>

                                    {data.exams.length === 0 ? (
                                        <p className="rounded-lg border border-slate-200 p-4 text-sm text-slate-500 dark:border-slate-800 dark:text-slate-400">
                                            {t('drawer.no_exams')}
                                        </p>
                                    ) : (
                                        data.exams.map((exam) => (
                                            <div
                                                key={exam.exam_uuid}
                                                className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-900/60"
                                            >
                                                <div className="flex flex-wrap items-start justify-between gap-2">
                                                    <div>
                                                        <h4 className="font-semibold text-slate-900 dark:text-slate-100">
                                                            {exam.exam_name}
                                                        </h4>
                                                        <p className="text-xs text-slate-500 dark:text-slate-400">
                                                            {exam.exam_grade} • {new Date(exam.completed_at).toLocaleDateString()} •{' '}
                                                            {t(`reading_levels.${exam.reading_level}`)}
                                                        </p>
                                                    </div>
                                                    <div className="flex flex-wrap items-center gap-2">
                                                        <span
                                                            className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                                                                exam.exam_status === 'finished'
                                                                    ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                                                                    : 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                                                            }`}
                                                        >
                                                            {exam.exam_status === 'finished'
                                                                ? t('drawer.status_finished')
                                                                : t('drawer.status_in_progress')}
                                                        </span>

                                                        {exam.exam_status === 'finished' &&
                                                    exam.has_full_result === true &&
                                                    canDrillDown &&
                                                    studentId && (
                                                            <Link
                                                                href={`/${encodeURIComponent(locale)}/users/${encodeURIComponent(studentId)}/results?exam_id=${encodeURIComponent(exam.exam_uuid)}`}
                                                                className="inline-flex items-center gap-1 rounded-md bg-blue-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-blue-700"
                                                            >
                                                                {t('drawer.view_full_result')}
                                                                <ExternalLink className="h-3 w-3" />
                                                            </Link>
                                                        )}
                                                    </div>
                                                </div>

                                                <div className="flex flex-wrap gap-4 text-xs font-medium text-slate-700 dark:text-slate-300">
                                                    <span>
                                                        {t('students_table.fluency')}:{' '}
                                                        <strong>
                                                            {exam.fluency_pct !== null
                                                                ? `${exam.fluency_pct.toFixed(1)}%`
                                                                : t('na')}
                                                        </strong>
                                                    </span>
                                                    <span>
                                                        {t('students_table.comprehension')}:{' '}
                                                        <strong>
                                                            {exam.comprehension_pct !== null
                                                                ? `${exam.comprehension_pct.toFixed(1)}%`
                                                                : t('na')}
                                                        </strong>
                                                    </span>
                                                </div>

                                                <div className="flex flex-col gap-2">
                                                    {exam.questions.map((q) => (
                                                        <div
                                                            key={q.question_uuid}
                                                            className="rounded-lg border border-slate-200 bg-white p-3 text-xs dark:border-slate-800 dark:bg-slate-950"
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
                                                                            {q.fluency_pct !== null
                                                                                ? ` (${q.fluency_pct.toFixed(1)}%)`
                                                                                : ''}
                                                                        </span>
                                                                    )}
                                                                    {q.ai_is_correct === true && (
                                                                        <span className="inline-flex items-center gap-1 rounded bg-emerald-100 px-2 py-0.5 font-medium text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">
                                                                            <CheckCircle2 className="h-3.5 w-3.5" />
                                                                            {t('drawer.correct')}
                                                                        </span>
                                                                    )}
                                                                    {q.ai_is_correct === false && (
                                                                        <span className="inline-flex items-center gap-1 rounded bg-rose-100 px-2 py-0.5 font-medium text-rose-800 dark:bg-rose-950 dark:text-rose-300">
                                                                            <XCircle className="h-3.5 w-3.5" />
                                                                            {t('drawer.incorrect')}
                                                                        </span>
                                                                    )}
                                                                </div>
                                                            </div>
                                                            {q.response_text && (
                                                                <p className="mt-1.5 text-slate-600 dark:text-slate-400">
                                                                    <strong className="text-slate-800 dark:text-slate-200">
                                                                        {t('drawer.response_label')}{' '}
                                                                    </strong>
                                                                    {q.response_text}
                                                                </p>
                                                            )}
                                                            {q.ai_feedback && (
                                                                <p className="mt-1 rounded bg-indigo-50 p-2 text-indigo-900 dark:bg-indigo-950/40 dark:text-indigo-200">
                                                                    <strong>{t('drawer.feedback_label')} </strong>
                                                                    {q.ai_feedback}
                                                                </p>
                                                            )}
                                                        </div>
                                                    ))}
                                                </div>
                                            </div>
                                        ))
                                    )}
                                </div>
                            </div>
                        )}
                    </TabsContent>

                    <TabsContent value="intervention" className="mt-0">
                        {studentId && (
                            <InterventionPlanPanel
                                key={studentId}
                                studentId={studentId}
                                student={student}
                                filters={filters}
                                onPlanReadyForPrint={setActivePlan}
                                onRequestPrint={onRequestPrint}
                            />
                        )}
                    </TabsContent>
                </Tabs>
            </SheetContent>
        </Sheet>
    );
};

export default StudentDetailDrawer;
