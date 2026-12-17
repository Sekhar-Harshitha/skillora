"""Strict Role-Based Access Control (RBAC) with immutable AuditLog recording."""

import logging
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import AuditLog

logger = logging.getLogger("skillora.rbac")

ALLOWED_ROLES = {"associate", "trainer", "admin"}


def record_audit_event(
    db: Session,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
) -> AuditLog:
    """Persist an immutable audit trail entry for privileged or security-relevant actions."""
    entry = AuditLog(
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    logger.info(
        "AUDIT | actor_role=%s action=%s resource_type=%s resource_id=%s",
        actor_role,
        action,
        resource_type,
        resource_id,
    )
    return entry


def parse_actor_role(
    x_user_role: Optional[str] = Header(default=None, alias="X-User-Role"),
) -> str:
    """Validate X-User-Role header against allowed enterprise roles."""
    if not x_user_role:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing required X-User-Role header (associate, trainer, admin).",
        )
    normalized = x_user_role.strip().lower()
    if normalized not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Unrecognized X-User-Role '{x_user_role}'. Allowed: associate, trainer, admin.",
        )
    return normalized


def require_role(
    *allowed_roles: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
) -> Callable[..., str]:
    """Dependency factory enforcing RBAC and logging privileged access to AuditLog."""

    def _dependency(
        x_user_role: Optional[str] = Header(default=None, alias="X-User-Role"),
        db: Session = Depends(get_db),
    ) -> str:
        role = (x_user_role or "anonymous").strip().lower()
        if role not in ALLOWED_ROLES or role not in allowed_roles:
            record_audit_event(
                db=db,
                actor_role=role,
                action=f"DENIED_{action}",
                resource_type=resource_type,
                resource_id=resource_id,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role}' is not authorized for {action}. Required: {', '.join(allowed_roles)}.",
            )

        record_audit_event(
            db=db,
            actor_role=role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
        )
        return role

    return _dependency
