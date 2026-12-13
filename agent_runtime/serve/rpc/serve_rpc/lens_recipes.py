"""``runtime.lens.recipe.*`` — a workspace's shared Lens recipes (tier ``console``).

Plan ``docs/agent-runtime-harness/planned/lens-shared-recipes-2026-11-15.md`` §4 and §5 (slice 1,
row ``RT-LENS-RECIPE-SHELF-SHARE-AND-ADD``). The shelf is ``lens/recipe_shelf.py``; what this PC
runs stays ``lens/store.py``. A recipe becomes a monitor here only through ``add``, and then as a
DRAFT written by the one create door: nothing runs until its person signs in the sources, seals
and enables it (``runtime.lens.credential.set`` / ``.seal`` / ``.enable``).

==========  ======================================================================================
verb        params -> result
==========  ======================================================================================
list        {workspace_id?} -> {workspace_id, recipes: [row], held: [recipe_id], refused:
            [{recipe_id, reason}]} (absent ``workspace_id``: the active workspace). ``refused``
            names each shelf document that will not read or is not filed where it says; ``held``
            is the recipe ids a pull of the workspace's realm parked (changed both here and there)
share       {monitor_id} -> row. Writes the monitor's SEALED manifest (never a draft) to its
            workspace's shelf, over the recipe it shared before (a re-share is this same verb: no
            withdraw first). ``monitor_not_found``, ``not_sealed``, ``recipe_needs_workspace``
            (the monitor has no workspace), ``recipe_not_portable`` (``detail`` names the feed: a
            command or SQL source is never shared), ``recipe_id_taken``
withdraw    {workspace_id?, recipe_id} -> row (state ``withdrawn``). ``recipe_not_found``. A
            monitor someone already added keeps running: their PC, their choice
add         {workspace_id?, recipe_id} -> the monitor, as ``runtime.lens.get`` answers it. A new
            DRAFT in that workspace, or a sealed monitor's next-revision draft when the workspace
            already holds that monitor (an update; the sealed revision keeps running unchanged, and
            ``runtime.lens.draft.drop`` of that draft puts the recipe back to ``update_available``; an
            update that moved a source reads ``draft_credentials`` unset there, and is signed in
            before Seal with ``credential.set``'s ``monitor_id`` + ``revision: draft``).
            Its credential refs are renamed ``shared:<monitor_id>:<ref>`` and read ``set: false``;
            ``automation.actions`` is dropped. ``recipe_not_found``, ``recipe_withdrawn``,
            ``monitor_exists`` (the id is another workspace's monitor), ``capacity_refused``,
            ``monitor_retired``, ``invalid_string`` (a renamed ref past the id bound)
==========  ======================================================================================

A row is ``{recipe_id, workspace_id, monitor_id, state, changed_here, manifest, summary}``:

* ``state`` — ``recipe_shelf.RECIPE_STATES`` over the shelf document and this PC's monitor of that
  id in that workspace: ``not_added`` · ``added`` (its ``recipe_hash`` is the document's) ·
  ``update_available`` (it is not) · ``withdrawn``;
* ``changed_here`` — true when this PC's sealed revision is on the shelf's version (``state`` is
  ``added``) and its person has changed and re-sealed it since: the shelf is behind this PC, and
  ``share`` publishes the new version (``recipe_shelf.changed_here``; a field beside ``state``,
  not a fifth state, so a client that reads only ``state`` still reads ``added``);
* ``manifest`` — the shared manifest as published (null when withdrawn);
* ``summary`` — ``{level, sources: [{feed_id, kind, host}], scheduled, needs_credentials: [ref],
  private_network, suggested_actions: [tool]}`` (null when withdrawn).

``share``, ``withdraw`` and ``add`` append ``lens.recipe.changed {workspace_id, recipe_id,
change: shared|withdrawn|added}``. Refusals carry ``data.reason`` and ``data.detail`` (``""`` where
none is named; ``_lens_call``).

Pinned by ``tests/agent_runtime/lens/test_lens_recipe_shelf.py``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve.rpc.serve_rpc.lens import _lens_call, _monitor_id
from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"


def _recipe_request(params: dict) -> tuple[str | None, str]:
    """``(workspace_id or None, recipe_id)`` of a checked ``{workspace_id?, recipe_id}`` request."""

    from agent_runtime.lens import checked_object, opaque_id, workspace_param

    m = checked_object(params or {}, {"recipe_id"}, {"workspace_id"})
    return workspace_param(m), opaque_id(m["recipe_id"])


@method("runtime.lens.recipe.list", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_lens_recipe_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    def body() -> dict:
        from agent_runtime.lens import checked_object, recipe_shelf_page, workspace_param

        return recipe_shelf_page(workspace_param(checked_object(params or {}, set(), {"workspace_id"})))

    return _lens_call(rid, body)


@method("runtime.lens.recipe.share", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_lens_recipe_share(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    def body() -> dict:
        from agent_runtime.lens import checked_object, share_recipe

        return share_recipe(_monitor_id(checked_object(params or {}, {"monitor_id"})))

    return _lens_call(rid, body)


@method("runtime.lens.recipe.withdraw", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_lens_recipe_withdraw(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    from agent_runtime.lens import withdraw_recipe

    return _lens_call(rid, lambda: withdraw_recipe(*_recipe_request(params)))


@method("runtime.lens.recipe.add", tier=TIER_CONSOLE, takes_client_scope=False)
def _runtime_lens_recipe_add(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The recipe becomes a DRAFT (``lens.calls.add_recipe``): it seals nothing and enables nothing."""

    from agent_runtime.lens import add_recipe

    return _lens_call(rid, lambda: add_recipe(*_recipe_request(params)))
