"""Use Case 1 (Smart LMS) signed webhook receiver and live learning-path feed (/api/v1/lms-uc1)."""

from datetime import datetime
import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import WebhookEvent
from app.services.webhooks import verify_hmac_signature

logger = logging.getLogger("skillora.lms_uc1")

router = APIRouter(prefix="/lms-uc1", tags=["Use Case 1: Smart LMS Interconnect"])

VERIFIED_INBOX_TARGET = "UseCase1-SmartLMS-Verified"


class LearningPathAssignment(BaseModel):
    course_code: str
    title: str
    reason: str
    priority: str


class SmartLmsFeedItem(BaseModel):
    id: int
    event_type: str
    signature: str
    signature_verified: bool
    learning_paths: list[LearningPathAssignment]
    payload: dict[str, Any]
    received_at: datetime


def _map_to_learning_paths(event_type: str, payload: dict[str, Any]) -> list[dict[str, str]]:
    """Map Skillora cheating alerts or failed skills into structured Smart LMS remediation tracks."""
    paths: list[dict[str, str]] = []

    if event_type == "cheating.detected":
        violation = payload.get("event_type", "INTEGRITY_ALERT")
        penalty = payload.get("penalty_points", 0)
        paths.append(
            {
                "course_code": "LMS-SEC-101",
                "title": "Engineering Assessment Integrity & Proctored Compliance Lab",
                "reason": f"Triggered by {violation} (-{penalty} marks) on attempt #{payload.get('attempt_id')}",
                "priority": "HIGH",
            }
        )

    for skill in (payload.get("failed_skills") or payload.get("blocking_gaps") or []):
        paths.append(
            {
                "course_code": f"LMS-SKILL-{abs(hash(skill)) % 900 + 100}",
                "title": f"Remediation Track: {skill}",
                "reason": f"Triggered by {event_type} ({payload.get('verdict', 'EVALUATED')}) on {payload.get('ticket_key', 'scenario')}",
                "priority": "HIGH",
            }
        )

    if payload.get("verdict") == "ESCALATE_TO_TRAINER":
        paths.append(
            {
                "course_code": "LMS-MENTOR-900",
                "title": "Principal Trainer 1-on-1 Integrity & Architecture Review",
                "reason": f"Escalated on {payload.get('ticket_key', 'scenario')} (attempt #{payload.get('attempt_id')})",
                "priority": "CRITICAL",
            }
        )

    if not paths:
        paths.append(
            {
                "course_code": "LMS-ONBOARD-200",
                "title": "Meridian FinTech Core — Day-1 Production Readiness Verification",
                "reason": f"Telemetry event '{event_type}' logged from Skillora 2.0",
                "priority": "NORMAL",
            }
        )

    return paths


@router.post("/webhook-receiver")
async def receive_lms_webhook(
    request: Request,
    x_skillora_signature: str = Header(default="", alias="X-Skillora-Signature"),
    x_skillora_event: str = Header(default="", alias="X-Skillora-Event"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Receive an HMAC-SHA256 signed webhook from Skillora 2.0 (Use Case 2).
    Rejects missing or tampered signatures with 401 Unauthorized.
    """
    raw_body = await request.body()
    if not verify_hmac_signature(raw_body, x_skillora_signature):
        logger.warning("Rejected Smart LMS webhook: invalid X-Skillora-Signature.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or tampered X-Skillora-Signature.",
        )

    payload = json.loads(raw_body.decode("utf-8"))
    event_type = x_skillora_event or str(payload.get("event_type") or "skillora.event")
    learning_paths = _map_to_learning_paths(event_type, payload)

    enriched_payload = {
        **payload,
        "signature_verified": True,
        "learning_paths": learning_paths,
    }
    row = WebhookEvent(
        event_type=event_type,
        target_system=VERIFIED_INBOX_TARGET,
        signature=x_skillora_signature,
        http_status=200,
        payload_json=enriched_payload,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return {
        "accepted": True,
        "event_id": row.id,
        "event_type": event_type,
        "signature_verified": True,
        "learning_paths": learning_paths,
    }


@router.get("/feed", response_model=list[SmartLmsFeedItem])
def get_lms_feed(db: Session = Depends(get_db)) -> list[SmartLmsFeedItem]:
    """Return all cryptographically verified Use Case 1 Smart LMS events in reverse chronological order."""
    rows = (
        db.query(WebhookEvent)
        .filter(WebhookEvent.target_system == VERIFIED_INBOX_TARGET)
        .order_by(WebhookEvent.created_at.desc(), WebhookEvent.id.desc())
        .all()
    )

    items: list[SmartLmsFeedItem] = []
    for r in rows:
        payload = r.payload_json or {}
        raw_paths = payload.get("learning_paths") or []
        items.append(
            SmartLmsFeedItem(
                id=r.id,
                event_type=r.event_type,
                signature=r.signature,
                signature_verified=bool(payload.get("signature_verified", True)),
                learning_paths=[LearningPathAssignment(**lp) for lp in raw_paths],
                payload=payload,
                received_at=r.created_at,
            )
        )
    return items
