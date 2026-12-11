"""Which CODE — not which COMMIT — is this checkout? RS-6's code tree.

Why this exists
---------------

``agent_runtime/install_roots/process_stamp.py`` answers *"what commit did this interpreter
load"*, and the launcher's RL-20 build-behind restart used to compare that
commit against the checkout's ``git rev-parse HEAD``. On 2026-09-07 at
16:25:09Z that comparison drained a perfectly healthy runtime because the
hermes head had moved — by a **docs-only landing**. The replacement started
while the first was still leaving, lost the socket lock for good, and the
session spent the rest of its life on the argv lane with `bridge stopped` on
the sheet (plan ``EterniaLauncher/docs/archive/mission_control/restart-drain-fence.md``
§0, ruling RS-6).

A commit is the wrong question. The right one is *"does this checkout contain
code the running runtime is not running"*, and that is answerable: hash the
tracked files a runtime can actually load and compare the hashes. A landing
that touched only prose, tests or CI does not move the digest, so RL-20 does
not restart, so a docs push cannot cost the operator their socket.

The rule, exactly
-----------------

``code_tree_for`` runs ``git ls-tree -r -z HEAD``, drops every entry the rule
below rejects, sorts what is left by the path's UTF-8 bytes, and takes a sha1
over ``<path>\\0<blob>\\n`` per entry. Dropped:

* anything under :data:`NON_RUNTIME_PREFIXES` — ``docs/``, ``tests/``,
  ``.github/``, ``Harness_Brain/`` — matched as a literal path prefix, so
  ``docsite/serve.py`` and ``tests_support/helper.py`` are KEPT (they are
  directories whose names begin with those letters, not those directories).
  ``Harness_Brain/`` is the fork's Obsidian vault: no runtime imports or reads
  it, and on 2026-10-05 three queue-only commits each restarted the live serve
  (plan ``turn-latency-h-turn1-2026-10-05.md`` stage D1, ruling D1-r1 — the vault
  only, not every ``*.md``, because the skills tree's markdown IS runtime data);
* **repo-root markdown**: a path containing no ``/`` at all whose name ends,
  case-insensitively, in a suffix from :data:`NON_RUNTIME_ROOT_SUFFIXES`
  (``.md``). ``README.md`` and ``AGENTS.md`` go; ``agent_runtime/skills/README.md``
  and ``skills/runtime-model/SKILL.md`` stay, because a live runtime reads and
  acts on the skills tree and a rule that dropped every ``.md`` would report a
  skill edit as a docs landing.

Both halves ride the register row as ``build.code_tree_rule`` (see
:func:`code_tree_rule`), so the launcher applies the rule it was HANDED rather
than a second copy of it that can drift. Two implementations still exist — one
Python, one Dart — and the shared fixture
``tests/fixtures/build_identity/code_tree_parity_tree.txt`` (byte-equal in
``EterniaLauncher/test/fixtures/build_identity/``) is what pins them to one
answer.

What the digest deliberately does NOT cover
-------------------------------------------

* **File modes.** ``ls-tree`` reports them and this hash ignores them: a
  ``chmod +x`` is not code a runtime loads differently.
* **Untracked and uncommitted work.** The digest is of ``HEAD``, exactly as the
  commit comparison was — RL-20 must not restart the runtime on every keystroke
  in the checkout.
* **A non-git source.** No repo, no ``git``, a Docker image built from a baked
  sha: the digest is ``None`` with a typed reason, never fabricated. A
  fabricated digest is a well-formed wrong answer, which is the class
  ``build_stamp``'s whole contract exists to refuse.

The lock half of the build triple
---------------------------------

A code tree names the first-party code; it says nothing about the third-party
environment that code runs on. Plan
``EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md``
§0 defines "the same debug build" as ``(code_tree, HEAD commit, dirty flag,
uv.lock hash)``: a Developer Edition is an editable install whose venv ``pm``
syncs to ``uv.lock``, so two serves on one commit but different locks are two
builds. :func:`uv_lock_digest_for` is that fourth term — sha256 over the
lock's bytes, the same digest ``pm/packages.py::_uv_lock_digest`` keys its
sync on (``uv.lock`` is ``eol=lf`` in ``.gitattributes``, so the bytes agree
across machines). It reads the WORKING-TREE file, not HEAD's blob: the venv is
synced to what is on disk, and an uncommitted lock edit is exactly what the
``dirty`` flag beside it reports. A bundled edition that ships no ``uv.lock``
answers ``None`` with ``lock_missing`` — never a hash of something else.

Contract
--------

**Never raises.** Every failure yields a :class:`CodeTree` whose ``code_tree``
is ``None`` and whose ``reason`` is a typed token. This runs on the boot path;
an instrument may not be why a boot did not happen.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from agent_runtime.git_cmd import run_git

__layer__ = "stores"

__all__ = [
    "CODE_TREE_TIMEOUT_SECONDS",
    "NON_RUNTIME_PREFIXES",
    "NON_RUNTIME_ROOT_SUFFIXES",
    "UV_LOCK_FILENAME",
    "CodeTree",
    "UvLockDigest",
    "code_tree_digest",
    "code_tree_for",
    "code_tree_from_index",
    "code_tree_rule",
    "code_tree_unchanged",
    "is_commit_id",
    "is_runtime_path",
    "parse_ls_files_stage_z",
    "parse_ls_tree_z",
    "parse_tree_list",
    "uv_lock_digest_for",
]

#: Path prefixes whose contents no running hermes loads. Literal prefixes, each
#: ending in ``/`` so a directory NAME that merely starts with these letters is
#: not swept up with it. Defined once, here, and published on the register row.
NON_RUNTIME_PREFIXES: tuple[str, ...] = ("docs/", "tests/", ".github/", "Harness_Brain/")

#: Suffixes that make a REPO-ROOT file non-runtime — a path with no ``/`` in it
#: whose name ends in one of these, matched case-insensitively. The root of this
#: repo carries ``README.md``, ``AGENTS.md`` and their siblings, which are the
#: docs that do not live under ``docs/``; markdown deeper in the tree is data a
#: runtime reads (the skills tree) and stays.
NON_RUNTIME_ROOT_SUFFIXES: tuple[str, ...] = (".md",)

#: Hard bound on the ``ls-tree`` probe. Four times ``build_stamp``'s
#: ``GIT_TIMEOUT_SECONDS`` because this reads every tracked path in the tree
#: (9,000+ here) where that one reads a single line, and a bound that fires on
#: a cold file cache would publish "this checkout has no code tree" for a
#: checkout that has one.
CODE_TREE_TIMEOUT_SECONDS = 8.0


@dataclass(frozen=True, slots=True)
class CodeTree:
    """The digest of a checkout's runtime files, and how confidently we know it."""

    #: 40-char sha1 hex, or None when it could not be measured.
    code_tree: str | None
    #: Empty when resolved; otherwise a typed token (``git_missing``,
    #: ``git_timeout``, ``git_failed``, ``git_error``).
    reason: str
    #: How many entries survived the rule. None when nothing was measured — a
    #: zero would read as "this checkout has no code", which is a different
    #: (and alarming) fact.
    entry_count: int | None


