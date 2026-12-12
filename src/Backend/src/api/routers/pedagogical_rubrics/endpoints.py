"""Admin CRUD endpoints for pedagogical rubrics and platform language settings."""

from __future__ import annotations

import logging

import fastapi
import fastapi_injector

from api import models, ports
from api.domain.pedagogical_rubrics import (
    PedagogicalRubricData,
    SupportedLanguage,
    get_default_rubric,
)
from api.helpers import auth
from api.helpers import schemas as helper_schemas

from . import schemas

logger = logging.getLogger(__name__)

router = fastapi.APIRouter(tags=["pedagogical-rubrics"])


# Source: https://fastapi.tiangolo.com/tutorial/path-params/#order-matters
# Static /settings routes MUST be declared before dynamic /{grade} routes.
@router.get(
    "/settings",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.PlatformLanguageGet,
)
async def get_settings(
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
) -> schemas.PlatformLanguageGet:
    language, updated_at = await get_platform_language.get_with_metadata()
    return schemas.PlatformLanguageGet(
        default_language=language,
        updated_at=updated_at,
    )


@router.put(
    "/settings",
    response_model=schemas.PlatformLanguageGet,
)
async def update_settings(
    token_data: helper_schemas.TokenData = fastapi.Security(
        auth.get_token, scopes=["admin"]
    ),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    body: schemas.PlatformLanguageUpdate = fastapi.Body(...),
) -> schemas.PlatformLanguageGet:
    async with uow_builder() as uow:
        language, updated_at = (
            await uow.platform_settings_repository.set_default_language(
                body.default_language
            )
        )
        await uow.commit()
    logger.info(
        "Updated platform default language.",
        extra={
            "language": language.value,
            "action": "update_default_language",
            "actor_session_id": token_data.sub.split(":")[0],
        },
    )
    return schemas.PlatformLanguageGet(
        default_language=language,
        updated_at=updated_at,
    )


@router.get(
    "",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.PedagogicalRubricList,
)
async def list_rubrics(
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    list_rubrics_query: ports.ListPedagogicalRubrics = fastapi_injector.Injected(
        ports.ListPedagogicalRubrics
    ),
    language: SupportedLanguage | None = fastapi.Query(default=None),
) -> schemas.PedagogicalRubricList:
    default_language = await get_platform_language()
    effective_language = language or default_language
    items = await list_rubrics_query(effective_language)
    return schemas.PedagogicalRubricList(
        language=effective_language,
        default_language=default_language,
        items=[schemas.PedagogicalRubricGet.from_domain(item) for item in items],
    )


@router.get(
    "/{grade}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
    response_model=schemas.PedagogicalRubricGet,
)
async def get_rubric(
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    get_rubric_query: ports.GetPedagogicalRubric = fastapi_injector.Injected(
        ports.GetPedagogicalRubric
    ),
    grade: models.Grades = fastapi.Path(...),
    language: SupportedLanguage | None = fastapi.Query(default=None),
) -> schemas.PedagogicalRubricGet:
    effective_language = language or await get_platform_language()
    rubric = await get_rubric_query(grade=grade, language=effective_language)
    return schemas.PedagogicalRubricGet.from_domain(rubric)


@router.put(
    "/{grade}",
    response_model=schemas.PedagogicalRubricGet,
)
async def upsert_rubric(
    token_data: helper_schemas.TokenData = fastapi.Security(
        auth.get_token, scopes=["admin"]
    ),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    grade: models.Grades = fastapi.Path(...),
    body: schemas.PedagogicalRubricUpsert = fastapi.Body(...),
) -> schemas.PedagogicalRubricGet:
    rubric_data = PedagogicalRubricData(
        grade=grade,
        language=body.language,
        curriculum_reference=body.curriculum_reference,
        age_range=body.age_range,
        reading_stage=body.reading_stage,
        words_guidelines=body.words_guidelines,
        complex_words_guidelines=body.complex_words_guidelines,
        text_guidelines=body.text_guidelines,
        target_text_word_count_min=body.target_text_word_count_min,
        target_text_word_count_max=body.target_text_word_count_max,
        question_guidelines=body.question_guidelines,
        evaluation_and_feedback_guidelines=body.evaluation_and_feedback_guidelines,
        is_customized=True,
        updated_at=None,
    )
    async with uow_builder() as uow:
        saved = await uow.pedagogical_rubric_repository.upsert(rubric_data)
        await uow.commit()
    logger.info(
        "Upserted custom pedagogical rubric.",
        extra={
            "grade": grade.value,
            "language": body.language.value,
            "action": "upsert_rubric",
            "actor_session_id": token_data.sub.split(":")[0],
        },
    )
    return schemas.PedagogicalRubricGet.from_domain(saved)


@router.delete(
    "/{grade}",
    response_model=schemas.PedagogicalRubricGet,
)
async def reset_rubric(
    token_data: helper_schemas.TokenData = fastapi.Security(
        auth.get_token, scopes=["admin"]
    ),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    grade: models.Grades = fastapi.Path(...),
    language: SupportedLanguage = fastapi.Query(...),
) -> schemas.PedagogicalRubricGet:
    async with uow_builder() as uow:
        await uow.pedagogical_rubric_repository.delete(grade=grade, language=language)
        await uow.commit()
    logger.info(
        "Reset pedagogical rubric to built-in default.",
        extra={
            "grade": grade.value,
            "language": language.value,
            "action": "reset_rubric",
            "actor_session_id": token_data.sub.split(":")[0],
        },
    )
    return schemas.PedagogicalRubricGet.from_domain(get_default_rubric(grade, language))
