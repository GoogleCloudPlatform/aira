"""Built-in multi-idiom pedagogical rubric catalog and domain types."""

from __future__ import annotations

import dataclasses
import datetime
import enum

from api.models.groups import Grades


class SupportedLanguage(enum.StrEnum):
    """Supported global platform idioms for exam authoring, STT, and evaluation."""

    PT_BR = "pt-BR"
    EN_US = "en-US"
    ES_ES = "es-ES"


LANGUAGE_DISPLAY_NAMES: dict[SupportedLanguage, str] = {
    SupportedLanguage.PT_BR: "português brasileiro (pt-BR)",
    SupportedLanguage.EN_US: "American English (en-US)",
    SupportedLanguage.ES_ES: "español (es-ES)",
}


@dataclasses.dataclass(frozen=True)
class PedagogicalRubricData:
    """Resolved pedagogical calibration rubric for a (grade, language) pair."""

    grade: Grades
    language: SupportedLanguage
    curriculum_reference: str
    age_range: str
    reading_stage: str
    words_guidelines: str
    complex_words_guidelines: str
    text_guidelines: str
    target_text_word_count_min: int
    target_text_word_count_max: int
    question_guidelines: str
    evaluation_and_feedback_guidelines: str
    is_customized: bool = False
    updated_at: datetime.datetime | None = None


def _r(
    grade: Grades,
    language: SupportedLanguage,
    *,
    curriculum_reference: str,
    age_range: str,
    reading_stage: str,
    words_guidelines: str,
    complex_words_guidelines: str,
    text_guidelines: str,
    word_min: int,
    word_max: int,
    question_guidelines: str,
    evaluation_and_feedback_guidelines: str,
) -> tuple[tuple[Grades, SupportedLanguage], PedagogicalRubricData]:
    return (
        (grade, language),
        PedagogicalRubricData(
            grade=grade,
            language=language,
            curriculum_reference=curriculum_reference,
            age_range=age_range,
            reading_stage=reading_stage,
            words_guidelines=words_guidelines,
            complex_words_guidelines=complex_words_guidelines,
            text_guidelines=text_guidelines,
            target_text_word_count_min=word_min,
            target_text_word_count_max=word_max,
            question_guidelines=question_guidelines,
            evaluation_and_feedback_guidelines=evaluation_and_feedback_guidelines,
            is_customized=False,
            updated_at=None,
        ),
    )


