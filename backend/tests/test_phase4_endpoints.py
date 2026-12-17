"""Verification test for CORS, Trainer Dossier, Admin Marks, and Biometric Device-Local Key."""

import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

TEST_DB_PATH = BACKEND_DIR / "test_phase4_skillora.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["SANDBOX_MODE"] = "local"

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def test_cors_and_all_frontend_endpoints():
    with TestClient(app) as client:
        # 1. CORS preflight check for X-User-Role & Content-Type from Vite (:5173)
        preflight = client.options(
            "/api/v1/trainer/dossier",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-User-Role, Content-Type",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"

        # 2. Seeded accounts & associates
        acc_resp = client.get("/api/v1/accounts", headers={"X-User-Role": "associate"})
        assert acc_resp.status_code == 200
        assert acc_resp.json()[0]["name"] == "Meridian FinTech Core — Account A"

        assoc_resp = client.get("/api/v1/accounts/associates")
        assert assoc_resp.status_code == 200
        names = [a["name"] for a in assoc_resp.json()]
        assert names == ["Priya Nair", "Rohan Kulkarni", "Aarav Mehta"]

        # 3. 1-click Device-Local Key biometric verification for Aarav Mehta
        chal = client.post(
            "/api/v1/accounts/biometric/challenge",
            json={
                "employee_code": "EMP-4082",
                "email": "aarav.mehta@meridian-corp.io",
                "provider_id": "webauthn_fido2",
            },
        )
        assert chal.status_code == 200
        ver = client.post(
            "/api/v1/accounts/biometric/verify",
            json={
                "employee_code": "EMP-4082",
                "provider_id": "webauthn_fido2",
                "challenge": chal.json()["challenge"],
                "assertion": {
                    "credential_id": "fido2-local-EMP-4082-verify",
                    "attestation": "device_local_key",
                },
            },
        )
        assert ver.status_code == 200
        assert ver.json()["verified"] is True

        # 4. Trainer dossier returns seeded attempts cleanly
        dossier = client.get("/api/v1/trainer/dossier", headers={"X-User-Role": "trainer"})
        assert dossier.status_code == 200
        assert len(dossier.json()) >= 2

        # 5. Admin marks returns read-only ledger cleanly
        marks = client.get("/api/v1/admin/marks", headers={"X-User-Role": "admin"})
        assert marks.status_code == 200
        assert len(marks.json()) >= 2
