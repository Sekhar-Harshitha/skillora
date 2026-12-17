"""FastAPI application entrypoint for Skillora 2.0 (Phase 1 + Phase 2)."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import accounts, admin, attempts, audit, lms_interconnect, trainer, workflow
from app.core.config import configure_logging, get_settings
from app.db.database import DB_BACKEND, SessionLocal, init_db
from app.db.seed import seed_database
from app.services.webhooks import register_local_app

logger = configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing Skillora 2.0 database, enterprise seed state, and webhook interconnect...")
    init_db()
    with SessionLocal() as db:
        seed_database(db)
    register_local_app(app)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_TITLE,
        description=(
            "Enterprise AI-Powered Prep & Deploy Portal for Account-Ready Associates "
            "(Virtusa Jatayu Season 6, Use Case 2) interconnected with Use Case 1 (Smart LMS)."
        ),
        version=settings.APP_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["*"],
    )

    app.include_router(accounts.router, prefix=settings.API_V1_PREFIX)
    app.include_router(attempts.router, prefix=settings.API_V1_PREFIX)
    app.include_router(workflow.router, prefix=settings.API_V1_PREFIX)
    app.include_router(trainer.router, prefix=settings.API_V1_PREFIX)
    app.include_router(lms_interconnect.router, prefix=settings.API_V1_PREFIX)
    app.include_router(admin.router, prefix=settings.API_V1_PREFIX)
    app.include_router(audit.router, prefix=settings.API_V1_PREFIX)

    @app.get("/health", tags=["System Health"])
    def health_check() -> dict:
        return {
            "status": "healthy",
            "service": settings.APP_TITLE,
            "version": settings.APP_VERSION,
            "database_backend": DB_BACKEND,
            "sandbox_mode": settings.SANDBOX_MODE,
        }

    return app


app = create_app()
