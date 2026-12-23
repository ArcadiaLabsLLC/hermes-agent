"""The Lens RECIPE shelf: what a workspace SHARES of its monitors, apart from what this PC runs.

Plan ``docs/agent-runtime-harness/planned/lens-shared-recipes-2026-11-15.md`` §2 (slice 1, row
``RT-LENS-RECIPE-SHELF-SHARE-AND-ADD``). Ruling ``OR-2026-11-09-lens-shared-recipes-opt-in``: "it
should be only the recipe gets shared and you choose to enable it".

Two facts, two stores. The Lens store (``lens/store.py``) holds what this PC runs. The shelf holds
what a workspace shares: one document per shared monitor at
``store/lens_recipes/<workspace token>/<recipe id>.json`` (``lens_recipe_path``),

    {"version": 1, "workspace_id": "ws_…", "monitor_id": "site-health", "withdrawn": false,
     "manifest": { …the sealed manifest… }}

and a withdrawn recipe is ``"withdrawn": true, "manifest": null`` (a document, not a deleted
file: in the whole-document class an absent file is never a removal).

**This module never imports ``lens.store``** — the shelf cannot create, seal or enable anything,
so nothing that will one day sync the shelf can reach a monitor
(``tests/agent_runtime/lens/test_lens_recipe_shelf.py`` pins the import). A recipe becomes a
DRAFT only through ``LensStore.create``, called by ``runtime.lens.recipe.add``
(``rpc_methods/lens_recipes.py``) with :func:`localize`'s output.

What is here:

* :data:`LENS_RECIPE_FAMILY` — the ONE description of the family (a
  ``realm_kit.document_family.DocumentFamily``): paths, bound, refusals, and
  :func:`read_recipe_document` as its ``extra_check``, so every door that stores or reads a recipe
  (share, list, add, the publish scan, the pull; later the revert) refuses the same documents.
* Realm sync (row ``RT-LENS-RECIPE-REALM-SYNC-FAMILY``, plan §3): :func:`lens_recipe_publish_scan`
  and :func:`apply_lens_recipe_pull`, both scoped to the realm's workspaces by one predicate
  (:func:`realm_admit`); a pulled recipe lands on the SHELF only — nothing is created, sealed or
  enabled, and :func:`held_recipe_ids` names the ones a pull parked. These and the module's
  readers are the only Lens names realm sync imports
  (``tests/agent_runtime/lens/test_lens_shared_recipes_opt_in.py``).
* :func:`recipe_document` / :func:`withdrawn_document` — the bytes a share and a withdrawal write.
* :func:`read_recipe` / :func:`read_shelf` — a workspace's shelf, each document checked and
  **filed where it says** (:func:`filed_token`; one that is not is ``recipe_misfiled``).
* :func:`localize` — what Add writes: every ``credential_ref`` moved into this recipe's own
  namespace and ``automation.actions`` removed.
* :func:`recipe_summary`, :func:`recipe_state`, :func:`changed_here` — the derived row fields
  Eternia draws.
* :func:`announce` — the ``lens.recipe.changed`` event (``decision_contract_registry``) and the
  ``runtime.lens.changed`` push (kind ``recipe``), which a pull that moved the shelf also sends once.

Pinned by ``tests/agent_runtime/lens/test_lens_recipe_shelf.py``.
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any, Callable, NamedTuple

from agent_runtime.install_roots import roots
from agent_runtime.lens.locations import (
    lens_recipe_baseline_path,
    lens_recipe_conflicts_root,
    lens_recipe_conflict_path,
)
from agent_runtime.lens.locations import LENS_RECIPES_DIRNAME, lens_recipes_root, lens_recipe_path
from agent_runtime.realm_kit import (
    REFUSAL_MISSING_VERSION,
    REFUSAL_NOT_AN_OBJECT,
    REFUSAL_TOO_LARGE,
    REFUSAL_UNREADABLE_DOCUMENT,
    DocumentError,
    DocumentFamily,
    DocumentPullSummary,
    DocumentPublishScan,
    DocumentStore,
    apply_document_pull,
    document_hash,
    document_publish_scan,
    document_status_row,
    update_document_baseline_after_publish,
    validate_document,
)
from agent_runtime.realm_kit import SyncFamily
from .changes import lens_changed
from .feed import FeedKind, address_parts, feed_address
from .host_budget import is_private_reader
from .manifest import read_manifest
from .revision import bump_lens_revision, lens_revision
from .wire_value import MAXIMUM_MANIFEST_BYTES, LensRefusal, RefusalKind, WireError, canonical_bytes, opaque_id

__layer__ = "stores"

#: The feed kinds a recipe may carry (plan decision 5). ``sql_readonly`` names an absolute path on
#: the publisher's disk and ``command_allowlisted`` carries the argv it runs: refused by name.
PORTABLE_FEED_KINDS = frozenset({FeedKind.HTTP_JSON.value, FeedKind.HTTP_HTML.value, FeedKind.PROMETHEUS.value,
                                 FeedKind.PUSH.value})
RECIPE_KEYS = frozenset({"version", "workspace_id", "monitor_id", "withdrawn", "manifest"})
RECIPE_VERSION = 1
#: A manifest at its own bound plus the envelope.
MAX_RECIPE_DOCUMENT_BYTES = MAXIMUM_MANIFEST_BYTES + 1024


class RecipeRefusal(str, Enum):
    """Why a recipe document, or a verb over one, is refused. The value is the wire reason."""

    #: A feed kind outside :data:`PORTABLE_FEED_KINDS` (``detail`` names the feed).
    NOT_PORTABLE = "recipe_not_portable"
    #: Not the closed document shape, or its manifest does not read (``detail`` names the field).
    INVALID = "recipe_invalid"
    #: The document's ``workspace_id`` / ``monitor_id`` are not its folder and file name, or its
    #: manifest is another monitor's.
    MISFILED = "recipe_misfiled"
    NOT_FOUND = "recipe_not_found"
    WITHDRAWN = "recipe_withdrawn"
    #: A monitor with no workspace has no shelf to be shared on; no workspace is active to list or add in.
    NEEDS_WORKSPACE = "recipe_needs_workspace"
    #: Another monitor of this workspace already shares under this recipe id (ids that differ
    #: only in characters a file name cannot carry).
    ID_TAKEN = "recipe_id_taken"
    #: The whole-document class's own refusals (``realm_kit.document_family``), spelled by its constants.
    UNREADABLE_DOCUMENT = REFUSAL_UNREADABLE_DOCUMENT
    NOT_AN_OBJECT = REFUSAL_NOT_AN_OBJECT
    MISSING_VERSION = REFUSAL_MISSING_VERSION
    TOO_LARGE = REFUSAL_TOO_LARGE
    #: A shelf file listed and then gone before it was read (the family's ``unreadable_reason``).
    UNREADABLE = "lens_recipe_unreadable"
    #: A realm pull carried a recipe for a workspace that is not one of that realm's: never written.
    OUTSIDE_REALM = "recipe_outside_realm"


_MESSAGES = {
    RecipeRefusal.NOT_PORTABLE.value: "A recipe may only carry http_json, http_html, prometheus and push sources.",
    RecipeRefusal.INVALID.value: "The recipe document is not a valid shared recipe.",
    RecipeRefusal.MISFILED.value: "The recipe document is not filed under its own workspace and monitor.",
    RecipeRefusal.NOT_FOUND.value: "This workspace shares no recipe of that id.",
    RecipeRefusal.WITHDRAWN.value: "The recipe is no longer shared.",
    RecipeRefusal.NEEDS_WORKSPACE.value: "A recipe is shared with a workspace, and none is named or active.",
    RecipeRefusal.ID_TAKEN.value: "Another monitor of this workspace already shares under that recipe id.",
    RecipeRefusal.OUTSIDE_REALM.value: "The recipe is for a workspace outside this realm.",
}


class RecipeDocumentError(LensRefusal, DocumentError):
    """A refused recipe: a :class:`LensRefusal` whose ``reason`` is a :class:`RecipeRefusal`, and the
    recipe family's ``DocumentError`` (``code`` is ``reason.value``, the string the whole-document
    class spends, which is why :class:`RecipeRefusal` also carries that class's own codes).
    ``detail`` names a field or feed, never a value."""

    messages = _MESSAGES
    reasons = RecipeRefusal
    refused_as = RefusalKind.CONFLICT
    not_found_reasons = frozenset({RecipeRefusal.NOT_FOUND})

    def __init__(self, code: RecipeRefusal | str, message: str | None = None, *, detail: str = "") -> None:
        LensRefusal.__init__(self, code, detail)
        DocumentError.__init__(self, self.reason.value, message)

    @property
    def summary(self) -> str:  # the reason's own sentence (``_MESSAGES``), not one per family
        return str(self)


class LensRecipePullSummary(DocumentPullSummary):
    """The recipe pull's accounting, carried on a pull ack as ``result["lens_recipe_sync"]``;
    tokens are ``<workspace>/<recipe>``."""

    __slots__ = ()


def read_recipe_document(parsed: dict[str, Any]) -> None:
    """The family's ``extra_check``: the closed shape, a manifest that reads and is this monitor's,
    and only portable sources. Raises :class:`RecipeDocumentError`."""

    if set(parsed) != RECIPE_KEYS or parsed["version"] != RECIPE_VERSION or not isinstance(parsed["withdrawn"], bool):
        raise RecipeDocumentError(RecipeRefusal.INVALID, detail="keys")
    try:
        opaque_id(parsed["workspace_id"])
        monitor_id = opaque_id(parsed["monitor_id"])
        manifest = None if parsed["withdrawn"] else read_manifest(parsed["manifest"])
    except WireError as exc:
        raise RecipeDocumentError(RecipeRefusal.INVALID, detail=exc.detail or exc.reason.value) from exc
    if manifest is None:
        if parsed["manifest"] is not None:
            raise RecipeDocumentError(RecipeRefusal.INVALID, detail="manifest")
        return
    if manifest["monitor_id"] != monitor_id:
        raise RecipeDocumentError(RecipeRefusal.MISFILED, detail="monitor_id")
    for feed in manifest["feeds"]:
        if feed["kind"] not in PORTABLE_FEED_KINDS:
            raise RecipeDocumentError(RecipeRefusal.NOT_PORTABLE, detail=feed["id"])


def recipe_token(workspace_id: str, recipe_id: str) -> str:
    """The family token of one recipe: ``<workspace token>/<recipe id>``. ``recipe_id`` is a
    monitor id or its own token (the tokenizer is idempotent)."""

    return f"{roots.safe_path_token(workspace_id)}/{roots.safe_path_token(recipe_id)}"


def filed_token(parsed: dict[str, Any]) -> str:
    """The token a checked document belongs under — what its own ``workspace_id`` and
    ``monitor_id`` say. A document found under any other token is ``recipe_misfiled``."""

    return recipe_token(parsed["workspace_id"], parsed["monitor_id"])


#: The recipe family: one document per ``(workspace, shared monitor)``.
LENS_RECIPE_FAMILY = DocumentFamily(
    noun="lens_recipe",
    published_prefix=f"store/{LENS_RECIPES_DIRNAME}/",
    max_bytes=MAX_RECIPE_DOCUMENT_BYTES,
    error=RecipeDocumentError,
    messages=_MESSAGES,
    refusal_unreadable_local="unreadable_local_lens_recipe",
    refusal_unreadable_remote="unreadable_remote_lens_recipe",
    token_field="recipe_token",
    document_path=lambda token: lens_recipe_path(*token.split("/", 1)),
    store_root=lambda: lens_recipes_root(),
    baseline_path=lambda realm_id: lens_recipe_baseline_path(realm_id),
    conflict_path=lambda realm_id, token: lens_recipe_conflict_path(realm_id, *token.split("/", 1)),
    conflict_dir=lambda realm_id: lens_recipe_conflicts_root(realm_id),
    summary_type=LensRecipePullSummary,
    sync_kind=SyncFamily.LENS_RECIPE,
    unreadable_reason=RecipeRefusal.UNREADABLE.value,
    extra_check=read_recipe_document,
    glob="*/*.json",
    # A share, a withdrawal, or a realm pull adopting one moves the Lens store revision.
    on_change=bump_lens_revision,
)


# --- the documents a share and a withdrawal write ----------------------------------


def _document(workspace_id: str, monitor_id: str, manifest: dict[str, Any] | None) -> bytes:
    return canonical_bytes({"version": RECIPE_VERSION, "workspace_id": workspace_id, "monitor_id": monitor_id,
                            "withdrawn": manifest is None, "manifest": manifest})


def recipe_document(workspace_id: str, manifest: dict[str, Any]) -> bytes:
    """The shelf bytes for a SEALED ``manifest`` — the manifest and its address, nothing else: no
    state, revision, credential value, Episode, receipt or route is read to build it."""

    return _document(workspace_id, manifest["monitor_id"], manifest)


def withdrawn_document(workspace_id: str, monitor_id: str) -> bytes:
    return _document(workspace_id, monitor_id, None)


class ShelfRecipe(NamedTuple):
    """One checked shelf document. ``manifest`` is canonical, or None when withdrawn; ``hash`` is
    the family's semantic document hash (what the monitor's two recipe marks record, ``lens/store.py``)."""

    recipe_id: str
    workspace_id: str
    monitor_id: str
    manifest: dict[str, Any] | None
    hash: str

    @property
    def withdrawn(self) -> bool:
        return self.manifest is None


def _shelf_recipe(token: str, raw: bytes) -> ShelfRecipe:
    parsed = validate_document(LENS_RECIPE_FAMILY, raw)
    if filed_token(parsed) != token:
        raise RecipeDocumentError(RecipeRefusal.MISFILED, detail="path")
    manifest = None if parsed["withdrawn"] else read_manifest(parsed["manifest"])
    return ShelfRecipe(recipe_id=token.split("/", 1)[1], workspace_id=parsed["workspace_id"],
                       monitor_id=parsed["monitor_id"], manifest=manifest,
                       hash=document_hash(LENS_RECIPE_FAMILY, raw))


def read_recipe(workspace_id: str, recipe_id: str) -> ShelfRecipe:
    """One recipe of ``workspace_id``'s shelf; ``recipe_not_found`` when the shelf holds none."""

    token = recipe_token(workspace_id, recipe_id)
    raw = DocumentStore(LENS_RECIPE_FAMILY).read(token)
    if raw is None:
        raise RecipeDocumentError(RecipeRefusal.NOT_FOUND)
    return _shelf_recipe(token, raw)


