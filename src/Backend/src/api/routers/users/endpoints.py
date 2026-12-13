"""
Module containing all endpoints related to user services
"""

from __future__ import annotations

import dataclasses
import json
import logging
import uuid
from datetime import datetime

import fastapi
import fastapi_injector
import sqlalchemy as sa
from passlib import context

from api import dependencies, errors, helpers, models, ports, typings
from api.domain import dashboard as dashboard_domain
from api.helpers import auth, data
from api.helpers import session_manager as sess_mg
from api.helpers.schemas import AnalyticalResult as UserResult
from api.helpers.schemas import ImportData, ImportType, ListSchema
from api.routers.exams import schemas as exam_schemas

from . import crud, schemas

logger = logging.getLogger(__name__)
_ANALYTICAL_FIELDS: frozenset[str] = frozenset(
    field.name for field in dataclasses.fields(UserResult)
)

router = fastapi.APIRouter(tags=["users"])


@router.get("/me", dependencies=[fastapi.Security(auth.get_token)])
async def get_profile(
    get_user: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
) -> schemas.UserGet:
    """
    Get current user.
    :param get_user: implementation for get user port.
    :param session_manager: session manager to get current user.
    """
    current_user = await session_manager.get_current_session()
    user = await get_user(user_id=current_user.user_id)
    return schemas.UserGet.from_orm(user)


@router.get(
    "/export",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def export_users(
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    list_users: ports.ListUsers = fastapi_injector.Injected(ports.ListUsers),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    roles: list[uuid.UUID] | None = fastapi.Query(default=None),
    groups: list[uuid.UUID] | None = fastapi.Query(default=None),
    organizations: list[uuid.UUID] | None = fastapi.Query(default=None),
    page_size: int = fastapi.Query(default=-1),
) -> fastapi.Response:
    """
    Export users as csv.

    :param session_manager: implementation of session to get current user.
    :param roles: list of roles uuid.
    :param groups: list of groups uuid.
    :param organizations: list of orgs uuid.
    :param list_users: implementation of users list.
    :param storage: implementation of storage.
    """
    current_session = await session_manager.get_current_session()
    users, _ = await list_users(
        roles=roles, groups=groups, organizations=organizations, page_size=page_size
    )
    url = await data.handle_export(
        objs=users,
        export_keys=[
            "id",
            "customer_id",
            "email_address",
            "name",
            "state",
            "region",
            "role_id",
            "groups",
            "organizations",
        ],
        user_id=current_session.user.id,
        exp_type="users",
        storage=storage,
    )
    return fastapi.responses.JSONResponse(content={"url": url})


@router.get("", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])])
async def list_resources(
    roles: list[uuid.UUID] | None = fastapi.Query(default=None),
    groups: list[uuid.UUID] | None = fastapi.Query(default=None),
    organizations: list[uuid.UUID] | None = fastapi.Query(default=None),
    list_data: ListSchema = fastapi.Depends(),
    list_users: ports.ListUsers = fastapi_injector.Injected(ports.ListUsers),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
) -> schemas.UserList:
    """
    List users.

    Handles requests related to users being listed.

    :param roles: roles filter for query.
    :param groups: groups filter for query.
    :param organizations: organizations filter for query.
    :param list_data: common list schema.
    :param list_users: implementation of orgs list.
    :param session_manager: implementation of session to get current user.
    """
    current_session = await session_manager.get_current_session()
    if "admin" not in current_session.user.role.scopes:
        groups = (
            [
                gp.id
                for gp in current_session.user.groups
                if not groups or gp.id in groups
            ]
            if current_session.user.groups
            else None
        )
        organizations = (
            [
                org.id
                for org in current_session.user.organizations
                if not organizations or org.id in organizations
            ]
            if current_session.user.organizations
            else None
        )
    result, pagination_metadata = await list_users(
        roles=roles,
        groups=groups,
        organizations=organizations,
        page_size=list_data.page_size,
        page=list_data.page,
        query=list_data.q,
    )

    return schemas.UserList(
        items=result,
        current_page=pagination_metadata.current_page,
        total=pagination_metadata.total_items,
        pages=pagination_metadata.total_pages,
    )


