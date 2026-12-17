"""Cartridge Acceptance Gate CLI enforcing Fail-to-Pass on all seeded scenarios."""

from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import configure_logging  # noqa: E402
from app.db.database import SessionLocal, init_db  # noqa: E402
from app.db.models import CaseStudyBlueprint, StackCartridge  # noqa: E402
from app.db.seed import seed_database  # noqa: E402
from app.sandbox.runner import run_in_sandbox  # noqa: E402

configure_logging()


def validate_all_cartridges() -> int:
    """Validate every StackCartridge against the Fail-to-Pass acceptance gate."""
    init_db()
    with SessionLocal() as db:
        seed_database(db)

        rows = (
            db.query(StackCartridge, CaseStudyBlueprint)
            .join(CaseStudyBlueprint, StackCartridge.blueprint_id == CaseStudyBlueprint.id)
            .order_by(CaseStudyBlueprint.ticket_key.asc())
            .all()
        )

        print("\n=== Skillora 2.0 Cartridge Fail-to-Pass Acceptance Gate ===")
        print(f"{'Ticket':<10} {'Filename':<22} {'Starter Fail':<14} {'Fix Pass':<10} {'Validated':<10} {'Time(ms)':<8}")
        print("-" * 80)

        all_ok = True
        for cartridge, blueprint in rows:
            starter_res = run_in_sandbox(
                filename=cartridge.filename,
                starter_code=cartridge.starter_code,
                submitted_code=cartridge.starter_code,
                hidden_tests=cartridge.hidden_tests,
                docker_image=cartridge.docker_image,
            )
            fix_res = run_in_sandbox(
                filename=cartridge.filename,
                starter_code=cartridge.starter_code,
                submitted_code=cartridge.reference_fix,
                hidden_tests=cartridge.hidden_tests,
                docker_image=cartridge.docker_image,
            )

            starter_failed = starter_res["tests_passed"] is False
            fix_passed = fix_res["tests_passed"] is True
            gate_passed = starter_failed and fix_passed

            cartridge.is_validated = gate_passed
            if not gate_passed:
                all_ok = False

            total_ms = starter_res["execution_time_ms"] + fix_res["execution_time_ms"]
            print(
                f"{blueprint.ticket_key:<10} "
                f"{cartridge.filename:<22} "
                f"{str(starter_failed):<14} "
                f"{str(fix_passed):<10} "
                f"{str(gate_passed):<10} "
                f"{total_ms:<8}"
            )

        db.commit()
        print("-" * 80)
        print(f"Overall Gate Result: {'PASS' if all_ok else 'FAIL'}\n")
        return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(validate_all_cartridges())
