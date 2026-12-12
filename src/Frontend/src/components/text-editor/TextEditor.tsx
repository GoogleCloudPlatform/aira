'use client';

import { withProps } from '@udecode/cn';
import { createPluginFactory, createPlugins, Plate, PlateElement, PlateLeaf, TElement } from '@udecode/plate-common';
import { createParagraphPlugin, ELEMENT_PARAGRAPH } from '@udecode/plate-paragraph';
import { createHeadingPlugin, ELEMENT_H1, ELEMENT_H2, ELEMENT_H3, ELEMENT_H4, ELEMENT_H5, ELEMENT_H6 } from '@udecode/plate-heading';
import { createBlockquotePlugin, ELEMENT_BLOCKQUOTE } from '@udecode/plate-block-quote';
import { createListPlugin, ELEMENT_UL, ELEMENT_OL, ELEMENT_LI } from '@udecode/plate-list';
import { createBoldPlugin, MARK_BOLD, createItalicPlugin, MARK_ITALIC, createUnderlinePlugin, MARK_UNDERLINE } from '@udecode/plate-basic-marks';
import { createKbdPlugin, MARK_KBD } from '@udecode/plate-kbd';
import { createAlignPlugin } from '@udecode/plate-alignment';
import { createIndentPlugin } from '@udecode/plate-indent';
import { createAutoformatPlugin } from '@udecode/plate-autoformat';
import { createNodeIdPlugin } from '@udecode/plate-node-id';

import { BlockquoteElement } from '@/components/plate-ui/blockquote-element';
import { HeadingElement } from '@/components/plate-ui/heading-element';
import { ListElement } from '@/components/plate-ui/list-element';
import { ParagraphElement } from '@/components/plate-ui/paragraph-element';
import { KbdLeaf } from '@/components/plate-ui/kbd-leaf';
import { Editor } from '@/components/plate-ui/editor';
import { FixedToolbar } from '@/components/plate-ui/fixed-toolbar';
import { FixedToolbarButtons } from '@/components/plate-ui/fixed-toolbar-buttons';
import { withPlaceholders } from '@/components/plate-ui/placeholder';
import { TooltipProvider } from '@/components/plate-ui/tooltip';
import { useTranslations } from 'next-intl';
import { useLoading } from '@/context/loading';
import { useState } from 'react';
import { Input } from '../ui/input';
import { Button } from '../ui/button';
import { LoaderCircle, Sparkles } from 'lucide-react';
import { useQuestions } from '@/context/questions';
import { QuestionTheme, QuestionType } from '@/constants/enums';
interface TextEditorProps {
    data: string
    questionType: string
    order: number
    preview?: boolean,
    theme?: QuestionTheme | null
    referenceMaterialId?: string | null
    isReferenceMaterialReady?: boolean
}

