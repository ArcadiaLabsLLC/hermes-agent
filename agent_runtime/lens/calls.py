"""What the ``runtime.lens.*`` calls do: the reads and writes behind the serve's Lens methods.

The serve's methods (``rpc_methods/lens.py``, ``rpc_methods/lens_recipes.py``) check a request's inputs, call one
function here through the Lens door and shape the answer; the rules each call follows live here, in the feature:
which rows a list shows, what one monitor's detail carries (its sign-ins, waiting draft, evidence, rules and
unreachable actions), which address a sign-in is saved for, when an approval is refused, and how a shared
recipe is written, withdrawn or added as a draft.
"""

from __future__ import annotations

from typing import Any

from .act_tools import act_tools
from .credentials import (CredentialScheme, SignInRevision, credential_status, feed_host, named_hosts,
                          revision_manifest, set_credential, sign_in_host)
from .episode import EpisodeState
from .feed import AVAILABLE_FEED_KINDS, FeedKind
from .guidance import monitor_guidance
from .manifest import read_manifest
from .recipe_shelf import (RecipeChange, RecipeDocumentError, RecipeRefusal, announce, changed_here, held_recipe_ids,
                           localize, read_recipe, read_shelf, recipe_document, recipe_state, recipe_summary,
                           withdrawn_document, write_recipe)
from .sources import preview_reads
from .store import LensStore
from . import store_actions
from .store_actions import action, answer_proposal
from .store_proposals import equivalence_evidence
from .store_scope import active_workspace_id, with_scope
from .store_values import LensStoreError, MonitorState, StoreRefusal

__layer__ = "lanes"

__all__ = [
    "add_recipe",
    "answer_action",
    "episode_page",
    "monitor_detail",
    "monitor_list",
    "preview_monitor",
    "receipt_page",
    "recipe_shelf_page",
    "recipe_workspace",
    "share_recipe",
    "sign_in",
    "withdraw_recipe",
]


def _feed_kinds() -> dict[str, str]:
    return {kind.value: ("available" if kind in AVAILABLE_FEED_KINDS else "unavailable") for kind in FeedKind}


def monitor_list(store: LensStore, workspace_id: str | None) -> dict[str, Any]:
    """``runtime.lens.list``: every monitor (of ``workspace_id``, else all) as a row, and the feed kinds."""

    monitors = [{key: row[key] for key in ("monitor_id", "state", "updated_at_ms", "workspace_id")}
                | {"revision": None if row["sealed"] is None else row["sealed"]["revision"],
                   "has_draft": row["draft"] is not None}
                for row in store.monitors()
                if workspace_id is None or row["workspace_id"] == workspace_id]
    return {"monitors": monitors, "feed_kinds": _feed_kinds()}


def _credentials_of(owner: str | None, manifest: dict) -> list[dict]:
    """One row per feed of ``manifest`` that names a credential: would it be sent to that feed's address."""

    return [{"feed_id": feed["id"], **credential_status(feed["credential_ref"], host=feed_host(feed), owner=owner)}
            for feed in manifest["feeds"] if feed.get("credential_ref")]


def monitor_detail(store: LensStore, monitor_id: str) -> dict[str, Any]:
    """``runtime.lens.get``'s answer for one monitor (also what ``runtime.lens.recipe.add`` returns)."""

    monitor = store.get(monitor_id)
    owner = store.owner_of(monitor_id)
    sealed, draft = (monitor["sealed"] or {}).get("manifest"), monitor["draft"]
    manifest = sealed or draft
    return {**monitor, "credentials": _credentials_of(owner, manifest or {"feeds": []}),
            "draft_credentials": None if sealed is None or draft is None else _credentials_of(owner, draft),
            "equivalence_evidence": equivalence_evidence(store, monitor),
            "guidance": monitor_guidance(store, monitor), "act_tools": act_tools(manifest)}


def preview_monitor(store: LensStore, manifest: Any) -> dict[str, Any]:
    """``runtime.lens.preview``: the value the poller would store per feed, not the raw read (W2: a refused read
    is a gap; W5: a total)."""

    doc = read_manifest(manifest)
    owner = store.preview_owner(doc["monitor_id"])
    return {"monitor_id": doc["monitor_id"],
            "feeds": [{"feed_id": feed_id, **result.to_json()} for feed_id, result in preview_reads(doc, owner=owner).items()]}