_PT_BR_DEFAULTS = dict(
    [
        _r(
            Grades.FIRST_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EF01LP01–EF01LP13 (Alfabetização Inicial)",
            age_range="6–7 anos",
            reading_stage="Decodificação inicial e consciência fonêmica",
            words_guidelines=(
                "Priorize palavras dissílabas e trissílabas curtas de alta "
                "familiaridade cotidiana com estrutura silábica canônica CV "
                "(ex.: bola, casa, pato, janela) e correspondência grafema-fonema "
                "direta e regular. Evite encontros consonantais complexos, "
                "dígrafos raros ou vocabulário abstrato."
            ),
            complex_words_guidelines=(
                "Use palavras trissílabas familiares introduzindo gradualmente "
                "sílabas CVC, VC e dígrafos frequentes (ch, lh, nh, rr, ss) "
                "sem termos técnicos ou raros."
            ),
            text_guidelines=(
                "Narrativa infantil muito curta, concreta e afetuosa sobre "
                "cotidiano, família, animais ou escola. Frases curtas em ordem "
                "direta (sujeito-verbo-objeto), vocabulário familiar e desfecho claro."
            ),
            word_min=40,
            word_max=70,
            question_guidelines=(
                "Perguntas exclusivamente de compreensão literal e direta sobre "
                "fatos explícitos (quem, o quê, onde). Alternativas curtas e "
                "distintas entre si, sem pegadinhas ou dupla negação. Situações "
                "lógicas muito concretas do dia a dia infantil."
            ),
            evaluation_and_feedback_guidelines=(
                "Adote postura acolhedora e encorajadora para crianças de 6–7 anos. "
                "Aceite respostas orais simples e diretas que demonstrem "
                "compreensão essencial, tolerando limitações de vocabulário "
                "e pequenos desvios de transcrição. Use linguagem lúdica e positiva."
            ),
        ),
        _r(
            Grades.SECOND_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference=(
                "BNCC EF02LP01–EF02LP15 (Consolidação da Alfabetização)"
            ),
            age_range="7–8 anos",
            reading_stage="Consolidação da decodificação e fluência emergente",
            words_guidelines=(
                "Inclua dissílabas e trissílabas familiares combinando sílabas "
                "canônicas (CV) com sílabas CVC, VC e ditongos frequentes "
                "(ex.: porta, caderno, peixe, jardim), mantendo alta familiaridade."
            ),
            complex_words_guidelines=(
                "Use trissílabas e polissílabas acessíveis com encontros "
                "consonantais (CCV como prato, livro), dígrafos (nh, lh, ch, qu) "
                "e nasalização (ão, am/em)."
            ),
            text_guidelines=(
                "Narrativa curta envolvente com começo, meio e fim bem marcados. "
                "Vocabulário acessível, períodos simples e compostos por "
                "coordenação leve, explorando regularidades ortográficas."
            ),
            word_min=70,
            word_max=110,
            question_guidelines=(
                "Priorize localização de informações explícitas e inferências "
                "simples de causa e consequência imediata. Alternativas claras e "
                "concisas; situações lógicas cotidianas de 1 a 2 passos."
            ),
            evaluation_and_feedback_guidelines=(
                "Mantenha tom gentil e motivador adequado a crianças de 7–8 anos. "
                "Valorize a clareza da ideia central mesmo com formulação oral "
                "breve e ofereça dicas simples quando houver erro."
            ),
        ),
        _r(
            Grades.THIRD_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EF03LP01–EF03LP16 (Fluência Leitora)",
            age_range="8–9 anos",
            reading_stage="Automatização da leitura e compreensão inferencial inicial",
            words_guidelines=(
                "Combine dissílabas, trissílabas e polissílabas de uso escolar "
                "e cotidiano com estruturas CV, CVC, VC, CCV e regularidades "
                "contextuais (r/rr, s/ss, g/gu, c/qu)."
            ),
            complex_words_guidelines=(
                "Trissílabas e polissílabas com encontros consonantais, "
                "dígrafos, acentuação variada e irregularidades ortográficas "
                "moderadas (x/ch, s/z, g/j)."
            ),
            text_guidelines=(
                "Texto narrativo ou informativo infantil bem estruturado em "
                "parágrafos curtos, combinando frases coordenadas e subordinadas "
                "simples, diálogos breves e vocabulário rico mas compreensível."
            ),
            word_min=100,
            word_max=140,
            question_guidelines=(
                "Equilibre compreensão explícita e inferências locais (motivações "
                "de personagens, sentido de palavras pelo contexto). Distratores "
                "plausíveis porém claros; raciocínio lógico de 2 passos."
            ),
            evaluation_and_feedback_guidelines=(
                "Avalie se o aluno compreendeu o sentido principal e justificou "
                "minimamente sua ideia. Use linguagem clara, respeitosa e "
                "incentivadora adequada a 8–9 anos."
            ),
        ),
        _r(
            Grades.FOURTH_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EF04LP01–EF04LP18 (Leitura Independente)",
            age_range="9–10 anos",
            reading_stage="Leitura fluente e interpretação de ideias principais",
            words_guidelines=(
                "Vocabulário escolar intermediário com variadas extensões e "
                "estruturas silábicas (CV, CVC, CCV, CVCC), incluindo termos "
                "de ciências, história e cotidiano pré-adolescente."
            ),
            complex_words_guidelines=(
                "Polissílabas (3 a 5 sílabas) com irregularidades ortográficas, "
                "encontros vocálicos (hiatos e tritongos), prefixos/sufixos "
                "comuns e acentuação paroxítona/proparoxítona."
            ),
            text_guidelines=(
                "Narrativa, crônica leve ou texto expositivo com 3 a 4 parágrafos, "
                "conectivos de tempo e causa, vocabulário variado e ideias "
                "conectadas que permitam inferência."
            ),
            word_min=130,
            word_max=180,
            question_guidelines=(
                "Combine identificação de ideia principal, relação de causa e "
                "efeito e inferência contextual. Distratores plausíveis; "
                "explicações curtas que peçam justificativa objetiva."
            ),
            evaluation_and_feedback_guidelines=(
                "Exija coerência com o texto ou situação-problema e clareza na "
                "explicação oral. Forneça feedback objetivo, construtivo e "
                "motivador para estudantes de 9–10 anos."
            ),
        ),
        _r(
            Grades.FIFTH_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference=(
                "BNCC EF05LP01–EF05LP20 (Fechamento dos Anos Iniciais)"
            ),
            age_range="10–11 anos",
            reading_stage="Fluência consolidada e inferência global",
            words_guidelines=(
                "Palavras de múltiplas sílabas e vocabulário acadêmico inicial "
                "(meio ambiente, cidadania, cultura, tecnologia) com ampla "
                "variedade ortográfica e morfológica."
            ),
            complex_words_guidelines=(
                "Polissílabas desafiadoras com proparoxítonas, dígrafos "
                "consonantais e vocálicos, sufixos derivacionais e grafemas "
                "irregulares (sc, xc, ss, ç, x)."
            ),
            text_guidelines=(
                "Crônica, conto breve ou texto informativo estruturado com "
                "introdução, desenvolvimento articulado por conectivos lógicos "
                "(porém, portanto, enquanto) e conclusão reflexiva."
            ),
            word_min=160,
            word_max=220,
            question_guidelines=(
                "Priorize inferência global, distinção entre fato e opinião, "
                "efeitos de sentido e resolução de problemas lógicos com "
                "múltiplas condições. Distratores semanticamente plausíveis."
            ),
            evaluation_and_feedback_guidelines=(
                "Avalie precisão conceitual e articulação de causa/consequência "
                "na resposta oral. Ofereça feedback claro, respeitoso e focado "
                "em evolução estratégica."
            ),
        ),
        _r(
            Grades.SIXTH_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EF67LP01–EF67LP15 (Anos Finais — 6º Ano)",
            age_range="11–12 anos",
            reading_stage="Leitura analítica introdutória e vocabulário disciplinar",
            words_guidelines=(
                "Vocabulário diversificado de uso escolar e geral, incluindo "
                "termos abstratos acessíveis e palavras derivadas com estruturas "
                "silábicas variadas."
            ),
            complex_words_guidelines=(
                "Polissílabas menos frequentes, proparoxítonas, encontros "
                "consonantais complexos e vocabulário científico/cultural "
                "adequado ao 6º ano."
            ),
            text_guidelines=(
                "Texto narrativo, notícia ou artigo de divulgação científica "
                "juvenil com múltiplos parágrafos, subordinação moderada e "
                "progressão temática coesa."
            ),
            word_min=200,
            word_max=270,
            question_guidelines=(
                "Questões de inferência implícita, identificação de tese ou "
                "intenção comunicativa, análise de relações lógico-discursivas "
                "e situações-problema que exijam argumentação breve."
            ),
            evaluation_and_feedback_guidelines=(
                "Avalie precisão da interpretação e sustentação lógica da "
                "resposta. Mantenha tom maduro, encorajador e construtivo "
                "para pré-adolescentes."
            ),
        ),
        _r(
            Grades.SEVENTH_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EF67LP16–EF67LP32 (Anos Finais — 7º Ano)",
            age_range="12–13 anos",
            reading_stage="Leitura crítica emergente e articulação textual",
            words_guidelines=(
                "Vocabulário amplo abrangendo linguagem figurada, termos "
                "científicos e sociais intermediários e famílias morfológicas."
            ),
            complex_words_guidelines=(
                "Polissílabas de baixa frequência cotidiana, empréstimos "
                "aportuguesados, encontros consonantais complexos e "
                "irregularidades ortográficas avançadas."
            ),
            text_guidelines=(
                "Crônica reflexiva, reportagem ou texto expositivo-argumentativo "
                "juvenil com coesão referencial, metáforas moderadas e vocabulário "
                "preciso."
            ),
            word_min=200,
            word_max=270,
            question_guidelines=(
                "Exija leitura nas entrelinhas, análise de causa-consequência "
                "complexa, interpretação de recursos expressivos e dedução "
                "lógica estruturada."
            ),
            evaluation_and_feedback_guidelines=(
                "Avalie clareza argumentativa, pertinência ao enunciado e uso "
                "de evidências do texto. Ofereça devolutiva direta e motivadora."
            ),
        ),
        _r(
            Grades.EIGHTH_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EF89LP01–EF89LP16 (Anos Finais — 8º Ano)",
            age_range="13–14 anos",
            reading_stage="Leitura crítica, argumentação e síntese",
            words_guidelines=(
                "Vocabulário acadêmico e jornalístico intermediário-avançado, "
                "conceitos abstratos e termos interdisciplinares."
            ),
            complex_words_guidelines=(
                "Polissílabas extensas, termos técnicos/científicos de alta "
                "complexidade fonológica e ortográfica (xc, sc, ps, gn, hiatos "
                "e proparoxítonas menos usuais)."
            ),
            text_guidelines=(
                "Artigo de opinião, reportagem analítica ou conto contemporâneo "
                "com períodos compostos subordinados, contraponto de ideias e "
                "linguagem formal fluida."
            ),
            word_min=240,
            word_max=320,
            question_guidelines=(
                "Avalie análise crítica de argumentos, inferência de pressupostos, "
                "ironia ou posicionamento do autor, e resolução lógica de "
                "cenários com múltiplas variáveis."
            ),
            evaluation_and_feedback_guidelines=(
                "Aplique rigor moderado-alto quanto à consistência lógica e "
                "fidelidade ao conteúdo. Use linguagem respeitosa e direta "
                "adequada a adolescentes."
            ),
        ),
        _r(
            Grades.NINETH_FUND,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EF89LP17–EF89LP37 (Fechamento do Fundamental)",
            age_range="14–15 anos",
            reading_stage="Leitura crítica consolidada e análise discursiva",
            words_guidelines=(
                "Vocabulário formal, conceitual e interdisciplinar compatível "
                "com transição ao Ensino Médio."
            ),
            complex_words_guidelines=(
                "Polissílabas complexas de registro culto e científico, com "
                "morfologia composta e desafios ortográficos/prosódicos reais."
            ),
            text_guidelines=(
                "Texto dissertativo-expositivo, ensaio breve ou narrativa "
                "densa com vocabulário preciso, conectivos argumentativos e "
                "nuances interpretativas."
            ),
            word_min=240,
            word_max=320,
            question_guidelines=(
                "Questões analíticas exigindo síntese, avaliação de argumentos, "
                "inferência abstrata, distratores sutis e raciocínio dedutivo "
                "multietapas."
            ),
            evaluation_and_feedback_guidelines=(
                "Exija justificativa coerente e precisão conceitual na resposta "
                "oral, mantendo feedback construtivo, claro e sem tom infantilizado."
            ),
        ),
        _r(
            Grades.FIRST_HS,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EM13LP01–EM13LP15 (Ensino Médio — 1ª Série)",
            age_range="15–16 anos",
            reading_stage="Leitura acadêmica e análise crítico-discursiva",
            words_guidelines=(
                "Vocabulário culto, científico e sociocultural diversificado, "
                "evitando palavras excessivamente triviais."
            ),
            complex_words_guidelines=(
                "Polissílabas avançadas, terminologia acadêmica e tecnológica, "
                "palavras com encontros consonantais raros e acentuação exigente."
            ),
            text_guidelines=(
                "Texto dissertativo, divulgação científica ou crônica literária "
                "de registro formal com estrutura argumentativa clara, vocabulário "
                "sofisticado e riqueza sintática."
            ),
            word_min=280,
            word_max=360,
            question_guidelines=(
                "Questões de interpretação crítica, análise de estratégia "
                "argumentativa, inferências implícitas complexas e situações-problema "
                "que exijam síntese fundamentada."
            ),
            evaluation_and_feedback_guidelines=(
                "Avalie rigorosamente precisão conceitual, nexo causal e "
                "aderência ao texto/tema. Forneça devolutiva objetiva, "
                "respeitosa e orientada ao aprimoramento acadêmico."
            ),
        ),
        _r(
            Grades.SECOND_HS,
            SupportedLanguage.PT_BR,
            curriculum_reference="BNCC EM13LP16–EM13LP35 (Ensino Médio — 2ª Série)",
            age_range="16–17 anos",
            reading_stage="Leitura crítico-reflexiva avançada",
            words_guidelines=(
                "Léxico formal e interdisciplinar (ciências, humanidades, "
                "economia, tecnologia) com alta precisão semântica."
            ),
            complex_words_guidelines=(
                "Polissílabas eruditas e técnico-científicas com estrutura "
                "morfológica densa e baixa previsibilidade ortográfica."
            ),
            text_guidelines=(
                "Ensaio, artigo analítico ou narrativa literária densa com "
                "múltiplas camadas de sentido, coesão sofisticada e vocabulário "
                "acadêmico."
            ),
            word_min=300,
            word_max=380,
            question_guidelines=(
                "Priorize pensamento crítico, avaliação de hipóteses, detecção "
                "de pressupostos e falácias, distratores de alta plausibilidade "
                "e explicações concisas bem fundamentadas."
            ),
            evaluation_and_feedback_guidelines=(
                "Exija resposta conceitualmente exata, coesa e fundamentada. "
                "Use linguagem madura, analítica e encorajadora."
            ),
        ),
        _r(
            Grades.THIRD_HS,
            SupportedLanguage.PT_BR,
            curriculum_reference=(
                "BNCC EM13LP36–EM13LP54 (Ensino Médio — 3ª Série / Pré-Universitário)"
            ),
            age_range="17–18 anos",
            reading_stage=(
                "Proficiência leitora plena e análise crítica pré-universitária"
            ),
            words_guidelines=(
                "Vocabulário culto, acadêmico e abstrato de nível pré-universitário, "
                "com diversidade semântica e fonológica elevada."
            ),
            complex_words_guidelines=(
                "Polissílabas complexas e terminologia erudita/científica "
                "exigindo plena fluência decodificadora e prosódia precisa."
            ),
            text_guidelines=(
                "Texto analítico, ensaístico ou literário de alta densidade "
                "informativa e estilística, com períodos complexos, argumentação "
                "nuanciada e vocabulário rigoroso."
            ),
            word_min=320,
            word_max=400,
            question_guidelines=(
                "Questões de alto nível cognitivo (análise, avaliação, síntese, "
                "intertextualidade implícita e dedução lógica rigorosa) com "
                "distratores sofisticados e sem pistas óbvias."
            ),
            evaluation_and_feedback_guidelines=(
                "Aplique critério rigoroso de exatidão, profundidade analítica "
                "e clareza argumentativa, tolerando apenas ruídos evidentes de "
                "Speech-to-Text. Adote tom adulto, direto e construtivo."
            ),
        ),
    ]
)


