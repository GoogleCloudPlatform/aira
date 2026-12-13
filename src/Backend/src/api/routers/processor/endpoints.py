"""
Endpoints related to processing speech to text.
"""

import base64
import binascii
import datetime
import hmac
import logging
import os
import re
import typing
import urllib.parse
import uuid

import fastapi
import fastapi_injector
import pydantic
import sqlalchemy as sa
from opentelemetry import trace

from api import dependencies, errors, helpers, models, ports, typings
from api.adapters import sere
from api.domain.service import process_result
from api.helpers import auth, prompt_safety, util
from api.helpers import session_manager as sess_mg
from api.helpers.schemas import AnalyticalResult as UserResult
from api.routers.schemas import PubsubRequest

from . import schemas

router = fastapi.APIRouter(include_in_schema=False)

logger = logging.getLogger(__name__)
tracer = trace.get_tracer(__name__)


def calculate_user_rating(
    question_data: models.ExamUserQuestion,
    question_type: models.QuestionType,
    current_rating: models.UserRating,
    data_words: list[str],
) -> models.UserRating:
    """
    Calculate user rating based on answered question.
    """
    # ruff: noqa: PLR0911
    if current_rating == models.UserRating.FLUENT:
        return current_rating
    rating_intersection: set[models.UserRating] = {
        models.UserRating.READER,
        models.UserRating.NO_RATING,
    }
    match question_type:
        case models.QuestionType.PHRASES:
            qty_word = len(question_data.result)
            if qty_word > 65 and question_data.right_count / qty_word >= 0.9:
                return models.UserRating.FLUENT
            return current_rating
        case models.QuestionType.COMPLEX_WORDS:
            if question_data.right_count >= 6 and current_rating in rating_intersection:
                return models.UserRating.READER
            if (
                question_data.right_count > 0
                or current_rating == models.UserRating.READER
            ):
                return models.UserRating.PRE_READER_FOUR
            if current_rating == models.UserRating.NO_RATING:
                return models.UserRating.PRE_READER_ONE
            return current_rating
        case models.QuestionType.WORDS:
            if (
                question_data.right_count >= 11
                and current_rating in rating_intersection
            ):
                return models.UserRating.READER
            if question_data.right_count > 0:
                return models.UserRating.PRE_READER_FOUR
            return calculate_pre_reader_rating(question_data.result, data_words)
        case _:
            return current_rating


def calculate_pre_reader_rating(
    sentence: list[str], expected: list[str]
) -> models.UserRating:
    joined_sentence = "".join(sentence).lower()
    joined_expected = "".join(expected).lower()
    levenshtein_rating = levenshtein_distance(joined_sentence, joined_expected)
    max_len = max(len(joined_sentence), len(joined_expected))
    percentage = 100.0
    if max_len != 0:
        percentage = 1 - levenshtein_rating / max_len  # similarity [0,1]

    match util.check_spelling_or_syllables(sentence):
        case 1 if percentage >= 0.1:  # Silabou
            return models.UserRating.PRE_READER_THREE
        case -1 if percentage >= 0.05:  # Soletrou
            return models.UserRating.PRE_READER_TWO
    return models.UserRating.PRE_READER_ONE


def levenshtein_distance(string_one: str, string_two: str) -> int:
    """
    Checks the levenshtein distance between two strings
    For every insertion, deletion or substitution it adds 1 point
    0 points means string_one and string_two are the same string
    """
    if len(string_one) < len(string_two):
        return levenshtein_distance(string_two, string_one)

    if len(string_two) == 0:
        return len(string_one)

    previous_row = list(range(len(string_two) + 1))
    for i, char_one in enumerate(string_one):
        current_row = [i + 1]
        for j, char_two in enumerate(string_two):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (char_one != char_two)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row

    return previous_row[-1]


def levenshtein_distance_words(list_one: list[str], list_two: list[str]) -> int:
    """
    Checks the levenshtein distance between two lists of strings
    eg.: ["hello", "wonderful", "world"]  and ["hello", "darling"]
    returns 2 points (1 substitution and 1 deletion)
    """
    distances = [
        [0 for _ in range(len(list_two) + 1)] for _ in range(len(list_one) + 1)
    ]

    for i in range(len(list_one) + 1):
        distances[i][0] = i
    for j in range(len(list_two) + 1):
        distances[0][j] = j

    for i in range(1, len(list_one) + 1):
        for j in range(1, len(list_two) + 1):
            cost = 0 if list_one[i - 1] == list_two[j - 1] else 1
            distances[i][j] = min(
                distances[i - 1][j] + 1,
                distances[i][j - 1] + 1,
                distances[i - 1][j - 1] + cost,
            )

    return distances[-1][-1]


def chunk_list(
    lst: typing.Sequence[typing.Any], chunk_size: int
) -> typing.Iterator[typing.Sequence[typing.Any]]:
    for i in range(0, len(lst), chunk_size):
        yield lst[i : i + chunk_size]


