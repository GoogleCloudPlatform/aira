'use client';

import React from 'react';
import { useTranslations } from 'next-intl';
import { ShieldAlert } from 'lucide-react';
import { useRBAC } from '@/context/rbac';
import {
    SCOPE_ADMIN,
    SCOPE_DASHBOARD_VIEWER,
    SCOPE_EXAM_LIST,
    SCOPE_USER,
} from '@/constants/rbac';
import { Card, CardContent } from '@/components/ui/card';
import EducatorDashboard from './EducatorDashboard';
import StudentDashboard from './StudentDashboard';

export const Dashboard: React.FC = () => {
    const t = useTranslations('dashboard');
    const { hasScopePermission } = useRBAC();

    const isEducatorOrAdmin = hasScopePermission([
        SCOPE_ADMIN,
        SCOPE_EXAM_LIST,
        SCOPE_DASHBOARD_VIEWER,
    ]);
    const isStudent = hasScopePermission([SCOPE_USER]);

    if (isEducatorOrAdmin) {
        return <EducatorDashboard />;
    }

    if (isStudent) {
        return <StudentDashboard />;
    }

    return (
        <div className="mx-auto max-w-2xl p-6 text-slate-900 dark:text-slate-100">
            <Card className="border-amber-200 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/30">
                <CardContent className="flex items-center gap-3 p-6">
                    <ShieldAlert className="h-6 w-6 shrink-0 text-amber-600 dark:text-amber-400" />
                    <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                        {t('access_denied')}
                    </p>
                </CardContent>
            </Card>
        </div>
    );
};

export default Dashboard;