_EN_US_DEFAULTS = dict(
    [
        _r(
            Grades.FIRST_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference="CCSS RF.1.1–RF.1.4 & RL.1.1 (Grade 1 Early Literacy)",
            age_range="6–7 years",
            reading_stage="Early decoding and phonemic awareness",
            words_guidelines=(
                "Prioritize high-frequency CVC words (cat, dog, sun, map), "
                "simple sight words, and short decodable 1–2 syllable words "
                "with regular short-vowel phonics patterns. Avoid silent letters "
                "or abstract academic vocabulary."
            ),
            complex_words_guidelines=(
                "Use familiar 2-syllable decodable words with common consonant "
                "digraphs (sh, ch, th) and simple blends (st, pl, tr) or CVCe "
                "long-vowel patterns."
            ),
            text_guidelines=(
                "Very short, concrete narrative about everyday life, family, "
                "pets, or school. Short declarative sentences, decodable "
                "high-frequency vocabulary, and a clear ending."
            ),
            word_min=40,
            word_max=70,
            question_guidelines=(
                "Strictly literal comprehension questions about explicit facts "
                "(who, what, where). Short, distinct answer choices with no "
                "tricks or double negatives; concrete 1-step logic scenarios."
            ),
            evaluation_and_feedback_guidelines=(
                "Use a warm, encouraging tone for 6–7 year olds. Accept brief "
                "spoken answers that capture the core fact, tolerating simple "
                "phrasing and minor speech-to-text noise."
            ),
        ),
        _r(
            Grades.SECOND_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference=(
                "CCSS RF.2.3–RF.2.4 & RL.2.1 (Grade 2 Phonics Consolidation)"
            ),
            age_range="7–8 years",
            reading_stage="Phonics consolidation and emerging fluency",
            words_guidelines=(
                "Include familiar 1–2 syllable words featuring long vowels "
                "(CVCe), common vowel teams (ea, oa, ai, ee), r-controlled "
                "vowels (ar, or, er), and everyday sight words."
            ),
            complex_words_guidelines=(
                "Familiar 2–3 syllable words with common prefixes/suffixes "
                "(-ing, -ed, -ful, un-), consonant blends, and basic irregular "
                "spellings."
            ),
            text_guidelines=(
                "Engaging short story with clear beginning, middle, and end. "
                "Accessible vocabulary, simple and lightly compound sentences."
            ),
            word_min=70,
            word_max=110,
            question_guidelines=(
                "Focus on explicit detail recall and simple immediate cause-and-"
                "effect inferences. Clear answer choices; 1–2 step everyday logic."
            ),
            evaluation_and_feedback_guidelines=(
                "Keep feedback gentle, clear, and motivating for 7–8 year olds. "
                "Reward accurate core ideas even when expressed simply."
            ),
        ),
        _r(
            Grades.THIRD_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference="CCSS RF.3.3–RF.3.4 & RL.3.1–3.3 (Grade 3 Fluency)",
            age_range="8–9 years",
            reading_stage="Reading fluency and foundational inference",
            words_guidelines=(
                "Mix 2–3 syllable school and everyday words with varied phonics "
                "patterns, diphthongs, silent letters (kn, wr), and common affixes."
            ),
            complex_words_guidelines=(
                "Multi-syllabic words (3+ syllables) with derivational suffixes "
                "(-tion, -ment, -able), irregular vowel patterns, and varied stress."
            ),
            text_guidelines=(
                "Well-structured short narrative or kid-friendly informational "
                "passage in short paragraphs with dialogue or sequence connectors."
            ),
            word_min=100,
            word_max=140,
            question_guidelines=(
                "Balance explicit comprehension with local inference (character "
                "motivation, context-clue vocabulary). Plausible distractors; "
                "2-step logical reasoning."
            ),
            evaluation_and_feedback_guidelines=(
                "Check that the student grasped the core idea and gave a clear "
                "brief rationale. Use friendly, encouraging language for 8–9 year olds."
            ),
        ),
        _r(
            Grades.FOURTH_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference=(
                "CCSS RF.4.3–RF.4.4 & RI/RL.4.1–4.3 (Grade 4 Independent Reading)"
            ),
            age_range="9–10 years",
            reading_stage="Fluent reading and main-idea synthesis",
            words_guidelines=(
                "Intermediate school vocabulary spanning science, history, and "
                "everyday life with varied syllable structures and morphology."
            ),
            complex_words_guidelines=(
                "3–5 syllable words with Latin/Greek roots, irregular spellings, "
                "and unstressed schwa syllables."
            ),
            text_guidelines=(
                "Short narrative or informational article (3–4 paragraphs) "
                "using temporal and causal transitions and rich, age-appropriate "
                "vocabulary."
            ),
            word_min=130,
            word_max=180,
            question_guidelines=(
                "Combine main-idea identification, cause-and-effect, and "
                "text-supported inference. Plausible distractors; concise "
                "spoken explanations requiring clear reasoning."
            ),
            evaluation_and_feedback_guidelines=(
                "Expect accurate alignment with the passage or prompt and a "
                "clear spoken explanation. Keep feedback constructive and motivating."
            ),
        ),
        _r(
            Grades.FIFTH_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference=(
                "CCSS RF.5.3–RF.5.4 & RI/RL.5.1–5.6 (Grade 5 Upper Elementary)"
            ),
            age_range="10–11 years",
            reading_stage="Consolidated fluency and global inference",
            words_guidelines=(
                "Multi-syllabic words and introductory academic vocabulary "
                "(environment, community, culture, technology) with varied "
                "spelling patterns."
            ),
            complex_words_guidelines=(
                "Challenging multi-syllabic words with complex morphology, "
                "irregular phonics, and academic roots."
            ),
            text_guidelines=(
                "Cohesive narrative or expository passage with clear theme, "
                "logical transitions (however, therefore, although), and conclusion."
            ),
            word_min=160,
            word_max=220,
            question_guidelines=(
                "Emphasize global inference, fact vs. opinion, figurative "
                "meaning, and multi-condition logic problems with plausible "
                "distractors."
            ),
            evaluation_and_feedback_guidelines=(
                "Assess conceptual accuracy and cause-effect clarity in spoken "
                "responses. Provide respectful, growth-oriented feedback."
            ),
        ),
        _r(
            Grades.SIXTH_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference="CCSS RL/RI.6.1–6.6 (Grade 6 Middle School)",
            age_range="11–12 years",
            reading_stage="Introductory analytical reading",
            words_guidelines=(
                "Broad school and general vocabulary including accessible "
                "abstract concepts and derived word families."
            ),
            complex_words_guidelines=(
                "Less frequent multi-syllabic words, domain-specific science "
                "and social studies vocabulary, and irregular orthography."
            ),
            text_guidelines=(
                "Youth journalism, popular science, or short fiction with "
                "multiple paragraphs, subordinate clauses, and thematic unity."
            ),
            word_min=200,
            word_max=270,
            question_guidelines=(
                "Focus on implicit inference, author purpose, central claim, "
                "and concise argument-backed problem solving."
            ),
            evaluation_and_feedback_guidelines=(
                "Evaluate interpretive accuracy and logical support. Use a "
                "respectful, mature, and encouraging tone for middle schoolers."
            ),
        ),
        _r(
            Grades.SEVENTH_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference="CCSS RL/RI.7.1–7.8 (Grade 7 Middle School)",
            age_range="12–13 years",
            reading_stage="Emerging critical reading",
            words_guidelines=(
                "Expanded academic vocabulary including figurative expressions "
                "and intermediate disciplinary terms."
            ),
            complex_words_guidelines=(
                "Low-frequency multi-syllabic vocabulary, loanwords, and "
                "morphologically dense words."
            ),
            text_guidelines=(
                "Reflective essay, feature article, or informational argument "
                "with cohesive reference chains and precise vocabulary."
            ),
            word_min=200,
            word_max=270,
            question_guidelines=(
                "Require reading between the lines, analyzing complex cause-"
                "effect chains, authorial tone, and structured deduction."
            ),
            evaluation_and_feedback_guidelines=(
                "Check clarity of reasoning, relevance, and text grounding. "
                "Give direct, constructive, motivating feedback."
            ),
        ),
        _r(
            Grades.EIGHTH_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference="CCSS RL/RI.8.1–8.8 (Grade 8 Middle School)",
            age_range="13–14 years",
            reading_stage="Critical reading, argumentation, and synthesis",
            words_guidelines=(
                "Upper-middle-school academic and journalistic vocabulary, "
                "abstract nouns, and interdisciplinary terminology."
            ),
            complex_words_guidelines=(
                "Long multi-syllabic and technical/scientific words with "
                "non-obvious pronunciation or spelling."
            ),
            text_guidelines=(
                "Opinion piece, analytical report, or contemporary short story "
                "featuring complex sentence syntax and contrasting perspectives."
            ),
            word_min=240,
            word_max=320,
            question_guidelines=(
                "Assess argument evaluation, implicit assumptions, irony/tone, "
                "and multi-variable logical deduction."
            ),
            evaluation_and_feedback_guidelines=(
                "Apply moderate-high rigor on logical consistency and textual "
                "accuracy. Keep feedback direct, mature, and actionable."
            ),
        ),
        _r(
            Grades.NINETH_FUND,
            SupportedLanguage.EN_US,
            curriculum_reference=(
                "CCSS RL/RI.9-10.1–6 (Grade 9 Transition to High School)"
            ),
            age_range="14–15 years",
            reading_stage="Consolidated critical and discursive reading",
            words_guidelines=(
                "Formal, conceptual, and cross-disciplinary vocabulary suited "
                "to early high school."
            ),
            complex_words_guidelines=(
                "Complex multi-syllabic academic and scientific words with "
                "demanding phonology and stress patterns."
            ),
            text_guidelines=(
                "Expository essay, analytical article, or nuanced narrative "
                "with formal register and cohesive argumentative structure."
            ),
            word_min=240,
            word_max=320,
            question_guidelines=(
                "Analytical prompts requiring synthesis, argument evaluation, "
                "abstract inference, subtle distractors, and multi-step logic."
            ),
            evaluation_and_feedback_guidelines=(
                "Expect coherent justification and conceptual precision. Avoid "
                "childish phrasing; provide concise, constructive guidance."
            ),
        ),
        _r(
            Grades.FIRST_HS,
            SupportedLanguage.EN_US,
            curriculum_reference="CCSS RL/RI.9-10.1–10 (High School — Grade 10)",
            age_range="15–16 years",
            reading_stage="Academic and rhetorical analysis",
            words_guidelines=(
                "Formal, scientific, and sociocultural vocabulary; avoid "
                "overly trivial elementary words."
            ),
            complex_words_guidelines=(
                "Advanced multi-syllabic academic/technical vocabulary with "
                "complex morphology and irregular pronunciation."
            ),
            text_guidelines=(
                "Formal expository essay, science journalism, or literary prose "
                "with clear rhetorical structure and sophisticated syntax."
            ),
            word_min=280,
            word_max=360,
            question_guidelines=(
                "Critical interpretation, rhetorical strategy analysis, "
                "implicit inference, and evidence-based problem solving."
            ),
            evaluation_and_feedback_guidelines=(
                "Grade strictly on conceptual accuracy, causal coherence, and "
                "text adherence. Give objective, encouraging academic feedback."
            ),
        ),
        _r(
            Grades.SECOND_HS,
            SupportedLanguage.EN_US,
            curriculum_reference="CCSS RL/RI.11-12.1–6 (High School — Grade 11)",
            age_range="16–17 years",
            reading_stage="Advanced critical-reflective reading",
            words_guidelines=(
                "Precise interdisciplinary academic lexicon across humanities, "
                "science, economics, and technology."
            ),
            complex_words_guidelines=(
                "Erudite and technical multi-syllabic words with dense "
                "morphology and low spelling predictability."
            ),
            text_guidelines=(
                "Analytical essay or dense literary narrative with layered "
                "meaning, advanced cohesion, and academic register."
            ),
            word_min=300,
            word_max=380,
            question_guidelines=(
                "Emphasize critical evaluation of claims, hidden premises, "
                "high-plausibility distractors, and concise well-reasoned answers."
            ),
            evaluation_and_feedback_guidelines=(
                "Require precise, cohesive, well-supported spoken answers. "
                "Maintain a mature, analytical, and supportive tone."
            ),
        ),
        _r(
            Grades.THIRD_HS,
            SupportedLanguage.EN_US,
            curriculum_reference=(
                "CCSS RL/RI.11-12.1–10 (High School — Grade 12 / College-Ready)"
            ),
            age_range="17–18 years",
            reading_stage="Full college-ready reading proficiency",
            words_guidelines=(
                "College-preparatory formal and abstract vocabulary with high "
                "semantic and phonological diversity."
            ),
            complex_words_guidelines=(
                "Complex erudite and scientific multi-syllabic words requiring "
                "full decoding automaticity and accurate prosody."
            ),
            text_guidelines=(
                "Dense analytical, essayistic, or literary passage with complex "
                "syntax, nuanced argumentation, and rigorous diction."
            ),
            word_min=320,
            word_max=400,
            question_guidelines=(
                "High-order cognitive questions (analysis, evaluation, synthesis, "
                "rigorous logical deduction) with sophisticated distractors."
            ),
            evaluation_and_feedback_guidelines=(
                "Apply rigorous accuracy and analytical depth standards, "
                "tolerating only clear speech-to-text transcription artifacts. "
                "Use a direct, adult, constructive tone."
            ),
        ),
    ]
)


