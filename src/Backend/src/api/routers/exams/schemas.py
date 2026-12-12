"""
Module containing schemas for all exams endpoints
"""

import dataclasses
import datetime
import typing
import uuid

import pydantic

from api import errors, models, typings


class Question(pydantic.BaseModel):
    """
    Base schema for questions.
    """

    name: str
    data: str
    formatted_data: str
    type: models.QuestionType
    theme: models.QuestionTheme | None = None
    order: int
    answers: list[dict[str, typing.Any]] | None = None

    class Config:
        """
        Pydantic config to receive as an orm.
        """

        orm_mode = True


class QuestionListStatusless(Question):
    """
    Base schema for questions list.
    """

    id: uuid.UUID


class QuestionList(QuestionListStatusless):
    """
    Base schema for questions list.
    """

    status: models.ExamStatus | None


class Exam(pydantic.BaseModel):
    """
    Base schema related to the Exam.
    """

    id: uuid.UUID
    name: str
    start_date: datetime.datetime
    end_date: datetime.datetime
    grade: models.Grades | None = None

    class Config:
        """
        Pydantic config to receive as an orm.
        """

        orm_mode = True


class AvailableExamGrades(pydantic.BaseModel):
    """
    Schema for canonical grades that currently have at least one class.
    """

    items: list[models.Grades]


class ExamList(pydantic.BaseModel):
    """
    Schema related to the exam request.
    """

    items: list[Exam]
    pages: int
    current_page: int
    total: int


class ExamGet(Exam):
    """
    Schema related to the Exam.
    """

    questions: list[QuestionListStatusless]
    grade: models.Grades
    created_at: datetime.datetime
    updated_at: datetime.datetime


class QuestionDetailData(pydantic.BaseModel):
    """
    Schema related to the Question Data.
    """

    result: list[str]
    right_count: str
    status: str
    created_at: datetime.datetime
    updated_at: datetime.datetime
    audio_url: str
    user_rating: str
    user_accuracy: float
    total_accuracy: float
    ai_feedback: str | None
    ai_is_correct: bool | None


class QuestionWithResultData(QuestionListStatusless, pydantic.BaseModel):
    """
    Schema related to question with result.
    """

    response: QuestionDetailData | None


class ExamWithQuestionsDataGet(Exam):
    """
    Schema related to the Exam.
    """

    questions: list[QuestionWithResultData] = []
    ai_exam_feedback: str | None
    grade: models.Grades
    created_at: datetime.datetime
    updated_at: datetime.datetime


class ExamCreate(pydantic.BaseModel):
    """
    Schema related to the creation of exams.
    """

    name: str
    questions: list[Question]
    grade: models.Grades
    start_date: datetime.datetime
    end_date: datetime.datetime

    @pydantic.root_validator(pre=True)
    @classmethod
    def validate_dates(cls, values: dict[str, typing.Any]) -> dict[str, typing.Any]:
        """
        Validate if the start date is before the end date.
        """
        if values["start_date"] > values["end_date"]:
            raise errors.StartDateError()
        return values

    class Config:
        """
        Pydantic config to receive as an orm.
        """

        orm_mode = True


class QuestionPost(pydantic.BaseModel):
    """
    Schema related to the post of questions.
    """

    url: pydantic.AnyHttpUrl | None = None
    answers: list[str] | None = None


@dataclasses.dataclass
class QuestionMessage(typings.Message):
    """
    Dataclass for message sent to pubsub
    """

    result_id: uuid.UUID
    words: list[str]
    phrase_set_id: str
    audio: str
    question_type: str
    question_theme: str | None


class ExamPatch(pydantic.BaseModel):
    """
    Schema related to exam patch.
    """

    name: str | None = None
    questions: list[Question] | None = None
    grade: models.Grades | None = None
    start_date: datetime.datetime | None = None
    end_date: datetime.datetime | None = None

    class Config:
        """
        Pydantic config to receive as an orm.
        """

        orm_mode = True


@dataclasses.dataclass
class SendEmailMessage(typings.Message):
    """
    Dataclass for email sent to pubsub
    """

    grade: models.Grades
