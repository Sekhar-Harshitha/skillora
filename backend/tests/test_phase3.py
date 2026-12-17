"""Automated Phase 3 verification suite: Privacy Gateway, LangGraph O/P->I/P, and Trainer HITL."""

import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_DB_PATH = BACKEND_DIR / "test_phase3_skillora.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["SANDBOX_MODE"] = "local"
os.environ["LMS_WEBHOOK_URL"] = "http://inprocess-asgi.local/api/v1/lms-uc1/webhook-receiver"

from fastapi.testclient import TestClient  # noqa: E402
from app.core.privacy_gateway import sanitize_for_llm  # noqa: E402
from app.db.database import SessionLocal  # noqa: E402
from app.db.models import Associate, Attempt, AuditLog, CaseStudyBlueprint  # noqa: E402
from app.main import app  # noqa: E402


def test_privacy_gateway_redacts_secrets_and_pii():
    raw = (
        "Contact alice.dev@meridian-corp.io, +1 415-555-0199, +91-9876543210, or 555-123-4567. "
        "Key=sk-test1234567890 groq=gsk_test987654321 gcp=AIzaSyTestKey123456789 "
        "db=postgresql://admin:secret@db.internal:5432/prod "
        "jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.sig12345"
    )
    sanitized, redactions = sanitize_for_llm(raw)

    assert "alice.dev@meridian-corp.io" not in sanitized
    assert "sk-test1234567890" not in sanitized
    assert "gsk_test987654321" not in sanitized
    assert "AIzaSyTestKey123456789" not in sanitized
    assert "postgresql://admin:secret@db.internal:5432/prod" not in sanitized
    assert "eyJhbGciOiJIUzI1NiJ9" not in sanitized
    assert "415-555-0199" not in sanitized
    assert "9876543210" not in sanitized
    assert "555-123-4567" not in sanitized

    assert "[REDACTED_EMAIL]" in sanitized
    assert "[REDACTED_SECRET]" in sanitized
    assert "[REDACTED_PHONE]" in sanitized
    assert set(redactions) >= {"API_KEY", "JWT_TOKEN", "DB_CONNECTION_STRING", "EMAIL", "PHONE_NUMBER"}


