'use client';

import React, { useCallback, useMemo, useState } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useTranslations } from 'next-intl';
import { toast } from 'react-toastify';
import {
    Award,
    BookOpen,
    ClipboardCheck,
    Download,
    GraduationCap,
    TrendingUp,
    Users,
} from 'lucide-react';

import {
    IDashboardFilters,
    IDashboardStudentRow,
    IInterventionPlanDetail,
    TDashboardSortBy,
    TDashboardSortDir,
    TStudentDrawerTab,
} from '@/interfaces/dashboard';
import {
    exportDashboardCsv,
    getDashboardExamsCohorts,
    getDashboardOverview,
    getDashboardStudents,
} from '@/services/dashboard';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import Loading from '@/components/loading/Loading';
import DashboardFilterBar from './DashboardFilterBar';
import OverviewTab from './OverviewTab';
import StudentsTab from './StudentsTab';
import ExamsCohortsTab from './ExamsCohortsTab';
import StudentDetailDrawer from './StudentDetailDrawer';
import InterventionPlanPrintView from './InterventionPlanPrintView';

const PAGE_SIZE = 20;

const EducatorDashboard: React.FC = () => {
    const t = useTranslations();

    const [filters, setFilters] = useState<IDashboardFilters>({});
    const [activeTab, setActiveTab] = useState<string>('overview');
    const [page, setPage] = useState<number>(1);
    const [sortBy, setSortBy] = useState<TDashboardSortBy>('latest_activity');
    const [sortDir, setSortDir] = useState<TDashboardSortDir>('desc');
    const [selectedStudentId, setSelectedStudentId] = useState<string | null>(null);
    const [drawerTab, setDrawerTab] = useState<TStudentDrawerTab>('profile');
    const [printableState, setPrintableState] = useState<{
        plan: IInterventionPlanDetail | null;
        student: IDashboardStudentRow | null;
    }>({ plan: null, student: null });
    const [isExporting, setIsExporting] = useState<boolean>(false);

    const drawerFilters = useMemo(
        () => ({
            exam_id: filters.exam_id,
            start_date: filters.start_date,
            end_date: filters.end_date,
        }),
        [filters.exam_id, filters.start_date, filters.end_date]
    );

    const handleOpenStudentProfile = useCallback((studentId: string) => {
        setDrawerTab('profile');
        setSelectedStudentId(studentId);
    }, []);

    const handleOpenStudentPlan = useCallback((studentId: string) => {
        setDrawerTab('intervention');
        setSelectedStudentId(studentId);
    }, []);

    const handleCloseDrawer = useCallback(() => {
        setSelectedStudentId(null);
        setDrawerTab('profile');
        setPrintableState({ plan: null, student: null });
    }, []);

    const handleRequestPrint = useCallback(() => {
        window.requestAnimationFrame(() => {
            window.print();
        });
    }, []);

    const hasDateError = Boolean(
        filters.start_date && filters.end_date && filters.start_date > filters.end_date
    );

    const handleFiltersChange = useCallback((next: IDashboardFilters) => {
        setFilters(next);
        setPage(1);
    }, []);

    const handleResetFilters = () => {
        setFilters({});
        setPage(1);
    };

    const handleSortChange = (column: TDashboardSortBy) => {
        if (sortBy === column) {
            setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
        } else {
            setSortBy(column);
            setSortDir(column === 'name' ? 'asc' : 'desc');
        }
        setPage(1);
    };

    const overviewQuery = useQuery({
        queryKey: ['dashboard', 'overview', filters],
        queryFn: () => getDashboardOverview(filters),
        enabled: !hasDateError,
        placeholderData: keepPreviousData,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const studentsQuery = useQuery({
        queryKey: ['dashboard', 'students', filters, page, PAGE_SIZE, sortBy, sortDir],
        queryFn: () =>
            getDashboardStudents(filters, {
                page,
                page_size: PAGE_SIZE,
                sort_by: sortBy,
                sort_dir: sortDir,
            }),
        enabled: activeTab === 'students' && !hasDateError,
        placeholderData: keepPreviousData,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const cohortsQuery = useQuery({
        queryKey: ['dashboard', 'exams-cohorts', filters],
        queryFn: () => getDashboardExamsCohorts(filters),
        enabled: activeTab === 'exams_cohorts' && !hasDateError,
        placeholderData: keepPreviousData,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const handleExportCsv = async () => {
        if (hasDateError || isExporting) return;
        setIsExporting(true);
        let url: string | null = null;
        try {
            const blob = await exportDashboardCsv(filters);
            url = window.URL.createObjectURL(blob);
            const anchor = document.createElement('a');
            const dateTag = new Date().toISOString().slice(0, 10).replace(/-/g, '');
            anchor.href = url;
            anchor.download = `aira-dashboard-export-${dateTag}.csv`;
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
        } catch {
            toast.error(t('toast.errors.loading.error_exporting_dashboard'));
        } finally {
            if (url) {
                window.URL.revokeObjectURL(url);
            }
            setIsExporting(false);
        }
    };

    if (overviewQuery.isLoading && !overviewQuery.data) {
        return (
            <div className="flex h-64 w-full items-center justify-center text-slate-900 dark:text-slate-100">
                <Loading style="vertical" text={true} />
            </div>
        );
    }

    if (overviewQuery.isError && !overviewQuery.data) {
        return (
            <div className="mx-auto max-w-2xl p-6 text-slate-900 dark:text-slate-100">
                <Card className="border-rose-200 bg-rose-50 dark:border-rose-900 dark:bg-rose-950/30">
                    <CardContent className="flex flex-col items-start gap-4 p-6">
                        <p className="text-sm font-medium text-rose-700 dark:text-rose-300">
                            {t('dashboard.error_loading')}
                        </p>
                        <Button variant="outline" onClick={() => overviewQuery.refetch()}>
                            {t('dashboard.retry')}
                        </Button>
                    </CardContent>
                </Card>
            </div>
        );
    }

    const overview = overviewQuery.data;
    const roleView = overview?.role_view ?? 'teacher';
    const kpiSettings = overview?.kpi_settings;
    const kpis = overview?.kpis;
    const showSchoolFilter =
        roleView === 'admin' || (overview?.filter_options.schools.length ?? 0) > 1;

    const getKpiScoreColor = (
        score: number | null | undefined,
        target: number,
        intervention: number
    ): string => {
        if (score === null || score === undefined) return 'text-slate-900 dark:text-slate-100';
        if (score >= target) return 'text-emerald-600 dark:text-emerald-400';
        if (score < intervention) return 'text-rose-600 dark:text-rose-400';
        return 'text-amber-600 dark:text-amber-400';
    };

    return (
        <>
            <div className="mx-auto flex w-full max-w-7xl flex-col gap-6 p-4 md:p-6 text-slate-900 dark:text-slate-100 print:hidden">
                <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="flex flex-col gap-1">
                        <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">
                            {t('dashboard.title')}
                        </h1>
                        <p className="text-sm text-slate-600 dark:text-slate-400">
                            {roleView === 'admin'
                                ? t('dashboard.subtitle_admin')
                                : t('dashboard.subtitle_teacher')}
                        </p>
                    </div>

                    <Button
                        type="button"
                        variant="outline"
                        disabled={isExporting || hasDateError}
                        onClick={handleExportCsv}
                        className="gap-2 border-slate-300 bg-white text-slate-900 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 dark:hover:bg-slate-800"
                    >
                        <Download className="h-4 w-4" />
                        {isExporting ? t('dashboard.exporting') : t('dashboard.export_csv')}
                    </Button>
                </div>

                <DashboardFilterBar
                    filters={filters}
                    options={overview?.filter_options}
                    onChange={handleFiltersChange}
                    onReset={handleResetFilters}
                    showSchoolFilter={showSchoolFilter}
                />

                {overviewQuery.isError && overviewQuery.data && (
                    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 dark:border-rose-900 dark:bg-rose-950/30">
                        <p className="text-sm font-medium text-rose-700 dark:text-rose-300">
                            {t('dashboard.error_loading')}
                        </p>
                        <Button
                            size="sm"
                            variant="outline"
                            onClick={() => overviewQuery.refetch()}
                        >
                            {t('dashboard.retry')}
                        </Button>
                    </div>
                )}

                {kpis && (
                    <div
                        className={`grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 transition-opacity ${
                            overviewQuery.isPlaceholderData ? 'opacity-70' : 'opacity-100'
                        }`}
                    >
                        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                            <CardContent className="p-4">
                                <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                    <span>{t('dashboard.kpis.avg_fluency')}</span>
                                    <TrendingUp className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                                </div>
                                <p
                                    className={`mt-2 text-2xl font-bold ${getKpiScoreColor(
                                        kpis.avg_fluency_pct,
                                        kpiSettings?.fluency_target_pct ?? 70,
                                        kpiSettings?.fluency_intervention_pct ?? 50
                                    )}`}
                                >
                                    {kpis.avg_fluency_pct !== null
                                        ? `${kpis.avg_fluency_pct.toFixed(1)}%`
                                        : t('dashboard.na')}
                                </p>
                                <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                                    {t('dashboard.kpis.target_hint', {
                                        target: kpiSettings?.fluency_target_pct ?? 70,
                                    })}
                                </p>
                            </CardContent>
                        </Card>

                        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                            <CardContent className="p-4">
                                <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                    <span>{t('dashboard.kpis.avg_comprehension')}</span>
                                    <BookOpen className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                                </div>
                                <p
                                    className={`mt-2 text-2xl font-bold ${getKpiScoreColor(
                                        kpis.avg_comprehension_pct,
                                        kpiSettings?.comprehension_target_pct ?? 70,
                                        kpiSettings?.comprehension_intervention_pct ?? 50
                                    )}`}
                                >
                                    {kpis.avg_comprehension_pct !== null
                                        ? `${kpis.avg_comprehension_pct.toFixed(1)}%`
                                        : t('dashboard.na')}
                                </p>
                                <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">
                                    {t('dashboard.kpis.target_hint', {
                                        target: kpiSettings?.comprehension_target_pct ?? 70,
                                    })}
                                </p>
                            </CardContent>
                        </Card>

                        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                            <CardContent className="p-4">
                                <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                    <span>{t('dashboard.kpis.students_assessed')}</span>
                                    <Users className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                                </div>
                                <p className="mt-2 text-2xl font-bold text-slate-900 dark:text-slate-100">
                                    {kpis.students_assessed}
                                </p>
                            </CardContent>
                        </Card>

                        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                            <CardContent className="p-4">
                                <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                    <span>{t('dashboard.kpis.classes_covered')}</span>
                                    <GraduationCap className="h-4 w-4 text-sky-600 dark:text-sky-400" />
                                </div>
                                <p className="mt-2 text-2xl font-bold text-slate-900 dark:text-slate-100">
                                    {kpis.classes_covered}
                                </p>
                            </CardContent>
                        </Card>

                        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                            <CardContent className="p-4">
                                <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                    <span>{t('dashboard.kpis.exams_taken')}</span>
                                    <ClipboardCheck className="h-4 w-4 text-purple-600 dark:text-purple-400" />
                                </div>
                                <p className="mt-2 text-2xl font-bold text-slate-900 dark:text-slate-100">
                                    {kpis.exams_taken}
                                </p>
                            </CardContent>
                        </Card>

                        <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                            <CardContent className="p-4">
                                <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
                                    <span>{t('dashboard.kpis.predominant_level')}</span>
                                    <Award className="h-4 w-4 text-amber-600 dark:text-amber-400" />
                                </div>
                                <p className="mt-2 truncate text-base font-bold text-indigo-700 dark:text-indigo-300">
                                    {kpis.predominant_rating
                                        ? t(`dashboard.reading_levels.${kpis.predominant_rating}`)
                                        : t('dashboard.na')}
                                </p>
                            </CardContent>
                        </Card>
                    </div>
                )}

                <Tabs value={activeTab} onValueChange={setActiveTab} className="w-full">
                    <TabsList className="grid w-full max-w-md grid-cols-3 rounded-lg bg-slate-100 p-1 dark:bg-slate-800">
                        <TabsTrigger
                            value="overview"
                            className="rounded-md text-slate-700 data-[state=active]:bg-white data-[state=active]:text-slate-900 data-[state=active]:shadow-sm dark:text-slate-300 dark:data-[state=active]:bg-slate-950 dark:data-[state=active]:text-slate-100"
                        >
                            {t('dashboard.tabs.overview')}
                        </TabsTrigger>
                        <TabsTrigger
                            value="students"
                            className="rounded-md text-slate-700 data-[state=active]:bg-white data-[state=active]:text-slate-900 data-[state=active]:shadow-sm dark:text-slate-300 dark:data-[state=active]:bg-slate-950 dark:data-[state=active]:text-slate-100"
                        >
                            {t('dashboard.tabs.students')}
                        </TabsTrigger>
                        <TabsTrigger
                            value="exams_cohorts"
                            className="rounded-md text-slate-700 data-[state=active]:bg-white data-[state=active]:text-slate-900 data-[state=active]:shadow-sm dark:text-slate-300 dark:data-[state=active]:bg-slate-950 dark:data-[state=active]:text-slate-100"
                        >
                            {t('dashboard.tabs.exams_cohorts')}
                        </TabsTrigger>
                    </TabsList>

                    <TabsContent value="overview" className="mt-4">
                        {overview && (
                            <OverviewTab
                                overview={overview}
                                activeReadingLevel={filters.reading_level}
                                onSelectReadingLevel={(level) =>
                                    handleFiltersChange({ ...filters, reading_level: level })
                                }
                                onSelectStudent={handleOpenStudentProfile}
                                onOpenInterventionPlan={handleOpenStudentPlan}
                            />
                        )}
                    </TabsContent>

                    <TabsContent value="students" className="mt-4">
                        <StudentsTab
                            data={studentsQuery.data}
                            kpiSettings={kpiSettings}
                            isLoading={studentsQuery.isLoading}
                            isError={studentsQuery.isError}
                            isPlaceholderData={studentsQuery.isPlaceholderData}
                            page={page}
                            sortBy={sortBy}
                            sortDir={sortDir}
                            onPageChange={setPage}
                            onSortChange={handleSortChange}
                            onSelectStudent={handleOpenStudentProfile}
                            onOpenInterventionPlan={handleOpenStudentPlan}
                            onRetry={() => studentsQuery.refetch()}
                        />
                    </TabsContent>

                    <TabsContent value="exams_cohorts" className="mt-4">
                        <ExamsCohortsTab
                            data={cohortsQuery.data}
                            roleView={roleView}
                            isLoading={cohortsQuery.isLoading}
                            isError={cohortsQuery.isError}
                            isPlaceholderData={cohortsQuery.isPlaceholderData}
                            onRetry={() => cohortsQuery.refetch()}
                        />
                    </TabsContent>
                </Tabs>

                <StudentDetailDrawer
                    studentId={selectedStudentId}
                    filters={drawerFilters}
                    kpiSettings={kpiSettings}
                    activeTab={drawerTab}
                    onTabChange={setDrawerTab}
                    onPrintableStateChange={setPrintableState}
                    onRequestPrint={handleRequestPrint}
                    onClose={handleCloseDrawer}
                />
            </div>
            <InterventionPlanPrintView
                plan={printableState.plan}
                student={printableState.student}
            />
        </>
    );
};

export default EducatorDashboard;
