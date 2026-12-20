"""Watches what you point it at, folds it into episodes and proposals, and tells Eternia when the Lens moved.

The door of the fork feature ``lens`` (Eternia Lens, plan ``docs/agent-runtime-harness/planned/eternia-lens-in-hermes.md``,
a Python port of Companion's Monitoring contracts): upstream code, the serve's RPC methods, the harness commands and
every other fork feature import only the names in ``__all__``; the modules here import one another, never this door.
Its modules:

Contracts:

- ``wire_value``: strict, bounded, canonical JSON every Lens contract is read through, and the typed refusal every
  Lens error carries.
- ``seal``: a sealed monitor manifest's immutable canonical bytes, SHA-256 digest and revision, refusing bytes whose
  digest does not match.
- ``revision``: the one Lens store revision every answer and event carries, so a panel re-reads only when it moved.
- ``changes``: the listener list the store calls after a monitor, Episode, receipt, reading or action changed.
- ``feed``: what a feed asks its source (kind, cadence, source block) and how a raw answer becomes a typed reading
  or a refused one.
- ``manifest``: the closed monitor manifest (feeds, rules, automation level, target persona) and its check.
- ``rules``: the closed trigger rule schema and the deterministic evaluator that says whether observations breach.
- ``rules_check``: before an investigate turn, asks the safety guardian whether the monitor's plain-language rules
  let it run.
- ``guidance``: a monitor's plain-language rules and the workspace default a monitor without its own follows.
- ``settings``: reads the Lens knobs (daily turn budget, host read limits) from the root ``config.yaml``.
- ``locations``: where the recipe shelf keeps its files: one folder per workspace, one document per shared recipe,
  and its sync baseline and conflict copies under realm sync's tree.

Episodes:

- ``episode``: an Episode per rule breach and the pure transition that opens, recovers, re-arms and settles it.
- ``episode_owners``: one monitor's owner read from the home store, and the serve-start reconcile of pre-ownership
  Episode chats.
- ``evidence``: builds the bounded evidence window of typed observations an Episode's turn carries, refusing an
  oversize one whole.
- ``schedules``: opens one ``schedule:run`` Episode per due slot of a monitor's sealed schedule.
- ``missed_deadlines``: opens a ``missed`` Episode for a deadline that passed while the watcher was off.

Reading (the poll and push doors):

- ``sources/``: feed kind -> its reader (command, http_json, prometheus, sql_readonly) over one bounded HTTP
  transport.
- ``poller``: the poll door under the serve: reads every due feed of every enabled monitor, records values or gaps,
  and opens Episodes.
- ``host_budget``: one shared read budget per host, so several monitors reading one address cannot flood it.
- ``retention``: folds raw observations into minute rollups after 24 hours, drops rollups after 7 days, and ages out
  receipts.
- ``shapes``: takes the value-free skeleton of a source's answer so a changed answer shape reads as a shape fault,
  not silence.
- ``ingress``: the push door: the in-serve HTTP listener that accepts signed alert and JSON POSTs and its LAN bind.
- ``ingress_routes``: push-door routes: who may POST into which sealed monitor, with which body kind and feed
  mapping.
- ``ingress_mappings``: turns one POSTed Alertmanager, Grafana or generic JSON body into readings on a route's push
  feeds.
- ``credentials``: source credentials as opaque references resolved from a fork-owned 0600 file, each bound to the
  address it was saved for.

The store:

- ``store``: the one SQLite store per home: opens it, mixes in the row modules, and runs monitor, Episode and receipt
  lifecycle.
- ``store_schema``: the one open of the store file: creates every table, holds the lock and commits, moving the
  revision.
- ``store_values``: the store's shared limits, monitor states, refusal reasons, receipt outcomes, paths and clock.
- ``store_monitors``: the monitors table: writes drafts, seals revisions, switches state, and keeps proposal limits
  and recipe marks.
- ``store_observations``: the observations and rollups tables: writes readings and gaps and reads back one merged
  time series.
- ``store_episodes``: the episodes table: reads Episodes by id and writes them by compare-and-set with their events.
- ``store_episode_rows``: one Episode row's canonical body, the door's turn-id write, the stale-admission re-check and
  the row write.
- ``store_receipts``: the receipts tables: writes one receipt per admitted Episode with its Episode, folding expired
  ones when full.
- ``store_receipt_rows``: the receipt row shape and what one receipt transaction attempt writes, including settling
  when still full.
- ``store_actions``: action receipts: one row per mutating tool call an act turn tried, its verdict, result and undo
  handle.
- ``store_admission``: the exit door's admission reads: a rule's previous receipt for cooldown and today's turns
  for the daily budget.
- ``store_decisions``: writes the operator's dismiss, investigate or snooze decision on an Episode, and lists open
  Episodes.
- ``store_digests``: digest windows that let a monitor's Episodes owed inside one window share a single turn.
- ``store_owner``: Lens principals and the single rule deciding who may read or change a monitor, its children and
  pushes.
- ``store_proposals``: stores why a proposing agent grouped feeds into a money ``best_of`` rule, and checks that
  justification.
- ``store_routes``: the ingress_routes table: one row per push-door route with its secret's reference, capped in
  number.
- ``store_scope``: the workspace each monitor belongs to, workspace-filtered reads, and Episodes orphaned by a gone
  monitor.
- ``store_shapes``: the feed_shapes table: each feed's last known-good answer skeleton and the newest different one.

Acting on an Episode (the exit door):

- ``trigger``: the exit door: admits each owed Episode under budgets and cooldowns, then forges one chat turn or
  sends a notification.
- ``provenance``: the ``requested_by`` value that marks a forged Episode turn as sent by Lens, never the operator.
- ``tool``: the opening block an Episode's turn carries and the persona's pull-door tools (read, propose, propose a
  repair).
- ``artifacts``: what an Episode's turn left behind: its folder, the receipt's file and image lists, and the read
  door.
- ``act``: judges each mutating tool call of an act turn against the monitor's rules: run, refuse or ask the owner.
- ``act_tools``: lists an act monitor's actions its persona's chat cannot reach, so the gap is shown instead of
  silent.
- ``undo``: captures a file's before image ahead of an act write and restores it when the owner undoes that action.
- ``guardian``: Lens's own safety-check call to the smart-approval guardian, with Lens's prompt.
- ``budget``: the owner-editable token and turn limits per monitor, workspace and all of Lens, and what each Episode
  and day spent.

Serving Eternia:

- ``calls``: what the ``runtime.lens.*`` calls do: monitor lists and details, sign-ins, approvals, Episode and
  receipt pages, recipes.
- ``recipe_shelf``: the workspace's shared monitor recipes, kept apart from what this PC runs: share, add, withdraw,
  sync status.
- ``snapshot_fold``: what Mission Control paints: open Episodes, latest values, the watcher's state and the newest
  receipt.

Importing it starts nothing: the serve starts the poller, forge and push door. The surface is served lazily (PEP 562,
``lazy_door``): the modules import upstream code and other features' doors, so eager submodule imports would close an
import cycle; the door loads nothing until a name is read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it (the single source of truth for __all__ and __getattr__); "<module>:<attr>" renames at
# the door. A name equal to its module's last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "finish_tool_call": "agent_runtime.lens.act",
    "gate_tool_call": "agent_runtime.lens.act",
    "action_page": "agent_runtime.lens.store_actions",
    "active_workspace_id": "agent_runtime.lens.store_scope",
    "add_lens_change_listener": "agent_runtime.lens.changes",
    "add_recipe": "agent_runtime.lens.calls",
    "answer_action": "agent_runtime.lens.calls",
    "apply_lens_recipe_pull": "agent_runtime.lens.recipe_shelf",
    "bind_ingress": "agent_runtime.lens.ingress",
    "bounded_int": "agent_runtime.lens.wire_value",
    "budget_view": "agent_runtime.lens.budget",
    "bump_store_revision": "agent_runtime.lens.revision",
    "checked_object": "agent_runtime.lens.wire_value",
    "close_orphan": "agent_runtime.lens.store_scope",
    "close_orphans": "agent_runtime.lens.store_scope",
    "CredentialScheme": "agent_runtime.lens.credentials",
    "decide_episode": "agent_runtime.lens.store_decisions",
    "Decision": "agent_runtime.lens.episode",
    "default_path": "agent_runtime.lens.store_values",
    "digest_value": "agent_runtime.lens.wire_value",
    "enum_value": "agent_runtime.lens.wire_value",
    "episode_page": "agent_runtime.lens.calls",
    "EpisodeState": "agent_runtime.lens.episode",
    "filed_token": "agent_runtime.lens.recipe_shelf",
    "handle_lens_propose": "agent_runtime.lens.tool",
    "handle_lens_propose_repair": "agent_runtime.lens.tool",
    "handle_lens_read": "agent_runtime.lens.tool",
    "ingress_route_list": "agent_runtime.lens.ingress_routes",
    "ingress_state": "agent_runtime.lens.ingress",
    "lens_fold": "agent_runtime.lens.snapshot_fold",
    "listener_bound_since": "agent_runtime.lens.ingress",
    "LENS_PROPOSE_REPAIR_SCHEMA": "agent_runtime.lens.tool",
    "LENS_PROPOSE_SCHEMA": "agent_runtime.lens.tool",
    "LENS_READ_SCHEMA": "agent_runtime.lens.tool",
    "LENS_RECIPE_FAMILY": "agent_runtime.lens.recipe_shelf",
    "lens_recipe_baseline_path": "agent_runtime.lens.locations",
    "lens_recipe_conflict_path": "agent_runtime.lens.locations",
    "lens_recipe_conflicts_root": "agent_runtime.lens.locations",
    "lens_recipe_path": "agent_runtime.lens.locations",
    "lens_recipe_publish_scan": "agent_runtime.lens.recipe_shelf",
    "lens_recipe_status_row": "agent_runtime.lens.recipe_shelf",
    "LENS_RECIPES_DIRNAME": "agent_runtime.lens.locations",
    "lens_recipes_root": "agent_runtime.lens.locations",
    "lens_revision": "agent_runtime.lens.revision",
    "LENS_TOOLSET": "agent_runtime.lens.tool",
    "migrate_episode_chat_owners": "agent_runtime.lens.episode_owners",
    "LensPrincipal": "agent_runtime.lens.store_owner",
    "LensOwnerError": "agent_runtime.lens.store_owner",
    "LensRefusal": "agent_runtime.lens.wire_value",
    "LensStore": "agent_runtime.lens.store",
    "monitor_detail": "agent_runtime.lens.calls",
    "monitor_list": "agent_runtime.lens.calls",
    "MonitorState": "agent_runtime.lens.store_values",
    "opaque_id": "agent_runtime.lens.wire_value",
    "OwnerRefusal": "agent_runtime.lens.store_owner",
    "parse_lens_requested_by": "agent_runtime.lens.provenance",
    "poller": "agent_runtime.lens.poller",
    "preview_monitor": "agent_runtime.lens.calls",
    "read_artifact": "agent_runtime.lens.artifacts",
    "read_store_revision": "agent_runtime.lens.revision",
    "receipt_page": "agent_runtime.lens.calls",
    "recipe_shelf_page": "agent_runtime.lens.calls",
    "RecipeDocumentError": "agent_runtime.lens.recipe_shelf",
    "RecipeRefusal": "agent_runtime.lens.recipe_shelf",
    "recorded_watcher": "agent_runtime.lens.snapshot_fold",
    "register_route": "agent_runtime.lens.ingress_routes",
    "rekey_recipe_marks": "agent_runtime.lens.store_monitors",
    "rekey_workspace_guidance": "agent_runtime.lens.guidance",
    "rekeyed_recipe_marks": "agent_runtime.lens.recipe_shelf",
    "require": "agent_runtime.lens.wire_value",
    "revoke_route": "agent_runtime.lens.ingress_routes",
    "set_limits": "agent_runtime.lens.budget",
    "set_workspace_guidance": "agent_runtime.lens.guidance",
    "share_recipe": "agent_runtime.lens.calls",
    "sign_in": "agent_runtime.lens.calls",
    "SignInRevision": "agent_runtime.lens.credentials",
    "start_lens_forge": "agent_runtime.lens.trigger",
    "start_lens_ingress": "agent_runtime.lens.ingress",
    "start_lens_poller": "agent_runtime.lens.poller",
    "store_actions": "agent_runtime.lens.store_actions",
    "sync_ingress": "agent_runtime.lens.ingress",
    "undo_action": "agent_runtime.lens.undo:undo",
    "update_lens_recipe_baseline_after_publish": "agent_runtime.lens.recipe_shelf",
    "watcher_state": "agent_runtime.lens.snapshot_fold",
    "withdraw_recipe": "agent_runtime.lens.calls",
    "workspace_guidance": "agent_runtime.lens.guidance",
    "workspace_param": "agent_runtime.lens.store_scope",
}

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
