"""SQLAlchemy 2.0 engine with PostgreSQL primary and automatic local SQLite (skillora.db) fallback."""

import logging
from typing import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger("skillora.db")


class Base(DeclarativeBase):
    """Declarative base for multi-tenant SQLAlchemy models."""


def _create_resilient_engine() -> tuple[Engine, str]:
    settings = get_settings()
    primary_url = settings.DATABASE_URL

    if primary_url and not primary_url.startswith("sqlite"):
        try:
            pg_engine = create_engine(
                primary_url,
                pool_pre_ping=True,
                connect_args={"connect_timeout": 3},
            )
            with pg_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("Database engine initialized: PostgreSQL primary.")
            return pg_engine, "postgresql"
        except Exception as exc:
            logger.warning(
                "PostgreSQL unavailable (%s). Activating automatic SQLite fallback (%s).",
                exc,
                settings.SQLITE_FALLBACK_URL,
            )

    sqlite_url = primary_url if primary_url.startswith("sqlite") else settings.SQLITE_FALLBACK_URL
    sqlite_engine = create_engine(
        sqlite_url,
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )
    logger.info("Database engine initialized: SQLite (%s).", sqlite_url)
    return sqlite_engine, "sqlite"


engine, DB_BACKEND = _create_resilient_engine()
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Create all tables and the read-only admin_marks_view."""
    from app.db import models  # noqa: F401 - ensure models are registered

    Base.metadata.create_all(bind=engine)

    with engine.begin() as conn:
        if DB_BACKEND == "postgresql":
            try:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            except Exception:
                logger.info("pgvector extension check skipped.")

        conn.execute(text("DROP VIEW IF EXISTS admin_marks_view"))
        conn.execute(
            text(
                """
                CREATE VIEW admin_marks_view AS
                SELECT
                    att.id AS attempt_id,
                    assoc.employee_code AS employee_code,
                    assoc.name AS associate_name,
                    acc.name AS client_account,
                    bp.ticket_key AS ticket_key,
                    att.raw_score AS raw_score,
                    att.negative_marks AS negative_marks,
                    att.final_score AS final_score,
                    att.verdict AS verdict,
                    att.evaluated_at AS evaluated_at
                FROM attempts att
                INNER JOIN associates assoc ON att.associate_id = assoc.id
                INNER JOIN stack_cartridges sc ON att.cartridge_id = sc.id
                INNER JOIN case_study_blueprints bp ON sc.blueprint_id = bp.id
                INNER JOIN accounts acc ON bp.account_id = acc.id
                WHERE att.verdict != 'PENDING'
                """
            )
        )


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped SQLAlchemy session per HTTP request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
