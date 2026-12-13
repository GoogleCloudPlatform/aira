"""
Module containing known errors.
"""

import typing


class BaseError(Exception):
    """
    Base error for custom exceptions.
    """

    output: dict[str, typing.Any]
    headers: dict[str, str] | None = None


class NotFound(BaseError):
    """
    Error to be returned when a resource is not found.
    """

    def __init__(self, entity: str | None = None) -> None:
        self.output = {
            "status_code": 404,
            "message": (
                "The entity was not found."
                if not entity
                else f"The entity {entity.capitalize()} was not found."
            ),
            "code": "not_found" if not entity else f"{entity}_not_found",
        }


class NotSupported(BaseError):
    """
    Error to be returned when this type is not supported.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 400,
            "message": "This extension is not supported.",
            "code": "not_supported",
        }


class InvalidResetUrl(BaseError):
    """
    Error to be returned when this type is not supported.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 400,
            "message": "This is an invalid reset link.",
            "code": "invalid_reset_link",
        }


class CantDeleteYourself(BaseError):
    """
    Error to be returned when a user tries to delete himself.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 400,
            "message": "You can't delete your own user.",
            "code": "cant_delete_user",
        }


class CantDelete(BaseError):
    """
    Error to be returned when a user tries to delete
    a resource related to other existant resources.
    """

    def __init__(self, resource: str, conencted_with: str) -> None:
        self.output = {
            "status_code": 400,
            "message": (
                f"You can't delete {resource} due to "
                f"being connected with {conencted_with}."
            ),
            "code": "cant_delete_resource",
        }


class NotPending(BaseError):
    """
    Error to be returned when a resource is not found.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 404,
            "message": "Exam/Question not pending or doesn't exist.",
            "code": "exam_or_question_doesnt_exist",
        }


class AlreadyExists(BaseError):
    """
    Error to be returned when a resource already exists.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 409,
            "message": "The entity already exists.",
            "code": "already_exists",
        }


class TokenExpired(BaseError):
    """
    Expired token.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 401,
            "message": "The token is expired and/or invalid.",
            "code": "token_expired_or_invalid",
        }


class SessionExpired(BaseError):
    """
    Expired token.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 401,
            "message": "The session is expired.",
            "code": "session_expired",
        }


class FieldNotNullable(BaseError):
    """
    Field cannot be null.
    """

    def __init__(self, field: str | None = None) -> None:
        self.output = {
            "status_code": 422,
            "message": (
                "One or more fields sent are null and aren't nullable."
                if not field
                else f"The field {field} cannot be null."
            ),
            "code": "field_not_nullable",
        }


class FieldShouldBeLenghtier(BaseError):
    """
    Field cannot be null.
    """

    def __init__(self, field: str, min_length: int) -> None:
        self.output = {
            "status_code": 422,
            "message": (
                f"The field {field} should be at least {min_length} characters long."
            ),
            "code": "field_should_be_lenghtier",
        }


class InvalidGroupOrg(BaseError):
    """
    Field cannot be null.
    """

    def __init__(self, field: str) -> None:
        self.output = {
            "status_code": 422,
            "message": f"This kind of user can only have 1, and only 1, {field}.",
            "code": "invalid_group_org",
        }


class InvalidModelId(BaseError):
    """
    Field cannot be null.
    """

    def __init__(self, model: str) -> None:
        self.output = {
            "status_code": 400,
            "message": f"Invalid identifier for {model}.",
            "code": f"invalid_{model}_id",
        }


class InvalidChosenGroup(BaseError):
    """
    Field cannot be null.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 422,
            "message": (
                "The chosen groups must be related with the chosen organizations."
            ),
            "code": "invalid_chosen_group",
        }


class InvalidField(BaseError):
    """
    Field filled with invalid data.
    """

    def __init__(self, field: str | None = None) -> None:
        self.output = {
            "status_code": 422,
            "message": (
                "One or more fields sent are invalids."
                if not field
                else f"The field {field} is invalid."
            ),
            "code": "invalid_field",
        }


class InvalidCredentials(BaseError):
    """
    Invalid credentials.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 401,
            "message": "Your email and/or password are invalid.",
            "code": "email_or_password_invalid",
        }


class Forbidden(BaseError):
    """
    Invalid credentials.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 403,
            "message": "You don't have permission to perform this action.",
            "code": "forbidden",
        }


class GroupValidationError(BaseError):
    """
    Error to be returned when a default user doesn't have group.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 400,
            "message": "The user must have a group.",
            "code": "user_must_have_a_group",
        }


class StartDateError(BaseError):
    """
    Error raised when start date is before end date.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 400,
            "message": "Start date must be before the end date.",
            "code": "start_date_error",
        }


class CantEditExam(BaseError):
    """
    Error raised when editing an exam that is already in progress.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 400,
            "message": "Can't edit exam after start date.",
            "code": "cant_edit_after_start_date",
        }


class GradeWithoutGroups(BaseError):
    """
    Error raised when creating or changing an exam to a grade without classes.
    """

    def __init__(self) -> None:
        self.output = {
            "status_code": 422,
            "message": "There are no classes associated with the selected grade.",
            "code": "grade_without_groups",
        }


class ReferenceMaterialNotFound(BaseError):
    """Error raised when a reference material does not exist."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 404,
            "message": "Reference material was not found.",
            "code": "reference_material_not_found",
        }


