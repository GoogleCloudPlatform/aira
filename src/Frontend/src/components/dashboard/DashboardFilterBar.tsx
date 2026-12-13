'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslations } from 'next-intl';
import { RotateCcw, Search } from 'lucide-react';
import { IDashboardFilterOptions, IDashboardFilters } from '@/interfaces/dashboard';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from '@/components/ui/select';

interface DashboardFilterBarProps {
    filters: IDashboardFilters;
    options?: IDashboardFilterOptions;
    onChange: (next: IDashboardFilters) => void;
    onReset: () => void;
    showSchoolFilter: boolean;
}

const ALL_VALUE = '__all__';

const DashboardFilterBar: React.FC<DashboardFilterBarProps> = ({
    filters,
    options,
    onChange,
    onReset,
    showSchoolFilter,
}) => {
    const t = useTranslations('dashboard');

    const selectedSchoolId = filters.school_ids?.[0] ?? ALL_VALUE;
    const selectedClassId = filters.class_ids?.[0] ?? ALL_VALUE;
    const [searchText, setSearchText] = useState<string>(filters.q ?? '');
    const latestFiltersRef = useRef(filters);
    latestFiltersRef.current = filters;

    useEffect(() => {
        setSearchText(filters.q ?? '');
    }, [filters.q]);

    useEffect(() => {
        const trimmed = searchText.trim() || undefined;
        if (trimmed === (latestFiltersRef.current.q || undefined)) {
            return;
        }
        const timer = window.setTimeout(() => {
            onChange({
                ...latestFiltersRef.current,
                q: trimmed,
            });
        }, 300);
        return () => window.clearTimeout(timer);
    }, [searchText, onChange]);

    const availableClasses = useMemo(() => {
        const all = options?.classes ?? [];
        return all.filter((cls) => {
            if (selectedSchoolId !== ALL_VALUE && cls.school_id !== selectedSchoolId) {
                return false;
            }
            if (filters.grade && cls.grade !== filters.grade) {
                return false;
            }
            return true;
        });
    }, [options?.classes, selectedSchoolId, filters.grade]);

    const hasDateError = Boolean(
        filters.start_date && filters.end_date && filters.start_date > filters.end_date
    );

    const hasActiveFilters = Boolean(
        filters.school_ids?.length ||
        filters.class_ids?.length ||
        filters.grade ||
        filters.exam_id ||
        filters.reading_level ||
        filters.start_date ||
        filters.end_date ||
        filters.q
    );

    return (
        <div className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-slate-900">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {showSchoolFilter && (
                    <Select
                        value={selectedSchoolId}
                        onValueChange={(value) =>
                            onChange({
                                ...filters,
                                school_ids: value === ALL_VALUE ? undefined : [value],
                                class_ids: undefined,
                            })
                        }
                    >
                        <SelectTrigger className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
                            <SelectValue placeholder={t('filters.all_schools')} />
                        </SelectTrigger>
                        <SelectContent>
                            <SelectItem value={ALL_VALUE}>{t('filters.all_schools')}</SelectItem>
                            {(options?.schools ?? []).map((school) => (
                                <SelectItem key={school.id} value={school.id}>
                                    {school.name}
                                </SelectItem>
                            ))}
                        </SelectContent>
                    </Select>
                )}

                <Select
                    value={filters.grade ?? ALL_VALUE}
                    onValueChange={(value) =>
                        onChange({
                            ...filters,
                            grade: value === ALL_VALUE ? undefined : value,
                            class_ids: undefined,
                        })
                    }
                >
                    <SelectTrigger className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
                        <SelectValue placeholder={t('filters.all_grades')} />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value={ALL_VALUE}>{t('filters.all_grades')}</SelectItem>
                        {(options?.grades ?? []).map((grade) => (
                            <SelectItem key={grade} value={grade}>
                                {grade}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>

                <Select
                    value={selectedClassId}
                    onValueChange={(value) =>
                        onChange({
                            ...filters,
                            class_ids: value === ALL_VALUE ? undefined : [value],
                        })
                    }
                >
                    <SelectTrigger className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
                        <SelectValue placeholder={t('filters.all_classes')} />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value={ALL_VALUE}>{t('filters.all_classes')}</SelectItem>
                        {availableClasses.map((cls) => (
                            <SelectItem key={cls.id} value={cls.id}>
                                {cls.name} ({cls.grade})
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>

                <Select
                    value={filters.exam_id ?? ALL_VALUE}
                    onValueChange={(value) =>
                        onChange({
                            ...filters,
                            exam_id: value === ALL_VALUE ? undefined : value,
                        })
                    }
                >
                    <SelectTrigger className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
                        <SelectValue placeholder={t('filters.all_exams')} />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value={ALL_VALUE}>{t('filters.all_exams')}</SelectItem>
                        {(options?.exams ?? []).map((exam) => (
                            <SelectItem key={exam.id} value={exam.id}>
                                {exam.name}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <Select
                    value={filters.reading_level ?? ALL_VALUE}
                    onValueChange={(value) =>
                        onChange({
                            ...filters,
                            reading_level: value === ALL_VALUE ? undefined : value,
                        })
                    }
                >
                    <SelectTrigger className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100">
                        <SelectValue placeholder={t('filters.all_reading_levels')} />
                    </SelectTrigger>
                    <SelectContent>
                        <SelectItem value={ALL_VALUE}>{t('filters.all_reading_levels')}</SelectItem>
                        {(options?.reading_levels ?? []).map((level) => (
                            <SelectItem key={level} value={level}>
                                {t(`reading_levels.${level}`)}
                            </SelectItem>
                        ))}
                    </SelectContent>
                </Select>

                <Input
                    type="date"
                    aria-label={t('filters.start_date')}
                    value={filters.start_date ?? ''}
                    onChange={(e) =>
                        onChange({
                            ...filters,
                            start_date: e.target.value || undefined,
                        })
                    }
                    className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                />

                <Input
                    type="date"
                    aria-label={t('filters.end_date')}
                    value={filters.end_date ?? ''}
                    onChange={(e) =>
                        onChange({
                            ...filters,
                            end_date: e.target.value || undefined,
                        })
                    }
                    className="bg-white text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                />

                <div className="flex items-center gap-2">
                    <div className="relative flex-1">
                        <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
                        <Input
                            type="text"
                            maxLength={100}
                            value={searchText}
                            placeholder={t('filters.search_student')}
                            onChange={(e) => setSearchText(e.target.value)}
                            className="bg-white pl-8 text-slate-900 dark:bg-slate-950 dark:text-slate-100"
                        />
                    </div>
                    {hasActiveFilters && (
                        <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={onReset}
                            className="shrink-0 gap-1 border-slate-300 text-slate-800 dark:border-slate-700 dark:text-slate-200"
                            title={t('clear_filters')}
                        >
                            <RotateCcw className="h-3.5 w-3.5" />
                            <span className="hidden xl:inline">{t('clear_filters')}</span>
                        </Button>
                    )}
                </div>
            </div>

            {hasDateError && (
                <p className="text-xs font-medium text-rose-600 dark:text-rose-400">
                    {t('filters.invalid_date_range')}
                </p>
            )}
        </div>
    );
};

export default DashboardFilterBar;
