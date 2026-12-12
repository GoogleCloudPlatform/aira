import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ControllerRenderProps } from 'react-hook-form';
import { useTranslations } from 'next-intl';
import { isEmpty } from 'lodash';
import { toast } from 'react-toastify';
import {
    ChevronDown,
    ChevronUp,
    FileText,
    FileUp,
    LoaderCircle,
    Plus,
    RefreshCw,
    Sparkles,
    XIcon,
} from 'lucide-react';

import { Textarea } from '@/components/ui/textarea';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Progress } from '@/components/ui/progress';
import {
    Select,
    SelectContent,
    SelectGroup,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import TextEditor from '../text-editor/TextEditor';
import AnswersEditor from '../answers/AnswersEditor';
import { IQuestionEditor } from '@/interfaces/question';
import {
    IReferenceMaterialDetail,
    IReferenceMaterialSummary,
} from '@/interfaces/reference-material';
import { QUESTION_TYPE_MULTIPLE_CHOICE } from '@/constants/exams';
import { QuestionType } from '@/constants/enums';
import { SCOPE_ADMIN } from '@/constants/rbac';
import { useLoading } from '@/context/loading';
import { useQuestions } from '@/context/questions';
import { useRBAC } from '@/context/rbac';
import {
    ACCEPTED_REFERENCE_MATERIAL_EXTENSIONS,
    createTextReferenceMaterial,
    getReferenceMaterialById,
    getReferenceMaterialErrorToastKey,
    listReferenceMaterials,
    retryReferenceMaterial,
    uploadReferenceMaterialFile,
    validateReferenceMaterialFile,
} from '@/services/reference-materials';

const LEGACY_THEME_PREFIX = 'legacy:';

const stripFileExtension = (filename: string): string => {
    const idx = filename.lastIndexOf('.');
    return idx > 0 ? filename.slice(0, idx) : filename;
};

type TQuestionEditorProps = {
    question: IQuestionEditor;
    field: ControllerRenderProps<any, any>;
    index: number;
    isEditable?: boolean;
    preview?: boolean;
};

type TQuestionEditorWordsProps = {
    questions?: IQuestionEditor[];
    question: IQuestionEditor;
    maxLength: number;
    preview?: boolean;
};

const QuestionsEditorWords: React.FC<TQuestionEditorWordsProps> = ({
    question,
    maxLength,
    preview = false,
}) => {
    const { loading } = useLoading();
    const [quantity, setQuantity] = useState<number>(0);

    const { handleWordsChange, generateWordsQuestion, selectedGrade } = useQuestions();
    const hasGrade = Boolean(selectedGrade && selectedGrade.trim().length > 0);

    const t = useTranslations();
    const shouldDisplay = !isEmpty(question.data);
    const words = question.data.replace(/\s+/g, ' ').trim().split(' ');

    const removeWord = (word: string) => {
        const questionArr = question.data.split(' ');
        const remove = questionArr.filter((q) => q !== word);
        const setNewText = remove.join(' ');
        handleWordsChange(setNewText, question.type, question.order as number);
    };

    if (!words) return null;

    return (
        <div className="flex flex-col gap-4">
            <div className="w-full flex flex-col lg:flex-row justify-end gap-2">
                <Input
                    type="number"
                    min={1}
                    max={200}
                    disabled={preview || loading || !hasGrade}
                    placeholder={t('form.exam.quantity')}
                    onChange={(e) => setQuantity(Number(e.target.value))}
                    className="w-full lg:max-w-[185px] input-no-spinner"
                />
                <Button
                    type="button"
                    disabled={preview || loading || !hasGrade || quantity < 1 || quantity > 200}
                    title={!hasGrade ? t('form.exam.select_grade_first') : undefined}
                    onClick={() => generateWordsQuestion(question, quantity)}
                    className="flex items-center gap-2 w-full lg:max-w-[185px]"
                >
                    {loading ? (
                        <>
                            <LoaderCircle className="animate-spin text-white" size={20} />
                            {t('form.exam.loading')}
                        </>
                    ) : (
                        <>
                            <Sparkles size={16} />
                            {t('form.exam.generate_words')}
                        </>
                    )}
                </Button>
            </div>
            {!hasGrade && !preview && (
                <p className="text-xs text-amber-700 dark:text-amber-300 text-right">
                    {t('form.exam.select_grade_first')}
                </p>
            )}
            <Textarea
                placeholder={t(`text-editor.editor.${question.name}`)}
                value={question.data}
                onChange={(e) =>
                    handleWordsChange(e.target.value, question.type, question.order as number)
                }
                className="resize-none min-h-[250px] max-h-[250px] dark:text-white"
                disabled={
                    words.length >= maxLength &&
                    question.data[question.data.length - 1] === ' '
                }
            />
            <div className="grid grid-cols-4 w-full gap-2 overflow-y-auto max-h-[250px] pr-4 dark:text-white">
                {shouldDisplay &&
                    words.map((word: string, i: number) => (
                        <div
                            key={i}
                            className="p-2 border border-border dark:border-darkBorder rounded-md overflow-hidden text-center min-h-[42px] flex items-center justify-between gap-2"
                            style={{
                                width: '100%',
                                whiteSpace: 'nowrap',
                                textOverflow: 'ellipsis',
                            }}
                        >
                            <span className="truncate uppercase text-xs">{word}</span>

                            <button type="button" onClick={() => removeWord(word)}>
                                <XIcon size={14} />
                            </button>
                        </div>
                    ))}
            </div>
            {shouldDisplay && (
                <div className="w-full flex justify-between dark:text-white -mt-1 pr-6 text-xs font-bold">
                    <p
                        className={`${words.length > maxLength && 'text-destructive dark:text-darkDestructive'}`}
                    >
                        {`${t('text-editor.editor.total')}`} {`(${words.length})`}
                    </p>
                </div>
            )}
        </div>
    );
};

const QuestionsEditor: React.FC<TQuestionEditorProps> = ({
    question,
    field,
    index,
    isEditable = true,
    preview = false,
}) => {
    const t = useTranslations();
    const queryClient = useQueryClient();
    const { hasScopePermission } = useRBAC();
    const isAdmin = hasScopePermission([SCOPE_ADMIN]);

    const {
        useReference,
        setUseReference,
        handleChangeQuestionType,
        handleChangeQuestionReferenceMaterial,
        setReference,
        setBlockedQuestions,
        form,
    } = useQuestions();

    const { questions } = form.watch();

    // Inline collapsible quick-add state (plain controlled inputs, no nested form or dialog)
    const [showInlineCreate, setShowInlineCreate] = useState<boolean>(false);
    const [inlineMode, setInlineMode] = useState<'file' | 'text'>('file');
    const [inlineTitle, setInlineTitle] = useState<string>('');
    const [inlineDescription, setInlineDescription] = useState<string>('');
    const [inlineTextContent, setInlineTextContent] = useState<string>('');
    const [inlineFile, setInlineFile] = useState<File | null>(null);
    const [inlineUploadProgress, setInlineUploadProgress] = useState<number>(0);
    const [inlineUploadStage, setInlineUploadStage] = useState<'idle' | 'uploading' | 'confirming'>('idle');
    const [showExtractedPreview, setShowExtractedPreview] = useState<boolean>(false);

    useEffect(() => {
        if (questions.length > 2 && questions[2].type === QuestionType.Phrases) {
            setReference(questions[2].data);
        } else {
            setReference('');
        }

        const blockedQuestions = questions
            .filter((q: IQuestionEditor, idx: number) => idx > 2)
            .map((q: IQuestionEditor) => q.data)
            .filter((q: string) => q.length > 0);

        setBlockedQuestions(blockedQuestions);
    }, [questions, setReference, setBlockedQuestions]);

    useEffect(() => {
        if (
            question?.type &&
            (question.type === QuestionType.LogicalSituations ||
                question.type === QuestionType.ShortExplanations)
        ) {
            setUseReference(false);
        }
    }, [question, setUseReference]);

    const isSpecificKnowledge = question?.type === QuestionType.IndustryAreas;

    // Source: https://tanstack.com/query/v5/docs/framework/react/reference/useQuery
    const {
        data: pickerData,
        isPending: isPickerPending,
        isFetching: isPickerFetching,
        isError: isPickerError,
        refetch: refetchPicker,
    } = useQuery({
        queryKey: ['reference-materials-picker'],
        queryFn: () =>
            listReferenceMaterials({
                page_size: -1,
                status: 'ready',
                include_archived: false,
            }),
        enabled: !preview && isEditable && isAdmin,
        refetchOnMount: 'always',
        refetchOnWindowFocus: false,
        retry: 1,
    });

    const pickerItems = pickerData?.items ?? [];
    const selectedId = question?.reference_material_id ?? null;
    const matchedPickerItem = selectedId
        ? pickerItems.find((item) => item.id === selectedId) ?? null
        : null;

    const { data: activeMaterialDetail, isLoading: isLoadingMaterialDetail } =
        useQuery<IReferenceMaterialDetail>({
            queryKey: ['reference-material', selectedId],
            queryFn: () => getReferenceMaterialById(selectedId as string),
            enabled:
                isSpecificKnowledge &&
                Boolean(selectedId) &&
                isAdmin &&
                (showExtractedPreview || (!matchedPickerItem && !preview && isEditable)),
            retry: false,
            refetchInterval: (query) => {
                if (query.state.errorUpdateCount >= 5) return false;
                const status = query.state.data?.status;
                return !status || status === 'processing' || status === 'registering'
                    ? 3000
                    : false;
            },
        });

    const attachCreatedMaterial = (created: IReferenceMaterialDetail) => {
        const summary: IReferenceMaterialSummary = {
            id: created.id,
            title: created.title,
            source_type: created.source_type,
            status: created.status,
            original_filename: created.original_filename,
            content_type: created.content_type,
            archived_at: created.archived_at,
        };
        handleChangeQuestionReferenceMaterial(
            created.id,
            field.value,
            Number(question.order),
            summary
        );
        queryClient.setQueryData(['reference-material', created.id], created);
        queryClient.invalidateQueries({ queryKey: ['reference-materials-picker'] });
        queryClient.invalidateQueries({ queryKey: ['reference-materials'] });
        setShowInlineCreate(false);
        setInlineTitle('');
        setInlineDescription('');
        setInlineTextContent('');
        setInlineFile(null);
        setInlineUploadProgress(0);
        setInlineUploadStage('idle');
    };

    const inlineCreateTextMutation = useMutation({
        mutationFn: () =>
            createTextReferenceMaterial({
                title: inlineTitle.trim(),
                description: inlineDescription.trim() || null,
                extracted_text: inlineTextContent,
            }),
        onSuccess: (created) => {
            toast.success(t('toast.success.form.reference_material_created'));
            attachCreatedMaterial(created);
        },
        onError: (error: unknown) => {
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    const inlineUploadMutation = useMutation({
        mutationFn: async () => {
            if (!inlineFile) {
                throw new Error('No file selected');
            }
            const validation = validateReferenceMaterialFile(inlineFile);
            if (!validation.ok) {
                throw new Error(validation.errorKey);
            }
            setInlineUploadStage('uploading');
            setInlineUploadProgress(0);
            const title = inlineTitle.trim() || stripFileExtension(inlineFile.name);
            return uploadReferenceMaterialFile({
                title,
                description: inlineDescription.trim() || null,
                file: inlineFile,
                contentType: validation.contentType,
                onProgress: (percent) => {
                    setInlineUploadProgress(percent);
                    if (percent >= 100) {
                        setInlineUploadStage('confirming');
                    }
                },
            });
        },
        onSuccess: (created) => {
            toast.success(t('toast.success.form.reference_material_created'));
            attachCreatedMaterial(created);
        },
        onError: (error: unknown) => {
            setInlineUploadStage('idle');
            setInlineUploadProgress(0);
            if (error instanceof Error && error.message.startsWith('toast.errors.form.')) {
                toast.error(t(error.message));
                return;
            }
            toast.error(
                t(
                    getReferenceMaterialErrorToastKey(
                        error,
                        'toast.errors.form.reference_material_upload_failed'
                    )
                )
            );
        },
    });

    const inlineRetryMutation = useMutation({
        mutationFn: (materialId: string) => retryReferenceMaterial(materialId),
        onSuccess: (retried) => {
            toast.success(t('toast.success.form.reference_material_retried'));
            attachCreatedMaterial(retried);
        },
        onError: (error: unknown) => {
            toast.error(t(getReferenceMaterialErrorToastKey(error)));
        },
    });

    if (!question) return null;

    const options = [
        QuestionType.IndustryAreas,
        QuestionType.MultipleChoice,
        QuestionType.LogicalSituations,
        QuestionType.UnderstantindCheck,
        QuestionType.ShortExplanations,
    ];
    const question_type = question.type;

    if (question_type === QuestionType.Words || question_type === QuestionType.ComplexWords) {
        return (
            <QuestionsEditorWords
                question={question}
                maxLength={index === 1 ? 40 : 60}
                preview={preview}
            />
        );
    }

    if (question_type === QuestionType.Phrases) {
        return (
            <TextEditor
                data={question.formatted_data}
                questionType={question_type}
                order={Number(question.order)}
                preview={preview}
            />
        );
    }

    const effectiveSummary: IReferenceMaterialSummary | null =
        activeMaterialDetail ?? matchedPickerItem ?? question.reference_material ?? null;
    const effectiveStatus = effectiveSummary?.status ?? null;
    const isArchivedSelected = Boolean(effectiveSummary?.archived_at);
    const isProcessingSelected =
        Boolean(selectedId) &&
        (effectiveStatus === 'processing' || effectiveStatus === 'registering');
    const isFailedSelected = Boolean(selectedId) && effectiveStatus === 'failed';
    const isLegacyThemeOnly = !selectedId && Boolean(question.theme);
    const isReferenceMaterialReady = selectedId
        ? effectiveStatus === 'ready'
        : Boolean(question.theme);

    const selectOptions: Array<{ value: string; label: string }> = [];
    if (isLegacyThemeOnly && question.theme) {
        selectOptions.push({
            value: `${LEGACY_THEME_PREFIX}${question.theme}`,
            label: t(`form.exam.${question.theme}`),
        });
    }
    if (selectedId && !matchedPickerItem) {
        const fallbackTitle = effectiveSummary?.title ?? selectedId;
        const suffix = isArchivedSelected
            ? ` (${t('reference_materials.badge_archived')})`
            : isProcessingSelected
                ? ` (${t('reference_materials.status_processing')})`
                : isFailedSelected
                    ? ` (${t('reference_materials.status_failed')})`
                    : '';
        selectOptions.push({
            value: selectedId,
            label: `${fallbackTitle}${suffix}`,
        });
    }
    for (const item of pickerItems) {
        selectOptions.push({ value: item.id, label: item.title });
    }

    const currentSelectValue = selectedId
        ? selectedId
        : isLegacyThemeOnly && question.theme
            ? `${LEGACY_THEME_PREFIX}${question.theme}`
            : undefined;

    const handleSelectMaterial = (value: string) => {
        if (!value || value.startsWith(LEGACY_THEME_PREFIX)) return;
        const picked = pickerItems.find((item) => item.id === value);
        const summary: IReferenceMaterialSummary | null = picked
            ? {
                id: picked.id,
                title: picked.title,
                source_type: picked.source_type,
                status: picked.status,
                original_filename: picked.original_filename,
                content_type: picked.content_type,
                archived_at: picked.archived_at,
            }
            : effectiveSummary && effectiveSummary.id === value
                ? effectiveSummary
                : null;
        handleChangeQuestionReferenceMaterial(value, field.value, Number(question.order), summary);
        setShowExtractedPreview(false);
    };

    const isInlineBusy = inlineCreateTextMutation.isPending || inlineUploadMutation.isPending;

    return (
        <>
            <div className="flex flex-col gap-3">
                <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-2">
                    <Select
                        onValueChange={(nextType) =>
                            handleChangeQuestionType(nextType, field.value, Number(question.order))
                        }
                        defaultValue={question_type}
                        disabled={preview || !isEditable}
                    >
                        <SelectTrigger className="w-full sm:w-1/2">
                            <SelectValue placeholder={t('form.exam.question_type')} />
                        </SelectTrigger>
                        <SelectContent>
                            <SelectGroup>
                                {options.map((value) => (
                                    <SelectItem key={value} value={value}>
                                        {t(`form.exam.${value}`)}
                                    </SelectItem>
                                ))}
                            </SelectGroup>
                        </SelectContent>
                    </Select>

                    {question_type !== QuestionType.LogicalSituations &&
                        question_type !== QuestionType.ShortExplanations &&
                        question_type !== QuestionType.IndustryAreas && (
                        <div className="flex items-center gap-2">
                            <span className="text-sm dark:text-white">
                                {useReference
                                    ? t('form.exam.use_reference')
                                    : t('form.exam.dont_use_reference')}
                            </span>
                            <Switch
                                id="switch-use-reference"
                                checked={useReference}
                                onClick={() => setUseReference(!useReference)}
                                disabled={preview || !isEditable}
                            />
                        </div>
                    )}

                    {question_type === QuestionType.IndustryAreas && (
                        <div className="flex flex-1 items-center gap-2">
                            <Select
                                onValueChange={handleSelectMaterial}
                                value={currentSelectValue}
                                disabled={
                                    preview ||
                                    !isEditable ||
                                    (!preview && isEditable && isAdmin && isPickerPending)
                                }
                            >
                                <SelectTrigger className="w-full">
                                    <SelectValue
                                        placeholder={
                                            !preview && isEditable && isAdmin && isPickerPending
                                                ? t('form.exam.reference_materials_loading')
                                                : t('form.exam.select_reference_material')
                                        }
                                    />
                                </SelectTrigger>
                                <SelectContent>
                                    <SelectGroup>
                                        {selectOptions.map((option) => (
                                            <SelectItem key={option.value} value={option.value}>
                                                {option.label}
                                            </SelectItem>
                                        ))}
                                    </SelectGroup>
                                </SelectContent>
                            </Select>

                            {!preview && isEditable && isAdmin && (
                                <Button
                                    type="button"
                                    variant="outline"
                                    size="sm"
                                    onClick={() => setShowInlineCreate((prev) => !prev)}
                                    className="shrink-0 inline-flex items-center gap-1"
                                >
                                    <Plus className="h-4 w-4" />
                                    {t('form.exam.add_new_reference_material')}
                                    {showInlineCreate ? (
                                        <ChevronUp className="h-3.5 w-3.5" />
                                    ) : (
                                        <ChevronDown className="h-3.5 w-3.5" />
                                    )}
                                </Button>
                            )}
                        </div>
                    )}
                </div>

                {question_type === QuestionType.IndustryAreas && (
                    <div className="space-y-2">
                        {!preview && isEditable && isAdmin && isPickerError && (
                            <div
                                role="alert"
                                className="flex items-center justify-between gap-2 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-700 dark:bg-red-950/40 dark:text-red-200"
                            >
                                <span>{t('form.exam.reference_materials_load_error')}</span>
                                <Button
                                    type="button"
                                    variant="outline"
                                    size="sm"
                                    disabled={isPickerFetching}
                                    onClick={() => refetchPicker()}
                                >
                                    {t('form.exam.retry_load_reference_materials')}
                                </Button>
                            </div>
                        )}

                        {!preview &&
                            isEditable &&
                            isAdmin &&
                            !isPickerPending &&
                            !isPickerError &&
                            pickerItems.length === 0 &&
                            !selectedId &&
                            !isLegacyThemeOnly && (
                            <div
                                role="status"
                                className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                            >
                                {t('form.exam.no_reference_materials')}
                            </div>
                        )}

                        {isLegacyThemeOnly && (
                            <div
                                role="status"
                                className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                            >
                                {t('form.exam.legacy_theme_readonly_notice')}
                            </div>
                        )}

                        {isArchivedSelected && (
                            <div
                                role="status"
                                className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                            >
                                {t('form.exam.archived_material_readonly_notice')}
                            </div>
                        )}

                        {isProcessingSelected && (
                            <div
                                role="status"
                                className="flex items-center gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                            >
                                <LoaderCircle className="h-4 w-4 animate-spin shrink-0" />
                                <span>{t('form.exam.processing_reference_material')}</span>
                            </div>
                        )}

                        {isFailedSelected && selectedId && (
                            <div
                                role="alert"
                                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-700 dark:bg-red-950/40 dark:text-red-200"
                            >
                                <span>{t('form.exam.reference_material_failed')}</span>
                                {!preview && isEditable && isAdmin && (
                                    <div className="flex items-center gap-2">
                                        {effectiveSummary?.source_type === 'file' && (
                                            <Button
                                                type="button"
                                                variant="outline"
                                                size="sm"
                                                disabled={inlineRetryMutation.isPending}
                                                onClick={() =>
                                                    inlineRetryMutation.mutate(selectedId)
                                                }
                                                className="inline-flex items-center gap-1"
                                            >
                                                <RefreshCw className="h-3.5 w-3.5" />
                                                {t('reference_materials.retry_button')}
                                            </Button>
                                        )}
                                        <Button
                                            type="button"
                                            variant="outline"
                                            size="sm"
                                            onClick={() => {
                                                setInlineMode('file');
                                                setShowInlineCreate(true);
                                            }}
                                        >
                                            {t('form.exam.replace_file')}
                                        </Button>
                                    </div>
                                )}
                            </div>
                        )}

                        {selectedId && effectiveStatus === 'ready' && isAdmin && (
                            <div className="space-y-1">
                                <Button
                                    type="button"
                                    variant="ghost"
                                    size="sm"
                                    onClick={() => setShowExtractedPreview((prev) => !prev)}
                                    className="h-7 px-2 text-xs text-slate-600 dark:text-slate-300"
                                >
                                    <FileText className="mr-1.5 h-3.5 w-3.5" />
                                    {t('form.exam.preview_extracted_text')}
                                </Button>
                                {showExtractedPreview && (
                                    <div className="max-h-40 overflow-y-auto rounded-md border border-slate-200 bg-slate-50 p-3 text-xs whitespace-pre-wrap text-slate-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200">
                                        {isLoadingMaterialDetail
                                            ? t('form.exam.reference_materials_loading')
                                            : activeMaterialDetail?.extracted_text ||
                                              t('reference_materials.no_extracted_text')}
                                    </div>
                                )}
                            </div>
                        )}

                        {showInlineCreate && !preview && isEditable && isAdmin && (
                            <div className="space-y-3 rounded-md border border-slate-200 bg-slate-50 p-4 text-slate-800 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100">
                                <div className="flex items-center justify-between gap-2">
                                    <div className="flex gap-2">
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant={inlineMode === 'file' ? 'default' : 'outline'}
                                            disabled={isInlineBusy}
                                            onClick={() => setInlineMode('file')}
                                            className="inline-flex items-center gap-1.5"
                                        >
                                            <FileUp className="h-3.5 w-3.5" />
                                            {t('reference_materials.upload_file_button')}
                                        </Button>
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant={inlineMode === 'text' ? 'default' : 'outline'}
                                            disabled={isInlineBusy}
                                            onClick={() => setInlineMode('text')}
                                            className="inline-flex items-center gap-1.5"
                                        >
                                            <FileText className="h-3.5 w-3.5" />
                                            {t('reference_materials.add_text_button')}
                                        </Button>
                                    </div>
                                    <Button
                                        type="button"
                                        variant="ghost"
                                        size="sm"
                                        disabled={isInlineBusy}
                                        onClick={() => setShowInlineCreate(false)}
                                    >
                                        <XIcon className="h-4 w-4" />
                                    </Button>
                                </div>

                                {inlineMode === 'file' ? (
                                    <div className="space-y-3">
                                        <div className="space-y-1">
                                            <Label htmlFor={`inline-rm-file-${index}`}>
                                                {t('reference_materials.field_file')}
                                            </Label>
                                            <Input
                                                id={`inline-rm-file-${index}`}
                                                type="file"
                                                accept={ACCEPTED_REFERENCE_MATERIAL_EXTENSIONS}
                                                disabled={isInlineBusy}
                                                onChange={(e) => {
                                                    const file = e.target.files?.[0] ?? null;
                                                    setInlineFile(file);
                                                    if (file && !inlineTitle.trim()) {
                                                        setInlineTitle(
                                                            stripFileExtension(file.name)
                                                        );
                                                    }
                                                }}
                                            />
                                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                                {t('reference_materials.supported_formats_hint')}
                                            </p>
                                        </div>
                                        <div className="space-y-1">
                                            <Label htmlFor={`inline-rm-file-title-${index}`}>
                                                {t('reference_materials.field_title')}
                                            </Label>
                                            <Input
                                                id={`inline-rm-file-title-${index}`}
                                                value={inlineTitle}
                                                disabled={isInlineBusy}
                                                onChange={(e) => setInlineTitle(e.target.value)}
                                                placeholder={t(
                                                    'reference_materials.field_title_placeholder'
                                                )}
                                                maxLength={255}
                                            />
                                        </div>
                                        {inlineUploadMutation.isPending && (
                                            <div className="space-y-1.5">
                                                <p className="text-xs text-slate-600 dark:text-slate-300">
                                                    {inlineUploadStage === 'confirming'
                                                        ? t('reference_materials.confirming_upload')
                                                        : `${t('reference_materials.uploading_progress')} ${inlineUploadProgress}%`}
                                                </p>
                                                <Progress value={inlineUploadProgress} />
                                            </div>
                                        )}
                                        <div className="flex justify-end gap-2">
                                            <Button
                                                type="button"
                                                variant="outline"
                                                size="sm"
                                                disabled={isInlineBusy}
                                                onClick={() => setShowInlineCreate(false)}
                                            >
                                                {t('reference_materials.cancel')}
                                            </Button>
                                            <Button
                                                type="button"
                                                size="sm"
                                                disabled={!inlineFile || isInlineBusy}
                                                onClick={() => inlineUploadMutation.mutate()}
                                            >
                                                {inlineUploadMutation.isPending && (
                                                    <LoaderCircle className="mr-1.5 h-4 w-4 animate-spin" />
                                                )}
                                                {t('reference_materials.upload_button')}
                                            </Button>
                                        </div>
                                    </div>
                                ) : (
                                    <div className="space-y-3">
                                        <div className="space-y-1">
                                            <Label htmlFor={`inline-rm-text-title-${index}`}>
                                                {t('reference_materials.field_title')}
                                            </Label>
                                            <Input
                                                id={`inline-rm-text-title-${index}`}
                                                value={inlineTitle}
                                                disabled={isInlineBusy}
                                                onChange={(e) => setInlineTitle(e.target.value)}
                                                placeholder={t(
                                                    'reference_materials.field_title_placeholder'
                                                )}
                                                maxLength={255}
                                            />
                                        </div>
                                        <div className="space-y-1">
                                            <Label htmlFor={`inline-rm-text-body-${index}`}>
                                                {t('reference_materials.field_extracted_text')}
                                            </Label>
                                            <Textarea
                                                id={`inline-rm-text-body-${index}`}
                                                value={inlineTextContent}
                                                disabled={isInlineBusy}
                                                onChange={(e) =>
                                                    setInlineTextContent(e.target.value)
                                                }
                                                placeholder={t(
                                                    'reference_materials.field_extracted_text_placeholder'
                                                )}
                                                rows={5}
                                            />
                                            <p className="text-xs text-slate-500 dark:text-slate-400">
                                                {t('reference_materials.min_text_hint')}
                                            </p>
                                        </div>
                                        <div className="flex justify-end gap-2">
                                            <Button
                                                type="button"
                                                variant="outline"
                                                size="sm"
                                                disabled={isInlineBusy}
                                                onClick={() => setShowInlineCreate(false)}
                                            >
                                                {t('reference_materials.cancel')}
                                            </Button>
                                            <Button
                                                type="button"
                                                size="sm"
                                                disabled={
                                                    isInlineBusy ||
                                                    inlineTitle.trim().length === 0 ||
                                                    inlineTextContent.trim().length < 10
                                                }
                                                onClick={() => inlineCreateTextMutation.mutate()}
                                            >
                                                {inlineCreateTextMutation.isPending && (
                                                    <LoaderCircle className="mr-1.5 h-4 w-4 animate-spin" />
                                                )}
                                                {t('reference_materials.create_button')}
                                            </Button>
                                        </div>
                                    </div>
                                )}
                            </div>
                        )}
                    </div>
                )}
            </div>

            <TextEditor
                data={question.formatted_data}
                questionType={question_type}
                order={Number(question.order)}
                preview={preview}
                theme={question.theme}
                referenceMaterialId={selectedId}
                isReferenceMaterialReady={isReferenceMaterialReady}
            />
            {question_type === QUESTION_TYPE_MULTIPLE_CHOICE && (
                <AnswersEditor question={question} preview={preview} />
            )}
        </>
    );
};

export default QuestionsEditor;
