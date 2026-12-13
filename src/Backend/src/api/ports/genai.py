"""
Module containing storage abstract.
"""

import abc
import typing

from api import models
from api.domain.pedagogical_rubrics import PedagogicalRubricData, SupportedLanguage


class GenAI(abc.ABC):
    """
    Generative AI abstract
    """

    @abc.abstractmethod
    def generate_words(
        self,
        qty_words: int | str,
        question_type: models.QuestionType,
        block_words: list[str] | None = None,
        *,
        rubric: PedagogicalRubricData | None = None,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
    ) -> typing.Any:
        """
        Method genarates x amount of words.
        """

    @abc.abstractmethod
    def generate_multiple_choice(
        self,
        qty: int,
        text: str | None,
        user_input: str | None,
        block_questions: list[str] | None = None,
        *,
        rubric: PedagogicalRubricData | None = None,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
    ) -> dict[str, typing.Any]:
        """
        Method genarates a multiple choice question.
        """

    @abc.abstractmethod
    def generate_text(
        self,
        subject: str = "infantil",
        *,
        rubric: PedagogicalRubricData | None = None,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
    ) -> str:
        """
        Method genarates a readable text.
        """

    @abc.abstractmethod
    def generate_question(
        self,
        question_type: models.QuestionType,
        text_data: str | None,
        user_input: str | None,
        block_questions: list[str] | None,
        question_theme: models.QuestionTheme | None = None,
        *,
        reference_material_text: str | None = None,
        rubric: PedagogicalRubricData | None = None,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
    ) -> str:
        """
        Method that generates a basic question
        """

    @abc.abstractmethod
    def evaluate_test(
        self,
        question_type: models.QuestionType,
        text_data: str,
        tts_data: str,
        question_theme: models.QuestionTheme | None = None,
        *,
        reference_material_text: str | None = None,
        rubric: PedagogicalRubricData | None = None,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
    ) -> tuple[bool | None, str | None]:
        """
        Method that evaluate user answer.
        """

    @abc.abstractmethod
    def get_exam_feedback(
        self,
        questions: list[typing.Any],
        *,
        rubric: PedagogicalRubricData | None = None,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
    ) -> str:
        """
        Method that generates a feedback for the entire exam
        """

    @abc.abstractmethod
    async def index_document(
        self, doc_id: str, text: str, metadata: dict[str, typing.Any] | None = None
    ) -> None:
        """
        Index a document (generate embeddings and store vectors in the vector store).
        """

    @abc.abstractmethod
    async def delete_document(self, doc_id: str) -> None:
        """
        Delete a document and all its chunks from the vector store.
        """

    @abc.abstractmethod
    async def query_kb(
        self, query_text: str, limit: int = 5
    ) -> list[dict[str, typing.Any]]:
        """
        Query the pedagogical knowledge base for recommendations.
        """

    @abc.abstractmethod
    async def generate_description(self, text: str) -> str:
        """
        Generate a brief description/summary of the given document text.
        """

    @abc.abstractmethod
    async def extract_text_from_media(
        self,
        *,
        mime_type: str,
        file_bytes: bytes,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
    ) -> str:
        """
        Extract plain text via multimodal OCR from image or PDF inline bytes.
        """

    @abc.abstractmethod
    def embed_text(
        self,
        text: str,
        *,
        task_type: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> tuple[list[float], str]:
        """Return (embedding_vector, embedding_model_name) for a single text."""

    @abc.abstractmethod
    def generate_intervention_plan(
        self,
        *,
        deficit_prompt_text: str,
        caed_context_text: str,
        kb_excerpts_text: str,
        rubric: PedagogicalRubricData | None = None,
        language: SupportedLanguage = SupportedLanguage.PT_BR,
        timeout_seconds: float | None = None,
    ) -> tuple[dict[str, typing.Any], str]:
        """Return (parsed_plan_dict, model_name) for a structured intervention plan."""

