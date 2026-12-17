"""Multi-tenant enterprise database models for Skillora 2.0 (Phase 1)."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Account(Base):
    """Multi-tenant client account configuration with AES-256 encrypted engagement guidelines."""

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    industry: Mapped[str] = mapped_column(String(100), nullable=False)
    stack_config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    critical_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    sla_target_score: Mapped[int] = mapped_column(Integer, nullable=False, default=75)
    encrypted_guidelines: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    blueprints: Mapped[list["CaseStudyBlueprint"]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )


class CaseStudyBlueprint(Base):
    """Zero-IP synthetic Jira-style production incident blueprint scoped to an Account."""

    __tablename__ = "case_study_blueprints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ticket_key: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(30), nullable=False)  # P1-Critical, P2-High
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    incident_summary_md: Mapped[str] = mapped_column(Text, nullable=False)
    rubric_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    skill_tags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    account: Mapped["Account"] = relationship(back_populates="blueprints")
    cartridges: Mapped[list["StackCartridge"]] = relationship(
        back_populates="blueprint", cascade="all, delete-orphan"
    )


class StackCartridge(Base):
    """Executable runtime stack cartridge attached to a CaseStudyBlueprint."""

    __tablename__ = "stack_cartridges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    blueprint_id: Mapped[int] = mapped_column(
        ForeignKey("case_study_blueprints.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stack_tag: Mapped[str] = mapped_column(String(80), nullable=False)
    filename: Mapped[str] = mapped_column(String(120), nullable=False)
    docker_image: Mapped[str] = mapped_column(String(120), nullable=False, default="python:3.11-slim")
    starter_code: Mapped[str] = mapped_column(Text, nullable=False)
    reference_fix: Mapped[str] = mapped_column(Text, nullable=False)
    hidden_tests: Mapped[str] = mapped_column(Text, nullable=False)
    is_validated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    blueprint: Mapped["CaseStudyBlueprint"] = relationship(back_populates="cartridges")
    attempts: Mapped[list["Attempt"]] = relationship(back_populates="cartridge")


class Associate(Base):
    """Enterprise associate profile with biometric attestation state."""

    __tablename__ = "associates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    employee_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    role_track: Mapped[str] = mapped_column(String(120), nullable=False)
    baseline_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    biometric_status: Mapped[str] = mapped_column(String(30), nullable=False, default="PENDING")
    biometric_provider: Mapped[str] = mapped_column(String(60), nullable=False, default="webauthn_fido2")

    attempts: Mapped[list["Attempt"]] = relationship(back_populates="associate")


class Attempt(Base):
    """Associate evaluation attempt with AES-256 encrypted code, git diff, and transcript."""

    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    associate_id: Mapped[int] = mapped_column(
        ForeignKey("associates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cartridge_id: Mapped[int] = mapped_column(
        ForeignKey("stack_cartridges.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="IN_PROGRESS")

    encrypted_submitted_code: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    encrypted_git_diff: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    encrypted_transcript: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    tests_passed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    test_logs: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    comprehension_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    raw_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    negative_marks: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    final_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    verdict: Mapped[str] = mapped_column(String(40), nullable=False, default="PENDING")

    micro_lesson_md: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agent_trace: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    trainer_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    evaluated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    associate: Mapped["Associate"] = relationship(back_populates="attempts")
    cartridge: Mapped["StackCartridge"] = relationship(back_populates="attempts")
    cheating_logs: Mapped[list["CheatingLog"]] = relationship(
        back_populates="attempt", cascade="all, delete-orphan"
    )


class CheatingLog(Base):
    """Persisted proctoring / anti-cheating violations contributing negative marks."""

    __tablename__ = "cheating_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)  # TAB_SWITCH, WINDOW_BLUR, LARGE_PASTE
    penalty_points: Mapped[int] = mapped_column(Integer, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    attempt: Mapped["Attempt"] = relationship(back_populates="cheating_logs")


class WebhookEvent(Base):
    """Outbound/inbound HMAC-SHA256 webhook log interconnecting Use Case 2 and Use Case 1 (Smart LMS)."""

    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    target_system: Mapped[str] = mapped_column(String(80), nullable=False, default="UseCase1-SmartLMS")
    signature: Mapped[str] = mapped_column(String(180), nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    payload_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    """Immutable audit trail for RBAC enforcement and cryptographic access events."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_role: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
