import { Suspense } from "react";
import { ErrorBoundary } from "react-error-boundary";
import PedagogicalRubrics from "@/components/pedagogical-rubrics/PedagogicalRubrics";
import Loading from "@/components/loading/Loading";

export default async function PedagogicalRubricsPage() {
    return (
        <article className="relative z-10 flex h-full w-full items-center justify-center overflow-x-hidden overflow-y-auto">
            <div className="relative flex h-full w-full flex-col gap-4 pt-5 lg:gap-1">
                <div className="h-full">
                    <ErrorBoundary fallback={<p>Something went wrong</p>}>
                        <Suspense fallback={<Loading style="vertical" text={true} />}>
                            <PedagogicalRubrics />
                        </Suspense>
                    </ErrorBoundary>
                </div>
            </div>
        </article>
    );
}
