import { Suspense } from 'react';
import { ErrorBoundary } from 'react-error-boundary';
import DashboardSettings from '@/components/dashboard/DashboardSettings';
import Loading from '@/components/loading/Loading';

export default async function DashboardSettingsPage() {
    return (
        <article className="relative z-10 flex h-full w-full items-start justify-center overflow-x-hidden overflow-y-auto">
            <div className="relative flex h-full w-full flex-col gap-4 pt-5 lg:gap-1">
                <div className="h-full w-full">
                    <ErrorBoundary fallback={<p className="p-6 text-slate-900 dark:text-slate-100">Something went wrong loading dashboard settings.</p>}>
                        <Suspense fallback={<Loading style="vertical" text={true} />}>
                            <DashboardSettings />
                        </Suspense>
                    </ErrorBoundary>
                </div>
            </div>
        </article>
    );
}