@router.get(
    "/exams",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["admin", "user.list", "user"])
    ],
)
async def list_resources_with_exams(
    groups: list[uuid.UUID] | None = fastapi.Query(default=None),
    show_finished: bool = fastapi.Query(default=True),
    list_data: ListSchema = fastapi.Depends(),
    list_users: ports.ListUsersWithExams = fastapi_injector.Injected(
        ports.ListUsersWithExams
    ),
    list_roles: ports.ListRoles = fastapi_injector.Injected(ports.ListRoles),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
) -> schemas.UserWithExamsList:
    """
    List users.

    Handles requests related to users being listed.

    :param groups: groups filter for query.
    :param show_finished: show users with finished exams filter for query.
    :param list_data: common list schema.
    :param list_users: implementation of orgs list.
    :param session_manager: implementation of session to get current user.
    """
    current_session = await session_manager.get_current_session()
    # Para admin e user.list, comportamento normal
    groups = (
        [gp.id for gp in current_session.user.groups if not groups or gp.id in groups]
        if current_session.user.groups
        else []
    )
    organizations = [org.id for org in current_session.user.organizations]

    roles = await list_roles(scope="user")
    role_ids = [role.id for role in roles[0]]

    result, pagination_metadata = await list_users(
        groups=groups,
        organizations=organizations,
        role_ids=role_ids,
        page_size=list_data.page_size,
        page=list_data.page,
        query=list_data.q,
        show_finished=show_finished,
    )

    return schemas.UserWithExamsList(
        items=result,
        current_page=pagination_metadata.current_page,
        total=pagination_metadata.total_items,
        pages=pagination_metadata.total_pages,
    )


@router.get(
    "/dashboard",
    dependencies=[
        fastapi.Security(
            auth.get_token, scopes=["admin", "exam.list", "dashboard.viewer", "user"]
        )
    ],
)
async def list_dashboard(
    request: fastapi.Request,
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    groups: list[str] | None = fastapi.Query(default=None),
    organizations: list[str] | None = fastapi.Query(default=None),
    school_region: str | None = fastapi.Query(default=None, max_length=100),
    school_city: str | None = fastapi.Query(default=None, max_length=100),
    exam_name: str | None = fastapi.Query(default=None, max_length=100),
    school_name: str | None = fastapi.Query(default=None, max_length=100),
    class_name: str | None = fastapi.Query(default=None, max_length=100),
    exam_start_date: datetime | None = fastapi.Query(default=None),
    exam_end_date: datetime | None = fastapi.Query(default=None),
) -> list[UserResult]:
    if groups is not None and len(groups) > dashboard_domain.MAX_FILTER_IDS:
        raise errors.InvalidDashboardFilter(
            f"At most {dashboard_domain.MAX_FILTER_IDS} groups may be filtered at once."
        )
    if (
        organizations is not None
        and len(organizations) > dashboard_domain.MAX_FILTER_IDS
    ):
        raise errors.InvalidDashboardFilter(
            f"At most {dashboard_domain.MAX_FILTER_IDS} organizations "
            "may be filtered at once."
        )
    if (
        exam_start_date is not None
        and exam_end_date is not None
        and exam_start_date > exam_end_date
    ):
        raise errors.InvalidDashboardFilter(
            "exam_start_date must be less than or equal to exam_end_date."
        )
    current_session = await session_manager.get_current_session()
    scopes = set(current_session.user.role.scopes or [])
    student_uuid: str | None = None

    if "admin" in scopes:
        pass
    elif "exam.list" in scopes or "dashboard.viewer" in scopes:
        assigned_groups = {str(gp.id) for gp in (current_session.user.groups or [])}
        assigned_orgs = {
            str(org.id) for org in (current_session.user.organizations or [])
        }
        if not assigned_groups or not assigned_orgs:
            return []
        groups = (
            sorted(assigned_groups.intersection(groups))
            if groups is not None
            else sorted(assigned_groups)
        )
        organizations = (
            sorted(assigned_orgs.intersection(organizations))
            if organizations is not None
            else sorted(assigned_orgs)
        )
        if not groups or not organizations:
            return []
    elif "user" in scopes:
        student_uuid = str(current_session.user_id)
        groups = None
        organizations = None
    else:
        raise errors.Forbidden()

    rows = await analytical.get_student_results(
        school_region=school_region,
        school_city=school_city,
        exam_name=exam_name,
        school_name=school_name,
        class_name=class_name,
        exam_start_date=exam_start_date,
        exam_end_date=exam_end_date,
        organizations=organizations,
        groups=groups,
        student_uuid=student_uuid,
    )
    return [
        UserResult(**{k: v for k, v in result.items() if k in _ANALYTICAL_FIELDS})
        for result in rows
    ]


