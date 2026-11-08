from fastapi import APIRouter

from app.api.v1.endpoints.analytics import router as analytics_router
from app.api.v1.endpoints.agent import router as agent_router
from app.api.v1.endpoints.applications import router as applications_router
from app.api.v1.endpoints.automation import router as automation_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.cover_letters import router as cover_letters_router
from app.api.v1.endpoints.dashboard import router as dashboard_router
from app.api.v1.endpoints.gmail import router as gmail_router
from app.api.v1.endpoints.interviews import router as interviews_router
from app.api.v1.endpoints.jobs import router as jobs_router
from app.api.v1.endpoints.job_discovery import router as job_discovery_router
from app.api.v1.endpoints.recommendations import router as recommendations_router
from app.api.v1.endpoints.reminders import router as reminders_router
from app.api.v1.endpoints.resumes import router as resumes_router
from app.api.v1.endpoints.system import router as system_router

api_router = APIRouter()
api_router.include_router(analytics_router)
api_router.include_router(agent_router)
api_router.include_router(auth_router)
api_router.include_router(dashboard_router)
api_router.include_router(cover_letters_router)
api_router.include_router(gmail_router)
api_router.include_router(jobs_router)
api_router.include_router(interviews_router)
api_router.include_router(reminders_router)
api_router.include_router(job_discovery_router)
api_router.include_router(recommendations_router)
api_router.include_router(applications_router)
api_router.include_router(automation_router)
api_router.include_router(resumes_router)
api_router.include_router(system_router)
