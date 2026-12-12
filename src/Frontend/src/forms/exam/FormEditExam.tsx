import { useEffect, useState } from "react";
import { useWatch } from "react-hook-form";
import { useTranslations } from "next-intl";
import { z } from "zod";
import { enUS, es, ptBR } from "date-fns/locale";
import { TFormEditProps } from "@/interfaces/component";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import QuestionPreview from "@/components/question-preview/QuestionsPreview";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import { Input } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Form, FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { CalendarIcon } from "lucide-react";
import { cn } from "@/libs/shadcn/utils";
import { getFormattedDate } from "@/utils";
import { useParams } from "next/navigation";
import { IExamResponse } from "@/interfaces/exam";
import { SchemaEditExamDefaultValues } from "./schema";
import { isEmpty } from "lodash";
import { getAvailableExamGrades, isGradeWithoutGroupsError, updateExamById } from "@/services/exam";
import { getReferenceMaterialErrorToastKey, isReferenceMaterialError } from "@/services/reference-materials";
import { QuestionType } from "@/constants/enums";
import { IQuestion } from "@/interfaces/question";
import { TimePicker } from "@/components/ui/time-picker";
import SkeletonSheet from "@/components/skeletons/SkeletonSheet";
import Loading from "@/components/loading/Loading";
import { toast } from "react-toastify";
import { useLoading } from "@/context/loading";
import FormQuestions from "./FormQuestions";
import { useQuestions } from "@/context/questions";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

type TViewProps = {
    preview?: boolean
}

interface FormEditExamProps extends TFormEditProps, TViewProps {}

