# 01 — System Architecture: the entities and how they relate

> **What this domain is.** The Agent Runtime Harness is a Hermes-native persona
> runtime for Mission Control. **Chat is the only execution lane**: an operator
> or an agent messages a placed persona instance's durable chat root, and the
> runtime owns identity, chat continuity, realms and workspaces, the Mission
> Office scene, and an enforcement-free agent graph. This document
> is the entity model — what the things ARE and who owns what. How a turn
> executes, how state is stored, and how it syncs are other domains.

## The chat-only lane

There is one runtime execution surface: the chat turn, on upstream's session owner
([05](05-chat-turn-lane.md)).

Turn ingress has one path. An asynchronous agent request (`agent_chat_send`) does not inject a
message: it is an ordinary queued send on the target's chat root, and its reply is one queued turn
on the sender's root (`agent_runtime/agent_requests/delivery_turn.py::format_dispatch_delivery`).
One turn-less write exists: the bounded child-summary mirror
(`agent_runtime/chat_verbs/return_summary.py::return_summary_to_parent_session`). Doc 05 §8 owns its
contract.

MCP tool admission is data-owned, not role-owned: a persona may admit only the
servers its backing profile declares, and "role names do not narrow or widen
that data-owned set" (`agent_runtime/mcp/admission/__init__.py`).

## The entity chain

Four things, in one chain, each with a distinct lifetime.

**1 — Persona template.** `agent_runtime/vocabulary/persona_records.py::AgentPersona` — the
definition: display name, role, model/provider/api_mode, toolsets, skills,
`hermes_profile`, budgets, readiness. Personas are **data**, from the config
block (`agent_runtime/runtime_config/persona_records.py::persona_records_from_config`)
merged with persisted store rows (`agent_runtime/agents/identity/roster.py::ensure_persisted_personas`, over
`agent_runtime/agents/identity/agent_store.py::AgentStore`). Nothing in code declares them.
A definition can be withheld without being deleted:
`persona_lifecycle.py`'s `DISABLED_ROLE_TOKENS` / `MOTHBALLED_*` keep it in the
administrative catalog but never let it acquire a live instance
(`is_runtime_persona`). Since S0a (2026-09-03) the persona's `toolsets` field is
LEGACY DISPLAY on the harness lane: the capability declaration is the bound
PROFILE's top-level `toolsets:` key, read by `persona_profiles.declared_lane_toolsets`
and defaulting to `harness_core` (canon 05 §4c). The field is still carried,
still travels on realm publish, and admits nothing.

**2 — Durable persona instance (the placement).** `PersonaInstance`
(`agent_runtime/vocabulary/persona_records.py`). Stable identity, outlives any one chat. Ids are structurally
prefixed `personainst_`.

**An agent's template is its persona; every live agent is a placed instance** (owner RULED
2026-11-21, plan [planned/agent-template-vs-canonical-instance-2026-11-21.md](planned/agent-template-vs-canonical-instance-2026-11-21.md);
row `RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT`). Hermes makes no hidden copy of an agent:
a persona with no instance is a template (Base included), and a new instance is placed in a
workspace — `persona_instance_id_for_placement(placement_id)`, whose tail is the scene `itemId`,
or one named from the create key. There is no canonical predicate and no special instance:
retire, duplicate and delete act on any instance alike.

**Instance privacy belongs to `agent_runtime.agents`.** A nonempty local stamp
(`adopted_from_global`) stays private across workspace changes. The reserved
`persona_instance_id_for(persona_id)` channel is private even without that stamp.
A profile channel receives its stamp at creation. Boot and reconciliation leave
unsettled channels alone. An absent workspace alone says nothing about sharing.

`scan_instance_visibility` classifies a complete roster and archived identities.
Realm publish refuses an incomplete read before staging. Drift withholds the
affected families rather than inferring removals. The same decision excludes
private desks, their contributions to persona and drawing selection, archived
keys and private parent references. Publish records the hashes of the projected
office rows. An independently selected template or shared sibling remains
publishable. A private agent stays off peer rosters and `peer.thread.read`.

**Channels.** A **live** chat belongs to an instance: the chat it has loaded and runs turns in. The
agent's **saved chat history** stays the agent's, and an instance loads one of those chats on
demand (`persona_chat_move.move_chat`, the move ledger). An operator channel entry is a live chat on
an instance; a saved chat whose holder was retired lists under its agent, flagged `holder_retired`.
Every id arriving from outside the store passes the single derivation authority
`canonical_persona_instance_id`, which folds the two structurally
recognizable drift schemes; `runtime.persona.instance.resolve` answers an id's canonical one
(`persona_assignments/identity_lookup.py::resolve_persona_instance_ids`).

**3 — The chat root (swappable).** `PersonaInstance.default_chat_session_id`
is a durable pointer, deliberately independent of everything
else on the row. Ids are minted `persona_chat_<instance>_<hex>` by
`persona_chat_session_id_for`, and made
**durable at the bind argument**, not beside it, so a pointer cannot be stored
before the transcript row exists (`agent_runtime/chat_binding/chat_bind.py::durable_chat_root`).
`chat_head_home` records *where* that
pointer dereferences: which profile DB holds a transcript is a per-conversation
fact no machine-level pointer can answer.

**4 — The scene placement.** `OfficeActor` with its `OfficeItem`s (both in
`agent_runtime/vocabulary/office_records.py`), one file per actor under `office/<workspace>/actors/`. The
`actor_key` is minted only by `OfficeStore` — `canonical_persona_instance_id`
for instance-bound actors, else the persona id
(`agent_runtime/office/normalize.py::_canonical_actor_key`). Actor granularity, not item granularity,
is the merge unit, so an agent and its coupled desk travel together.