@router.get(
    "/{user_id}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def get(
    get_user: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
    user_id: uuid.UUID = fastapi.Path(...),
) -> schemas.UserGet:
    """
    Get users.

    Handles requests related to finding a specific user.

    :param get_user: implementation user get query.
    :param user_id: query param with user identifier.
    """
    user = await get_user(user_id=user_id)
    return schemas.UserGet.from_orm(user)


@router.post("", dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])])
async def create(
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    body: schemas.UserCreate = fastapi.Body(...),
    list_groups: ports.ListGroupsWithoutOrg = fastapi_injector.Injected(
        ports.ListGroupsWithoutOrg
    ),
    list_organizations: ports.ListOrganizations = fastapi_injector.Injected(
        ports.ListOrganizations
    ),
    hash_ctx: context.CryptContext = fastapi_injector.Injected(context.CryptContext),
) -> schemas.UserGet:
    """
    Create user.

    Handles requests related to creating a specific user.

    :param uow_builder: implementation user get query.
    :param body: parsed data for user creation.
    """
    async with uow_builder() as uow:
        groups = await list_groups(
            groups=body.groups,
        )
        orgs, _ = await list_organizations(
            organizations=body.organizations,
            page_size=(
                len(body.organizations)
                if body.organizations is not None and len(body.organizations) > 0
                else 1
            ),
        )
        # Merge groups and organizations into the active UoW session
        groups = [await uow.merge(g) for g in groups]
        orgs = [await uow.merge(o) for o in orgs]

        body_dict = body.dict()
        role = await uow.role_repository.get(role_id=body.role_id)
        user_model = await crud.create_user(
            body_dict=body_dict,
            role=role,
            hash_ctx=hash_ctx,
            groups=groups if body.groups is not None else None,
            organizations=orgs if body.organizations is not None else None,
        )
        await uow.user_repository.create(user_model)
        await uow.commit()

    return schemas.UserGet.from_orm(user_model)


@router.delete(
    "/{user_id}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def delete_user(
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    user_id: uuid.UUID = fastapi.Path(...),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
) -> fastapi.Response:
    """
    Delete user.

    Handles requests related to deleting a specific user.

    :param uow_builder: implementation user get query.
    :param body: parsed data for user deletion.
    """
    current_user = await session_manager.get_current_session()
    if current_user.user_id == user_id:
        raise errors.CantDeleteYourself()
    async with uow_builder() as uow:
        user = await uow.user_repository.get(user_id)
        await uow.user_repository.delete(user)
        await uow.commit()

    return fastapi.Response(status_code=fastapi.status.HTTP_204_NO_CONTENT)


