import React, { createContext, ReactNode, useContext, useEffect, useState } from 'react';
import { ControllerRenderProps, useController, useForm, UseFormReturn, useWatch } from 'react-hook-form';
import { useTranslations } from 'next-intl';
import { toast } from 'react-toastify';

import { IAnswer, IQuestionEditor } from '@/interfaces/question';
import { IReferenceMaterialSummary } from '@/interfaces/reference-material';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { SchemaCreateExam, SchemaCreateExamDefaultValues, SchemaEditExam, SchemaEditExamDefaultValues } from '@/forms/exam/schema';
import { useCrudStore } from '@/store/crud';
import { ICrudStore } from '@/interfaces/store';
import { TElement } from '@udecode/plate-common';
import { useLoading } from './loading';
import { QuestionTheme, QuestionType } from '@/constants/enums';
import { addDays } from 'date-fns';
import { getMultipleChoiceQuestion, getQuestions, getTextQuestion, getWordsQuestion } from '@/services/questions';
import { getReferenceMaterialErrorToastKey, isReferenceMaterialError } from '@/services/reference-materials';

type TQuestionsProvider = {
    children: ReactNode,
    type: "create" | "edit" | "delete" | "import" | "view"
}

interface IQuestionsContext {
    type: "create" | "edit" | "delete" | "import" | "view"
    form: UseFormReturn<any, any, undefined>
    selectedGrade: string
    useReference: boolean
    setUseReference: (useReference: boolean) => void
    handleChangeQuestionType: (type: string, value: any, order: number) => void
    handleChangeQuestionTheme: (theme: QuestionTheme, value: any, order: number) => void
    handleChangeQuestionReferenceMaterial: (
        materialId: string | null,
        value: any,
        order: number,
        summary?: IReferenceMaterialSummary | null
    ) => void
    syncQuestionReferenceMaterialSummary: (
        order: number,
        summary: IReferenceMaterialSummary
    ) => void
    handleWordsChange: (text: string, type: string, order: number) => void
    handlePhrasesChange: (value: { data: string; formatted_data: string }, type: string, order: number) => void
    handleMultipleChoiceChange: (value: { data: string; formatted_data: string }, order: number) => void
    handleAnswersChange: (answers :  IAnswer[], order: number) => void
    resetForm: () => void
    generateTextQuestion: (value: { subject: string, questionType: string, setInitialValue: React.Dispatch<React.SetStateAction<TElement[]>>, setKey: React.Dispatch<React.SetStateAction<number>>, initialValue: TElement[], order: number }) => void,
    generateMultipleChoiceQuestion: (value: { subject: string, order: number, setInitialValue: React.Dispatch<React.SetStateAction<TElement[]>>, setKey: React.Dispatch<React.SetStateAction<number>>, initialValue: TElement[] }) => void
    setAnswersQuantity: React.Dispatch<React.SetStateAction<number>>
    setReference: React.Dispatch<React.SetStateAction<string>>
    setBlockedQuestions: React.Dispatch<React.SetStateAction<string[]>>
    generateWordsQuestion: (question: IQuestionEditor, quantity: number) => void,
    generateQuestions: (value: { subject: string, questionType: string, setInitialValue: React.Dispatch<React.SetStateAction<TElement[]>>, setKey: React.Dispatch<React.SetStateAction<number>>, initialValue: TElement[], order: number, theme?: QuestionTheme | null, referenceMaterialId?: string | null }) => void
}

const QuestionsContext = createContext<IQuestionsContext>({} as IQuestionsContext);