**One call creates all of it.** `agent_lifecycle.perform_agent_create` writes the
roster row, the durable chat root and the placement inside one function. The
order is instance-first and that is not arbitrary: a placement written first
would be a half-state naming an instance the runtime never minted, and the
launcher's codec refuses on principle to derive a binding for an actor that has
none — the function's own docstring is the long form.

**And it chooses WHERE, when the caller did not.** `position` is optional on
both doors (plan S2): absent, the slot comes from
`agent_runtime/office/layout_policy.py` — the same deterministic lattice the
launcher predicts with, pinned across the two repos by a byte-identical case
fixture; present, it is written verbatim. The ack returns `position` (what was
written) and `actor` (the row as stored, in `runtime.office.get`'s own item
shape), so a caller with no canvas — the CLI, a cron, a remote connector over
`call` — needs neither a guess going in nor a second read coming out. Where that
policy read sits relative to `office_lock` (INSIDE it) is stated at
`placement_position_policy` and in
[06 — The office surface](06-office-and-board.md#the-placement-verb--where-an-unaimed-create-lands-and-what-it-hands-back).

**Skills are not part of it.** A new agent follows its persona's skills live;
its own set is written afterwards by its own call (`harness persona instance
update-profile --skill`), which makes and undoes nothing.

**And ONE call takes it all away again.** `perform_agent_retire`
(`agent_runtime/agent_lifecycle/agent_retire.py`) is the inverse, over the store method that
always did both halves (`PersonaInstanceStore.retire` archives the row AND, through
`OfficeStore.archive_actors_for_instance`, every actor bound to the instance).
What it adds is a DOOR (`runtime.agent.retire` and `persona instance retire`
delegating to the same function, with `persona
instance delete` as a full argparse alias, because the
operator's verb is delete) and a RECEIPT: the ack
NAMES every actor it archived (`archived_actor_keys`) beside every one it could
not (`office_archive_failures`). The office half is still best-effort — the roster
archive is authoritative with or without the office projection — but it is not
silent. Retiring an already-archived id
replays the same ack with `already_retired: true` rather than refusing, so a
client that lost the ack can ask again — and the replay first SWEEPS any actor a
client mechanically resurrected back into the archive, because idempotent must
not mean inert (the boot-flush resurrection incident, [06
§inverse](06-office-and-board.md#the-inverse--one-call-takes-an-agent-off-the-level-and-says-what-left)).
The receipt is also PERSISTED beside the tombstone, so what the office half did
outlives the ack that carried it and a replay answers `first_attempt` instead of
an empty failure list it cannot stand behind (H-H5).

**"Placed" is the JOIN, and neither store is folded into the other** (placement
plan D1). Entity 2 answers *does this agent exist* — every adding door seats
the instance it mints on its workspace's level — while entity 4 answers *is it
on this level*. So:

- **placed** — a live instance-keyed `OfficeActor` whose `persona_instance_id`
  names a live `PersonaInstance` row. Both halves, or it is not placed.
- **unplaced row** — a live placement-backed row (one standing in a workspace)
  that no live actor references. A **notice**, not a defect: one
  holding a workspace whose desk was deleted is restored with `harness office actor-restore`; one with no
  workspace stands on no level by design.
- **orphan actor** — a live instance-keyed actor whose instance is retired or
  missing. A **defect**: it renders as an agent nothing can message.

The chain ends there.

### `mode` is stored, not derived

`PersonaInstanceStore.open_chat` writes `instance.mode = "chat"` and
`clear_chat_session_binding` reverts the last unbind to `"configured"`.
`current_task_id` stays a stored model field, always `None` on a live row, and is
off the wire since RT-TASK-BOUND-WIRE-PRUNE (2026-11-02; contract 54 KEPT).

## The agent graph — enforcement-free

The graph is an **authored map that sets one field**. The console sends the
whole document to `runtime.flow.apply` with a revision precondition. Hermes
stores the layout verbatim. `FlowGraphDoc` binds each node to an optional
instance and lists its edges in order. The map can steer existing instances
without creating them or changing their goals. See the [revision 18 wire
contract](03-transport-and-wire.md#agent-flow-at-rpc-revision-18).

**Graph identity is the owner instance's id** (`graph_id: runtime:<owner>`).
Each map controls only its owner's outbound edges. A save takes the realm
writer, then the chart lock, then the steering lock for each child. A realm
pull holds the same chart lock from comparison through adoption. Steering
travels separately through the persona-instance sync family.

How the launcher renders and clicks that map is launcher truth, not this doc's.

`PersonaInstance.steered_by` stores the ordered set of parents. In
`agents/identity/persona_assignments/steering.py`, `toggle_steering_owner`
reads the current parents under the steering lock, toggles one owner and
preserves the rest. Removing the last chart edge uses `clear_parents` so
the child keeps its goal and task.
`PersonaInstance.spawned_by` is PROVENANCE, not steering: two live writers
outside the store stamp it with a principal — `agent_create` sets `"operator"`,
and `_maybe_stamp_spawned_by` (`hermes_cli/harness_parts/persona/chat_coordinator.py`) stamps `coordinator_id or
"operator"`. Steering itself admits only instance-shaped tokens — read-side
filters apply `looks_like_persona_instance_id` (`agent_runtime/vocabulary/persona_records.py`) so a principal such as
"operator" is provenance, never a parent, which is what keeps the historical
"steered by operator" phantom edge unrepresentable in the graph.

An archived drawing goes under `flow_graphs_stale/` (`FlowGraphStore.archive_locked` in `flow_charts/flow_graph.py`).
The last revision survives archival so an editor holding an old revision
cannot overwrite a recreated chart.

What the graph does *not* do: schedule, gate, or execute. It feeds the agent's
`## Runtime Situation` block, whose declared field roster
(`agent_runtime/turn_context/hud/fields.py` `HUD_FIELDS`) is `preview · scope · lane · mission ·
roster · steering · installs` plus two volatile rows (`turn_budget`, capability).
Steering is the one block always emitted, because an explicit empty block is
the honest "standalone" answer (`agent_runtime/turn_context/hud/hud.py` `_steering_block`).

## Realms and workspaces

`Realm` is the sync and publish boundary; `Workspace`
(`agent_runtime/vocabulary/place_records.py`) is the scene and roster boundary. A realm holds
`workspace_ids` plus a `deleted_workspace_ids` resurrection-guard ledger that
travels with it, so a member holding a stale local copy neither republishes nor
re-adopts a deleted workspace. (A realm skill needs no such ledger: it lives in the
realm's skills folder, and git carries its delete — see [Skills](#skills).)

Realms own which agents publish: `agent_publish_mode` (`workspace` | `selected`), with
personas required by a roster or an Office placement pinned regardless, so a
pulled workspace can never point at an absent persona definition. Stores:
`WorkspaceStore` (`store/workspaces.py`), `RealmStore` (`store/realms.py`); active pointers are
single files (`store/locations.py::active_workspace_path` / `active_realm_path`).
Server-bound realms authorize every sync action against the Eternia backend and
**fail closed** (`agent_runtime/realm_membership/realm_membership.py`) — which half of which verb that
gates is [Realm sync](#realm-sync) below.

Workspace scoping is its own authority, and it governs **advertising and
bare-persona resolution only** (`agent_runtime/agents/workspace_scope.py`):

- `workspace_id` of `None` on an instance means runtime-global — visible and
  addressable in every workspace.
- A non-`None` pointer is a "belongs to THIS workspace" claim.
- A scope of `None` (no active workspace) degrades to unscoped rather than
  hiding the roster.
- `exclude_held_copies` hides unplaced private instances from bare-persona
  resolution. The local handle still reaches them.
- A bare persona id with no instance in reach is placed (the operator's own open
  or send: reuse idle, else place in the Default workspace) or refused
  `no_instance_in_scope` (an agent's send), never sent to a hidden copy.

Explicit `personainst_*` targeting stays legal cross-workspace, and identity
lookups always read the full unfiltered roster — a steering edge into another
workspace is a real graph fact even when it is not addressable.

`workspace_admin/workspace_template.py` copies authored **structure** between workspaces (office
taxonomy and placements);
history is never copied.

## Realm sync

The sync LANE, split out of § Realms and workspaces on 2026-09-03 (operator
ruling). That section defines the entities and the ledgers as DATA; this one
owns what publish and pull do with them. The subsystem had outgrown being a
subsection of two other documents — the office half is in
[06 — Office and board](06-office-and-board.md) § "The pull's adopt arms" and
§ "The parity warnings the office raises", which are facts about that
family rather than about the lane, and the transport is in
[03 — Transport and wire](03-transport-and-wire.md).

### The realm ledgers on a pull

**A `deleted_workspace_ids` entry means "gone from THIS realm", not "gone"**
(RT-WORKSPACE-MOVE-OUT-OF-SERVER-REALM). `runtime.workspace.move_realm` out of ANY
realm — server-bound or local — writes the same entry a delete does, and the
workspace lives on under its new realm. A local realm needs it too: it reaches
the player's other machines through the personal repo
(RT-WORKSPACE-MOVE-OUT-OF-PERSONAL-REPO-REALM). A realm that turned local at a
leave is NOT bound again by a re-join (RT-REJOIN-PULLS-THE-SERVER-REALM-FRESH):
its re-key gives a workspace moved out of it while local an id of its own and
clears the local copy's ledger, and the server's realm comes back fresh with the
team's copy under the team's id. So a pull of a realm leaves alone any local workspace
whose `realm_id` names ANOTHER realm: `_apply_workspace_tombstones` does not
delete it, and the generic overwrite loop does not write an older copy of it
that a member who had not heard of the move published into the realm's subtree
(`_workspaces_moved_out`, `realm_sync/pull_overwrite.py` — it reads the MERGED ledger, so
the order of the realm record and the workspace file in the loop does not
matter). A workspace this machine holds under the pulled realm, or does not
hold, is handled as before: written, then removed by the tombstone applier.

**One workspace, one realm, after every pull**
(RT-WORKSPACE-RESTORED-IN-SOURCE-AFTER-A-MOVE-SITS-IN-TWO-REALMS). When the loop
does write a workspace this machine held under another realm — the entry was
lifted (another member restored it there after the move), or it was moved there
— `_leave_realms_a_pull_rehomed_from` writes the leave into the realm that held
it here, so that realm stops listing and publishing it. And the pulled realm
record never lists an id its merged delete ledger names (`_pulled_artifact_bytes`
filters `workspace_ids`): a peer who had not heard of the leave may still list it.

**A workspace or realm record changed here is merged, not overwritten**
(RT-A-TEAM-PULL-PUTS-BACK-A-WORKSPACE-OR-REALM-CHANGED-HERE, review w1118a.50 D7).
Before the loop writes a workspace or realm record, `realm_sync/record_merge.py`
merges it field by field against the copy this machine last published or adopted
(`record_baseline.json` under the realm's sync state; never synced): a field changed
only here is kept and published next, one changed only by the team is taken, one
both changed is HELD — the local value stays, both values are parked in
`record_conflicts/`, the publish ships the team's value (`keep_team_fields`), and
A reviewed `realm sync resolve --family record` with the held key and revision ends it.
`updated_at` takes the newer stamp; the realm's ledgers, `archived` and authority
fields keep the reconciliation below, and its `workspace_ids` merge as a list. A
record with no baseline yet is adopted as the team has it.

**The delete ledger and the workspace lifts are UNIONED on pull, not adopted** (RD-11).
`_UNIONED_REALM_LEDGERS` (`realm_sync/ledgers.py`) names `workspace_lifts` and `deleted_workspace_ids` and
`_pulled_artifact_bytes` merges each by its own rule — newest-transition-wins for lifts,
set-union for `deleted_workspace_ids` minus live lifts — so
a concurrent publish cannot drop a delete another member recorded. It is
not gated on `server_id`: a local-only realm with a sync repo loses a guard
entry the same way. Every OTHER realm field is last-writer-wins realm truth — except `archived`, which is this machine's flag
and never travels (RT-REALM-ARCHIVE-RESTORE): a pull keeps the local value
whatever the repo says (a first pull lands the realm live), and an archived
realm publishes its record with the flag off (`_published_realm_record`,
`realm_sync/artifacts.py`).

### Authorization, and the half it gates

**"Fail closed" is per-HALF for the READ verb.** `publish` and
`pull` refuse whole — every byte they touch is a realm-wide assertion, and
no half of either is a denied member's to run. `realm_sync_status` is the
exception: the authorization gates the REMOTE half only (the clone, the fetch,
and therefore the freshness of `ahead`/`behind`), and a denial rides the same
additive honesty pair an unreachable remote already rides: `remote_checked: false`
with the typed code (`sync_auth_failed`, `role_insufficient`, …) in
`remote_check_error`. No new key, because from the launcher's side "hermes could
not reach the remote" and "hermes was not allowed to" are one fact — what follows
is the last known LOCAL picture. The FLOOR is
deliberate: a member who has never cloned this realm has no local repo to read,
and the only way to get one is the clone just refused, so the verb still raises
and attempts no network call on the way there.

### Local drift, and the two exits from it

**Unpublished local drift has two exits, Publish and revert.** Pull deliberately never clobbers local state.
`office_store_drift` (`realm_sync/drift_counts.py`) counts per-item rows (`StoreDriftItem`: family, container,
item_key, kind — `realm_sync/drift_items.py`, walked in `realm_sync/drift.py`) and the counts are DERIVED from
those rows; `store_drift.items` is additive beside
them. `hermes harness realm sync revert <realm> [--item FAMILY:CONTAINER:KEY]…
[--all] [--dry-run]` (`hermes_cli/harness_parts/parser/scope.py::_add_realm_sync_verbs`, `agent_runtime/realm_revert/realm_revert.py`)
realigns those exact rows to the last-pulled upstream already on disk:
`--yes`-gated like publish/resolve because it is destructive of LOCAL state,
archive-never-delete so it is recoverable, and **local-only** — no git, no
network, no `--credential-file`, and it never mints a realm-visible tombstone.

### Realm skills and conflicts

The realm clone holds the live skill packages. Git owns their conflicts, and an uncommitted package
appears in drift. A `skill::<slug>` selector belongs to revert. The only actionable holds in
revision 14 are workspace or realm record fields and profile files. Their reviewed keys, revisions
and offers come from Hermes. See [Realms on the wire](03-transport-and-wire.md#realms-at-revision-14).

### The persona-definition lane: one authority (2026-09-28)

- **The resolved record is the only authority.** Publish, pull, drift and revert
  all compare the SAME local body — `persona_config_projection.local_persona_bodies`,
  the resolved record (`ensure_persisted_personas`, store over config) projected
  through the allowlist plus the config-only keys — against
  `read_persona_config_baseline`.
- **Adopt writes where resolution reads** (`adopt_persona_def`, the pull's and the
  revert's one door): record-backed keys through `AgentStore.save`, config-only
  keys (`chat_lane_restore_toolsets`, `skills_remove`) to config; a persona with
  no store row keeps the key-wise config write.
- **Drift family** `persona_definition`, container EMPTY, `item_key` = persona id,
  counts `store_drift.personas = {personas_changed, personas_added}`, scoped by
  `realm_sync.artifacts.published_realm_persona_ids` (the publish's own set). No
  `removed` kind: a de-selected persona and a gone one cannot be told apart, and
  the only revert would mint a record.
- **Revert** `--item persona_definition::<id>` adopts the last-pulled body into
  the record; an `added` row with no upstream is `refused_no_upstream` — a revert
  never deletes a persona. Publish records the projection hashes, which clears
  the drift. Pinned by `tests/agent_runtime/test_persona_def_one_authority.py`.

### The instance-replication lane

**A pull that delivers a desk delivers the AGENT behind it.** The lane is one more family applier:

- **The projection.** `agent_runtime/realm_families/persona_instance_sync/` splits the
  32-field `PersonaInstance` record into three disjoint sets whose union is every
  dataclass field — `PERSONA_INSTANCE_ALLOWED_KEYS` (14, travels),
  `PERSONA_INSTANCE_DERIVED_KEYS` (6, re-derived by the mint), and
  `PERSONA_INSTANCE_LOCAL_ONLY_KEYS` (12, neither) — because "does this leave the
  machine" and "is this re-derived on arrival" are different questions about one
  field and both have to be answerable. A test asserts the partition is TOTAL
  over `dataclasses.fields(PersonaInstance)`, so a field added tomorrow cannot
  compile green unclassified. The 14 publish as `store/persona_instances.yaml`
  (`kind: realm_persona_instances`), synthesized in the SAME gated walk that
  already resolves persona ids — `OfficePublishScan` grew `instance_ids` rather
  than a second `glob`, because a refusal gate cannot speak for a walk it did not
  take. Pruned to the ids the published desks reference; no artifact at all when
  a realm has no instance-backed desks.
- **The seam.** `apply_persona_instance_pull` runs AFTER
  `apply_profile_artifact_pull` and BEFORE `_apply_workspace_tombstones`. After,
  because the mint reads the pulled persona definition to derive `role` and
  `profile_id` and a mint from a definition that has not landed builds the wrong
  agent; before, so a replica is never minted into a workspace the same pull is
  about to archive.
- **The mint is a STORE DOOR, never a file write.**
  `PersonaInstanceStore.replicate_instance` — the local
  derivations and the event are store-level facts, and
  an applier writing `persona_instances/` directly would lose both. The receipt is a
  THIRD intent class: not authored (nobody clicked here) and not diagnostic (this
  is a peer's authored fact arriving), so it is `persona_instance.replicated`
  with `source: "realm_sync"` — reusing `persona_instance.created` would make one
  pull read as N local creates in the log an operator greps.
- **The baseline is keyed off the REMOTE hash**, in its own sidecar
  (`paths.persona_instance_baseline_path`), through the shared
  `classify_three_way_pull`. That is what makes a fresh replica read as
  baseline-aligned rather than as unpublished local drift — without it the very
  next `realm sync status` offers to revert correct state. HOLD never clobbers,
  and an instance simply missing from the projection is `upstream_absent`, never
  a delete: absence is short-answer-shaped and this subsystem has already paid
  for inferring deletion from a short answer.
- **A dropped steering edge HEALS itself, since 2026-09-02.** Phase two drops an
  edge whose parent is absent here (refused, unpublished, or canonical) and
  accounts it on `steering_dropped`. Re-running phase two for `kept_local` rows is
  REFUSED: it would clobber an operator's own re-steer. What heals the edge is a durable record of the drop —
  `paths.persona_instance_dropped_steering_path`, `{instance_id: {parents,
  remote_hash}}`, never synced and never published — plus one discriminator,
  `_healable_dropped_parents`: the row re-enters phase two only when the realm
  has not moved the body since the drop AND the local body is still EXACTLY
  "remote minus the dropped edge". An operator re-steer differs somewhere the
  dropped edge cannot account for and is left alone. The ledger is REBUILT by
  the pass that ran phase two rather than merged, so a healed edge, a HELD row
  and a row the realm stopped carrying all clear themselves with no expiry rule;
  the two arms that return before phase two (an older peer's absent projection,
  an unreadable one) deliberately do not write it. Only `parent_absent` is
  recorded — a self edge and a cycle are refusals of the remote GRAPH and no
  arriving parent can repair them. The ack gains one additive list,
  `steering_healed: [{key, parent}]`, and a healed row is counted in `adopted`
  because a travelling field did move forward onto an existing row.
- **Drift and revert reach these rows.** `SyncFamily.PERSONA_INSTANCE`
  (`realm_kit/families.py`) with counts `store_drift.persona_instances` additive
  beside `office`, items keyed `{family, container=workspace_id,
  item_key=instance_id, kind}`, and the revert selector
  `persona_instance:<workspace_id>:<instance_id>`. `classify_revert` needed the
  family's transition rows and no new table — it was already total over
  family × kind. The revert routes through the FAMILY's admission door, not just
  the shared scan, or a revert would admit a body its own pull would refuse.

Scope is placement-backed rows only. Publish omits machine-local agents
(`skipped_local` in direct projections). Pull refuses a reserved channel id
(`canonical_channel_not_replicable`) to prevent collisions with private channels. The ack is
`result["persona_instance_sync"]`, emitted unconditionally with
`source: "projection" | "unreadable" | null` — an omitted key cannot tell an
older PEER apart from an older local hermes, and the launcher has to tell them
apart.

**And the CANVAS travels with the agent**: *nodes,
layout and non-owner edges travel in the same sync the steering already rides.*
`agent_runtime/realm_families/flow_graph_sync.py` is its projection, built on the
instance family's pattern:

- **What travels** is `nodes[]` (`id`, `x`, `y`, `agent` — the `x`/`y` ARE the
  ruling's layout) and `edges[]` (`from`, `to`) **in the order they were
  drawn**, because edge order is fan-in priority. Non-owner edges travel by the
  ruling: they are the local context the operator drew, and ingest reports them
  without applying them exactly as it does for a locally authored canvas.
  `viewport` does NOT travel — the launcher's own contract calls it a view
  preference, never a steering fact — nor do the store envelope's `updated_at` /
  `requested_by`, nor any unknown key at document, node or edge level. Every one
  of those is dropped WITH ACCOUNTING on the publish row; an unaccounted drop is
  the same silence the lane exists to close
  (`tests/agent_runtime/test_flow_graph_sync.py`).
- **Publish** resolves canvases for exactly `office_scan.instance_ids` — the
  same list the instance projection is pruned to, never a second enumeration —
  and appends `store/flow_graphs.yaml` (`kind: realm_flow_graphs`) only when
  the projection is non-empty, so a realm that never drew one publishes exactly
  what it published before (`tests/agent_runtime/test_flow_graph_publish.py`).
- **Pull is adopt-or-hold at WHOLE-DOCUMENT granularity.** Three-way merge on
  node positions has no natural resolution, so `classify_three_way_pull` decides
  and `CONFLICT` is a loud hold with the remote drawing parked in a sidecar
  (`realm_kit/realm_locations.py::flow_graph_conflict_path`) — never a merge, never last-write-wins.
  Adoption goes through `FlowGraphStore.set_doc`, so a pulled canvas passes
  `parse_flow_graph_doc` like every authored one. A canvas the realm stopped
  carrying is `upstream_absent`, never deleted. A node bound to an
  instance that did not travel is written WHOLE and reported as
  `unbound_node_agents` — the instance may arrive on the next pull, and dropping
  the node would silently edit the operator's drawing
  (`tests/agent_runtime/test_flow_graph_sync_pull.py`).
- **The boundary, and the first thing to check in a review:** the canvas pull
  does NOT rewrite steering. Steering
  already travels on `steered_by` in the instance family, and running ingest here would let a
  pulled drawing rewrite a peer's instance records.
- **Ordering.** The canvas lane runs immediately AFTER the mint door, pinned by
  a test rather than by a comment
  (`tests/agent_runtime/test_flow_graph_pull_order.py`).
- **Accounting.** `result["flow_graph_sync"]` on a pull ack (emitted
  unconditionally, `source: "projection" | "unreadable" | null`, same skew
  argument as the instance row) and a top-level `flow_graphs` key on
  `realm_sync_status` — `{publishable, unpublished, held, unreadable}`
  (`tests/agent_runtime/test_flow_graph_status.py`).
- **Revert.** The canvas is also a
  `store_drift` family (`flow_graph`, counts `canvases_added` /
  `canvases_changed` / `canvases_removed`), so an unpublished drawing lights
  `unpublished_changes` and is addressable as
  `flow_graph:<owner instance id>:<graph id>`. The arm writes through the pull's own doors —
  `set_doc` for adopt and restore, `archive` into `flow_graphs_stale/` for a local-only
  drawing, and `parse_flow_graph_doc` as the only admission door. It is ordered LAST, after the agents its
  nodes bind (`tests/agent_runtime/test_realm_revert.py`).
- **The container of a canvas drift row is the OWNER INSTANCE id**, not the
  workspace: graph identity is derived from it, so it is never blank, where a
  workspace would have gone blank on exactly the `removed` rows (the desk is
  gone; its workspace cannot be looked up).
- **A blank container is a legal selector**
  (`parse_item_spec`, `agent_runtime/realm_revert/realm_revert.py`). The persona-instance
  family cannot derive a container the way the canvas family does — an instance
  id says nothing about the workspace that held it — so a baselined agent with
  no live record reports `container=""`, and `FAMILY::KEY` is that row's own
  `spec` echoed back. It is not a wildcard: selection stays an exact match
  against the derived drift set, so the blank form reaches only a row that
  itself reported a blank. The family and the key are still required
  (`tests/agent_runtime/test_persona_instance_drift.py`).

## Skills

### An agent's skill list holds pointers, not copies (RULED 2026-12-11)

The owner's ruling (2026-12-11, in chat), worked as `RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES`
in `Harness_Brain/20 — Active Initiatives/runtime-queue.md`:

- An agent's skill list holds POINTERS, not copies: `local/<skill>` points into the machine's
  own shared skills folder; `realm/<realm>/<skill>` points into that realm's synced git folder
  on the machine.
- A realm owns what sits in its folder. Pulling a realm updates its folder, so every agent
  pointing there gets the new version. Editing a realm skill edits it in the realm folder;
  publishing commits and pushes it (git's conflict handling applies). Sharing a local skill into
  a realm moves its folder into the realm folder and repoints its pointers.
- No automatic realm grant (owner: "that way its i but consistent"): a skill reaches an agent
  only through an explicit pointer on a persona, an agent or a workspace.
- Two skills with one name stop colliding because each pointer names where its skill lives.

A realm's skills folder (`realm_sync.realm_skills_dir`, `<clone>/realms/<realm>/skills/`)
is their home. Publish commits what git reports changed there (deletions included) after the secret scan;
a pull's merge updates it in place; a skill's drift row is git's uncommitted change under its folder, and
revert writes the folder back from the clone's `HEAD` (or a version). Deleting a realm skill is deleting its
folder and publishing.

A realm skill is reached in its realm's folder by a `realm/<realm>/<skill>`
pointer; `skills.pointers.resolve_skill_pointer` answers `refused` for a realm package the realm-sync admission
scan (`sync_admission.refuse_package`) refuses, memoized by its content hash. The clone's `.git/info/exclude`
(`realm_sync.sync_repo._ensure_skill_folder_excludes`) keeps dot-prefixed and `EXCLUDED_SKILL_DIRS` names in a realm's
skills folder out of every publish and out of the skill drift.

`docs/agent-runtime-harness/harness-skills/` is **installed source and stays
live in place**. It is the repo-side origin
(`agent_runtime/skills/install.py::harness_skill_source_root`);
`harness install-harness-skills` (`hermes_cli/harness_parts/init_commands.py::_cmd_install_harness_skills`) copies each
package to the single shared canonical root, `get_shared_skills_dir()` —
root-relative, not per-profile, so every persona references one copy and realm
sync publishes it (`agent_runtime/skills/install.py::harness_skill_destination`). Never edit the installed copy.

The directories present match `CANONICAL_SHARED_SKILL_IDS`
(`agent_runtime/install_roots/profile_home.py`); read the constant for the list.

**The two copies are joined by `install-harness-skills` and by nothing else,
and the join runs at the moments a machine ACQUIRES drift.** A turn loads the
INSTALLED package — for a canonical id the resolver rejects every other
candidate (`skills/resolution.py::_skill_resolution_status` → `invalid_source` for any
`source_kind` but `shared_core`) — so a commit that edits the repo copy changes
the documentation and changes nothing an agent reads.
So the check runs where the guarantee lives, on the machine:
`scripts/verify_harness_skill_install.py` installs every canonical package and
then fails if `harness_skill_hash_mismatches` is non-empty (`--check` verifies
without writing). The runtime reports the same divergence passively as the
`skill_hash_mismatch` readiness code (`agent_runtime/agent_readiness/profile_readiness.py`),
which is where to look when a persona is behaving like an older version of its
own skill.

**The same gate now measures SIZE, because two identical copies do not settle
how big they are.** A `load_policy: required_preload` package has its whole `SKILL.md` body pasted into the chat
of every persona that lists
it (`mission_chat_skill_preload.py::_resolve_skill_preload` →
`skill_commands.py::build_preloaded_skills_prompt` →
`skill_commands.py::_build_skill_message`, which appends `content.strip()`
verbatim). Its LENGTH is therefore a standing cost, and hashes are
indifferent to length.
`skills/install.py::SKILL_SIZE_CEILINGS` is that
measurement: one declared byte budget per canonical id, today's size rounded up
with its headroom and a one-line reason, read by
`skills/install.py::harness_skill_size_overages` and failed by
`verify_harness_skill_install.py::main` in the same verdict as the hash lane.
**A canonical id with no entry fails** — unmeasured is not the same as within
budget. Only `SKILL.md` counts: a package's `references/` are named by PATH in
the turn and fetched with `skill_view` on demand, so pricing their bytes here
would charge for context no turn carries and push authors to inline them, which
is backwards. Raising a ceiling is a one-line diff in the same change as the
growth; deleting a paragraph is the other answer and usually the better one.
The budget is deliberately NOT on the serve-boot path — a boot repairs drift it
did not cause and must not be blocked by an authoring decision the producer
owns.

**Four triggers run the join, and the trigger set is the whole design**
(operator ruling 2026-08-30; `archive/skill-install-trigger-relocation.md`):

| Trigger | Where | Covers |
|---|---|---|
| explicit CLI | `harness install-harness-skills` | manual only |
| realm-sync pull | `agent_runtime/realm_sync/pull.py` `pull_realm_sync` (`install_results`) | realm members, on realm pull |
| `git pull` | `.githooks/post-merge` → the verify script | a consumer's merge pull |
| `harness serve` boot | `agent_runtime/serve_process/boot.py` `install_harness_skills_at_boot` | every boot, every pull shape |

The first three fire when a machine PUBLISHES or explicitly syncs. Boot is the
one that fires when a machine merely *consumes*, and it is the only site with an unambiguous home — the
verify script's exit-2 refuse-to-guess ladder exists because a git hook
inherits an arbitrary shell, whereas serve was spawned with `HERMES_HOME`
pinned. **One command per clone arms the hook** — `git config core.hooksPath
.githooks`, which git shares across every worktree of that clone — and it does
not cover `git pull --rebase`, which fires no post-merge; serve boot does.

`agent_runtime/skills/external_links.py` links the shared root into other harnesses on the
machine (Claude Code, Codex), idempotently and non-destructively.

## Persona identity

Identity is layered, and each layer has an owner. The Mission Control chat
system message is composed by `mission_chat_surface_message`
(`turn_run/persona_runtime.py::mission_chat_surface_message`) in this order:

1. **Runtime identity** — a first-person block naming the selected persona and
   making self-relay impossible (`mission_chat_prompts.py::mission_chat_identity_prompt`).
2. **Profile SOUL** — the profile-owned durable character and voice.
3. **Operator-channel rules** — tool, permission, clarification and
   anti-fabrication behaviour, always applied. It also carries the one standing
   routing posture the channel owns: **character / sprite-sheet authoring is a
   delegation.** An authoring ask goes by `agent_chat_send` to the teammate who
   carries the charsheet authoring skill — selected by capability from the HUD
   roster, never by a memorized instance id — and their `MEDIA:` /
   `CHARSHEET-QA:` lines are relayed verbatim; a persona that already holds the
   skill is exempt and does the work itself. Owner ruling R-1 = option **1b**,
   delegation, NOT "assign the skill to the supervisor"
   ([archive/charsheet-turn-efficiency-2026-08-29.md](archive/charsheet-turn-efficiency-2026-08-29.md)).
4. Optional workspace `AGENTS.md`, behind a fixed preamble that states the
   boundary: a repo doc describes the repo and never redefines how this channel
   handles confirmation (`mission_chat_prompts.py::MISSION_CHAT_WORKSPACE_AGENTS_PREAMBLE`).
5. Optional operator per-session surface prompt.

SOUL resolution defaults to `profiles/<hermes_profile>/SOUL.md` with **no
fallthrough**: on a miss a bare `SOUL.md` must never resolve to the operator
profile's SOUL, which is the persona-identity-leak class
(`mission_chat_prompts.py::mission_chat_soul_overlay`). Profile memory and core context
files are persona-declared opt-ins. That whole string is
**byte-stable for the life of a conversation** by invariant, because the
transport keys its cross-turn prompt cache on `sha256(instructions + tools)`;
anything per-turn volatile — the Runtime Situation HUD, the required-skill
preload — rides the turn's own note beside the message instead
(`agent_runtime/turn_context/authority_given.py`).

That string is one layer of the full prompt, not the whole of it. The chat lane
hands it to the agent loop as `system_message`, and the loop's
`agent/system_prompt.py::build_system_prompt_parts` places it in three ordered
cache tiers: **stable** first (the Hermes core — identity, the help and tool
guidance, the coding brief), then **context** (this `system_message`, then the
project context files when the persona opts into them), then **volatile** (the
skills index, then profile memory and USER.md — only when
`include_profile_memory` is set, `persona_runtime.py` passes
`skip_memory=not include_profile_memory` — then the profile line, the timestamp
and the runtime environment block). Conversation history is not a prompt layer
at all: it rides the request as the native `conversation_history` messages.

Visual identity is a separate live lane: `agent_runtime/characters/charsheet/` generates
directional character sheets behind `hermes harness` verbs
(`agent_runtime/characters/verbs/`), and a placement carries its sprite as
`OfficeItem.pet_slug`. Since 2026-08-31 the interactive
per-verb lane has a one-shot sibling: `harness characters auto`
(`agent_runtime/characters/verbs/auto.py::_cmd_characters_auto`, shipped `2321a2a9c3`,
plan stamped a ledger at `8e0617a458`) drives turnaround → approve → generate →
compose → install in ONE process, printing a receipt line per stage. It is for
an operator's explicit "drive it all the way" ask and nothing else, because it
auto-approves the turnaround — the last moment a reference can change. It never
overrides a handedness refusal (there is no `--accept-handedness` on it), it
writes the same per-attempt history the interactive verbs write so `reopen`
repair and the QA crops behave identically, and it RESUMES rather than restarts:
a stage whose work already exists is skipped with the reason on its summary
line.

**One provider door, and a declared way to close it (RL-26, 2026-09-06).** Every
generation in the charsheet package funnels through
`agent_runtime/characters/charsheet/pipeline/provider.py::_generate_image` — nothing else there talks to a
provider — unless the caller hands the pipeline another `draw`. The draft asks which, once per generation,
through `agent_runtime/characters/charsheet/fake_draftsman.py::DraftsmanSeam.resolve`; the pipeline does
not import the fake. Unset, the provider draws and the
behaviour is what it has always been. Set to exactly `fake`, the environment
variable `HERMES_CHARSHEET_DRAFTSMAN` binds it instead to the deterministic
Pillow draftsman in `agent_runtime/characters/charsheet/fake_draftsman.py` (`FakeDraftsman`), which
reads the built prompt for what to draw and answers the same bytes for the same
request. Any other value is IGNORED — the real door stands — with one stderr
line per distinct value per process; there is no CLI flag and no config key, on
purpose, because the point of the seam is reach: an environment variable is
armable by whatever process SPAWNS the runtime, which a monkeypatch is not.

That reach is the whole reason it exists: a sandboxed `harness serve` can run a
`characters turnaround|rows|auto` batch to completion without spending money. It is also VISIBLE rather than silent: while it is armed, every
`characters` verb's `--json` result carries `"draftsman": "fake"`
(`agent_runtime/characters/verbs/payloads.py::_characters_draftsman`, applied in `_characters_emit`
and `_characters_error`). The key is absent — never `"real"` — on the provider
door, so an existing reader sees byte-identical output on the path it has always
taken, a sandbox that forgot to arm the seam reads as a paid run rather than a
silent one, and a field run that armed it by accident says so on every row it
writes.

## Invariants

- **One template, one Library card; instances are never rendered as templates.**
  Level multiplicity is a feature; Library dedupe is a different surface.
- **A persona-instance id is derived, never invented** — placement-derived from
  the scene `itemId`, or named from the create key (the hidden-copy id
  `personainst_<persona>` is not minted, a profile's own channel aside). Never a per-call
  UUID: level multiplicity is attributed rather than orphaned.
- **The chat root is independent of everything else on the row.** Opening
  another chat must not cancel or rebind other work
  (`PersonaInstanceStore.open_chat`'s docstring), and a bind is refused for a
  sibling-steal or a retired instance (`PersonaInstanceStore.assert_bindable`).
- **A chat pointer is never stored before its transcript exists**
  (`chat_binding.durable_chat_root`). The ordering is structural — the pointer
  cannot be bound without the durability call having returned.
- **Graph ingest never creates, starts, or deletes an instance**
  (`flow_charts/flow_graph.py`). A map states who steers whom, and only its own owner's
  edges, so two leads' maps compose into fan-in instead of fighting.
- **Only an instance can be a steering parent**. A principal is
  provenance, not a parent.
- **Archive, never delete** — office actors, persona-instance rows,
  flow graphs and displaced skill packages move aside and leave a
  resurrection-guard id in a bounded ledger. Deletion loses the evidence that a
  pulled remote copy is stale.
- **Personas and profiles are data.** No code declares a persona, a role
  ceiling, or an MCP admission floor. An unknown role stays active by default.
- **Advertising is scoped; identity is not.** Workspace scope narrows who an
  agent may be offered and who a bare persona id resolves to — never who
  something *is*.
- **Volatile facts never enter the system prompt.** They ride the user turn, or
  the ~13K-token stable prefix is re-billed every turn.
- **An idempotency receipt stores the KEY OF the row, never a picture of it.**
  A replay re-reads and rebuilds; where it cannot, it says so rather than
  presenting the recording as current. `agent_create`
  re-reads through `_live_actor` and stamps `actor_fresh: false`
when it cannot.
  The exclusion list on a re-reading builder is itself a claim, and it has to be
  audited field by field rather than block by block.

## Open rows

Each links to a `planned/` file carrying its evidence and the gate to open it.

- Deferred by design — **no node taxonomy, no sub-graph expansion**; the Node
  Charter's four questions are unanswered for every candidate →
  [archive/graph-node-taxonomy-and-subgraphs.md](archive/graph-node-taxonomy-and-subgraphs.md) (parked 2026-10-27)
