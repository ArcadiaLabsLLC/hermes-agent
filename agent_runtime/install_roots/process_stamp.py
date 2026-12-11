"""Which CODE is this process running? — the runtime's self-reported build stamp.

Why this exists
---------------

The live hermes runtime is an EDITABLE INSTALL of the primary checkout: today
every launcher restart spawns a fresh ``harness serve`` child, so landed fixes
are picked up for free and nobody has ever had to ask what code a runtime is
on. The durable runtime-root service retires that accident — a service that
survives launcher restarts silently keeps running last week's code.

This repo already knows what a week-stale capability looks like. The
``agent_chat_send(wait=false)`` dead-flag-proxy incident ran green for a week
while the capability was gated on a cache flag nobody had set, and the `.pyd`
lock that forced an awaited serve shutdown is the same shape: a process
outliving the assumption that it matches the checkout. So the FIRST slice of
the service migration ships the handshake — the runtime stamps its own build,
a client compares it against the install, and "the service is stale" becomes a
measurement instead of a theory.

Contract
--------

* **Never raises.** No repo, no ``git`` on PATH, a hung ``git`` — every one of
  those yields a typed *unknown* stamp carrying the reason. A stamp is
  emitted on the boot frame of a process whose job is to come up; an
  instrument may not be why it does not.
* **Absent means NOT MEASURED.** ``commit``/``dirty`` are ``None`` when they
  could not be resolved — never ``""``, never ``"unknown"``, never
  ``False``-by-default. A fabricated value here would be indistinguishable
  from a real one, which is precisely the false-all-clear class this whole
  workstream exists to retire (a wrong root answers ``ok: true, count: 0``;
  a fabricated ``dirty: false`` answers "you are current" for a runtime that
  is not).
* **Resolved once per process**, behind a lock, and cached: the stamp is a
  property of the code this interpreter LOADED, and re-measuring it per
  request would answer for the checkout as it is now — a different question,
  and one that costs three subprocesses to ask.
* **RS-6: a commit is not a build.** The stamp also carries ``code_tree`` — a
  digest of the tracked files a runtime can load, defined in
  ``agent_runtime/install_roots/build_identity.py`` — because the launcher's build-behind
  restart used to compare commits and therefore drained a healthy runtime for
  a DOCS-ONLY landing (2026-09-07 16:25:09Z; the replacement lost the socket
  lock and the session finished on the argv lane). The commit stays: it is
  what a human reads and what the receipts join on.
* **The build triple** (plan
  ``EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md``
  §0, row ``RT-BUILD-TRIPLE-READY``): "the same debug build" is ``code_tree``
  + ``commit`` + ``dirty`` + ``uv_lock_sha256``, so a QA run label and a
  running serve compare on all four. The lock hash is measured in EVERY arm,
  git or not — it is a file read, not a git question — and a bundle that
  ships no ``uv.lock`` says ``lock_missing`` in ``uv_lock_reason``.

The process facts (``pid``, ``boot_at``, ``uptime_ms``) are deliberately NOT
cached: uptime is computed from a monotonic baseline captured at import, so a
wall-clock adjustment (NTP step, DST, a VM resume) cannot make a live service
look like it booted in the future or ran for negative time.
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone, UTC
from pathlib import Path
from typing import Any

from .build_identity import (
    CodeTree,
    UvLockDigest,
    CODE_TREE_TIMEOUT_SECONDS,
    code_tree_for,
    code_tree_from_index,
    code_tree_rule,
    uv_lock_digest_for,
)
from agent_runtime.git_cmd import run_git

__layer__ = "stores"

__all__ = [
    "GIT_TIMEOUT_SECONDS",
    "SOURCE_BUILD_SHA_FILE",
    "SOURCE_GIT",
    "SOURCE_UNKNOWN",
    "BuildStamp",
    "baked_build_stamp",
    "build_stamp",
    "checkout_bound_enabled",
    "prefetch_build_stamp",
    "reset_build_stamp_cache",
]

#: Hard bound on either git probe. A stamp is boot-path work; a git that hangs
#: on a network-mounted or locked repo must cost the boot two seconds, not the
#: boot itself.
GIT_TIMEOUT_SECONDS = 2.0

#: The commit came from a live ``git`` in the checkout this module lives in.
SOURCE_GIT = "git"
#: The commit came from ``<repo>/.hermes_build_sha`` — the Docker image path,
#: where ``.dockerignore`` excludes ``.git`` entirely (see
#: ``hermes_cli/build_info.py``). Dirty state is unknowable there and stays None.
SOURCE_BUILD_SHA_FILE = "build_sha_file"
#: Nothing could be measured. ``reason`` says what was tried.
SOURCE_UNKNOWN = "unknown"

_BUILD_SHA_FILENAME = ".hermes_build_sha"

#: ``reason`` when config ``updates.checkout_bound`` is off: git was deliberately not consulted.
REASON_CHECKOUT_BOUND_OFF = "checkout_bound_off"

# Captured at import — as close to process start as this module can observe.
# The pair is the point: the epoch value is what a human reads, the monotonic
# value is what uptime is computed FROM, so uptime survives clock steps.
_BOOT_EPOCH = time.time()
_BOOT_MONOTONIC = time.monotonic()

_cache_lock = threading.Lock()
_cached_stamp: BuildStamp | None = None
#: The one prefetch thread this process started, so a second ask starts nothing.
_prefetch_thread: threading.Thread | None = None


@dataclass(frozen=True, slots=True)
class BuildStamp:
    """What code this process is running, and how confidently we know it."""

    #: Full 40-char commit hash, or None when it could not be measured.
    commit: str | None
    #: True when the checkout has ANY tracked modification. None when the
    #: question could not be answered (no git, timeout, image build).
    dirty: bool | None
    #: One of SOURCE_GIT / SOURCE_BUILD_SHA_FILE / SOURCE_UNKNOWN.
    source: str
    #: Empty when fully resolved; otherwise a typed token naming what failed
    #: (``no_repo_root``, ``git_missing``, ``git_timeout``, ``git_failed``,
    #: ``dirty_unknown:<token>``…).
    reason: str
    #: The checkout the answer is about, or None when none was found.
    repo_root: str | None
    #: When the resolution ran (UTC ISO-8601, ``Z``).
    resolved_at: str
    #: **RS-6.** sha1 over the tracked files a runtime can load — see
    #: ``agent_runtime/install_roots/build_identity.py``. None when nothing was measured,
    #: which includes every non-``git`` source: a baked sha is a commit with no
    #: tree behind it, and a digest invented for it would be a well-formed
    #: wrong answer of exactly the class this module refuses.
    code_tree: str | None
    #: Empty when the digest resolved; otherwise a typed token —
    #: ``not_git:<source>`` when there was no tree to read at all, or the
    #: ``git_*`` token ``code_tree_for`` returned.
    code_tree_reason: str
    #: sha256 of the checkout's ``uv.lock`` — the triple's lock term — or None
    #: when it could not be read. Defaulted so a stamp built without it reads
    #: as NOT MEASURED, never as a hash.
    uv_lock_sha256: str | None = None
    #: Empty when the lock hash resolved; otherwise ``no_root``,
    #: ``lock_missing`` or ``lock_unreadable`` (``not_measured`` by default).
    uv_lock_reason: str = "not_measured"

    @property
    def resolved(self) -> bool:
        return self.commit is not None

    def frame_payload(self) -> dict[str, Any]:
        """The ``build`` block on the serve ``ready`` frame and the register row.

        Deliberately the keys a client needs to answer "is this service running
        my install?" — the rest is available from the ``version`` op at any
        time, so the boot frame does not carry a report nobody reads.

        **RS-6 added three.** ``code_tree`` is what RL-20 now compares (a commit
        moves on a docs landing; the digest does not, and the 2026-09-07
        16:25:09Z restart that cost a session its socket is what that
        distinction is worth). ``code_tree_rule`` is the RULE that produced it,
        published so the launcher applies the one it was handed rather than a
        second copy that can drift. ``code_tree_reason`` is why a null is null:
        a launcher falling back to the commit comparison should be able to say
        whether it fell back for an old hermes, a Docker image, or a git that
        timed out.
        """

        return {
            "commit": self.commit,
            "dirty": self.dirty,
            "source": self.source,
            "resolved_at": self.resolved_at,
            "code_tree": self.code_tree,
            "code_tree_rule": code_tree_rule(),
            "code_tree_reason": self.code_tree_reason,
            "uv_lock_sha256": self.uv_lock_sha256,
            "uv_lock_reason": self.uv_lock_reason,
        }

    def payload(self) -> dict[str, Any]:
        """The full stamp: the frame block plus provenance and process facts."""

        return {
            **self.frame_payload(),
            "reason": self.reason,
            "repo_root": self.repo_root,
            "commit_short": self.commit[:8] if self.commit else None,
            "pid": os.getpid(),
            "boot_at": _iso(_BOOT_EPOCH),
            "uptime_ms": int((time.monotonic() - _BOOT_MONOTONIC) * 1000),
        }


def build_stamp(*, refresh: bool = False) -> BuildStamp:
    """This process's build stamp, resolved once and cached.

    ``refresh=True`` re-measures — for tests, and for a future explicit
    operator verb. Nothing on the request path should pass it: the stamp
    answers "what code did this interpreter load", which cannot change while
    the process lives.
    """

    global _cached_stamp
    with _cache_lock:
        if _cached_stamp is not None and not refresh:
            return _cached_stamp
        stamp = _resolve()
        _cached_stamp = stamp
        return stamp


def prefetch_build_stamp() -> threading.Thread | None:
    """Start resolving :func:`build_stamp` on a daemon thread; return the thread (None when cached).

    RT-HARNESS-SERVE-COLD-BOOT: the serve's ``ready`` frame needs the stamp, and resolving it is
    up to three git processes (``rev-parse``, ``status``, ``ls-tree``) that the boot used to wait
    for serially inside ``_boot_store_and_identity`` — 0.8-1.5 s on a loaded Windows box. Started
    at the serve verb's entry, the git work runs beside the serve's own imports instead. The
    stamp is the same value either way: ``build_stamp`` resolves under ``_cache_lock``, so the
    boot's reader waits for this thread's answer (or, if the thread failed, resolves it itself)
    and never sees a second resolution. A second call while one is in flight starts nothing (the
    harness entry starts it, and the serve trampoline asks again for a caller that skipped the
    entry). Never raises.
    """

    global _prefetch_thread
    if _cached_stamp is not None or _prefetch_thread is not None:
        return None
    try:
        import contextvars

        context = contextvars.copy_context()
        thread = threading.Thread(
            target=context.run, args=(_prefetch_quietly,), name="build-stamp-prefetch", daemon=True
        )
        thread.start()
    except Exception:  # pragma: no cover - a thread that cannot start leaves the lazy path as it was
        return None
    _prefetch_thread = thread
    return thread


def _prefetch_quietly() -> None:
    try:
        build_stamp()
    except Exception:  # pragma: no cover - the boot's own call resolves (and reports) it again
        pass


def reset_build_stamp_cache() -> None:
    """Drop the memo. Tests only — a live process's stamp does not change."""

    global _cached_stamp, _prefetch_thread
    with _cache_lock:
        _cached_stamp = None
        _prefetch_thread = None