#: The lock file whose bytes are the fourth term of the build triple.
UV_LOCK_FILENAME = "uv.lock"


@dataclass(frozen=True, slots=True)
class UvLockDigest:
    """sha256 of the checkout's ``uv.lock``, and why it is null when it is."""

    #: 64-char sha256 hex, or None when it could not be measured.
    sha256: str | None
    #: Empty when resolved; otherwise ``no_root``, ``lock_missing`` or
    #: ``lock_unreadable``.
    reason: str


def uv_lock_digest_for(root: Path | str | None) -> UvLockDigest:
    """sha256 of ``<root>/uv.lock``'s bytes. Never raises; see the module doc."""

    if root is None:
        return UvLockDigest(sha256=None, reason="no_root")
    try:
        path = Path(root) / UV_LOCK_FILENAME
        if not path.is_file():
            return UvLockDigest(sha256=None, reason="lock_missing")
        return UvLockDigest(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), reason="")
    except Exception:
        return UvLockDigest(sha256=None, reason="lock_unreadable")


def code_tree_rule() -> dict[str, Any]:
    """The rule itself, in the shape that rides the register row.

    A fresh dict of fresh lists every call: this value is handed to a reader
    (the launcher, over the wire) and a reader that mutated what it was given
    must not be able to change what the next one is told.
    """

    return {
        "prefixes": list(NON_RUNTIME_PREFIXES),
        "root_suffixes": list(NON_RUNTIME_ROOT_SUFFIXES),
    }


