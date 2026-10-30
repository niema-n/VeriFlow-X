
from fastapi import APIRouter

from backend.app.core.config import settings


router = APIRouter(
    tags=["System"],
)


@router.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


@router.get("/system/info")
def system_info():
    return {
        "project": settings.APP_NAME,
        "backend": "FastAPI",
        "version": settings.APP_VERSION,
        "modules": [
            "Document Management",
            "OCR & Extraction",
            "Smart Matching",
            "Risk Detection",
            "Approval Workflow",
            "AI Analytics",
        ],
    }