def repo_root_for(start: Path | None = None) -> Path | None:
    """Walk up from *start* (default: this module) to the checkout root.

    ``.git`` is matched with ``exists()``, not ``is_dir()``: in a linked
    worktree — which is how every agent in this stack is supposed to work —
    ``.git`` is a FILE pointing at the common dir, and an ``is_dir()`` probe
    would report "no repo" for exactly the checkouts most likely to be running
    unlanded code.
    """

    try:
        current = Path(start if start is not None else __file__).resolve()
    except OSError:  # pragma: no cover - defensive
        return None
    if current.is_file():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def checkout_bound_enabled() -> bool:
    """Config ``updates.checkout_bound`` (default on): may this Hermes consult a git checkout about
    ITSELF or the repos it works in (git build stamp, repo dirty state)? A distribution that ships
    as a wheel (the bundled desktop profile) turns it off and is identified by its baked stamp.
    An unreadable config keeps today's behaviour (on); never raises."""
    try:
        from hermes_cli.config_switches import config_switch
    except Exception:  # pragma: no cover - a stamp must never raise
        return True
    return config_switch("updates", "checkout_bound")


def baked_build_stamp() -> BuildStamp:
    """The stamp of a wheel-installed Hermes: the baked sha, or unmeasured — no git, ever.

    The one reading a distribution that is not a checkout gets: config
    ``updates.checkout_bound: false`` routes :func:`build_stamp` here, and an
    embedded runtime (no subprocess, no config read before boot) calls it
    directly. Never raises.
    """

    baked_root = _fallback_repo_root()
    commit = _baked_sha(baked_root)
    source = SOURCE_BUILD_SHA_FILE if commit else SOURCE_UNKNOWN
    lock = uv_lock_digest_for(baked_root)
    return BuildStamp(
        commit=commit,
        dirty=None,
        source=source,
        reason=REASON_CHECKOUT_BOUND_OFF,
        repo_root=str(baked_root or "") if commit else None,
        resolved_at=_iso(time.time()),
        code_tree=None,
        code_tree_reason=f"not_git:{source}",
        uv_lock_sha256=lock.sha256,
        uv_lock_reason=lock.reason,
    )


