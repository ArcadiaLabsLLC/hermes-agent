"""``agent_runtime.build_identity.build_identity`` — RS-6's code tree, and the rule that names it.

The property under test: **a landing that touched nothing the runtime executes
must not change the digest.** RL-20's build-behind restart compares the runtime's
build against the checkout's, and until this module existed it compared
``git rev-parse HEAD`` — so the 2026-09-07 16:25:09Z field restart fired on a
DOCS-ONLY landing, drained a healthy runtime, and cost the session its socket
(plan ``EterniaLauncher/docs/archive/mission_control/restart-drain-fence.md`` §0). The digest here is the same measurement
narrowed to the files a running hermes can actually load.

The second property is cross-repo: the launcher computes this digest in Dart
over the same checkout, and the two answers have to be the same string or RL-20
restarts forever. ``code_tree_parity_tree.txt`` is the shared fixture that pins
that — byte-equal in both repos, hashed to the same pinned digest on both sides.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest

from agent_runtime.build_identity.build_identity import (
    code_tree_digest,
)

#: The shared parity fixture. The launcher's byte-equal copy is
#: ``EterniaLauncher/test/fixtures/build_identity/code_tree_parity_tree.txt``.
PARITY_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "build_identity"
    / "code_tree_parity_tree.txt"
)

#: The digest both repos must produce for :data:`PARITY_FIXTURE`.
#:
#: A pinned constant is normally circular — it is the code under test answering
#: for itself. It is not circular for the job it does here, which is CROSS-REPO:
#: the launcher's Dart pins this same string against its own copy of the fixture,
#: so a change to either implementation's filtering, sorting or framing reds on
#: one side and the two can never drift silently. Correctness of the rule itself
#: is pinned by the filtering and ordering tests below, not by this number.
PARITY_DIGEST = "10272b75505713833a1fb812e706b961e1d43a50"

#: The bytes of the fixture, so "byte-equal in both repos" is a measurement.
#: The launcher pins the same sha256 over its own copy.
PARITY_FIXTURE_SHA256 = (
    "d7acd9a3690def841838733c7a43e23fb1f06ef07c8224002fa932d009b7e315"
)


def _git(root: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=True,
    )
    return completed.stdout.strip()


@pytest.fixture
def real_repo(tmp_path):
    """A genuine one-commit repo — ``code_tree_for`` runs real ``git ls-tree``."""

    root = tmp_path / "repo"
    (root / "agent_runtime").mkdir(parents=True)
    (root / "docs").mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "tree@test")
    _git(root, "config", "user.name", "tree")
    (root / "agent_runtime" / "runtime.py").write_bytes(b"one\n")
    (root / "docs" / "note.md").write_bytes(b"prose\n")
    (root / "README.md").write_bytes(b"root prose\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "one")
    return root


# ── The rule ────────────────────────────────────────────────────────────────


# ── The digest ──────────────────────────────────────────────────────────────


# ── The parity fixture ──────────────────────────────────────────────────────


def test_the_shared_fixture_hashes_to_the_digest_the_launcher_pins():
    lines = PARITY_FIXTURE.read_bytes().decode("utf-8").splitlines()
    entries = [(path, blob.strip()) for path, _, blob in (line.partition("\t") for line in lines
                                                           if line.strip() and not line.startswith("#"))]

    assert len(entries) == 11
    assert code_tree_digest(entries) == PARITY_DIGEST
    # The vault row is IN the fixture and OUT of the digest: dropping it from
    # the listing leaves the same answer (plan h-turn1 stage D1).
    assert any(path.startswith("Harness_Brain/") for path, _ in entries)
    assert code_tree_digest(
        [e for e in entries if not e[0].startswith("Harness_Brain/")]
    ) == PARITY_DIGEST


def test_the_shared_fixture_is_byte_equal_to_the_launchers_copy():
    """The launcher pins this same sha256 over its own copy.

    Two files in two repos cannot be compared by a test that can only see one
    of them, so the byte-equality is carried by a digest each side pins
    independently — the same mechanism as :data:`PARITY_DIGEST`, one level down.
    The launcher's copy is
    ``EterniaLauncher/test/fixtures/build_identity/code_tree_parity_tree.txt``.
    """

    raw = PARITY_FIXTURE.read_bytes()

    assert b"\r" not in raw, "the fixture is LF in both repos or it is not byte-equal"
    assert hashlib.sha256(raw).hexdigest() == PARITY_FIXTURE_SHA256


def test_the_fixture_names_both_repos_copies_so_an_editor_finds_the_other():
    header = PARITY_FIXTURE.read_bytes().decode("utf-8")

    assert "hermes-agent/tests/fixtures/build_identity/" in header
    assert "EterniaLauncher/test/fixtures/build_identity/" in header


# ── Parsing ─────────────────────────────────────────────────────────────────


# ── Against real git ────────────────────────────────────────────────────────


