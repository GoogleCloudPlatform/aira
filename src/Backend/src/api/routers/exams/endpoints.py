"""
Module containing all endpoints related to exam services
"""

# pylint: disable=unused-argument,redefined-outer-name
from __future__ import annotations

import collections
import datetime
import json
import logging
import uuid

import fastapi
import fastapi_injector

from api import dependencies, errors, models, ports, typings
from api.helpers import auth, prompt_safety, util
from api.helpers import schemas as util_schemas
from api.helpers import session_manager as sess_mg

from . import crud, schemas

router = fastapi.APIRouter(tags=["exams"])

logger = logging.getLogger(__name__)


@router.get(
    "", dependencies=[fastapi.Security(auth.get_token, scopes=["admin", "exam.list"])]
)
async def list_resources(
    list_data: util_schemas.ListSchema = fastapi.Depends(),
    list_exams: ports.ListExams = fastapi_injector.Injected(ports.ListExams),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
) -> schemas.ExamList:
    """
    List exams.

    Handles requests related to exams being listed.

    :param list_exams: implementation of orgs list.
    """
    session = await session_manager.get_current_session()
    scopes = session.user.role.scopes
    groups = None
    if "exam.list" in scopes:
        groups = [group.id for group in session.user.groups]
    result, pagination_metadata = await list_exams(
        groups=groups,
        page_size=list_data.page_size,
        page=list_data.page,
        query=list_data.q,
    )

    return schemas.ExamList(
        items=[schemas.Exam.from_orm(item) for item in result],
        current_page=pagination_metadata.current_page,
        total=pagination_metadata.total_items,
        pages=pagination_metadata.total_pages,
    )


# Source: https://fastapi.tiangolo.com/tutorial/path-params/#order-matters
# Static /available-grades route MUST be declared before dynamic /{exam_id}.
@router.get(
    "/available-grades",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.AvailableExamGrades,
)
async def list_available_grades(
    response: fastapi.Response,
    list_available_exam_grades: ports.ListAvailableExamGrades = (
        fastapi_injector.Injected(ports.ListAvailableExamGrades)
    ),
) -> schemas.AvailableExamGrades:
    """
    List canonical grades that currently have at least one associated class.
    """
    response.headers["Cache-Control"] = "no-store"
    grades = await list_available_exam_grades()
    return schemas.AvailableExamGrades(items=grades)


def _collect_existing_question_allowances(
    existing_questions: list[models.Question] | None,
) -> tuple[collections.Counter[models.QuestionTheme], collections.Counter[uuid.UUID]]:
    allowed_legacy_themes: collections.Counter[models.QuestionTheme] = (
        collections.Counter()
    )
    allowed_archived_ids: collections.Counter[uuid.UUID] = collections.Counter()
    if existing_questions is None:
        return allowed_legacy_themes, allowed_archived_ids
    for existing in existing_questions:
        if existing.type != models.QuestionType.SPECIFIC_KNOWLEDGE:
            continue
        if existing.reference_material_id is None and existing.theme is not None:
            allowed_legacy_themes[existing.theme] += 1
        elif existing.reference_material_id is not None:
            allowed_archived_ids[existing.reference_material_id] += 1
    return allowed_legacy_themes, allowed_archived_ids


def _collect_requested_material_ids(
    incoming_questions: list[schemas.Question],
    *,
    is_patch: bool,
    allowed_legacy_themes: collections.Counter[models.QuestionTheme],
) -> list[uuid.UUID]:
    requested_ids: list[uuid.UUID] = []
    for question in incoming_questions:
        if question.type != models.QuestionType.SPECIFIC_KNOWLEDGE:
            if question.reference_material_id is not None:
                raise errors.ReferenceMaterialInvalidForQuestionType()
            continue
        if question.reference_material_id is not None:
            requested_ids.append(question.reference_material_id)
        elif (
            is_patch
            and question.theme is not None
            and allowed_legacy_themes[question.theme] > 0
        ):
            allowed_legacy_themes[question.theme] -= 1
        else:
            raise errors.ReferenceMaterialRequired()
    return requested_ids