@router.patch(
    "/{user_id}",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def update(
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    body: schemas.UserPatch = fastapi.Body(...),
    user_id: uuid.UUID = fastapi.Path(...),
) -> schemas.UserGet:
    """
    Update a user.

    Handles requests related to updating a specific users.

    :param uow_builder: implementation user get query.
    :param user_id: query param with user identifier.
    :param body: parsed data for user patch.
    """
    body_dict = body.dict(exclude_unset=True)

    async with uow_builder() as uow:
        user = await uow.user_repository.get(user_id)
        group_list = []
        org_list = []
        if body.groups:
            group_ids = [group.id for group in user.groups]
            groups = [group for group in body.groups if group not in group_ids]
            if groups:
                group_list = await uow.group_repository.list(group_ids=groups)
        if body.organizations:
            org_ids = [organization.id for organization in user.organizations]
            organizations = [
                organization
                for organization in body.organizations
                if organization not in org_ids
            ]
            if organizations:
                org_list = await uow.organization_repository.list(
                    org_ids=organizations,
                )
        user = await crud.update_user(
            user, body_dict, group_list=group_list, org_list=org_list
        )

        await uow.commit()

    return schemas.UserGet.from_orm(user)


@router.put(
    "/batch",
    dependencies=[fastapi.Security(auth.get_token, scopes=["admin"])],
)
async def import_users_batch(
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    storage: ports.Storage = fastapi_injector.Injected(ports.Storage),
    settings: typings.Settings = fastapi_injector.Injected(typings.Settings),
    hash_ctx: context.CryptContext = fastapi_injector.Injected(context.CryptContext),
    body: ImportData = fastapi.Body(...),
) -> fastapi.Response:
    """
    Import users.

    Handles requests related to importing a specific users.

    :param session_factory: implementation of session factory.
    :param body: parsed data for user import.
    """

    user_ids, customer_ids, result = await data.handle_import(
        body.url,
        body.key_relation,
        storage,
        settings.get("bucket_path"),
        expected_import_type=ImportType.USER,
    )
    group_ids: list[uuid.UUID] = []
    org_ids: list[uuid.UUID] = []
    cached_role: dict[uuid.UUID, models.Role] = {}
    for v in result.values():
        for user in v:
            try:
                groups_raw = json.loads(user.get("groups", "").replace("'", '"'))
                orgs_raw = json.loads(user.get("organizations", "").replace("'", '"'))
            except (json.decoder.JSONDecodeError, AttributeError):
                user_groups_raw: str = user.get("groups", "")
                groups_raw = user_groups_raw.split(",") if user_groups_raw else []
                user_orgs_raw: str = user.get("organizations", "")
                orgs_raw = user_orgs_raw.split(",") if user_orgs_raw else []
            user["groups"] = [uuid.UUID(gp) for gp in groups_raw]
            user["organizations"] = [uuid.UUID(og) for og in orgs_raw]
            group_ids.extend(
                group_id for group_id in user["groups"] if group_id not in group_ids
            )
            org_ids.extend(
                org_id for org_id in user["organizations"] if org_id not in org_ids
            )
    async with uow_builder() as uow:
        orgs = await uow.organization_repository.list(org_ids=org_ids)
        groups = await uow.group_repository.list(group_ids=group_ids)
        user_list = await uow.user_repository.list(
            user_ids=user_ids, customer_ids=customer_ids
        )
        for user_tmp in user_list:
            if user_tmp.id in result:
                user_data = result.pop(user_tmp.id)[0]
            elif user_tmp.customer_id and user_tmp.customer_id in result:
                user_data = result.pop(user_tmp.customer_id)[0]
            await crud.update_user(
                user_tmp, schemas.UserPatch.parse_obj(user_data).dict(), groups, orgs
            )
        new_users = []
        for user_result in result.values():
            for user in user_result:
                user_groups = [
                    group for group in groups if group.id in user.get("groups", [])
                ]
                user_orgs = [
                    org for org in orgs if org.id in user.get("organizations", [])
                ]
                if "type" not in user:
                    user["type"] = "password" if user.get("password") else "firebase"
                user["external_id"] = None
                role_id = uuid.UUID(user.get("role", user["role_id"]))
                if not (role := cached_role.get(role_id)):
                    role = await uow.role_repository.get(role_id)
                    cached_role[role_id] = role
                new_users.append(
                    await crud.create_user(user, role, hash_ctx, user_groups, user_orgs)
                )
        await uow.add_all(new_users)
        await uow.commit()
    return fastapi.responses.JSONResponse(
        {}, status_code=fastapi.status.HTTP_201_CREATED
    )


############################ EXAM RELATED ENDPOINTS ############################


@router.get(
    "/{user_id}/exams",
    dependencies=[
        fastapi.Security(
            auth.get_token, scopes=["user", "user.impersonate", "user.list"]
        )
    ],
)
async def list_exams_to_process(
    user_id: uuid.UUID = fastapi.Path(...),
    list_data: ListSchema = fastapi.Depends(),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    list_pending: ports.ListPendingExams = fastapi_injector.Injected(
        ports.ListPendingExams
    ),
    list_personifiable: ports.ListPersonifiableUsers = fastapi_injector.Injected(
        ports.ListPersonifiableUsers
    ),
) -> schemas.ExamWithStatusList:
    """
    List exams.

    Handles requests related to exams being listed.

    :param list_exams: implementation of orgs list.
    """
    session = await session_manager.get_current_session()
    scopes = session.user.role.scopes
    if "user" in scopes and user_id == session.user_id:
        if not session.user.groups:
            raise errors.NotFound("group")
        group_id = session.user.groups[0].id
    elif "user.impersonate" in scopes or "user.list" in scopes:
        impersonate_list = await list_personifiable(
            groups=[group.id for group in session.user.groups]
        )
        if not (
            user_tb_imp := next(
                (user_imp for user_imp in impersonate_list if user_imp.id == user_id),
                None,
            )
        ):
            raise errors.Forbidden()
        group_id = user_tb_imp.group_id
    else:
        raise errors.Forbidden()

    result, pagination_metadata = await list_pending(
        user_id=user_id,
        group_id=group_id,
        page_size=list_data.page_size,
        page=list_data.page,
    )

    return schemas.ExamWithStatusList(
        items=[
            schemas.ExamWithStatus.construct(
                id=exam.id,
                name=exam.name,
                start_date=exam.start_date,
                end_date=exam.end_date,
                status=status,
            )
            for exam, status in result
        ],
        current_page=pagination_metadata.current_page,
        total=pagination_metadata.total_items,
        pages=pagination_metadata.total_pages,
    )


@router.get(
    "/{user_id}/exams-results",
    dependencies=[
        fastapi.Security(
            auth.get_token, scopes=["admin", "user.impersonate", "user.list", "user"]
        )
    ],
)
async def list_exams_with_results(
    user_id: uuid.UUID = fastapi.Path(...),
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    exams_with_result: ports.ListExamsWithResults = fastapi_injector.Injected(
        ports.ListExamsWithResults
    ),
    list_personifiable: ports.ListPersonifiableUsers = fastapi_injector.Injected(
        ports.ListPersonifiableUsers
    ),
    get_user: ports.GetUser = fastapi_injector.Injected(ports.GetUser),
) -> list[exam_schemas.Exam]:
    """
    List exams results.

    Handles requests related to exams being listed.

    :param list_exams: implementation of orgs list.
    """
    session = await session_manager.get_current_session()
    scopes = session.user.role.scopes
    group_id: uuid.UUID | None
    if "admin" in scopes:
        await get_user(user_id=user_id)
        group_id = None
    elif "user" in scopes and user_id == session.user_id:
        if not session.user.groups:
            raise errors.NotFound("group")
        group_id = session.user.groups[0].id
    elif "user.impersonate" in scopes or "user.list" in scopes:
        impersonate_list = await list_personifiable(
            groups=[group.id for group in session.user.groups]
        )
        if not (
            user_tb_imp := next(
                (user_imp for user_imp in impersonate_list if user_imp.id == user_id),
                None,
            )
        ):
            raise errors.Forbidden()
        group_id = user_tb_imp.group_id
    else:
        raise errors.Forbidden()

    result = await exams_with_result(
        user_id=user_id,
        group_id=group_id,
    )

    return [exam_schemas.Exam.from_orm(exam) for exam in result]


@router.get(
    "/{user_id}/exams/{exam_id}/questions",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["user", "user.impersonate"])
    ],
)
async def get_questions(
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    user_id: uuid.UUID = fastapi.Path(...),
    exam_id: uuid.UUID = fastapi.Path(...),
    list_questions: ports.ListQuestionsWithStatus = fastapi_injector.Injected(
        ports.ListQuestionsWithStatus
    ),
    list_personifiable: ports.ListPersonifiableUsers = fastapi_injector.Injected(
        ports.ListPersonifiableUsers
    ),
) -> list[exam_schemas.QuestionList]:
    """
    List pending questions.

    Handles requests related to questions being listed.

    :param list_questions: implementation of questions list.
    """
    session = await session_manager.get_current_session()
    scopes = session.user.role.scopes
    if "user" in scopes and user_id == session.user_id:
        if not session.user.groups:
            raise errors.NotFound("group")
        group_id = session.user.groups[0].id
    elif "user.impersonate" in scopes:
        impersonate_list = await list_personifiable(
            groups=[group.id for group in session.user.groups]
        )
        if not (
            user_tb_imp := next(
                (user_imp for user_imp in impersonate_list if user_imp.id == user_id),
                None,
            )
        ):
            raise errors.Forbidden()
        group_id = user_tb_imp.group_id
    else:
        raise errors.Forbidden()
    results = await list_questions(user_id, group_id, exam_id)
    return [
        exam_schemas.QuestionList(
            id=question.id,
            data=question.data,
            formatted_data=question.formatted_data,
            name=question.name,
            type=question.type,
            status=(
                question.status if question.status else models.ExamStatus.NOT_STARTED
            ),
            order=question.order,
            answers=question.answers,
            theme=question.theme,
        )
        for question in results
    ]


