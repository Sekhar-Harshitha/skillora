"""Idempotent enterprise seed data for Meridian FinTech Core — Account A (Phase 1)."""

import difflib
import json
import logging

from sqlalchemy.orm import Session

from app.core.crypto import encrypt_field, hash_payload
from app.db.database import Base, SessionLocal, engine, init_db
from app.db.models import (
    Account,
    Associate,
    Attempt,
    AuditLog,
    CaseStudyBlueprint,
    CheatingLog,
    StackCartridge,
    WebhookEvent,
    utcnow,
)
from app.services.webhooks import compute_hmac_signature

logger = logging.getLogger("skillora.seed")

# ---------------------------------------------------------------------------
# Scenario 1: FIN-1042 — Idempotent Payment Retries (payment_service.py)
# ---------------------------------------------------------------------------
FIN_1042_SUMMARY = """### Incident FIN-1042: Duplicate Ledger Debits on Gateway 504 Retries

**Severity:** `P1-Critical` | **Service:** `meridian-ledger-api` (`payment_service.py`)

#### Observed Production Log Snippet
```text
2026-12-10T09:14:22Z WARN  [meridian.gateway] Upstream timeout (504) for idempotency_key=idem-99214
2026-12-10T09:14:23Z INFO  [meridian.ledger]  Captured tx_48192 amount=125000 USD account=acct_corp_88
2026-12-10T09:14:24Z INFO  [meridian.ledger]  Captured tx_48193 amount=125000 USD account=acct_corp_88  <-- DUPLICATE DEBIT
```

#### Root Cause & Acceptance Criteria
1. Retrying `PaymentGateway.charge()` with an identical `idempotency_key` and identical payload MUST return the original captured receipt without writing a second ledger transaction.
2. Reusing an existing `idempotency_key` with a different `amount`, `currency`, or `account_id` MUST raise `PaymentConflictError`.
3. Non-positive amounts or empty `idempotency_key` values MUST raise `ValueError`.
"""

FIN_1042_STARTER = '''import hashlib


class PaymentConflictError(Exception):
    """Raised when an idempotency key is reused with mismatched payment parameters."""


class PaymentGateway:
    def __init__(self) -> None:
        self.ledger: list[dict] = []
        self._idempotency_store: dict[str, dict] = {}

    def _payload_fingerprint(self, amount: int, currency: str, account_id: str) -> str:
        canonical = f"{amount}:{currency.upper()}:{account_id}"
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def charge(self, idempotency_key: str, amount: int, currency: str, account_id: str) -> dict:
        if amount <= 0:
            raise ValueError("Charge amount must be strictly positive")

        # Defect: Missing idempotency store lookup and payload fingerprint conflict verification.
        tx = {
            "tx_id": f"tx_{len(self.ledger) + 1}",
            "idempotency_key": idempotency_key,
            "amount": amount,
            "currency": currency.upper(),
            "account_id": account_id,
            "status": "CAPTURED",
        }
        self.ledger.append(tx)
        return tx
'''

FIN_1042_FIX = '''import hashlib


class PaymentConflictError(Exception):
    """Raised when an idempotency key is reused with mismatched payment parameters."""


class PaymentGateway:
    def __init__(self) -> None:
        self.ledger: list[dict] = []
        self._idempotency_store: dict[str, dict] = {}

    def _payload_fingerprint(self, amount: int, currency: str, account_id: str) -> str:
        canonical = f"{amount}:{currency.upper()}:{account_id}"
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def charge(self, idempotency_key: str, amount: int, currency: str, account_id: str) -> dict:
        if not idempotency_key or not idempotency_key.strip():
            raise ValueError("idempotency_key must be non-empty")
        if amount <= 0:
            raise ValueError("Charge amount must be strictly positive")

        fingerprint = self._payload_fingerprint(amount, currency, account_id)
        if idempotency_key in self._idempotency_store:
            cached = self._idempotency_store[idempotency_key]
            if cached["fingerprint"] != fingerprint:
                raise PaymentConflictError(
                    f"Idempotency key '{idempotency_key}' reused with conflicting payload"
                )
            return cached["receipt"]

        tx = {
            "tx_id": f"tx_{len(self.ledger) + 1}",
            "idempotency_key": idempotency_key,
            "amount": amount,
            "currency": currency.upper(),
            "account_id": account_id,
            "status": "CAPTURED",
        }
        self.ledger.append(tx)
        self._idempotency_store[idempotency_key] = {
            "fingerprint": fingerprint,
            "receipt": tx,
        }
        return tx
'''

