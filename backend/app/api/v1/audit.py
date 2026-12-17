"""Cryptographic encryption proof & immutable AuditLog inspection (/api/v1/audit)."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.crypto import decrypt_field, hash_payload
from app.core.rbac import record_audit_event
from app.db.database import get_db
from app.db.models import Account, Attempt, AuditLog

router = APIRouter(prefix="/audit", tags=["Security & Audit Trail"])


class AccountGuidelineProof(BaseModel):
    account_slug: str
    raw_db_ciphertext: str
    authorized_decrypted_text: str
    plaintext_sha256: str


class AttemptEncryptionProof(BaseModel):
    attempt_id: int
    employee_code: str
    associate_name: str
    ticket_key: str
    raw_db_ciphertext: dict[str, Optional[str]]
    authorized_decrypted_view: dict[str, Optional[str]]


class AuditLogEntryOut(BaseModel):
    id: int
    actor_role: str
    action: str
    resource_type: str
    resource_id: Optional[str]
    created_at: datetime


class EncryptionProofResponse(BaseModel):
    cipher_suite: str
    account_guidelines_proof: list[AccountGuidelineProof]
    attempt_artifacts_proof: list[AttemptEncryptionProof]
    recent_audit_logs: list[AuditLogEntryOut]


@router.get("/encryption-proof", response_model=EncryptionProofResponse)
def get_encryption_proof(
    x_user_role: str = Header(default="trainer", alias="X-User-Role"),
    db: Session = Depends(get_db),
) -> EncryptionProofResponse:
    """
    Side-by-side security inspection payload comparing raw AES-256 Fernet ciphertext
    stored in the database against authorized decrypted output + immutable AuditLog entries.
    Strict RBAC: `admin` role is denied access to decrypted code/transcript artifacts.
    """
    role = x_user_role.strip().lower()
    if role == "admin":
        record_audit_event(
            db=db,
            actor_role=role,
            action="DENIED_VIEW_ENCRYPTION_PROOF",
            resource_type="Attempt",
            resource_id="all",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role is restricted to /api/v1/admin/marks only.",
        )

    record_audit_event(
        db=db,
        actor_role=role,
        action="VIEW_ENCRYPTION_PROOF",
        resource_type="SecurityAudit",
        resource_id="encryption_proof",
    )

    accounts = db.query(Account).order_by(Account.id.asc()).all()
    guideline_proofs: list[AccountGuidelineProof] = []
    for acc in accounts:
        decrypted = decrypt_field(acc.encrypted_guidelines) or ""
        guideline_proofs.append(
            AccountGuidelineProof(
                account_slug=acc.slug,
                raw_db_ciphertext=acc.encrypted_guidelines,
                authorized_decrypted_text=decrypted,
                plaintext_sha256=hash_payload(decrypted),
            )
        )

    attempts = (
        db.query(Attempt)
        .filter(Attempt.encrypted_submitted_code.isnot(None))
        .order_by(Attempt.id.desc())
        .all()
    )
    attempt_proofs: list[AttemptEncryptionProof] = []
    for att in attempts:
        attempt_proofs.append(
            AttemptEncryptionProof(
                attempt_id=att.id,
                employee_code=att.associate.employee_code,
                associate_name=att.associate.name,
                ticket_key=att.cartridge.blueprint.ticket_key,
                raw_db_ciphertext={
                    "encrypted_submitted_code": att.encrypted_submitted_code,
                    "encrypted_git_diff": att.encrypted_git_diff,
                    "encrypted_transcript": att.encrypted_transcript,
                },
                authorized_decrypted_view={
                    "submitted_code": decrypt_field(att.encrypted_submitted_code),
                    "git_diff": decrypt_field(att.encrypted_git_diff),
                    "transcript": decrypt_field(att.encrypted_transcript),
                },
            )
        )

    logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(25).all()
    audit_entries = [
        AuditLogEntryOut(
            id=log.id,
            actor_role=log.actor_role,
            action=log.action,
            resource_type=log.resource_type,
            resource_id=log.resource_id,
            created_at=log.created_at,
        )
        for log in logs
    ]

    return EncryptionProofResponse(
        cipher_suite="AES-256 Fernet (cryptography.fernet) + SHA-256",
        account_guidelines_proof=guideline_proofs,
        attempt_artifacts_proof=attempt_proofs,
        recent_audit_logs=audit_entries,
    )
