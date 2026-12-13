"""
Module containing schemas for all exams endpoints
"""

import dataclasses
import datetime
import typing
import uuid

import pydantic

from api import errors, models, typings


class ReferenceMaterialSummary(pydantic.BaseModel):
    """Lightweight admin-only Reference Material summary hydrated on ExamGet."""

    id: uuid.UUID
    title: str
    status: str
    source_type: str
    content_type: str | None = None
    archived_at: datetime.datetime | None = None

    class Config:
        orm_mode = True


class QuestionStudentBase(pydantic.BaseModel):
    """
    Student-safe base schema for questions (never exposes Reference Material fields).
    """

    name: str = pydantic.Field(..., min_length=1, max_length=50)
    data: str = pydantic.Field(..., max_length=20000)
    formatted_data: str = pydantic.Field(..., max_length=20000)
    type: models.QuestionType
    theme: models.QuestionTheme | None = None
    order: int = pydantic.Field(..., ge=0, le=32767)
    answers: list[dict[str, typing.Any]] | None = pydantic.Field(
        default=None, max_items=20
    )

    class Config:
        """
        Pydantic config to receive as an orm.
        """

        orm_mode = True


class Question(QuestionStudentBase):
    """Admin input schema for exam create/patch questions."""

    reference_material_id: uuid.UUID | None = None


class QuestionAdminGet(Question):
    """Admin response schema for exam questions with lightweight material summary."""

    id: uuid.UUID
    reference_material: ReferenceMaterialSummary | None = None


class QuestionListStatusless(QuestionStudentBase):
    """
    Student-safe question schema without status
    (inherited by QuestionList and QuestionWithResultData).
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

    questions: list[QuestionAdminGet]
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


def _as_utc(value: datetime.datetime) -> datetime.datetime:
    return (
        value.replace(tzinfo=datetime.UTC)
        if value.tzinfo is None
        else value.astimezone(datetime.UTC)
    )


class ExamCreate(pydantic.BaseModel):
    """
    Schema related to the creation of exams.
    """

    name: str = pydantic.Field(..., min_length=1, max_length=50)
    questions: list[Question] = pydantic.Field(..., max_items=50)
    grade: models.Grades
    start_date: datetime.datetime
    end_date: datetime.datetime

    @pydantic.root_validator
    @classmethod
    def validate_dates(cls, values: dict[str, typing.Any]) -> dict[str, typing.Any]:
        """
        Validate if the start date is before the end date.
        """
        start = values.get("start_date")
        end = values.get("end_date")
        if (
            isinstance(start, datetime.datetime)
            and isinstance(end, datetime.datetime)
            and _as_utc(start) > _as_utc(end)
        ):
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
    answers: list[pydantic.constr(max_length=1000)] | None = pydantic.Field(  # type: ignore[valid-type]
        default=None, max_items=20
    )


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

    name: str | None = pydantic.Field(default=None, min_length=1, max_length=50)
    questions: list[Question] | None = pydantic.Field(default=None, max_items=50)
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
