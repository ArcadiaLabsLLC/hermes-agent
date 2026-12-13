"""Watches what you point it at, folds it into episodes and proposals, and tells Eternia when the Lens moved.

The door of the fork feature ``lens`` (Eternia Lens, plan ``docs/agent-runtime-harness/planned/eternia-lens-in-hermes.md``,
a Python port of Companion's Monitoring contracts): upstream code, the serve's RPC methods, the harness commands and
every other fork feature import only the names in ``__all__``; the modules here import one another, never this door.
Its modules:

- ``wire_value`` / ``seal`` / ``revision`` / ``changes``: strict bounded canonical JSON and its typed refusal; a sealed
  manifest's bytes, digest and revision; the one store revision; the listener list the store calls down into.
- ``feed`` / ``manifest`` / ``rules`` / ``rules_check`` / ``guidance`` / ``settings``: feed kinds and observations; the
  closed monitor manifest and automation policy; the closed rule schema, its pure evaluator and the check before an
  investigate turn; a monitor's plain-language rules and the workspace default; the root config's Lens knobs.
- ``episode`` / ``evidence`` / ``schedules`` / ``missed_deadlines``: Episodes and their pure transition; the bounded
  evidence window; scheduled runs; deadlines missed while the watcher was off.
- ``sources/``: feed kind -> its reader (command, http_json, prometheus, sql_readonly) over one bounded HTTP transport.
- ``poller`` / ``host_budget`` / ``retention`` / ``shapes``: the poll door under the serve; one read budget per host;
  fixed retention; source answer skeletons.
- ``ingress`` / ``ingress_routes`` / ``ingress_mappings``: the push door's HTTP listener, who may POST into which
  monitor, and how a body maps onto readings.
- ``store`` and ``store_*``: the one SQLite store (monitors, Episodes, receipts, action receipts, decisions, digests,
  owners, proposals, scope and orphans, feed shapes) and the exit door's admission reads.
- ``credentials``: source credentials as opaque references resolved from a fork-owned 0600 file.
- ``trigger`` / ``provenance`` / ``tool`` / ``artifacts``: the exit door's one forged chat turn per owed Episode, who
  sent it, the persona's opening block and pull-door tools, and what the turn left behind.
- ``act`` / ``act_tools`` / ``undo`` / ``guardian`` / ``budget``: an act turn's judged tool calls, the listed actions
  its persona cannot reach, undoing one, the fork's safety check, and token budgets.
- ``recipe_shelf``: what a workspace shares of its monitors, apart from what this PC runs.
- ``snapshot_fold``: what Mission Control paints (open Episodes, latest values, the watcher, the newest receipt).

Importing it starts nothing: the serve starts the poller, forge and push door. The surface is served lazily (PEP 562,
``lazy_door``): the modules import upstream code and other features' doors, so eager submodule imports would close an
import cycle; the door loads nothing until a name is read.
"""

from __future__ import annotations

from agent_runtime.vocabulary.lazy_door import lazy_door

__layer__ = "models"