async def _validate_questions_reference_materials(
    uow: ports.UnitOfWork,
    incoming_questions: list[schemas.Question],
    *,
    existing_questions: list[models.Question] | None = None,
) -> dict[uuid.UUID, models.ReferenceMaterial]:
    """Validate Specific Knowledge reference_material_id rules strictly before STT."""
    allowed_legacy_themes, allowed_archived_ids = _collect_existing_question_allowances(
        existing_questions
    )
    requested_ids = _collect_requested_material_ids(
        incoming_questions,
        is_patch=existing_questions is not None,
        allowed_legacy_themes=allowed_legacy_themes,
    )
    materials_map = await uow.reference_material_repository.get_many_by_ids(
        requested_ids
    )
    for question in incoming_questions:
        if (
            question.type != models.QuestionType.SPECIFIC_KNOWLEDGE
            or question.reference_material_id is None
        ):
            continue
        material = materials_map.get(question.reference_material_id)
        if material is None:
            raise errors.ReferenceMaterialNotFound()
        if material.status != models.ReferenceMaterialStatus.READY.value:
            raise errors.ReferenceMaterialNotReady()
        if material.archived_at is not None:
            if allowed_archived_ids[material.id] > 0:
                allowed_archived_ids[material.id] -= 1
            else:
                raise errors.ReferenceMaterialArchived()
    return materials_map


def _build_exam_get_response(
    exam: models.Exam,
    materials_map: dict[uuid.UUID, models.ReferenceMaterial],
) -> schemas.ExamGet:
    questions_out: list[schemas.QuestionAdminGet] = []
    for q in exam.questions:
        summary: schemas.ReferenceMaterialSummary | None = None
        if q.reference_material_id is not None:
            mat = materials_map.get(q.reference_material_id)
            if mat is not None:
                summary = schemas.ReferenceMaterialSummary.from_orm(mat)
        questions_out.append(
            schemas.QuestionAdminGet(
                id=q.id,
                name=q.name,
                data=q.data,
                formatted_data=q.formatted_data,
                type=q.type,
                theme=q.theme,
                order=q.order,
                answers=q.answers,
                reference_material_id=q.reference_material_id,
                reference_material=summary,
            )
        )
    return schemas.ExamGet(
        id=exam.id,
        name=exam.name,
        start_date=exam.start_date,
        end_date=exam.end_date,
        grade=exam.grade,
        questions=questions_out,
        created_at=exam.created_at,
        updated_at=exam.updated_at,
    )


@router.get(
    "/{exam_id}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def get(
    get_exam: ports.GetExam = fastapi_injector.Injected(ports.GetExam),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    exam_id: uuid.UUID = fastapi.Path(...),
) -> schemas.ExamGet:
    """
    Get exams.

    Handles requests related to finding a specific exam.

    :param get_exam: implementation exam get query.
    :param exam_id: query param with exam identifier.
    """
    session = await session_manager.get_current_session()
    groups = None
    if "admin" not in session.user.role.scopes:
        groups = [group.id for group in session.user.groups]
    exam = await get_exam(exam_id=exam_id, groups=groups)
    material_ids = [
        q.reference_material_id
        for q in exam.questions
        if q.reference_material_id is not None
    ]
    materials_map: dict[uuid.UUID, models.ReferenceMaterial] = {}
    if material_ids:
        async with uow_builder() as uow:
            materials_map = await uow.reference_material_repository.get_many_by_ids(
                material_ids
            )
    return _build_exam_get_response(exam, materials_map)


async def _resolve_authorized_exam_groups(
    session: models.Session,
    target_user_id: uuid.UUID,
    get_user_query: ports.GetUser,
) -> list[uuid.UUID] | None:
    """Resolve group IDs the caller is authorized to view for `target_user_id`."""
    role_scopes = (
        session.user.role.scopes if session.user and session.user.role else []
    )
    if "admin" in role_scopes:
        await get_user_query(user_id=target_user_id)
        return None

    has_exam_list = "exam.list" in role_scopes
    has_user = "user" in role_scopes
    if not has_exam_list and not has_user:
        raise errors.Forbidden()

    caller_group_ids = (
        [group.id for group in session.user.groups] if session.user else []
    )
    if not caller_group_ids:
        raise errors.Forbidden()

    if not has_exam_list:
        if target_user_id != session.user_id:
            raise errors.Forbidden()
        return caller_group_ids

    if target_user_id == session.user_id:
        return caller_group_ids

    try:
        target_user = await get_user_query(user_id=target_user_id)
    except errors.NotFound as exc:
        raise errors.Forbidden() from exc

    caller_group_id_set = set(caller_group_ids)
    shared_group_ids = [
        group.id for group in target_user.groups if group.id in caller_group_id_set
    ]
    if not shared_group_ids:
        raise errors.Forbidden()
    return shared_group_ids