def test_phase3_journeys_langgraph_and_trainer_hitl():
    with TestClient(app) as client:
        with SessionLocal() as db:
            aarav = db.query(Associate).filter(Associate.employee_code == "EMP-4082").first()
            fin_1042 = db.query(CaseStudyBlueprint).filter(CaseStudyBlueprint.ticket_key == "FIN-1042").first()
            assert aarav is not None and fin_1042 is not None
            cart = fin_1042.cartridges[0]

        # ------------------------------------------------------------------
        # Journey A: Broken code -> Fail -> Quick-Learn -> Signed UC1 Webhook
        # ------------------------------------------------------------------
        att_a = client.post(
            "/api/v1/attempts/start",
            headers={"X-User-Role": "associate"},
            json={"associate_id": aarav.id, "cartridge_id": cart.id},
        ).json()
        att_a_id = att_a["attempt_id"]

        eval_a = client.post(
            f"/api/v1/attempts/{att_a_id}/evaluate",
            headers={"X-User-Role": "associate"},
            json={"submitted_code": cart.starter_code, "associate_answers": []},
        )
        assert eval_a.status_code == 200
        data_a = eval_a.json()
        assert data_a["tests_passed"] is False
        assert data_a["micro_lesson_md"] is not None
        assert "Root Cause" in data_a["micro_lesson_md"]
        assert "Mental Model" in data_a["micro_lesson_md"]
        assert "Pattern to Remember" in data_a["micro_lesson_md"]
        assert data_a["verdict"] == "DEPLOY_WITH_TRAINING"
        assert data_a["status"] == "EVALUATED"
        assert [s["agent"] for s in data_a["agent_trace"]] == [
            "SandboxEvalAgent",
            "GroqDiffInterrogatorAgent",
            "QuickLearnAgent",
            "GatedVerdictAgent",
        ]

        feed_a = client.get("/api/v1/lms-uc1/feed").json()
        assert any(
            ev["event_type"] == "verdict.issued"
            and ev["signature_verified"] is True
            and ev["payload"].get("attempt_id") == att_a_id
            and ev["payload"].get("verdict") == "DEPLOY_WITH_TRAINING"
            for ev in feed_a
        )

        # ------------------------------------------------------------------
        # Journey B1: Clean Fix -> Generate Questions -> Answer -> DEPLOY
        # ------------------------------------------------------------------
        att_b = client.post(
            "/api/v1/attempts/start",
            headers={"X-User-Role": "associate"},
            json={"associate_id": aarav.id, "cartridge_id": cart.id},
        ).json()
        att_b_id = att_b["attempt_id"]

        q_resp = client.post(
            f"/api/v1/attempts/{att_b_id}/generate-questions",
            headers={"X-User-Role": "associate"},
            json={"submitted_code": cart.reference_fix},
        )
        assert q_resp.status_code == 200
        q_data = q_resp.json()
        assert q_data["tests_passed"] is True
        assert len(q_data["interrogator_questions"]) == 2
        assert [s["agent"] for s in q_data["agent_trace"]] == [
            "SandboxEvalAgent",
            "GroqDiffInterrogatorAgent",
        ]

        strong_answers = [
            (
                "We compute a SHA-256 payload fingerprint over amount, currency, and account_id and check "
                "_idempotency_store before writing to self.ledger so duplicate 504 retries return the cached receipt."
            ),
            (
                "If a caller reuses the same idempotency_key with a different amount or payload, "
                "the fingerprint mismatch raises PaymentConflictError to block ledger tampering."
            ),
        ]
        eval_b = client.post(
            f"/api/v1/attempts/{att_b_id}/evaluate",
            headers={"X-User-Role": "associate"},
            json={"submitted_code": cart.reference_fix, "associate_answers": strong_answers},
        )
        assert eval_b.status_code == 200
        data_b = eval_b.json()
        assert data_b["tests_passed"] is True
        assert data_b["comprehension_score"] >= 60.0
        assert data_b["raw_score"] >= 84.0
        assert data_b["final_score"] == data_b["raw_score"]
        assert data_b["verdict"] == "DEPLOY"
        assert data_b["micro_lesson_md"] is None

        with SessionLocal() as db:
            att_row = db.query(Attempt).filter(Attempt.id == att_b_id).first()
            assert att_row is not None
            assert att_row.encrypted_git_diff.startswith("gAAAAAB")
            assert att_row.encrypted_transcript.startswith("gAAAAAB")

        # ------------------------------------------------------------------
        # Journey B2: Negative Marks >= 15 -> ESCALATE_TO_TRAINER -> Trainer HITL Override
        # ------------------------------------------------------------------
        att_c_id = client.post(
            "/api/v1/attempts/start",
            headers={"X-User-Role": "associate"},
            json={"associate_id": aarav.id, "cartridge_id": cart.id},
        ).json()["attempt_id"]

        client.post(
            f"/api/v1/attempts/{att_c_id}/cheat-event",
            headers={"X-User-Role": "associate"},
            json={"event_type": "TAB_SWITCH", "metadata": {"hidden": True}},
        )
        client.post(
            f"/api/v1/attempts/{att_c_id}/cheat-event",
            headers={"X-User-Role": "associate"},
            json={"event_type": "LARGE_PASTE", "metadata": {"pasted_chars": 300}},
        )

        eval_c = client.post(
            f"/api/v1/attempts/{att_c_id}/evaluate",
            headers={"X-User-Role": "associate"},
            json={"submitted_code": cart.reference_fix, "associate_answers": strong_answers},
        ).json()
        assert eval_c["negative_marks"] == 15.0
        assert eval_c["final_score"] == round(eval_c["raw_score"] - 15.0, 1)
        assert eval_c["verdict"] == "ESCALATE_TO_TRAINER"

        # Trainer Dossier RBAC & Decrypted Evidence
        assert client.get("/api/v1/trainer/dossier", headers={"X-User-Role": "associate"}).status_code == 403
        assert client.get("/api/v1/trainer/dossier", headers={"X-User-Role": "admin"}).status_code == 403

        dossier = client.get("/api/v1/trainer/dossier", headers={"X-User-Role": "trainer"})
        assert dossier.status_code == 200
        dossier_items = dossier.json()
        item_c = next(i for i in dossier_items if i["attempt_id"] == att_c_id)
        assert "--- a/payment_service.py" in item_c["git_diff"]
        assert "PaymentConflictError" in item_c["interview_transcript"]
        assert len(item_c["cheating_logs"]) == 2
        assert len(item_c["agent_trace"]) == 4

        # Trainer HITL Override -> verdict.overridden webhook
        override_resp = client.post(
            f"/api/v1/trainer/attempts/{att_c_id}/override",
            headers={"X-User-Role": "trainer"},
            json={
                "verdict": "DEPLOY_WITH_TRAINING",
                "trainer_note": "Reviewed live; associate explained architecture cleanly despite paste alert.",
            },
        )
        assert override_resp.status_code == 200
        ov = override_resp.json()
        assert ov["status"] == "OVERRIDDEN"
        assert ov["verdict"] == "DEPLOY_WITH_TRAINING"

        feed_final = client.get("/api/v1/lms-uc1/feed").json()
        assert any(
            ev["event_type"] == "verdict.overridden"
            and ev["signature_verified"] is True
            and ev["payload"].get("attempt_id") == att_c_id
            for ev in feed_final
        )

        with SessionLocal() as db:
            actions = {a.action for a in db.query(AuditLog).all()}
            assert "VIEW_TRAINER_DOSSIER" in actions
            assert "TRAINER_VERDICT_OVERRIDE" in actions
            assert "ATTEMPT_EVALUATED" in actions