const QuestionsProvider: React.FC<TQuestionsProvider> = ({ children, type }) => {
    const [ answersQuantity, setAnswersQuantity ] = useState<number>(5)
    const [ reference, setReference ] = useState<string>('')
    const [ blockedQuestions, setBlockedQuestions ] = useState<string[]>([])
    const [ useReference, setUseReference ] = useState<boolean>(true)
    const { setCRUD, exam } : ICrudStore = useCrudStore();
    const { setLoading } = useLoading()
    const t = useTranslations();

    const createForm = useForm<z.infer<typeof SchemaCreateExam>>({
        resolver: zodResolver(SchemaCreateExam),
        defaultValues: exam ? {
            ...exam,
            grade: '',
            start_date: addDays(new Date(), 1),
            end_date: addDays(new Date(), 8),
            questions: []
        } : SchemaCreateExamDefaultValues
    })

    const editForm = useForm<z.infer<typeof SchemaEditExam>>({
        resolver: zodResolver(SchemaEditExam),
        defaultValues: SchemaEditExamDefaultValues
    })

    const getFormByType = () => {
        switch (type) {
            case 'create':
                return createForm;
            case 'edit':
                return editForm;
            case 'view':
                return editForm;
            default:
                return createForm;
        }
    };
    
    const form = getFormByType();
    const { control } = form;
    const { name, questions, grade, start_date, end_date } = form.getValues()
    const selectedGrade: string = useWatch({ control: control as any, name: 'grade' }) ?? '';

    const { field } = useController<z.infer<typeof SchemaCreateExam>>({
        name: "questions",
        control: control as any
    });

    const handleChangeQuestionType = (nextType: string, value: ControllerRenderProps<any, any>, order: number) => {
        const sourceQuestions: Array<IQuestionEditor> = Array.isArray(value)
            ? value
            : ((form.getValues().questions ?? []) as Array<IQuestionEditor>);
        const newQuestions = sourceQuestions.map((q: IQuestionEditor) => {
            if (q.order !== order) return q;
            const isSpecific = nextType === QuestionType.IndustryAreas;
            return {
                ...q,
                name: nextType,
                type: nextType,
                theme: isSpecific ? q.theme ?? null : null,
                reference_material_id: isSpecific ? q.reference_material_id ?? null : null,
                reference_material: isSpecific ? q.reference_material ?? null : null,
            };
        });
        field.onChange(newQuestions);
    }

    const handleChangeQuestionTheme = (theme: QuestionTheme, value: ControllerRenderProps<any, any>, order: number) => {
        const newQuestions : Array<IQuestionEditor> = Object.assign([], value);
        const newQuestion = newQuestions.find((q: IQuestionEditor) => q.order === order);
        if (!newQuestion) return;
        newQuestion.theme = theme;
        field.onChange(newQuestions);
    }

    const handleChangeQuestionReferenceMaterial = (
        materialId: string | null,
        value: ControllerRenderProps<any, any> | Array<IQuestionEditor>,
        order: number,
        summary?: IReferenceMaterialSummary | null
    ) => {
        const sourceQuestions: Array<IQuestionEditor> = Array.isArray(value)
            ? value
            : ((form.getValues().questions ?? []) as Array<IQuestionEditor>);
        const newQuestions = sourceQuestions.map((q: IQuestionEditor) => {
            if (q.order !== order) return q;
            return {
                ...q,
                reference_material_id: materialId,
                reference_material: summary ?? null,
                theme: materialId ? null : q.theme,
            };
        });
        field.onChange(newQuestions);
    }

    const syncQuestionReferenceMaterialSummary = (
        order: number,
        summary: IReferenceMaterialSummary
    ) => {
        const currentQuestions: Array<IQuestionEditor> = (form.getValues().questions ?? []) as Array<IQuestionEditor>;
        let changed = false;
        const nextQuestions = currentQuestions.map((q: IQuestionEditor) => {
            if (q.order !== order || q.reference_material_id !== summary.id) {
                return q;
            }
            const prev = q.reference_material;
            if (
                prev &&
                prev.status === summary.status &&
                prev.title === summary.title &&
                prev.archived_at === summary.archived_at
            ) {
                return q;
            }
            changed = true;
            return {
                ...q,
                reference_material: summary,
            };
        });
        if (changed) {
            field.onChange(nextQuestions);
        }
    }

    const handleWordsChange = (text: string, type: string, order: number) => {
        const value = text.replace(/\s+/g, ' ');
        const currentQuestions: Array<IQuestionEditor> = (form.getValues().questions ?? []) as Array<IQuestionEditor>;
        const newQuestions : Array<IQuestionEditor> = Object.assign([], currentQuestions);
        const newQuestion = newQuestions.find((q: IQuestionEditor) => q.type === type && q.order === order);
        if (!newQuestion) return;
        newQuestion.data = value;
        newQuestion.formatted_data = value;
        field.onChange(newQuestions);
    }

    const handlePhrasesChange = async (value: { data: string; formatted_data: string }, type: string, order: number) => {
        const currentQuestions: Array<IQuestionEditor> = (form.getValues().questions ?? []) as Array<IQuestionEditor>;
        const newQuestions : Array<IQuestionEditor> = Object.assign([], currentQuestions);
        const newQuestion = newQuestions.find((q: IQuestionEditor) => q.type === type && q.order === order);
        if (!newQuestion) return;
        
        newQuestion.data = value.data;
        newQuestion.formatted_data = value.formatted_data;
        field.onChange(newQuestions);
    }

    const handleMultipleChoiceChange = (value: { data: string; formatted_data: string }, order: number) => {
        const currentQuestions: Array<IQuestionEditor> = (form.getValues().questions ?? []) as Array<IQuestionEditor>;
        const newQuestions : Array<IQuestionEditor> = Object.assign([], currentQuestions);
        const newQuestion = newQuestions.find((q: IQuestionEditor) => q.order === order);
        if (!newQuestion) return;

        newQuestion.data = value.data;
        newQuestion.formatted_data = value.formatted_data;
        field.onChange(newQuestions);
    }

    const handleAnswersChange = (answers :  IAnswer[], order: number) => {
        const currentQuestions: Array<IQuestionEditor> = (form.getValues().questions ?? []) as Array<IQuestionEditor>;
        const newQuestions : Array<IQuestionEditor> = Object.assign([], currentQuestions);
        const newQuestion = newQuestions.find((q: IQuestionEditor) => q.order === order);
        if (!newQuestion) return;
        
        newQuestion.answers = answers;
        field.onChange(newQuestions);
    }

    const formatGeneratedText = (text: string) => {
        const formattedText = text.split('\n\n').map((paragraph, index) => ({  
            id: index.toString(),
            type: 'p',
            align: 'left',
            children: [{ text: paragraph }],
        }));

        return formattedText
    }

    const generateWordsQuestion = async (question: IQuestionEditor, quantity: number) => {
        const currentGrade: string = form.getValues().grade ?? '';
        if (!currentGrade || !currentGrade.trim()) {
            toast.error(t('toast.errors.form.select_grade_first'));
            return;
        }

        setLoading(true)

        let includedWords: string[] = []
        const currentQuestions: Array<IQuestionEditor> = (form.getValues().questions ?? []) as Array<IQuestionEditor>;

        const words = question.data
            ? question.data.replace(/\s+/g, ' ').trim().split(" ").filter(Boolean)
            : [];

        if (currentQuestions[0]?.data?.length > 0) {
            const questionWords = currentQuestions[0].data.replace(/\s+/g, ' ').trim().split(" ").filter(Boolean)
            includedWords = [...includedWords, ...questionWords]
        }

        if (currentQuestions[1]?.data?.length > 0) {
            const questionWords = currentQuestions[1].data.replace(/\s+/g, ' ').trim().split(" ").filter(Boolean)
            includedWords = [...includedWords, ...questionWords]
        }
        
        if (words.length > 0) {
            includedWords = [...includedWords, ...words]
        }

        try {
            const res = await getWordsQuestion(quantity, includedWords, question.type as QuestionType, currentGrade)
            const resWords = res.words.join(" ")

            handleWordsChange(`${question.data}${question.data.length > 0 ? ' ' : ''}${resWords}`, question.type, question.order as number)
        } catch (error) {
            console.error(error)
            toast.error(t('toast.errors.form.generate_question'))
        } finally {
            setLoading(false)
        }
    }

    const generateTextQuestion = async ({ subject, questionType, setInitialValue, setKey, initialValue, order }: { subject: string, questionType: string, setInitialValue: React.Dispatch<React.SetStateAction<TElement[]>>, setKey: React.Dispatch<React.SetStateAction<number>>, initialValue: TElement[], order: number }) => {
        const currentGrade: string = form.getValues().grade ?? '';
        if (!currentGrade || !currentGrade.trim()) {
            toast.error(t('toast.errors.form.select_grade_first'));
            return;
        }

        setLoading(true)

        try {
            const res = await getTextQuestion(subject, currentGrade)
            const decoder = new TextDecoder("utf-8");
            const fixedText = decoder.decode(new TextEncoder().encode(res));

            const formattedText = formatGeneratedText(fixedText)

            setInitialValue(formattedText)
            setKey(prev => prev + 1)

            const v = JSON.stringify(formattedText)
            const i = JSON.stringify(initialValue)

            if (v !== i) {
                const data = formattedText.map((children: TElement) => children.children[0].text).join(' ').replace(/\s+/g, ' ')
                const formatted_data = JSON.stringify(formattedText)
                handlePhrasesChange({data, formatted_data}, questionType, order)
            }
        } catch (error) {
            console.error(error)
            toast.error(t('toast.errors.form.generate_question'))
        } finally {
            setLoading(false)
        }
    }

    const generateQuestions = async ({ subject, questionType, setInitialValue, setKey, initialValue, order, theme = null, referenceMaterialId = null }: { subject: string, questionType: string, setInitialValue: React.Dispatch<React.SetStateAction<TElement[]>>, setKey: React.Dispatch<React.SetStateAction<number>>, initialValue: TElement[], order: number, theme?: QuestionTheme | null, referenceMaterialId?: string | null }) => {
        const currentGrade: string = form.getValues().grade ?? '';
        if (!currentGrade || !currentGrade.trim()) {
            toast.error(t('toast.errors.form.select_grade_first'));
            return;
        }

        setLoading(true)

        try {
            const isSpecificKnowledge = questionType === QuestionType.IndustryAreas;
            const ref = isSpecificKnowledge ? '' : (useReference ? reference : '');

            const res = await getQuestions(
                questionType,
                subject,
                ref,
                blockedQuestions,
                isSpecificKnowledge && referenceMaterialId ? null : theme,
                currentGrade,
                isSpecificKnowledge ? referenceMaterialId : null
            )
            const decoder = new TextDecoder("utf-8");
            const fixedText = decoder.decode(new TextEncoder().encode(res.question));

            const formattedText = formatGeneratedText(fixedText)

            setInitialValue(formattedText)
            setKey(prev => prev + 1)

            const v = JSON.stringify(formattedText)
            const i = JSON.stringify(initialValue)

            if (v !== i) {
                const data = formattedText.map((children: TElement) => children.children[0].text).join(' ').replace(/\s+/g, ' ')
                const formatted_data = JSON.stringify(formattedText)
                handlePhrasesChange({data, formatted_data}, questionType, order)
            }
        } catch (error) {
            console.error(error)
            if (isReferenceMaterialError(error)) {
                toast.error(t(getReferenceMaterialErrorToastKey(error)))
            } else {
                toast.error(t('toast.errors.form.generate_question'))
            }
        } finally {
            setLoading(false)
        }
    }

    const generateMultipleChoiceQuestion = async ({ subject, order, setInitialValue, setKey, initialValue }: { subject: string, order: number, setInitialValue: React.Dispatch<React.SetStateAction<TElement[]>>, setKey: React.Dispatch<React.SetStateAction<number>>, initialValue: TElement[] }) => {
        const currentGrade: string = form.getValues().grade ?? '';
        if (!currentGrade || !currentGrade.trim()) {
            toast.error(t('toast.errors.form.select_grade_first'));
            return;
        }

        setLoading(true)

        try {
            const ref = useReference ? reference : ''

            const res = await getMultipleChoiceQuestion(answersQuantity, subject, ref, blockedQuestions, currentGrade)

            const decoder = new TextDecoder("utf-8");
            const fixedText = decoder.decode(new TextEncoder().encode(res.question));

            const formattedText = formatGeneratedText(fixedText)

            setInitialValue(formattedText)
            setKey(prev => prev + 1)

            const v = JSON.stringify(formattedText)
            const i = JSON.stringify(initialValue)

            if (v !== i) {
                const data = formattedText.map((children: TElement) => children.children[0].text).join(' ').replace(/\s+/g, ' ')
                const formatted_data = JSON.stringify(formattedText)
                handleMultipleChoiceChange({data, formatted_data}, order)
                handleAnswersChange(res.answers, order)
            }

        } catch (error) {
            console.error(error)
            toast.error(t('toast.errors.form.generate_question'))
        } finally {
            setLoading(false)
        }
    }

    useEffect(()=>{
        if (getFormByType() === createForm) {
            if (questions && questions.length > 0 && questions[0].data) {
                setCRUD('exam', {name, questions, grade, start_date, end_date})
            }
        }
    // eslint-disable-next-line react-hooks/exhaustive-deps
    },[name, questions, grade, start_date, end_date, setCRUD])

    const resetForm = () => {
        const freshDefaults = {
            ...SchemaCreateExamDefaultValues,
            grade: '',
            questions: [],
            start_date: addDays(new Date(), 1),
            end_date: addDays(new Date(), 8),
        };
        createForm.reset(freshDefaults);
        setCRUD('exam', freshDefaults);
    }

    return (
        <QuestionsContext.Provider value={{ 
            type,
            form,
            selectedGrade,
            useReference, 
            setUseReference, 
            handleChangeQuestionType, 
            handleWordsChange, 
            handlePhrasesChange, 
            handleMultipleChoiceChange, 
            handleAnswersChange, 
            resetForm, 
            generateTextQuestion, 
            generateMultipleChoiceQuestion, 
            setAnswersQuantity,
            setReference,
            setBlockedQuestions,
            generateWordsQuestion,
            generateQuestions,
            handleChangeQuestionTheme,
            handleChangeQuestionReferenceMaterial,
            syncQuestionReferenceMaterialSummary
        }}>
            {children}
        </QuestionsContext.Provider>
    );
};

const useQuestions = () => {
    const context = useContext(QuestionsContext);
    if (!context) {
        throw new Error('useQuestions must be used within a QuestionsProvider');
    }
    return context;
};

export { QuestionsProvider, useQuestions };