def read_shelf(workspace_id: str) -> tuple[list[ShelfRecipe], list[dict[str, str]]]:
    """``(recipes, refused)`` for one workspace, by recipe id. A document that will not read, or
    is not filed where it says, is named in ``refused`` (``{recipe_id, reason}``), never listed."""

    store = DocumentStore(LENS_RECIPE_FAMILY)
    prefix = f"{roots.safe_path_token(workspace_id)}/"
    recipes: list[ShelfRecipe] = []
    refused: list[dict[str, str]] = []
    for token in store.list_tokens():
        if not token.startswith(prefix):
            continue
        raw = store.read(token)
        try:
            if raw is None:
                raise RecipeDocumentError(RecipeRefusal.UNREADABLE)
            recipes.append(_shelf_recipe(token, raw))
        except RecipeDocumentError as exc:
            refused.append({"recipe_id": token[len(prefix):], "reason": exc.reason.value})
    return recipes, refused


def write_recipe(raw: bytes, *, authorize: Callable[[str, str], None] | None = None) -> ShelfRecipe:
    """Store one recipe document through the family's door, under the token it names itself.
    Refused ``recipe_id_taken`` when that file holds another monitor's recipe."""

    token = filed_token(json.loads(raw))
    store = DocumentStore(LENS_RECIPE_FAMILY)
    entry = _shelf_recipe(token, raw)
    held = store.read(token)
    if held is not None:
        try:
            previous = _shelf_recipe(token, held)
            other = previous.monitor_id
            if authorize is not None:
                authorize(other, previous.hash)
        except RecipeDocumentError:
            if authorize is not None:
                raise
            other = entry.monitor_id  # an unreadable file is replaced, not protected
        if other != entry.monitor_id:
            raise RecipeDocumentError(RecipeRefusal.ID_TAKEN)
    elif entry.withdrawn and authorize is not None:
        raise RecipeDocumentError(RecipeRefusal.NOT_FOUND)
    store.write(token, raw)
    return entry


