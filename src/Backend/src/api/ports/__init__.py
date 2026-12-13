"""
Folder containing all abstract classes.
"""

from .analytical import AnalyticalResult
from .auth import ExternalAuth
from .dashboard import Dashboard
from .dashboard_settings import (
    DashboardSettingsRepository,
    GetDashboardSettings,
)
from .data_sync import DataSyncApi
from .exam import (
    ExamRepository,
    ExamUserQuestionRepository,
    ExamUserRepository,
    GetExam,
    GetExamUserStatus,
    GetPendingQuestion,
    GetUsersExamDetails,
    ListAvailableExamGrades,
    ListExams,
    ListExamsWithResults,
    ListPendingExams,
    ListPendingQuestions,
    ListQuestionsWithStatus,
    QuestionRepository,
)
from .genai import GenAI
from .group import (
    CheckGroupOnOrg,
    GetGroup,
    GroupRepository,
    ListGroups,
    ListGroupsWithoutOrg,
)
from .location import (
    CityRepository,
    CountryRepository,
    GetCity,
    GetCountry,
    GetState,
    ListCities,
    ListCountries,
    ListStates,
    StateRepository,
)
from .message_publisher import MessagePublisher
from .notification import Notification
from .organization import (
    GetOrganization,
    ListOrganizations,
    ListOrganizationUtils,
    OrganizationRepository,
)
from .result import ResultRepository
from .role import GetRole, GetRoleByName, ListRoles, RoleRepository
from .secret_manager import SecretManager, Secrets
from .series import GetSeries, ListSeries, SeriesRepository
from .session_query import GetSession, SessionRepository
from .shifts import GetShift, ListShifts, WorkShiftRepository
from .speech import SpeechToText
from .storage import Storage, StorageFactory
from .tutorial import TutorialRepository
from .intervention_plan import (
    GetInterventionPlanById,
    GetLatestInterventionPlan,
    InterventionPlanRepository,
    KbChunkSearchHit,
    KnowledgeBaseChunkRepository,
    ListInterventionPlans,
    SearchKnowledgeBaseChunks,
)
from .knowledge_base import (
    GetKnowledgeBaseFile,
    KnowledgeBaseRepository,
    ListKnowledgeBaseFiles,
)
from .pedagogical_rubric import (
    GetPedagogicalRubric,
    GetPlatformLanguage,
    ListPedagogicalRubrics,
    PedagogicalRubricRepository,
    PlatformSettingsRepository,
)
from .reference_material import (
    GetReferenceMaterial,
    ListReferenceMaterials,
    ReferenceMaterialRepository,
    ReferenceMaterialWithMeta,
)
from .unit_of_work import UnitOfWork, UnitOfWorkBuilder

from .user import (
    CheckUserOnGroup,
    GetUser,
    ListPersonifiableUsers,
    ListUsers,
    ListUsersWithExams,
    UserRepository,
)

__all__ = (
    "AnalyticalResult",
    "CheckGroupOnOrg",
    "CheckUserOnGroup",
    "CityRepository",
    "CountryRepository",
    "Dashboard",
    "DashboardSettingsRepository",
    "GetDashboardSettings",
    "DataSyncApi",
    "ExamRepository",
    "ExternalAuth",
    "GenAI",
    "GetCity",
    "GetCountry",
    "GetExam",
    "GetUsersExamDetails",
    "GetExamUserStatus",
    "GetGroup",
    "GetOrganization",
    "GetPendingQuestion",
    "GetRoleByName",
    "GetRole",
    "GetSession",
    "GetState",
    "GetUser",
    "GroupRepository",
    "ListAvailableExamGrades",
    "ListCities",
    "ListCountries",
    "ListExams",
    "ListGroups",
    "ListGroupsWithoutOrg",
    "ListOrganizations",
    "ListOrganizationUtils",
    "ListExamsWithResults",
    "ListPendingExams",
    "ListPendingQuestions",
    "ListPersonifiableUsers",
    "ListQuestionsWithStatus",
    "ListRoles",
    "ListStates",
    "ListUsers",
    "ListUsersWithExams",
    "MessagePublisher",
    "Notification",
    "OrganizationRepository",
    "ResultRepository",
    "RoleRepository",
    "SessionRepository",
    "SpeechToText",
    "StateRepository",
    "Storage",
    "StorageFactory",

    "SecretManager",
    "Secrets",
    "UnitOfWork",
    "UnitOfWorkBuilder",
    "QuestionRepository",
    "UserRepository",
    "ExamUserQuestionRepository",
    "ExamUserRepository",
    "GetSeries",
    "ListSeries",
    "SeriesRepository",
    "ListShifts",
    "GetShift",
    "WorkShiftRepository",
    "TutorialRepository",
    "GetKnowledgeBaseFile",
    "GetInterventionPlanById",
    "GetLatestInterventionPlan",
    "InterventionPlanRepository",
    "KbChunkSearchHit",
    "KnowledgeBaseChunkRepository",
    "KnowledgeBaseRepository",
    "ListInterventionPlans",
    "ListKnowledgeBaseFiles",
    "SearchKnowledgeBaseChunks",
    "GetPlatformLanguage",
    "GetPedagogicalRubric",
    "ListPedagogicalRubrics",
    "PedagogicalRubricRepository",
    "PlatformSettingsRepository",
    "GetReferenceMaterial",
    "ListReferenceMaterials",
    "ReferenceMaterialRepository",
    "ReferenceMaterialWithMeta",
)