def _resolve() -> BuildStamp:
    resolved_at = _iso(time.time())
    if not checkout_bound_enabled():
        return baked_build_stamp()
    try:
        root = repo_root_for()
    except Exception:  # pragma: no cover - defensive; must never raise
        root = None
    # The triple's lock term: a file read, so every arm below carries it.
    lock: UvLockDigest = uv_lock_digest_for(root if root is not None else _fallback_repo_root())

    if root is None:
        # No checkout above this module. A Docker image is the expected case
        # (``.dockerignore`` drops ``.git``), so try the baked sha before
        # declaring the build unmeasurable.
        commit = _baked_sha(_fallback_repo_root())
        if commit:
            return BuildStamp(
                commit=commit,
                dirty=None,
                source=SOURCE_BUILD_SHA_FILE,
                reason="no_repo_root",
                repo_root=str(_fallback_repo_root() or ""),
                resolved_at=resolved_at,
                code_tree=None,
                code_tree_reason=f"not_git:{SOURCE_BUILD_SHA_FILE}",
                uv_lock_sha256=lock.sha256,
                uv_lock_reason=lock.reason,
            )
        return BuildStamp(
            commit=None,
            dirty=None,
            source=SOURCE_UNKNOWN,
            reason="no_repo_root",
            repo_root=None,
            resolved_at=resolved_at,
            code_tree=None,
            code_tree_reason=f"not_git:{SOURCE_UNKNOWN}",
            uv_lock_sha256=lock.sha256,
            uv_lock_reason=lock.reason,
        )

    commit, commit_reason = _git(root, ["rev-parse", "HEAD"])
    if commit is None:
        baked = _baked_sha(root)
        if baked:
            return BuildStamp(
                commit=baked,
                dirty=None,
                source=SOURCE_BUILD_SHA_FILE,
                reason=commit_reason,
                repo_root=str(root),
                resolved_at=resolved_at,
                code_tree=None,
                code_tree_reason=f"not_git:{SOURCE_BUILD_SHA_FILE}",
                uv_lock_sha256=lock.sha256,
                uv_lock_reason=lock.reason,
            )
        return BuildStamp(
            commit=None,
            dirty=None,
            source=SOURCE_UNKNOWN,
            reason=commit_reason,
            repo_root=str(root),
            resolved_at=resolved_at,
            code_tree=None,
            code_tree_reason=f"not_git:{SOURCE_UNKNOWN}",
            uv_lock_sha256=lock.sha256,
            uv_lock_reason=lock.reason,
        )

    # **RS-6.** WHICH CODE, as opposed to which commit, on the same cached
    # resolution: resolved here rather than lazily because the ``ready`` frame
    # and the register row are both written before any client can ask, and a
    # digest resolved later would put two different answers on one boot.
    #
    # ONE object-reading git, not two (RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER).
    # ``status`` and ``ls-tree`` both read HEAD's tree, and on a clone with
    # thousands of packs each object-reading git pays ~2 s just to open them
    # (8,624 packs, 2026-11-23: ``status`` 2.0 s, ``ls-tree`` 2.1-2.5 s,
    # ``ls-files`` 0.2 s). So the code tree is read from the INDEX beside the
    # status probe, and used only when the status proves the index IS HEAD (no
    # path with an index-side change, no intent-to-add entry); otherwise HEAD
    # is read as before. The status probe takes the code tree's bound: it is
    # now the boot's one HEAD read, and the 2 s bound fired on that clone and
    # published ``dirty: None`` on every boot.
    #
    # ``--no-optional-locks`` + ``-uno``: a status probe on the boot path must
    # not take the index lock (it would race a human's git in the same
    # checkout), and untracked files are not "this runtime is running edited
    # code" — tracked modifications are.
    index_box: list[CodeTree | None] = []
    index_thread = threading.Thread(
        target=lambda: index_box.append(code_tree_from_index(root)), name="build-stamp-code-tree", daemon=True
    )
    index_thread.start()
    status, status_reason = _git(
        root,
        ["--no-optional-locks", "status", "--porcelain", "-uno"],
        allow_empty=True,
        timeout=CODE_TREE_TIMEOUT_SECONDS,
        strip=False,
    )
    index_thread.join()
    from_index = index_box[0] if index_box else None
    tree: CodeTree = (
        from_index
        if from_index is not None and status is not None and _index_is_head(status)
        else code_tree_for(root)
    )
    if status is None:
        return BuildStamp(
            commit=commit,
            dirty=None,
            source=SOURCE_GIT,
            reason=f"dirty_unknown:{status_reason}",
            repo_root=str(root),
            resolved_at=resolved_at,
            code_tree=tree.code_tree,
            code_tree_reason=tree.reason,
            uv_lock_sha256=lock.sha256,
            uv_lock_reason=lock.reason,
        )
    return BuildStamp(
        commit=commit,
        dirty=bool(status.strip()),
        source=SOURCE_GIT,
        reason="",
        repo_root=str(root),
        resolved_at=resolved_at,
        code_tree=tree.code_tree,
        code_tree_reason=tree.reason,
        uv_lock_sha256=lock.sha256,
        uv_lock_reason=lock.reason,
    )