def sign_in(store: LensStore, ref: str, *, scheme: CredentialScheme, secret: str, username: str | None,
            target: tuple[str, SignInRevision] | None) -> dict[str, Any]:
    """``runtime.lens.credential.set``. The address is the store's word, never the request's: every live
    monitor's sealed revision and waiting draft that names the ref — or the ONE manifest ``target`` (a monitor
    and which of its two manifests) points at."""

    with store.locked():
        owner = store.owner_of(target[0]) if target else store.principal.scope
        live_by_owner: dict[str | None, list[dict]] = {}
        for recorded, row in store.owned_monitors():
            if row["state"] == MonitorState.RETIRED.value:
                continue
            manifests = ((row["sealed"] or {}).get("manifest"), row["draft"])
            used = [doc for doc in manifests if doc and named_hosts(ref, [doc])]
            if used:
                live_by_owner.setdefault(recorded, []).extend(used)
        if target is None and store.principal.scope is None and live_by_owner:
            if len(live_by_owner) != 1:
                raise LensStoreError(StoreRefusal.CREDENTIAL_HOST_AMBIGUOUS)
            owner = next(iter(live_by_owner))
        live = live_by_owner.get(owner, [])
        chosen = live if target is None else [revision_manifest(store.get(target[0]), target[1])]
        return set_credential(ref, owner=owner, scheme=scheme.value, secret=secret, username=username,
                              host=sign_in_host(ref, chosen), live_hosts=named_hosts(ref, live))


def episode_page(store: LensStore, monitor_id: str | None, state: EpisodeState | None, workspace_id: str | None) -> dict[str, Any]:
    """``runtime.lens.episodes``: the Episodes asked for, each with its scope."""

    rows = store.episodes(monitor_id=monitor_id, states=None if state is None else (state.value,),
                          workspace_id=workspace_id)
    return {"episodes": with_scope(store, rows)}


def receipt_page(store: LensStore, monitor_id: str | None, limit: int, workspace_id: str | None) -> dict[str, Any]:
    """``runtime.lens.receipts``: the newest receipts, and for one monitor the days retention folded
    (RT-LENS-RECEIPT-RETENTION L3)."""

    rows = store.receipts(monitor_id=monitor_id, limit=limit, workspace_id=workspace_id)
    reply: dict[str, Any] = {"receipts": with_scope(store, rows, episodes=False)}
    if monitor_id is not None:
        reply["rollups"] = store.receipt_rollups(monitor_id)
    return reply


def answer_action(store: LensStore, action_id: str, *, approve: bool) -> dict[str, Any]:
    """``runtime.lens.proposal.answer``. An approval of a proposal whose Episode ran no chat to follow up in is
    refused ``episode_has_no_chat``."""

    if approve:
        found = action(store, action_id)
        try:
            receipt = store.receipt(found["episode_id"]) if found is not None else None
            has_chat = (receipt is not None and receipt["monitor_id"] == found["monitor_id"]
                        and bool(receipt.get("session_id")))
        except LensStoreError:
            has_chat = False
        # MUTATION: drop this refusal and test_an_approval_with_no_chat_to_follow_up_in_is_refused reddens.
        if found is not None and found["result"] == "proposed" and not has_chat:
            raise LensStoreError(StoreRefusal.EPISODE_HAS_NO_CHAT)
    return answer_proposal(store, action_id, approve=approve, now_ms=store_actions.wall_ms())


# --- shared recipes --------------------------------------------------------------------------------------------

def recipe_workspace(workspace_id: str | None) -> str:
    """The recipe call's workspace: the one named, else the active one; ``recipe_needs_workspace`` with neither."""

    workspace_id = workspace_id or active_workspace_id()
    if workspace_id is None:
        raise RecipeDocumentError(RecipeRefusal.NEEDS_WORKSPACE)
    return workspace_id


