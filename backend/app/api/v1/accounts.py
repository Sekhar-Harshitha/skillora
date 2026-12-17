"""Multi-tenant client accounts, blueprints, stack cartridges, and biometric adapters (/api/v1/accounts)."""

from datetime import datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.biometrics import BIOMETRIC_ADAPTER_REGISTRY, get_biometric_adapter
from app.core.crypto import decrypt_field
from app.core.rbac import record_audit_event
from app.db.database import get_db
from app.db.models import Account, Associate

router = APIRouter(prefix="/accounts", tags=["Accounts & Scenarios"])


class CartridgeOut(BaseModel):
    id: int
    stack_tag: str
    filename: str
    docker_image: str
    starter_code: str
    reference_fix: str
    is_validated: bool


class BlueprintOut(BaseModel):
    id: int
    ticket_key: str
    severity: str
    title: str
    incident_summary_md: str
    rubric_json: dict[str, Any]
    skill_tags: list[str]
    cartridges: list[CartridgeOut]


class AccountOut(BaseModel):
    id: int
    slug: str
    name: str
    industry: str
    stack_config: dict[str, Any]
    critical_skills: list[str]
    sla_target_score: int
    guidelines: Optional[str]
    created_at: datetime
    blueprints: list[BlueprintOut]


def _serialize_account(account: Account, role: str, db: Session) -> AccountOut:
    # Strict RBAC: admin sees marks only, never decrypted client guidelines or source code
    guidelines: Optional[str] = None
    if role != "admin":
        guidelines = decrypt_field(account.encrypted_guidelines)
        record_audit_event(
            db=db,
            actor_role=role,
            action="DECRYPT_GUIDELINE",
            resource_type="Account",
            resource_id=account.slug,
        )

    blueprints_out: list[BlueprintOut] = []
    for bp in account.blueprints:
        cartridges_out = (
            []
            if role == "admin"
            else [
                CartridgeOut(
                    id=c.id,
                    stack_tag=c.stack_tag,
                    filename=c.filename,
                    docker_image=c.docker_image,
                    starter_code=c.starter_code,
                    reference_fix=c.reference_fix,
                    is_validated=c.is_validated,
                )
                for c in bp.cartridges
            ]
        )
        blueprints_out.append(
            BlueprintOut(
                id=bp.id,
                ticket_key=bp.ticket_key,
                severity=bp.severity,
                title=bp.title,
                incident_summary_md=bp.incident_summary_md,
                rubric_json=bp.rubric_json,
                skill_tags=bp.skill_tags,
                cartridges=cartridges_out,
            )
        )

    return AccountOut(
        id=account.id,
        slug=account.slug,
        name=account.name,
        industry=account.industry,
        stack_config=account.stack_config,
        critical_skills=account.critical_skills,
        sla_target_score=account.sla_target_score,
        guidelines=guidelines,
        created_at=account.created_at,
        blueprints=blueprints_out,
    )


@router.get("", response_model=list[AccountOut])
def list_accounts(
    x_user_role: str = Header(default="associate", alias="X-User-Role"),
    db: Session = Depends(get_db),
) -> list[AccountOut]:
    """List multi-tenant client accounts with their case study blueprints and stack cartridges."""
    role = x_user_role.strip().lower()
    accounts = db.query(Account).order_by(Account.id.asc()).all()
    return [_serialize_account(acc, role, db) for acc in accounts]


class AssociateOut(BaseModel):
    id: int
    employee_code: str
    name: str
    email: str
    role_track: str
    baseline_skills: list[str]
    biometric_status: str
    biometric_provider: str


class BiometricChallengeIn(BaseModel):
    employee_code: str
    email: str
    provider_id: str = "webauthn_fido2"


class BiometricVerifyIn(BaseModel):
    employee_code: str
    provider_id: str = "webauthn_fido2"
    challenge: str
    assertion: dict[str, Any]


@router.get("/associates", response_model=list[AssociateOut])
def list_associates(db: Session = Depends(get_db)) -> list[AssociateOut]:
    """List seeded enterprise associates available for assessment."""
    rows = db.query(Associate).order_by(Associate.id.asc()).all()
    return [
        AssociateOut(
            id=a.id,
            employee_code=a.employee_code,
            name=a.name,
            email=a.email,
            role_track=a.role_track,
            baseline_skills=a.baseline_skills,
            biometric_status=a.biometric_status,
            biometric_provider=a.biometric_provider,
        )
        for a in rows
    ]


@router.get("/biometric/adapters")
def list_biometric_adapters() -> dict[str, Any]:
    """Discover registered Stage 2 & Stage 3 pluggable BiometricAdapter implementations."""
    return {
        "adapters": [adapter.get_capabilities() for adapter in BIOMETRIC_ADAPTER_REGISTRY.values()]
    }


@router.post("/biometric/challenge")
def issue_biometric_challenge(req: BiometricChallengeIn) -> dict[str, Any]:
    """Issue a FIDO2/WebAuthn challenge bound to the associate."""
    adapter = get_biometric_adapter(req.provider_id)
    return adapter.issue_challenge(req.employee_code, req.email)


@router.post("/biometric/verify")
def verify_biometric_assertion(
    req: BiometricVerifyIn,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Verify WebAuthn/FIDO2 assertion or device-local fallback and log BIOMETRIC_VERIFIED."""
    adapter = get_biometric_adapter(req.provider_id)
    verified, detail = adapter.verify_assertion(req.challenge, req.assertion)
    if not verified:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)

    associate = db.query(Associate).filter(Associate.employee_code == req.employee_code).first()
    if associate:
        associate.biometric_status = "VERIFIED"
        associate.biometric_provider = adapter.provider_id
        db.commit()

    record_audit_event(
        db=db,
        actor_role="associate",
        action="BIOMETRIC_VERIFIED",
        resource_type="Associate",
        resource_id=req.employee_code,
    )

    return {
        "verified": True,
        "provider_id": adapter.provider_id,
        "employee_code": req.employee_code,
        "detail": detail,
    }


@router.get("/{slug}", response_model=AccountOut)
def get_account_by_slug(
    slug: str,
    x_user_role: str = Header(default="associate", alias="X-User-Role"),
    db: Session = Depends(get_db),
) -> AccountOut:
    """Retrieve a single tenant account and its scenarios by slug."""
    role = x_user_role.strip().lower()
    account = db.query(Account).filter(Account.slug == slug).first()
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Account '{slug}' not found.")
    return _serialize_account(account, role, db)
