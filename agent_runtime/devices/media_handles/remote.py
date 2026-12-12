"""The remote half of a scope: stored cross-install completions to artifacts a paired install holds."""

from __future__ import annotations

from typing import Any, Iterable

from .artifacts import RemoteMediaArtifact
from .grammar import ABSOLUTE_PATH_RE, HANDLE_RE, MEDIA_TYPES, extension

__layer__ = "stores"

__all__ = ["MAX_REMOTE_ARTIFACTS", "MAX_REMOTE_COMPLETIONS", "remote_artifacts_from_completions", "remote_media_completions"]

#: Bounds on the REMOTE half of one scope derivation: how many stored
#: cross-install completions are read, and how many rows they may contribute.
#: The local bounds' argument, applied to the second source — this derivation
#: also runs inline on the reader loop, and a sender that dispatched a thousand
#: times must not turn one ``runtime.media.index`` into a thousand-row reply.
MAX_REMOTE_COMPLETIONS = 128
MAX_REMOTE_ARTIFACTS = 256


def remote_artifacts_from_completions(
    completions: Iterable[Any], *, max_artifacts: int = MAX_REMOTE_ARTIFACTS
) -> tuple[dict[str, RemoteMediaArtifact], bool]:
    """Stored cross-install completions → the remote half of a scope.

    ``completions`` is an iterable of ``{peer_install_id, media: [...]}`` rows —
    :func:`agent_runtime.running_work.dispatch.dispatch_store.remote_media_completions`'s shape, taken
    as an argument so this stays a pure function of its input and the store stays
    injectable in a test.

    **Every row is re-validated here, and that is not belt-and-braces.** The
    ``media`` list was written by ANOTHER INSTALL. Trusting its ``media_type``
    would let a paired install put ``text/plain`` — or an extension outside
    :data:`IMAGE_EXTENSIONS` — into this install's namespace and then serve
    whatever it liked under it, which is exactly the exfiltration the allowlist
    exists to make unrepresentable. So the handle must match :data:`HANDLE_RE`,
    the reference must be an absolute path with an allowlisted image extension,
    and the media type is RE-DERIVED from that extension rather than read off
    the row. A row that fails any of those is dropped silently: it is not an
    error on this install, and a peer that sends junk gets no handle rather than
    an argument.

    Returns ``(rows, truncated)``. First writer wins on a duplicate handle,
    which is the newest completion (the store hands them back newest-first) —
    same bytes either way, so the choice only decides which peer gets dialled.
    """

    rows: dict[str, RemoteMediaArtifact] = {}
    truncated = False
    for completion in completions or ():
        if not isinstance(completion, dict):
            continue
        peer_install_id = str(completion.get("peer_install_id") or "").strip()
        if not peer_install_id:
            # A media map with nobody to ask is not a fetchable artifact; it is
            # a row that would refuse on every fetch while claiming to be in
            # scope, which is worse than absent.
            continue
        entries = completion.get("media")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if len(rows) >= max_artifacts:
                truncated = True
                continue
            artifact = _remote_artifact_for(entry, peer_install_id)
            if artifact is None or artifact.handle in rows:
                continue
            rows[artifact.handle] = artifact
    return rows, truncated


def remote_media_completions() -> list[dict[str, Any]]:
    """Stored cross-install completions carrying a media map, newest first.

    Function-local import and total by construction, for
    :func:`build_media_scope`'s reason: a scope derivation that raised would
    turn a store hiccup into a refused fetch of a LOCAL picture, and the honest
    failure direction here is "no remote pictures", never "no pictures".
    """

    try:
        from agent_runtime.running_work import remote_media_completions

        return remote_media_completions(limit=MAX_REMOTE_COMPLETIONS)
    except Exception:  # pragma: no cover - defensive
        return []


def _remote_artifact_for(
    entry: dict[str, Any], peer_install_id: str
) -> RemoteMediaArtifact | None:
    """One row of a peer's media map → a remote artifact, or ``None``.

    See :func:`remote_artifacts_from_completions` for why every field is
    re-derived rather than trusted.
    """

    handle = entry.get("handle")
    if not isinstance(handle, str) or not HANDLE_RE.match(handle.strip()):
        return None
    reference = entry.get("reference")
    if not isinstance(reference, str) or not reference.strip():
        return None
    reference = reference.strip()
    if not ABSOLUTE_PATH_RE.match(reference):
        return None
    media_type = MEDIA_TYPES.get(extension(reference))
    if media_type is None:
        return None
    size = entry.get("size_bytes")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        return None
    return RemoteMediaArtifact(
        handle=handle.strip(),
        reference=reference,
        peer_install_id=peer_install_id,
        media_type=media_type,
        size_bytes=size,
    )
