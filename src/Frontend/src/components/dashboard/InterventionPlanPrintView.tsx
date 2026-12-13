'use client';

import React from 'react';
import { useTranslations } from 'next-intl';
import {
    IDashboardStudentRow,
    IInterventionPlanDetail,
} from '@/interfaces/dashboard';

interface InterventionPlanPrintViewProps {
    plan: IInterventionPlanDetail | null;
    student: IDashboardStudentRow | null;
}

const InterventionPlanPrintView: React.FC<InterventionPlanPrintViewProps> = ({
    plan,
    student,
}) => {
    const t = useTranslations('dashboard');

    if (!plan) {
        return null;
    }

    const payload = plan.plan_payload;
    const diag = payload.diagnostic_summary;
    const approach = payload.pedagogical_approach;
    const reassess = payload.reassessment_criteria;

    return (
        <div
            data-testid="intervention-plan-print-view"
            className="hidden print:block print:static print:h-auto print:w-full print:overflow-visible bg-white p-0 text-slate-900"
        >
            <div className="border-b-2 border-slate-900 pb-4 mb-6">
                <h1 className="text-2xl font-bold text-slate-900">
                    {t('intervention_plan.title')}
                </h1>
                <p className="mt-1 text-xs text-slate-600">
                    {t('intervention_plan.subtitle')}
                </p>
                <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                    {student && (
                        <>
                            <p>
                                <strong>{t('intervention_plan.print_header_student')}:</strong>{' '}
                                {student.student_name}
                            </p>
                            <p>
                                <strong>{t('intervention_plan.print_header_context')}:</strong>{' '}
                                {student.school_name} • {student.class_name} ({student.class_grade})
                            </p>
                        </>
                    )}
                    <p>
                        <strong>{t('intervention_plan.generated_at')}:</strong>{' '}
                        {new Date(plan.created_at).toLocaleString()}
                    </p>
                    <p>
                        <strong>{t('intervention_plan.model_label')}:</strong> {plan.model_name}
                    </p>
                </div>
            </div>

            {plan.kb_grounding_status === 'ungrounded_fallback' && (
                <div className="mb-4 rounded border border-amber-500 bg-amber-50 p-3 text-xs text-amber-900">
                    <strong>{t('intervention_plan.grounding_ungrounded')}:</strong>{' '}
                    {t('intervention_plan.ungrounded_warning')}
                </div>
            )}

            <section className="mb-5 break-inside-avoid">
                <h2 className="mb-2 border-b border-slate-300 pb-1 text-base font-bold">
                    {t('intervention_plan.section_diagnostic')}
                </h2>
                <div className="grid grid-cols-3 gap-2 text-xs mb-2">
                    <p>
                        <strong>{t('intervention_plan.current_tier')}:</strong>{' '}
                        {diag.current_caed_tier}
                    </p>
                    <p>
                        <strong>{t('intervention_plan.target_tier')}:</strong>{' '}
                        {diag.target_caed_tier}
                    </p>
                    <p>
                        <strong>{t('intervention_plan.curriculum_ref')}:</strong>{' '}
                        {diag.curriculum_reference}
                    </p>
                </div>
                <p className="text-xs leading-relaxed">{diag.synthesis}</p>
                <p className="mt-1 text-xs">
                    <strong>{t('intervention_plan.priority_focus')}:</strong>{' '}
                    {diag.priority_focus}
                </p>
            </section>

            <section className="mb-5">
                <h2 className="mb-2 border-b border-slate-300 pb-1 text-base font-bold">
                    {t('intervention_plan.section_deficits')}
                </h2>
                <div className="flex flex-col gap-2">
                    {payload.mapped_deficits.map((d, idx) => (
                        <div
                            key={`${d.domain}-${idx}`}
                            className="break-inside-avoid rounded border border-slate-300 p-2.5 text-xs"
                        >
                            <p className="font-semibold">
                                {d.domain} ({d.severity})
                            </p>
                            <p className="mt-1">{d.description}</p>
                            <p className="mt-1 text-slate-600">
                                <strong>{t('intervention_plan.observed_evidence')}:</strong>{' '}
                                {d.observed_evidence}
                            </p>
                        </div>
                    ))}
                </div>
            </section>

            <section className="mb-5">
                <h2 className="mb-2 border-b border-slate-300 pb-1 text-base font-bold">
                    {t('intervention_plan.section_approach')}
                </h2>
                <p className="text-xs font-semibold">
                    {t('intervention_plan.methodology')}: {approach.methodology_name}
                </p>
                <p className="mt-1 mb-3 text-xs">{approach.rationale}</p>
                <div className="flex flex-col gap-3">
                    {approach.activities.map((act, idx) => (
                        <div
                            key={`${act.title}-${idx}`}
                            className="break-inside-avoid rounded border border-slate-300 p-3 text-xs"
                        >
                            <p className="font-bold">
                                {act.title}{' '}
                                {act.citation_refs.length > 0
                                    ? `[${act.citation_refs.join(', ')}]`
                                    : `(${t('intervention_plan.source_framework')})`}
                            </p>
                            <p className="mt-1">
                                <strong>{t('intervention_plan.objective')}:</strong>{' '}
                                {act.objective}
                            </p>
                            <ol className="mt-1 list-decimal pl-5 space-y-0.5">
                                {act.steps.map((step, sIdx) => (
                                    <li key={sIdx}>{step}</li>
                                ))}
                            </ol>
                            <p className="mt-1.5 text-slate-700">
                                <strong>{t('intervention_plan.frequency')}:</strong>{' '}
                                {act.frequency_and_duration} •{' '}
                                <strong>{t('intervention_plan.grouping')}:</strong>{' '}
                                {act.grouping_format}
                            </p>
                        </div>
                    ))}
                </div>
            </section>

            <section className="mb-5 break-inside-avoid">
                <h2 className="mb-2 border-b border-slate-300 pb-1 text-base font-bold">
                    {t('intervention_plan.section_reassessment')}
                </h2>
                <p className="text-xs mb-2">
                    <strong>{t('intervention_plan.recommended_timeframe')}:</strong>{' '}
                    {reassess.recommended_timeframe}
                </p>
                <ul className="list-disc pl-5 text-xs space-y-1">
                    {reassess.checkpoints.map((cp, idx) => (
                        <li key={idx}>
                            <strong>{cp.milestone}:</strong> {cp.observable_indicator} (
                            {cp.target_threshold})
                        </li>
                    ))}
                </ul>
                <p className="mt-2 text-xs">
                    <strong>{t('intervention_plan.exit_criteria')}:</strong>{' '}
                    {reassess.exit_criteria}
                </p>
            </section>

            <section className="mb-4">
                <h2 className="mb-2 border-b border-slate-300 pb-1 text-base font-bold">
                    {t('intervention_plan.section_references')}
                </h2>
                {payload.references.length === 0 ? (
                    <p className="text-xs text-slate-600">
                        {t('intervention_plan.no_references')}
                    </p>
                ) : (
                    <div className="flex flex-col gap-2">
                        {payload.references.map((ref) => (
                            <div
                                key={ref.ref_id}
                                className="break-inside-avoid rounded border border-slate-300 p-2.5 text-xs"
                            >
                                <p className="font-semibold">
                                    [{ref.ref_id}] {ref.filename} ({ref.excerpt_locator})
                                </p>
                                <p className="mt-1 italic text-slate-700">
                                    &ldquo;{ref.verbatim_quote}&rdquo;
                                </p>
                                {ref.relevance_note && (
                                    <p className="mt-1 text-slate-600">{ref.relevance_note}</p>
                                )}
                            </div>
                        ))}
                    </div>
                )}
            </section>

            <footer className="mt-6 border-t border-slate-300 pt-2 text-[10px] text-slate-500">
                {t('intervention_plan.print_footer')}
            </footer>
        </div>
    );
};

export default InterventionPlanPrintView;
