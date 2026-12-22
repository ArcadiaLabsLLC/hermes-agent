"""Mission-chat repo grounding — the workdir ladder (G6).

``mission_chat_reply`` built its ``AgentRunRequest`` with no ``workdir``, so a
turn ran in whatever cwd the serve process happened to hold and every relative
path the agent used resolved against *that* (archive/2026-08-22-pre-consolidation/mission-chat-lane-gap-audit.md G6).
The fix reuses the existing seam — ``AgentRunRequest.workdir``, which
``profile_runner`` already honors with chdir + ``TERMINAL_CWD`` — and adds no
parallel one.

Grounding is a ladder, and each rung is provable: workspace pointer → persona
repo_scope → the process cwd.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.chat_turn import WORKDIR_SOURCE_PERSONA_REPO_SCOPE, WORKDIR_SOURCE_PROCESS_CWD, resolve_mission_chat_workdir


def _same(path: str | None, expected: Path) -> bool:
    return path is not None and Path(path) == expected.resolve()


# ── the ladder ──────────────────────────────────────────────────────────────


def test_repo_scope_is_the_last_rung(tmp_path):
    repo = tmp_path / "product"
    repo.mkdir()

    resolved = resolve_mission_chat_workdir(repo_scope=str(repo))

    assert _same(resolved.path, repo)
    assert resolved.source == WORKDIR_SOURCE_PERSONA_REPO_SCOPE


def test_nothing_configured_keeps_the_process_cwd():
    # The pre-G6 behavior, preserved exactly: no workdir is passed, so
    # profile_runner never chdirs and never exports TERMINAL_CWD.
    resolved = resolve_mission_chat_workdir()

    assert resolved.path is None
    assert resolved.grounded is False
    assert resolved.source == WORKDIR_SOURCE_PROCESS_CWD


def test_an_unresolvable_repo_scope_is_not_re_typed_here(tmp_path):
    # machine_roots / profile_readiness already own that taxonomy; minting a
    # second row for one fact is how authorities multiply.
    resolved = resolve_mission_chat_workdir(
        repo_scope=str(tmp_path / "gone")
    )

    assert resolved.path is None


# ── resolver + live-turn wiring ─────────────────────────────────────────────