_ES_ES_DEFAULTS = dict(
    [
        _r(
            Grades.FIRST_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo Primaria 1º (Alfabetización Inicial)",
            age_range="6–7 años",
            reading_stage="Decodificación inicial y conciencia fonológica",
            words_guidelines=(
                "Prioriza palabras bisílabas y trisílabas cortas de uso "
                "cotidiano con sílabas directas CV (p. ej., casa, mesa, pato, "
                "pelota) y correspondencia grafema-fonema regular. Evita "
                "grupos consonánticos complejos o léxico abstracto."
            ),
            complex_words_guidelines=(
                "Emplea trisílabas familiares introduciendo sílabas CVC, VC "
                "y dígrafos frecuentes (ch, ll, rr) y la letra ñ sin términos "
                "técnicos."
            ),
            text_guidelines=(
                "Relato infantil muy breve y concreto sobre familia, animales "
                "o escuela. Oraciones cortas en orden directo, vocabulario "
                "cotidiano y final claro."
            ),
            word_min=40,
            word_max=70,
            question_guidelines=(
                "Preguntas estrictamente literales sobre hechos explícitos "
                "(quién, qué, dónde). Opciones cortas y claramente diferenciadas; "
                "situaciones lógicas muy concretas de un solo paso."
            ),
            evaluation_and_feedback_guidelines=(
                "Usa un tono cálido y motivador para niños de 6–7 años. Acepta "
                "respuestas orales breves que muestren comprensión esencial, "
                "tolerando pequeños errores de transcripción."
            ),
        ),
        _r(
            Grades.SECOND_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo Primaria 2º (Consolidación Lectora)",
            age_range="7–8 años",
            reading_stage="Consolidación de la decodificación y fluidez inicial",
            words_guidelines=(
                "Combina bisílabas y trisílabas familiares con sílabas CV, CVC, "
                "VC, diptongos frecuentes y uso regular de c/q, g/gu, r/rr."
            ),
            complex_words_guidelines=(
                "Trisílabas y polisílabas accesibles con sílabas trabadas "
                "(CCV como plato, libro, tren), dígrafos (ch, ll, rr) y tildes "
                "frecuentes."
            ),
            text_guidelines=(
                "Narración breve y atractiva con inicio, nudo y desenlace "
                "claros. Vocabulario accesible y oraciones simples o coordinadas."
            ),
            word_min=70,
            word_max=110,
            question_guidelines=(
                "Prioriza localización de datos explícitos e inferencias "
                "sencillas de causa-efecto inmediata. Alternativas claras; "
                "razonamiento lógico de 1–2 pasos."
            ),
            evaluation_and_feedback_guidelines=(
                "Mantén un tono amable y alentador para 7–8 años. Valora la "
                "idea central aunque se exprese de forma oral sencilla."
            ),
        ),
        _r(
            Grades.THIRD_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo Primaria 3º (Fluidez Lectora)",
            age_range="8–9 años",
            reading_stage="Automatización lectora e inferencia inicial",
            words_guidelines=(
                "Combina palabras de 2 a 4 sílabas de uso escolar con sílabas "
                "directas, inversas y trabadas, diptongos y reglas básicas de "
                "acentuación."
            ),
            complex_words_guidelines=(
                "Polisílabas con grupos consonánticos, hiatos, palabras "
                "esdrújulas comunes y ortografía b/v, g/j, h."
            ),
            text_guidelines=(
                "Texto narrativo o divulgativo infantil en párrafos breves con "
                "conectores temporales y vocabulario variado pero cercano."
            ),
            word_min=100,
            word_max=140,
            question_guidelines=(
                "Equilibra comprensión explícita con inferencias locales "
                "(motivaciones, vocabulario por contexto). Distractores "
                "plausibles; lógica cotidiana de 2 pasos."
            ),
            evaluation_and_feedback_guidelines=(
                "Verifica la comprensión de la idea principal y una breve "
                "justificación oral. Usa lenguaje claro y positivo para 8–9 años."
            ),
        ),
        _r(
            Grades.FOURTH_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo Primaria 4º (Lectura Independiente)",
            age_range="9–10 años",
            reading_stage="Lectura fluida e identificación de ideas principales",
            words_guidelines=(
                "Vocabulario escolar intermedio de ciencias, historia y vida "
                "cotidiana con variadas estructuras silábicas y familias léxicas."
            ),
            complex_words_guidelines=(
                "Polisílabas de 3 a 5 sílabas con hiatos, esdrújulas, prefijos "
                "y sufijos frecuentes, y ortografía no trivial (b/v, c/z/s, h)."
            ),
            text_guidelines=(
                "Narración o texto expositivo de 3–4 párrafos con conectores "
                "causales y temporales y vocabulario preciso."
            ),
            word_min=130,
            word_max=180,
            question_guidelines=(
                "Combina idea principal, relación causa-efecto e inferencia "
                "contextual. Distractores plausibles y explicaciones breves "
                "razonadas."
            ),
            evaluation_and_feedback_guidelines=(
                "Evalúa coherencia con el texto y claridad explicativa con "
                "retroalimentación constructiva y motivadora."
            ),
        ),
        _r(
            Grades.FIFTH_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo Primaria 5º (Consolidación Primaria)",
            age_range="10–11 años",
            reading_stage="Fluidez consolidada e inferencia global",
            words_guidelines=(
                "Palabras polisílabas y vocabulario académico inicial "
                "(medioambiente, ciudadanía, cultura, tecnología)."
            ),
            complex_words_guidelines=(
                "Polisílabas exigentes con esdrújulas, derivación morfológica "
                "y grupos consonánticos menos frecuentes."
            ),
            text_guidelines=(
                "Relato, crónica o texto informativo estructurado con "
                "conectores lógicos (sin embargo, por lo tanto, aunque) y "
                "conclusión reflexiva."
            ),
            word_min=160,
            word_max=220,
            question_guidelines=(
                "Prioriza inferencia global, hecho frente a opinión, lenguaje "
                "figurado y problemas lógicos con varias condiciones."
            ),
            evaluation_and_feedback_guidelines=(
                "Valora precisión conceptual y relación causa-consecuencia "
                "con un tono claro y respetuoso."
            ),
        ),
        _r(
            Grades.SIXTH_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo Primaria 6º / Transición ESO",
            age_range="11–12 años",
            reading_stage="Lectura analítica introductoria",
            words_guidelines=(
                "Vocabulario escolar amplio con conceptos abstractos "
                "accesibles y términos disciplinares."
            ),
            complex_words_guidelines=(
                "Polisílabas poco frecuentes, léxico científico-cultural y "
                "grupos consonánticos complejos."
            ),
            text_guidelines=(
                "Noticia, divulgación científica juvenil o relato con varios "
                "párrafos, subordinación moderada y cohesión temática."
            ),
            word_min=200,
            word_max=270,
            question_guidelines=(
                "Preguntas de inferencia implícita, intención comunicativa, "
                "relaciones lógico-discursivas y argumentación breve."
            ),
            evaluation_and_feedback_guidelines=(
                "Evalúa precisión interpretativa y sustento lógico con un tono "
                "maduro, cercano y constructivo."
            ),
        ),
        _r(
            Grades.SEVENTH_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo ESO 1º (Lectura Crítica Inicial)",
            age_range="12–13 años",
            reading_stage="Lectura crítica emergente",
            words_guidelines=(
                "Vocabulario amplio con lenguaje figurado y términos "
                "interdisciplinares intermedios."
            ),
            complex_words_guidelines=(
                "Polisílabas de menor frecuencia, préstamos adaptados y "
                "dificultades ortográficas y prosódicas variadas."
            ),
            text_guidelines=(
                "Crónica reflexiva, reportaje o texto expositivo-argumentativo "
                "juvenil con cohesión referencial y léxico preciso."
            ),
            word_min=200,
            word_max=270,
            question_guidelines=(
                "Exige lectura entre líneas, cadenas complejas de causa-efecto, "
                "análisis de recursos expresivos y deducción lógica."
            ),
            evaluation_and_feedback_guidelines=(
                "Evalúa claridad argumentativa y respaldo textual con feedback "
                "directo y motivador."
            ),
        ),
        _r(
            Grades.EIGHTH_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo ESO 2º (Análisis y Argumentación)",
            age_range="13–14 años",
            reading_stage="Lectura crítica, argumentación y síntesis",
            words_guidelines=(
                "Vocabulario académico y periodístico intermedio-avanzado y "
                "términos abstractos."
            ),
            complex_words_guidelines=(
                "Polisílabas extensas y tecnicismos científicos con grupos "
                "consonánticos y acentuación exigentes."
            ),
            text_guidelines=(
                "Artículo de opinión, reportaje analítico o cuento "
                "contemporáneo con subordinación compleja y contraste de ideas."
            ),
            word_min=240,
            word_max=320,
            question_guidelines=(
                "Evalúa análisis crítico de argumentos, presupuestos "
                "implícitos, tono/ironía y lógica multivariable."
            ),
            evaluation_and_feedback_guidelines=(
                "Aplica rigor moderado-alto en coherencia lógica y fidelidad "
                "al contenido con lenguaje directo y respetuoso."
            ),
        ),
        _r(
            Grades.NINETH_FUND,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo ESO 3º (Análisis Discursivo)",
            age_range="14–15 años",
            reading_stage="Lectura crítica consolidada",
            words_guidelines=(
                "Léxico formal, conceptual e interdisciplinar propio del "
                "segundo ciclo de secundaria."
            ),
            complex_words_guidelines=(
                "Polisílabas complejas de registro culto y científico con "
                "morfología compuesta."
            ),
            text_guidelines=(
                "Ensayo breve, texto expositivo o narrativa densa con registro "
                "formal, conectores argumentativos y matices interpretativos."
            ),
            word_min=240,
            word_max=320,
            question_guidelines=(
                "Preguntas analíticas de síntesis, evaluación de argumentos, "
                "inferencia abstracta, distractores sutiles y deducción en "
                "varios pasos."
            ),
            evaluation_and_feedback_guidelines=(
                "Exige justificación coherente y precisión conceptual sin tono "
                "infantilizado."
            ),
        ),
        _r(
            Grades.FIRST_HS,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo ESO 4º / Bachillerato Inicial",
            age_range="15–16 años",
            reading_stage="Lectura académica y análisis retórico",
            words_guidelines=(
                "Vocabulario culto, científico y sociocultural variado, "
                "evitando palabras demasiado elementales."
            ),
            complex_words_guidelines=(
                "Polisílabas avanzadas, terminología académica y tecnológica "
                "con fonología y acentuación exigentes."
            ),
            text_guidelines=(
                "Ensayo expositivo, divulgación científica o prosa literaria "
                "de registro formal con estructura argumentativa sólida."
            ),
            word_min=280,
            word_max=360,
            question_guidelines=(
                "Interpretación crítica, análisis de estrategias discursivas, "
                "inferencias implícitas complejas y resolución fundamentada."
            ),
            evaluation_and_feedback_guidelines=(
                "Evalúa con rigor la precisión conceptual, coherencia causal y "
                "adecuación al texto con tono objetivo y alentador."
            ),
        ),
        _r(
            Grades.SECOND_HS,
            SupportedLanguage.ES_ES,
            curriculum_reference=(
                "Currículo Bachillerato 1º (Lectura Reflexiva Avanzada)"
            ),
            age_range="16–17 años",
            reading_stage="Lectura crítico-reflexiva avanzada",
            words_guidelines=(
                "Léxico académico interdisciplinar preciso en humanidades, "
                "ciencias, economía y tecnología."
            ),
            complex_words_guidelines=(
                "Polisílabas cultas y técnico-científicas con alta densidad "
                "morfológica."
            ),
            text_guidelines=(
                "Ensayo analítico o narrativa literaria densa con múltiples "
                "niveles de sentido y cohesión sofisticada."
            ),
            word_min=300,
            word_max=380,
            question_guidelines=(
                "Prioriza evaluación crítica de tesis, premisas implícitas, "
                "distractores de alta plausibilidad y explicaciones concisas "
                "bien argumentadas."
            ),
            evaluation_and_feedback_guidelines=(
                "Exige respuestas precisas, cohesionadas y fundamentadas con "
                "retroalimentación madura y analítica."
            ),
        ),
        _r(
            Grades.THIRD_HS,
            SupportedLanguage.ES_ES,
            curriculum_reference="Currículo Bachillerato 2º (Nivel Preuniversitario)",
            age_range="17–18 años",
            reading_stage="Competencia lectora plena preuniversitaria",
            words_guidelines=(
                "Vocabulario culto, académico y abstracto de nivel "
                "preuniversitario con alta diversidad léxica y fonológica."
            ),
            complex_words_guidelines=(
                "Polisílabas eruditas y terminología científica avanzada que "
                "exijan plena fluidez y prosodia precisa."
            ),
            text_guidelines=(
                "Texto analítico, ensayístico o literario de alta densidad "
                "estilística y sintaxis compleja con argumentación matizada."
            ),
            word_min=320,
            word_max=400,
            question_guidelines=(
                "Preguntas de alto nivel cognitivo (análisis, evaluación, "
                "síntesis y deducción lógica rigurosa) con distractores "
                "sofisticados."
            ),
            evaluation_and_feedback_guidelines=(
                "Aplica criterios rigurosos de exactitud y profundidad "
                "analítica, tolerando solo errores evidentes de transcripción. "
                "Usa tono adulto, directo y constructivo."
            ),
        ),
    ]
)

DEFAULT_PEDAGOGICAL_RUBRICS: dict[
    tuple[Grades, SupportedLanguage], PedagogicalRubricData
] = {
    **_PT_BR_DEFAULTS,
    **_EN_US_DEFAULTS,
    **_ES_ES_DEFAULTS,
}


def get_default_rubric(
    grade: Grades,
    language: SupportedLanguage = SupportedLanguage.PT_BR,
) -> PedagogicalRubricData:
    """Return the built-in default pedagogical rubric for (grade, language)."""
    return DEFAULT_PEDAGOGICAL_RUBRICS[(grade, language)]