# --- realm sync (plan §3: publish and pull; the shelf only) ---------------------


def _realm_tokens(workspace_ids) -> frozenset[str]:
    return frozenset(roots.safe_path_token(workspace_id) for workspace_id in workspace_ids)


def realm_admit(workspace_ids):
    """The pull's ``admit``: a recipe is taken only for one of the realm's workspaces
    (``recipe_outside_realm``) and only filed where it says (``recipe_misfiled``) — the one
    scope rule the publish scan applies too."""

    tokens = _realm_tokens(workspace_ids)

    def admit(token: str, raw: bytes) -> str | None:
        if token.split("/", 1)[0] not in tokens:
            return RecipeRefusal.OUTSIDE_REALM.value
        if filed_token(json.loads(raw)) != token:
            return RecipeRefusal.MISFILED.value
        return None

    return admit


def lens_recipe_publish_scan(workspace_ids) -> DocumentPublishScan:
    """The shelf documents of the realm's workspaces only, as verbatim artifacts. A document that
    will not read, or is not filed where it says, publishes nothing and is refused typed."""

    tokens = _realm_tokens(workspace_ids)
    store = DocumentStore(LENS_RECIPE_FAMILY)
    wanted: set[str] = set()
    misfiled: list[dict[str, Any]] = []
    for token in store.list_tokens():
        if token.split("/", 1)[0] not in tokens:
            continue
        raw = store.read(token)
        try:
            if raw is not None and filed_token(validate_document(LENS_RECIPE_FAMILY, raw)) != token:
                misfiled.append({LENS_RECIPE_FAMILY.token_field: token, "reason": RecipeRefusal.MISFILED.value,
                                 "error": RecipeDocumentError.__name__})
                continue
        except RecipeDocumentError:
            pass  # the scan names it, typed, below
        wanted.add(token)
    scan = document_publish_scan(LENS_RECIPE_FAMILY, wanted)
    return DocumentPublishScan(artifacts=scan.artifacts, hashes=scan.hashes, refused=[*scan.refused, *misfiled])