class ReferenceMaterialRequired(BaseError):
    """Error raised when a Specific Knowledge question lacks a reference material."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 422,
            "message": "A ready reference material is required for Specific Knowledge questions.",
            "code": "reference_material_required",
        }


class ReferenceMaterialNotReady(BaseError):
    """Error raised when a referenced material is not yet ready."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 422,
            "message": "The selected reference material is not ready yet.",
            "code": "reference_material_not_ready",
        }


class ReferenceMaterialArchived(BaseError):
    """Error raised when attaching an archived reference material to a new question."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 422,
            "message": "Archived reference materials cannot be attached to new questions.",
            "code": "reference_material_archived",
        }


class ReferenceMaterialInUse(BaseError):
    """Error raised when hard-deleting a material still referenced by questions."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 409,
            "message": (
                "This reference material is used by existing assessments and cannot "
                "be deleted. Archive it instead."
            ),
            "code": "reference_material_in_use",
        }


class ReferenceMaterialLocked(BaseError):
    """Error raised when editing content of a material used by a started exam."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 409,
            "message": (
                "Content cannot be edited because a referencing assessment has "
                "already started."
            ),
            "code": "reference_material_locked",
        }


class ReferenceMaterialInvalidForQuestionType(BaseError):
    """Error raised when attaching a reference material to a non-Specific Knowledge question."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 422,
            "message": "Reference materials can only be attached to Specific Knowledge questions.",
            "code": "reference_material_invalid_for_question_type",
        }


class UnsupportedReferenceMaterialFormat(BaseError):
    """Error raised when uploading an unsupported file extension or MIME type."""

    def __init__(self, detail: str | None = None) -> None:
        self.output = {
            "status_code": 400,
            "message": detail or "Unsupported reference material file format.",
            "code": "unsupported_reference_material_format",
        }


class ReferenceMaterialTooLarge(BaseError):
    """Error raised when an uploaded file exceeds its per-format size limit."""

    def __init__(self, detail: str | None = None) -> None:
        self.output = {
            "status_code": 400,
            "message": detail or "Reference material file exceeds the maximum allowed size.",
            "code": "reference_material_too_large",
        }


class ReferenceMaterialExtractionError(BaseError):
    """Error raised when extracting text from an uploaded file fails."""

    def __init__(self, detail: str | None = None) -> None:
        self.output = {
            "status_code": 422,
            "message": detail or "Failed to extract text from the uploaded file.",
            "code": "reference_material_extraction_error",
        }


class ReferenceMaterialInvalidState(BaseError):
    """Error raised when an action is not valid for the material's current status."""

    def __init__(self, detail: str | None = None) -> None:
        self.output = {
            "status_code": 409,
            "message": detail or "Action is not allowed for the current material state.",
            "code": "reference_material_invalid_state",
        }


class InvalidDashboardFilter(BaseError):
    """Error raised when dashboard query filters fail validation."""

    def __init__(self, detail: str | None = None) -> None:
        self.output = {
            "status_code": 422,
            "message": detail or "Invalid dashboard filter parameters.",
            "code": "invalid_dashboard_filter",
        }


class DashboardSyncInProgress(BaseError):
    """Error raised when a BigQuery reconciliation sync is already running."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 409,
            "message": "An analytics synchronization is already in progress.",
            "code": "dashboard_sync_in_progress",
        }


class DashboardSyncCooldown(BaseError):
    """Error raised when BigQuery sync is requested within the cooldown window."""

    def __init__(self, retry_after_seconds: int = 60) -> None:
        self.output = {
            "status_code": 429,
            "message": (
                f"Analytics sync was recently completed. "
                f"Try again in {retry_after_seconds} seconds."
            ),
            "code": "dashboard_sync_cooldown",
        }


class DashboardQueryError(BaseError):
    """Sanitized error raised when an analytical BigQuery query fails."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 503,
            "message": "Unable to load analytical dashboard data right now.",
            "code": "dashboard_query_error",
        }


class InterventionPlanInProgress(BaseError):
    """Error raised when a plan generation is already running for this student."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 409,
            "message": (
                "An intervention plan is already being generated for this student."
            ),
            "code": "intervention_plan_in_progress",
        }


class InterventionPlanCooldown(BaseError):
    """Error raised when plan generation is requested within the cooldown window."""

    def __init__(self, retry_after_seconds: int = 45) -> None:
        safe_retry = max(1, int(retry_after_seconds))
        self.output = {
            "status_code": 429,
            "message": (
                "An intervention plan was recently generated. "
                f"Try again in {safe_retry} seconds."
            ),
            "code": "intervention_plan_cooldown",
            "retry_after_seconds": safe_retry,
        }
        self.headers = {"Retry-After": str(safe_retry)}


class InterventionPlanNoData(BaseError):
    """Error raised when a student has zero assessed exams in the selected scope."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 422,
            "message": (
                "No completed assessment data is available for this student "
                "in the selected filters."
            ),
            "code": "intervention_plan_no_data",
        }


class InterventionPlanGenerationError(BaseError):
    """Sanitized error raised when Gemini plan generation fails or is invalid."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 503,
            "message": (
                "Unable to generate the pedagogical intervention plan right now."
            ),
            "code": "intervention_plan_generation_error",
        }


class KnowledgeBaseFileUnavailable(BaseError):
    """Error raised when a cited Knowledge Base document is missing or not completed."""

    def __init__(self) -> None:
        self.output = {
            "status_code": 404,
            "message": "The requested Knowledge Base file is unavailable.",
            "code": "kb_file_unavailable",
        }