@router.get(
    "/{exam_id}/users/{user_id}",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["admin", "exam.list", "user"])
    ],
)
async def get_user_exam(
    get_user_exam: ports.GetUsersExamDetails = fastapi_injector.Injected(
        ports.GetUsersExamDetails
    ),
    get_user_query: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    exam_id: uuid.UUID = fastapi.Path(...),
    user_id: uuid.UUID = fastapi.Path(...),
    gen_ai: ports.GenAI = fastapi_injector.Injected(ports.GenAI),
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    get_pedagogical_rubric: ports.GetPedagogicalRubric = fastapi_injector.Injected(
        ports.GetPedagogicalRubric
    ),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.ExamWithQuestionsDataGet:
    """
    Get exams.

    Handles requests related to finding a specific exam.

    :param get_user_exam: implementation exam get query.
    :param exam_id: query param with exam identifier.
    :param user_id: query param with user identifier.
    """
    session = await session_manager.get_current_session()
    allowed_group_ids = await _resolve_authorized_exam_groups(
        session=session,
        target_user_id=user_id,
        get_user_query=get_user_query,
    )

    result = await get_user_exam(
        exam_id=exam_id,
        user_id=user_id,
        groups=allowed_group_ids,
    )

    if not result:
        raise errors.NotFound()

    exam, questions = result[0]
    exam_dict = dict(exam.__dict__)
    questions = json.loads(questions)

    audio_response_types = {
        "wav": "audio/wav",
        "ogg": "audio/ogg",
        "webm": "audio/webm",
        "mp3": "audio/mpeg",
    }
    for question in questions:
        response_data = question.get("response")
        if isinstance(response_data, dict):
            if isinstance(response_data.get("ai_feedback"), str):
                response_data["ai_feedback"] = prompt_safety.sanitize_feedback_text(
                    response_data["ai_feedback"],
                    max_length=prompt_safety.MAX_QUESTION_FEEDBACK_LENGTH,
                )
            if response_data.get("audio_url"):
                object_path = response_data["audio_url"].split("/", 4)[-1]
                ext = (
                    object_path.rsplit(".", 1)[-1].lower() if "." in object_path else ""
                )
                safe_response_type = audio_response_types.get(
                    ext, "application/octet-stream"
                )
                signed_audio_url = await storage.generate_signed_url(
                    object_path,
                    "",
                    "GET",
                    response_disposition="attachment",
                    response_type=safe_response_type,
                )
                response_data["audio_url"] = signed_audio_url
    exam_dict["questions"] = sorted(questions, key=lambda x: x["order"])

    # Read existing feedback first in a brief UoW, then resolve rubric/language and call
    # Gemini strictly outside any open UoW so nested pool checkouts cannot deadlock.
    async with uow_builder() as uow:
        exam_user = await uow.exam_user_repository.get(exam_id=exam_id, user_id=user_id)
        existing_feedback = exam_user.ai_exam_feedback

    if not existing_feedback:
        from api.domain.pedagogical_rubrics import (
            SupportedLanguage,
            get_default_rubric,
        )

        platform_language = SupportedLanguage.PT_BR
        try:
            platform_language = await get_platform_language()
        except Exception:
            logger.warning(
                "Failed to resolve platform language; falling back to pt-BR."
            )
        try:
            rubric = await get_pedagogical_rubric(
                grade=exam.grade, language=platform_language
            )
        except Exception:
            logger.warning(
                "Failed to resolve pedagogical rubric; using built-in default."
            )
            rubric = get_default_rubric(exam.grade, platform_language)

        exam_feedback = gen_ai.get_exam_feedback(
            questions,
            rubric=rubric,
            language=platform_language,
        )
        sanitized_new_feedback = prompt_safety.sanitize_feedback_text(
            exam_feedback,
            max_length=prompt_safety.MAX_EXAM_FEEDBACK_LENGTH,
        )
        async with uow_builder() as uow:
            exam_user = await uow.exam_user_repository.get(
                exam_id=exam_id, user_id=user_id
            )
            exam_user.ai_exam_feedback = sanitized_new_feedback
            await uow.commit()
        existing_feedback = sanitized_new_feedback

    exam_dict["ai_exam_feedback"] = (
        prompt_safety.sanitize_feedback_text(
            existing_feedback,
            max_length=prompt_safety.MAX_EXAM_FEEDBACK_LENGTH,
        )
        if isinstance(existing_feedback, str)
        else existing_feedback
    )

    return schemas.ExamWithQuestionsDataGet(**exam_dict)


@router.post(
    "",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def create(
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    settings: typings.Settings = fastapi_injector.Injected(typings.Settings),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    body: schemas.ExamCreate = fastapi.Body(...),
    publisher: ports.MessagePublisher = fastapi_injector.Injected(
        ports.MessagePublisher
    ),
) -> schemas.ExamGet:
    """
    Create exams.

    Handles requests related to finding a specific exam.

    :param uow_builder: implementation uow builder.
    :param settings: Settings port.
    :param storage: Storage port.
    :param body: exam creation body.
    """
    async with uow_builder() as uow:
        if not await uow.group_repository.has_groups_for_grade(body.grade):
            raise errors.GradeWithoutGroups()
        materials_map = await _validate_questions_reference_materials(
            uow, body.questions, existing_questions=None
        )
        question_list = []
        speech = (
            dependencies.get_speech_to_text("v1", settings, storage)
            if body.questions
            else None
        )
        for question in body.questions:
            assert speech is not None
            phrase_id = await crud.build_question_phrase(question, speech)
            effective_theme = (
                None if question.reference_material_id is not None else question.theme
            )
            question_list.append(
                models.Question(
                    name=question.name,
                    data=question.data,
                    formatted_data=question.formatted_data,
                    phrase_id=phrase_id,
                    type=question.type,
                    order=question.order,
                    answers=question.answers,
                    theme=effective_theme,
                    reference_material_id=question.reference_material_id,
                )
            )
        exam = models.Exam(
            name=body.name,
            questions=question_list,
            grade=body.grade,
            start_date=body.start_date,
            end_date=body.end_date,
        )
        exam_model = await uow.exam_repository.create(exam)
        await uow.commit()

        # await publisher.publish(
        #     schemas.SendEmailMessage(grade=body.grade),
        #     topic=settings.get("pubsub_send_email_topic"),
        # )
    return _build_exam_get_response(exam_model, materials_map)


def _ensure_valid_exam_dates(
    effective_start: datetime.datetime,
    effective_end: datetime.datetime,
) -> None:
    start_utc = (
        effective_start.replace(tzinfo=datetime.UTC)
        if effective_start.tzinfo is None
        else effective_start.astimezone(datetime.UTC)
    )
    end_utc = (
        effective_end.replace(tzinfo=datetime.UTC)
        if effective_end.tzinfo is None
        else effective_end.astimezone(datetime.UTC)
    )
    if start_utc > end_utc:
        raise errors.StartDateError()


async def _replace_exam_questions(
    exam: models.Exam,
    new_questions: list[schemas.Question],
    settings: typings.Settings,
    storage: ports.Storage,
) -> None:
    if not (exam.questions or new_questions):
        return
    speech = dependencies.get_speech_to_text("v1", settings, storage)
    for q in exam.questions:
        try:
            await speech.delete_phrase_set(q.phrase_id)
        except Exception as e:
            logger.warning(
                "Failed to delete phrase set %s (%s)",
                q.phrase_id,
                type(e).__name__,
            )
    exam.questions.clear()
    for question in new_questions:
        phrase_id = await crud.build_question_phrase(question, speech)
        effective_theme = (
            None if question.reference_material_id is not None else question.theme
        )
        exam.questions.append(
            models.Question(
                name=question.name,
                data=question.data,
                formatted_data=question.formatted_data,
                phrase_id=phrase_id,
                type=question.type,
                order=question.order,
                answers=question.answers,
                theme=effective_theme,
                reference_material_id=question.reference_material_id,
            )
        )


@router.patch(
    "/{exam_id}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def update_exam(
    exam_id: uuid.UUID = fastapi.Path(...),
    body: schemas.ExamPatch = fastapi.Body(...),
    settings: typings.Settings = fastapi_injector.Injected(typings.Settings),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
) -> schemas.ExamGet:
    """
    Patch exams.

    Handles requests related to updating a specific exam.

    :param exam_id: query param with exam identifier.
    :param uow_builder: implementation uow builder.
    :param settings: Settings port.
    :param storage: Storage port.
    :param body: exam creation body.
    """
    async with uow_builder() as uow:
        exam = await uow.exam_repository.get(exam_id=exam_id)
        if util.time_now() >= exam.start_date:
            raise errors.CantEditExam
        if (
            body.grade is not None
            and body.grade != exam.grade
            and not await uow.group_repository.has_groups_for_grade(body.grade)
        ):
            raise errors.GradeWithoutGroups()
        _ensure_valid_exam_dates(
            body.start_date or exam.start_date,
            body.end_date or exam.end_date,
        )
        materials_map: dict[uuid.UUID, models.ReferenceMaterial] = {}
        if body.questions is not None:
            materials_map = await _validate_questions_reference_materials(
                uow, body.questions, existing_questions=list(exam.questions)
            )
            await _replace_exam_questions(exam, body.questions, settings, storage)
        else:
            existing_ids = [
                q.reference_material_id
                for q in exam.questions
                if q.reference_material_id is not None
            ]
            if existing_ids:
                materials_map = await uow.reference_material_repository.get_many_by_ids(
                    existing_ids
                )
        if body.name is not None:
            exam.name = body.name
        if body.grade is not None:
            exam.grade = body.grade
        if body.start_date is not None:
            exam.start_date = body.start_date
        if body.end_date is not None:
            exam.end_date = body.end_date
        await uow.commit()

    return _build_exam_get_response(exam, materials_map)
