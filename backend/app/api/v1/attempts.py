"""Associate attempt lifecycle, ephemeral sandbox execution, and anti-cheating endpoints (/api/v1/attempts)."""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_field, encrypt_field
from app.core.rbac import ALLOWED_ROLES, record_audit_event
from app.db.database import get_db
from app.db.models import Associate, Attempt, CheatingLog, StackCartridge
from app.sandbox.runner import run_in_sandbox
from app.services.webhooks import dispatch_signed_webhook

router = APIRouter(prefix="/attempts", tags=["Attempts & Sandbox Execution"])

PENALTY_RULES: dict[str, int] = {
    "TAB_SWITCH": 5,
    "WINDOW_BLUR": 5,
    "LARGE_PASTE": 10,
}


def _authorize_attempt_actor(
    x_user_role: str = Header(default="associate", alias="X-User-Role"),
    db: Session = Depends(get_db),
) -> str:
    role = x_user_role.strip().lower()
    if role not in ALLOWED_ROLES or role == "admin":
        record_audit_event(
            db=db,
            actor_role=role,
            action="DENIED_ATTEMPT_ACCESS",
            resource_type="Attempt",
            resource_id="all",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Role is not permitted to access associate attempt execution endpoints.",
        )
    return role


class StartAttemptRequest(BaseModel):
    associate_id: int
    cartridge_id: int


class StartAttemptResponse(BaseModel):
    attempt_id: int
    status: str
    associate_id: int
    employee_code: str
    associate_name: str
    account_name: str
    guidelines: str
    ticket_key: str
    severity: str
    title: str
    incident_summary_md: str
    skill_tags: list[str]
    cartridge_id: int
    stack_tag: str
    filename: str
    starter_code: str


class SandboxRunRequest(BaseModel):
    submitted_code: str


class SandboxRunResponse(BaseModel):
    attempt_id: int
    tests_passed: bool
    exit_code: int
    execution_time_ms: int
    test_logs: str
    git_diff: str
    sandbox_mode: str


class CheatEventRequest(BaseModel):
    event_type: Literal["TAB_SWITCH", "WINDOW_BLUR", "LARGE_PASTE"]
    metadata: dict[str, Any] = Field(default_factory=dict)


class CheatEventResponse(BaseModel):
    attempt_id: int
    event_type: str
    penalty_applied: int
    total_negative_marks: float
    alert_count: int
    webhook_event_id: int


@router.post("/start", response_model=StartAttemptResponse, status_code=status.HTTP_201_CREATED)
def start_attempt(
    req: StartAttemptRequest,
    role: str = Depends(_authorize_attempt_actor),
    db: Session = Depends(get_db),
) -> StartAttemptResponse:
    """Create an IN_PROGRESS attempt and return ticket metadata, decrypted guidelines, and starter_code."""
    associate = db.query(Associate).filter(Associate.id == req.associate_id).first()
    if not associate:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Associate not found.")

    cartridge = db.query(StackCartridge).filter(StackCartridge.id == req.cartridge_id).first()
    if not cartridge:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="StackCartridge not found.")

    blueprint = cartridge.blueprint
    account = blueprint.account

    attempt = Attempt(
        associate_id=associate.id,
        cartridge_id=cartridge.id,
        status="IN_PROGRESS",
        encrypted_submitted_code=encrypt_field(cartridge.starter_code),
        negative_marks=0.0,
    )
    db.add(attempt)
    db.commit()
    db.refresh(attempt)

    record_audit_event(
        db=db,
        actor_role=role,
        action="ATTEMPT_STARTED",
        resource_type="Attempt",
        resource_id=str(attempt.id),
    )

    return StartAttemptResponse(
        attempt_id=attempt.id,
        status=attempt.status,
        associate_id=associate.id,
        employee_code=associate.employee_code,
        associate_name=associate.name,
        account_name=account.name,
        guidelines=decrypt_field(account.encrypted_guidelines) or "",
        ticket_key=blueprint.ticket_key,
        severity=blueprint.severity,
        title=blueprint.title,
        incident_summary_md=blueprint.incident_summary_md,
        skill_tags=blueprint.skill_tags,
        cartridge_id=cartridge.id,
        stack_tag=cartridge.stack_tag,
        filename=cartridge.filename,
        starter_code=cartridge.starter_code,
    )