def apply_lens_recipe_pull(realm_id: str, subtree, workspace_ids) -> LensRecipePullSummary:
    """Adopt, keep or HOLD each pulled recipe ON THE SHELF. Nothing is created, sealed or enabled:
    a recipe becomes a DRAFT only through ``runtime.lens.recipe.add``."""

    summary = apply_document_pull(LENS_RECIPE_FAMILY, realm_id, subtree, admit=realm_admit(workspace_ids))
    if summary.changed:
        _push_recipe_change()  # one notice per pull that moved the shelf, not one per document
    return summary  # type: ignore[return-value]


def update_lens_recipe_baseline_after_publish(realm_id: str, hashes: dict[str, str]) -> None:
    update_document_baseline_after_publish(LENS_RECIPE_FAMILY, realm_id, hashes)


def lens_recipe_status_row(realm_id: str, workspace_ids) -> dict[str, Any]:
    return document_status_row(LENS_RECIPE_FAMILY, realm_id, lens_recipe_publish_scan(workspace_ids))


def held_recipe_ids(realm_id: str, workspace_id: str) -> list[str]:
    """The recipe ids of ``workspace_id`` a pull of ``realm_id`` parked (both sides changed them)."""

    root = lens_recipe_conflicts_root(realm_id) / roots.safe_path_token(workspace_id)
    return sorted(path.stem for path in root.glob("*.json") if path.is_file()) if root.is_dir() else []