const TextEditor: React.FC<TextEditorProps> = ({
    data,
    questionType,
    order,
    preview = false,
    theme,
    referenceMaterialId = null,
    isReferenceMaterialReady = false,
}) => {
    const t = useTranslations('text-editor')

    const [ key, setKey ] = useState(0)
    const [ subject, setSubject ] = useState<string>('')
    const [initialValue, setInitialValue] = useState<TElement[]>([
        {
            id: '1',
            type: 'p',
            align: 'left',
            children: [{ text: t('editor.write')}],
        },
    ]);
    
    const { loading } = useLoading()

    const { handlePhrasesChange, handleMultipleChoiceChange, generateTextQuestion, generateMultipleChoiceQuestion, generateQuestions, useReference, selectedGrade } = useQuestions()
    const hasGrade = Boolean(selectedGrade && selectedGrade.trim().length > 0)
    
    const saveTextPlugin = createPluginFactory({
        key: '',
        handlers: {
            onChange: (editor) => (value) => {
                const v = JSON.stringify(value)
                const i = JSON.stringify(initialValue)

                if (v !== i) {
                    const data = value.map((children: TElement) => children.children[0].text).join(' ').replace(/\s+/g, ' ')
                    const formatted_data = JSON.stringify(value)

                    if (questionType === 'multiple_choice') {
                        handleMultipleChoiceChange({data, formatted_data}, order)
                    } else {
                        handlePhrasesChange({data, formatted_data}, questionType, order)
                    }
                }
            },
        },
    });

    const plugins:any = createPlugins(
        [
            saveTextPlugin(),
            createParagraphPlugin(),
            createHeadingPlugin(),
            createBlockquotePlugin(),
            createListPlugin(),
            createBoldPlugin(),
            createItalicPlugin(),
            createUnderlinePlugin(),
            createKbdPlugin(),
            createAlignPlugin({
                inject: {
                    props: {
                        validTypes: [
                            ELEMENT_PARAGRAPH,
                            ELEMENT_H1,
                            ELEMENT_H2,
                            ELEMENT_H3,
                            ELEMENT_H4,
                            ELEMENT_H5,
                            ELEMENT_H6,
                        ],
                    },
                },
            }),
            createIndentPlugin({
                inject: {
                    props: {
                        validTypes: [
                            ELEMENT_PARAGRAPH,
                            ELEMENT_H1,
                            ELEMENT_H2,
                            ELEMENT_H3,
                            ELEMENT_H4,
                            ELEMENT_H5,
                            ELEMENT_H6, ELEMENT_BLOCKQUOTE
                        ],
                    },
                },
            }),
            createAutoformatPlugin({
                options: {
                    rules: [
                        // Usage: https://platejs.org/docs/autoformat
                    ],
                    enableUndoOnDelete: true,
                },
            }),
            createNodeIdPlugin(),
        ],
        {
            components: withPlaceholders({
                [ELEMENT_BLOCKQUOTE]: BlockquoteElement,
                [ELEMENT_H1]: withProps(HeadingElement, { variant: 'h1' }),
                [ELEMENT_H2]: withProps(HeadingElement, { variant: 'h2' }),
                [ELEMENT_H3]: withProps(HeadingElement, { variant: 'h3' }),
                [ELEMENT_H4]: withProps(HeadingElement, { variant: 'h4' }),
                [ELEMENT_H5]: withProps(HeadingElement, { variant: 'h5' }),
                [ELEMENT_H6]: withProps(HeadingElement, { variant: 'h6' }),
                [ELEMENT_UL]: withProps(ListElement, { variant: 'ul' }),
                [ELEMENT_OL]: withProps(ListElement, { variant: 'ol' }),
                [ELEMENT_LI]: withProps(PlateElement, { as: 'li' }),
                [ELEMENT_PARAGRAPH]: ParagraphElement,
                [MARK_BOLD]: withProps(PlateLeaf, { as: 'strong' }),
                [MARK_ITALIC]: withProps(PlateLeaf, { as: 'em' }),
                [MARK_KBD]: KbdLeaf,
                [MARK_UNDERLINE]: withProps(PlateLeaf, { as: 'u' }),
            }),
        }
    );

    const handleGenerateQuestion = ()=>{
        switch (questionType) {
            case QuestionType.MultipleChoice:
                return generateMultipleChoiceQuestion({ subject, order, setInitialValue, setKey, initialValue })
            case QuestionType.Phrases:
                return generateTextQuestion({ subject, questionType, setInitialValue, setKey, initialValue, order })
            case QuestionType.IndustryAreas:
                return generateQuestions({
                    subject,
                    questionType,
                    setInitialValue,
                    setKey,
                    initialValue,
                    order,
                    theme: theme ?? null,
                    referenceMaterialId: referenceMaterialId ?? null,
                })
            default:
                return generateQuestions({ subject, questionType, setInitialValue, setKey, initialValue, order })
        }
    }

    const isSpecificKnowledge = questionType === QuestionType.IndustryAreas;

    const handleDisableButton = ()=>{
        if (preview || !hasGrade) {
            return true
        }

        if (questionType === QuestionType.Phrases) {
            return loading
        }

        if (isSpecificKnowledge) {
            return loading || !isReferenceMaterialReady
        }

        if (questionType === 'multiple_choice') {
            return loading || (subject === '' && !useReference)
        }

        return loading || subject === ''
    }

    const disableButton = handleDisableButton()
    const disabledHint = !hasGrade
        ? t('button.select_grade_first')
        : isSpecificKnowledge && !isReferenceMaterialReady
            ? t('button.select_reference_material_first')
            : undefined;

    return (
        <>  
            {questionType && (
                <div className='w-full flex flex-col gap-1'>
                    <div className='w-full flex flex-col lg:flex-row justify-end gap-2'>
                        <Input 
                            type='text' 
                            disabled={preview || !hasGrade || (isSpecificKnowledge && !isReferenceMaterialReady)} 
                            placeholder={
                                isSpecificKnowledge
                                    ? t('input.specific_knowledge_optional_focus')
                                    : t('input.reference', { question_type: t(`input.${questionType}`) })
                            } 
                            value={subject} 
                            onChange={(e)=> setSubject(e.target.value)} className='w-full input-no-spinner'
                        />
                        <Button type="button" disabled={disableButton} title={disabledHint} onClick={handleGenerateQuestion} className='flex items-center gap-2 w-full lg:max-w-[200px]'> 
                            {loading ? (
                                <>
                                    <LoaderCircle className={`animate-spin text-white`} size={20}/>
                                    {t('button.loading')}
                                </>
                            ) : (
                                <>
                                    <Sparkles size={16} /> 
                                    {t('button.generate_text')}
                                </>
                            )}
                        </Button>
                    </div>
                    {!hasGrade && !preview && (
                        <p className="text-xs text-amber-700 dark:text-amber-300 text-right">
                            {t('button.select_grade_first')}
                        </p>
                    )}
                    {hasGrade && isSpecificKnowledge && !isReferenceMaterialReady && !preview && (
                        <p className="text-xs text-amber-700 dark:text-amber-300 text-right">
                            {t('button.select_reference_material_first')}
                        </p>
                    )}
                </div>
            )}

            <TooltipProvider>
                <Plate 
                    key={key}
                    plugins={plugins} 
                    initialValue={
                        data.length > 0 
                            ? (data.charAt(0) === '[' && data.charAt(1) === '{' 
                                ? JSON.parse(data) 
                                : [{
                                    id: '1',
                                    type: 'p',
                                    children: [{ text: data }],
                                }])
                            : initialValue
                    }
                >   
                    {!preview && (
                        <FixedToolbar>
                            <FixedToolbarButtons />
                        </FixedToolbar>
                    )}
            
                    <Editor disabled={loading || preview} />
                </Plate>
            </TooltipProvider>
        </>
    );
}

export default TextEditor