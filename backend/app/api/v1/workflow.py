"""LangGraph multi-agent workflow endpoints (/api/v1/attempts/{id}/generate-questions, /evaluate)."""

import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.agents.graph import run_full_evaluation_graph, run_question_generation_graph
from app.core.crypto import decrypt_field, encrypt_field
from app.core.rbac import ALLOWED_ROLES, record_audit_event
from app.db.database import get_db
from app.db.models import Attempt, CheatingLog, utcnow
from app.services.webhooks import dispatch_signed_webhook

router = APIRouter(prefix="/attempts", tags=["Multi-Agent Evaluation Workflow"])


def _authorize_workflow_actor(
    x_user_role: str = Header(default="associate", alias="X-User-Role"),
    db: Session = Depends(get_db),
) -> str:
    role = x_user_role.strip().lower()
    if role not in ALLOWED_ROLES or role == "admin":
        record_audit_event(
            db=db,
            actor_role=role,
            action="DENIED_WORKFLOW_ACCESS",
            resource_type="Attempt",
            resource_id="all",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Role is not permitted to invoke evaluation workflows.",
        )
    return role


class GenerateQuestionsRequest(BaseModel):
    submitted_code: Optional[str] = None


class GenerateQuestionsResponse(BaseModel):
    attempt_id: int
    tests_passed: bool
    test_logs: str
    git_diff: str
    interrogator_questions: list[str]
    agent_trace: list[dict[str, Any]]


class EvaluateAttemptRequest(BaseModel):
    submitted_code: str
    associate_answers: list[str] = Field(default_factory=list)


class EvaluateAttemptResponse(BaseModel):
    attempt_id: int
    status: str
    tests_passed: bool
    test_logs: str
    git_diff: str
    interrogator_questions: list[str]
    comprehension_score: float
    comprehension_rationale: str
    micro_lesson_md: Optional[str]
    raw_score: float
    negative_marks: float
    final_score: float
    verdict: str
    blocking_gaps: list[str]
    agent_trace: list[dict[str, Any]]
    webhook_event_id: int


@router.post("/{attempt_id}/generate-questions", response_model=GenerateQuestionsResponse)
def generate_questions(
    attempt_id: int,
    req: GenerateQuestionsRequest,
    role: str = Depends(_authorize_workflow_actor),
    db: Session = Depends(get_db),
) -> GenerateQuestionsResponse:
    """Run Node 1 (SandboxEvalAgent) -> Node 2 (GroqDiffInterrogatorAgent) for diff-anchored Qs."""
    attempt = db.query(Attempt).filter(Attempt.id == attempt_id).first()
    if not attempt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found.")

    cartridge = attempt.cartridge
    blueprint = cartridge.blueprint
    account = blueprint.account

    code_to_eval = (
        req.submitted_code
        if req.submitted_code is not None
        else (decrypt_field(attempt.encrypted_submitted_code) or cartridge.starter_code)
    )

    state_out = run_question_generation_graph(
        {
            "attempt_id": attempt.id,
            "account_name": account.name,
            "ticket_key": blueprint.ticket_key,
            "target_skills": blueprint.skill_tags,
            "guidelines_text": decrypt_field(account.encrypted_guidelines) or "",
            "filename": cartridge.filename,
            "starter_code": cartridge.starter_code,
            "submitted_code": code_to_eval,
            "hidden_tests": cartridge.hidden_tests,
            "docker_image": cartridge.docker_image,
            "associate_answers": None,
            "negative_marks": float(attempt.negative_marks or 0.0),
            "agent_trace": [],
        }
    )

    attempt.encrypted_submitted_code = encrypt_field(code_to_eval)
    attempt.encrypted_git_diff = encrypt_field(state_out["git_diff"])
    attempt.tests_passed = bool(state_out["tests_passed"])
    attempt.test_logs = state_out["test_logs"]
    attempt.agent_trace = state_out["agent_trace"]
    db.commit()

    record_audit_event(
        db=db,
        actor_role=role,
        action="GENERATE_INTERROGATION_QUESTIONS",
        resource_type="Attempt",
        resource_id=str(attempt.id),
    )
    if state_out.get("redactions_applied"):
        record_audit_event(
            db=db,
            actor_role=role,
            action="PRIVACY_GATEWAY_REDACTION",
            resource_type="Attempt",
            resource_id=str(attempt.id),
        )

    return GenerateQuestionsResponse(
        attempt_id=attempt.id,
        tests_passed=bool(state_out["tests_passed"]),
        test_logs=state_out["test_logs"],
        git_diff=state_out["git_diff"],
        interrogator_questions=state_out["interrogator_questions"],
        agent_trace=state_out["agent_trace"],
    )