const FormEditExam : React.FC<FormEditExamProps> = ({ formData, setOpen, preview = false }) => {
    const [startDate, setStartDate] = useState<Date>(new Date());
    const [gradeChangedWarning, setGradeChangedWarning] = useState<boolean>(false);
    const { loading, setLoading } = useLoading()
    
    const t = useTranslations();
    const { locale } = useParams();
    const queryClient = useQueryClient();
    const { data, isLoading, isFetching } = useQuery<IExamResponse | z.infer<typeof formData.schema>>({
        queryKey: ['exam', formData.id ?? 'current'],
        queryFn: formData.defaultValues,
    });

    const { form, resetForm } = useQuestions()

    const today = new Date();
    const examStartDate = data?.start_date ? new Date(data.start_date) : null;
    if (examStartDate) {
        examStartDate.setMinutes(examStartDate.getMinutes() - 30); // to allow a quick edition until 30 minutes before exam start date
    }
    const isEditable = examStartDate ? today <= examStartDate : false;

    // Source: https://tanstack.com/query/v5/docs/framework/react/reference/useQuery
    const {
        data: rawAvailableGrades = [],
        isPending: isPendingGrades,
        isFetching: isFetchingGrades,
        isError: isGradesError,
        isSuccess: isGradesSuccess,
        refetch: refetchGrades,
    } = useQuery<string[]>({
        queryKey: ['exam-available-grades'],
        queryFn: getAvailableExamGrades,
        refetchOnMount: 'always',
        refetchOnWindowFocus: false,
        retry: 1,
        enabled: !preview && isEditable,
    });

    const isLoadingGrades = !preview && isEditable && (isPendingGrades || isFetchingGrades);
    const activeGrades =
        isGradesSuccess && !isGradesError && !isFetchingGrades
            ? rawAvailableGrades
            : [];

    useEffect(() => {
        if (data && !isEmpty(data)) {
            const transformDateStringInDate = { 
                ...data, 
                grade: data.grade || '',
                start_date: new Date(data.start_date), 
                end_date: new Date(data.end_date),
                questions: data.questions.map((q: IQuestion) => ({
                    ...q,
                    data: q.data || '',
                    formatted_data: q.formatted_data || '',
                    theme: q.theme ?? null,
                    reference_material_id: q.reference_material_id ?? null,
                    reference_material: q.reference_material ?? null,
                    answers: Array.isArray(q.answers) ? q.answers : []
                }))
            };
            const newData = Object.assign({}, transformDateStringInDate);

            form.reset(newData);
            setGradeChangedWarning(false);
        }
    // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [data]);

    const watchQuestions: IQuestion[] = useWatch({ control: form.control, name: 'questions' }) ?? [];
    const watchedGrade: string = useWatch({ control: form.control, name: 'grade' }) ?? '';
    const hasUnreadyReferenceMaterial = watchQuestions.some(
        (q) =>
            q.type === QuestionType.IndustryAreas &&
            Boolean(q.reference_material_id) &&
            Boolean(q.reference_material?.status) &&
            q.reference_material?.status !== 'ready'
    );
    const { errors } = form.formState

    const onSubmit = async (values: z.infer<typeof formData.schema>) => {
        if (hasUnreadyReferenceMaterial) return;
        setLoading(true)
        try {
            const payload = {
                ...values,
                questions: Array.isArray(values.questions)
                    ? values.questions.map(
                        ({ reference_material: _summary, ...question }: any) => question
                    )
                    : values.questions,
            };
            await updateExamById(data.id, payload);
            resetForm()
            setOpen(false)
            queryClient.invalidateQueries({ queryKey: ['exams'] });
            queryClient.invalidateQueries({ queryKey: ['reference-materials'] });
            queryClient.invalidateQueries({ queryKey: ['reference-materials-picker'] });
        } catch (error) {
            if (isGradeWithoutGroupsError(error)) {
                toast.error(t('toast.errors.form.grade_without_groups'));
                form.setValue('grade', data?.grade || '', { shouldValidate: true });
                setGradeChangedWarning(false);
                queryClient.invalidateQueries({ queryKey: ['exam-available-grades'] });
            } else if (isReferenceMaterialError(error)) {
                toast.error(t(getReferenceMaterialErrorToastKey(error)));
                queryClient.invalidateQueries({ queryKey: ['reference-materials-picker'] });
            } else {
                toast.error(t('toast.errors.form.edit_exam'));
            }
        } finally {
            setLoading(false)
        }
    }

    const handleSelectDay = (day: Date | undefined, onChange:any) => {
        if (day) {
            setStartDate(day)
        }
        onChange(day)
    }

    if ( !data || isEmpty(data) || isLoading || isFetching ) { return <SkeletonSheet/> }

    const currentExamGrade = typeof data.grade === 'string' ? data.grade : '';
    const selectableGrades =
        currentExamGrade && !activeGrades.includes(currentExamGrade)
            ? [currentExamGrade, ...activeGrades]
            : activeGrades;
    const isLegacyGradeWithoutClasses =
        !preview &&
        isEditable &&
        isGradesSuccess &&
        !isFetchingGrades &&
        Boolean(currentExamGrade) &&
        !activeGrades.includes(currentExamGrade);

    const renderField = (fieldName: string) => {
        if (fieldName === 'id') {
            return (
                <FormField
                    control={form.control}
                    name={fieldName as any}
                    render={({ field }) => (
                        <FormItem className="space-y-2">
                            <FormLabel>{t(`form.exam.edit.${field.name}`)}</FormLabel>
                            <FormControl>
                                <Input
                                    {...field}
                                    placeholder={t(`form.exam.edit.${field.name}`)}
                                    type={"text"}
                                    disabled={true}
                                    value={field.value}
                                />
                            </FormControl>
                            {errors[field.name] && (
                                <span className="text-red-500 text-sm">{errors[field.name]?.message && t(errors[field.name]?.message?.toString())}</span>
                            )}
                        </FormItem>
                    )}
                />
            )
        }

        if (fieldName === 'name') {
            return (
                <FormField
                    control={form.control}
                    name={fieldName}
                    render={({ field }) => (
                        <FormItem className="space-y-2">
                            <FormLabel>{t(`form.exam.edit.${field.name}`)}</FormLabel>
                            <FormControl>
                                <Input
                                    {...field}
                                    placeholder={t(`form.exam.edit.${field.name}`)}
                                    type={"text"}
                                    disabled={!isEditable || preview}
                                    value={field.value}
                                />
                            </FormControl>
                            {errors[field.name] && (
                                <span className="text-red-500 text-sm">{errors[field.name]?.message && t(errors[field.name]?.message?.toString())}</span>
                            )}
                        </FormItem>
                    )}
                />
            )
        }

        if (fieldName === 'questions') {
            return (
                <FormQuestions isEditable={isEditable} preview={preview} />
            )
        }

        if (fieldName === 'grade') {
            return (
                <FormField
                    control={form.control}
                    name={fieldName as any}
                    render={({ field }) => {
                        const handleGradeChange = (nextGrade: string) => {
                            const prevGrade = form.getValues('grade');
                            if (prevGrade && nextGrade !== prevGrade && watchQuestions.length > 0) {
                                setGradeChangedWarning(true);
                                toast.warning(t('toast.warnings.form.exam_grade_changed'));
                            }
                            field.onChange(nextGrade);
                        };

                        return (
                            <FormItem className="space-y-2">
                                <FormLabel>{t(`form.exam.edit.${field.name}`)}</FormLabel>
                                <Select
                                    onValueChange={handleGradeChange}
                                    value={field.value || ''}
                                    disabled={
                                        !isEditable ||
                                        field.disabled ||
                                        preview ||
                                        isLoadingGrades ||
                                        isGradesError
                                    }
                                >
                                    <FormControl>
                                        <SelectTrigger>
                                            <SelectValue
                                                placeholder={
                                                    isLoadingGrades
                                                        ? t('form.exam.grades_loading')
                                                        : t('form.exam.edit.grade_placeholder')
                                                }
                                            />
                                        </SelectTrigger>
                                    </FormControl>
                                    <SelectContent>
                                        {selectableGrades.map((grade) => (
                                            <SelectItem key={grade} value={grade}>
                                                {grade}
                                            </SelectItem>
                                        ))}
                                    </SelectContent>
                                </Select>
                                {isLegacyGradeWithoutClasses && (
                                    <div
                                        role="status"
                                        className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                                    >
                                        {t('form.exam.legacy_grade_no_classes_warning')}
                                    </div>
                                )}
                                {!preview && isEditable && isGradesError && (
                                    <div
                                        role="alert"
                                        className="flex items-center justify-between gap-2 rounded-md border border-red-300 bg-red-50 px-3 py-2 text-xs text-red-800 dark:border-red-700 dark:bg-red-950/40 dark:text-red-200"
                                    >
                                        <span>{t('form.exam.grades_load_error')}</span>
                                        <Button
                                            type="button"
                                            variant="outline"
                                            size="sm"
                                            disabled={isFetchingGrades}
                                            onClick={() => refetchGrades()}
                                        >
                                            {t('form.exam.retry_load_grades')}
                                        </Button>
                                    </div>
                                )}
                                {gradeChangedWarning && (
                                    <div
                                        role="alert"
                                        className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                                    >
                                        {t('form.exam.grade_changed_warning')}
                                    </div>
                                )}
                                <FormMessage />
                            </FormItem>
                        );
                    }}
                />
            )
        }

        if (['start_date', 'end_date'].includes(fieldName)) {
            return (
                <FormField
                    control={form.control}
                    name={fieldName as any}
                    render={({ field }) => (
                        <FormItem className="space-y-2 flex flex-col">
                            <FormLabel>{t(`form.exam.edit.${field.name}`)}</FormLabel>
                            <Popover>
                                <FormControl>
                                    <PopoverTrigger asChild>
                                        <Button
                                            disabled={!isEditable || preview}
                                            variant="outline"
                                            className={cn(
                                                "w-full justify-start text-left font-normal dark:text-white",
                                                !field.value && "text-muted-foreground"
                                            )}
                                        >
                                            <CalendarIcon className="mr-2 h-4 w-4" />
                                            {field.value && (getFormattedDate(locale as string, new Date(field.value)))}
                                        </Button>
                                    </PopoverTrigger>
                                </FormControl>
                                <PopoverContent className="w-auto p-0">
                                    <Calendar
                                        mode="single"
                                        selected={field.value}
                                        onSelect={fieldName === 'start_date' ? (day) => handleSelectDay(day, field.onChange) : field.onChange}
                                        initialFocus
                                        fromDate={fieldName === 'start_date' ? new Date() : startDate} 
                                        locale={locale === 'es-ES' ? es : locale === 'en-US' ? enUS : ptBR}
                                    />
                                    <div className="p-3 border-t border-border dark:border-darkBorder">
                                        <TimePicker
                                            setDate={field.onChange}
                                            date={field.value}
                                        />
                                    </div>
                                </PopoverContent>
                            </Popover>
                            {errors[field.name] && (
                                <span className="text-red-500 text-sm">{errors[field.name]?.message && t(errors[field.name]?.message?.toString())}</span>
                            )}
                        </FormItem>
                    )}
                />
            )
        }

        return null;
    }

    return (
        <>
            <Form {...form}>
                <form onSubmit={form.handleSubmit(onSubmit)} className="w-full space-y-2">
                    <div className="grid space-y-2">
                        {Object.keys(SchemaEditExamDefaultValues).map((fieldName) => {
                            return (
                                <fieldset key={fieldName} className="field-item w-full">
                                    {renderField(fieldName)}
                                </fieldset>
                            );
                        })}
                    </div>

                    <div className="flex w-full gap-4 items-center">
                        <div className="flex w-full gap-2 items-center">
                            <Button
                                type="submit"
                                variant={"secondary"}
                                className="w-full"
                                disabled={
                                    loading ||
                                    preview ||
                                    !isEditable ||
                                    hasUnreadyReferenceMaterial ||
                                    (isGradesError && watchedGrade !== currentExamGrade)
                                }
                            >
                                { !loading ?  t('form.exam.edit.confirm') : <Loading style="horizontal" text={true} size={16}/>}
                            </Button>
                            {watchQuestions && watchQuestions.find((q: IQuestion)=> !isEmpty(q.data)) && (
                                <QuestionPreview questions={watchQuestions}/>   
                            )}
                        </div>
                    </div>
                    {!loading && (
                        <Button variant="destructive" type="button" onClick={()=> setOpen(false)} className="w-full">
                            {preview ? t('form.exam.close') : t('form.exam.create.cancel')}
                        </Button>
                    )}
                </form>
            </Form>
        </>
    )
}

export default FormEditExam;