FIN_1042_TESTS = '''import pytest
from payment_service import PaymentConflictError, PaymentGateway


def test_initial_charge_writes_single_ledger_entry():
    gw = PaymentGateway()
    receipt = gw.charge("idem-1001", 25000, "USD", "acct_01")
    assert receipt["status"] == "CAPTURED"
    assert len(gw.ledger) == 1


def test_retry_same_key_and_payload_returns_cached_receipt():
    gw = PaymentGateway()
    first = gw.charge("idem-2002", 42000, "USD", "acct_02")
    second = gw.charge("idem-2002", 42000, "USD", "acct_02")
    assert first == second
    assert len(gw.ledger) == 1


def test_reused_key_with_tampered_amount_raises_conflict():
    gw = PaymentGateway()
    gw.charge("idem-3003", 10000, "USD", "acct_03")
    with pytest.raises(PaymentConflictError):
        gw.charge("idem-3003", 99999, "USD", "acct_03")


def test_invalid_inputs_rejected():
    gw = PaymentGateway()
    with pytest.raises(ValueError):
        gw.charge("", 1000, "USD", "acct_04")
    with pytest.raises(ValueError):
        gw.charge("idem-4004", 0, "USD", "acct_04")
'''


# ---------------------------------------------------------------------------
# Scenario 2: FIN-1088 — JWT Expiry & Scope Bypass (auth_middleware.py)
# ---------------------------------------------------------------------------
FIN_1088_SUMMARY = """### Incident FIN-1088: Expired JWT Acceptance & Missing Role-Scope Enforcement

**Severity:** `P1-Critical` | **Service:** `meridian-edge-auth` (`auth_middleware.py`)

#### Observed Production Log Snippet
```text
2026-12-11T04:08:11Z ERROR [meridian.auth] Accepted bearer sub=svc-settlement exp=1765400000 at now=1765480000
2026-12-11T04:08:12Z WARN  [meridian.auth] Request passed require_scopes(['settlement:write']) without scope claim
```

#### Root Cause & Acceptance Criteria
1. `authorize_token()` MUST reject algorithms outside `{"HS256", "RS256"}`.
2. Tokens missing a numeric `exp` claim or with `now_ts >= exp + leeway` MUST raise `AuthorizationError("Token expired")`.
3. Every required scope in `required_scopes` MUST be present in `claims.get("scopes", [])`; otherwise raise `AuthorizationError`.
"""

FIN_1088_STARTER = '''class AuthorizationError(Exception):
    """Raised when JWT claims fail edge security middleware checks."""


ALLOWED_ALGORITHMS = {"HS256", "RS256"}


def authorize_token(
    header: dict,
    claims: dict,
    now_ts: int,
    required_scopes: list[str],
    leeway: int = 0,
) -> dict:
    if header.get("alg") not in ALLOWED_ALGORITHMS:
        raise AuthorizationError("Disallowed JWT signing algorithm")

    # Defect 1: Compares exp against milliseconds instead of seconds and ignores missing exp.
    exp = claims.get("exp")
    if exp is not None and now_ts * 1000 >= exp:
        raise AuthorizationError("Token expired")

    # Defect 2: Does not enforce required_scopes against claims["scopes"].
    return claims
'''

FIN_1088_FIX = '''class AuthorizationError(Exception):
    """Raised when JWT claims fail edge security middleware checks."""


ALLOWED_ALGORITHMS = {"HS256", "RS256"}


def authorize_token(
    header: dict,
    claims: dict,
    now_ts: int,
    required_scopes: list[str],
    leeway: int = 0,
) -> dict:
    if header.get("alg") not in ALLOWED_ALGORITHMS:
        raise AuthorizationError("Disallowed JWT signing algorithm")

    exp = claims.get("exp")
    if exp is None or not isinstance(exp, (int, float)):
        raise AuthorizationError("Missing required exp claim")

    if now_ts >= exp + leeway:
        raise AuthorizationError("Token expired")

    granted_scopes = set(claims.get("scopes") or [])
    missing = [scope for scope in required_scopes if scope not in granted_scopes]
    if missing:
        raise AuthorizationError(f"Missing required scopes: {', '.join(missing)}")

    return claims
'''

