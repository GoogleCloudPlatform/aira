"""
Module containing all modules to be instantiated
"""

import logging
import os

import fastapi
import fastapi_injector
import injector
from passlib import context
from sqlalchemy.ext import asyncio as sqlalchemy_aio

from . import logging_config, ports, tracing
from .adapters import google, memory, sendgrid, sere
from .adapters.sqlalchemy import (
    exam,
    group,
    location,
    organization,
    role,
    series,
    session_query,
    shifts,
    unit_of_work,
    user,
    knowledge_base,
    pedagogical_rubric,
    reference_material,
    dashboard_settings,
    intervention_plan,
)
from .helpers import auth, schemas, session_manager
from .typings import SessionFactory, Settings
from .domain.service.analytics_sync import AnalyticsSyncService
from .domain.service.intervention_plan_service import InterventionPlanService
from .domain.service.knowledge_base_processor import KBProcessorService
from .domain.service.reference_material_processor import (
    ReferenceMaterialProcessorService,
)


logger = logging.getLogger(__name__)


class SettingsModule(injector.Module):
    """
    Module to contain just settings.
    """

    @injector.multiprovider
    @injector.singleton
    def provide_settings(self) -> Settings:
        """
        Provide settings from environment.
        """
        settings = {}
        if os.path.exists(".env"):
            with open(".env") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        v = v.strip().strip('"').strip("'")
                        if k.startswith("_"):
                            settings[k[1:].lower()] = v

        settings.update(
            {
                k[1:].lower(): v.strip().strip('"').strip("'") if isinstance(v, str) else v
                for k, v in os.environ.items()
                if k.startswith("_")
            }
        )

        return Settings(settings)

    @injector.multiprovider
    @injector.singleton
    def provide_hashing_context(self) -> context.CryptContext:
        """
        Provide settings from environment.
        """
        ctx = context.CryptContext(schemes=["bcrypt"], deprecated="auto")

        return ctx


class EngineSQLAlchemy(injector.Module):
    """
    DBSQLAlchemy module.
    """

    @injector.provider
    @injector.singleton
    def provide_engine(self, settings: Settings) -> sqlalchemy_aio.AsyncEngine:
        """
        Provides sqlalchemy engine.
        """
        return sqlalchemy_aio.create_async_engine(
            url=settings.get("database_uri", ""),
            echo=False,
            pool_timeout=int(settings.get("db_pool_timeout") or 15),
            pool_pre_ping=True,
            pool_recycle=int(settings.get("db_pool_recycle") or 1800),
            max_overflow=int(settings.get("db_max_overflow") or 2),
            pool_size=int(settings.get("db_pool_size") or 2),
            future=True,
            connect_args={
                "server_settings": {
                    "application_name": "stt-exams",
                    "idle_in_transaction_session_timeout": "10min",
                },
            },
        )


class EngineTestSQLAlchemy(injector.Module):
    """
    EngineSQLAlchemy module.
    """

    @injector.provider
    @injector.singleton
    def provide_engine(self, settings: Settings) -> sqlalchemy_aio.AsyncEngine:
        """
        Provides sqlalchemy engine.
        """
        return sqlalchemy_aio.create_async_engine(settings.get("database_test_uri", ""))


