"""Minting: one declared path on this disk to an artifact, and the handles one reply mints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.install_roots import path_here

from .artifacts import MediaArtifact
from .declarations import media_declarations
from .digests import MEMO
from .grammar import MEDIA_TYPES, OPERATOR_FILE_TYPES, extension

__layer__ = "stores"

__all__ = ["MAX_REPLY_ARTIFACTS", "artifact_for", "mint_reply_media"]

#: How many artifacts ONE reply may mint handles for (Stage P4). Small on
#: purpose and not a guess: the mint hashes every file it accepts, it runs on
#: install B inside the turn the operator is waiting on, and the whole measured
#: corpus of ``MEDIA:``-carrying replies on this machine declares one image.
#: A reply that declares more than this keeps its extra references — they are
#: TEXT, and the launcher renders them exactly as it does an unfetchable one —
#: it simply mints no handles for them, which is the same "no handle for that
#: picture" state a local scope already has a word for.
MAX_REPLY_ARTIFACTS = 16


def mint_reply_media(
    text: Any, *, max_artifacts: int = MAX_REPLY_ARTIFACTS
) -> list[dict[str, Any]]:
    """Handles for the images ONE reply declares, minted on the install that
    holds them.

    Stage P4 / ruling R-P3, and the mint has to be here — on install B, inside
    the turn — because a handle is a digest of BYTES and only the machine with
    the file can compute one. Install A receives this list on the dispatch
    completion and folds it into its own scope
    (:func:`remote_artifacts_from_completions`); it could not have derived a
    single row of it from the reply text, which names paths on a disk it cannot
    read.

    Returns ``[{reference, handle, media_type, size_bytes}, …]``, deduplicated
    by reference, in declaration order, bounded by ``max_artifacts``.
    ``fetchable`` is deliberately NOT carried: it is a function of
    :data:`MAX_FETCH_BYTES` and the size, and the install that will actually
    serve the bytes must apply its OWN cap rather than inherit a verdict from
    the one that minted.

    Never raises. A reply is a turn's whole output and a hashing failure must
    not cost the operator that turn, so a file that cannot be read contributes
    no row — the same "declared and not on this disk" state
    :func:`build_media_scope` already has an answer for.
    """

    minted: list[dict[str, Any]] = []
    try:
        references = media_declarations(text)
    except Exception:  # pragma: no cover - defensive; the parser is pure
        return []
    for reference in references:
        if len(minted) >= max_artifacts:
            break
        try:
            artifact = artifact_for(reference)
        except Exception:  # pragma: no cover - artifact_for swallows its own
            continue
        if artifact is None:
            continue
        minted.append(
            {
                "reference": artifact.reference,
                "handle": artifact.handle,
                "media_type": artifact.media_type,
                "size_bytes": artifact.size_bytes,
            }
        )
    return minted


def artifact_for(reference: str, *, kind: str = "image", media_type: str | None = None) -> MediaArtifact | None:
    """One declared path → an artifact, or ``None`` when this disk cannot back it.

    ``resolve()`` is called for the STAT and for the memo key only. It is not a
    containment check and there is nothing here to contain: the reference did not
    come from the caller, it came from a transcript this install wrote, and the
    caller never sees a path it can bend.
    """

    try:
        # MUTATION: ``Path(reference)`` and test_what_hermes_stored_by_path has no picture any more.
        path = Path(path_here(reference))
        if not path.is_file():
            return None
        resolved = path.resolve()
        stat = resolved.stat()
    except (OSError, ValueError):
        return None
    media_type = (media_type or MEDIA_TYPES.get(extension(reference))
                  or OPERATOR_FILE_TYPES.get(extension(reference)))
    if media_type is None:  # pragma: no cover - the parser already gated this
        return None
    handle = MEMO.digest_for(resolved, stat.st_size, stat.st_mtime_ns)
    if handle is None:
        return None
    return MediaArtifact(
        handle=handle,
        reference=reference,
        path=resolved,
        media_type=media_type,
        size_bytes=stat.st_size,
        kind=kind,
    )