def _grade_multiple_choice_answers(
    question_answers: list[dict[str, object]] | None,
    selected_answers: list[str],
) -> tuple[int, int, bool, float, float]:
    correct_answers: set[str] = set()
    if question_answers is not None:
        for question_answer in question_answers:
            ans_text = question_answer.get("answer")
            if question_answer.get("is_correct") and ans_text is not None:
                correct_answers.add(str(ans_text))
    total_correct = len(correct_answers)
    selected_set = {str(ans) for ans in selected_answers}
    right_count = len(selected_set.intersection(correct_answers))
    wrong_count = len(selected_set.difference(correct_answers))
    is_correct = bool(
        total_correct > 0 and right_count == total_correct and wrong_count == 0
    )
    user_accuracy = right_count / len(selected_set) if selected_set else 0.0
    total_accuracy = right_count / total_correct if total_correct > 0 else 0.0
    return total_correct, right_count, is_correct, user_accuracy, total_accuracy


@router.post(
    "/{user_id}/exams/{exam_id}/questions/{question_id}",
    dependencies=[
        fastapi.Security(auth.get_token, scopes=["user", "user.impersonate"])
    ],
)
async def send_question_data(  # noqa: PLR0912, PLR0915
    session_manager: sess_mg.SessionManager = fastapi.Depends(
        dependencies.get_session_manager
    ),
    user_id: uuid.UUID = fastapi.Path(...),
    exam_id: uuid.UUID = fastapi.Path(...),
    question_id: uuid.UUID = fastapi.Path(...),
    get_pending: ports.GetPendingQuestion = fastapi_injector.Injected(
        ports.GetPendingQuestion
    ),
    get_exam_user: ports.GetExamUserStatus = fastapi_injector.Injected(
        ports.GetExamUserStatus
    ),
    uow_builder: ports.UnitOfWorkBuilder = fastapi_injector.Injected(
        ports.UnitOfWorkBuilder
    ),
    publisher: ports.MessagePublisher = fastapi_injector.Injected(
        ports.MessagePublisher
    ),
    body: exam_schemas.QuestionPost = fastapi.Body(...),
    settings: typings.Settings = fastapi_injector.Injected(typings.Settings),
    list_personifiable: ports.ListPersonifiableUsers = fastapi_injector.Injected(
        ports.ListPersonifiableUsers
    ),
    list_pending_questions: ports.ListPendingQuestions = fastapi_injector.Injected(
        ports.ListPendingQuestions
    ),
    analytical: ports.AnalyticalResult = fastapi_injector.Injected(
        ports.AnalyticalResult
    ),
) -> fastapi.Response:
    """
    Answer a pending question.

    Handles requests related to questions being listed.

    :param list_pending_questions: implementation of questions list.
    """
    del list_pending_questions
    user_session = await session_manager.get_current_session()
    scopes = user_session.user.role.scopes
    if "user" in scopes and user_id == user_session.user_id:
        if not user_session.user.groups:
            raise errors.NotFound("group")
        if not user_session.user.organizations:
            raise errors.NotFound("organization")
        group_id = user_session.user.groups[0].id
        organization_id = user_session.user.organizations[0].id
    elif "user.impersonate" in scopes:
        impersonate_list = await list_personifiable(
            groups=[group.id for group in user_session.user.groups]
        )
        if not (
            user_tb_imp := next(
                (user_imp for user_imp in impersonate_list if user_imp.id == user_id),
                None,
            )
        ):
            raise errors.Forbidden()
        group_id = user_tb_imp.group_id
        organization_id = user_tb_imp.organization_id
    else:
        raise errors.Forbidden()

    question_data = await get_pending(user_id, group_id, exam_id, question_id)
    if not question_data:
        raise fastapi.HTTPException(
            status_code=400,
            detail="You already finished this exam/question",
        )
    del get_exam_user

    mc_analytical_row: UserResult | None = None
    async with uow_builder() as uow:
        stmt_lock = (
            sa.select(models.ExamUser)
            .where(models.ExamUser.exam_id == exam_id)
            .where(models.ExamUser.user_id == user_id)
            .with_for_update()
        )
        exam_user = (
            await uow._session.execute(stmt_lock)
        ).unique().scalars().one_or_none()
        if exam_user is None:
            exam_user = models.ExamUser(
                exam_id=exam_id,
                user_id=user_id,
                status=models.ExamStatus.IN_PROGRESS,
            )
            await uow.exam_user_repository.create(exam_user)

        exam_user_question = models.ExamUserQuestion(
            ai_is_correct=None,
            ai_feedback=None,
            exam_id=exam_id,
            user_id=user_id,
            question_id=question_id,
            group_id=group_id,
            organization_id=organization_id,
            result=[],
            right_count=0,
            audio_url="",
            total_accuracy=0.0,
            user_accuracy=0.0,
        )
        await uow.euq_repository.create(exam_user_question)

        text_list = dashboard_domain.extract_question_words(question_data.data)

        match question_data.type:
            case models.QuestionType.MULTIPLE_CHOICE:
                selected_answers = list(body.answers) if body.answers else []
                exam_user_question.result = selected_answers
                (
                    total_correct,
                    right_count,
                    is_correct,
                    user_acc,
                    total_acc,
                ) = _grade_multiple_choice_answers(
                    question_data.answers, selected_answers
                )
                exam_user_question.right_count = right_count
                exam_user_question.ai_is_correct = is_correct
                exam_user_question.user_accuracy = user_acc
                exam_user_question.total_accuracy = total_acc
                exam_user_question.status = models.ExamStatus.FINISHED
                await uow.flush()

                stmt_pending = (
                    sa.select(models.Question.id)
                    .outerjoin(
                        models.ExamUserQuestion,
                        sa.and_(
                            models.ExamUserQuestion.question_id == models.Question.id,
                            models.ExamUserQuestion.user_id == user_id,
                            models.ExamUserQuestion.exam_id == exam_id,
                        ),
                    )
                    .where(models.Question.exam_id == exam_id)
                    .where(
                        sa.or_(
                            models.ExamUserQuestion.user_id.is_(None),
                            models.ExamUserQuestion.status
                            != models.ExamStatus.FINISHED,
                        )
                    )
                )
                remaining_ids = list(
                    (await uow._session.execute(stmt_pending)).scalars().all()
                )
                if len(remaining_ids) == 0:
                    exam_user.status = models.ExamStatus.FINISHED

                loaded_euq = await uow.result_repository.get(exam_user_question.id)
                now_ts = helpers.time_now()
                mc_analytical_row = UserResult(
                    school_uuid=loaded_euq.organization_id,
                    class_grade=loaded_euq.group.series.name,
                    class_name=loaded_euq.group.name,
                    class_uuid=loaded_euq.group_id,
                    exam_end_date=loaded_euq.exam.end_date,
                    exam_start_date=loaded_euq.exam.start_date,
                    exam_grade=loaded_euq.group.series.name,
                    exam_name=loaded_euq.exam.name,
                    exam_uuid=loaded_euq.exam_id,
                    question_amount_words=total_correct,
                    question_uuid=loaded_euq.question_id,
                    question_words=text_list,
                    response_amount_hits=right_count,
                    response_timestamp=now_ts,
                    response_words=selected_answers,
                    school_city=loaded_euq.organization.city,
                    school_name=loaded_euq.organization.name,
                    school_region=loaded_euq.organization.region,
                    school_state=loaded_euq.organization.state,
                    student_name=loaded_euq.user.name,
                    student_uuid=loaded_euq.user_id,
                    student_customer_id=loaded_euq.user.customer_id,
                    user_rating=exam_user.user_rating,
                    result_uuid=loaded_euq.id,
                    question_type=question_data.type.value,
                    question_name=question_data.name,
                    ai_is_correct=loaded_euq.ai_is_correct,
                    ai_feedback=loaded_euq.ai_feedback,
                    user_accuracy=loaded_euq.user_accuracy,
                    total_accuracy=loaded_euq.total_accuracy,
                    exam_user_status=exam_user.status.value,
                    synced_at=now_ts,
                )
            case _:
                await publisher.publish(
                    exam_schemas.QuestionMessage(
                        result_id=exam_user_question.id,
                        phrase_set_id=question_data.phrase_id,
                        audio=body.url if body.url else "",
                        words=text_list,
                        question_type=question_data.type.value,
                        question_theme=question_data.theme.value
                        if question_data.theme
                        else None,
                    ),
                    topic=settings.get("pubsub_convert_topic"),
                )
        await uow.commit()

    if mc_analytical_row is not None:
        try:
            if err := await analytical.save(mc_analytical_row):
                logger.warning(
                    "Could not save multiple-choice result to bigquery.",
                    extra={
                        "result_id": str(mc_analytical_row.result_uuid),
                        "errors": err,
                    },
                )
        except Exception:
            logger.warning(
                "Exception saving multiple-choice result to bigquery.",
                extra={"result_id": str(mc_analytical_row.result_uuid)},
                exc_info=True,
            )
    return fastapi.Response(status_code=fastapi.status.HTTP_201_CREATED)