def is_runtime_path(path: str) -> bool:
    """Does *path* name a file a running hermes can load? See the module doc."""

    if not path:
        return False
    for prefix in NON_RUNTIME_PREFIXES:
        if path.startswith(prefix):
            return False
    if "/" not in path:
        lowered = path.lower()
        for suffix in NON_RUNTIME_ROOT_SUFFIXES:
            if lowered.endswith(suffix):
                return False
    return True


def code_tree_digest(entries: Iterable[tuple[str, str]]) -> str:
    """sha1 over the sorted ``(path, blob)`` pairs that survive the rule.

    The framing is ``<path>\\0<blob>\\n`` per entry, in ascending order of the
    path's UTF-8 bytes. Both halves matter and both are mirrored in Dart: the
    NUL keeps a path from running into a blob, and sorting by bytes rather than
    by the host language's collation is what makes two languages agree.

    An empty result is the sha1 of the empty string, not an error: a tree of
    nothing but prose is a real (if improbable) answer, and refusing to name it
    would make "no runtime files" indistinguishable from "git did not answer".
    """

    kept = [
        (path, blob.strip().lower())
        for path, blob in entries
        if is_runtime_path(path)
    ]
    kept.sort(key=lambda pair: pair[0].encode("utf-8"))
    digest = hashlib.sha1()
    for path, blob in kept:
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(blob.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def parse_ls_tree_z(raw: str) -> list[tuple[str, str]]:
    """Read ``git ls-tree -r -z`` output into ``(path, blob)`` pairs.

    ``-z`` rather than the default: without it git C-quotes any path with a
    space, a quote or a non-ASCII byte in it, and a digest computed over quoted
    paths on one machine and unquoted ones on another is two different digests
    for one tree.

    Every record ``-r`` returns participates, gitlinks included: a submodule's
    commit id IS code identity, and a rule that skipped it would call a
    submodule bump a docs landing.
    """

    entries: list[tuple[str, str]] = []
    for record in raw.split("\0"):
        if not record:
            continue
        head, tab, path = record.partition("\t")
        if not tab or not path:
            continue
        fields = head.split()
        if len(fields) < 3:
            continue
        entries.append((path, fields[2]))
    return entries


def parse_tree_list(text: str) -> list[tuple[str, str]]:
    """Read the ``<path>\\t<blob>`` fixture format. Blank and ``#`` lines skipped."""

    entries: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        path, tab, blob = line.partition("\t")
        if not tab:
            continue
        entries.append((path, blob.strip()))
    return entries


def parse_ls_files_stage_z(raw: str) -> list[tuple[str, str]] | None:
    """Read ``git ls-files -s -z`` output into ``(path, blob)`` pairs, or None when it cannot stand for HEAD.

    A record is ``<mode> <blob> <stage>\\t<path>``. None — the caller reads ``HEAD`` instead — for an
    index entry no ``ls-tree`` would print: a conflict stage, or a sparse-index directory (mode 040000).
    """

    entries: list[tuple[str, str]] = []
    for record in raw.split("\0"):
        if not record:
            continue
        head, tab, path = record.partition("\t")
        fields = head.split()
        if not tab or not path or len(fields) < 3:
            return None
        if fields[2] != "0" or fields[0] == "040000":
            return None
        entries.append((path, fields[1]))
    return entries


def code_tree_from_index(root: Path | str) -> CodeTree | None:
    """HEAD's code tree read from the INDEX, for a checkout whose index is proven to match HEAD. Never raises.

    RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER: ``ls-tree`` reads HEAD's tree objects, and
    on a clone with thousands of packs every object-reading git pays ~2 s just to open them
    (``ls-files`` reads only ``.git/index``: ~0.2 s on the same clone). When ``git status`` says no
    path differs between the index and HEAD, the index lists exactly HEAD's ``(path, blob)`` pairs,
    so the digest is the one :func:`code_tree_for` computes. The CALLER owns that proof; this only
    reads the index. None when the index cannot answer (git failed, a conflict stage, a sparse
    directory) — the caller then asks HEAD.
    """

    try:
        completed = run_git(
            ["ls-files", "-s", "-z"],
            cwd=str(root),
            encoding="utf-8",
            errors="replace",
            timeout=CODE_TREE_TIMEOUT_SECONDS,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"},
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    entries = parse_ls_files_stage_z(completed.stdout or "")
    if entries is None:
        return None
    kept = [pair for pair in entries if is_runtime_path(pair[0])]
    return CodeTree(code_tree=code_tree_digest(entries), reason="", entry_count=len(kept))


def code_tree_for(root: Path | str, head: str = "HEAD") -> CodeTree:
    """The code tree of *head* in the checkout at *root*. Never raises.

    RS-6 spells this ``code_tree_for(head)``; the checkout has to be named too,
    because ``build_stamp`` already resolved one and this module refuses to
    resolve a second (see ``checkout_probe.repo_root_for`` — one walker, one answer).
    """

    try:
        completed = run_git(
            ["ls-tree", "-r", "-z", head],
            cwd=str(root),
            encoding="utf-8",
            errors="replace",
            timeout=CODE_TREE_TIMEOUT_SECONDS,
            # stdin pinned to the null device for the reason ``build_stamp``
            # states at length: a child inheriting serve's stdin pipe blocks
            # forever against the Launcher's open pipe.
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"},
        )
    except FileNotFoundError:
        return CodeTree(code_tree=None, reason="git_missing", entry_count=None)
    except subprocess.TimeoutExpired:
        return CodeTree(code_tree=None, reason="git_timeout", entry_count=None)
    except Exception:  # pragma: no cover - defensive; must never raise
        return CodeTree(code_tree=None, reason="git_error", entry_count=None)
    if completed.returncode != 0:
        return CodeTree(code_tree=None, reason="git_failed", entry_count=None)

    entries = parse_ls_tree_z(completed.stdout or "")
    kept = [pair for pair in entries if is_runtime_path(pair[0])]
    return CodeTree(
        code_tree=code_tree_digest(entries),
        reason="",
        entry_count=len(kept),
    )


#: A commit id this module will hand to ``git ls-tree`` as a revision: hex only,
#: so a recorded value can never be read by git as an option.
_COMMIT_ID_CHARS = frozenset("0123456789abcdef")


def is_commit_id(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return 7 <= len(text) <= 64 and set(text) <= _COMMIT_ID_CHARS


def code_tree_unchanged(root: Path | str, previous: Any, current: Any) -> bool:
    """Do commits *previous* and *current* of the checkout at *root* load the same code?

    True only when both code trees resolve and are equal — the serve's own
    rule (:func:`code_tree_for`), so a vault- or docs-only commit answers True.
    Any unanswerable side (not a commit id, git missing, an unknown commit)
    answers False, which keeps every caller on its old commit-keyed path.
    Costs two ``git ls-tree`` runs; callers ask only after the COMMIT moved.
    """

    if not is_commit_id(previous) or not is_commit_id(current):
        return False
    before = code_tree_for(root, str(previous).strip())
    if before.code_tree is None:
        return False
    after = code_tree_for(root, str(current).strip())
    return after.code_tree == before.code_tree