# name -> module owning it (the single source of truth for __all__ and __getattr__); "<module>:<attr>" renames at
# the door. A name equal to its module's last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "AVAILABLE_FEED_KINDS": "agent_runtime.lens.feed",
    "CredentialScheme": "agent_runtime.lens.credentials",
    "Decision": "agent_runtime.lens.episode",
    "EpisodeState": "agent_runtime.lens.episode",
    "FeedKind": "agent_runtime.lens.feed",
    "LENS_PROPOSE_REPAIR_SCHEMA": "agent_runtime.lens.tool",
    "LENS_PROPOSE_SCHEMA": "agent_runtime.lens.tool",
    "LENS_READ_SCHEMA": "agent_runtime.lens.tool",
    "LENS_RECIPE_FAMILY": "agent_runtime.lens.recipe_shelf",
    "LENS_TOOLSET": "agent_runtime.lens.tool",
    "LensOwnerError": "agent_runtime.lens.store_owner",
    "LensRefusal": "agent_runtime.lens.wire_value",
    "LensStore": "agent_runtime.lens.store",
    "LensStoreError": "agent_runtime.lens.store_values",
    "MonitorState": "agent_runtime.lens.store_values",
    "OwnerRefusal": "agent_runtime.lens.store_owner",
    "RecipeChange": "agent_runtime.lens.recipe_shelf",
    "RecipeDocumentError": "agent_runtime.lens.recipe_shelf",
    "RecipeRefusal": "agent_runtime.lens.recipe_shelf",
    "SignInRevision": "agent_runtime.lens.credentials",
    "StoreRefusal": "agent_runtime.lens.store_values",
    "action": "agent_runtime.lens.store_actions",
    "action_page": "agent_runtime.lens.store_actions",
    "active_workspace_id": "agent_runtime.lens.store_scope",
    "add_lens_change_listener": "agent_runtime.lens.changes",
    "announce": "agent_runtime.lens.recipe_shelf",
    "answer_proposal": "agent_runtime.lens.store_actions",
    "apply_lens_recipe_pull": "agent_runtime.lens.recipe_shelf",
    "bind_ingress": "agent_runtime.lens.ingress",
    "bounded_int": "agent_runtime.lens.wire_value",
    "budget_view": "agent_runtime.lens.budget",
    "bump_store_revision": "agent_runtime.lens.revision",
    "changed_here": "agent_runtime.lens.recipe_shelf",
    "checked_object": "agent_runtime.lens.wire_value",
    "close_orphan": "agent_runtime.lens.store_scope",
    "close_orphans": "agent_runtime.lens.store_scope",
    "credential_status": "agent_runtime.lens.credentials",
    "decide_episode": "agent_runtime.lens.store_decisions",
    "default_path": "agent_runtime.lens.store_values",
    "digest_value": "agent_runtime.lens.wire_value",
    "enum_value": "agent_runtime.lens.wire_value",
    "equivalence_evidence": "agent_runtime.lens.store_proposals",
    "feed_host": "agent_runtime.lens.credentials",
    "filed_token": "agent_runtime.lens.recipe_shelf",
    "handle_lens_propose": "agent_runtime.lens.tool",
    "handle_lens_propose_repair": "agent_runtime.lens.tool",
    "handle_lens_read": "agent_runtime.lens.tool",
    "held_recipe_ids": "agent_runtime.lens.recipe_shelf",
    "ingress_route_list": "agent_runtime.lens.ingress_routes",
    "lens_fold": "agent_runtime.lens.snapshot_fold",
    "lens_recipe_publish_scan": "agent_runtime.lens.recipe_shelf",
    "lens_recipe_status_row": "agent_runtime.lens.recipe_shelf",
    "lens_revision": "agent_runtime.lens.revision",
    "localize": "agent_runtime.lens.recipe_shelf",
    "missing_act_tools": "agent_runtime.lens.act_tools:act_tools",
    "monitor_guidance": "agent_runtime.lens.guidance",
    "named_hosts": "agent_runtime.lens.credentials",
    "opaque_id": "agent_runtime.lens.wire_value",
    "parse_lens_requested_by": "agent_runtime.lens.provenance",
    "poller": "agent_runtime.lens.poller",
    "preview_reads": "agent_runtime.lens.sources",
    "read_artifact": "agent_runtime.lens.artifacts",
    "read_manifest": "agent_runtime.lens.manifest",
    "read_recipe": "agent_runtime.lens.recipe_shelf",
    "read_shelf": "agent_runtime.lens.recipe_shelf",
    "read_store_revision": "agent_runtime.lens.revision",
    "recipe_document": "agent_runtime.lens.recipe_shelf",
    "recipe_state": "agent_runtime.lens.recipe_shelf",
    "recipe_summary": "agent_runtime.lens.recipe_shelf",
    "recorded_watcher": "agent_runtime.lens.snapshot_fold",
    "register_route": "agent_runtime.lens.ingress_routes",
    "rekey_recipe_marks": "agent_runtime.lens.store_monitors",
    "rekey_workspace_guidance": "agent_runtime.lens.guidance",
    "rekeyed_recipe_marks": "agent_runtime.lens.recipe_shelf",
    "require": "agent_runtime.lens.wire_value",
    "revision_manifest": "agent_runtime.lens.credentials",
    "revoke_route": "agent_runtime.lens.ingress_routes",
    "set_credential": "agent_runtime.lens.credentials",
    "set_limits": "agent_runtime.lens.budget",
    "set_workspace_guidance": "agent_runtime.lens.guidance",
    "sign_in_host": "agent_runtime.lens.credentials",
    "start_lens_forge": "agent_runtime.lens.trigger",
    "start_lens_ingress": "agent_runtime.lens.ingress",
    "start_lens_poller": "agent_runtime.lens.poller",
    "store_actions": "agent_runtime.lens.store_actions",
    "undo_action": "agent_runtime.lens.undo:undo",
    "update_lens_recipe_baseline_after_publish": "agent_runtime.lens.recipe_shelf",
    "watcher_state": "agent_runtime.lens.snapshot_fold",
    "with_scope": "agent_runtime.lens.store_scope",
    "withdrawn_document": "agent_runtime.lens.recipe_shelf",
    "workspace_guidance": "agent_runtime.lens.guidance",
    "workspace_param": "agent_runtime.lens.store_scope",
    "write_recipe": "agent_runtime.lens.recipe_shelf",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
