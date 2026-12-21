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
  ``agent_runtime/build_identity/build_identity.py`` — because the launcher's build-behind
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
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, UTC
from pathlib import Path
from typing import Any

from . import checkout_probe
from .build_identity import CodeTree, code_tree_rule, uv_lock_digest_for

__layer__ = "stores"

__all__ = [
    "SOURCE_BUILD_SHA_FILE",
    "SOURCE_GIT",
    "SOURCE_UNKNOWN",
    "BuildStamp",
    "baked_build_stamp",
    "build_stamp",
    "prefetch_build_stamp",
    "reset_build_stamp_cache",
]

#: The commit came from a live ``git`` in the checkout this module lives in.
SOURCE_GIT = "git"
#: The commit came from ``<repo>/.hermes_build_sha`` — the Docker image path,
#: where ``.dockerignore`` excludes ``.git`` entirely (see
#: ``hermes_cli/build_info.py``). Dirty state is unknowable there and stays None.
SOURCE_BUILD_SHA_FILE = "build_sha_file"
#: Nothing could be measured. ``reason`` says what was tried.
SOURCE_UNKNOWN = "unknown"

#: ``reason`` when config ``updates.checkout_bound`` is off: git was deliberately not consulted.
REASON_CHECKOUT_BOUND_OFF = "checkout_bound_off"

# Captured at import — as close to process start as this module can observe.
# The pair is the point: the epoch value is what a human reads, the monotonic
# value is what uptime is computed FROM, so uptime survives clock steps.
_BOOT_EPOCH = time.time()
_BOOT_MONOTONIC = time.monotonic()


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
    #: ``agent_runtime/build_identity/build_identity.py``. None when nothing was measured,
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


@dataclass(slots=True)
class _StampMemo:
    """The process's one stamp and the one prefetch thread that may be resolving it."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    stamp: BuildStamp | None = None
    prefetch: threading.Thread | None = None


_MEMO = _StampMemo()


def build_stamp(*, refresh: bool = False) -> BuildStamp:
    """This process's build stamp, resolved once and cached.

    ``refresh=True`` re-measures — for tests, and for a future explicit
    operator verb. Nothing on the request path should pass it: the stamp
    answers "what code did this interpreter load", which cannot change while
    the process lives.
    """

    with _MEMO.lock:
        if _MEMO.stamp is None or refresh:
            _MEMO.stamp = _measure_build_stamp()
        return _MEMO.stamp


def prefetch_build_stamp() -> threading.Thread | None:
    """Start resolving :func:`build_stamp` on a daemon thread; return the thread (None when cached).

    RT-HARNESS-SERVE-COLD-BOOT: the serve's ``ready`` frame needs the stamp, and resolving it is up to
    three git processes that the boot used to wait for serially — 0.8-1.5 s on a loaded Windows box.
    Started at the serve verb's entry, the git work runs beside the serve's own imports. The boot's
    reader waits on the memo's lock for this thread's answer (or resolves it itself if the thread
    failed) and never sees a second resolution. A second call while one is in flight starts nothing.
    Never raises.
    """

    if _MEMO.stamp is not None or _MEMO.prefetch is not None:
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
    _MEMO.prefetch = thread
    return thread


def _prefetch_quietly() -> None:
    try:
        build_stamp()
    except Exception:  # pragma: no cover - the boot's own call resolves (and reports) it again
        pass


def reset_build_stamp_cache() -> None:
    """Drop the memo. Tests only — a live process's stamp does not change."""

    with _MEMO.lock:
        _MEMO.stamp = None
        _MEMO.prefetch = None


def baked_build_stamp() -> BuildStamp:
    """The stamp of a wheel-installed Hermes: the baked sha, or unmeasured — no git, ever.

    The one reading a distribution that is not a checkout gets: config
    ``updates.checkout_bound: false`` routes :func:`build_stamp` here, and an
    embedded runtime (no subprocess, no config read before boot) calls it
    directly. Never raises.
    """

    root = checkout_probe.fallback_repo_root()
    commit = checkout_probe.baked_sha(root)
    return _unmeasured_tree(
        commit, REASON_CHECKOUT_BOUND_OFF, str(root or "") if commit else None, uv_lock_digest_for(root), _now()
    )


def _measure_build_stamp() -> BuildStamp:
    resolved_at = _now()
    if not checkout_probe.checkout_bound_enabled():
        return baked_build_stamp()
    try:
        root = checkout_probe.repo_root_for()
    except Exception:  # pragma: no cover - defensive; must never raise
        root = None
    # The triple's lock term: a file read, so every arm carries it.
    lock = uv_lock_digest_for(root if root is not None else checkout_probe.fallback_repo_root())
    if root is None:
        # No checkout above this module: a Docker image is the expected case, so try the baked sha.
        fallback = checkout_probe.fallback_repo_root()
        commit = checkout_probe.baked_sha(fallback)
        return _unmeasured_tree(commit, "no_repo_root", str(fallback or "") if commit else None, lock, resolved_at)

    # **RS-6.** WHICH CODE, as opposed to which commit, on the same cached resolution: the ``ready``
    # frame and the register row are both written before any client can ask, so the digest is read
    # now rather than lazily (two answers on one boot otherwise).
    reading = checkout_probe.read_checkout(root)
    if reading.commit is None:
        return _unmeasured_tree(checkout_probe.baked_sha(root), reading.commit_reason, str(root), lock, resolved_at)
    tree: CodeTree = reading.tree  # type: ignore[assignment]  # set whenever HEAD resolved
    return BuildStamp(
        commit=reading.commit,
        dirty=None if reading.status is None else bool(reading.status.strip()),
        source=SOURCE_GIT,
        reason="" if reading.status is not None else f"dirty_unknown:{reading.status_reason}",
        repo_root=str(root),
        resolved_at=resolved_at,
        code_tree=tree.code_tree,
        code_tree_reason=tree.reason,
        uv_lock_sha256=lock.sha256,
        uv_lock_reason=lock.reason,
    )


def _unmeasured_tree(commit: str | None, reason: str, repo_root: str | None, lock: Any, resolved_at: str) -> BuildStamp:
    """A stamp with no git tree behind it: the baked sha when there is one, else unmeasured.

    ``repo_root`` is None when nothing was found; a baked sha is a commit with no tree, so no digest
    is invented for it.
    """

    source = SOURCE_BUILD_SHA_FILE if commit else SOURCE_UNKNOWN
    return BuildStamp(
        commit=commit,
        dirty=None,
        source=source,
        reason=reason,
        repo_root=repo_root,
        resolved_at=resolved_at,
        code_tree=None,
        code_tree_reason=f"not_git:{source}",
        uv_lock_sha256=lock.sha256,
        uv_lock_reason=lock.reason,
    )


def _now() -> str:
    return _iso(time.time())


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