class SQLAlchemyModule(injector.Module):  # pylint: disable=too-many-public-methods
    """
    SQLAlchemy module.
    """

    @injector.provider
    @injector.singleton
    def provide_session_factory(
        self, engine: sqlalchemy_aio.AsyncEngine
    ) -> SessionFactory:
        """
        Provides sqlalchemy session.
        """
        factory: SessionFactory = sqlalchemy_aio.async_sessionmaker(
            bind=engine, expire_on_commit=False, class_=sqlalchemy_aio.AsyncSession
        )
        return factory

    @injector.provider
    @injector.singleton
    def provide_uow_builder(
        self, session_factory: SessionFactory
    ) -> ports.UnitOfWorkBuilder:
        """
        Provides sqlalchemy session.
        """
        return unit_of_work.UnitOfWorkBuilder(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_session_query(
        self, session_factory: SessionFactory
    ) -> ports.GetSession:
        """
        Provides sqlalchemy session.
        """
        return session_query.GetSession(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_orgs(
        self, session_factory: SessionFactory
    ) -> ports.ListOrganizations:
        """
        Provides sqlalchemy list orgs.
        """
        return organization.ListOrganizations(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_knowledge_base_file(
        self, session_factory: SessionFactory
    ) -> ports.GetKnowledgeBaseFile:
        return knowledge_base.GetKnowledgeBaseFile(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_knowledge_base_files(
        self, session_factory: SessionFactory
    ) -> ports.ListKnowledgeBaseFiles:
        """
        Provides sqlalchemy list knowledge base files.
        """
        return knowledge_base.ListKnowledgeBaseFiles(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_platform_language(
        self, session_factory: SessionFactory
    ) -> ports.GetPlatformLanguage:
        return pedagogical_rubric.GetPlatformLanguage(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_pedagogical_rubric(
        self, session_factory: SessionFactory
    ) -> ports.GetPedagogicalRubric:
        return pedagogical_rubric.GetPedagogicalRubric(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_pedagogical_rubrics(
        self, session_factory: SessionFactory
    ) -> ports.ListPedagogicalRubrics:
        return pedagogical_rubric.ListPedagogicalRubrics(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_reference_materials(
        self, session_factory: SessionFactory
    ) -> ports.ListReferenceMaterials:
        return reference_material.ListReferenceMaterials(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_reference_material(
        self, session_factory: SessionFactory
    ) -> ports.GetReferenceMaterial:
        return reference_material.GetReferenceMaterial(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_dashboard_settings(
        self, session_factory: SessionFactory
    ) -> ports.GetDashboardSettings:
        return dashboard_settings.GetDashboardSettings(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_analytics_sync_service(
        self,
        session_factory: SessionFactory,
        uow_builder: ports.UnitOfWorkBuilder,
        analytical: ports.AnalyticalResult,
    ) -> AnalyticsSyncService:
        return AnalyticsSyncService(
            session_factory=session_factory,
            uow_builder=uow_builder,
            analytical=analytical,
        )

    @injector.provider
    @injector.singleton
    def provide_get_latest_intervention_plan(
        self, session_factory: SessionFactory
    ) -> ports.GetLatestInterventionPlan:
        return intervention_plan.GetLatestInterventionPlan(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_intervention_plan_by_id(
        self, session_factory: SessionFactory
    ) -> ports.GetInterventionPlanById:
        return intervention_plan.GetInterventionPlanById(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_intervention_plans(
        self, session_factory: SessionFactory
    ) -> ports.ListInterventionPlans:
        return intervention_plan.ListInterventionPlans(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_search_kb_chunks(
        self, session_factory: SessionFactory
    ) -> ports.SearchKnowledgeBaseChunks:
        return intervention_plan.SearchKnowledgeBaseChunks(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_intervention_plan_service(
        self,
        uow_builder: ports.UnitOfWorkBuilder,
        settings: Settings,
        analytical: ports.AnalyticalResult,
        get_dashboard_settings: ports.GetDashboardSettings,
        get_platform_language: ports.GetPlatformLanguage,
        get_pedagogical_rubric: ports.GetPedagogicalRubric,
        get_kb_file: ports.GetKnowledgeBaseFile,
        search_kb_chunks: ports.SearchKnowledgeBaseChunks,
        get_latest_plan: ports.GetLatestInterventionPlan,
        get_plan_by_id: ports.GetInterventionPlanById,
        list_plans: ports.ListInterventionPlans,
        gen_ai: ports.GenAI,
        storage_factory: ports.StorageFactory,
    ) -> InterventionPlanService:
        return InterventionPlanService(
            uow_builder=uow_builder,
            settings=settings,
            analytical=analytical,
            get_dashboard_settings=get_dashboard_settings,
            get_platform_language=get_platform_language,
            get_pedagogical_rubric=get_pedagogical_rubric,
            get_kb_file=get_kb_file,
            search_kb_chunks=search_kb_chunks,
            get_latest_plan=get_latest_plan,
            get_plan_by_id=get_plan_by_id,
            list_plans=list_plans,
            gen_ai=gen_ai,
            storage_factory=storage_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_kb_processor_service(
        self,
        uow_builder: ports.UnitOfWorkBuilder,
        settings: Settings,
        storage_factory: ports.StorageFactory,
        gen_ai: ports.GenAI,
        get_platform_language: ports.GetPlatformLanguage,
    ) -> KBProcessorService:
        """
        Provides the Knowledge Base processor service.
        """
        return KBProcessorService(
            uow_builder=uow_builder,
            settings=settings,
            storage_factory=storage_factory,
            gen_ai=gen_ai,
            get_platform_language=get_platform_language,
        )

    @injector.provider
    @injector.singleton
    def provide_reference_material_processor_service(
        self,
        uow_builder: ports.UnitOfWorkBuilder,
        settings: Settings,
        storage_factory: ports.StorageFactory,
        gen_ai: ports.GenAI,
        publisher: ports.MessagePublisher,
        get_platform_language: ports.GetPlatformLanguage,
    ) -> ReferenceMaterialProcessorService:
        """Provides the hybrid Reference Material extraction service."""
        return ReferenceMaterialProcessorService(
            uow_builder=uow_builder,
            settings=settings,
            storage_factory=storage_factory,
            gen_ai=gen_ai,
            publisher=publisher,
            get_platform_language=get_platform_language,
        )


    @injector.provider
    @injector.singleton
    def provide_get_org(self, session_factory: SessionFactory) -> ports.GetOrganization:

        """
        Provides sqlalchemy list groups.
        """
        return organization.GetOrganization(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_series(self, session_factory: SessionFactory) -> ports.ListSeries:
        """
        Provides sqlalchemy list series.
        """
        return series.ListSeries(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_series(self, session_factory: SessionFactory) -> ports.GetSeries:
        """
        Provides sqlalchemy get series.
        """
        return series.GetSeries(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_shifts(self, session_factory: SessionFactory) -> ports.ListShifts:
        """
        Provides sqlalchemy list shifts.
        """
        return shifts.ListShifts(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_shift(self, session_factory: SessionFactory) -> ports.GetShift:
        """
        Provides sqlalchemy get shift.
        """
        return shifts.GetShift(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_groups(self, session_factory: SessionFactory) -> ports.ListGroups:
        """
        Provides sqlalchemy list groups.
        """
        return group.ListGroups(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_group(self, session_factory: SessionFactory) -> ports.GetGroup:
        """
        Provides sqlalchemy list groups.
        """
        return group.GetGroup(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_users(self, session_factory: SessionFactory) -> ports.ListUsers:
        """
        Provides sqlalchemy list users.
        """
        return user.ListUsers(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_users_with_exams(
        self, session_factory: SessionFactory
    ) -> ports.ListUsersWithExams:
        """
        Provides sqlalchemy list users.
        """
        return user.ListUsersWithExams(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_user(self, session_factory: SessionFactory) -> ports.GetUser:
        """
        Provides sqlalchemy get user.
        """
        return user.GetUser(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_roles(self, session_factory: SessionFactory) -> ports.ListRoles:
        """
        Provides sqlalchemy list users.
        """
        return role.ListRoles(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_role(self, session_factory: SessionFactory) -> ports.GetRole:
        """
        Provides sqlalchemy get user.
        """
        return role.GetRole(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_available_exam_grades(
        self, session_factory: SessionFactory
    ) -> ports.ListAvailableExamGrades:
        """
        Provides sqlalchemy list available exam grades.
        """
        return exam.ListAvailableExamGrades(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_exams(self, session_factory: SessionFactory) -> ports.ListExams:
        """
        Provides sqlalchemy list users.
        """
        return exam.ListExams(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_exam(self, session_factory: SessionFactory) -> ports.GetExam:
        """
        Provides sqlalchemy get user.
        """
        return exam.GetExam(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_users_exam_details(
        self, session_factory: SessionFactory
    ) -> ports.GetUsersExamDetails:
        """
        Provides sqlalchemy get user's exam details.
        """
        return exam.GetUsersExamDetails(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_pending_exams(
        self, session_factory: SessionFactory
    ) -> ports.ListPendingExams:
        """
        Provides sqlalchemy get user.
        """
        return exam.ListPendingExams(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_exams_with_results(
        self, session_factory: SessionFactory
    ) -> ports.ListExamsWithResults:
        """
        Provides sqlalchemy list exams with results.
        """
        return exam.ListExamsWithResults(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_pending_questions(
        self, session_factory: SessionFactory
    ) -> ports.ListPendingQuestions:
        """
        Provides sqlalchemy list pending questions.
        """
        return exam.ListPendingQuestions(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_pending_question(
        self, session_factory: SessionFactory
    ) -> ports.GetPendingQuestion:
        """
        Provides sqlalchemy get pending question.
        """
        return exam.GetPendingQuestion(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_exam_user_question_status(
        self, session_factory: SessionFactory
    ) -> ports.GetExamUserStatus:
        """
        Provides sqlalchemy get exam user.
        """
        return exam.GetExamUserStatus(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_groups_without_org(
        self, session_factory: SessionFactory
    ) -> ports.ListGroupsWithoutOrg:
        """
        Provides sqlalchemy get exam user.
        """
        return group.ListGroupsWithoutOrg(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_check_user_on_group(
        self, session_factory: SessionFactory
    ) -> ports.CheckUserOnGroup:
        """
        Provides sqlalchemy get exam user.
        """
        return user.CheckUserOnGroup(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_check_group_on_org(
        self, session_factory: SessionFactory
    ) -> ports.CheckGroupOnOrg:
        """
        Provides sqlalchemy CheckGroupOnOrg.
        """
        return group.CheckGroupOnOrg(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_question_with_status(
        self, session_factory: SessionFactory
    ) -> ports.ListQuestionsWithStatus:
        """
        Provides sqlalchemy ListQuestionsWithStatus.
        """
        return exam.ListQuestionsWithStatus(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_org_utils(
        self, session_factory: SessionFactory
    ) -> ports.ListOrganizationUtils:
        """
        Provides sqlalchemy ListOrganizationUtils.
        """
        return organization.ListOrganizationUtils(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_personifiable(
        self, session_factory: SessionFactory
    ) -> ports.ListPersonifiableUsers:
        """
        Provides sqlalchemy ListPersonifiableUsers.
        """
        return user.ListPersonifiableUsers(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_countries(
        self, session_factory: SessionFactory
    ) -> ports.ListCountries:
        return location.ListCountries(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_country(self, session_factory: SessionFactory) -> ports.GetCountry:
        return location.GetCountry(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_states(self, session_factory: SessionFactory) -> ports.ListStates:
        return location.ListStates(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_state(self, session_factory: SessionFactory) -> ports.GetState:
        return location.GetState(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_list_cities(self, session_factory: SessionFactory) -> ports.ListCities:
        return location.ListCities(
            session_factory=session_factory,
        )

    @injector.provider
    @injector.singleton
    def provide_get_city(self, session_factory: SessionFactory) -> ports.GetCity:
        return location.GetCity(
            session_factory=session_factory,
        )


class SyncModule(injector.Module):
    """
    Sync related module.
    """

    @injector.provider
    @injector.singleton
    def provide_sere_connector(self, settings: Settings) -> sere.SereApi:
        """
        Provides sqlalchemy ListSereProfessors.
        """
        return sere.SereApi(settings.get("sere_api_key", ""))


class MemoryModule(injector.Module):
    """
    Google module.
    """

    @injector.provider
    @injector.singleton
    def provide_secret_manager(self) -> ports.SecretManager:
        """
        Provide the Memory's Secret Manager.
        """
        return memory.SecretManager()

    @injector.provider
    @injector.singleton
    def provide_external_auth(self) -> ports.ExternalAuth:
        """
        Provide the Memory's External Auth.
        """
        return memory.ExternalAuth()


def _parse_csv_setting(value: str | None) -> list[str]:
    if not isinstance(value, str):
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _build_looker_dashboard(settings: Settings) -> google.LookerDashboard:
    allowed_dashboard_ids = _parse_csv_setting(
        settings.get("looker_allowed_dashboard_ids")
    )
    for key in ("looker_general_dashboard_id", "looker_learners_dashboard_id"):
        if dash_id := settings.get(key):
            stripped = str(dash_id).strip()
            if stripped:
                allowed_dashboard_ids.append(stripped)

    allowed_embed_domains = _parse_csv_setting(settings.get("looker_embed_domains"))
    if front_base_url := settings.get("front_base_url"):
        allowed_embed_domains.append(str(front_base_url).strip())
    for origin in _parse_csv_setting(settings.get("origin")):
        if origin != "*":
            allowed_embed_domains.append(origin)

    return google.LookerDashboard(
        looker_secret=settings.get("looker_secret", ""),
        looker_host=settings.get("looker_host", ""),
        allowed_dashboard_ids=allowed_dashboard_ids,
        allowed_embed_domains=allowed_embed_domains,
        models=_parse_csv_setting(settings.get("looker_models")),
    )


def is_gemini_4_upgrade_enabled(settings: Settings) -> bool:
    raw = str(settings.get("enable_gemini_4_upgrade") or "").strip().lower()
    return raw in {"true", "1", "yes"}


def _build_generative_ai(settings: Settings) -> ports.GenAI:
    upgrade_enabled = is_gemini_4_upgrade_enabled(settings)
    creds_path = (
        ""
        if settings.get("env", "local") == "prd"
        else settings.get("gcp_storage_credentials", "")
    )
    default_model = "gemini-4-hydrogen" if upgrade_enabled else "gemini-2.5-flash"
    default_location = "global" if upgrade_enabled else "us-central1"
    default_embedding_model = (
        "gemini-embedding-001" if upgrade_enabled else "text-embedding-004"
    )
    return google.GenerativeAI(
        project_id=settings.get("project_id", ""),
        model_version=settings.get("model_version") or default_model,
        creds_path=creds_path,
        location=settings.get("gcp_location") or default_location,
        embedding_model=settings.get("embedding_model") or default_embedding_model,
        embedding_location=settings.get("embedding_location") or "us-central1",
        thinking_level=settings.get("thinking_level") or "LOW",
        enable_gemini_4_upgrade=upgrade_enabled,
    )


class GoogleModule(injector.Module):
    """
    Google module.
    """

    @injector.provider
    @injector.singleton
    def provide_generative_ai(self, settings: Settings) -> ports.GenAI:
        """
        Provide the Generative AI.
        """
        return _build_generative_ai(settings)

    @injector.provider
    @injector.singleton
    def provide_cloud_storage(self, settings: Settings) -> ports.Storage:
        """
        Provide the Cloud Storage.
        """
        return google.CloudStorage(
            project_id=settings.get("project_id", ""),
            storage_path=settings.get("bucket_path", ""),
            creds_path=settings.get("gcp_storage_credentials", ""),
        )

    @injector.provider
    @injector.singleton
    def provide_storage_factory(self, settings: Settings) -> ports.StorageFactory:
        """
        Provide the Storage Factory.
        """
        def _factory(bucket_name: str) -> ports.Storage:
            return google.CloudStorage(
                project_id=settings.get("project_id", ""),
                storage_path=bucket_name,
                creds_path=settings.get("gcp_storage_credentials", ""),
            )
        return _factory


    @injector.provider
    @injector.singleton
    def provide_secret_manager(self, settings: Settings) -> ports.SecretManager:
        """
        Provide the GCP's Secret Manager.
        """
        return google.SecretManager(
            project_id=settings.get("project_id", ""),
            creds_path=settings.get("gcp_sm_credentials", ""),
        )

    @injector.provider
    @injector.singleton
    def provice_firebase_auth(self, settings: Settings) -> ports.ExternalAuth:
        """
        Provide the GCP's Secret Manager.
        """
        creds_path = settings.get("gcp_fb_credentials", "")
        if settings.get("env", "local") != "prd" and not creds_path:
            creds_path = settings.get("gcp_storage_credentials", "")
        return google.FirebaseAuth(
            project_id=settings.get("project_id", ""),
            creds_path=creds_path,
        )

    @injector.provider
    @injector.singleton
    def provide_pubsub(self, settings: Settings) -> ports.MessagePublisher:
        """
        Provide the GCP's Pubsub.
        """
        return google.MessagePublisher(
            project_id=settings.get("project_id", ""),
            creds_path=settings.get("gcp_bucket_credentials", ""),
            topic=settings.get("pubsub_topic", ""),
        )

    @injector.provider
    @injector.singleton
    def provide_bigquery(self, settings: Settings) -> ports.AnalyticalResult:
        """
        Provide the GCP's BigQuery.
        """
        return google.BigQuery(
            project_id=settings.get("project_id", ""),
            dataset=settings.get("bq_dataset", ""),
            table_name=settings.get("bq_table_name", ""),
            creds_path=settings.get("gcp_bigquery_credentials", ""),
        )

    @injector.provider
    @injector.singleton
    def provide_looker(self, settings: Settings) -> ports.Dashboard:
        """
        Provide the GCP's Looker.
        """
        return _build_looker_dashboard(settings)


class UtilModule(injector.Module):
    """
    Module for util packages.
    """

    @injector.provider
    @injector.singleton
    def provide_notification_handler(self, settings: Settings) -> ports.Notification:
        """
        Provides the sendgrid notification handler.
        """
        return sendgrid.Sendgrid(
            api_key=settings.get("sendgrid_key", ""),
            sender_email=settings.get("sender_email", ""),
        )


class InternetlessModule(injector.Module):
    """
    Google module.
    """

    @injector.provider
    @injector.singleton
    def provide_storage(self, settings: Settings) -> ports.Storage:
        """
        Provide the Storage.
        """
        return google.CloudStorage(
            project_id=settings.get("project_id", ""),
            storage_path=settings.get("bucket_path", ""),
            creds_path=settings.get("gcp_storage_credentials", ""),
        )

    @injector.provider
    @injector.singleton
    def provide_storage_factory(self, settings: Settings) -> ports.StorageFactory:
        """
        Provide the Storage Factory.
        """
        def _factory(bucket_name: str) -> ports.Storage:
            return google.CloudStorage(
                project_id=settings.get("project_id", ""),
                storage_path=bucket_name,
                creds_path=settings.get("gcp_storage_credentials", ""),
            )
        return _factory


    @injector.provider
    @injector.singleton
    def provide_generative_ai(self, settings: Settings) -> ports.GenAI:
        """
        Provide the Generative AI.
        """
        return _build_generative_ai(settings)

    @injector.provider
    @injector.singleton
    def provide_secret_manager(self) -> ports.SecretManager:
        """
        Provide the GCP's Secret Manager.
        """
        return memory.SecretManager()

    @injector.provider
    @injector.singleton
    def provice_firebase_auth(self, settings: Settings) -> ports.ExternalAuth:
        """
        Provide the GCP's Secret Manager.
        """
        creds_path = settings.get("gcp_fb_credentials", "")
        if settings.get("env", "local") != "prd" and not creds_path:
            creds_path = settings.get("gcp_storage_credentials", "")
        return google.FirebaseAuth(
            project_id=settings.get("project_id", ""),
            creds_path=creds_path,
        )

    @injector.provider
    @injector.singleton
    def provide_pubsub(self, settings: Settings) -> ports.MessagePublisher:
        """
        Provide the GCP's Pubsub.
        """
        return google.MessagePublisher(
            project_id=settings.get("project_id", ""),
            creds_path=settings.get("gcp_bucket_credentials", ""),
            topic=settings.get("pubsub_topic", ""),
        )

    @injector.provider
    @injector.singleton
    def provide_bigquery(self, settings: Settings) -> ports.AnalyticalResult:
        """
        Provide the GCP's BigQuery.
        """
        return google.BigQuery(
            project_id=settings.get("project_id", ""),
            dataset=settings.get("bq_dataset", ""),
            table_name=settings.get("bq_table_name", ""),
            creds_path=settings.get("gcp_bigquery_credentials", ""),
        )

    @injector.provider
    @injector.singleton
    def provide_looker(self, settings: Settings) -> ports.Dashboard:
        """
        Provide the GCP's Looker.
        """
        return _build_looker_dashboard(settings)


class TracingModule(injector.Module):
    @injector.provider
    @injector.singleton
    def provide_tracing_context(
        self,
        settings: Settings,
    ) -> tracing.TracingContext:
        """
        Provide the tracing contexts.
        """
        match settings.get("export_to", "console"):
            case "google":
                return tracing.GoogleTracingContext(
                    project_id=settings.get("project_id", "unknown"),
                    environment=settings.get("env", "unknown"),
                )

            case "console":
                return tracing.ConsoleTracingContext(
                    project_id=settings.get("project_id", "unknown"),
                    environment=settings.get("env", "unknown"),
                )

            case _:
                return tracing.MemoryTracingContext(
                    project_id=settings.get("project_id", "unknown"),
                    environment=settings.get("env", "unknown"),
                )

    @injector.provider
    def provide_log_context(
        self,
    ) -> logging_config.LogContext:
        """
        Provide the log contexts.
        """
        return logging_config.StructLogLogContext()


def create_container(mods: tuple[injector.Module] | None = None) -> injector.Injector:
    """
    Create the dependency injection container.

    :return: configured dependency injection container.
    """
    if mods:
        return injector.Injector(mods)

    # Read _ENV from environment or .env file
    env = os.environ.get("_ENV")
    if not env and os.path.exists(".env"):
        try:
            with open(".env") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        if k == "_ENV":
                            env = v.strip().strip('"').strip("'")
                            break
        except Exception:
            pass

    google_module = GoogleModule()
    if env == "local":
        logger.info("Using InternetlessModule for local environment")
        google_module = InternetlessModule()

    modules = (
        SettingsModule(),
        EngineSQLAlchemy(),
        SQLAlchemyModule(),
        SyncModule(),
        google_module,
        UtilModule(),
        TracingModule(),
    )

    return injector.Injector(modules)


def get_session_manager(
    get_session_query: ports.GetSession = fastapi_injector.Injected(ports.GetSession),
    token_data: schemas.TokenData = fastapi.Security(auth.get_token),
) -> session_manager.SessionManager:
    """
    Get the session_manager.
    """
    return session_manager.SessionManager(
        token_data=token_data, get_session_query=get_session_query
    )


def get_speech_to_text(
    version: str,
    settings: Settings,
    storage: ports.Storage,
    language: str = "pt-BR",
) -> ports.SpeechToText:
    """
    Get the speech to text.
    """
    creds_path = settings.get("gcp_stt_credentials", "")
    if settings.get("env", "local") != "prd" and not creds_path:
        creds_path = settings.get("gcp_storage_credentials", "")
    match version:
        case "v2":
            return google.SpeechToTextV2(
                project_id=settings.get("project_id", ""),
                creds_path=creds_path,
                storage=storage,
                language=language,
            )
        case "v1":
            return google.SpeechToText(
                project_id=settings.get("project_id", ""),
                creds_path=creds_path,
                storage=storage,
                language=language,
            )
        case "v2chirp":
            upgrade_enabled = is_gemini_4_upgrade_enabled(settings)
            default_region = "us" if upgrade_enabled else "us-central1"
            default_model = "chirp_3" if upgrade_enabled else "chirp"
            return google.SpeechToTextV2Chirp(
                project_id=settings.get("project_id", ""),
                creds_path=creds_path,
                storage=storage,
                language=language,
                region=settings.get("stt_chirp_location") or default_region,
                model_type=settings.get("stt_chirp_model") or default_model,
            )
        case _:
            raise ValueError("Invalid version")