FIN_1088_TESTS = '''import pytest
from auth_middleware import AuthorizationError, authorize_token


def test_valid_token_and_scopes_authorized():
    claims = {"sub": "emp-4019", "exp": 2000, "scopes": ["ledger:read", "settlement:write"]}
    res = authorize_token({"alg": "RS256"}, claims, now_ts=1500, required_scopes=["settlement:write"])
    assert res["sub"] == "emp-4019"


def test_expired_token_rejected():
    claims = {"sub": "emp-4019", "exp": 1000, "scopes": ["settlement:write"]}
    with pytest.raises(AuthorizationError):
        authorize_token({"alg": "HS256"}, claims, now_ts=1500, required_scopes=["settlement:write"])


def test_missing_exp_rejected():
    claims = {"sub": "emp-4019", "scopes": ["settlement:write"]}
    with pytest.raises(AuthorizationError):
        authorize_token({"alg": "HS256"}, claims, now_ts=1500, required_scopes=["settlement:write"])


def test_missing_scope_rejected():
    claims = {"sub": "emp-4019", "exp": 2000, "scopes": ["ledger:read"]}
    with pytest.raises(AuthorizationError):
        authorize_token({"alg": "HS256"}, claims, now_ts=1500, required_scopes=["settlement:write"])
'''


# ---------------------------------------------------------------------------
# Scenario 3: FIN-1104 — Sliding-Window Rate Limiter (rate_limiter.py)
# ---------------------------------------------------------------------------
FIN_1104_SUMMARY = """### Incident FIN-1104: Off-By-One Sliding-Window Eviction Allowing Burst Overruns

**Severity:** `P2-High` | **Service:** `meridian-openbanking-proxy` (`rate_limiter.py`)

#### Observed Production Log Snippet
```text
2026-12-12T11:22:05Z WARN  [meridian.ratelimit] Partner client=partner_b executed 4 calls in 10s window (SLA max=3)
2026-12-12T11:22:15Z ERROR [meridian.ratelimit] Exact-boundary call at t=10.0s rejected despite window expiry
```

#### Root Cause & Acceptance Criteria
1. Evict timestamps `ts <= now - window_seconds` before counting active requests.
2. Reject requests once `len(active) >= max_requests` (strictly enforcing SLA limit).
3. Do NOT record rejected timestamps into the client's active request window.
"""

FIN_1104_STARTER = '''class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = {}

    def allow(self, client_id: str, now: float) -> bool:
        cutoff = now - self.window_seconds
        # Defect 1: Inclusive comparison retains timestamps exactly at cutoff boundary.
        active = [ts for ts in self._requests.get(client_id, []) if ts >= cutoff]
        self._requests[client_id] = active

        # Defect 2: Off-by-one comparison permits (max_requests + 1) burst requests.
        if len(active) > self.max_requests:
            return False

        active.append(now)
        return True
'''

FIN_1104_FIX = '''class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = {}

    def allow(self, client_id: str, now: float) -> bool:
        cutoff = now - self.window_seconds
        active = [ts for ts in self._requests.get(client_id, []) if ts > cutoff]
        self._requests[client_id] = active

        if len(active) >= self.max_requests:
            return False

        active.append(now)
        return True
'''

FIN_1104_TESTS = '''from rate_limiter import SlidingWindowRateLimiter


def test_enforces_exact_max_requests_per_window():
    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=10)
    assert limiter.allow("partner_b", 1.0) is True
    assert limiter.allow("partner_b", 2.0) is True
    assert limiter.allow("partner_b", 3.0) is True
    assert limiter.allow("partner_b", 4.0) is False


def test_evicts_timestamp_at_exact_window_boundary():
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10)
    assert limiter.allow("partner_c", 0.0) is True
    assert limiter.allow("partner_c", 5.0) is True
    assert limiter.allow("partner_c", 9.0) is False
    # At t=10.0, t=0.0 is outside the (0, 10] sliding window and must be evicted.
    assert limiter.allow("partner_c", 10.0) is True
'''