def _monitors(store) -> dict[str, dict]:
    return {row["monitor_id"]: row for row in store.monitors()}


def _row(recipe, monitors: dict[str, dict]) -> dict[str, Any]:
    """``monitors``: this PC's monitors by id. Only one in the recipe's own workspace counts."""

    monitor = monitors.get(recipe.monitor_id)
    if monitor is not None and monitor["workspace_id"] != recipe.workspace_id:
        monitor = None
    return {"recipe_id": recipe.recipe_id, "workspace_id": recipe.workspace_id, "monitor_id": recipe.monitor_id,
            "state": recipe_state(recipe, monitor).value, "changed_here": changed_here(recipe, monitor),
            "manifest": recipe.manifest,
            "summary": None if recipe.withdrawn else recipe_summary(recipe.manifest)}


def _parked_recipes(workspace_id: str) -> list[str]:
    """The recipes of ``workspace_id`` its realm's last pull parked; none for a workspace this PC
    has no record of, or one in no realm."""

    from agent_runtime.store import WorkspaceStore
    from agent_runtime.vocabulary import NotFound

    try:
        realm_id = WorkspaceStore().get(workspace_id).realm_id
    except NotFound:
        return []
    return held_recipe_ids(realm_id, workspace_id) if realm_id else []


def recipe_shelf_page(store: LensStore, workspace_id: str | None) -> dict[str, Any]:
    """``runtime.lens.recipe.list``: the workspace's shelf, each recipe's state here, the parked and the refused."""

    workspace_id = recipe_workspace(workspace_id)
    recipes, refused = read_shelf(workspace_id)
    monitors = _monitors(store)
    return {"workspace_id": workspace_id, "recipes": [_row(recipe, monitors) for recipe in recipes],
            "held": _parked_recipes(workspace_id), "refused": refused}


def share_recipe(store: LensStore, monitor_id: str) -> dict[str, Any]:
    """``runtime.lens.recipe.share``: the sealed revision goes on its workspace's shelf, marked as shared."""

    monitor = store.get(monitor_id)
    if monitor["sealed"] is None:
        raise LensStoreError(StoreRefusal.NOT_SEALED)
    if monitor["workspace_id"] is None:
        raise RecipeDocumentError(RecipeRefusal.NEEDS_WORKSPACE)
    with store.locked():
        raw = recipe_document(monitor["workspace_id"], monitor["sealed"]["manifest"])
        recipe = write_recipe(raw, authorize=store.require_publisher if store.principal.scope else None)
        store.mark_shared(recipe.monitor_id, recipe.hash)
    announce(recipe, RecipeChange.SHARED)
    return _row(recipe, _monitors(store))


def withdraw_recipe(store: LensStore, workspace_id: str | None, recipe_id: str) -> dict[str, Any]:
    """``runtime.lens.recipe.withdraw``: the shelf keeps a withdrawn document in the recipe's place."""

    workspace_id = recipe_workspace(workspace_id)
    with store.locked():
        held = read_recipe(workspace_id, recipe_id)
        raw = withdrawn_document(workspace_id, held.monitor_id)
        recipe = write_recipe(raw, authorize=store.require_publisher if store.principal.scope else None)
        if store.principal.scope is not None:
            store.mark_shared(recipe.monitor_id, recipe.hash, withdrawn=True)
    announce(recipe, RecipeChange.WITHDRAWN)
    return _row(recipe, _monitors(store))


def add_recipe(store: LensStore, workspace_id: str | None, recipe_id: str) -> dict[str, Any]:
    """``runtime.lens.recipe.add``: the recipe becomes a DRAFT through ``LensStore.create`` — the one door, and
    the only write this call makes: it seals nothing and enables nothing."""

    workspace_id = recipe_workspace(workspace_id)
    recipe = read_recipe(workspace_id, recipe_id)
    if recipe.withdrawn:
        raise RecipeDocumentError(RecipeRefusal.WITHDRAWN)
    store.create(localize(recipe.manifest), workspace_id=workspace_id, recipe_hash=recipe.hash)
    announce(recipe, RecipeChange.ADDED, store=store)
    return monitor_detail(store, recipe.monitor_id)
