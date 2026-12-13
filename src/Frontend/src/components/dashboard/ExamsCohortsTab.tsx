'use client';

import React from 'react';
import { useTranslations } from 'next-intl';
import { Building2, ClipboardList, GraduationCap } from 'lucide-react';
import {
    IDashboardExamsCohorts,
    TDashboardRoleView,
} from '@/interfaces/dashboard';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@/components/ui/table';
import Loading from '@/components/loading/Loading';

interface ExamsCohortsTabProps {
    data?: IDashboardExamsCohorts;
    roleView: TDashboardRoleView;
    isLoading: boolean;
    isError?: boolean;
    isPlaceholderData: boolean;
    onRetry?: () => void;
}

const ExamsCohortsTab: React.FC<ExamsCohortsTabProps> = ({
    data,
    roleView,
    isLoading,
    isError,
    isPlaceholderData,
    onRetry,
}) => {
    const t = useTranslations('dashboard');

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

    const exams = data?.exams ?? [];
    const classes = data?.classes ?? [];
    const schools = data?.schools ?? [];
    const showSchools = roleView === 'admin' || schools.length > 1;

    return (
        <div className={`flex flex-col gap-6 transition-opacity ${isPlaceholderData ? 'opacity-70' : 'opacity-100'}`}>
            <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                <CardHeader className="pb-3">
                    <CardTitle className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-slate-100">
                        <ClipboardList className="h-4 w-4 text-blue-600 dark:text-blue-400" />
                        {t('cohorts.exams_title')}
                    </CardTitle>
                </CardHeader>
                <CardContent className="p-0">
                    <Table>
                        <TableHeader>
                            <TableRow className="border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-950">
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.exam_name')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.grade')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.students_assessed')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.fluency')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.comprehension')}</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {exams.length === 0 ? (
                                <TableRow>
                                    <TableCell colSpan={5} className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                                        {t('no_data')}
                                    </TableCell>
                                </TableRow>
                            ) : (
                                exams.map((exam) => (
                                    <TableRow key={exam.exam_uuid} className="border-slate-200 dark:border-slate-800">
                                        <TableCell className="font-medium text-slate-900 dark:text-slate-100">
                                            {exam.exam_name}
                                        </TableCell>
                                        <TableCell className="text-slate-600 dark:text-slate-400">{exam.exam_grade}</TableCell>
                                        <TableCell className="text-slate-900 dark:text-slate-100">{exam.students_assessed}</TableCell>
                                        <TableCell className="font-semibold text-blue-700 dark:text-blue-400">
                                            {exam.fluency_pct !== null ? `${exam.fluency_pct.toFixed(1)}%` : t('na')}
                                        </TableCell>
                                        <TableCell className="font-semibold text-emerald-700 dark:text-emerald-400">
                                            {exam.comprehension_pct !== null
                                                ? `${exam.comprehension_pct.toFixed(1)}%`
                                                : t('na')}
                                        </TableCell>
                                    </TableRow>
                                ))
                            )}
                        </TableBody>
                    </Table>
                </CardContent>
            </Card>

            <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                <CardHeader className="pb-3">
                    <CardTitle className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-slate-100">
                        <GraduationCap className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                        {t('cohorts.classes_title')}
                    </CardTitle>
                </CardHeader>
                <CardContent className="p-0">
                    <Table>
                        <TableHeader>
                            <TableRow className="border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-950">
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.class_name')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.school_name')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.grade')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.students_assessed')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.exams_taken')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.fluency')}</TableHead>
                                <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.comprehension')}</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {classes.length === 0 ? (
                                <TableRow>
                                    <TableCell colSpan={7} className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                                        {t('no_data')}
                                    </TableCell>
                                </TableRow>
                            ) : (
                                classes.map((cls) => (
                                    <TableRow key={cls.class_uuid} className="border-slate-200 dark:border-slate-800">
                                        <TableCell className="font-medium text-slate-900 dark:text-slate-100">{cls.class_name}</TableCell>
                                        <TableCell className="text-slate-600 dark:text-slate-400">{cls.school_name}</TableCell>
                                        <TableCell className="text-slate-600 dark:text-slate-400">{cls.class_grade}</TableCell>
                                        <TableCell className="text-slate-900 dark:text-slate-100">{cls.students_assessed}</TableCell>
                                        <TableCell className="text-slate-900 dark:text-slate-100">{cls.exams_taken}</TableCell>
                                        <TableCell className="font-semibold text-blue-700 dark:text-blue-400">
                                            {cls.fluency_pct !== null ? `${cls.fluency_pct.toFixed(1)}%` : t('na')}
                                        </TableCell>
                                        <TableCell className="font-semibold text-emerald-700 dark:text-emerald-400">
                                            {cls.comprehension_pct !== null
                                                ? `${cls.comprehension_pct.toFixed(1)}%`
                                                : t('na')}
                                        </TableCell>
                                    </TableRow>
                                ))
                            )}
                        </TableBody>
                    </Table>
                </CardContent>
            </Card>

            {showSchools && (
                <Card className="border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
                    <CardHeader className="pb-3">
                        <CardTitle className="flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-slate-100">
                            <Building2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                            {t('cohorts.schools_title')}
                        </CardTitle>
                    </CardHeader>
                    <CardContent className="p-0">
                        <Table>
                            <TableHeader>
                                <TableRow className="border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-950">
                                    <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.school_name')}</TableHead>
                                    <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.classes_count')}</TableHead>
                                    <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.students_assessed')}</TableHead>
                                    <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.exams_taken')}</TableHead>
                                    <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.fluency')}</TableHead>
                                    <TableHead className="text-slate-700 dark:text-slate-300">{t('cohorts.comprehension')}</TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {schools.length === 0 ? (
                                    <TableRow>
                                        <TableCell colSpan={6} className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                                            {t('no_data')}
                                        </TableCell>
                                    </TableRow>
                                ) : (
                                    schools.map((school) => (
                                        <TableRow key={school.school_uuid} className="border-slate-200 dark:border-slate-800">
                                            <TableCell className="font-medium text-slate-900 dark:text-slate-100">
                                                {school.school_name}
                                            </TableCell>
                                            <TableCell className="text-slate-900 dark:text-slate-100">{school.classes_count}</TableCell>
                                            <TableCell className="text-slate-900 dark:text-slate-100">{school.students_assessed}</TableCell>
                                            <TableCell className="text-slate-900 dark:text-slate-100">{school.exams_taken}</TableCell>
                                            <TableCell className="font-semibold text-blue-700 dark:text-blue-400">
                                                {school.fluency_pct !== null ? `${school.fluency_pct.toFixed(1)}%` : t('na')}
                                            </TableCell>
                                            <TableCell className="font-semibold text-emerald-700 dark:text-emerald-400">
                                                {school.comprehension_pct !== null
                                                    ? `${school.comprehension_pct.toFixed(1)}%`
                                                    : t('na')}
                                            </TableCell>
                                        </TableRow>
                                    ))
                                )}
                            </TableBody>
                        </Table>
                    </CardContent>
                </Card>
            )}
        </div>
    );
};

export default ExamsCohortsTab;