@router.post("/{attempt_id}/evaluate", response_model=EvaluateAttemptResponse)
async def evaluate_attempt(
    attempt_id: int,
    req: EvaluateAttemptRequest,
    role: str = Depends(_authorize_workflow_actor),
    db: Session = Depends(get_db),
) -> EvaluateAttemptResponse:
    """Run full 4-node LangGraph evaluation, encrypt artifacts, persist scores, and fire UC1 webhook."""
    attempt = db.query(Attempt).filter(Attempt.id == attempt_id).first()
    if not attempt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found.")

    cartridge = attempt.cartridge
    blueprint = cartridge.blueprint
    account = blueprint.account
    associate = attempt.associate

    authoritative_neg = float(
        db.query(func.coalesce(func.sum(CheatingLog.penalty_points), 0))
        .filter(CheatingLog.attempt_id == attempt.id)
        .scalar()
        or 0
    )

    state_out = run_full_evaluation_graph(
        {
            "attempt_id": attempt.id,
            "account_name": account.name,
            "ticket_key": blueprint.ticket_key,
            "target_skills": blueprint.skill_tags,
            "guidelines_text": decrypt_field(account.encrypted_guidelines) or "",
            "filename": cartridge.filename,
            "starter_code": cartridge.starter_code,
            "submitted_code": req.submitted_code,
            "hidden_tests": cartridge.hidden_tests,
            "docker_image": cartridge.docker_image,
            "associate_answers": req.associate_answers,
            "negative_marks": authoritative_neg,
            "agent_trace": [],
        }
    )

    transcript_obj = {
        "questions": state_out["interrogator_questions"],
        "answers": req.associate_answers,
        "comprehension_score": state_out["comprehension_score"],
        "rationale": state_out.get("comprehension_rationale", ""),
    }

    attempt.encrypted_submitted_code = encrypt_field(req.submitted_code)
    attempt.encrypted_git_diff = encrypt_field(state_out["git_diff"])
    attempt.encrypted_transcript = encrypt_field(json.dumps(transcript_obj, indent=2))

    attempt.tests_passed = bool(state_out["tests_passed"])
    attempt.test_logs = state_out["test_logs"]
    attempt.comprehension_score = float(state_out["comprehension_score"])
    attempt.raw_score = float(state_out["raw_score"])
    attempt.negative_marks = authoritative_neg
    attempt.final_score = float(state_out["final_score"])
    attempt.verdict = str(state_out["verdict"])
    attempt.micro_lesson_md = state_out.get("micro_lesson_md")
    attempt.agent_trace = state_out["agent_trace"]
    attempt.status = "EVALUATED"
    attempt.evaluated_at = utcnow()
    db.commit()

    record_audit_event(
        db=db,
        actor_role=role,
        action="ATTEMPT_EVALUATED",
        resource_type="Attempt",
        resource_id=str(attempt.id),
    )
    if state_out.get("redactions_applied"):
        record_audit_event(
            db=db,
            actor_role=role,
            action="PRIVACY_GATEWAY_REDACTION",
            resource_type="Attempt",
            resource_id=str(attempt.id),
        )

    blocking_gaps = list(state_out.get("blocking_gaps") or [])
    webhook_row = await dispatch_signed_webhook(
        db=db,
        event_type="verdict.issued",
        payload={
            "event_type": "verdict.issued",
            "attempt_id": attempt.id,
            "employee_code": associate.employee_code,
            "associate_name": associate.name,
            "client_account": account.name,
            "ticket_key": blueprint.ticket_key,
            "verdict": attempt.verdict,
            "raw_score": attempt.raw_score,
            "negative_marks": attempt.negative_marks,
            "final_score": attempt.final_score,
            "blocking_gaps": blocking_gaps,
            "failed_skills": blocking_gaps,
            "micro_lesson_md": attempt.micro_lesson_md,
        },
    )

    return EvaluateAttemptResponse(
        attempt_id=attempt.id,
        status=attempt.status,
        tests_passed=bool(attempt.tests_passed),
        test_logs=attempt.test_logs or "",
        git_diff=state_out["git_diff"],
        interrogator_questions=state_out["interrogator_questions"],
        comprehension_score=attempt.comprehension_score,
        comprehension_rationale=state_out.get("comprehension_rationale", ""),
        micro_lesson_md=attempt.micro_lesson_md,
        raw_score=attempt.raw_score,
        negative_marks=attempt.negative_marks,
        final_score=attempt.final_score,
        verdict=attempt.verdict,
        blocking_gaps=blocking_gaps,
        agent_trace=attempt.agent_trace,
        webhook_event_id=webhook_row.id,
    )
