"""USER PREFABS -- a profile's shelf of saved group fragments and the copies shared to a realm, stored verbatim.

Owner ruling 2026-09-30 (``EterniaLauncher/docs/spatial/planned/
SPATIAL_QUEUE_RULINGS_2026-09-30.md``): a user prefab store beside saved maps,
per profile. The launcher's ``UserPrefabStore`` port
(``EterniaLauncher/lib/core/spatial/editor/prefabs/user_prefab.dart``) has a
SharedPreferences implementation; this is the store its hermes implementation
binds, through ``runtime.prefab.*`` (``agent_runtime/rpc_methods/prefab.py``).

**What a prefab IS here.** The launcher's own wire, one document per prefab:
``{v, id, label, savedAt, document}`` where ``document`` is the v9 FRAGMENT
scene document. hermes reads four facts -- UTF-8 JSON, an object, a non-empty
string ``label``, an object ``document`` -- and stores the bytes it was handed.
Keyed by ``(profile, prefab_id)``: the profile is the launcher's profile key and
the id is the launcher-minted one; neither is re-derived from the bytes.

**Private until shared** (owner ruling 2026-12-25, in place of 2026-10-10's): a profile's shelf stays on this
computer. :meth:`PrefabStore.share` puts a copy on a realm's shelf (``shared_prefabs/<realm>/``) under the same id,
which is what links the two: a saved prefab is never edited, only shared again or taken back. That shelf is
:data:`SHARED_PREFAB_FAMILY`, a whole-document realm-sync family published at ``store/shared_prefabs/<realm>/``, and
it is the realm's: one the realm drops leaves every member, one taken off here leaves the realm with the next publish.
A placed prefab is plain pieces in the level and needs neither.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import ERR_INVALID_PARAMS, Refusal
from agent_runtime.office.locations import prefab_baseline_path, prefab_conflicts_root, prefab_conflict_path
from agent_runtime.office.locations import prefab_shelves_root, prefab_path, shared_prefab_path, shared_prefabs_root
from agent_runtime.realm_kit import (
    DocumentError,
    DocumentStore,
    DocumentShaMismatch,
    DocumentFamily,
    DocumentPublishScan,
    DocumentPullSummary,
    apply_document_pull,
    document_publish_scan,
    stored_sha256,
    update_document_baseline_after_publish,
    validate_document,
)
from agent_runtime.realm_kit import SyncFamily

__layer__ = "stores"

#: The map catalogue's bound: a fragment is a slice of one scene document.
MAX_PREFAB_DOCUMENT_BYTES = 1024 * 1024

REFUSAL_UNREADABLE_DOCUMENT = "unreadable_document"
REFUSAL_NOT_AN_OBJECT = "not_an_object"
#: No non-empty string ``label`` -- the shelf's caption and the label rule's subject.
REFUSAL_LABEL_INVALID = "label_invalid"
#: No object ``document`` -- nothing a drop could lay.
REFUSAL_FRAGMENT_MISSING = "fragment_missing"
REFUSAL_TOO_LARGE = "document_too_large"
#: Another prefab on this profile's shelf already holds the label (case-folded,
#: stripped) -- the launcher's own rule. Asked by the authoring verb, never by
#: :func:`validate_prefab_document`: the bytes alone cannot answer it.
REFUSAL_LABEL_TAKEN = "label_taken"
#: The LOCAL stored prefab exists and will not read (the pull refuses rather
#: than adopting over a file nobody has seen).
REFUSAL_UNREADABLE_LOCAL = "unreadable_local_prefab"
#: A published prefab file that will not read on arrival.
REFUSAL_UNREADABLE_REMOTE = "unreadable_remote_prefab"
#: A published prefab filed under another realm than the one it came from.
REFUSAL_OUTSIDE_REALM = "prefab_outside_realm"

_MESSAGES = {
    REFUSAL_UNREADABLE_DOCUMENT: "prefab document is not readable UTF-8 JSON",
    REFUSAL_NOT_AN_OBJECT: "prefab document is not a JSON object",
    REFUSAL_LABEL_INVALID: "prefab document carries no non-empty label",
    REFUSAL_FRAGMENT_MISSING: "prefab document carries no fragment document object",
    REFUSAL_TOO_LARGE: "prefab document is larger than the store accepts",
    REFUSAL_UNREADABLE_LOCAL: "stored prefab is not a readable document",
    REFUSAL_UNREADABLE_REMOTE: "published prefab is not a readable document",
    REFUSAL_OUTSIDE_REALM: "published prefab belongs to another realm",
}


class PrefabDocumentError(DocumentError):
    """A prefab document this runtime refuses to store; ``code`` is the typed reason."""

    messages = _MESSAGES


class PrefabPullSummary(DocumentPullSummary):
    """The prefab pull's accounting, carried on a pull ack as
    ``result["prefab_sync"]``; tokens are ``<realm>/<prefab>``."""

    __slots__ = ()


def _require_label_and_fragment(parsed: dict[str, Any]) -> None:
    """The prefab's facts past "a JSON object": a non-empty ``label`` and an
    object ``document`` (hermes does not read the launcher's ``v``)."""

    label = parsed.get("label")
    if not isinstance(label, str) or not label.strip():
        raise PrefabDocumentError(REFUSAL_LABEL_INVALID)
    if not isinstance(parsed.get("document"), dict):
        raise PrefabDocumentError(REFUSAL_FRAGMENT_MISSING)


def _split_token(token: str) -> tuple[str, str]:
    profile, _, prefab_id = token.partition("/")
    return profile, prefab_id


#: The prefabs shared to a realm: one document per ``(realm, prefab)``, token ``<realm>/<prefab>``.
SHARED_PREFAB_FAMILY = DocumentFamily(
    noun="prefab",
    published_prefix="store/shared_prefabs/",
    max_bytes=MAX_PREFAB_DOCUMENT_BYTES,
    error=PrefabDocumentError,
    messages=_MESSAGES,
    refusal_unreadable_local=REFUSAL_UNREADABLE_LOCAL,
    refusal_unreadable_remote=REFUSAL_UNREADABLE_REMOTE,
    token_field="prefab_token",
    document_path=lambda token: shared_prefab_path(*_split_token(token)),
    store_root=lambda: shared_prefabs_root(),
    baseline_path=lambda realm_id: prefab_baseline_path(realm_id),
    conflict_path=lambda realm_id, token: prefab_conflict_path(realm_id, *_split_token(token)),
    conflict_dir=lambda realm_id: prefab_conflicts_root(realm_id),
    summary_type=PrefabPullSummary,
    sync_kind=SyncFamily.PREFAB,
    unreadable_reason="prefab_unreadable",
    extra_check=_require_label_and_fragment,
    require_version=False,
    glob="*/*.json",
    follows_realm=True,
)

#: A profile's own shelf, token ``<profile>/<prefab>``: the same documents under the same checks. No publish or pull reads it.
PREFAB_FAMILY = replace(
    SHARED_PREFAB_FAMILY,
    document_path=lambda token: prefab_path(*_split_token(token)),
    store_root=lambda: prefab_shelves_root(),
    follows_realm=False,
)


def validate_prefab_document(raw: bytes) -> dict[str, Any]:
    """The parsed object, for the caller's accounting. Never what gets stored."""

    return validate_document(PREFAB_FAMILY, raw)


def prefab_token(shelf: str, prefab_id: str) -> str:
    """The family token for one prefab: ``<profile or realm token>/<prefab token>``."""

    return f"{roots.safe_path_token(shelf)}/{roots.safe_path_token(prefab_id)}"


def _of_realm(realm_id: str, token: str) -> bool:
    return _split_token(token)[0] == roots.safe_path_token(realm_id)


def shared_prefab_publish_scan(realm_id: str) -> DocumentPublishScan:
    """What the realm's shelf here holds, and no other shelf's."""

    tokens = DocumentStore(SHARED_PREFAB_FAMILY).list_tokens()
    return document_publish_scan(SHARED_PREFAB_FAMILY, {token for token in tokens if _of_realm(realm_id, token)})


def update_prefab_baseline_after_publish(realm_id: str, hashes: dict[str, str]) -> None:
    update_document_baseline_after_publish(SHARED_PREFAB_FAMILY, realm_id, hashes)


def apply_prefab_pull(realm_id: str, subtree) -> PrefabPullSummary:
    """Adopt, keep or HOLD each pulled prefab — whole document, never merged."""

    def admit(token: str, _raw: bytes) -> str | None:
        return None if _of_realm(realm_id, token) else REFUSAL_OUTSIDE_REALM

    return apply_document_pull(SHARED_PREFAB_FAMILY, realm_id, subtree, admit=admit)  # type: ignore[return-value]


def prefab_document_row(shelf: dict[str, str], prefab_id: str, raw: bytes | None, *, full: bool = False) -> dict[str, Any]:
    """ONE prefab row for every verb; ``label`` / ``saved_at`` null when the bytes will not parse. *shelf* says
    whose it is: ``{"profile": …}`` or ``{"realm_id": …}``."""

    row: dict[str, Any] = {
        **shelf,
        "prefab_id": prefab_id,
        "prefab_token": roots.safe_path_token(prefab_id),
        "present": raw is not None,
        "bytes": len(raw) if raw is not None else 0,
        "sha256": stored_sha256(raw) if raw is not None else None,
        "label": None,
        "saved_at": None,
    }
    if raw is not None:
        try:
            parsed = validate_prefab_document(raw)
        except PrefabDocumentError:
            parsed = None
        if parsed is not None:
            row["label"] = parsed["label"]
            saved_at = parsed.get("savedAt")
            row["saved_at"] = saved_at if isinstance(saved_at, str) else None
    if full:
        row["document"] = raw.decode("utf-8", errors="replace") if raw is not None else None
    return row


class PrefabLabelTaken(Refusal, Exception):
    """Another prefab on the shelf already holds this document's label (``held_by`` names it)."""

    code = REFUSAL_LABEL_TAKEN
    wire_codes = {REFUSAL_LABEL_TAKEN: ERR_INVALID_PARAMS}

    def __init__(self, held_by: str) -> None:
        super().__init__(f"another prefab on this shelf already holds this label: {held_by}")
        self.held_by = held_by
        self.data = {"held_by": held_by}


class PrefabShaMismatch(Refusal, Exception):
    """The stored prefab is not the one a compare-and-set write was based on."""

    reason = "sha256_mismatch"

    def __init__(self, current_sha256: str | None) -> None:
        super().__init__("the stored prefab is not the one this write was based on")
        self.current_sha256 = current_sha256
        self.data = {"current_sha256": current_sha256}


class PrefabStore:
    """Read, write, clear and list one shelf: a profile's, or a realm's (:meth:`shared`). THE door for
    ``runtime.prefab.*``."""

    def __init__(self, shelf: str, family: DocumentFamily = PREFAB_FAMILY) -> None:
        self.shelf = shelf
        self._documents = DocumentStore(family)

    @classmethod
    def shared(cls, realm_id: str) -> PrefabStore:
        return cls(realm_id, SHARED_PREFAB_FAMILY)

    def share(self, prefab_id: str, realm_id: str) -> dict[str, Any] | None:
        """Put this shelf's prefab on the realm's, under the same id. ``None`` when there is no such prefab here."""

        raw = self.read(prefab_id)
        return None if raw is None else PrefabStore.shared(realm_id).save(prefab_id, raw)

    def read(self, prefab_id: str) -> bytes | None:
        return self._documents.read(prefab_token(self.shelf, prefab_id))

    def write(self, prefab_id: str, raw: bytes) -> dict[str, Any]:
        return self._documents.write(prefab_token(self.shelf, prefab_id), raw)

    def clear(self, prefab_id: str) -> dict[str, Any]:
        return self._documents.clear(prefab_token(self.shelf, prefab_id))

    def save(
        self, prefab_id: str, raw: bytes, *, expect_sha256: str | None = None, expect_provided: bool = False
    ) -> dict[str, Any]:
        """``runtime.prefab.set``'s write: validate, refuse a label another prefab holds, compare-and-set
        against the stored bytes when ``expect_provided``, then store ``raw`` verbatim.

        Raises :class:`PrefabDocumentError`, :class:`PrefabLabelTaken` or :class:`PrefabShaMismatch`;
        an ``OSError`` from the write passes through.
        """

        holder = self.label_holder(prefab_id, raw)
        if holder is not None:
            raise PrefabLabelTaken(holder)
        try:
            return self._documents.write(
                prefab_token(self.shelf, prefab_id), raw, expect_sha256=expect_sha256, expect_provided=expect_provided
            )
        except DocumentShaMismatch as stale:
            raise PrefabShaMismatch(stale.current_sha256) from stale

    def remove(self, prefab_id: str, *, expect_sha256: str | None = None, expect_provided: bool = False) -> dict[str, Any]:
        """``runtime.prefab.clear``'s write: compare-and-set when ``expect_provided``, then :meth:`clear`."""

        try:
            return self._documents.clear(
                prefab_token(self.shelf, prefab_id), expect_sha256=expect_sha256, expect_provided=expect_provided
            )
        except DocumentShaMismatch as stale:
            raise PrefabShaMismatch(stale.current_sha256) from stale

    def list_prefab_tokens(self) -> list[str]:
        folder = f"{roots.safe_path_token(self.shelf)}/"
        return [token.removeprefix(folder) for token in self._documents.list_tokens() if token.startswith(folder)]

    def label_holder(self, prefab_id: str, raw: bytes) -> str | None:
        """The OTHER prefab on this shelf already holding ``raw``'s label, or ``None``.

        A prefab keeping its own label is never taken (its own token is skipped);
        an unreadable stored prefab is skipped rather than allowed to refuse a write.
        """

        wanted = str(validate_prefab_document(raw)["label"]).strip().casefold()
        mine = roots.safe_path_token(prefab_id)
        for token in self.list_prefab_tokens():
            if token == mine:
                continue
            other = self.read(token)
            if other is None:
                continue
            try:
                label = str(validate_prefab_document(other)["label"]).strip().casefold()
            except PrefabDocumentError:
                continue
            if label == wanted:
                return token
        return None
