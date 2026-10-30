
from fastapi import FastAPI

from backend.app.core.config import settings
from backend.app.api.routes import documents, health


app = FastAPI(
    title=f"{settings.APP_NAME} API",
    description="Intelligent Document Verification Platform",
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
)


@app.get("/", tags=["Home"])
def home():
    return {
        "application": settings.APP_NAME,
        "message": "Welcome to VeriFlow X API",
        "version": settings.APP_VERSION,
    }


app.include_router(
    health.router,
    prefix=settings.API_PREFIX,
)

app.include_router(
    documents.router,
    prefix=settings.API_PREFIX,
)
