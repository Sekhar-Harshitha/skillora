# Skillora 2.0 (Team Nexora) — Full-Stack Enterprise Portal (Phases 1–4)

AI-Powered Prep & Deploy Portal for Account-Ready Associates (**Virtusa Jatayu Season 6, Use Case 2**) interconnected via HMAC-SHA256 webhooks with **Use Case 1 (Smart LMS)**.

## Implemented Architecture
- **Phase 1 — Multi-Tenant Schema, AES-256 Encryption & Strict RBAC**
  - PostgreSQL 16 (`pgvector/pgvector:pg16`) with automatic SQLite (`backend/skillora.db`) fallback, `admin_marks_view`, AES-256 Fernet encryption (`crypto.py`), `X-User-Role` RBAC + immutable `AuditLog` (`rbac.py`), and pluggable `BiometricAdapter` (`biometrics.py`).
- **Phase 2 — Sandbox Execution, Exact Git Diff, Anti-Cheating & Signed Webhooks**
  - Ephemeral Docker/local sandbox (`backend/app/sandbox/runner.py`), Fail-to-Pass cartridge gate (`backend/scripts/validate_cartridges.py`), anti-cheating penalties (`TAB_SWITCH=5`, `WINDOW_BLUR=5`, `LARGE_PASTE=10`), and HMAC-SHA256 webhooks (`webhooks.py`, `lms_interconnect.py`).
- **Phase 3 — Privacy Gateway, LangGraph O/P → I/P Chaining & Trainer HITL**
  - Pre-Prompt Privacy Gateway (`privacy_gateway.py`), 4-node LangGraph (`SandboxEvalAgent` → `GroqDiffInterrogatorAgent` → `QuickLearnAgent` → `GatedVerdictAgent`), and Trainer Evidence Dossier / HITL override APIs.
- **Phase 4 — Pastel Professional React + TypeScript Frontend (`frontend/`)**
  - Warm Alabaster (`#FAF9F6`) SaaS UI with `Plus Jakarta Sans` & `JetBrains Mono`, sticky `Navbar` with segmented RBAC switcher, `BiometricModal`, `SmartLmsDrawer`, `EncryptionProofDrawer`, Monaco Python Editor (`AssociateView`), `TrainerView`, `AdminView`, and `AgentTracePanel`.

## Quick Start (Full-Stack)
Double-click `run_phase4.bat` (or run `.\run_phase4.ps1`), or manually:

1. **Backend (`backend/`)**:
   ```powershell
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python scripts/validate_cartridges.py
   pytest -v tests/test_phase1.py tests/test_phase2.py tests/test_phase3.py
   uvicorn app.main:app --reload --port 8000
   ```
2. **Frontend (`frontend/`)**:
   ```powershell
   npm install
   npm run build
   npm run dev
   ```
   Open `http://localhost:5173`.
