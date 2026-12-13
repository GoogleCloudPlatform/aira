'use client';

import React, { useEffect, useState } from 'react';
import {
    useIsMutating,
    useMutation,
    useQuery,
    useQueryClient,
} from '@tanstack/react-query';
import { useTranslations } from 'next-intl';
import { AxiosError } from 'axios';
import { toast } from 'react-toastify';
import {
    AlertTriangle,
    BookOpen,
    CheckCircle2,
    Copy,
    Download,
    Printer,
    RefreshCw,
    Sparkles,
} from 'lucide-react';

import {
    IDashboardStudentRow,
    IInterventionPlanDetail,
    IInterventionPlanHistoryItem,
    IInterventionPlanResponse,
    TInterventionFilters,
} from '@/interfaces/dashboard';
import {
    generateStudentInterventionPlan,
    getEducatorKbFileViewUrl,
    getStudentInterventionPlan,
    getStudentInterventionPlanById,
    isSafeSignedUrl,
    isSilent404Error,
    isValidUuid,
} from '@/services/dashboard';
import { Button } from '@/components/ui/button';
import Loading from '@/components/loading/Loading';

interface InterventionPlanPanelProps {
    studentId: string;
    student: IDashboardStudentRow | null;
    filters: TInterventionFilters;
    onPlanReadyForPrint?: (plan: IInterventionPlanDetail | null) => void;
    onRequestPrint?: () => void;
}

interface IErrorBody {
    code?: string;
    message?: string;
    retry_after_seconds?: number;
}

function toHistoryItem(plan: IInterventionPlanDetail): IInterventionPlanHistoryItem {
    const deficit = plan.deficit_snapshot ?? {};
    return {
        id: plan.id,
        created_at: plan.created_at,
        completed_at: plan.completed_at,
        kb_grounding_status: plan.kb_grounding_status,
        language: plan.language,
        model_name: plan.model_name,
        caed_tier:
            typeof deficit.caed_tier === 'string' ? deficit.caed_tier : null,
        filter_snapshot: plan.filter_snapshot,
    };
}

function formatPlanAsMarkdown(
    plan: IInterventionPlanDetail,
    student: IDashboardStudentRow | null
): string {
    const p = plan.plan_payload;
    const lines: string[] = [];
    lines.push('# Pedagogical Intervention Plan');
    if (student) {
        lines.push(
            `Student: ${student.student_name} (${student.school_name} - ${student.class_name} / ${student.class_grade})`
        );
    }
    lines.push(`Generated: ${new Date(plan.created_at).toLocaleString()}`);
    lines.push(`Grounding Status: ${plan.kb_grounding_status}`);
    lines.push('');
    lines.push('## 1. Diagnostic Summary & CAED Alignment');
    lines.push(`- Current CAED Tier: ${p.diagnostic_summary.current_caed_tier}`);
    lines.push(`- Target Next Tier: ${p.diagnostic_summary.target_caed_tier}`);
    lines.push(`- Curriculum Reference: ${p.diagnostic_summary.curriculum_reference}`);
    lines.push(`- Priority Focus: ${p.diagnostic_summary.priority_focus}`);
    lines.push(p.diagnostic_summary.synthesis);
    lines.push('');
    lines.push('## 2. Mapped Deficits');
    for (const d of p.mapped_deficits) {
        lines.push(`- **${d.domain}** (${d.severity}): ${d.description}`);
        lines.push(`  - Evidence: ${d.observed_evidence}`);
    }
    lines.push('');
    lines.push('## 3. Pedagogical Approach & Classroom Activities');
    lines.push(`Methodology: ${p.pedagogical_approach.methodology_name}`);
    lines.push(p.pedagogical_approach.rationale);
    for (const act of p.pedagogical_approach.activities) {
        const refs =
            act.citation_refs.length > 0
                ? ` [${act.citation_refs.join(', ')}]`
                : ' (General Framework Guidance)';
        lines.push(`### ${act.title}${refs}`);
        lines.push(`Objective: ${act.objective}`);
        act.steps.forEach((s, idx) => lines.push(`${idx + 1}. ${s}`));
        lines.push(
            `Schedule: ${act.frequency_and_duration} | Grouping: ${act.grouping_format}`
        );
    }
    lines.push('');
    lines.push('## 4. Re-assessment Criteria & Progress Checkpoints');
    lines.push(`Timeframe: ${p.reassessment_criteria.recommended_timeframe}`);
    for (const cp of p.reassessment_criteria.checkpoints) {
        lines.push(
            `- **${cp.milestone}**: ${cp.observable_indicator} (${cp.target_threshold})`
        );
    }
    lines.push(`Exit Criteria: ${p.reassessment_criteria.exit_criteria}`);
    lines.push('');
    lines.push('## 5. Verified Knowledge Base References');
    if (p.references.length === 0) {
        lines.push('- None (General Framework Guidance only)');
    } else {
        for (const ref of p.references) {
            lines.push(
                `- [${ref.ref_id}] ${ref.filename} (${ref.excerpt_locator}): "${ref.verbatim_quote}"`
            );
        }
    }
    return lines.join('\n');
}

