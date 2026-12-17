"""Deterministic Ephemeral Sandbox Runner & Unified Git-Diff Engine (Phase 2)."""

import difflib
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger("skillora.sandbox")


def compute_git_diff(filename: str, starter_code: str, submitted_code: str) -> str:
    """Compute an exact deterministic unified diff between starter_code and submitted_code."""
    starter_lines = starter_code.splitlines(keepends=True)
    submitted_lines = submitted_code.splitlines(keepends=True)
    diff_iter = difflib.unified_diff(
        starter_lines,
        submitted_lines,
        fromfile=f"a/{filename}",
        tofile=f"b/{filename}",
        lineterm="",
    )
    diff_text = "\n".join(line.rstrip("\n") for line in diff_iter)
    return diff_text


def _run_local_pytest(tmpdir: Path, timeout_sec: int) -> tuple[int, str]:
    """Execute pytest -q inside an isolated temporary directory."""
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "test_hidden.py"],
            cwd=str(tmpdir),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        logs = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return int(proc.returncode), logs.strip() or "No pytest output captured."
    except subprocess.TimeoutExpired:
        return 124, f"Sandbox execution timed out after {timeout_sec}s."


def _run_docker_pytest(
    tmpdir: Path,
    docker_image: str,
    timeout_sec: int,
) -> tuple[int, str, bool]:
    """
    Execute pytest inside an ephemeral Docker container with strict resource & network isolation:
    --network=none, 256m RAM, 0.5 CPU, read-only root FS, 32m /tmp tmpfs, hard timeout.
    """
    container = None
    try:
        import docker  # type: ignore

        client = docker.from_env()
        container = client.containers.run(
            image=docker_image,
            command=["pytest", "-p", "no:cacheprovider", "-q", "/workspace/test_hidden.py"],
            volumes={str(tmpdir): {"bind": "/workspace", "mode": "ro"}},
            working_dir="/workspace",
            network_disabled=True,
            mem_limit="256m",
            nano_cpus=500_000_000,
            read_only=True,
            tmpfs={"/tmp": "size=32m"},
            detach=True,
        )
        try:
            wait_result = container.wait(timeout=timeout_sec)
            logs = container.logs(stdout=True, stderr=True).decode("utf-8", errors="replace").strip()
            exit_code = int(wait_result.get("StatusCode", 1))
            return exit_code, logs or "No container output captured.", True
        except Exception as wait_exc:
            try:
                container.kill()
            except Exception:
                pass
            return 124, f"Docker sandbox timed out or failed ({wait_exc}).", True
    except Exception as exc:
        logger.warning("Docker sandbox unavailable (%s); falling back to isolated local pytest.", exc)
        return 1, str(exc), False
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except Exception:
                pass


def run_in_sandbox(
    filename: str,
    starter_code: str,
    submitted_code: str,
    hidden_tests: str,
    docker_image: str = "python:3.11-slim",
    timeout_sec: int = 15,
) -> dict[str, Any]:
    """
    Execute submitted_code against hidden_tests inside an ephemeral sandbox and return
    exact unified git_diff, test pass status, exit code, execution duration, and logs.
    """
    settings = get_settings()
    mode = os.environ.get("SANDBOX_MODE", settings.SANDBOX_MODE).strip().lower()
    git_diff = compute_git_diff(filename, starter_code, submitted_code)

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="skillora_sbx_") as tmp:
        tmpdir = Path(tmp)
        (tmpdir / filename).write_text(submitted_code, encoding="utf-8")
        (tmpdir / "test_hidden.py").write_text(hidden_tests, encoding="utf-8")

        if mode == "docker":
            exit_code, test_logs, docker_used = _run_docker_pytest(tmpdir, docker_image, timeout_sec)
            if docker_used:
                sandbox_mode = "docker"
            else:
                exit_code, test_logs = _run_local_pytest(tmpdir, timeout_sec)
                sandbox_mode = "local_fallback"
        else:
            exit_code, test_logs = _run_local_pytest(tmpdir, timeout_sec)
            sandbox_mode = "local"

    execution_time_ms = max(1, int((time.perf_counter() - started) * 1000))
    tests_passed = exit_code == 0

    return {
        "tests_passed": tests_passed,
        "exit_code": exit_code,
        "execution_time_ms": execution_time_ms,
        "test_logs": test_logs,
        "git_diff": git_diff,
        "sandbox_mode": sandbox_mode,
    }