@router.post("/{attempt_id}/sandbox-run", response_model=SandboxRunResponse)
def run_attempt_sandbox(
    attempt_id: int,
    req: SandboxRunRequest,
    role: str = Depends(_authorize_attempt_actor),
    db: Session = Depends(get_db),
) -> SandboxRunResponse:
    """Execute submitted_code inside ephemeral sandbox, encrypt artifacts at rest, and return diff & logs."""
    attempt = db.query(Attempt).filter(Attempt.id == attempt_id).first()
    if not attempt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found.")

    cartridge = attempt.cartridge
    settings = get_settings()

    result = run_in_sandbox(
        filename=cartridge.filename,
        starter_code=cartridge.starter_code,
        submitted_code=req.submitted_code,
        hidden_tests=cartridge.hidden_tests,
        docker_image=cartridge.docker_image,
        timeout_sec=settings.SANDBOX_TIMEOUT_SECONDS,
    )

    attempt.encrypted_submitted_code = encrypt_field(req.submitted_code)
    attempt.encrypted_git_diff = encrypt_field(result["git_diff"])
    attempt.tests_passed = result["tests_passed"]
    attempt.test_logs = result["test_logs"]
    db.commit()

    record_audit_event(
        db=db,
        actor_role=role,
        action="SANDBOX_RUN",
        resource_type="Attempt",
        resource_id=str(attempt.id),
    )

    return SandboxRunResponse(
        attempt_id=attempt.id,
        tests_passed=result["tests_passed"],
        exit_code=result["exit_code"],
        execution_time_ms=result["execution_time_ms"],
        test_logs=result["test_logs"],
        git_diff=result["git_diff"],
        sandbox_mode=result["sandbox_mode"],
    )


@router.post("/{attempt_id}/cheat-event", response_model=CheatEventResponse)
async def record_cheat_event(
    attempt_id: int,
    req: CheatEventRequest,
    role: str = Depends(_authorize_attempt_actor),
    db: Session = Depends(get_db),
) -> CheatEventResponse:
    """Persist anti-cheating violation, update negative marks, log audit trail, and fire UC1 webhook."""
    attempt = db.query(Attempt).filter(Attempt.id == attempt_id).first()
    if not attempt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found.")

    penalty = PENALTY_RULES[req.event_type]
    cheat_row = CheatingLog(
        attempt_id=attempt.id,
        event_type=req.event_type,
        penalty_points=penalty,
        metadata_json=req.metadata,
    )
    db.add(cheat_row)
    db.flush()

    total_penalty = float(
        db.query(func.coalesce(func.sum(CheatingLog.penalty_points), 0))
        .filter(CheatingLog.attempt_id == attempt.id)
        .scalar()
        or 0
    )
    alert_count = int(
        db.query(func.count(CheatingLog.id))
        .filter(CheatingLog.attempt_id == attempt.id)
        .scalar()
        or 0
    )

    attempt.negative_marks = total_penalty
    db.commit()

    record_audit_event(
        db=db,
        actor_role=role,
        action="CHEATING_DETECTED",
        resource_type="Attempt",
        resource_id=str(attempt.id),
    )

    blueprint = attempt.cartridge.blueprint
    associate = attempt.associate
    webhook_row = await dispatch_signed_webhook(
        db=db,
        event_type="cheating.detected",
        payload={
            "event_type": req.event_type,
            "attempt_id": attempt.id,
            "employee_code": associate.employee_code,
            "associate_name": associate.name,
            "client_account": blueprint.account.name,
            "ticket_key": blueprint.ticket_key,
            "penalty_points": penalty,
            "total_negative_marks": total_penalty,
            "alert_count": alert_count,
            "metadata": req.metadata,
        },
    )

    return CheatEventResponse(
        attempt_id=attempt.id,
        event_type=req.event_type,
        penalty_applied=penalty,
        total_negative_marks=total_penalty,
        alert_count=alert_count,
        webhook_event_id=webhook_row.id,
    )