def rekeyed_recipe_marks(workspace_ids, was) -> list[tuple[str, str]]:
    """``(new hash, old hash)`` of every shelf document of the re-keyed ``workspace_ids`` (their NEW
    ids), where ``was(parsed)`` is the document as it read before the re-key rewrote its ids. The
    realm re-key moves each monitor's recipe marks by these pairs (``lens.store.rekey_recipe_marks``)."""

    store = DocumentStore(LENS_RECIPE_FAMILY)
    prefixes = tuple(f"{token}/" for token in _realm_tokens(workspace_ids))
    pairs: list[tuple[str, str]] = []
    for token in store.list_tokens():
        raw = store.read(token)
        if not token.startswith(prefixes) or raw is None:
            continue
        try:
            new = document_hash(LENS_RECIPE_FAMILY, raw)
            old = document_hash(LENS_RECIPE_FAMILY, json.dumps(was(json.loads(raw))).encode("utf-8"))
        except RecipeDocumentError:
            continue
        if new != old:
            pairs.append((new, old))
    return pairs


# --- what Add writes -----------------------------------------------------------------


def shared_ref_prefix(monitor_id: str) -> str:
    """The credential namespace of one recipe on the PC that adds it."""

    return f"shared:{monitor_id}:"


def localize(manifest: dict[str, Any]) -> dict[str, Any]:
    """``manifest`` as this PC may hold it as a DRAFT (plan decisions 3 and 4).

    * Every ``credential_ref`` is moved into the recipe's own namespace,
      ``shared:<monitor_id>:<ref>``: a name this PC's own monitors do not use, so an added recipe
      reads through no sign-in its person made for something else. A ref already in that
      namespace stays as it is, so an update of the recipe keeps the sign-in made for it (and the
      credential's saved address, ``lens.credentials``, still decides where it may go). A name
      past the id bound is refused (``invalid_string``), never cut.
    * ``automation.actions`` is removed: what a monitor may change alone on this PC is this PC's
      person's decision; without the list every change is a proposal."""

    doc = read_manifest(manifest)
    prefix = shared_ref_prefix(doc["monitor_id"])
    for feed in doc["feeds"]:
        ref = feed.get("credential_ref")
        if ref is not None and not ref.startswith(prefix):
            feed["credential_ref"] = opaque_id(prefix + ref)
    doc["automation"].pop("actions", None)
    return doc


