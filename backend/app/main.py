import logging

from fastapi import Depends, FastAPI

from backend.app.core.config import settings
from backend.app.api.routes import anomalies, audit_log, auth, batches, captures, connectors, dashboard, documents, exports, health, invoices, line_items, line_reviews, matching, procurement, users
from backend.app.security.audit import RedactingFilter
from backend.app.security.deps import authorize
from backend.app.security.middleware import RequestContextMiddleware

SECURED = [Depends(authorize)]  # P5.2 : classification fermée par défaut, appliquée à chaque routeur


def create_app(local: bool | None = None) -> FastAPI:
    """``local`` : expose les routes réservées au développement local (corrections, exports, connecteurs, captures...).
    Par défaut, selon APP_ENV=local et ENABLE_LOCAL_INVOICE_CORRECTIONS ; les tests P5 le forcent pour qualifier l'application complète."""
    if local is None:
        local = settings.APP_ENV == "local" and settings.ENABLE_LOCAL_INVOICE_CORRECTIONS
    application = FastAPI(
        title=f"{settings.APP_NAME} API",
        description="Intelligent Document Verification Platform",
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        # P5.4 : pas de documentation interactive en production.
        docs_url="/docs" if settings.APP_ENV != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.APP_ENV != "production" else None,
    )
    application.add_middleware(RequestContextMiddleware)
    for name in ("veriflow.audit", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).addFilter(RedactingFilter())
    if not settings.AUTH_ENABLED:
        logging.getLogger("veriflow.audit").warning("AUTHENTIFICATION DESACTIVEE (developpement local uniquement).")

    @application.get("/", tags=["Home"])
    def home():
        return {
            "application": settings.APP_NAME,
            "message": "Welcome to VeriFlow X API",
            "version": settings.APP_VERSION,
        }

    prefix = settings.API_PREFIX
    for router in (health.router, auth.router, users.router, audit_log.router, documents.router, dashboard.router, line_reviews.router, batches.router,
                   batches.stream_router, line_items.router, procurement.router, anomalies.router):  # procurement : B1, lecture seule
        application.include_router(router, prefix=prefix, dependencies=SECURED)

    # Absentes de l'API et de Swagger par défaut, y compris en production.
    if local:
        for router in (invoices.router, exports.router, line_items.write_router, matching.router, connectors.router, captures.router):
            application.include_router(router, prefix=prefix, dependencies=SECURED)

        if settings.CONNECTOR_SCHEDULER_ENABLED:  # P3.11 : synchronisation périodique, désactivée par défaut
            import asyncio

            @application.on_event("startup")
            async def start_connector_scheduler():
                application.state.connector_scheduler = asyncio.create_task(connectors.scheduler_loop())

            @application.on_event("shutdown")
            async def stop_connector_scheduler():
                task = getattr(application.state, "connector_scheduler", None)
                if task is not None:
                    task.cancel()
    return application


app = create_app()
