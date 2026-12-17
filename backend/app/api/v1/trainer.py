"""Trainer Evidence Dossier and HITL Verdict Override endpoints (/api/v1/trainer)."""

from datetime import datetime
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_field
from app.core.rbac import record_audit_event, require_role
from app.db.database import get_db
from app.db.models import Attempt, utcnow
from app.services.webhooks import dispatch_signed_webhook

router = APIRouter(prefix="/trainer", tags=["Trainer Evidence Dossier & HITL"])


class CheatingLogEntryOut(BaseModel):
    id: int
    event_type: str
    penalty_points: int
    metadata_json: dict[str, Any]
    detected_at: datetime


class TrainerDossierEntry(BaseModel):
    attempt_id: int
    status: str
    employee_code: str
    associate_name: str
    associate_email: str
    client_account: str
    ticket_key: str
    scenario_title: str
    submitted_code: Optional[str]
    git_diff: Optional[str]
    interview_transcript: Optional[str]
    tests_passed: Optional[bool]
    test_logs: Optional[str]
    cheating_logs: list[CheatingLogEntryOut]
    agent_trace: list[dict[str, Any]]
    micro_lesson_md: Optional[str]
    comprehension_score: float
    raw_score: float
    negative_marks: float
    final_score: float
    verdict: str
    trainer_note: Optional[str]
    created_at: datetime
    evaluated_at: Optional[datetime]


class TrainerOverrideRequest(BaseModel):
    verdict: Literal["DEPLOY", "DEPLOY_WITH_TRAINING", "ESCALATE_TO_TRAINER"]
    trainer_note: str = ""


class TrainerOverrideResponse(BaseModel):
    attempt_id: int
    status: str
    verdict: str
    trainer_note: Optional[str]
    webhook_event_id: int


@router.get("/dossier", response_model=list[TrainerDossierEntry])
def get_trainer_dossier(
    _role: str = Depends(
        require_role(
            "trainer",
            action="VIEW_TRAINER_DOSSIER",
            resource_type="Attempt",
            resource_id="all",
        )
    ),
    db: Session = Depends(get_db),
) -> list[TrainerDossierEntry]:
    """Return full decrypted Evidence Dossier across all attempts (requires X-User-Role: trainer)."""
    attempts = db.query(Attempt).order_by(Attempt.created_at.desc(), Attempt.id.desc()).all()
    entries: list[TrainerDossierEntry] = []

    for att in attempts:
        assoc = att.associate
        cart = att.cartridge
        bp = cart.blueprint
        acc = bp.account

        entries.append(
            TrainerDossierEntry(
                attempt_id=att.id,
                status=att.status,
                employee_code=assoc.employee_code,
                associate_name=assoc.name,
                associate_email=assoc.email,
                client_account=acc.name,
                ticket_key=bp.ticket_key,
                scenario_title=bp.title,
                submitted_code=decrypt_field(att.encrypted_submitted_code),
                git_diff=decrypt_field(att.encrypted_git_diff),
                interview_transcript=decrypt_field(att.encrypted_transcript),
                tests_passed=att.tests_passed,
                test_logs=att.test_logs,
                cheating_logs=[
                    CheatingLogEntryOut(
                        id=cl.id,
                        event_type=cl.event_type,
                        penalty_points=cl.penalty_points,
                        metadata_json=cl.metadata_json,
                        detected_at=cl.detected_at,
                    )
                    for cl in att.cheating_logs
                ],
                agent_trace=att.agent_trace or [],
                micro_lesson_md=att.micro_lesson_md,
                comprehension_score=att.comprehension_score,
                raw_score=att.raw_score,
                negative_marks=att.negative_marks,
                final_score=att.final_score,
                verdict=att.verdict,
                trainer_note=att.trainer_note,
                created_at=att.created_at,
                evaluated_at=att.evaluated_at,
            )
        )

    return entries


@router.post("/attempts/{attempt_id}/override", response_model=TrainerOverrideResponse)
async def override_attempt_verdict(
    attempt_id: int,
    req: TrainerOverrideRequest,
    role: str = Depends(
        require_role(
            "trainer",
            action="TRAINER_VERDICT_OVERRIDE_CHECK",
            resource_type="Attempt",
            resource_id="override",
        )
    ),
    db: Session = Depends(get_db),
) -> TrainerOverrideResponse:
    """Human-in-the-loop Trainer override of an associate's deployment verdict."""
    attempt = db.query(Attempt).filter(Attempt.id == attempt_id).first()
    if not attempt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found.")

    attempt.verdict = req.verdict
    attempt.trainer_note = req.trainer_note
    attempt.status = "OVERRIDDEN"
    if attempt.evaluated_at is None:
        attempt.evaluated_at = utcnow()
    db.commit()

    record_audit_event(
        db=db,
        actor_role=role,
        action="TRAINER_VERDICT_OVERRIDE",
        resource_type="Attempt",
        resource_id=str(attempt.id),
    )

    bp = attempt.cartridge.blueprint
    acc = bp.account
    assoc = attempt.associate
    blocking_gaps = [] if req.verdict == "DEPLOY" else list(bp.skill_tags or [])

    webhook_row = await dispatch_signed_webhook(
        db=db,
        event_type="verdict.overridden",
        payload={
            "event_type": "verdict.overridden",
            "attempt_id": attempt.id,
            "employee_code": assoc.employee_code,
            "associate_name": assoc.name,
            "client_account": acc.name,
            "ticket_key": bp.ticket_key,
            "verdict": attempt.verdict,
            "final_score": attempt.final_score,
            "trainer_note": req.trainer_note,
            "blocking_gaps": blocking_gaps,
            "failed_skills": blocking_gaps,
        },
    )

    return TrainerOverrideResponse(
        attempt_id=attempt.id,
        status=attempt.status,
        verdict=attempt.verdict,
        trainer_note=attempt.trainer_note,
        webhook_event_id=webhook_row.id,
    )
