"""Strict RBAC Administrator Read-Only Marks Ledger (/api/v1/admin/marks)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.rbac import require_role
from app.db.database import get_db

router = APIRouter(prefix="/admin", tags=["Administrator Read-Only Marks"])


class AdminMarksLedgerRow(BaseModel):
    attempt_id: int
    employee_code: str
    associate_name: str
    client_account: str
    ticket_key: str
    raw_score: float
    negative_marks: float
    final_score: float
    verdict: str
    evaluated_at: datetime


@router.get("/marks", response_model=list[AdminMarksLedgerRow])
def get_admin_marks(
    _role: str = Depends(
        require_role(
            "admin",
            action="VIEW_ADMIN_MARKS",
            resource_type="admin_marks_view",
            resource_id="all",
        )
    ),
    db: Session = Depends(get_db),
) -> list[AdminMarksLedgerRow]:
    """
    Strictly enforces `X-User-Role: admin`.
    Returns ONLY the read-only marks ledger from `admin_marks_view`.
    Zero source code, zero git diffs, zero interview transcripts, and zero edit controls.
    """
    rows = (
        db.execute(
            text(
                """
                SELECT
                    attempt_id,
                    employee_code,
                    associate_name,
                    client_account,
                    ticket_key,
                    raw_score,
                    negative_marks,
                    final_score,
                    verdict,
                    evaluated_at
                FROM admin_marks_view
                ORDER BY evaluated_at DESC, attempt_id DESC
                """
            )
        )
        .mappings()
        .all()
    )

    ledger: list[AdminMarksLedgerRow] = []
    for row in rows:
        evaluated = row["evaluated_at"]
        if evaluated is None:
            evaluated = datetime.now(timezone.utc)
        elif isinstance(evaluated, str):
            evaluated = datetime.fromisoformat(evaluated.replace("Z", "+00:00"))
        elif isinstance(evaluated, datetime) and evaluated.tzinfo is None:
            evaluated = evaluated.replace(tzinfo=timezone.utc)

        ledger.append(
            AdminMarksLedgerRow(
                attempt_id=int(row["attempt_id"]),
                employee_code=row["employee_code"],
                associate_name=row["associate_name"],
                client_account=row["client_account"],
                ticket_key=row["ticket_key"],
                raw_score=float(row["raw_score"]),
                negative_marks=float(row["negative_marks"]),
                final_score=float(row["final_score"]),
                verdict=row["verdict"],
                evaluated_at=evaluated,
            )
        )
    return ledger
