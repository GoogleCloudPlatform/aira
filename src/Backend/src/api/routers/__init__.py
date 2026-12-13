"""
Folder for all routers.
"""

from .auth.endpoints import router as auth_router
from .dashboard.endpoints import router as dashboard_router
from .endpoints import router as base_router
from .exams.endpoints import router as exams_router
from .groups.endpoints import router as groups_router
from .locations.endpoints import router as locations_router
from .organizations.endpoints import router as organizations_router
from .processor.endpoints import router as processor_router
from .roles.endpoints import router as roles_router
from .schemas import PubsubMessage, PubsubRequest
from .series.endpoints import router as series_router
from .shifts.endpoints import router as shifts_router
from .tutorials.endpoints import router as tutorials_router
from .users.endpoints import router as users_router
from .knowledge_base.endpoints import router as knowledge_base_router
from .pedagogical_rubrics.endpoints import router as pedagogical_rubrics_router
from .reference_materials.endpoints import router as reference_materials_router

__all__ = (
    "auth_router",
    "base_router",
    "dashboard_router",
    "exams_router",
    "groups_router",
    "locations_router",
    "organizations_router",
    "processor_router",
    "roles_router",
    "series_router",
    "shifts_router",
    "users_router",
    "tutorials_router",
    "knowledge_base_router",
    "pedagogical_rubrics_router",
    "reference_materials_router",
    "PubsubRequest",
    "PubsubMessage",
)