_PROCESSABLE_EUQ_STATUSES: frozenset[models.ExamStatus] = frozenset(
    {models.ExamStatus.NOT_STARTED, models.ExamStatus.IN_PROGRESS}
)
_ALLOWED_GCS_HOSTS: frozenset[str] = frozenset(
    {"storage.googleapis.com", "storage.cloud.google.com"}
)
_SAFE_BUCKET_RE = re.compile(r"[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]", re.ASCII)
_SAFE_EXT_RE = re.compile(r"\.[A-Za-z0-9][A-Za-z0-9-]{0,15}", re.ASCII)
_ENCODED_TRAVERSAL_RE = re.compile(r"%(?:2[ef]|5c|00)", re.IGNORECASE)
_PubsubSchemaT = typing.TypeVar("_PubsubSchemaT", bound=pydantic.BaseModel)


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)


def _decode_pubsub_payload(
    body: PubsubRequest, schema_cls: type[_PubsubSchemaT]
) -> _PubsubSchemaT:
    try:
        decoded = base64.b64decode(body.message.data.decode("utf-8"), validate=True)
        return schema_cls.parse_raw(decoded)
    except (
        binascii.Error,
        UnicodeDecodeError,
        ValueError,
        pydantic.ValidationError,
    ) as exc:
        logger.warning("Rejected malformed Pub/Sub payload.")
        raise errors.InvalidField("data") from exc


def _extract_gcs_bucket_and_path(raw_audio: str, *, allow_https_url: bool) -> str:
    if (
        not raw_audio
        or raw_audio != raw_audio.strip()
        or _has_control_chars(raw_audio)
        or "\\" in raw_audio
        or "?" in raw_audio
        or "#" in raw_audio
    ):
        raise errors.InvalidField("audio")

    if allow_https_url:
        if _ENCODED_TRAVERSAL_RE.search(raw_audio):
            raise errors.InvalidField("audio")
        parsed = urllib.parse.urlsplit(raw_audio)
        if (
            parsed.scheme != "https"
            or parsed.netloc.lower() not in _ALLOWED_GCS_HOSTS
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or not parsed.path.startswith("/")
        ):
            raise errors.InvalidField("audio")
        return urllib.parse.unquote(parsed.path[1:])

    if "://" in raw_audio or raw_audio.startswith("/") or "%" in raw_audio:
        raise errors.InvalidField("audio")
    return raw_audio


def _validate_and_parse_gcs_audio(
    raw_audio: str,
    raw_expected_bucket: typing.Any,
    *,
    allow_https_url: bool,
) -> tuple[str, str, str]:
    """Validate audio URI against configured GCS bucket and return canonical parts."""
    expected_bucket = (
        raw_expected_bucket.strip() if isinstance(raw_expected_bucket, str) else ""
    )
    if not expected_bucket or not _SAFE_BUCKET_RE.fullmatch(expected_bucket):
        logger.error("GCS bucket_path setting is missing or invalid; failing closed.")
        raise errors.Forbidden()

    remainder = _extract_gcs_bucket_and_path(
        raw_audio, allow_https_url=allow_https_url
    )
    if "/" not in remainder:
        raise errors.InvalidField("audio")

    bucket, object_path = remainder.split("/", 1)
    if not hmac.compare_digest(bucket.encode("utf-8"), expected_bucket.encode("utf-8")):
        raise errors.InvalidField("audio")

    segments = object_path.split("/")
    if len(segments) < 2 or segments[0] == "import":
        raise errors.InvalidField("audio")
    if any(
        not seg
        or seg in {".", ".."}
        or seg.startswith("-")
        or "\\" in seg
        or _has_control_chars(seg)
        for seg in segments
    ):
        raise errors.InvalidField("audio")

    basename = segments[-1]
    if "." not in basename:
        raise errors.InvalidField("audio")
    ext = f".{basename.rsplit('.', 1)[1].lower()}"
    if not _SAFE_EXT_RE.fullmatch(ext):
        raise errors.InvalidField("audio")

    return expected_bucket, object_path, ext


async def _assert_pending_result(
    uow: ports.UnitOfWork, result_id: uuid.UUID
) -> models.ExamUserQuestion:
    """Load an ExamUserQuestion row and verify it is still pending processing."""
    try:
        user_question = await uow.result_repository.get(result_id)
    except errors.NotFound as exc:
        logger.warning(
            "Rejecting Pub/Sub message for unknown result_id.",
            extra={"result_id": str(result_id)},
        )
        raise errors.InvalidField("result_id") from exc

    if user_question.status not in _PROCESSABLE_EUQ_STATUSES:
        logger.warning(
            "Rejecting Pub/Sub message for already-finalized result_id.",
            extra={
                "result_id": str(result_id),
                "status": str(user_question.status),
            },
        )
        raise errors.InvalidField("result_id")

    return user_question


def _safe_remove_file(path: str | None) -> None:
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            logger.warning("Failed to clean up temporary audio file.")