async function copyTextWithFallback(text: string): Promise<void> {
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        return;
    }
    if (typeof document === 'undefined') {
        throw new Error('Clipboard unavailable');
    }
    const textarea = document.createElement('textarea');
    textarea.value = text;
    textarea.setAttribute('readonly', '');
    textarea.style.position = 'fixed';
    textarea.style.opacity = '0';
    textarea.style.left = '-9999px';
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand('copy');
    textarea.remove();
    if (!ok) {
        throw new Error('Fallback copy failed');
    }
}

const InterventionPlanPanel: React.FC<InterventionPlanPanelProps> = ({
    studentId,
    student,
    filters,
    onPlanReadyForPrint,
    onRequestPrint,
}) => {
    const t = useTranslations('dashboard');
    const tToast = useTranslations('toast');
    const queryClient = useQueryClient();

    const [selectedHistoryId, setSelectedHistoryId] = useState<string | null>(null);
    const [inlineError, setInlineError] = useState<string | null>(null);
    const [downloadingFileId, setDownloadingFileId] = useState<string | null>(null);
    const [fallbackDownloadLinks, setFallbackDownloadLinks] = useState<
        Record<string, string>
    >({});

    const hasDateError = Boolean(
        filters.start_date && filters.end_date && filters.start_date > filters.end_date
    );

    const planQuery = useQuery({
        queryKey: ['dashboard', 'intervention-plan', studentId, filters],
        queryFn: () => getStudentInterventionPlan(studentId, filters),
        enabled: Boolean(studentId) && isValidUuid(studentId) && !hasDateError,
        retry: false,
        refetchOnWindowFocus: false,
    });

    const historyPlanQuery = useQuery({
        queryKey: ['dashboard', 'intervention-plan-version', studentId, selectedHistoryId],
        queryFn: () =>
            getStudentInterventionPlanById(studentId, selectedHistoryId as string),
        enabled:
            Boolean(selectedHistoryId) &&
            isValidUuid(studentId) &&
            isValidUuid(selectedHistoryId),
        retry: false,
        refetchOnWindowFocus: false,
    });

    const isHistorySelected = Boolean(selectedHistoryId);
    const activePlan: IInterventionPlanDetail | null = isHistorySelected
        ? (historyPlanQuery.data ?? null)
        : (planQuery.data?.latest_plan ?? null);

    useEffect(() => {
        onPlanReadyForPrint?.(
            isHistorySelected && (historyPlanQuery.isFetching || historyPlanQuery.isError)
                ? null
                : activePlan
        );
    }, [
        activePlan,
        historyPlanQuery.isError,
        historyPlanQuery.isFetching,
        isHistorySelected,
        onPlanReadyForPrint,
    ]);

    const activeMutations = useIsMutating({
        mutationKey: ['dashboard', 'intervention-plan-generate', studentId],
    });

    const generateMutation = useMutation({
        mutationKey: ['dashboard', 'intervention-plan-generate', studentId],
        mutationFn: (vars: { studentId: string; filters: TInterventionFilters }) =>
            generateStudentInterventionPlan(vars.studentId, vars.filters),
        onMutate: () => {
            setInlineError(null);
        },
        onSuccess: (createdPlan, vars) => {
            setSelectedHistoryId(null);
            queryClient.setQueryData<IInterventionPlanResponse>(
                ['dashboard', 'intervention-plan', vars.studentId, vars.filters],
                (prev) => ({
                    latest_plan: createdPlan,
                    history: [
                        toHistoryItem(createdPlan),
                        ...(prev?.history ?? []).filter((h) => h.id !== createdPlan.id),
                    ],
                    filter_mismatch: false,
                    cooldown_remaining_seconds:
                        createdPlan.cooldown_remaining_seconds ?? 0,
                })
            );
            queryClient.invalidateQueries({
                queryKey: ['dashboard', 'intervention-plan', vars.studentId],
            });
            toast.success(tToast('success.form.intervention_plan_generated'));
        },
        onError: (err: unknown) => {
            const axiosErr = err as AxiosError<IErrorBody>;
            const status = axiosErr?.response?.status;
            const body = axiosErr?.response?.data;
            if (status === 409) {
                setInlineError(t('intervention_plan.error_in_progress'));
                return;
            }
            if (status === 429) {
                const headerRetry = axiosErr?.response?.headers?.['retry-after'];
                const secs =
                    body?.retry_after_seconds ??
                    (headerRetry ? Number.parseInt(String(headerRetry), 10) : 45);
                setInlineError(
                    t('intervention_plan.error_cooldown', {
                        seconds: Number.isFinite(secs) && secs > 0 ? secs : 45,
                    })
                );
                return;
            }
            if (status === 422 && body?.code === 'intervention_plan_no_data') {
                setInlineError(t('intervention_plan.error_no_data'));
                return;
            }
            setInlineError(t('intervention_plan.error_generation'));
        },
    });

    const handleCopy = async () => {
        if (!activePlan) return;
        try {
            const markdown = formatPlanAsMarkdown(activePlan, student);
            await copyTextWithFallback(markdown);
            toast.success(tToast('success.form.intervention_plan_copied'));
        } catch {
            toast.error(tToast('errors.form.intervention_plan_copy_failed'));
        }
    };

    const handlePrint = () => {
        if (!activePlan) return;
        onPlanReadyForPrint?.(activePlan);
        if (onRequestPrint) {
            onRequestPrint();
            return;
        }
        window.requestAnimationFrame(() => {
            window.print();
        });
    };

    const handleDownloadKbFile = async (fileId: string) => {
        if (!isValidUuid(fileId) || downloadingFileId) return;
        setDownloadingFileId(fileId);
        try {
            const resp = await getEducatorKbFileViewUrl(fileId);
            if (!isSafeSignedUrl(resp.url)) {
                throw new Error('Unsafe URL');
            }
            setFallbackDownloadLinks((prev) => ({ ...prev, [fileId]: resp.url }));
            const anchor = document.createElement('a');
            anchor.href = resp.url;
            anchor.target = '_blank';
            anchor.rel = 'noopener noreferrer';
            anchor.download = resp.filename || 'reference';
            document.body.appendChild(anchor);
            anchor.click();
            anchor.remove();
        } catch (err) {
            if (!isSilent404Error(err)) {
                toast.error(tToast('errors.form.intervention_plan_kb_download_failed'));
            }
        } finally {
            setDownloadingFileId(null);
        }
    };

    if (planQuery.isLoading && !planQuery.data) {
        return (
            <div className="flex h-48 items-center justify-center">
                <Loading style="vertical" text={true} />
            </div>
        );
    }

    if (planQuery.isError && !planQuery.data) {
        return (
            <div className="flex flex-col items-start gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 dark:border-rose-900 dark:bg-rose-950/30">
                <p className="text-sm font-medium text-rose-700 dark:text-rose-300">
                    {t('intervention_plan.error_loading')}
                </p>
                <Button size="sm" variant="outline" onClick={() => planQuery.refetch()}>
                    {t('retry')}
                </Button>
            </div>
        );
    }

    const history = planQuery.data?.history ?? [];
    const filterMismatch = Boolean(
        !selectedHistoryId && planQuery.data?.filter_mismatch
    );
    const snapshotLatest =
        typeof activePlan?.deficit_snapshot?.latest_assessment_at === 'string'
            ? activePlan.deficit_snapshot.latest_assessment_at
            : null;
    const isStale = Boolean(
        !selectedHistoryId &&
            snapshotLatest &&
            student?.latest_activity &&
            new Date(student.latest_activity).getTime() >
                new Date(snapshotLatest).getTime()
    );

    const getSeverityBadgeClass = (severity: string): string => {
        if (severity === 'high') {
            return 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-200';
        }
        if (severity === 'low') {
            return 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300';
        }
        return 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200';
    };

    const getSeverityLabel = (severity: string): string => {
        if (severity === 'high') return t('intervention_plan.severity_high');
        if (severity === 'low') return t('intervention_plan.severity_low');
        return t('intervention_plan.severity_medium');
    };

    const getGroundingBadge = (status: string) => {
        if (status === 'grounded') {
            return {
                label: t('intervention_plan.grounding_grounded'),
                className:
                    'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200',
            };
        }
        if (status === 'partial') {
            return {
                label: t('intervention_plan.grounding_partial'),
                className:
                    'bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-200',
            };
        }
        return {
            label: t('intervention_plan.grounding_ungrounded'),
            className:
                'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-200',
        };
    };

    return (
        <div className="flex flex-col gap-4 pb-8">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900">
                <div className="min-w-0">
                    <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900 dark:text-slate-100">
                        <Sparkles className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
                        {t('intervention_plan.title')}
                    </h3>
                    <p className="text-xs text-slate-600 dark:text-slate-400">
                        {t('intervention_plan.subtitle')}
                    </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                    {activePlan && (
                        <>
                            <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                onClick={handleCopy}
                                className="gap-1.5 border-slate-300 text-slate-800 dark:border-slate-700 dark:text-slate-200"
                            >
                                <Copy className="h-3.5 w-3.5" />
                                {t('intervention_plan.copy_button')}
                            </Button>
                            <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                onClick={handlePrint}
                                className="gap-1.5 border-slate-300 text-slate-800 dark:border-slate-700 dark:text-slate-200"
                            >
                                <Printer className="h-3.5 w-3.5" />
                                {t('intervention_plan.print_button')}
                            </Button>
                        </>
                    )}
                    <Button
                        type="button"
                        size="sm"
                        disabled={
                            generateMutation.isPending ||
                            activeMutations > 0 ||
                            hasDateError
                        }
                        onClick={() =>
                            generateMutation.mutate({ studentId, filters })
                        }
                        className="gap-1.5 bg-indigo-600 text-white hover:bg-indigo-700"
                    >
                        <RefreshCw
                            className={`h-3.5 w-3.5 ${
                                generateMutation.isPending || activeMutations > 0
                                    ? 'animate-spin'
                                    : ''
                            }`}
                        />
                        {generateMutation.isPending || activeMutations > 0
                            ? t('intervention_plan.generating')
                            : activePlan
                                ? t('intervention_plan.regenerate_button')
                                : t('intervention_plan.generate_button')}
                    </Button>
                </div>
            </div>

            {inlineError && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs font-medium text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-200">
                    {inlineError}
                </div>
            )}

            {isStale && (
                <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{t('intervention_plan.stale_banner')}</span>
                </div>
            )}

            {filterMismatch && (
                <div className="flex items-start gap-2 rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900 dark:border-blue-900 dark:bg-blue-950/40 dark:text-blue-200">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{t('intervention_plan.filter_mismatch_banner')}</span>
                </div>
            )}

            {history.length > 1 && (
                <div className="flex items-center justify-between gap-2 text-xs">
                    <label
                        htmlFor="intervention-history-select"
                        className="font-medium text-slate-700 dark:text-slate-300"
                    >
                        {t('intervention_plan.history_label')}
                    </label>
                    <select
                        id="intervention-history-select"
                        value={selectedHistoryId ?? history[0]?.id ?? ''}
                        onChange={(e) => {
                            const nextId = e.target.value;
                            if (nextId === history[0]?.id) {
                                setSelectedHistoryId(null);
                            } else {
                                setSelectedHistoryId(nextId);
                            }
                        }}
                        className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                    >
                        {history.map((item, idx) => (
                            <option key={item.id} value={item.id}>
                                {idx === 0
                                    ? `${t('intervention_plan.version_latest')} — `
                                    : ''}
                                {new Date(item.created_at).toLocaleString()}
                                {item.caed_tier ? ` (${item.caed_tier})` : ''}
                            </option>
                        ))}
                    </select>
                </div>
            )}

            {isHistorySelected && historyPlanQuery.isFetching && (
                <div className="flex h-32 items-center justify-center">
                    <Loading style="vertical" text={true} />
                </div>
            )}

            {isHistorySelected && historyPlanQuery.isError && (
                <div className="flex flex-col items-start gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 dark:border-rose-900 dark:bg-rose-950/30">
                    <p className="text-sm font-medium text-rose-700 dark:text-rose-300">
                        {t('intervention_plan.error_loading')}
                    </p>
                    <Button
                        size="sm"
                        variant="outline"
                        onClick={() => historyPlanQuery.refetch()}
                    >
                        {t('retry')}
                    </Button>
                </div>
            )}

            {!activePlan &&
                !(isHistorySelected && (historyPlanQuery.isFetching || historyPlanQuery.isError)) &&
                !generateMutation.isPending &&
                activeMutations === 0 && (
                <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-8 text-center dark:border-slate-700 dark:bg-slate-900/50">
                    <BookOpen className="h-8 w-8 text-indigo-500" />
                    <div>
                        <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                            {t('intervention_plan.empty_title')}
                        </p>
                        <p className="mt-1 max-w-md text-xs text-slate-600 dark:text-slate-400">
                            {t('intervention_plan.empty_desc')}
                        </p>
                    </div>
                </div>
            )}

            {activePlan && (
                <div className="flex flex-col gap-4">
                    {(() => {
                        const grounding = getGroundingBadge(
                            activePlan.kb_grounding_status
                        );
                        return (
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 dark:text-slate-400">
                                <span
                                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-medium ${grounding.className}`}
                                >
                                    <CheckCircle2 className="h-3.5 w-3.5" />
                                    {grounding.label}
                                </span>
                                <span>
                                    {t('intervention_plan.generated_at')}{' '}
                                    {new Date(activePlan.created_at).toLocaleString()}
                                </span>
                            </div>
                        );
                    })()}

                    {activePlan.kb_grounding_status === 'ungrounded_fallback' && (
                        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
                            {t('intervention_plan.ungrounded_warning')}
                        </div>
                    )}

                    {activePlan.kb_grounding_status === 'partial' && (
                        <div className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900 dark:border-blue-900 dark:bg-blue-950/40 dark:text-blue-200">
                            {t('intervention_plan.partial_notice')}
                        </div>
                    )}

                    {/* Section 1: Diagnostic Summary */}
                    <section className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                        <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                            {t('intervention_plan.section_diagnostic')}
                        </h4>
                        <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
                            <div className="rounded-lg bg-slate-50 p-2.5 text-xs dark:bg-slate-950">
                                <p className="text-slate-500 dark:text-slate-400">
                                    {t('intervention_plan.current_tier')}
                                </p>
                                <p className="mt-0.5 font-semibold text-indigo-700 dark:text-indigo-300">
                                    {activePlan.plan_payload.diagnostic_summary.current_caed_tier}
                                </p>
                            </div>
                            <div className="rounded-lg bg-slate-50 p-2.5 text-xs dark:bg-slate-950">
                                <p className="text-slate-500 dark:text-slate-400">
                                    {t('intervention_plan.target_tier')}
                                </p>
                                <p className="mt-0.5 font-semibold text-emerald-700 dark:text-emerald-300">
                                    {activePlan.plan_payload.diagnostic_summary.target_caed_tier}
                                </p>
                            </div>
                            <div className="rounded-lg bg-slate-50 p-2.5 text-xs dark:bg-slate-950">
                                <p className="text-slate-500 dark:text-slate-400">
                                    {t('intervention_plan.curriculum_ref')}
                                </p>
                                <p className="mt-0.5 font-semibold text-slate-900 dark:text-slate-100">
                                    {activePlan.plan_payload.diagnostic_summary.curriculum_reference}
                                </p>
                            </div>
                        </div>
                        <p className="mt-3 text-xs leading-relaxed text-slate-700 dark:text-slate-300">
                            {activePlan.plan_payload.diagnostic_summary.synthesis}
                        </p>
                        <p className="mt-2 text-xs text-slate-700 dark:text-slate-300">
                            <strong className="text-slate-900 dark:text-slate-100">
                                {t('intervention_plan.priority_focus')}:{' '}
                            </strong>
                            {activePlan.plan_payload.diagnostic_summary.priority_focus}
                        </p>
                    </section>

                    {/* Section 2: Mapped Deficits */}
                    <section className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                        <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                            {t('intervention_plan.section_deficits')}
                        </h4>
                        <div className="mt-3 flex flex-col gap-2.5">
                            {activePlan.plan_payload.mapped_deficits.map((def, idx) => (
                                <div
                                    key={`${def.domain}-${idx}`}
                                    className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs dark:border-slate-800 dark:bg-slate-950/60"
                                >
                                    <div className="flex flex-wrap items-center justify-between gap-2">
                                        <span className="font-semibold text-slate-900 dark:text-slate-100">
                                            {def.domain}
                                        </span>
                                        <span
                                            className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${getSeverityBadgeClass(
                                                def.severity
                                            )}`}
                                        >
                                            {getSeverityLabel(def.severity)}
                                        </span>
                                    </div>
                                    <p className="mt-1.5 text-slate-700 dark:text-slate-300">
                                        {def.description}
                                    </p>
                                    <p className="mt-1 text-slate-500 dark:text-slate-400">
                                        <strong>
                                            {t('intervention_plan.observed_evidence')}:{' '}
                                        </strong>
                                        {def.observed_evidence}
                                    </p>
                                </div>
                            ))}
                        </div>
                    </section>

                    {/* Section 3: Pedagogical Approach & Activities */}
                    <section className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                        <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                            {t('intervention_plan.section_approach')}
                        </h4>
                        <p className="mt-2 text-xs font-semibold text-indigo-700 dark:text-indigo-300">
                            {activePlan.plan_payload.pedagogical_approach.methodology_name}
                        </p>
                        <p className="mt-1 text-xs text-slate-700 dark:text-slate-300">
                            {activePlan.plan_payload.pedagogical_approach.rationale}
                        </p>
                        <div className="mt-3 flex flex-col gap-3">
                            {activePlan.plan_payload.pedagogical_approach.activities.map(
                                (act, idx) => (
                                    <div
                                        key={`${act.title}-${idx}`}
                                        className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs dark:border-slate-800 dark:bg-slate-950/60"
                                    >
                                        <div className="flex flex-wrap items-start justify-between gap-2">
                                            <h5 className="font-semibold text-slate-900 dark:text-slate-100">
                                                {act.title}
                                            </h5>
                                            <div className="flex flex-wrap gap-1">
                                                {act.citation_refs.length > 0 ? (
                                                    act.citation_refs.map((cid) => (
                                                        <span
                                                            key={cid}
                                                            className="rounded bg-emerald-100 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200"
                                                        >
                                                            [{cid}]
                                                        </span>
                                                    ))
                                                ) : (
                                                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-medium text-amber-800 dark:bg-amber-950 dark:text-amber-200">
                                                        {t('intervention_plan.source_framework')}
                                                    </span>
                                                )}
                                            </div>
                                        </div>
                                        <p className="mt-1.5 text-slate-700 dark:text-slate-300">
                                            <strong>
                                                {t('intervention_plan.objective')}:{' '}
                                            </strong>
                                            {act.objective}
                                        </p>
                                        {act.steps.length > 0 && (
                                            <ol className="mt-2 list-decimal space-y-1 pl-4 text-slate-700 dark:text-slate-300">
                                                {act.steps.map((step, sIdx) => (
                                                    <li key={sIdx}>{step}</li>
                                                ))}
                                            </ol>
                                        )}
                                        <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-slate-600 dark:text-slate-400">
                                            <span>
                                                <strong>
                                                    {t('intervention_plan.frequency')}:{' '}
                                                </strong>
                                                {act.frequency_and_duration}
                                            </span>
                                            <span>
                                                <strong>
                                                    {t('intervention_plan.grouping')}:{' '}
                                                </strong>
                                                {act.grouping_format}
                                            </span>
                                        </div>
                                    </div>
                                )
                            )}
                        </div>
                    </section>

                    {/* Section 4: Re-assessment Criteria */}
                    <section className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                        <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                            {t('intervention_plan.section_reassessment')}
                        </h4>
                        <p className="mt-2 text-xs text-slate-700 dark:text-slate-300">
                            <strong>
                                {t('intervention_plan.recommended_timeframe')}:{' '}
                            </strong>
                            {activePlan.plan_payload.reassessment_criteria.recommended_timeframe}
                        </p>
                        <div className="mt-2.5 flex flex-col gap-2">
                            {activePlan.plan_payload.reassessment_criteria.checkpoints.map(
                                (cp, idx) => (
                                    <div
                                        key={`${cp.milestone}-${idx}`}
                                        className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs dark:border-slate-800 dark:bg-slate-950/60"
                                    >
                                        <p className="font-semibold text-slate-900 dark:text-slate-100">
                                            {cp.milestone}
                                        </p>
                                        <p className="mt-1 text-slate-700 dark:text-slate-300">
                                            {cp.observable_indicator}
                                        </p>
                                        <p className="mt-1 font-medium text-emerald-700 dark:text-emerald-300">
                                            {t('intervention_plan.threshold')}:{' '}
                                            {cp.target_threshold}
                                        </p>
                                    </div>
                                )
                            )}
                        </div>
                        <p className="mt-2.5 text-xs text-slate-700 dark:text-slate-300">
                            <strong className="text-slate-900 dark:text-slate-100">
                                {t('intervention_plan.exit_criteria')}:{' '}
                            </strong>
                            {activePlan.plan_payload.reassessment_criteria.exit_criteria}
                        </p>
                    </section>

                    {/* Section 5: Verified KB References */}
                    <section className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                        <h4 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                            {t('intervention_plan.section_references')}
                        </h4>
                        {activePlan.plan_payload.references.length === 0 ? (
                            <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                                {t('intervention_plan.no_references')}
                            </p>
                        ) : (
                            <div className="mt-3 flex flex-col gap-2.5">
                                {activePlan.plan_payload.references.map((ref) => (
                                    <div
                                        key={ref.ref_id}
                                        className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 text-xs dark:border-slate-800 dark:bg-slate-950/60"
                                    >
                                        <div className="flex flex-wrap items-start justify-between gap-2">
                                            <div>
                                                <span className="mr-1.5 rounded bg-indigo-100 px-1.5 py-0.5 text-[11px] font-semibold text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200">
                                                    [{ref.ref_id}]
                                                </span>
                                                <span className="font-semibold text-slate-900 dark:text-slate-100">
                                                    {ref.filename}
                                                </span>
                                                <span className="ml-1.5 text-slate-500 dark:text-slate-400">
                                                    ({ref.excerpt_locator})
                                                </span>
                                            </div>
                                            <div className="flex items-center gap-2">
                                                <Button
                                                    type="button"
                                                    size="sm"
                                                    variant="outline"
                                                    disabled={
                                                        downloadingFileId === ref.kb_file_id
                                                    }
                                                    onClick={() =>
                                                        handleDownloadKbFile(ref.kb_file_id)
                                                    }
                                                    className="h-7 gap-1 border-slate-300 px-2 text-[11px] text-slate-800 dark:border-slate-700 dark:text-slate-200"
                                                >
                                                    <Download className="h-3 w-3" />
                                                    {downloadingFileId === ref.kb_file_id
                                                        ? t('intervention_plan.opening_source')
                                                        : t('intervention_plan.open_source')}
                                                </Button>
                                                {fallbackDownloadLinks[ref.kb_file_id] && (
                                                    <a
                                                        href={
                                                            fallbackDownloadLinks[
                                                                ref.kb_file_id
                                                            ]
                                                        }
                                                        target="_blank"
                                                        rel="noopener noreferrer"
                                                        className="text-[11px] font-medium text-blue-600 underline dark:text-blue-400"
                                                    >
                                                        {t('intervention_plan.open_source')}
                                                    </a>
                                                )}
                                            </div>
                                        </div>
                                        <blockquote className="mt-2 border-l-2 border-indigo-400 pl-2.5 italic text-slate-700 dark:text-slate-300">
                                            &ldquo;{ref.verbatim_quote}&rdquo;
                                        </blockquote>
                                        {ref.relevance_note && (
                                            <p className="mt-1.5 text-slate-600 dark:text-slate-400">
                                                {ref.relevance_note}
                                            </p>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}
                    </section>
                </div>
            )}
        </div>
    );
};

export default InterventionPlanPanel;
