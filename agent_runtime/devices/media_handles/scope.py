"""The scope: derive what a chat-reading caller may fetch, resolve a handle against it, read the bytes."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Sequence

from agent_runtime.install_roots import paths

from .artifacts import MediaArtifact, MediaRefusal, MediaScope, RemoteMediaArtifact
from .grammar import (
    HANDLE_RE,
    MAX_FETCH_BYTES,
    REASON_ARTIFACT_TOO_LARGE,
    REASON_ARTIFACT_UNREADABLE,
    REASON_HANDLE_INVALID,
    REASON_UNKNOWN_HANDLE,
    handle_for_bytes,
)
from .log_scan import declarations_in_log
from .mint import artifact_for
from .remote import MAX_REMOTE_ARTIFACTS, remote_artifacts_from_completions, remote_media_completions

__layer__ = "stores"

__all__ = [
    "MAX_SCOPE_ARTIFACTS",
    "MAX_SCOPE_LOGS",
    "SCOPE_LOG_TAIL_BYTES",
    "build_media_scope",
    "read_artifact_bytes",
    "read_peer_media",
    "resolve_handle",
    "resolve_media_handle",
]

#: Bounds on ONE scope derivation. The live corpus on this machine is 46 logs
#: totalling 138,622 bytes, so none of these bite today; they exist because a
#: mirror rotates at 10 MB (``chat_live_log.LIVE_LOG_ROTATE_BYTES``) and an
#: unbounded scan on an RPC that answers inline on the reader loop is a way to
#: stall every other client on the serve.
MAX_SCOPE_ARTIFACTS = 512
MAX_SCOPE_LOGS = 256
SCOPE_LOG_TAIL_BYTES = 2 * 1024 * 1024


def build_media_scope(
    *,
    root: Path | None = None,
    max_artifacts: int = MAX_SCOPE_ARTIFACTS,
    max_logs: int = MAX_SCOPE_LOGS,
    tail_bytes: int = SCOPE_LOG_TAIL_BYTES,
    remote_completions: Iterable[Any] | None = None,
    max_remote_artifacts: int = MAX_REMOTE_ARTIFACTS,
    agent_files: bool = False,
    context_frames: Sequence[Any] = (),
) -> MediaScope:
    """Derive, right now, the set of artifacts a chat-reading caller may fetch.

    ``root`` defaults to the live-log directory this process already captured
    (``chat_live_log.capture_chat_live_log_root``) — the SAME resolution the
    mirror writes through, deliberately, because a second ladder is how the
    ``HERMES_HOME`` bleed that module's docstring warns about gets rebuilt one
    door over.

    Never raises. A mirror that cannot be read yields an EMPTY scope, and an
    empty scope refuses every handle — the failure direction that turns a broken
    projection into "no pictures" rather than into "any bytes you like".

    Ordering is newest-log-first so that a truncating scan keeps what a client is
    most likely rendering. Within a log the order is the file's own.

    ``remote_completions`` (Stage P4) is the SECOND source: stored cross-install
    dispatch completions carrying the ``reference → handle`` maps paired
    installs minted. ``None`` reads the store; an explicit (possibly empty)
    iterable is the injection seam a test uses. It never raises either — a
    store that will not open contributes no remote rows, which degrades this
    install to exactly the scope it had before Stage P4.

    ``agent_files`` (RT-FU-A-DEVICE-DRIVING-THIS-ENGINE-OPENS-THE-DIFFS-AND-CONTEXT-FILES-ITS-AGENT-WROTE)
    folds in the diffs and context files ``agent_file_handles`` enumerates, under their own kind
    and the same cap. Opt-in: only ``runtime.media.*`` asks for it, so the peer keyhole's scope
    (``peer.media.get``) stays the declared images it always was. ``context_frames`` are the
    prompt-context frames the caller read, passed through to ``agent_written_files``.
    """

    remote_source = (
        remote_media_completions() if remote_completions is None else remote_completions
    )
    remote_rows, remote_truncated = remote_artifacts_from_completions(
        remote_source, max_artifacts=max_remote_artifacts
    )
    completions_scanned = len(list(remote_source)) if isinstance(remote_source, list) else 0

    directory = root if root is not None else _live_log_root()
    try:
        logs = [] if directory is None else [p for p in directory.glob("*.jsonl") if p.is_file()]
    except OSError:
        logs = []
    logs.sort(key=paths.safe_mtime, reverse=True)
    truncated = remote_truncated or len(logs) > max_logs
    logs = logs[:max_logs]

    artifacts: dict[str, MediaArtifact] = {}
    by_reference: dict[str, str] = {}
    declarations = 0
    scanned = 0
    for log in logs:
        scanned += 1
        for reference in declarations_in_log(log, tail_bytes=tail_bytes):
            declarations += 1
            if reference in by_reference:
                continue
            if len(artifacts) >= max_artifacts:
                truncated = True
                continue
            artifact = artifact_for(reference)
            if artifact is None:
                # Declared and not on this disk — the drafts directory this
                # machine's charsheet lane sweeps is full of these. Not an
                # error and not a handle.
                by_reference[reference] = ""
                continue
            by_reference[reference] = artifact.handle
            artifacts[artifact.handle] = artifact
    if agent_files:
        truncated = _fold_agent_files(artifacts, max_artifacts, context_frames) or truncated
    return MediaScope(
        artifacts, scanned, declarations, truncated, remote_rows, completions_scanned
    )


def resolve_handle(
    handle: Any, scope: MediaScope
) -> MediaArtifact | RemoteMediaArtifact | MediaRefusal:
    """Turn a caller's argument into an artifact, or into a typed refusal.

    THE boundary. The grammar check runs first and on the RAW argument, so a
    caller that sent ``../../../etc/passwd``, ``C:\\Windows\\win.ini`` or the
    reference string off a message it is looking at is refused
    :data:`REASON_HANDLE_INVALID` with no ``stat``, no ``open`` and no
    ``Path()`` constructed anywhere in this process. That ordering is the reason
    there is no traversal surface to argue about.

    A well-formed handle resolves against BOTH halves of the scope (Stage P4),
    local first, and the cap is applied to a remote row from the size its
    minting install reported — so an over-cap artifact on another machine is
    refused here, before any dial, with the same
    :data:`REASON_ARTIFACT_TOO_LARGE` a local one gets.
    """

    if not isinstance(handle, str):
        return MediaRefusal(REASON_HANDLE_INVALID, {"handle_type": type(handle).__name__})
    token = handle.strip()
    if not HANDLE_RE.match(token):
        return MediaRefusal(REASON_HANDLE_INVALID)
    artifact = scope.get(token)
    if artifact is None:
        return MediaRefusal(REASON_UNKNOWN_HANDLE)
    if not artifact.fetchable:
        return MediaRefusal(
            REASON_ARTIFACT_TOO_LARGE,
            {"cap_bytes": MAX_FETCH_BYTES, "size_bytes": artifact.size_bytes},
        )
    return artifact


def read_artifact_bytes(artifact: MediaArtifact) -> bytes | MediaRefusal:
    """The bytes, re-checked against the cap and against the handle itself.

    Both re-checks look redundant against :func:`resolve_handle` and neither is.
    The size on the scope is from a ``stat`` taken during the derivation, so a
    file that GREW since is caught here rather than read whole into this
    process's memory. And the digest is verified because a handle is a promise
    about BYTES: if the file changed, serving it under the old handle would poison
    every content-addressed cache downstream, forever, with no invalidation
    protocol able to reach it. A mismatch is :data:`REASON_UNKNOWN_HANDLE` — the
    handle names bytes this install no longer has, which is exactly what that
    reason says.
    """

    try:
        size = artifact.path.stat().st_size
    except OSError:
        return MediaRefusal(REASON_ARTIFACT_UNREADABLE)
    if size > MAX_FETCH_BYTES:
        return MediaRefusal(
            REASON_ARTIFACT_TOO_LARGE,
            {"cap_bytes": MAX_FETCH_BYTES, "size_bytes": size},
        )
    try:
        data = artifact.path.read_bytes()
    except OSError:
        return MediaRefusal(REASON_ARTIFACT_UNREADABLE)
    if handle_for_bytes(data) != artifact.handle:
        return MediaRefusal(REASON_UNKNOWN_HANDLE)
    return data


def resolve_media_handle(
    raw: Any, *, for_peer: bool = False, context_frames: Sequence[Any] = ()
) -> MediaArtifact | RemoteMediaArtifact | MediaRefusal:
    """A caller's handle argument to an artifact of this install's scope, or a refusal.

    The grammar runs on the RAW argument before any scope is derived, so a
    malformed handle costs no scan: no caller can use a fetch to make this
    install hash its disk. A device's scope is the local rows, the agent files
    and the paired installs' rows (a remote row is fetched through
    ``media_proxy``). A paired install's scope is the local rows only
    (``remote_completions=()``): a handle this install holds as a remote row is
    ``unknown_handle`` to a peer, never a second proxy hop, so two paired
    installs cannot bounce a fetch between them.
    """

    if not isinstance(raw, str) or not HANDLE_RE.match(raw.strip()):
        return MediaRefusal(REASON_HANDLE_INVALID)
    scope = build_media_scope(remote_completions=()) if for_peer else build_media_scope(agent_files=True, context_frames=context_frames)
    return resolve_handle(raw, scope)


def read_peer_media(raw: Any) -> tuple[MediaArtifact, bytes] | MediaRefusal:
    """The artifact and verified bytes a paired install named by handle, from the local rows only."""

    resolved = resolve_media_handle(raw, for_peer=True)
    if isinstance(resolved, MediaRefusal):
        return resolved
    data = read_artifact_bytes(resolved)
    return data if isinstance(data, MediaRefusal) else (resolved, data)


def _live_log_root() -> Path | None:
    try:
        from agent_runtime.chat_live_log.files import capture_chat_live_log_root

        return capture_chat_live_log_root()
    except Exception:  # pragma: no cover - defensive; a scope must never raise
        return None


def _fold_agent_files(artifacts: dict[str, MediaArtifact], max_artifacts: int, context_frames: Sequence[Any]) -> bool:
    """Add each enumerated agent-written file under its kind; ``True`` when the cap cut the list."""

    from agent_runtime.agents import agent_written_files

    room = max(0, max_artifacts - len(artifacts))
    rows = agent_written_files(limit=room + 1, context_frames=context_frames)
    for kind, reference, media_type in rows[:room]:
        artifact = artifact_for(reference, kind=kind, media_type=media_type)
        if artifact is not None:
            artifacts.setdefault(artifact.handle, artifact)
    return len(rows) > room