async def _load_reference_material_text_for_grading(
    get_reference_material: ports.GetReferenceMaterial,
    question_type: models.QuestionType,
    reference_material_id: uuid.UUID | None,
) -> str | None:
    if (
        question_type != models.QuestionType.SPECIFIC_KNOWLEDGE
        or reference_material_id is None
    ):
        return None
    try:
        material_entry = await get_reference_material(reference_material_id)
        if (
            material_entry is not None
            and material_entry.material.status
            == models.ReferenceMaterialStatus.READY.value
            and material_entry.material.extracted_text
            and material_entry.material.extracted_text.strip()
        ):
            return material_entry.material.extracted_text
        logger.error(
            "Reference material %s is missing or unready during grading.",
            reference_material_id,
        )
    except Exception as exc:
        logger.error(
            "Failed loading reference material %s during grading (%s).",
            reference_material_id,
            type(exc).__name__,
        )
    return None


@router.post(
    "/_handle",
    response_model=None,
    dependencies=[fastapi.Security(auth.validate_pubsub_token)],
)
async def process(  # noqa: PLR0912, PLR0915
    request: fastapi.Request,
    body: PubsubRequest = fastapi.Body(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    settings: typings.Settings = fastapi_injector.Injected(typings.Settings),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    list_pending: ports.ListPendingQuestions = fastapi_injector.Injected(
        ports.ListPendingQuestions
    ),
    get_exam_user: ports.GetExamUserStatus = fastapi_injector.Injected(
        ports.GetExamUserStatus
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
    gen_ai: ports.GenAI = fastapi_injector.Injected(ports.GenAI),
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    get_pedagogical_rubric: ports.GetPedagogicalRubric = fastapi_injector.Injected(
        ports.GetPedagogicalRubric
    ),
    get_reference_material: ports.GetReferenceMaterial = fastapi_injector.Injected(
        ports.GetReferenceMaterial
    ),
) -> fastapi.Response:
    """
    Receive pubsub message.

    Handle request to receive and process the pubsub message and
    connect to speech to text and storage.

    :param body: parsed HTTP request body.
    :param settings: Settings port.
    :param storage: Storage port.

    :return: status_code indicating success or failure.
    """
    logger.info("Starting processing pubsub message.")
    data = _decode_pubsub_payload(body, schemas.PubsubDataReprocessed)
    bucket, object_path, ext = _validate_and_parse_gcs_audio(
        data.audio,
        settings.get("bucket_path"),
        allow_https_url=False,
    )
    file_data = f"{bucket}/{object_path}"

    # Verify result_id exists and is not finalized before incurring STT/Gemini cost.
    async with uow_builder() as uow:
        pending_euq = await _assert_pending_result(uow, data.result_id)
        target_exam_id = pending_euq.exam_id
        target_user_id = pending_euq.user_id
        authoritative_exam_grade = (
            pending_euq.exam.grade if pending_euq.exam is not None else None
        )
        authoritative_question = await uow.question_repository.get(
            pending_euq.question_id
        )
        authoritative_question_type = authoritative_question.type
        authoritative_question_text = authoritative_question.data
        authoritative_question_theme = authoritative_question.theme
        authoritative_reference_material_id = (
            authoritative_question.reference_material_id
        )

    authoritative_reference_material_text = (
        await _load_reference_material_text_for_grading(
            get_reference_material,
            authoritative_question_type,
            authoritative_reference_material_id,
        )
    )

    from api.domain.pedagogical_rubrics import (
        PedagogicalRubricData,
        SupportedLanguage,
        get_default_rubric,
    )

    platform_language = SupportedLanguage.PT_BR
    try:
        platform_language = await get_platform_language()
    except Exception:
        logger.warning("Failed to resolve platform language; falling back to pt-BR.")

    active_rubric: PedagogicalRubricData | None = None
    if authoritative_exam_grade is not None:
        try:
            active_rubric = await get_pedagogical_rubric(
                grade=authoritative_exam_grade,
                language=platform_language,
            )
        except Exception:
            logger.warning(
                "Failed to resolve pedagogical rubric; using built-in default."
            )
            active_rubric = get_default_rubric(
                authoritative_exam_grade,
                platform_language,
            )
    else:
        logger.warning(
            "Orphaned exam reference on result_id; proceeding without rubric.",
            extra={"result_id": str(data.result_id)},
        )

    logger.info("Start processing data", extra={"result_id": str(data.result_id)})
    version = "v2"
    model_type = "latest_long"
    if authoritative_question_type in {
        models.QuestionType.WORDS,
        models.QuestionType.COMPLEX_WORDS,
    }:
        upgrade_enabled = dependencies.is_gemini_4_upgrade_enabled(settings)
        default_chirp = "chirp_3" if upgrade_enabled else "chirp"
        model_type = settings.get("stt_chirp_model") or default_chirp
        version = "v2chirp"
    speech = dependencies.get_speech_to_text(
        version, settings, storage, language=platform_language.value
    )
    tts_words = await speech.process(
        phrases_id=data.phrase_set_id,
        path=f"gs://{file_data}",
        desired=f"{uuid.uuid4().hex}{ext}",
        words=data.words,
        duration=data.duration,
        sample_rate=data.sample_rate,
        channels=data.channels,
        model_type=model_type,
    )
    right_count = 0
    user_result = []
    ai_is_correct: bool | None = None
    ai_feedback: str | None = None

    match authoritative_question_type:
        case (
            models.QuestionType.UNDERSTANDING_CHECK
            | models.QuestionType.LOGICAL_SITUATIONS
            | models.QuestionType.SHORT_EXPLANATIONS
            | models.QuestionType.SPECIFIC_KNOWLEDGE
        ):
            if prompt_safety.detect_prompt_injection(tts_words):
                logger.warning(
                    "Blocked suspected prompt injection during audio evaluation.",
                    extra={"result_id": str(data.result_id)},
                )
                ai_is_correct = False
                ai_feedback = prompt_safety.get_injection_fallback(
                    platform_language.value
                )
            elif (
                authoritative_question_type == models.QuestionType.SPECIFIC_KNOWLEDGE
                and authoritative_reference_material_text is None
                and authoritative_question_theme is None
            ):
                logger.error(
                    "Skipping AI evaluation: no grounding material or legacy theme.",
                    extra={"result_id": str(data.result_id)},
                )
                ai_is_correct = None
                ai_feedback = prompt_safety.get_generic_evaluation_fallback(
                    platform_language.value
                )
            else:
                raw_is_correct, raw_feedback = gen_ai.evaluate_test(
                    authoritative_question_type,
                    authoritative_question_text,
                    tts_words,
                    question_theme=authoritative_question_theme,
                    reference_material_text=authoritative_reference_material_text,
                    rubric=active_rubric,
                    language=platform_language,
                )
                ai_is_correct, ai_feedback = prompt_safety.validate_evaluation_result(
                    authoritative_question_text,
                    tts_words,
                    raw_is_correct,
                    raw_feedback,
                    language=platform_language.value,
                )
            user_result = tts_words.split()
        case _:
            right_count, user_result = process_result.get_right_count_user_result(
                data.words,
                tts_words,
                authoritative_question_type,
                language=platform_language.value,
            )

    async with uow_builder() as uow:
        # Acquire row lock on ExamUser first to serialize per-student exam updates.
        stmt_lock = (
            sa.select(models.ExamUser)
            .where(models.ExamUser.exam_id == target_exam_id)
            .where(models.ExamUser.user_id == target_user_id)
            .with_for_update()
        )
        lock_result = await uow._session.execute(stmt_lock)
        exam_user = lock_result.unique().scalars().one_or_none()

        if not exam_user:
            logger.warning(
                "Exam user not found", extra={"result_id": str(data.result_id)}
            )
            return fastapi.Response(status_code=200)

        # Lock the ExamUserQuestion row (without outer joins) and re-check status.
        stmt_lock_euq = (
            sa.select(models.ExamUserQuestion.status)
            .where(models.ExamUserQuestion.id == data.result_id)
            .with_for_update()
        )
        locked_status = (await uow._session.execute(stmt_lock_euq)).scalar_one_or_none()
        if locked_status not in _PROCESSABLE_EUQ_STATUSES:
            logger.warning(
                "Rejecting concurrent or stale Pub/Sub update for result_id.",
                extra={"result_id": str(data.result_id)},
            )
            raise errors.InvalidField("result_id")

        user_question = await _assert_pending_result(uow, data.result_id)
        user_question.ai_feedback = ai_feedback
        user_question.ai_is_correct = ai_is_correct
        user_question.result = user_result
        user_question.right_count = right_count
        user_question.status = models.ExamStatus.FINISHED
        user_question.audio_url = f"https://storage.cloud.google.com/{file_data}"
        len_result = len(user_question.result)
        user_question.user_accuracy = (
            user_question.right_count / len_result if len_result else 0.0
        )
        user_question.total_accuracy = (
            user_question.right_count / len(data.words) if data.words else 0.0
        )

        # Query pending questions using UOW's transaction session to see status updates
        Question = models.Question
        Euq = models.ExamUserQuestion
        grade_mapping_case = sa.case(
            {member.name: member.value for member in models.Grades},
            value=sa.cast(models.Exam.grade, sa.String),
        )
        stmt_pending = (
            sa.select(Question)
            .join(models.Exam, models.Exam.id == Question.exam_id)
            .join(models.Group, models.Group.id == user_question.group_id)
            .join(
                models.Series,
                sa.and_(
                    models.Series.id == models.Group.series_id,
                    models.Series.name == grade_mapping_case,
                ),
            )
            .outerjoin(
                Euq,
                sa.and_(
                    Euq.question_id == Question.id,
                    Euq.user_id == user_question.user_id,
                    Euq.exam_id == user_question.exam_id,
                ),
            )
            .where(
                sa.or_(Euq.user_id.is_(None), Euq.status != models.ExamStatus.FINISHED)
            )
            .where(Question.exam_id == user_question.exam_id)
            .where(models.Group.id == user_question.group_id)
        )
        pending_result = await uow._session.execute(stmt_pending)
        question_list = list(pending_result.scalars().unique())

        if len(question_list) == 0 and exam_user.status != models.ExamStatus.FINISHED:
            exam_user.status = models.ExamStatus.FINISHED

        question = await uow.question_repository.get(user_question.question_id)
        user_rating = calculate_user_rating(
            user_question, question.type, exam_user.user_rating, data.words
        )
        exam_user.user_rating = user_rating

        is_ai_evaluated = question.type in {
            models.QuestionType.UNDERSTANDING_CHECK,
            models.QuestionType.LOGICAL_SITUATIONS,
            models.QuestionType.SHORT_EXPLANATIONS,
            models.QuestionType.SPECIFIC_KNOWLEDGE,
        }
        bq_question_amount_words = (
            (1 if ai_is_correct is not None else 0)
            if is_ai_evaluated
            else len(data.words)
        )
        bq_response_amount_hits = (
            (1 if ai_is_correct is True else 0)
            if is_ai_evaluated
            else user_question.right_count
        )
        now_ts = helpers.time_now()
        result_data = UserResult(
            school_uuid=user_question.organization_id,
            class_grade=user_question.group.series.name,
            class_name=user_question.group.name,
            class_uuid=user_question.group_id,
            exam_end_date=user_question.exam.end_date,
            exam_start_date=user_question.exam.start_date,
            exam_grade=user_question.group.series.name,
            exam_name=user_question.exam.name,
            exam_uuid=user_question.exam_id,
            question_amount_words=bq_question_amount_words,
            question_uuid=user_question.question_id,
            question_words=data.words,
            response_amount_hits=bq_response_amount_hits,
            response_timestamp=now_ts,
            response_words=user_question.result,
            school_city=user_question.organization.city,
            school_name=user_question.organization.name,
            school_region=user_question.organization.region,
            school_state=user_question.organization.state,
            student_name=user_question.user.name,
            student_uuid=user_question.user_id,
            student_customer_id=user_question.user.customer_id,
            user_rating=user_rating,
            result_uuid=user_question.id,
            question_type=question.type.value,
            question_name=question.name,
            ai_is_correct=user_question.ai_is_correct,
            ai_feedback=user_question.ai_feedback,
            user_accuracy=user_question.user_accuracy,
            total_accuracy=user_question.total_accuracy,
            exam_user_status=exam_user.status.value,
            synced_at=now_ts,
        )
        await uow.commit()

    try:
        if err := await analytical.save(result_data):
            logger.warning(
                "Could not save to bigquery.",
                extra={"result_id": str(data.result_id), "errors": err},
            )
    except Exception:
        logger.warning(
            "Exception saving processed result to bigquery.",
            extra={"result_id": str(data.result_id)},
            exc_info=True,
        )
    return fastapi.Response(status_code=200)


@router.post(
    "/convert/_handle",
    response_model=None,
    dependencies=[fastapi.Security(auth.validate_pubsub_token)],
)
async def convert_audio_type(
    request: fastapi.Request,
    body: PubsubRequest = fastapi.Body(...),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    publisher: ports.MessagePublisher = fastapi_injector.Injected(
        ports.MessagePublisher
    ),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    settings: typings.Settings = fastapi_injector.Injected(typings.Settings),
) -> fastapi.Response:
    """
    Receive pubsub message.

    Handle request to receive and process the pubsub message and
    connect to speech to text and storage.

    :param body: parsed HTTP request body.
    :param speech: speech instance.
    :param storage: storage instance.

    :return: status_code indicating success or failure.
    """
    data = _decode_pubsub_payload(body, schemas.PubsubData)
    logger.debug("Starting audio conversion.", extra={"result_id": str(data.result_id)})
    bucket, file_path, ext = _validate_and_parse_gcs_audio(
        data.audio,
        settings.get("bucket_path"),
        allow_https_url=True,
    )
    async with uow_builder() as uow:
        await _assert_pending_result(uow, data.result_id)

    if not await storage.get_blob_size(file_path):
        logger.warning("File with 0 bytes.", extra={"result_id": str(data.result_id)})
        return fastapi.Response(status_code=200)
    content_type = await storage.get_blob_content_type(file_path)
    sample_rate = channels = None

    local_stem = uuid.uuid4().hex
    safe_local_name = f"{local_stem}{ext}"
    canonical_ref = f"{bucket}/{file_path}"
    download_path: str | None = None
    new_name: str | None = None
    try:
        download_path = await storage.download(
            f"gs://{canonical_ref}", safe_local_name
        )
        metadata = helpers.util.get_file_metadata(download_path)
        if content_type not in {"audio/wav", "audio/x-wav"}:
            logger.debug(
                "Audio needs to be converted.",
                extra={"result_id": str(data.result_id)},
            )
            new_name = os.path.join(
                os.path.dirname(download_path), f"{local_stem}.wav"
            )
            helpers.util.convert_audio(
                download_path, new_name, settings.get("env") == "prod"
            )
            metadata = helpers.util.get_file_metadata(new_name)
            canonical_ref = await storage.upload_by_file(
                file_path.rsplit(".", 1)[0] + ".wav", new_name
            )
    finally:
        _safe_remove_file(download_path)
        _safe_remove_file(new_name)

    sample_str: str | None = metadata.get("sample_rate")
    sample_rate = int(sample_str) if sample_str else None

    channels_str: str | None = metadata.get("channels")
    channels = int(channels_str) if channels_str else None
    duration = int(metadata.get("duration", 61))
    await publisher.publish(
        schemas.ReprocessedMessage(
            result_id=data.result_id,
            phrase_set_id=data.phrase_set_id,
            audio=canonical_ref,
            duration=duration,
            words=[word.strip() for word in data.words if word.strip()],
            sample_rate=sample_rate,
            channels=channels,
            question_type=data.question_type,
            question_theme=data.question_theme,
        )
    )
    return fastapi.Response(status_code=200)


@router.post(
    "/generate_words", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])]
)
async def generate_words(
    gen_ai: ports.GenAI = fastapi_injector.Injected(ports.GenAI),
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    get_pedagogical_rubric: ports.GetPedagogicalRubric = fastapi_injector.Injected(
        ports.GetPedagogicalRubric
    ),
    body: schemas.GenerateWord = fastapi.Body(...),
) -> schemas.GeneratedWords:
    if body.question_type not in {
        models.QuestionType.COMPLEX_WORDS,
        models.QuestionType.WORDS,
    }:
        raise errors.InvalidField("question_type")
    language = await get_platform_language()
    rubric = await get_pedagogical_rubric(grade=body.grade, language=language)
    list_words = gen_ai.generate_words(
        body.qty_words,
        body.question_type,
        body.words,
        rubric=rubric,
        language=language,
    )
    return schemas.GeneratedWords(
        words=list_words,
    )


