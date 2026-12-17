"""Automated Phase 1 verification suite for Skillora 2.0 (Team Nexora)."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_DB_PATH = BACKEND_DIR / "test_phase1_skillora.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["SANDBOX_MODE"] = "local"

from fastapi.testclient import TestClient  # noqa: E402
from app.db.database import SessionLocal  # noqa: E402
from app.db.models import StackCartridge  # noqa: E402
from app.main import app  # noqa: E402


def _run_cartridge_pytest(code: str, hidden_tests: str, filename: str) -> int:
    with tempfile.TemporaryDirectory(prefix="skillora_p1_test_") as tmp:
        tmp_path = Path(tmp)
        (tmp_path / filename).write_text(code, encoding="utf-8")
        (tmp_path / "test_cartridge.py").write_text(hidden_tests, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "test_cartridge.py"],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            timeout=15,
        )
        return proc.returncode


def test_phase1_accounts_rbac_encryption_and_cartridges():
    with TestClient(app) as client:
        # 1. Health & OpenAPI docs
        assert client.get("/health").status_code == 200
        assert client.get("/docs").status_code == 200

        # 2. Biometric adapters registry (Stage 2 WebAuthn + Stage 3 Vein/Iris stub)
        bio_resp = client.get("/api/v1/accounts/biometric/adapters")
        assert bio_resp.status_code == 200
        providers = {a["provider_id"] for a in bio_resp.json()["adapters"]}
        assert providers == {"webauthn_fido2", "enterprise_vein_iris"}

        # 3. GET /api/v1/accounts returns Meridian FinTech Core with 3 realistic scenarios
        acc_resp = client.get("/api/v1/accounts", headers={"X-User-Role": "associate"})
        assert acc_resp.status_code == 200
        accounts = acc_resp.json()
        assert len(accounts) == 1
        meridian = accounts[0]
        assert meridian["name"] == "Meridian FinTech Core — Account A"
        assert meridian["sla_target_score"] == 75
        assert "Meridian FinTech Core" in meridian["guidelines"]

        ticket_keys = [bp["ticket_key"] for bp in meridian["blueprints"]]
        assert ticket_keys == ["FIN-1042", "FIN-1088", "FIN-1104"]

        # 4. Verify all 3 StackCartridges genuinely fail on starter_code and pass on reference_fix
        with SessionLocal() as db:
            cartridges = db.query(StackCartridge).all()
            assert len(cartridges) == 3
            for cart in cartridges:
                assert _run_cartridge_pytest(cart.starter_code, cart.hidden_tests, cart.filename) != 0
                assert _run_cartridge_pytest(cart.reference_fix, cart.hidden_tests, cart.filename) == 0

        # 5. Strict RBAC on GET /api/v1/admin/marks
        assert client.get("/api/v1/admin/marks").status_code == 403
        assert client.get("/api/v1/admin/marks", headers={"X-User-Role": "associate"}).status_code == 403
        assert client.get("/api/v1/admin/marks", headers={"X-User-Role": "trainer"}).status_code == 403

        admin_resp = client.get("/api/v1/admin/marks", headers={"X-User-Role": "admin"})
        assert admin_resp.status_code == 200
        marks = admin_resp.json()
        assert len(marks) >= 2

        expected_keys = {
            "attempt_id",
            "employee_code",
            "associate_name",
            "client_account",
            "ticket_key",
            "raw_score",
            "negative_marks",
            "final_score",
            "verdict",
            "evaluated_at",
        }
        for row in marks:
            assert set(row.keys()) == expected_keys

        by_emp = {row["employee_code"]: row for row in marks}
        assert by_emp["EMP-4019"]["verdict"] == "DEPLOY"
        assert by_emp["EMP-4019"]["final_score"] == 96.0
        assert by_emp["EMP-4051"]["verdict"] == "DEPLOY_WITH_TRAINING"
        assert by_emp["EMP-4051"]["negative_marks"] == 5.0
        assert by_emp["EMP-4051"]["final_score"] == 63.0

        # 6. GET /api/v1/audit/encryption-proof proves ciphertext at rest & immutable AuditLog
        assert client.get("/api/v1/audit/encryption-proof", headers={"X-User-Role": "admin"}).status_code == 403

        proof_resp = client.get("/api/v1/audit/encryption-proof", headers={"X-User-Role": "trainer"})
        assert proof_resp.status_code == 200
        proof = proof_resp.json()

        guideline_proof = proof["account_guidelines_proof"][0]
        assert guideline_proof["raw_db_ciphertext"].startswith("gAAAAAB")
        assert "Meridian FinTech Core" in guideline_proof["authorized_decrypted_text"]

        attempt_proofs = proof["attempt_artifacts_proof"]
        assert len(attempt_proofs) >= 2
        for ap in attempt_proofs:
            assert ap["raw_db_ciphertext"]["encrypted_submitted_code"].startswith("gAAAAAB")
            assert ap["raw_db_ciphertext"]["encrypted_git_diff"].startswith("gAAAAAB")
            assert ap["raw_db_ciphertext"]["encrypted_transcript"].startswith("gAAAAAB")

        # Seeded Use Case 1 Smart LMS Feed should also be non-empty immediately
        feed_resp = client.get("/api/v1/lms-uc1/feed")
        assert feed_resp.status_code == 200
        assert len(feed_resp.json()) >= 1
        assert feed_resp.json()[0]["signature_verified"] is True

        actions = {entry["action"] for entry in proof["recent_audit_logs"]}
        assert "VIEW_ADMIN_MARKS" in actions
        assert "DENIED_VIEW_ADMIN_MARKS" in actions
        assert "DECRYPT_GUIDELINE" in actions
        assert "VIEW_ENCRYPTION_PROOF" in actions