# --- the derived row fields --------------------------------------------------------


def recipe_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    """What a recipe asks of the PC that adds it, so Eternia does not parse a manifest."""

    def host(feed: dict[str, Any]) -> str | None:
        address = feed_address(feed)
        return None if address is None else address_parts(address)[1]

    return {
        "level": manifest["automation"]["level"],
        "sources": [{"feed_id": feed["id"], "kind": feed["kind"], "host": host(feed)} for feed in manifest["feeds"]],
        "needs_credentials": sorted({feed["credential_ref"] for feed in manifest["feeds"] if "credential_ref" in feed}),
        "private_network": any(is_private_reader(feed) for feed in manifest["feeds"]),
        "suggested_actions": list(manifest["automation"].get("actions", [])),
    }


class RecipeState(str, Enum):
    NOT_ADDED = "not_added"
    ADDED = "added"
    UPDATE_AVAILABLE = "update_available"
    WITHDRAWN = "withdrawn"


#: ``(the recipe is withdrawn, this PC's monitor of that id in the workspace)`` -> state, the
#: monitor being None (there is none), True (the ``recipe_hash`` it answers — its waiting draft's
#: mark, else its sealed revision's — is the shelf document's) or False (it is not: another
#: version, a dropped update, or a monitor that never met the shelf).
RECIPE_STATES: dict[tuple[bool, bool | None], RecipeState] = {
    (False, None): RecipeState.NOT_ADDED,
    (False, True): RecipeState.ADDED,
    (False, False): RecipeState.UPDATE_AVAILABLE,
    (True, None): RecipeState.WITHDRAWN,
    (True, True): RecipeState.WITHDRAWN,
    (True, False): RecipeState.WITHDRAWN,
}


def recipe_state(recipe: ShelfRecipe, monitor: dict[str, Any] | None) -> RecipeState:
    """``monitor``: this PC's monitor of the recipe's id IN the recipe's workspace, or None."""

    return RECIPE_STATES[recipe.withdrawn, None if monitor is None else monitor.get("recipe_hash") == recipe.hash]


def changed_here(recipe: ShelfRecipe, monitor: dict[str, Any] | None) -> bool:
    """This PC's SEALED revision is on the shelf's version of the recipe and is no longer its
    manifest: its person changed and re-sealed it, so the shelf is behind this PC
    (``RT-LENS-RESHARE-AFTER-RESEAL-HAS-NO-STATE``). ``runtime.lens.recipe.share`` publishes it.

    Derived, never stored: the sealed revision's mark is the shelf document's (the monitor's
    ``recipe_hash``, and not its waiting draft's — ``recipe_draft``), and the sealed manifest is
    neither the document's manifest (the sharer's monitor) nor what Add made of it
    (:func:`localize`, an adder's). False for every other standing — no monitor, another version
    (``update_available``), withdrawn — where "changed since this version" says nothing."""

    if recipe.withdrawn or monitor is None or monitor["recipe_draft"] or monitor["recipe_hash"] != recipe.hash:
        return False
    sealed = (monitor["sealed"] or {}).get("manifest")
    if sealed is None or sealed == recipe.manifest:
        return False
    try:
        return sealed != localize(recipe.manifest)
    except WireError:  # a recipe Add would refuse (a renamed ref past the id bound) has no added form
        return True


class RecipeChange(str, Enum):
    SHARED = "shared"
    WITHDRAWN = "withdrawn"
    ADDED = "added"


def announce(recipe: ShelfRecipe, change: RecipeChange, *, store=None) -> None:
    """Append ``lens.recipe.changed`` for one shelf write or one Add, and push it; never raises."""

    from agent_runtime.store import emit_store_event, EventLog
    emit_store_event(EventLog(), "lens.recipe.changed",
                     {"workspace_id": recipe.workspace_id, "recipe_id": recipe.recipe_id, "change": change.value,
                      "store_revision": lens_revision()},
                     domain="lens")
    if change is RecipeChange.ADDED:
        store.announce_change("recipe", recipe.monitor_id)
    else:
        _push_recipe_change()


def _push_recipe_change() -> None:
    """``runtime.lens.changed`` kind ``recipe``: names no monitor (a shelf document is the workspace's), so every
    Lens subscriber hears it and re-reads the shelf."""

    # MUTATION: return here and test_a_shared_recipe_pushes_one_recipe_notice reddens.
    lens_changed("recipe", lens_revision(), None, None)
