from __future__ import annotations

from pathlib import Path
from typing import overload

from .namespace import assert_namespace_isolation
from agent_runtime.install_roots.runtime_resolution import assert_probe_isolation, resolve_runtime

__layer__ = "models"


def store_root() -> Path:
    resolution = resolve_runtime()
    # Probe-isolation gate: a no-op unless HERMES_REQUIRE_ISOLATED_ROOT is set, in which
    # case a run that would resolve the live/default root fails fast before any store I/O.
    assert_probe_isolation(resolution)
    # Namespace gate (RT-NAMESPACE-ROOT): a no-op unless HERMES_NAMESPACE names a namespace, in which
    # case a store/home outside that namespace (the base root, another namespace) fails fast.
    assert_namespace_isolation(resolution)
    return resolution.store_root


# S54 removed ``stagec_artifacts_dir``. S43 KEPT it (its ``_task_dir`` leaf went
# then); by S54 the directory helper itself had no production reader. See the
# inverted S43/S23 pins.


def snapshot_path() -> Path:
    return store_root() / "snapshot.json"


# S44 removed the eight role_envelope* / role_checklist* path helpers that lived
# here. They addressed the two store directories archived aside as writer-less on
# 2026-07-30; their last readers were the deleted stores and the two checkpoint
# EntityClass rows retired in the same commit. Same rule as S23's writer-less
# path sweep.


# S57 removed ``repo_bundle_path`` with ``RepoBundleStore.get``. Round 2 then
# removed the caller-less historical promotion-record reader and the two
# directory helpers that survived solely to address its retired tree.


# DC-RUNTIME-INSTANCES-DIR-RESIDUE removed ``runtime_instances_dir`` / ``runtime_instance_path``:
# the directory has had no writer since S53 and no reader since its store module went.


@overload
def safe_path_token(value: object) -> str: ...
@overload
def safe_path_token(value: object, *, fallback: str) -> str: ...
@overload
def safe_path_token(value: object, *, fallback: None) -> str | None: ...
def safe_path_token(value: object, *, fallback: str | None = "item") -> str | None:
    """Sanitize an id/token into ONE filesystem-safe path segment.

    The single authority for spelling an id as a file or folder name: a
    directory written by one feature and read by another agrees on the
    spelling. Idempotent for already-safe tokens. ``fallback`` names what an
    id that sanitizes away entirely becomes (``None`` lets the caller tell
    "no id" apart).
    """

    text = "".join(ch if ch.isalnum() or ch in "_.-" else "_" for ch in str(value or "").strip())
    return text.strip("._")[:120] or fallback


# Windows reserved device basenames. A path component whose STEM (the text
# before the first ``.``, case-insensitive, trailing dots/spaces stripped)
# resolves to one of these names is illegal as a directory/file on Windows —
# ``con``, ``con.md``, ``NUL`` etc. all address the device, not a path — so a
# realm publishing a package named after one would crash the inbox mirror on
# Windows. Rejected here in :func:`_validate_slug` (so it can never be promoted),
# on every platform for deterministic behaviour.
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)


def is_windows_reserved_component(component: str) -> bool:
    """True when a single path component maps to a Windows reserved device name.

    Windows resolves ``con``, ``con.txt``, ``CON``, ``nul``, ``com1`` … to the
    device regardless of extension or case, and strips trailing dots/spaces, so
    the check is on the lower-cased stem (text before the first ``.``, trimmed).
    """

    stem = str(component or "").split(".", 1)[0].strip().rstrip(".").lower()
    return stem in _WINDOWS_RESERVED_NAMES


def unlink_quietly(path: Path) -> None:
    """Best-effort delete. A file that is already gone is the goal state.

    ONE authority: chat_live_log and mission_chat_steer each carried a
    byte-identical private copy.
    """

    try:
        path.unlink()
    except OSError:
        pass


def safe_mtime(path: Path) -> float:
    """Modification time, or ``0.0`` for anything that cannot be stat'd.

    ONE authority: ``repo_context`` carried this as ``_safe_mtime`` and gateway
    Stage 8's media derivation needed the same "newest first, and a path that
    vanished mid-sort must not raise" ordering key. ``0.0`` sorts oldest, which
    is the honest answer for a file that is not there: whatever it was, it is
    not the newest.
    """

    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def path_exists_safe(path: Path) -> bool:
    """``path.exists()``, but an ``OSError`` while probing reads as "absent".

    ONE owner (god-file program §5, the 09-21 ``_exists`` row): the mirror's
    claim / publish / rotate probes must never raise out of a best-effort lane.
    Lane 2B-B created it and folded ``chat_live_log``'s copy.
    """

    try:
        return path.exists()
    except OSError:  # pragma: no cover - defensive
        return False


#: Lives beside the other per-root runtime state, under ``<store_root>``.
#:
#: MUST NOT be added to any freshness fingerprint (serve's
#: ``_FINGERPRINT_ROOT_FILES``/``_FINGERPRINT_STORE_DIRS``, or
#: ``stream._scope_fingerprint``): the file APPEARS at first boot, which inside
#: a fingerprint would cold the read-model cache exactly when a fresh runtime
#: is warming up. Same rationale as ``dispatch_delivery.DRAIN_STATE_FILENAME``
#: and the per-session turn store's documented exclusion.
SERVE_AUTH_TOKEN_FILENAME = "serve_auth_token"


#: The serve's per-root daemon files, named here so the core cache's exclusion list can
#: name them without importing the daemon shell (``instance_row`` / ``serve_socket``),
#: which the phone wheel does not ship.
SERVE_INSTANCES_DIRNAME = "serve_instances"
SOCKET_LOCK_FILENAME = "serve_socket.lock"
OWNER_STATE_ABSENT = "absent"
OWNER_STATE_UNREADABLE = "sidecar_unreadable"
OWNER_STATE_MALFORMED = "sidecar_malformed"
SOCKET_OWNER_FILENAME = "serve_socket.owner.json"


