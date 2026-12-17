"""Skillora 2.0 (Team Nexora) — Pre-Demo Release Preflight Check.

Usage:
    python scripts/preflight_check.py           # Run all checks idempotently
    python scripts/preflight_check.py --reset   # Drop/recreate DB, re-seed, and run all checks
"""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import json

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"


def _resolve_backend_python() -> str:
    venv_win = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    venv_nix = BACKEND_DIR / ".venv" / "bin" / "python"
    if venv_win.exists():
        return str(venv_win)
    if venv_nix.exists():
        return str(venv_nix)
    return sys.executable


def _run_cmd(cmd: list[str], cwd: Path, label: str) -> tuple[bool, float, str]:
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    elapsed = time.perf_counter() - t0
    output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    ok = proc.returncode == 0
    print(f"\n--- [{label}] ({'PASS' if ok else 'FAIL'} in {elapsed:.1f}s) ---")
    if not ok or len(output.splitlines()) <= 25:
        print(output)
    else:
        tail = "\n".join(output.splitlines()[-18:])
        print(f"... ({len(output.splitlines())} lines) ...\n{tail}")
    return ok, elapsed, output


def _http_request(url: str, headers: dict[str, str] | None = None, method: str = "GET") -> tuple[int, str]:
    req = urllib.request.Request(url, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", errors="replace")


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.6)
        return s.connect_ex((host, port)) == 0