def _index_is_head(porcelain: str) -> bool:
    """True when a ``status --porcelain -uno`` proves the index lists exactly HEAD's entries.

    Column X is the index against HEAD: any letter there (staged, renamed, unmerged) means
    they differ. An intent-to-add entry (`` A``) is in the index but not in HEAD.
    """

    for line in porcelain.splitlines():
        if not line:
            continue
        if line[0] != " " or line[1:2] == "A":
            return False
    return True


def _git(
    root: Path,
    args: list[str],
    *,
    allow_empty: bool = False,
    timeout: float = GIT_TIMEOUT_SECONDS,
    strip: bool = True,
) -> tuple[str | None, str]:
    """Run one git command in *root*. Returns ``(stdout, reason)``.

    ``stdout`` is None on every failure; ``reason`` is a typed token, never a
    raw error string (which would put machine-local paths on a boot frame).
    ``allow_empty`` distinguishes "git answered nothing" (a clean ``status``)
    from "git did not answer" — without it a clean checkout is indistinguishable
    from a failed probe, and would be reported as ``dirty: None``. ``strip=False``
    keeps the output's columns (a porcelain status's first line starts with a
    space when only the worktree differs).
    """

    try:
        completed = run_git(
            args,
            cwd=str(root),
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            # stdin pinned to the null device: serve's handlers already learned
            # this the hard way — a child inheriting serve's stdin pipe blocks
            # forever against the Launcher's open pipe (see
            # ``_claim_protocol_pipes`` in harness_parts/serve/commands.py).
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"},
        )
    except FileNotFoundError:
        return None, "git_missing"
    except subprocess.TimeoutExpired:
        return None, "git_timeout"
    except Exception:
        return None, "git_error"
    if completed.returncode != 0:
        return None, "git_failed"
    out = completed.stdout or ""
    if not out.strip() and not allow_empty:
        return None, "git_empty"
    return (out.strip() if strip else out), ""


def _fallback_repo_root() -> Path | None:
    """``<project root>`` derived structurally, for the no-``.git`` image case."""

    try:
        return Path(__file__).resolve().parents[2]
    except Exception:  # pragma: no cover - defensive
        return None


def _baked_sha(root: Path | None) -> str | None:
    """``<repo>/.hermes_build_sha``, the Docker build's recorded commit."""

    if root is None:
        return None
    try:
        path = root / _BUILD_SHA_FILENAME
        if not path.is_file():
            return None
        # read_bytes + decode, never read_text: the repo's standing EOL rule.
        sha = path.read_bytes().decode("utf-8", errors="replace").strip()
    except OSError:
        return None
    return sha or None


def _iso(epoch: float) -> str:
    return (
        datetime.fromtimestamp(epoch, tz=UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )
