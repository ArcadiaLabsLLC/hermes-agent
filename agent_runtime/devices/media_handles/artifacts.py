"""What a scope holds: a local artifact, a paired install's artifact, a refusal, and the scope itself."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .grammar import MAX_FETCH_BYTES

__layer__ = "stores"

__all__ = ["MediaArtifact", "MediaRefusal", "MediaScope", "RemoteMediaArtifact"]


@dataclass(frozen=True, slots=True)
class MediaArtifact:
    """One artifact in scope: what it is called, where it is, and how big.

    ``path`` never crosses a wire. ``reference`` does, and it is the SAME string
    the caller already holds — it is the payload of the ``MEDIA:`` line inside a
    message the client has rendered — so returning it discloses nothing the
    transcript did not already, and it is the only join key a client has between
    the picture it is trying to paint and a handle it can fetch.
    """

    handle: str
    reference: str
    path: Path
    media_type: str
    size_bytes: int
    #: ``image`` (a ``MEDIA:``/``FILE:`` declaration), or a file an agent wrote
    #: (``agent_file_handles``: a diff or a context file), set by the enumerator, never a caller.
    kind: str = "image"
    resource_id: str | None = None
    writable: bool = False

    @property
    def fetchable(self) -> bool:
        return self.size_bytes <= MAX_FETCH_BYTES

    def describe(self) -> dict[str, Any]:
        """The artifact as one row of the index reply."""

        return {
            "handle": self.handle,
            "reference": self.reference,
            "kind": self.kind,
            "media_type": self.media_type,
            "size_bytes": self.size_bytes,
            "fetchable": self.fetchable,
            # STATED on every row rather than only on the remote ones, for
            # ``peer.ping``'s reason: a client must never have to read a fact
            # out of a key's ABSENCE. ``false`` here is what every row said
            # implicitly before Stage P4, said out loud.
            "remote": False,
            **({"resource_id": self.resource_id} if self.resource_id else {}),
        }


@dataclass(frozen=True, slots=True)
class RemoteMediaArtifact:
    """One artifact a PAIRED INSTALL holds, named by a handle it minted.

    The sibling of :class:`MediaArtifact` and deliberately not a mode of it: it
    has no ``path``, because there is no file on this disk, and giving it a
    nullable one would make every reader of the local kind responsible for
    remembering that. See the module docstring's cross-install section.

    ``size_bytes`` is what B reported when it minted. It is a HINT here and
    never a promise — the proxy re-checks the bytes that actually arrive
    against both the cap and the handle — but it is an honest one to publish,
    because it is what lets a client see ``fetchable: false`` for an over-cap
    remote artifact without spending a round trip to learn it.
    """

    handle: str
    reference: str
    peer_install_id: str
    media_type: str
    size_bytes: int

    @property
    def fetchable(self) -> bool:
        return self.size_bytes <= MAX_FETCH_BYTES

    def describe(self) -> dict[str, Any]:
        return {
            "handle": self.handle,
            "reference": self.reference,
            "media_type": self.media_type,
            "size_bytes": self.size_bytes,
            "fetchable": self.fetchable,
            "kind": "image",
            "remote": True,
            # Which install to ask, disclosed because the client already knows
            # it: the dispatch it read the reply from names the same id, and a
            # surface that can say "this picture lives on <machine>" tells an
            # operator something true that a bare spinner does not.
            "peer_install_id": self.peer_install_id,
        }


@dataclass(frozen=True, slots=True)
class MediaRefusal:
    """Why a handle produced no bytes, in the machine-readable form the
    dispatcher renders straight onto ``error.data``."""

    reason: str
    detail: dict[str, Any] | None = None

    def refusal_data(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"reason": self.reason}
        if self.detail:
            payload.update(self.detail)
        return payload


@dataclass(frozen=True, slots=True)
class MediaScope:
    """Everything a caller of this install may name, plus what it cost to say so.

    The counters are not decoration. ``truncated`` is the difference between "no
    handle for that picture" and "the scan stopped before it got there", and a
    client that could not tell those apart would retry forever on one and never
    on the other.
    """

    artifacts: dict[str, MediaArtifact]
    logs_scanned: int
    declarations_seen: int
    truncated: bool
    #: Stage P4. Artifacts a paired install holds, folded from stored
    #: cross-install completions. Defaulted so every existing construction of
    #: this class — tests included — keeps meaning "no remote rows" rather than
    #: having to be rewritten to say so.
    remote: dict[str, RemoteMediaArtifact] = field(default_factory=dict)
    #: How many stored cross-install completions the remote fold read.
    completions_scanned: int = 0
    #: Handles declared only in chats the asking account may not read (the one owner rule, asked by
    #: ``build_media_scope``'s ``chat_admits``): never listed, refused by name rather than unknown.
    withheld: frozenset[str] = frozenset()

    # Resource identity and content revision are independent. Two paths can hold identical bytes.
    resources: dict[str, MediaArtifact] = field(default_factory=dict)

    def get(self, handle: str) -> MediaArtifact | RemoteMediaArtifact | None:
        """The artifact a handle names, LOCAL first.

        The ordering is the cheap answer winning: content addressing means the
        same file on both installs mints one handle, so a row present in both
        halves is the same bytes and the local one costs no peer dial.
        """

        local = self.artifacts.get(handle)
        if local is not None:
            return local
        resource = next((item for item in self.resources.values() if item.handle == handle), None)
        return resource or self.remote.get(handle)

    def rows(self) -> list[MediaArtifact | RemoteMediaArtifact]:
        """Every artifact in scope, local and remote, ordered by reference.

        One ordering over both halves rather than local-then-remote: a client
        joins on the reference and never on position, and a stable total order
        is what keeps two indexes of one unchanged scope byte-identical.
        """

        merged: dict[str, MediaArtifact | RemoteMediaArtifact] = dict(self.remote)
        merged.update(self.artifacts)
        return sorted([*merged.values(), *self.resources.values()], key=lambda item: (item.reference, item.handle))
