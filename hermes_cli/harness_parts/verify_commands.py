"""``harness verify``: the runtime verification packet — the status, snapshot,
config and migrate verbs run as child commands, the focused runtime tests, and
the repository's git state.

Split from ``runtime_commands`` (H2 sheet leftover, lane h10b-refac): one verb
and the three helpers only it calls.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timezone, UTC
from pathlib import Path

from agent_runtime.install_roots import paths
from agent_runtime.vocabulary import emit_json
from agent_runtime.vocabulary import git_command
from agent_runtime.store import load_agent_runtime_config
from agent_runtime.store import effective_config_summary, store_counts_status
from agent_runtime.profile_context import active_profile_name
from agent_runtime.vocabulary import scrub_secret_values
from agent_runtime.status import build_status
from hermes_cli.harness_support import harness_repo_root

__layer__ = "lanes"
__all__ = [
    "_cmd_verify",
    "_git_summary",
    "_run_verify_command",
    "_safe_output_summary",
]


def _cmd_verify(args) -> int:
    cfg = load_agent_runtime_config()
    started = datetime.now(UTC)
    # Anchored to the support module rather than ``Path(__file__)`` (which,
    # before lane H1 exec'd this file into harness.py, read as harness.py's path).
    repo_root = harness_repo_root()
    packet = {
        "schema_version": 1,
        "verification_id": f"harness_runtime_verify_{started.strftime('%Y%m%dT%H%M%SZ')}",
        "generated_at_utc": started.isoformat().replace("+00:00", "Z"),
        "mode": args.mode,
        "runtime_root": str(paths.store_root()),
        "hermes_profile": active_profile_name(),
        "hermes_home": os.environ.get("HERMES_HOME"),
        "harness_repo": _git_summary(repo_root),
        "runtime_config": effective_config_summary(cfg),
        "migration": store_counts_status(),
        "commands": [],
        "tests": [],
        "final_status": {},
    }
    commands = [
        ("harness status", [sys.executable, "-m", "hermes_cli.main", "harness", "status", "--json"]),
        ("harness snapshot", [sys.executable, "-m", "hermes_cli.main", "harness", "snapshot", "--json"]),
        ("harness config show", [sys.executable, "-m", "hermes_cli.main", "harness", "config", "show", "--json"]),
        ("harness migrate check", [sys.executable, "-m", "hermes_cli.main", "harness", "migrate", "--check", "--json"]),
    ]
    ok = True
    for label, command in commands:
        result = _run_verify_command(label, command, cwd=repo_root)
        packet["commands"].append(result)
        ok = ok and result["exit_code"] == 0
    if not args.skip_tests:
        test_result = _run_verify_command(
            "harness focused tests",
            [
                sys.executable,
                "-m",
                "pytest",
                "-o",
                "addopts=",
                "-q",
                "tests/agent_runtime/test_store.py",
                "tests/agent_runtime/test_snapshot.py",
                "tests/agent_runtime/test_status.py",
            ],
            cwd=repo_root,
        )
        packet["tests"].append(test_result)
        ok = ok and test_result["exit_code"] == 0
    try:
        packet["final_status"] = build_status()
    except Exception as exc:
        ok = False
        packet["final_status"] = {"error": type(exc).__name__}
    if args.mode == "live-tony":
        expected = _live_store_root()
        if not _store_roots_match(paths.store_root(), expected):
            ok = False
            packet.setdefault("issues", []).append({"kind": "runtime_root_mismatch", "expected": str(expected)})
    print(emit_json(packet) if args.json else f"verify ok={ok} commands={len(packet['commands'])} tests={len(packet['tests'])}")
    return 0 if ok else 2


def _live_store_root() -> Path:
    """The store root a live serve on THIS machine resolves by default.

    ``--mode live-tony`` asserts the configured store is this machine's default
    live store, never one owner's literal drive path.
    """
    from hermes_constants import get_default_hermes_root

    return get_default_hermes_root() / "agent-runtime"


def _store_roots_match(left: Path, right: Path) -> bool:
    def norm(path: Path) -> str:
        try:
            path = path.resolve()
        except OSError:
            pass
        return os.path.normcase(os.path.normpath(str(path)))

    return norm(left) == norm(right)


def _run_verify_command(label: str, command: list[str], *, cwd: Path) -> dict:
    started = time.monotonic()
    try:
        # encoding= pinned: text=True alone decodes with the locale codepage
        # (cp1252 on Windows), and non-cp1252 bytes in a sub-command's output
        # crash subprocess's reader thread without changing the exit code.
        completed = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        exit_code = completed.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = str(exc.stdout or "")
        stderr = str(exc.stderr or "") + "\n[verify command timed out]"
        exit_code = 124
    return {
        "label": label,
        "command": " ".join(command),
        "cwd": str(cwd),
        "exit_code": exit_code,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "stdout_summary": _safe_output_summary(stdout),
        "stderr_summary": _safe_output_summary(stderr),
    }


def _safe_output_summary(text: str) -> str:
    return scrub_secret_values(" ".join(str(text or "").split()))[:500]


def _git_summary(root: Path) -> dict:
    def run(args: list[str]) -> str | None:
        try:
            completed = subprocess.run(
                [git_command(), *args],
                cwd=root,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
        except Exception:
            return None
        return completed.stdout.strip() if completed.returncode == 0 else None

    status = run(["status", "--short"])
    return {"path": str(root), "git_head": run(["rev-parse", "HEAD"]), "dirty": bool(status)}
