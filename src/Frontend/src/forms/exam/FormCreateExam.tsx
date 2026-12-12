import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { useWatch } from "react-hook-form";
import { z } from "zod";
import { ptBR, enUS, es } from "date-fns/locale";
import { TFormCreateProps } from "@/interfaces/component";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createExam, getAvailableExamGrades, isGradeWithoutGroupsError } from "@/services/exam";
import { getReferenceMaterialErrorToastKey, isReferenceMaterialError } from "@/services/reference-materials";
import { QuestionType } from "@/constants/enums";
import { getFormattedDate } from "@/utils";

import QuestionPreview from "@/components/question-preview/QuestionsPreview";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Form, FormControl, FormField, FormItem, FormLabel, FormMessage } from "@/components/ui/form";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Calendar } from "@/components/ui/calendar";
import { CalendarIcon } from "lucide-react";
import { cn } from "@/libs/shadcn/utils";
import { IQuestion } from "@/interfaces/question";
import { isEmpty } from "lodash";
import { TimePicker } from "@/components/ui/time-picker";
import { toast } from "react-toastify";
import Loading from "@/components/loading/Loading";
import { useLoading } from "@/context/loading";
import FormQuestions from "./FormQuestions";
import { SchemaCreateExam, SchemaCreateExamDefaultValues } from "./schema";
import { useQuestions } from "@/context/questions";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const FormCreateExam : React.FC<TFormCreateProps> = ({ setOpen }) => {
    const [startDate, setStartDate] = useState<Date>(new Date());
    const [gradeChangedWarning, setGradeChangedWarning] = useState<boolean>(false);
    const { loading, setLoading } = useLoading()

    const t = useTranslations();
    const { locale } = useParams();
    const queryClient = useQueryClient();

    const { form, resetForm } = useQuestions()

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
    });

    const isLoadingGrades = isPendingGrades || isFetchingGrades;
    const activeGrades =
        isGradesSuccess && !isGradesError && !isFetchingGrades
            ? rawAvailableGrades
            : [];
    const hasNoAvailableGrades =
        !isLoadingGrades && !isGradesError && activeGrades.length === 0;
    const isGradeSelectionBlocked =
        isLoadingGrades || isGradesError || hasNoAvailableGrades;

    useEffect(() => {
        if (!isGradesSuccess || isFetchingGrades) return;
        const selected = form.getValues('grade');
        if (selected && !rawAvailableGrades.includes(selected)) {
            form.setValue('grade', '', { shouldValidate: true });
            setGradeChangedWarning(false);
        }
    }, [form, isFetchingGrades, isGradesSuccess, rawAvailableGrades]);

    const { errors } = form.formState

    const questions: IQuestion[] = useWatch({ control: form.control, name: 'questions' }) ?? [];
    const hasUnreadyReferenceMaterial = questions.some(
        (q) =>
            q.type === QuestionType.IndustryAreas &&
            Boolean(q.reference_material_id) &&
            Boolean(q.reference_material?.status) &&
            q.reference_material?.status !== 'ready'
    );

    const onSubmit = async (values: z.infer<typeof SchemaCreateExam>) => {
        if (isGradeSelectionBlocked || hasUnreadyReferenceMaterial) return;
        setLoading(true)
        try {
            const payload = {
                ...values,
                questions: values.questions.map(
                    ({ reference_material: _summary, ...question }) => question
                ),
            };
            await createExam(payload);
            resetForm()
            setOpen(false)
            queryClient.invalidateQueries({ queryKey: ['exams'] });
            queryClient.invalidateQueries({ queryKey: ['reference-materials'] });
            queryClient.invalidateQueries({ queryKey: ['reference-materials-picker'] });
        } catch (error) {
            if (isGradeWithoutGroupsError(error)) {
                toast.error(t('toast.errors.form.grade_without_groups'));
                form.setValue('grade', '', { shouldValidate: true });
                setGradeChangedWarning(false);
                queryClient.invalidateQueries({ queryKey: ['exam-available-grades'] });
            } else if (isReferenceMaterialError(error)) {
                toast.error(t(getReferenceMaterialErrorToastKey(error)));
                queryClient.invalidateQueries({ queryKey: ['reference-materials-picker'] });
            } else {
                toast.error(t('toast.errors.form.create_exam'));
            }
        } finally {
            setLoading(false)
        }
    }

    const handleCancel = ()=>{
        setOpen(false)
        resetForm()
    }

    const handleSelectDay = (day: Date | undefined, onChange:any) => {
        if (day) {
            setStartDate(day)
        }
        onChange(day)
    }

    const renderField = (fieldName: string) => {
        if (fieldName === 'id') {
            return (
                <FormField
                    control={form.control}
                    name={fieldName as any}
                    render={({ field }) => (
                        <FormItem className="space-y-2">
                            <FormLabel>{t(`form.exam.create.${field.name}`)}</FormLabel>
                            <FormControl>
                                <Input
                                    {...field}
                                    placeholder={t(`form.exam.create.${field.name}`)}
                                    type={"text"}
                                    disabled={true}
                                    value={field.value}
                                />
                            </FormControl>
                            {errors[field.name] && (
                                <span className="text-red-500 text-sm">{t(errors[field.name]?.message && errors[field.name]?.message?.toString())}</span>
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
                            <FormLabel>{t(`form.exam.create.${field.name}`)}</FormLabel>
                            <FormControl>
                                <Input
                                    {...field}
                                    placeholder={t(`form.exam.create.${field.name}`)}
                                    type={"text"}
                                    disabled={field.disabled}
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
                <FormQuestions />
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
                            if (prevGrade && nextGrade !== prevGrade && questions.length > 0) {
                                setGradeChangedWarning(true);
                                toast.warning(t('toast.warnings.form.exam_grade_changed'));
                            }
                            field.onChange(nextGrade);
                        };

                        return (
                            <FormItem className="space-y-2">
                                <FormLabel>{t(`form.exam.create.${field.name}`)}</FormLabel>
                                <Select
                                    onValueChange={handleGradeChange}
                                    value={field.value || ''}
                                    disabled={field.disabled || isGradeSelectionBlocked}
                                >
                                    <FormControl>
                                        <SelectTrigger>
                                            <SelectValue
                                                placeholder={
                                                    isLoadingGrades
                                                        ? t('form.exam.grades_loading')
                                                        : t('form.exam.create.grade_placeholder')
                                                }
                                            />
                                        </SelectTrigger>
                                    </FormControl>
                                    <SelectContent>
                                        {activeGrades.map((grade) => (
                                            <SelectItem key={grade} value={grade}>
                                                {grade}
                                            </SelectItem>
                                        ))}
                                    </SelectContent>
                                </Select>
                                {hasNoAvailableGrades && (
                                    <div
                                        role="status"
                                        className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
                                    >
                                        {t('form.exam.no_available_grades')}
                                    </div>
                                )}
                                {isGradesError && (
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
                            <FormLabel>{t(`form.exam.create.${field.name}`)}</FormLabel>
                            <Popover>
                                <FormControl>
                                    <PopoverTrigger asChild>
                                        <Button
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
                                        selected={field.value instanceof Date ? field.value : new Date(field.value)}
                                        onSelect={fieldName === 'start_date' ? (day) => handleSelectDay(day, field.onChange) : field.onChange}
                                        initialFocus
                                        fromDate={fieldName === 'start_date' ? new Date() : startDate} 
                                        locale={locale === 'es-ES' ? es : locale === 'en-US' ? enUS : ptBR}
                                    />
                                    <div className="p-3 border-t border-border dark:border-darkBorder">
                                        <TimePicker
                                            setDate={field.onChange}
                                            date={field.value instanceof Date ? field.value : new Date(field.value)}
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
                        {Object.keys(SchemaCreateExamDefaultValues).map((fieldName) => {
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
                                disabled={loading || isGradeSelectionBlocked || hasUnreadyReferenceMaterial}
                            >
                                { !loading ?  t('form.exam.create.confirm') : <Loading style="horizontal" text={true} size={16}/>}
                            </Button>
                            {questions && questions.find((q: IQuestion)=> !isEmpty(q.data)) && (
                                <QuestionPreview questions={questions}/>   
                            )}
                        </div>
                    </div>

                    {!loading && (
                        <Button variant="destructive" type="button" onClick={handleCancel} className="w-full">
                            {t('form.exam.create.cancel')}
                        </Button>
                    )}
                </form>
            </Form>
        </>
    )
}

export default FormCreateExam;