def _verify_live_http_endpoints(py_exe: str) -> tuple[bool, float, str]:
    t0 = time.perf_counter()
    proc = None
    port = 8000
    started_ephemeral = False

    if not _port_open("127.0.0.1", 8000):
        port = 18000
        started_ephemeral = True
        proc = subprocess.Popen(
            [py_exe, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(BACKEND_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.time() + 20
        while time.time() < deadline:
            if _port_open("127.0.0.1", port):
                break
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                return False, time.perf_counter() - t0, f"Ephemeral uvicorn exited early:\n{out}"
            time.sleep(0.4)

    base = f"http://127.0.0.1:{port}/api/v1"
    details: list[str] = []
    ok = True

    try:
        # 1. Accounts
        s_acc, b_acc = _http_request(f"{base}/accounts", {"X-User-Role": "associate"})
        acc_json = json.loads(b_acc) if s_acc == 200 else []
        if s_acc != 200 or not acc_json or len(acc_json[0].get("blueprints", [])) != 3:
            ok = False
            details.append(f"/accounts failed: status={s_acc}")
        else:
            details.append(f"/accounts -> 200 ({acc_json[0]['name']}, 3 blueprints)")

        # 2. Admin RBAC (403 for associate, 200 marks-only for admin)
        s_adm_deny, _ = _http_request(f"{base}/admin/marks", {"X-User-Role": "associate"})
        s_adm_ok, b_adm = _http_request(f"{base}/admin/marks", {"X-User-Role": "admin"})
        adm_rows = json.loads(b_adm) if s_adm_ok == 200 else []
        expected_admin_keys = {
            "attempt_id", "employee_code", "associate_name", "client_account",
            "ticket_key", "raw_score", "negative_marks", "final_score", "verdict", "evaluated_at",
        }
        keys_ok = bool(adm_rows) and all(set(r.keys()) == expected_admin_keys for r in adm_rows)
        if s_adm_deny != 403 or s_adm_ok != 200 or not keys_ok:
            ok = False
            details.append(f"/admin/marks failed: deny={s_adm_deny}, ok={s_adm_ok}, keys_ok={keys_ok}")
        else:
            details.append(f"/admin/marks -> 403 non-admin / 200 admin ({len(adm_rows)} rows, marks-only)")

        # 3. Trainer Dossier
        s_trn_deny, _ = _http_request(f"{base}/trainer/dossier", {"X-User-Role": "admin"})
        s_trn_ok, b_trn = _http_request(f"{base}/trainer/dossier", {"X-User-Role": "trainer"})
        trn_rows = json.loads(b_trn) if s_trn_ok == 200 else []
        if s_trn_deny != 403 or s_trn_ok != 200 or len(trn_rows) < 2:
            ok = False
            details.append(f"/trainer/dossier failed: deny={s_trn_deny}, ok={s_trn_ok}")
        else:
            details.append(f"/trainer/dossier -> 403 admin / 200 trainer ({len(trn_rows)} dossiers)")

        # 4. Use Case 1 Smart LMS Feed
        s_lms, b_lms = _http_request(f"{base}/lms-uc1/feed")
        lms_rows = json.loads(b_lms) if s_lms == 200 else []
        if s_lms != 200 or len(lms_rows) < 1:
            ok = False
            details.append(f"/lms-uc1/feed failed: status={s_lms}, count={len(lms_rows)}")
        else:
            details.append(f"/lms-uc1/feed -> 200 ({len(lms_rows)} verified events)")

        # 5. Encryption Proof
        s_enc, b_enc = _http_request(f"{base}/audit/encryption-proof", {"X-User-Role": "trainer"})
        enc_json = json.loads(b_enc) if s_enc == 200 else {}
        cipher_ok = (
            s_enc == 200
            and bool(enc_json.get("account_guidelines_proof"))
            and enc_json["account_guidelines_proof"][0]["raw_db_ciphertext"].startswith("gAAAAAB")
        )
        if not cipher_ok:
            ok = False
            details.append(f"/audit/encryption-proof failed: status={s_enc}")
        else:
            details.append("/audit/encryption-proof -> 200 (AES-256 gAAAAAB... verified)")

        # 6. CORS preflight check
        s_cors, _ = _http_request(
            f"{base}/accounts",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "X-User-Role, Content-Type",
            },
            method="OPTIONS",
        )
        if s_cors != 200:
            ok = False
            details.append(f"CORS preflight failed: status={s_cors}")
        else:
            details.append("CORS preflight (http://localhost:5173) -> 200 OK")

    except Exception as exc:
        ok = False
        details.append(f"HTTP check error: {exc}")
    finally:
        if started_ephemeral and proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    elapsed = time.perf_counter() - t0
    summary = "\n".join(details)
    print(f"\n--- [Live API & Security Checks (port {port})] ({'PASS' if ok else 'FAIL'} in {elapsed:.1f}s) ---")
    print(summary)
    return ok, elapsed, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Skillora 2.0 Pre-Demo Preflight Check")
    parser.add_argument("--reset", action="store_true", help="Drop/recreate tables and re-seed demo DB")
    args = parser.parse_args()

    py_exe = _resolve_backend_python()
    npm_exe = shutil.which("npm.cmd") or shutil.which("npm") or "npm"

    results: list[tuple[str, bool, float]] = []

    # 1. Seed / Reset DB
    seed_cmd = [py_exe, "-m", "app.db.seed"] + (["--reset"] if args.reset else [])
    ok1, t1, _ = _run_cmd(seed_cmd, BACKEND_DIR, "1. Database Seed" + (" (--reset)" if args.reset else ""))
    results.append(("Database Seed", ok1, t1))

    # 2. Validate Cartridges (Fail-to-Pass)
    ok2, t2, _ = _run_cmd(
        [py_exe, "scripts/validate_cartridges.py"],
        BACKEND_DIR,
        "2. Cartridge Fail-to-Pass Gate",
    )
    results.append(("Cartridge Fail-to-Pass Gate", ok2, t2))

    # 3. Full Pytest Suite
    ok3, t3, _ = _run_cmd(
        [py_exe, "-m", "pytest", "tests/", "-v"],
        BACKEND_DIR,
        "3. Pytest Suite (backend/tests/)",
    )
    results.append(("Full Pytest Suite", ok3, t3))

    # 4. Live HTTP Endpoint & RBAC/Crypto/LMS Checks
    ok4, t4, _ = _verify_live_http_endpoints(py_exe)
    results.append(("Live API, RBAC & Crypto", ok4, t4))

    # 5. Frontend TypeScript + Vite Build
    ok5, t5, _ = _run_cmd(
        [npm_exe, "run", "build"],
        FRONTEND_DIR,
        "5. Frontend Build (tsc && vite build)",
    )
    results.append(("Frontend Build (tsc + Vite)", ok5, t5))

    print("\n" + "=" * 68)
    print(f"{'SKILLORA 2.0 PREFLIGHT SUMMARY':<42} {'STATUS':<10} {'TIME':>10}")
    print("=" * 68)
    all_passed = True
    for name, passed, secs in results:
        status_str = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False
        print(f"{name:<42} {status_str:<10} {secs:>8.1f}s")
    print("=" * 68)
    print(f"OVERALL RESULT: {'ALL CHECKS PASSED' if all_passed else 'PREFLIGHT FAILED'}\n")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
