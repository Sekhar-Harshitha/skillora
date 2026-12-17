"""Automated Phase 2 verification suite for Skillora 2.0 (Team Nexora)."""

import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_DB_PATH = BACKEND_DIR / "test_phase2_skillora.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["SANDBOX_MODE"] = "local"
os.environ["LMS_WEBHOOK_URL"] = "http://inprocess-asgi.local/api/v1/lms-uc1/webhook-receiver"

from fastapi.testclient import TestClient  # noqa: E402
from app.db.database import SessionLocal  # noqa: E402
from app.db.models import Associate, Attempt, CaseStudyBlueprint, CheatingLog, StackCartridge  # noqa: E402
from app.main import app  # noqa: E402
from scripts.validate_cartridges import validate_all_cartridges  # noqa: E402


def test_phase2_sandbox_diff_anticheat_and_signed_webhooks():
    # 1. Run Cartridge Acceptance Gate across FIN-1042, FIN-1088, FIN-1104
    assert validate_all_cartridges() == 0

    with SessionLocal() as db:
        cartridges = db.query(StackCartridge).all()
        assert len(cartridges) == 3
        assert all(c.is_validated is True for c in cartridges)

        aarav = db.query(Associate).filter(Associate.employee_code == "EMP-4082").first()
        fin_1042_bp = db.query(CaseStudyBlueprint).filter(CaseStudyBlueprint.ticket_key == "FIN-1042").first()
        assert aarav is not None
        assert fin_1042_bp is not None
        fin_1042_cart = fin_1042_bp.cartridges[0]

    with TestClient(app) as client:
        # 2. Start attempt for Aarav Mehta on FIN-1042
        start_resp = client.post(
            "/api/v1/attempts/start",
            headers={"X-User-Role": "associate"},
            json={"associate_id": aarav.id, "cartridge_id": fin_1042_cart.id},
        )
        assert start_resp.status_code == 201
        start_data = start_resp.json()
        attempt_id = start_data["attempt_id"]
        assert start_data["status"] == "IN_PROGRESS"
        assert start_data["ticket_key"] == "FIN-1042"
        assert "Meridian FinTech Core" in start_data["guidelines"]

        # 3. Broken starter code fails sandbox tests
        fail_run = client.post(
            f"/api/v1/attempts/{attempt_id}/sandbox-run",
            headers={"X-User-Role": "associate"},
            json={"submitted_code": fin_1042_cart.starter_code},
        )
        assert fail_run.status_code == 200
        fail_data = fail_run.json()
        assert fail_data["tests_passed"] is False
        assert fail_data["exit_code"] != 0
        assert fail_data["sandbox_mode"] == "local"

        # 4. Reference fix passes tests and stores AES-256 encrypted git_diff
        pass_run = client.post(
            f"/api/v1/attempts/{attempt_id}/sandbox-run",
            headers={"X-User-Role": "associate"},
            json={"submitted_code": fin_1042_cart.reference_fix},
        )
        assert pass_run.status_code == 200
        pass_data = pass_run.json()
        assert pass_data["tests_passed"] is True
        assert pass_data["exit_code"] == 0
        assert "--- a/payment_service.py" in pass_data["git_diff"]
        assert "+++ b/payment_service.py" in pass_data["git_diff"]

        with SessionLocal() as db:
            att = db.query(Attempt).filter(Attempt.id == attempt_id).first()
            assert att is not None
            assert att.encrypted_submitted_code.startswith("gAAAAAB")
            assert att.encrypted_git_diff.startswith("gAAAAAB")
            assert "PaymentConflictError" not in att.encrypted_git_diff

        # 5. Fire TAB_SWITCH (+5) and LARGE_PASTE (+10) -> negative_marks = 15 & signed UC1 webhooks
        c1 = client.post(
            f"/api/v1/attempts/{attempt_id}/cheat-event",
            headers={"X-User-Role": "associate"},
            json={"event_type": "TAB_SWITCH", "metadata": {"visibility_state": "hidden"}},
        )
        assert c1.status_code == 200
        assert c1.json()["penalty_applied"] == 5
        assert c1.json()["total_negative_marks"] == 5.0
        assert c1.json()["alert_count"] == 1

        c2 = client.post(
            f"/api/v1/attempts/{attempt_id}/cheat-event",
            headers={"X-User-Role": "associate"},
            json={"event_type": "LARGE_PASTE", "metadata": {"pasted_chars": 240}},
        )
        assert c2.status_code == 200
        assert c2.json()["penalty_applied"] == 10
        assert c2.json()["total_negative_marks"] == 15.0
        assert c2.json()["alert_count"] == 2

        with SessionLocal() as db:
            logs = db.query(CheatingLog).filter(CheatingLog.attempt_id == attempt_id).all()
            assert len(logs) == 2
            att = db.query(Attempt).filter(Attempt.id == attempt_id).first()
            assert att.negative_marks == 15.0

        # 6. Verify Use Case 1 Smart LMS Feed received verified cheating.detected webhooks
        feed_resp = client.get("/api/v1/lms-uc1/feed")
        assert feed_resp.status_code == 200
        feed = feed_resp.json()
        assert len(feed) >= 2
        assert feed[0]["event_type"] == "cheating.detected"
        assert feed[0]["signature_verified"] is True
        assert feed[0]["payload"]["attempt_id"] == attempt_id
        assert len(feed[0]["learning_paths"]) >= 1

        # 7. Tampered signature to webhook receiver MUST return 401
        tampered = client.post(
            "/api/v1/lms-uc1/webhook-receiver",
            headers={
                "X-Skillora-Event": "cheating.detected",
                "X-Skillora-Signature": "sha256=0000000000000000tampered",
            },
            json={"attempt_id": attempt_id, "event_type": "TAB_SWITCH"},
        )
        assert tampered.status_code == 401