@router.post(
    "/generate_multiple_choice",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def generate_multiple_choice(
    gen_ai: ports.GenAI = fastapi_injector.Injected(ports.GenAI),
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    get_pedagogical_rubric: ports.GetPedagogicalRubric = fastapi_injector.Injected(
        ports.GetPedagogicalRubric
    ),
    body: schemas.GenerateMultipleChoice = fastapi.Body(...),
) -> schemas.GeneratedMultipleChoice:
    if not (
        (body.user_input and body.user_input.strip())
        or (body.text_data and body.text_data.strip())
    ):
        raise fastapi.HTTPException(
            status_code=400,
            detail="Invalid user_input and text_data.",
        )
    language = await get_platform_language()
    rubric = await get_pedagogical_rubric(grade=body.grade, language=language)
    question_info = gen_ai.generate_multiple_choice(
        body.qty_options,
        body.text_data,
        body.user_input,
        body.block_questions,
        rubric=rubric,
        language=language,
    )
    return schemas.GeneratedMultipleChoice(
        question=question_info["question"],
        answers=question_info["answers"],
    )


@router.get(
    "/generate_text", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])]
)
async def generate_text(
    gen_ai: ports.GenAI = fastapi_injector.Injected(ports.GenAI),
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    get_pedagogical_rubric: ports.GetPedagogicalRubric = fastapi_injector.Injected(
        ports.GetPedagogicalRubric
    ),
    grade: models.Grades = fastapi.Query(
        ...,
        description="Target school grade for calibrating text complexity",
    ),
    subject: str = fastapi.Query(
        default="",
        max_length=500,
        description="Optional subject for text generation",
    ),
) -> fastapi.Response:
    language = await get_platform_language()
    rubric = await get_pedagogical_rubric(grade=grade, language=language)
    return fastapi.Response(
        status_code=200,
        content=gen_ai.generate_text(subject, rubric=rubric, language=language),
        media_type="text/plain",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.post(
    "/generate_question",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def generate_question(
    gen_ai: ports.GenAI = fastapi_injector.Injected(ports.GenAI),
    get_platform_language: ports.GetPlatformLanguage = fastapi_injector.Injected(
        ports.GetPlatformLanguage
    ),
    get_pedagogical_rubric: ports.GetPedagogicalRubric = fastapi_injector.Injected(
        ports.GetPedagogicalRubric
    ),
    get_reference_material: ports.GetReferenceMaterial = fastapi_injector.Injected(
        ports.GetReferenceMaterial
    ),
    body: schemas.GenerateQuestion = fastapi.Body(...),
) -> schemas.GeneratedQuestion:
    reference_material_text: str | None = None
    if (
        body.question_type != models.QuestionType.SPECIFIC_KNOWLEDGE
        and body.reference_material_id is not None
    ):
        raise errors.ReferenceMaterialInvalidForQuestionType()
    if body.question_type == models.QuestionType.SPECIFIC_KNOWLEDGE:
        if body.reference_material_id is not None:
            entry = await get_reference_material(body.reference_material_id)
            if entry is None:
                raise errors.ReferenceMaterialNotFound()
            if (
                entry.material.status != models.ReferenceMaterialStatus.READY.value
                or not entry.material.extracted_text
                or not entry.material.extracted_text.strip()
            ):
                raise errors.ReferenceMaterialNotReady()
            reference_material_text = entry.material.extracted_text
        elif body.question_theme is None:
            raise errors.ReferenceMaterialRequired()

    if not (
        (body.user_input and body.user_input.strip())
        or body.question_theme
        or body.reference_material_id
        or (body.text_data and body.text_data.strip())
    ):
        raise fastapi.HTTPException(
            status_code=400,
            detail="Invalid user_input and text_data.",
        )
    language = await get_platform_language()
    rubric = await get_pedagogical_rubric(grade=body.grade, language=language)
    return schemas.GeneratedQuestion(
        question=gen_ai.generate_question(
            body.question_type,
            None
            if body.question_type == models.QuestionType.SPECIFIC_KNOWLEDGE
            else body.text_data,
            body.user_input,
            body.block_questions,
            None if reference_material_text is not None else body.question_theme,
            reference_material_text=reference_material_text,
            rubric=rubric,
            language=language,
        ),
    )


@router.get(
    "/sync",
    dependencies=[fastapi.Security(auth.validate_scheduler_token)],
)
async def sync_database(  # noqa: PLR0912, PLR0915
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    sere_api: sere.SereApi = fastapi_injector.Injected(sere.SereApi),
) -> fastapi.Response:
    logger.info("Starting sync database.")
    async with uow_builder() as uow:
        student_role = await uow.role_repository.get(name="user")
        professor_role = await uow.role_repository.get(name="professor")
        # Organization logic
        updated_organizations: dict[str, models.Organization] = {}
        logger.info("Start org endpoint call.")
        organizations = await sere_api.list_organization()
        logger.info("Finished org endpoint call.")
        org_cid_list = [str(org.get("codMec")) for org in organizations]
        cached_orgs = await uow.organization_repository.list(customer_ids=org_cid_list)
        for organization in organizations:
            sync_org = typings.CreateOrUpdateOrganization(
                customer_id=str(organization.get("codMec")),
                name=str(organization.get("descEscola")),
                region=str(organization.get("descNre")),
                city=str(organization.get("descMun")),
                state="PR",
            )
            updated_org = await uow.organization_repository.create_or_update(
                sync_org, cached_orgs
            )
            if updated_org:
                updated_organizations[str(updated_org.customer_id)] = updated_org

        del organizations, organization, org_cid_list, cached_orgs
        logger.info("Finished org import.")
        # Group logic
        # Nossa referencia de código de seriação, que garante que são turmas
        # do segundo ano são esses: 1211, 988, 356, 1441, 1430, 351, 993
        second_grade_codes = {1211, 988, 356, 1441, 1430, 351, 993}
        updated_groups: dict[str, models.Group] = {}
        logger.info("Start group endpoint call.")
        groups = await sere_api.list_group()
        logger.info("Finished group endpoint call.")
        group_cid_list = [str(group.get("codTurma")) for group in groups]
        cached_groups = await uow.group_repository.list(customer_ids=group_cid_list)
        shift_mapping = {
            "Manhã": models.Shifts.MORNING,
            "Tarde": models.Shifts.AFTERNOON,
            "Noite": models.Shifts.EVENING,
            "Integral": models.Shifts.ALLDAY,
        }
        for group in groups:
            if group.get("codSeriacao") not in second_grade_codes:
                continue
            desc_seriacao = str(group.get("descSeriacao")).strip()
            desc_turma = str(group.get("descTurma")).strip()
            desc_turno = shift_mapping[str(group.get("descTurno")).strip()]
            group_name = f"{desc_seriacao} - {desc_turma} - {desc_turno}"
            sync_group = typings.CreateOrUpdateGroup(
                name=group_name,
                customer_id=str(group.get("codTurma")),
                grade=models.Grades.SECOND_FUND,
                shift=desc_turno,
            )
            updated_group = await uow.group_repository.create_or_update(
                sync_group,
                str(group.get("codMec")),
                updated_organizations,
                cached_groups,
            )
            if updated_group:
                updated_groups[str(updated_group.customer_id)] = updated_group

        del groups, group, cached_groups, group_cid_list
        logger.info("Finished group import.")
        # Student logic
        logger.info("Starting student endpoint paginated call.")
        uow._session.autoflush = False
        processed_users = []
        for nre in range(1, 33):
            logger.info(f"Page {nre}/33")
            students = await sere_api.list_student_paginated(nre)
            student_cid_list = [str(student.get("cgm")) for student in students]
            cached_users = await uow.user_repository.list(customer_ids=student_cid_list)
            for student in students:
                student_user = typings.CreateOrUpdateUser(
                    external_id=None,
                    name=student.get("nome"),
                    email_address=f"{student.get('cgm')}@example.com",
                    customer_id=student.get("cgm"),
                    type=models.UserType.PASSWORD,
                    role_id=student_role.id,
                    region=None,
                    state=None,
                    orgs_customer_id=None,
                    groups_customer_id=None,
                )
                if student.get("cgm") in processed_users:
                    continue
                processed_users.append(student.get("cgm"))
                await uow.user_repository.create_or_update_student(
                    student_user,
                    str(student.get("codTurma")),
                    updated_groups,
                    cached_users,
                )
            del students, student, cached_users, student_cid_list
        del processed_users
        logger.info("Finished student import.")
        # Professor logic
        logger.info("Start professor endpoint call.")
        professors = await sere_api.list_professor()
        logger.info("Finished professor endpoint call.")
        to_be_processed: dict[str, typings.CreateOrUpdateUser] = {}
        for professor in professors:
            if not professor.get("nomeProfessor") or not professor.get(
                "emailProfessor"
            ):
                continue
            if professor["cpfProfessor"] not in to_be_processed:
                professor_user = typings.CreateOrUpdateUser(
                    external_id=None,
                    name=str(professor.get("nomeProfessor")),
                    email_address=professor.get(
                        "emailProfessor", f"{uuid.uuid4()}@example.com"
                    ),
                    customer_id=professor.get("cpfProfessor"),
                    type=models.UserType.PASSWORD,
                    role_id=professor_role.id,
                    region=None,
                    state=None,
                    groups_customer_id=[str(professor.get("codTurma"))],
                    orgs_customer_id=[str(professor.get("codMec"))],
                )
                to_be_processed[professor["cpfProfessor"]] = professor_user
            else:
                cur_prof_schema = to_be_processed[professor["cpfProfessor"]]
                assert cur_prof_schema.groups_customer_id is not None
                assert cur_prof_schema.orgs_customer_id is not None
                if (
                    professor.get("codTurma")
                    and str(professor["codTurma"])
                    not in cur_prof_schema.groups_customer_id
                ):
                    cur_prof_schema.groups_customer_id.append(
                        str(professor["codTurma"])
                    )
                if (
                    professor.get("codMec")
                    and str(professor["codMec"]) not in cur_prof_schema.orgs_customer_id
                ):
                    cur_prof_schema.orgs_customer_id.append(str(professor["codMec"]))
        del professors, professor
        cached_profs = await uow.user_repository.list(
            customer_ids=list(to_be_processed.keys())
        )
        for prof in to_be_processed.values():
            await uow.user_repository.create_or_update_professor(
                prof,
                prof.groups_customer_id or [],
                prof.orgs_customer_id or [],
                updated_organizations,
                updated_groups,
                cached_profs,
            )
        del (
            prof,
            to_be_processed,
            updated_organizations,
            updated_groups,
            cached_profs,
        )
        logger.info("Finished professor import.")
        await uow.commit()
    logger.info("Sync finished.")
    return fastapi.Response(status_code=200)


@router.post(
    "/signed",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["user", "user.impersonate", "admin"])
    ],
)
async def create_signed_url(
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    body: (
        schemas.CreateUserSignedRequest | schemas.CreateImportSignedRequest
    ) = fastapi.Body(...),
    list_personifiable: ports.ListPersonifiableUsers = fastapi_injector.Injected(
        ports.ListPersonifiableUsers
    ),
) -> schemas.SignedUrl:
    """
    Creates a signed url.

    Creates a Signed URL for the frontend to upload a file.

    :param body: parsed HTTP request body.
    :param storage: storage instance.
    :param session_manager: session manager instance.

    :return: signed_url.
    """
    session = await session_manager.get_current_session()
    user = session.user
    match body:
        case schemas.CreateUserSignedRequest() if (
            "user" in user.role.scopes or "user.impersonate" in user.role.scopes
        ):
            if (
                not isinstance(body.file_type, schemas.AudioFileType)
                or not isinstance(body.mimetype, schemas.AudioMimeType)
                or body.mimetype
                not in schemas.ALLOWED_AUDIO_MIME_TYPES.get(
                    body.file_type, frozenset()
                )
            ):
                raise errors.InvalidField("file_type")
            user_id = body.user_id
            if "user.impersonate" in user.role.scopes:
                impersonate_list = await list_personifiable(
                    groups=[group.id for group in session.user.groups]
                )
                if not (
                    user_tb_imp := next(
                        (
                            user_imp
                            for user_imp in impersonate_list
                            if user_imp.id == user_id
                        ),
                        None,
                    )
                ):
                    raise errors.Forbidden()
                group_id = user_tb_imp.group_id
                organization_id = user_tb_imp.organization_id
            else:
                if session.user_id != user_id or not user.groups:
                    raise errors.Forbidden()
                group = user.groups[0]
                group_id = group.id
                organization_id = group.organization_id
            file_path = (
                f"{organization_id}/{group_id}/{body.exam_id}"
                f"|{body.question_id}|{user_id}.{body.file_type.value}"
            )
            mimetype = body.mimetype.value
        case schemas.CreateImportSignedRequest() if "admin" in user.role.scopes:
            if (
                not isinstance(body.file_type, schemas.ImportFileType)
                or not isinstance(body.mimetype, schemas.ImportMimeType)
                or body.mimetype
                not in schemas.ALLOWED_IMPORT_MIME_TYPES.get(
                    body.file_type, frozenset()
                )
            ):
                raise errors.InvalidField("file_type")
            current_date = datetime.datetime.now().strftime("%Y%m%d")
            file_path = (
                f"import/{body.type.value}"
                f"/{current_date}|{uuid.uuid4().hex}.{body.file_type.value}"
            )
            mimetype = body.mimetype.value
        case _:
            raise errors.Forbidden()
    signed_url = await storage.generate_signed_url(file_path, mimetype)
    return schemas.SignedUrl(signed_url=signed_url)