def _unified_diff(old: str, new: str, filename: str) -> str:
    return "\n".join(
        line.rstrip("\n")
        for line in difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
            lineterm="",
        )
    )


def seed_database(db: Session) -> None:
    """Seed Meridian FinTech Core — Account A, 3 incident blueprints, 3 associates, and baseline records."""
    if db.query(Account).count() > 0:
        logger.info("Seed skipped: Meridian FinTech Core data already present.")
        return

    guidelines_plaintext = (
        "Meridian FinTech Core — Account A Engineering & Security Standard: "
        "All payment mutations require deterministic idempotency fingerprinting; "
        "edge JWT middleware must enforce explicit algorithm allowlists and UTC seconds expiration; "
        "public OpenBanking endpoints must enforce strict sliding-window SLA quotas."
    )

    account = Account(
        slug="meridian-fintech-core-a",
        name="Meridian FinTech Core — Account A",
        industry="Core Banking & Real-Time Payments",
        stack_config={
            "stack_tag": "python-fastapi",
            "runtime": "python3.11",
            "framework": "FastAPI 0.115",
            "test_runner": "pytest",
        },
        critical_skills=[
            "Idempotency & Distributed Retries",
            "JWT Auth & Scope Enforcement",
            "Sliding-Window API Resilience",
        ],
        sla_target_score=75,
        encrypted_guidelines=encrypt_field(guidelines_plaintext) or "",
    )
    db.add(account)
    db.flush()

    blueprints_spec = [
        {
            "ticket_key": "FIN-1042",
            "severity": "P1-Critical",
            "title": "Idempotent Payment Retries",
            "summary": FIN_1042_SUMMARY,
            "rubric": {"functional_tests": 60, "diff_comprehension": 40, "sla_target": 75},
            "skills": ["Idempotency & Distributed Retries", "Defensive Error Handling"],
            "filename": "payment_service.py",
            "starter": FIN_1042_STARTER,
            "fix": FIN_1042_FIX,
            "tests": FIN_1042_TESTS,
        },
        {
            "ticket_key": "FIN-1088",
            "severity": "P1-Critical",
            "title": "JWT Expiry & Scope Bypass",
            "summary": FIN_1088_SUMMARY,
            "rubric": {"functional_tests": 60, "diff_comprehension": 40, "sla_target": 75},
            "skills": ["JWT Auth & Scope Enforcement", "API Security"],
            "filename": "auth_middleware.py",
            "starter": FIN_1088_STARTER,
            "fix": FIN_1088_FIX,
            "tests": FIN_1088_TESTS,
        },
        {
            "ticket_key": "FIN-1104",
            "severity": "P2-High",
            "title": "Sliding-Window Rate Limiter",
            "summary": FIN_1104_SUMMARY,
            "rubric": {"functional_tests": 60, "diff_comprehension": 40, "sla_target": 75},
            "skills": ["Sliding-Window API Resilience", "Boundary Algorithms"],
            "filename": "rate_limiter.py",
            "starter": FIN_1104_STARTER,
            "fix": FIN_1104_FIX,
            "tests": FIN_1104_TESTS,
        },
    ]

    cartridges: dict[str, StackCartridge] = {}
    for spec in blueprints_spec:
        bp = CaseStudyBlueprint(
            account_id=account.id,
            ticket_key=spec["ticket_key"],
            severity=spec["severity"],
            title=spec["title"],
            incident_summary_md=spec["summary"],
            rubric_json=spec["rubric"],
            skill_tags=spec["skills"],
        )
        db.add(bp)
        db.flush()

        cartridge = StackCartridge(
            blueprint_id=bp.id,
            stack_tag="python-fastapi",
            filename=spec["filename"],
            docker_image="python:3.11-slim",
            starter_code=spec["starter"],
            reference_fix=spec["fix"],
            hidden_tests=spec["tests"],
            is_validated=True,
        )
        db.add(cartridge)
        db.flush()
        cartridges[spec["ticket_key"]] = cartridge

    # Associates
    priya = Associate(
        employee_code="EMP-4019",
        name="Priya Nair",
        email="priya.nair@meridian-corp.io",
        role_track="Senior Backend Engineer (Python/FastAPI)",
        baseline_skills=["Python 3.11", "FastAPI", "PostgreSQL", "Distributed Systems"],
        biometric_status="VERIFIED",
        biometric_provider="webauthn_fido2",
    )
    rohan = Associate(
        employee_code="EMP-4051",
        name="Rohan Kulkarni",
        email="rohan.kulkarni@meridian-corp.io",
        role_track="Backend Engineer (Security & Gateway)",
        baseline_skills=["Python 3.11", "FastAPI", "OAuth2/JWT"],
        biometric_status="VERIFIED",
        biometric_provider="webauthn_fido2",
    )
    aarav = Associate(
        employee_code="EMP-4082",
        name="Aarav Mehta",
        email="aarav.mehta@meridian-corp.io",
        role_track="Associate Backend Engineer",
        baseline_skills=["Python 3.11", "FastAPI", "Pytest"],
        biometric_status="VERIFIED",
        biometric_provider="webauthn_fido2",
    )
    db.add_all([priya, rohan, aarav])
    db.flush()

    # Completed Attempt 1: Priya Nair (EMP-4019) — FIN-1042 -> DEPLOY (96.0)
    priya_diff = _unified_diff(FIN_1042_STARTER, FIN_1042_FIX, "payment_service.py")
    priya_transcript = (
        "Q1 (payment_service.py:L21): Why compute a SHA-256 fingerprint over amount, currency, and account_id?\n"
        "A1: To ensure an idempotency key cannot be replayed with altered payment parameters, raising PaymentConflictError.\n"
        "Q2 (payment_service.py:L25): What happens when a 504 retry arrives with the exact same payload?\n"
        "A2: We return the cached receipt from _idempotency_store before touching self.ledger, preventing double debits."
    )
    priya_attempt = Attempt(
        associate_id=priya.id,
        cartridge_id=cartridges["FIN-1042"].id,
        status="EVALUATED",
        encrypted_submitted_code=encrypt_field(FIN_1042_FIX),
        encrypted_git_diff=encrypt_field(priya_diff),
        encrypted_transcript=encrypt_field(priya_transcript),
        tests_passed=True,
        test_logs="4 passed in 0.11s",
        comprehension_score=90.0,
        raw_score=96.0,
        negative_marks=0.0,
        final_score=96.0,
        verdict="DEPLOY",
        micro_lesson_md=None,
        agent_trace=[
            {"step": 1, "agent": "SandboxEvalAgent", "tests_passed": True, "passed": 4, "total": 4},
            {"step": 2, "agent": "GroqDiffInterrogatorAgent", "comprehension_score": 90.0},
            {"step": 3, "agent": "QuickLearnAgent", "triggered": False},
            {"step": 4, "agent": "GatedVerdictAgent", "final_score": 96.0, "verdict": "DEPLOY"},
        ],
        trainer_note="Clean idempotency implementation and strong architectural defense.",
        evaluated_at=utcnow(),
    )
    db.add(priya_attempt)

    # Completed Attempt 2: Rohan Kulkarni (EMP-4051) — FIN-1088 -> DEPLOY_WITH_TRAINING (-5 tab switch)
    rohan_partial_code = FIN_1088_STARTER.replace(
        "if exp is not None and now_ts * 1000 >= exp:",
        "if exp is None or now_ts >= exp + leeway:",
    )
    rohan_diff = _unified_diff(FIN_1088_STARTER, rohan_partial_code, "auth_middleware.py")
    rohan_transcript = (
        "Q1 (auth_middleware.py:L19): Why did you switch from now_ts * 1000 to now_ts >= exp + leeway?\n"
        "A1: JWT exp claims are POSIX seconds, so multiplying by 1000 caused expired tokens to look valid.\n"
        "Q2 (auth_middleware.py:L22): How are required_scopes validated?\n"
        "A2: I missed adding the scope membership verification before returning claims."
    )
    rohan_attempt = Attempt(
        associate_id=rohan.id,
        cartridge_id=cartridges["FIN-1088"].id,
        status="EVALUATED",
        encrypted_submitted_code=encrypt_field(rohan_partial_code),
        encrypted_git_diff=encrypt_field(rohan_diff),
        encrypted_transcript=encrypt_field(rohan_transcript),
        tests_passed=False,
        test_logs="3 passed, 1 failed (test_missing_scope_rejected: AssertionError DID NOT RAISE AuthorizationError)",
        comprehension_score=57.5,
        raw_score=68.0,
        negative_marks=5.0,
        final_score=63.0,
        verdict="DEPLOY_WITH_TRAINING",
        micro_lesson_md=(
            "- Validate `claims.get('scopes', [])` against every entry in `required_scopes`.\n"
            "- Reject missing or non-numeric `exp` claims prior to boundary comparison.\n"
            "- Maintain strict browser focus during credentialed proctored evaluations."
        ),
        agent_trace=[
            {"step": 1, "agent": "SandboxEvalAgent", "tests_passed": False, "passed": 3, "total": 4},
            {"step": 2, "agent": "GroqDiffInterrogatorAgent", "comprehension_score": 57.5},
            {"step": 3, "agent": "QuickLearnAgent", "triggered": True},
            {
                "step": 4,
                "agent": "GatedVerdictAgent",
                "raw_score": 68.0,
                "negative_marks": 5.0,
                "final_score": 63.0,
                "verdict": "DEPLOY_WITH_TRAINING",
            },
        ],
        trainer_note="Assigned targeted OAuth2/Scope enforcement module in Smart LMS.",
        evaluated_at=utcnow(),
    )
    db.add(rohan_attempt)
    db.flush()

    db.add(
        CheatingLog(
            attempt_id=rohan_attempt.id,
            event_type="TAB_SWITCH",
            penalty_points=5,
            metadata_json={"visibility_state": "hidden", "ticket_key": "FIN-1088"},
        )
    )

    # Baseline signed webhook event (outbound log + verified Smart LMS inbox feed item)
    webhook_payload = {
        "event_type": "verdict.issued",
        "attempt_id": rohan_attempt.id,
        "employee_code": rohan.employee_code,
        "associate_name": rohan.name,
        "client_account": account.name,
        "ticket_key": "FIN-1088",
        "verdict": "DEPLOY_WITH_TRAINING",
        "final_score": 63.0,
        "blocking_gaps": ["JWT Auth & Scope Enforcement"],
        "failed_skills": ["JWT Auth & Scope Enforcement"],
    }
    raw_bytes = json.dumps(webhook_payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    hmac_sig = compute_hmac_signature(raw_bytes)
    db.add(
        WebhookEvent(
            event_type="verdict.issued",
            target_system="UseCase1-SmartLMS",
            signature=hmac_sig,
            http_status=200,
            payload_json=webhook_payload,
        )
    )
    db.add(
        WebhookEvent(
            event_type="verdict.issued",
            target_system="UseCase1-SmartLMS-Verified",
            signature=hmac_sig,
            http_status=200,
            payload_json={
                **webhook_payload,
                "signature_verified": True,
                "learning_paths": [
                    {
                        "course_code": "LMS-SEC-204",
                        "title": "Remediation Track: JWT Auth & Scope Enforcement",
                        "reason": "Triggered by verdict.issued (DEPLOY_WITH_TRAINING) on FIN-1088",
                        "priority": "HIGH",
                    }
                ],
            },
        )
    )

    db.add_all(
        [
            AuditLog(
                actor_role="associate",
                action="BIOMETRIC_VERIFIED",
                resource_type="Associate",
                resource_id=priya.employee_code,
            ),
            AuditLog(
                actor_role="associate",
                action="BIOMETRIC_VERIFIED",
                resource_type="Associate",
                resource_id=aarav.employee_code,
            ),
            AuditLog(
                actor_role="trainer",
                action="DECRYPT_GUIDELINE",
                resource_type="Account",
                resource_id=account.slug,
            ),
        ]
    )
    db.commit()
    logger.info("Seeded Meridian FinTech Core — Account A with 3 scenarios and 3 associates.")


def reset_and_seed() -> None:
    """Drop all tables/views and re-seed fresh enterprise demo state."""
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text("DROP VIEW IF EXISTS admin_marks_view"))
    Base.metadata.drop_all(bind=engine)
    init_db()
    with SessionLocal() as db:
        seed_database(db)


def main() -> None:
    """CLI entrypoint: python -m app.db.seed [--reset]"""
    import sys

    if "--reset" in sys.argv:
        reset_and_seed()
        return
    init_db()
    with SessionLocal() as db:
        seed_database(db)


if __name__ == "__main__":
    main()
