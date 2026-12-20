# 06 — The office surface: how Mission Control's level writes and reads scene state

The Mission Office is the canvas where a drag is a write and a palette drop mints
an agent. (This line read "where a persona placement is a desk" until
2026-09-18; it never was — a placement is a `kind: "agent"` item — and a desk is
now unambiguously furniture nobody owns.) This doc is the CURRENT truth of that
surface: which verbs the level may call, how a write comes back as a fold instead
of a 5-second rebuild, and what the operator sees between letting go of a chip and
the runtime agreeing the actor exists. Every claim below was re-checked against
code, receipts, or the live diag log on 2026-08-22 — anything that could not be
is named as unconfirmed where it is cited, and anything not yet built
lives in `planned/`, not here. The goal/task mission lane was removed 2026-07-30
and appears nowhere on this surface.

---

## The write verbs — the level's mutations, one RPC lane

Every office mutation is one of these verbs, and all of them are registered
JSON-RPC methods on the serve child today (`agent_runtime/serve/rpc/serve_rpc/`,
`@method(...)`):

| Gesture | Method | Handler (all in `agent_runtime/serve/rpc/serve_rpc/`) | Ack |
|---|---|---|---|
| place / move | `runtime.office.upsert` | `_runtime_office_upsert` | `{actor_key, revision}` |
| delete | `runtime.office.remove` | `_runtime_office_remove` | `{actor_key, revision, state}` |
| folder taxonomy | `runtime.office.surface.update` | `_runtime_office_surface_update` | `{workspace_id, folders, revision}` |
| realm-sync resolve | `runtime.office.resolve_conflict` | `_runtime_office_resolve_conflict` | `{actor_key, take, state, revision?}` |
| create a NEW agent (its own persona + profile, then roster row + chat root + actor) | `runtime.agent.create` | `_runtime_agent_create` | `{persona_instance_id, persona_id, profile_id, actor_key, revision, position, actor, actor_fresh, skills, skills_fresh, phases, …}` |
| place an EXISTING agent (one more instance of its persona + chat root + actor; no persona or profile minted — owner 2026-11-19) | `runtime.agent.place` | `_runtime_agent_place` | the same as `runtime.agent.create`; `persona_id` is the agent placed |
| retire an agent (row + every actor bound to it) | `runtime.agent.retire` | `_runtime_agent_retire` | `{persona_instance_id, archive_path, archived_actor_keys, office_archive_failures, already_retired, correlation_id?, retire_receipt_path? \| first_attempt?, …}` |
| delete an agent COPY you made (every instance retired, chats kept; definition archived; its own profile archived unless another agent uses it — RT-AN-INDEPENDENT-COPY-CANNOT-BE-DELETED) | `runtime.agent.delete` | `_runtime_agent_delete` | `{persona_id, agent_name, profile, retired_instances, definition_archive, profile_archive, profile_kept, profile_used_by, chats_kept, already_deleted}`; refusals `persona_not_found`, `shipped_agent`, `not_a_copy`, `held_by_realm` (`realm_id`, `held_by`), `instance_active`, `instances_unreadable`, `invalid_params` |

**A new agent is named by its maker; a seat is labelled by the runtime**
(review w1118a.41 D8; Eternia `Launcher_Brain/20 — Active Initiatives/bundled-agents-stay-one-agent-design.md` § 4).
`runtime.agent.create` with no (or a blank) `display_name` is refused -32602
`{reason: agent_name_required, rolled_back: true}` before anything is written,
and a name any agent of the install already has (case and spacing ignored, shipped
agents included) is refused 4090 `{reason: agent_name_taken, name, placement_id,
phase: "instance", rolled_back: true}`, checked under the same lock
`runtime.agent.duplicate` names under. The runtime never invents a numbered name
for an agent. `runtime.agent.place` keeps the seat label when it is sent no name:
the agent's name, then "Neko Mission Lead · 2", "· 3" — the first number none of
that agent's placed instances wears, counted across every workspace (owner
2026-11-19, `agent_create.display_name.numbered_instance_name`).

**Handlers are named, never `file:line`, and the reason is this table's own
history.** The retire row carried a `serve_rpc.py` line number (2055) from the day S5 landed it,
and by the time S10 read it back the function was at line 2079 — four days, one
intervening slice, and the citation went on reading as verified (invariant 13).
S8b had already had to strip that one number by hand; this change strips the
other five for the same reason rather than waiting for each to rot in turn.
`@method(...)` is the only registration site, so a symbol is grep-findable and a
line number is a guess about who edited above it.

`runtime.agent.create` resolves the canonical workspace record, not the
existence of a previously rendered office. A valid cold workspace can create
its first agent without opening Mission Control; the existing locked placement
writer creates the default surface. A missing workspace still refuses before
reservation or roster writes, including when an orphaned scene file survives.
Live and regression evidence: [cold workspace creation](evidence/cold-workspace-agent-create-2026-11-13/README.md).

The last two are the only ones whose write crosses BOTH stores — the roster and
the office — and they are each other's inverse. The four above them are office-only
and remain the verbs for what a placement verb cannot reach: an authored desk, a
class-keyed actor, a folder taxonomy, a realm-sync sidecar — and, since
2026-08-30, **a realm-PULLED placement whose `persona_instances/` row this
install never held**.

That fifth case is not a variant of the others, it is the one the enumeration was
missing. A pull adopts office ACTORS and never instances (`persona_instances/`
has no family in `_destination_for_sync_path`), so a pulled placement is born
with a placement-shaped actor key and no local row: `runtime.agent.retire` finds
nothing to retire and refuses `not_found`, terminally by invariant 1.
`runtime.office.remove` needs only the surface and the actor FILE, so it is the
verb that can reach it, and the launcher now routes to it on that FACT rather
than on the shape of the key (launcher plan
`docs/archive/mission_control/realm-actor-lifecycle-refactor.md` A1, in the
EterniaLauncher repo).

> **"A pull adopts office ACTORS and never instances" was superseded by the
> BUILD, 2026-08-31 (H1–H4, tip `a0c171af47`).** The pull now RECREATES
> placement-backed instances: `apply_persona_instance_pull` mints a local row
> through `PersonaInstanceStore.replicate_instance` for every desk that arrived
> without an agent behind it, one shared instance id realm-wide (Option A, no
> machine namespace). The record split is per FIELD and not per category — of
> `PersonaInstance`'s 32 dataclass fields, **14 travel, 18 never do, and 6 of
> those 18 are re-derived by the mint** (this box's store root, the pulled
> definition's `role`, the profile the pull's own artifact lane materialized, a
> fresh idle `state`, a fresh durable chat root, `now()`); the argument for the
> three-set spelling and the totality test that keeps it from rotting are in
> `agent_runtime/realms/sync/persona_instance_sync.py`'s own module docstring, which is the
> authority. Architecture summary: doc 01 §Realms.
>
> **What the paragraph above still describes correctly.** Canonical channel rows
> are not replicated — publish skips them, and the pull door refuses a peer that
> sends one (`canonical_channel_not_replicable`) — and a placement can still be
> born row-less on this install: against a peer running older hermes, or for a
> row the door refused, or one the realm stopped carrying (`upstream_absent`).
> `runtime.office.remove` is still the verb that can reach those, for the same
> reason it always was. What is no longer true is that this is the *only* way a
> pulled placement can end up; the ordinary case now has an agent.
>
> **The two-machine live proof (plan stage L3) RAN and PASSED, 2026-09-01.**
> The operator did exactly the sentence above: Windows deleted and re-added the
> Neko agent (fresh identity, through the tombstone + resurrection-guard path)
> and published; the Mac's fresh serve pulled, minted
> `personainst_neko_supervisor_agent_2e94fab3` through
> `PersonaInstanceStore.replicate_instance` (`persona_instance.replicated` at
> `2026-09-01T05:42:04Z`, `source: "realm_sync"`), the badge cleared, and a
> chat with the replica produced a real turn record — a working agent, not a
> reference. Authority for the stage list, the landed wire contract, and the
> proof receipts: `docs/archive/mission_control/instance-replication.md` in the
> EterniaLauncher repo, stamped EXECUTED AND PROVEN LIVE.
>
> **The one non-convergence that stage filed is CLOSED, 2026-09-02.** A steering
> edge whose parent was absent here was dropped by `apply_replicated_steering`,
> accounted on `steering_dropped`, and never re-applied: the drop left the row
> reading as local drift, so every later pull answered `kept_local` and phase two
> does not re-run for those rows. It now heals — `apply_persona_instance_pull`
> re-enters phase two for exactly the `kept_local` rows whose drift a durable
> drop ledger (`paths.persona_instance_dropped_steering_path`) fully explains,
> and leaves an operator's own re-steer alone. `steering_healed: [{key, parent}]`
> is a new additive list on the ack, which is what lets the launcher's
> `AGENT LINKS DROPPED` group stop telling the operator the edge will not
> re-apply itself.

**Intent semantics at this verb (ruled 2026-08-30).** A `runtime.office.remove`
carrying an operator's click is AUTHORED intent: the tombstone it mints and that
tombstone's realm-wide propagation are CORRECT, on whichever machine the click
happened — that is what tombstones are for, and propagating one implements the
delete the operator asked for. The launcher's delete lane is exactly that case
and keeps both. What must never mint a realm-visible tombstone is a DIAGNOSTIC
eviction — a doctor remediation, a dispatch step, a census cleanup aimed only at
local projection; that lane gets its own local-only mode rather than borrowing
this one.

**Archive retention (ruled 2026-10-15).** `office/<ws>/archive/` keeps the newest
`ARCHIVED_ACTOR_FILES_RETAIN` (20) actor copies per workspace; every archive write prunes
the older ones (`_prune_archived_actor_files`, logged as `office archive retention`). The
tombstone is the `archived_actor_keys` ledger, not the file, so a pruned key still refuses a
plain re-add; what the 21st-oldest removal loses is `actor-restore`. A `--local-only` removal
has no ledger entry, so once its copy is pruned nothing fences it.

**What that local-only mode withholds, and what it does not (AX7).**
`remove_actor` writes two things: the archive copy, and the
`archived_actor_keys` ledger entry. Only the ledger crosses machines —
`adopt_remote_surface` merges it on a pull — so it is the only half that asserts
anything about the realm, and the only half the diagnostic mode skips:
`harness office actor-remove --local-only`, store
`remove_actor(record_tombstone=False)`. Nothing propagates, and a later realm
pull may legitimately restore the row — correct, because the peer's copy is
still live and nobody said otherwise. The archive copy is written in BOTH modes,
so archive-never-delete is not what is being traded and `actor-restore` works
after either. The ack carries an `office_actor_local_eviction` warning and the
event a `local_eviction` reason, because the two runs are otherwise one
invisible byte apart. `harness_doctor`'s orphan remediation names the
`--local-only` form; the live case it was ruled against is
`personainst_neko_supervisor_agent_9682caf4`, archived at revision 3 on the Mac
by a dispatch-ordered repair while still active at revision 2 at its Windows
origin.

Three ack shapes are load-bearing and the handler docstrings say why. The remove
returns the **post**-archive revision, because `_archive_actor_locked` bumps on
the way out and an archived key carries the number forward through a restore — a
pre-archive number would hand the client a guard token already one behind. The
remove also carries a constant `state` word so a decoder cannot mistake a deletion
ack for a placement ack (`{actor_key, revision}` means the opposite thing).
The surface update echoes the folder list **as the store normalized it**, and
`folders` is a LIST on the wire: the capability lane's comma-join is an argv
artifact that splits `"Design, Ops"` into two folders, and a typed lane does not
copy an encoding's accidents. The resolve echoes the STORE's key and a normalized
`take`, because `take=remote` writes the key the peer's record carries and a
sidecar's filename may disagree with its record.

### No-op writes

A content-equal office write writes nothing. When `runtime.office.upsert`'s
next row equals the LIVE actor outside the stamped fields (`revision`,
`updated_at`, `updated_by`, `created_at` — `office_store/noop.py`), or
`runtime.office.surface.update`'s normalized folder list equals the live one,
no file is written, no revision moves, no patch or event is emitted, and the
ack is the live row's (`OfficeStore.upsert_actor_outcome` /
`update_surface_outcome`, which both handlers call). The rule is decided LAST:
every fence and `expect_revision` run first, so a stale token on an equal
payload is still `StaleRevision`; a payload equal to an ARCHIVED copy is the
re-add and writes. The serve child's `office_write` line on both verbs carries
`noop=1` (wrote nothing; `revision` is the live one) or `noop=0` — always
known, never `-`. Pinned by `tests/agent_runtime/test_office_noop_actor_write.py`,
`test_office_noop_surface_write.py` and the replay gate
`test_serve_rpc_office_page_open_replay.py` (three content-equal page opens:
+0 revisions, +0 office events, twelve `noop=1` lines). Built from
[planned/office-page-open-write-storm.md](planned/office-page-open-write-storm.md).

### The fences a placement write passes

`runtime.office.upsert` and `harness office actor-upsert` are two doors onto one
store method, and every guard lives in that method rather than in either door
(`OfficeStore.upsert_actor`, all of it inside `office_lock`). In order:
`_guard_no_conflict` (an unresolved realm-sync sidecar),
`_guard_archived_actor` (the tombstone fence, asked only
when no live row exists), then `_check_revision`. Each door keeps only a
TRANSLATION of the typed refusal into its own taxonomy — never a copy of the
predicate — so deleting a fence does not leave either door guarded.

**Furniture.** The payload's additive `actor_kind: "persona" | "furniture"` (default
`persona`, `RT-GENERIC-DESK-WRITE-PAYS`, 2026-10-19) is the typed answer to "is this actor's
`persona_id` a class or an address". A generic desk is `furniture`: its address is freshly
minted. The store refuses a `furniture` payload carrying any non-desk item before the lock
(`ActorKindMismatch`, `actor_kind_mismatch`: 4090 on `runtime.office.upsert`, `invalid_request`
on `harness office actor-upsert`), so the word cannot carry an agent placement; an unknown word
is `actor_kind_invalid` (-32602). A `desk_` prefix test was rejected as a gate that proves only a
spelling. An upsert reads the actor directory ONCE (`actor_writes.py::upsert_actor`, 2026-10-21):
when the unaimed placement needs the set, the one scan is taken before the write and handed, as
`ActorScan.with_written(actor)`, to the patch lane (`office_store/patches.py::_emit_actor_patch`);
otherwise the patch lane takes it after the write (`test_office_store_scan_count.py`).

A fourth, `_guard_duplicate_desk`, sat between the conflict guard and the
tombstone fence until **2026-09-18**. It is gone — see "The desk fence,
RETIRED 2026-09-18" below for the ruling and what left with it.

**`_guard_archived_actor` is the tombstone fence (D1, 2026-08-27), and it ends
the store's most dangerous courtesy.** Until then an upsert whose key had an
archive copy was read as "operator intent to re-add": the store cleared the
resurrection-guard ledger entry AND unlinked the archive copy. But the caller
audit found no designed re-add gesture behind that arm at all — `harness office
actor-restore`, the documented un-archive, calls `restore_actor` directly and
never passes through `upsert_actor` — so every write that reached it was
MECHANICAL, including the launcher's boot-window held-flush drain, which is
exactly how a retired agent came back `state: active` nineteen seconds after its
retire acked clean (the live 2026-08-27 incident), with the unlinked archive copy
then wedging the retire replay into `archived_actor_keys: []` forever. Now an
upsert of an archived key refuses `4090` / `data.reason: "actor_archived"` and
leaves both the ledger entry and the archive copy INTACT; the cure is
delete-local on the client, never a retry — re-placing is a NEW create with a
fresh minted id. Consent to resurrect is its own flag (`--resurrect` on `harness
office actor-upsert`); it answers "may this write raise the dead", and no other
flag implies it.

### The desk fence, RETIRED 2026-09-18

**There is no one-desk-per-persona fence any more.** `_guard_duplicate_desk`,
the `_duplicate_desk_collision` predicate behind it, the `DuplicateDeskRefused`
exception, the `duplicate_desk` CLI exit-code row and its hint, and the
`data.reason: "duplicate_desk"` arm on `runtime.office.upsert` were all deleted
that day, together with the desk-litter census in `harness_doctor` (doc 07).

The ruling, from the operator:

> i want desks to just be one type all agents can use, no more per persona desk,
> just one single desk object

A desk is pure furniture. There is no seating, occupancy, home position or
pathing to a desk anywhere in either repo — so "all agents can use it" is not a
feature to build, it is a statement that desks stop being LABELLED and ADDRESSED
by persona. An item's `persona_id` is by ruling an ADDRESS (the actor-file key,
CONTRACT 43) and never an owner; the launcher now mints a generic desk under its
own synthetic id, `desk_<8 base36>`, so each desk is its own actor file, a retire keyed on `persona_instance_id` can never take
one, and a workspace holds as many desks as an operator places.

That makes "two desks for one persona" the NORMAL shape rather than the refused
one, so the fence was refusing correct writes. It is deleted rather than
re-keyed — which is exactly what D6 said would happen to it (the 2026-08-27
block predicted "the duplicate-desk invariant does not move to a better key, it
stops having a premise"), and the 2026-09-18 ruling is that prediction coming
true rather than a reversal of anything.

**NOTHING ELSE ON THE WRITE PATH MOVED.** No wire change,
`RPC_CONTRACT_VERSION` did not move, `ITEM_KINDS` is still `("agent", "desk")`,
`DEFAULT_FOLDERS` still carries `Desks`, the desk lane's diagonal nudge
(`office_layout_policy.DESK_LANE_OFFSET`) still keys on `kind` and has never
known about personas, the hermes CLI contract fixture is byte-unchanged, and
every EventLog emission on the write path is untouched. The three remaining
fences, the conflict guard and the revision check are all exactly as they were.
What the store no longer pays is a full `scan_actors` per desk write.

**Legacy per-persona desks are the LAUNCHER's to handle**, at its one load
chokepoint, by the owner's general ruling that old schema is reported so it can
be deleted and replaced rather than kept alive by a compatibility path. Hermes
holds no migration for them and needs none: an old `<persona>_desk` item still
decodes and still writes here, because this store never knew what the id meant.

The launcher's drop is a READ, so an actor whose only item was a legacy desk was never
rewritten and its file stayed. Owner ruling 2026-10-15 (RT-DROPPED-LEGACY-DESK-LEAVES):
clean them up once and report the count. That one-shot sweep was deleted on 2026-12-04 (owner
2026-12-05, "Yes, delete them", the later no-legacy rule governing:
`RT-FU-HERMES-STARTS-WITHOUT-REWRITING-SETTINGS-AND-STORES-FROM-RETIRED-FORMATS`): a legacy desk left on disk
is dropped by the launcher's `missionOfficeIsLegacyDeskAddress` at its read, and nothing on this side
rewrites it.

The plan is `EterniaLauncher/docs/archive/mission_control/generic-desk-and-inspector-tables.md`
(slice 1 is this change), cited in prose rather than linked because a cross-repo
link is a dead link the docs gate takes.

### `duplicate_placements` — the reader that OUTLIVED both fences

`placement_census` opens `actor.items` and reports `duplicate_placements`, one
row per item id held by more than one LIVE actor, naming every holder (H-H8,
plan `realm-actor-lifecycle-refactor`). It used to join the two stores on
`persona_instance_id` alone, so two live actors holding one item id were both
counted `placed` and the section reported `ok`.

It arrived as a reader for the residual BETWEEN the write fences and the desk
fence: an instance-keyed write claiming an id another live actor already held
passed both. The desk fence is now gone, and this reader is unchanged by
that, because it was never about desks. It is a claim about ROWS — two actor
files claiming one item id — and it fires identically on an agent, a desk, or
any kind `ITEM_KINDS` grows later. Where the desk-litter census had to be
deleted (every reason it could report was a statement about a desk's agent
half), this one keeps every case it ever had.

The row carries one of three reasons: `same_instance` (every holder bound to the
same instance) is a **defect** — one instance's placement claimed by two rows,
which nothing legitimate mints; `cross_instance` is a **notice**, because two
instances legitimately author their own items and nothing pairs them;
`unbound_holder` (at least one class-keyed holder) is a **notice** because a
class-keyed placement is a supported shape.

**The placement verb still authors no desk at all**
(`agent_create.placement_actor_payload` writes exactly one `kind: "agent"`
item), which is the model rather than a coincidence — see the 2026-08-30
addition below. Pinned by
`test_agent_create_service.py::test_verb_authors_no_desk`, and independently by
`test_office_store.py::test_a_retire_does_not_take_a_neighbouring_generic_desk`,
which proves the other half: a retire keyed on `persona_instance_id` cannot take
a desk actor, because a desk actor names no instance.

**ADDITION 2026-08-30 — the same D6, ruled on the MODEL and not only on the
keying; SPENT 2026-09-18.** This was not a second D6 and did not reverse the
2026-08-27 one. What that earlier ruling left parked was the model itself — it
said what not to do (do not re-key the desk fence toward instances) and deferred
the rest to "revisit when artifacts are actually built". The operator ruled the
model on 2026-08-30: **one item, one kind, nothing pairs them.** A desk is a
standalone scene object and an agent is a standalone scene object; there is no
"an agent's desk" relation for any reader to hold, infer, or repair.

It is recorded here rather than deleted because the 2026-09-18 retirement above
is its EXECUTION, and the three consequences it named each landed:

1. **Nothing new was fenced.** Invariant 12 is unchanged and no third fence ever
   appeared. Under a standalone model the duplicate-desk invariant did not move
   to a better key — it lost its premise and was deleted, which is exactly what
   both rulings predicted.
2. **The mint side already agreed.** `agent_create.placement_actor_payload`
   writes exactly one `kind: "agent"` item. A mixed-kind actor file is an ERA
   shape, minted by nothing this runtime still runs.
3. **Enforcement was to be a REAP, reported before it was written, and it was
   never built** — deliberately, because every store ever measured reported zero
   candidates (the 2026-08-30 Windows census: `orphan_actors: 0`, `desk_litter:
   0` in all four buckets), and building a verb with no possible input is the
   placeholder-architecture class that wave was deleting. That restraint paid:
   the standing detector it deferred to, `harness doctor`'s `desk_litter`
   buckets, is itself deleted in 2026-09-18's schema 10, so a reap built against
   it would have been written and retired inside three weeks.

The launcher-side documents this used to cite in prose — `office-desk-litter-
cleanup.md` §DL-H2 and `realm-actor-lifecycle-refactor.md` §D5/D6, both under
`EterniaLauncher/docs/archive/mission_control/` — are superseded for desks by
`generic-desk-and-inspector-tables.md` in the same folder. All four are cited in
prose rather than linked, because a cross-repo link is a dead link the docs gate
takes.

Launcher side, all four are RPC-first through one writer
(`office/mission_office_rpc_writer.dart`: `upsertActor:76`, `removeActor:167`,
`updateSurface:257`, `resolveConflict:352`), each gated per-method on the serve
manifest. The argv capability lane survives on exactly one arm — `Unavailable` —
and a **refusal is terminal and never falls back**
(`mission_office_layout_controller.dart`). The per-flush receipt is
`kMissionOfficeWriteLaneReceiptLabel = 'write lane:'`, and the live log
reads `[MissionOfficeWrite] ws_codex-test-workspace_28d285 write lane: 1 rpc, 0 cli`
on every 2026-08-22 flush — in the ISO-stamped log era the argv arms are fielded
and unexercised (the undated era carries 4 `0 rpc, 5 cli (fallback: laneAbsent)`
flushes; see the `laneAbsent` carry-forward), which is the evidence R#42's
deletion criterion asks for.

The layout mutation path itself mints one correlation id per gesture
(`office/mission_office_correlation.dart`), stamped **before** the await, so a
call whose reply never lands is still nameable. That token exists because on
2026-08-16 a timestamp inference read "deletes take 3.8 s" for writes that took
280–368 ms — the launcher's flush receipt lags the RPC by 250–650 ms — and a
wrong prioritisation followed from it.

### The placement verb — where an unaimed create lands, and what it hands back

`runtime.agent.create` is the door onto `agent_create.perform_agent_create`, the
one function that writes the roster row, the durable chat root and the office
actor together (the argv `harness agent create` was a second door until its
deletion 2026-10-02). Since plan S2 its `position` is **optional**, and its ack
returns what was written.

**Absent means "I did not aim", and hermes answers it.** With no `position`, the
service resolves the slot through `agent_runtime/office/layout_policy.py` — a
deterministic lattice scan over the workspace's live actors in the request's
folder, returning the first free slot. **That scan starts at the WORLD ORIGIN
and climbs** (operator ruling 2026-08-27, D10(iii)): the first unaimed placement
lands on `(0, 0)`, and a blocked slot sends the next one one full grid step UP
(`ROW_SPACING`), not one step across. It wraps sideways to the next column only
after `ROWS_PER_COLUMN` (8) are stacked. The old lattice began at `(-5.0, 6.4)`
— the canvas's own unaimed-drop band — and filled left to right, which walked a
run of placements off the side of the floor instead of keeping them where the
operator was looking. With a `position`, it is written
verbatim, exactly as it always was; a malformed one (a one-element list, a
string, a bool pair, an infinity) still refuses `position_invalid`, because a
transport that mangled an aim is not the same thing as an operator who had none.
An explicit JSON `null` is read as ABSENT, deliberately: a client spelling "no
opinion" as `null` means what one omitting the key means, and refusing one while
accepting the other would make the wire's meaning depend on a serializer's
omit-none setting.

**The placement id must be classifiable by both repos, and the server's own mint
never was (R1, 2026-08-27).** The launcher tells a deliberate placement from an
operator channel by one regex — `_agent_(\d+|[0-9a-f]{8})$`
(`mission_agent_identity.dart`) — and `mint_placement_id` claimed parity with
the launcher's mint while producing `{token}_{hex8}` with no `_agent_` marker. So
every server-minted placement derived an instance id the launcher classified as a
CONVERSATIONAL channel, fed into the operator-channel dedupe, and — newer wins —
silently evicted the operator's real channel from the roster: the wrong-alice
incident, reachable with no operator input at all. The mint now produces
`{token}_agent_{hex8}`, the shape authority lives once in `models.py`
(`looks_like_deliberate_placement`, with the launcher regex named as its peer),
and a CALLER-supplied `--placement-id` that does not end in the deliberate shape
refuses `placement_id_not_discriminable` at all three doors (`agent create`,
`persona instance create`, `persona instance open-chat`) — refuses rather than
canonicalizes, because the flag exists to PREDICT the actor key and a rewritten
id breaks the prediction. The unknown-persona question is asked before the shape
question at every door, so "that agent does not exist" never hides behind a
spelling complaint.

**The unknown-persona refusal names the CHOICES, not only the verb that lists
them (2026-09-02).** There was never a missing listing to build: `harness agent
list` walks the same `ensure_persisted_personas` merge this fence checks, so it
has always enumerated exactly the definitions `--persona` accepts. What
`persona_not_found_message` handed back was the NAME of a command, and that
cures nothing for the callers this door was widened for — a script, a cron, a
remote `call` leg cannot run a second command to learn what the first would have
accepted. The refusal now spells the placeable ids inline, bounded by
`PERSONA_CHOICE_LIST_LIMIT` so a large roster cannot turn an error into a page,
and each id carries both spellings because `--persona` takes two for one agent
and nothing in the CLI said so. `accepted_persona_spellings` is the single
authority, spent by that message and by the `persona_spellings` column
`_agent_definition_row` now puts on every `agent list` row, so the verb and the
error cannot drift. It offers `profile:<token>` only for a profile with exactly
ONE owner: the CLI's synthesis lane fills a synthesised persona's defaults
through `profile_persona_resolution`, which answers nothing for a shared
profile, so the spelling would still parse (D-U1 exempts every `profile:` id
from the roster check) and would mint a defaults-less agent DIFFERENT from the
id printed beside it. Advertising that trade silently is worse than advertising
nothing.

**The server's own version of that census stopped crying wolf on 2026-08-31**
(`671ae4f9a7`). `operator_channels`' `duplicate_instances_same_channel` warning
("multiple persona instances projected to one operator channel") counted ids
contributed by history/trace ROW ATTRIBUTION the same as ids from live instance
rows. A pre-per-instance-session chat row sitting on a persona's canonical
session while NAMING the placement-backed sibling that answered it therefore
warned permanently and un-actionably — the canonical singleton refuses retire by
design, and nothing mints that row shape any more (live evidence: the
`neko_supervisor` canonical channel against its 2026-07-20 history row
attributed to `personainst_neko_supervisor_agent_47a47348`). The predicate
(`_source_instance_ids_conflict`, `agent_runtime/chats/console/operator_channels/instances.py::_instance_recency`) now fires on
divergent sessions, divergent personas, or **two or more distinct LIVE instance
rows** on one channel — the genuine collision, which the pre-existing
true-collision test still pins.

**The policy is hermes', and the launcher's copy is a prediction.** The launcher
needs a world position for the pending chip and the staged scene node before the
ack lands, so `MissionOfficePlacementPolicy` stays — with the same seven
constants and the same scan order. Two policies that can disagree are the defect
D2 exists for, so the agreement is pinned by a case file committed
byte-identical in both repos (`tests/fixtures/office_layout/cases.json` and the
launcher's `test/fixtures/harness_office_layout/cases.json`, each under a
`MANIFEST.sha256` its own side hashes). Read that directory's README before
touching any constant: it lands in both repos or in neither. Two cases exist
only because the repos are asymmetric — `hidden` is launcher-only view state
this store has never had, and a blank `folder` is a LEGACY row on both sides
(`_normalize_item` used to persist `""` where the launcher's decoder
substitutes the kind's default; since H-H9 the write boundary fills it through
`office_layout_policy.folder_for_kind`, so this store no longer mints the shape
— but rows older than that landing, and actor files adopted verbatim by
`apply_office_pull` from a peer on an older hermes, still carry it), so
the policy resolves that fallback when it scans.

**The verb authors no desk**, so the lane it scans is always the AGENT lattice
whatever the folder is called; the desk lane's diagonal nudge exists to keep
unaimed desks off the agent lattice and there are no unaimed desks on this lane.

**Where the policy READ sits: INSIDE the lock, since H-H10.** The unaimed
create's slot is chosen by `OfficeStore.upsert_actor` itself, under the one
`office_lock(workspace_id)` acquisition that also writes the actor file. The
caller no longer resolves anything: `placement_actor_payload` builds an item
with **no `position` key at all** when the client sent no aim, and passes
`agent_create.placement_position_policy(request)` beside it as the store's
`position_policy` hook. A positionless item with no policy is refused by the
store, so the two cannot come apart; a payload with a stand-in origin is never
constructed, so it can never escape. The store supplies the SET (the workspace's
live `ActorScan`) and the lock; the policy supplies the arithmetic
(`office_layout_policy`, still pure and store-free) and the exclusion rule —
skip the actor this create is about to write, without which an idempotent replay
WALKS one slot per retry.

That closes M10. **The window it retired**: two creates that both omitted a
position and raced between the caller's read and their writes could compute the
same free slot, and the second landed on top of the first. Bounded to one slot,
canvas-visible, drag-fixable — but real, and it existed only because the read
could not be wrapped in a second `office_lock`: `locks._file_lock` is a real
file lock (`msvcrt.locking` / `flock`) acquired through a fresh handle and is
**not reentrant**, so a second acquisition contends with the first and, since
H-H6, refuses `HarnessLockUnavailable` at the deadline on every platform rather
than deadlocking. H-H6 is the prerequisite: while POSIX took a bare blocking
`fcntl.flock(…, LOCK_EX)` that ignored the deadline it had just computed, a
reentrancy mistake here hung the process instead of refusing it, and moving
work inside the lock was not a change anyone could take safely.

**The residual, stated rather than hidden.** The hook receives the whole
`ActorScan`, so an incompletely-readable floor is visible to it; the placement
lane proceeds on `scan.actors` anyway, because an unreadable neighbour can at
worst cost one slot of overlap while refusing would cost the operator their
agent over a file that has nothing to do with it. `placement_position_policy`'s
docstring is the long form. Multi-item payloads are refused by the hook rather
than served: one point cannot answer for several items, and a store that picked
one of them would be inventing a rule its caller never stated.

**The ack gains `position` and `actor`, both additive.** `position` is what was
written — policy or verbatim — so a client that sent none learns where its agent
went without a second read. `actor` is the row **as stored**, in the same item
shape `runtime.office.get` renders: `office_models.office_actor_wire_row`, which
that method's own projection now flattens through, so the two cannot drift into
disagreement. It is taken off the store's return value and never rebuilt from
the request, which is the whole point — the client stops trusting its predicted
key, position and revision and adopts the server's.
`RPC_CONTRACT_VERSION` does not move and no name joins the manifest's `methods`
list; an old client ignores both keys, and an old serve still works for a client
that always sends a position.

**The verb assigns skills, and refuses to hand an agent a stale copy** (plan
S4). `skills: [id, ...]` on the RPC and `--skill <id>` (repeatable) on the CLI
are byte-parallel doors onto one phase that runs AFTER the placement. Absent,
the new instance's `skill_overrides` stays `None` and it inherits its persona's
skills live; a list — including an empty one, which is an explicit "override
with nothing" — is written at the INSTANCE tier and never at the persona
template. The mechanism, the gate order and why the hash check is a gate here
and a report everywhere else are in
[05 — chat turn lane §9](05-chat-turn-lane.md#9-the-agent-create-path); what
belongs to the office is the consequence for the placement.

**A skills refusal never costs the agent its desk.** The reservation vocabulary
gains `placed` between `instance_minted` and `done`: both writes landed, the
skills phase is owed. Every skills refusal carries `phase: "skills"` and
`rolled_back: false` — the literal truth, not a hedge — plus the
`persona_instance_id` of the agent that IS standing, and `next_expected` names
the cure: retry with the **SAME** `idempotency_key`, which re-enters at the
skills phase alone and neither re-mints the roster row nor bumps the actor's
revision. A new key would mint a second agent beside the first. The retry takes
the CURRENT request's skill list, not the receipt's, so an operator who mistyped
an id fixes it and retries rather than being answered with the old typo forever.

The migration is one added state and three rules: a `done` receipt with **no**
`skills` field is pre-plan and is never re-entered (its skills cannot have been
requested, so there is nothing to resume); a `placed` receipt carries the
normalised request list; and an unknown state stays `reservation_corrupt`, so an
OLD serve reading a NEW `placed` receipt refuses loudly rather than re-minting —
the safe direction for a downgrade.

**Two new refusal reasons ride the wire, and two more are shape refusals.**
`skill_unresolved` (`ERR_INVALID_PARAMS`, with `data.skill` and `data.status` in
`missing | collision | invalid_source`) and `skill_install_diverged`
(`ERR_HANDLER_FAILED`, with `data.source_hash` and `data.installed_hash`, both
explicitly null when a copy fault stopped the install before either could be
established) are the phase's own. Beside them: `skills_invalid` refuses a
malformed `skills` param before any write, stamped `rolled_back: true` like
every other `AgentCreateInvalid` arm, and `skill_assign_failed`
(`ERR_HANDLER_FAILED`, phase `skills`) is the store fault that would otherwise
have escaped as an untyped `-32000` with no `data` at all. The plan named the
first two; the second two are named here because an unnamed fault renders as a
`handlerRaised` the operator cannot act on. **Launcher note for S7:** it reads
`data.persona_instance_id` off any refusal with `rolled_back != true` and
publishes it as `orphanInstanceId` — a skills-phase instance is NOT an orphan,
so that decoder must branch on `phase == "skills"`. No live gesture reaches it
today, because the launcher sends no `skills` yet.

**The ack gains `skills` and `phases.skills_ms`,** both additive and both always
present: `skills.assigned` is read back off the row (never echoed from the
request) and `skills.installed` lists `{skill, changed, installed_hash}` per
canonical id, so a create that installed nothing because the copy was already
hash-equal says so. `skills_ms` is what makes the cold-machine `copytree` billed
rather than hidden, and `total_ms` is re-stamped after the phase so it is not
short by exactly that cost.

### Two tiers write skills, and only the template one reaches the next placement

A skills write lands at one of two tiers, and until 2026-08-27 only the narrow
one had a door. `harness persona instance update-profile --skill` — the launcher
Skills Context sheet's write, capability `persona.instance.update_profile` —
writes ONE agent's `skill_overrides` through
`PersonaInstanceStore.update_profile`. A placement made LATER inherits
`persona.skills`, the template, and no operator verb wrote that. So "set the
skills, then place a new agent from that persona" was broken by construction,
not by a bug — D10(ii). `harness persona set-skills <persona_id>
[--skill]... [--clear-skills] [--issued-at] [--requested-by] [--json]`
(`_cmd_persona_set_skills`) is the template-tier door that closes it: hermes
`9cfb63769e` + `f515d6bbfe` + `9c79143346`, launcher `008f7be3c` + `4d3d30c3f`.

**The write target is the STORE row, and that is a measurement, not a
preference.** `config.ensure_persisted_personas` merges `{**catalog, **stored}`
and a store row wins **wholesale** over the config record of the same id — so
for every persona in live use (all five rows on the default root carry populated
`skills`) the config `skills:` / `skills_remove:` merge is already dead, and a
config write would be a write the runtime never reads. The verb therefore does
exactly what `harness persona set-model` does one field over: `AgentStore.save`
on the row, ack `persistence: "agent_store"`, `persona.updated` emitted at the
store chokepoint (no new event type), and a config-only catalog id REFUSED
`persona_not_persisted` rather than promoted — minting a row to move one field
would freeze every OTHER field of that persona at its write-time value. The two
verbs now share the CODE and not merely the shape: `_template_write_store_target`
(the `profile:<name>` resolution plus both refusals) and `_parse_issued_at_arg`
were extracted and `set-model` rewritten onto them, so a second spelling cannot
drift from the first. The supersede clock is its own field,
`AgentPersona.skills_override_issued_at`, deliberately not shared with
`model_override_issued_at`: a model write must not supersede a skills write.

**Inheritance is LIVE, so a template write also moves agents that already
exist.** `models.apply_instance_model_overrides` falls back to
`list(persona.skills)` at EVERY resolution for an instance whose
`skill_overrides` is `None` — it is not a copy taken at placement. The ack's
`next_expected` says both halves out loud (null-override instances follow the
new set on their next resolution; instances carrying their own keep them),
because promising only the future would be disproved by the first idle agent in
the roster — the same class of lie D10(ii) was filed for. Proven end to end in
`f515d6bbfe`, through the real argparse tree into `perform_agent_create`: a new
placement with `--skill` absent answers `inherited: true`, keeps
`skill_overrides = None`, and resolves the just-written set; a pre-existing
non-overridden instance follows it; an instance with its own overrides does not;
and both `ensure_persisted_personas` and `persona_templates.rows._agent_summary` report the
write with zero read-side changes.

**Absent is NEVER a write at this tier.** `--skill` keeps the tree's
`action="append", default=None` spelling, but the template is the ROOT of the
cascade — there is nothing for an omitted flag to inherit from — so
`_validated_set_skills_request` refuses rather than writing `[]`. That collapse
already shipped once at the instance tier (`list(args.skills or [])`, THE BUG
THIS REPLACES) and cleared every skill of every renamed agent; the refusal is
what keeps a transport-mangled argv from doing it to a template.

| argv | answer |
|---|---|
| `--skill a --skill b` | REPLACE the template set with `[a, b]` (full-set write, token-safety + dedupe + cap 40 through the instance tier's own `safe_skill_overrides`) |
| `--clear-skills` | the set becomes `[]`, `cleared: true` — every future inheriting placement starts with none |
| neither | `nothing_to_write`, exit 2, row untouched |
| both | `conflicting_args`, exit 2 |
| `--skill "   "` | `invalid_value` — a present flag whose every value token safety drops is the same empty set the absent branch just refused to infer, so it gets the same answer |
| config-only persona id | `persona_not_persisted`; an unknown id answers `persona_not_found` first |
| stale `--issued-at` | `status: "superseded"`, no write, no event |

Unresolvable skill ids are **warned, not refused** — `unresolved: [...]` on the
ack (`_unresolvable_skill_ids`, which answers "nothing unresolved" on a resolver
fault so a resolver problem cannot fail a write that already landed). Hard-gating
here would make a realm-synced persona uneditable on any machine missing one of
its skills; placement-time strictness already lives in the create verb's skills
phase, and readiness carries the standing truth. Every payload site including the
refusals goes through `attach_root_observability` (`9c79143346`): a
`persona_not_found` answered out of the WRONG runtime root refuses exactly as
plausibly as one out of the right one, and this verb writes the template every
later placement inherits. `persona set-model` is in
`test_harness_json_root_observability`'s LEDGER, but that LEDGER maps to
`_BACKLOG_REASON` — a debt list, not a justification — so a NEW verb attaches
rather than joining it.

**The launcher half puts the choice on screen at the moment of the write.**
Capability `persona.set_skills` is `persona.set_model`'s twin in
`EterniaLauncher/lib/features/mission_control/data/harness_capability_registry.dart`
(targetKind `persona`, gateway exposure, auto-stamped `--issued-at`), and the
Skills Context sheet gained an APPLY TO control — "This agent" vs "<Persona>
default" — **defaulting to this agent**, so an operator who never reads the
control keeps the narrow write the sheet has always made. The template write
goes through the SAME chokepoint as the instance write
(`MissionAgentSkillWrite.replaceTemplate`), proving its baseline against a
DIFFERENT fact: the snapshot roster row's `MissionPersonaRuntime.skills` with its
own `skillsSourced` flag, which defaults to false, so a surface that never read
the template refuses instead of writing over a set nobody saw. The launcher canon
half is `EterniaLauncher/docs/mission_control/06-board-and-aux-surfaces.md`
§ "Skills surfaces".

#### `skill_overrides` is a TRI-state, and all three values now have a door

Closed 2026-09-03 by operator ruling; the gap it closes was left open on purpose
by D10(ii) above, because a tri-state on a write door earns a ruling rather than
riding someone else's slice.

| `skill_overrides` | what resolves | the verb that writes it |
|---|---|---|
| a non-empty list | exactly that set | `update-profile --skill a --skill b` |
| `[]` | NO skills — an explicit, pinned empty | `update-profile --clear-skills` |
| `None` | the persona template, LIVE, re-resolved at every use | `update-profile --inherit-skills` |

Until the third row existed, `skill_overrides` was a **one-way door**: one Save
at "this agent" scope pinned that agent off its template forever, and the
template tier shipping made that worse in proportion to its use — "fix the
persona and let the existing agents follow" silently skipped every agent the
Skills sheet had already touched, which after 2026-08-27 is the ones an operator
most recently cared about.

`--inherit-skills` is a SEPARATE arm, not a third value on `--clear-skills` and
not a `skills=None` sentinel. `skills=None` already means "the caller expressed
no opinion" through every layer — `agent_runtime.vocabulary.flag_binding.list_flag_or_absent`
exists to keep it that way, after an empty-list collapse silently erased skill
sets — so overloading it would put the tri-state's third value on the one
spelling that must keep meaning "untouched". The three are mutually exclusive:
two in one call is a `ValueError` at the STORE (so `harness call` and the RPC
lane get it too, not only argparse), never a precedence rule nobody can read out
of the argv.

Two seams had collapsed `None` onto `[]` and both are fixed here, because a door
whose write nothing can observe is not a door:

* `_profile_patch_snapshot` stored `list(skill_overrides or [])`, so an
  `--inherit-skills` write off an emptied agent **diffed to nothing** and shipped
  no `state.patched` field at all. A connected launcher went on rendering the
  agent as customized until its next full snapshot.
* the `persona_instance.profile_updated` event payload spelled both states `[]`,
  so its readers could not tell "pinned to no skills" from "follows the
  template" either.

`persona_instance_summary` and `state_patches._persona_instance_wire_row` were
already honest (`skill_overrides` travels as `None` or a list, beside the
RESOLVED `skills`), so no wire field was added — the launcher simply was not
reading the one that was already there. It reads it now:
`MissionHarnessPersonaInstance.skillsFollowPersona` asks `containsKey` before
the value, because Dart's map read collapses "key absent" and "value null" and
those are two different answers (unknown vs follows-persona). The launcher half
is the Skills sheet's "Follow <persona>'s default" action, offered only in the
"This agent" scope and only to an agent the sheet KNOWS is customized, plus the
roster card's Skills badge — "follows persona" / "customized", and nothing at
all when the row does not say.

### The inverse — one call takes an agent off the level, and says what left

`runtime.agent.retire` and `harness persona instance retire` are two doors onto
`agent_retire.perform_agent_retire` (the persona-instance verb keeps its own
envelope; its ack is identical). The argv `harness agent retire` was a third
until its deletion 2026-10-02. All of them wrap `PersonaInstanceStore.retire`, which has always
archived both halves: the roster row into `persona_instances_archive/<ts>_retire/`,
and every office actor bound to the instance through
`OfficeStore.archive_actors_for_instance`.

**What S5 added is not the archive — it is the door and the receipt.** Before it,
the launcher removed a deliberate placement through two unjoined lanes (a
`persona.instance.retire` argv capability AND a `runtime.office.remove`), so a
half-state — actor archived with the row still live, or the reverse — was
representable and nothing detected it. And the office half was best-effort AND
silent: its outcome was discarded inside `_archive_office_placements`, so "the
desk is still on the canvas after the retire said it was gone" was a fact no
caller could be told.

Now the store's prune returns per-actor outcomes and the ack carries them:
`archived_actor_keys` names every actor that left, `office_archive_failures`
names every one that did not (`{actor_key, workspace_id, error}`; a fault in the
office projection ITSELF carries `actor_key: null`, because it is not one actor's).
An EMPTY failures list is the positive claim that every bound actor is off the
level. The roster archive stays authoritative either way — a locked desk file
must never make a placement un-retirable — so a failure is a report, never a
refusal.

**The gesture token rides this verb too (S8b).** `correlation_id` is optional,
normalised exactly as `agent create`'s is (`safe_assignment_text(limit=200)`),
and it is threaded `perform_agent_retire` → `PersonaInstanceStore.retire` →
`_archive_office_placements` → `OfficeStore.archive_actors_for_instance` →
`remove_actor`, so the `office.actor.removed` event AND the `state.patched`
remove row carry it — then echoed on the ack (present only when sent, so a call
without one is byte-identical to before the key existed). Until S8b this was the
ONLY level-mutating verb with no token, which meant one operator gesture's
create half and delete half lived in two correlation spaces that no single grep
joined. **The argv door publishes the flag**: `harness persona instance retire
--correlation-id <token>` since S8b-b (2026-08-27; `harness agent retire` carried
it from S8b until that verb's deletion 2026-10-02). S8b withheld it from the
second on the reasoning that "no gesture behind it" was the truth for that door.
It was not: the launcher's `persona.instance.retire` argv capability IS that
door, fired from `MissionOfficeLayoutController.retireAgent`'s `Unavailable` arm,
and that method takes `correlationId` as a REQUIRED parameter. So the token
existed on every launcher retire and was dropped by exactly the arm that runs
when the RPC lane is degraded — the lane on which a grep over the event log is
the only join an operator has left.

**Refusals are `PersonaInstanceRetireError`'s codes one-to-one**: `not_found` →
`ERR_NOT_FOUND` (4001); `canonical_persona_channel` / `instance_active` →
`ERR_CONFLICT` (4090) with
`data.reason` carrying the code verbatim, because the launcher decodes
`data.reason` first and the numeric code second.

**Two of those refusals LEFT on 2026-08-31 (§AX AX2).** `assignment_active` and
`assignments_unknowable` are retired, rowed in the hermes tombstone registry as
wave `s76`. The argument, in the order it has to be read: nothing can mint a
persona assignment (S70 deleted the store's mint side) and nothing consumes one
(the 2026-07-30 chat-only purge deleted the lane that did), so the first guard
fenced an orphaning with no runtime left to orphan — while making a placement
undeletable on any store still carrying legacy residue, which is the same
operator-facing shape §0 of the actor-lifecycle wave was opened about. The second
was never a fact about the retire: it existed only so the first guard's NEGATIVE
could not be read off an enumeration that had silently skipped a row, so it
retires with what it was protecting rather than surviving as a fence over
nothing. The residual rows were left untouched then; the store itself and its settle
verbs retired on 2026-10-25 (RT-FULL-PERSONAASSIGNMENTSTORE), its rows archived byte for
byte into `persona_assignments_archive/retired_store/` at plugin load.

**Retiring the same id twice is an ANSWER, not an error — and idempotent is not
INERT (D2, 2026-08-27).** The second call replays the ack with `already_retired:
true` and `archived_actor_keys` re-read from the office archive rather than
reconstructed, because a remote client that lost the first ack must be able to
ask again. But before answering, the replay SWEEPS: any actor still live and
bound to the retired instance is archived on the spot, reporting per-actor
failures exactly as the fresh arm does. The old replay "archived nothing, so it
could fail at nothing" — which read as elegance and was the wedge itself: when
the launcher's boot flush resurrected an archived actor (and the pre-D1 store
unlinked the archive copy on the way), every retry answered `already_retired:
true, archived_actor_keys: []` forever, and the verb could not remove what its
own ack said was gone. An id that never existed still refuses `not_found`: the
replay reads a TOMBSTONE, and absence alone is not one.

**Every retire persists a RECEIPT, so the ack is no longer the only witness
(H-H5, 2026-08-30).** `archived_actor_keys` survived a lost ack because the
archive can be re-read; `office_archive_failures` did not, so a client that lost
the first ack was answered with the positive-claim shape — an empty list — for a
retire that had in fact left a desk standing, and the answer to "did anything go
wrong" degraded to "no". `PersonaInstanceStore.retire` now writes the outcome to
`persona_instances_archive/<ts>_retire/receipts/<instance_id>.json` and the
replay carries it as `first_attempt` (`null` when there is none — a retire from
before this landed, or one whose receipt would not write; that absence is the
honest statement of what every earlier replay answered silently). The receipt is
in a SUBDIRECTORY rather than beside the archived row because every `*.json`
FILE directly inside a `*_retire` batch is read as a tombstone by
`retired_persona_instance_ids`, which would have minted a phantom retired id and
made some future legitimate mint impossible. The two failure lists stay separate
questions: `office_archive_failures` is and remains THIS call's, because the
positive claim it carries has to keep meaning "as of this answer". The write is
best-effort — the retirement is already durable when it runs — but not silent:
the fresh ack carries `retire_receipt_path` (`null`, with
`retire_receipt_error` beside it, when nothing was written).

**And the census reads it, which is what closes the loop (H-H4).** Every
`placement_census.orphan_actors` row now carries a `reason`:
`retire_incomplete` (this actor is named by its own retire's recorded failure
list), `instance_retired` (a tombstone, no recorded failure for this key — where
an absent or unreadable receipt also degrades, the softer of two statements
about one absence), or `instance_unknown` (no tombstone: the realm-pulled
placement, whose instance stayed on the peer). Report `schema_version` moved to
8 — 7 is H-H8's `duplicate_placements`; the two additions were authored
concurrently on two branches, both shipped claiming 7, and the merge numbered
them in landing order rather than letting one number mean two contracts. Until
this, "row archived, desk still live" was visible on one ack and then
gone — the census could still see the wreckage but reported it under the same
token as a pulled placement, two very different repairs behind one word. The
repair remains the operator's: re-run the retire (its replay sweeps) or
`harness office actor-remove` / `runtime.office.remove`. Nothing auto-reconciles,
because both repairs are deliberate gestures and the doctor sees one snapshot.

**The operator's spelling of this verb is `delete` (D4, operator ruling
2026-08-27: "why retire — it should just be delete").** `harness persona
instance delete` is a full argparse ALIAS of `persona instance retire` — same
handler, same flags, registered as an alias precisely so the two spellings
cannot drift. Nothing that crosses the wire moved: the RPC method is still
`runtime.agent.retire`, the launcher capability id still
`persona.instance.retire`; only operator-facing language (and the launcher's
labels) says Delete. The archive underneath is unchanged — delete means "gone
from the level, survivable by no running launcher", not "unrecoverable".

Adding the name grew the manifest's method SET without moving
`RPC_CONTRACT_VERSION`, and that presence is also the launcher's D12 rollout
marker for "this serve accepts an absent `position`" — see
[03 §2](03-transport-and-wire.md#2-capability-advertisement--rpc-and-ops) for
why a set-plus-integer manifest makes that legal, and the launcher's
`EterniaLauncher/docs/mission_control/04-office-scene.md` for what it gates over
there.

**Authorization has an enforcement point, and the policy behind it is empty on
purpose.** Both methods declare `console` on the wire (`rpc.tiers`, see
[03 §2](03-transport-and-wire.md#2-capability-advertisement--rpc-and-ops)) and
`serve_rpc.handle_request` evaluates that declaration against what the TRANSPORT
proved before any handler runs — the stdio owner, or a socket peer that passed
the HMAC. Both are allowed every tier today, so nothing an existing caller
observes moved; a caller kind nothing yet mints is refused with a typed
`data.reason: "scope_denied"`. The CLI mirrors it with a `local_console`
identity minted in `_agent_retire_outcome`, which is the one retire the CLI
reaches.

**What that fixed, and what it deliberately did not.** The asymmetry this
section used to record — `harness persona instance retire` consults a gate and
`harness agent retire` does not, on the same `perform_agent_retire` — is gone,
and the 2026-08-27 survey found it had been the smaller half of the problem:
the consulted gate never ran on real traffic either, because
`_coordinator_actor_id` recognises only `--requested-by coordinator[:id]` while
the CLI defaults to `cli` and the launcher hardcodes `launcher`. The fix was not
to give the second door that gate. `authorize_coordinator_action` was renamed
`review_coordinator_budget` because it is a coordinator persona declaring its
own budget so the runtime can ask a HUMAN to confirm — it escalates and never
denies, and every input it reads is one the caller supplied. The service
functions still take no scope parameter: this doc's earlier "the fix is a scope
parameter on the two service functions" is superseded, and that parameter is the
optional non-bypassable BACKSTOP (plan Stage A6), not the gate. Per-device
scopes are the gateway's Stage 1 / R11, and they are now a policy edit to one
predicate rather than an architecture change.
Receipts: `8d69f8858b` (A1), `4d60060dc3` (A2), `dba7ed19b6` (A3),
`290f6f461b` (A4); launcher `2cf887b47`.

### What a remote connector inherits (the gateway check, folded from plan §A.11)

The placement verb was designed against the unbuilt Hermes Gateway
(`hermes-agent/docs/agent-runtime-harness/archive/remote-gateway.md`, launcher
`EterniaLauncher/docs/archive/mission_control/universal-remote-gateway.md`) so that
no part of
it would have to be redesigned when a remote connector arrives. The obligations
below are stated as what the SHIPPED verb already is; the gateway itself is not
built and nothing here describes it as if it were.

| Gateway surface | What the shipped verb gives it |
|---|---|
| `call` — a remote device cannot run the install's CLI | `runtime.agent.create` and `runtime.agent.retire` are the whole wire; the two `harness agent …` verbs are argv twins of the same service functions, and `skills` rides the RPC params rather than being a CLI-only flag |
| Additive-only wire (manifest = set + integer) | one new method name joined `methods`; new params are optional; new ack keys are additive; `RPC_CONTRACT_VERSION` never moved; observability is `phases.skills_ms` in the ack and log receipts, never a new key on the parity envelope |
| Exactly-once over a lossy link | the create's idempotency-key reservation already replays its ack (`idempotent_replay: true`) and the retire answers `already_retired: true` — a per-install client outbox can carry both verbs with no runtime-side addition |
| Per-device scopes | both are level mutations and declare the `console` tier, **checked at the front door before the handler runs** (see above). What is still absent is a device whose credential carries a tier — that is gateway Stage 1 / A5, and it is a policy edit to one predicate. If an `admin` tier ever carves out the skills INSTALL sub-phase, the phase boundary is where it sits, so it is still one predicate |
| Peer tier (an agent on install A addressing install B) | deliberately excluded: agents never mint or retire agents on another install; a remote OPERATOR does |
| `subscribe` | a placement is noticed through the fold, not a poll — one `patch` batch carrying the `persona_instance` and `office_actor` creates, pinned by `patch_agent_create.json` in both repos |

**The one hazard, and it is not this verb's to fix.**
`patch_coverage.accepted_fold_entities` is the INTERSECTION across every
subscriber in the room (03 §4). A deliberately narrow mobile fold profile — the
office canvas is out of scope on a phone — therefore drops
`office_actor`/`office_actor_lifecycle` from the room's accepted set the moment
one such client subscribes, and every placement demotes to a full core for the
desktop too. Correctness holds; the drop-latency numbers below do not. The
answer is per-subscriber promotion at the hub, which is a hub change owned by
the gateway plan's R10, and the demote arm is already pinned here by the second
golden `delta_agent_create_narrow_profile.json` so nobody discovers it on a
phone.

## The fold model — what a fold is, and who promotes a batch

> The generic patch-frame contract and the office push lane's re-envelope live in
> [03 — Transport and wire](03-transport-and-wire.md) §4 and §6. This section is
> the office's own half: the `office_surface` entity, the two-lane fence, and what
> the level declares.

A hermes write emits a domain event AND, inside the same lock, a `state.patched`
row. When every event in a coalesced batch is *coverable*, the batch ships as a
patch frame the launcher merges into its held core; when even one event is not,
the whole batch demotes to a full core — a `build_snapshot()` the client waits
on. `patch_coverage.py` is conservative by construction: one uncovered event
demotes everything (`patch_coverage.py`, its module docstring).

Promotion is **negotiated per client** by capability tokens, not decided by the
server alone. The office surface's own fold is `office_surface`
(`state_patches/models.py`, `emit_office_surface_patch` in `state_patches/office.py`), gated on
`OFFICE_SURFACE_FOLD_CAPABILITY = "office_surface_fold"`
(`agent_runtime/patch_coverage.py::OFFICE_SURFACE_FOLD_CAPABILITY`), which is what lets `office.surface.updated` join the
covered set (`patch_coverage.LIVE_COVERED_DOMAIN_EVENT_TYPES`). It is a
**subset merge** of
`{folders, revision, updated_at}`, not a row replace, because the office row also
carries actor lists, counts and ledger keys this write does not move. The launcher
declares both strings in one authority list — `kMissionFoldDeclaredEntities`
(`data/mission_read_model.dart`) — used verbatim by the argv stream child and
the `runtime.office.subscribe` request, so the two lanes cannot drift.

Where a surface write is genuinely unfoldable, hermes emits an accounted
**refresh** instead of pretending: `emit_office_surface_refresh`
(in `state_patches/office.py`) existed because archiving an orphaned surface removes the
office row and every actor under it in one move, and a covered event with no patch
beside it would ship an EMPTY patch list — advancing the client's watermark having
folded nothing, keeping the archived surface and its chip forever.

**A patch is not the same claim as coverage, and `resolve_conflict` is where the
two came apart (2026-09-02).** Its `take="remote"` ADOPT arm wrote the peer's row
with a bare `_write_actor` and emitted no `office_actor` patch at all, while its
edit-vs-remove sibling archived through `_archive_actor_locked` — which emits its
paired `remove` even when the DOMAIN event is suppressed. So a resolve that took
a desk away reached every live consumer and a resolve that gave you one reached
none: the same asymmetry H1 closed for the pull lane. The adopt arm now emits its
`upsert` from inside the lock, and `take="local"` still emits nothing, because it
writes nothing.

`office.actor.conflict_resolved` nevertheless **stayed off**
`LIVE_COVERED_DOMAIN_EVENT_TYPES` for another two days, and the reason changed
with the fix rather than surviving it. The old reason — "there is no row for a
covered batch to ride" — went false with the adopt arm's `upsert`. The reason
that replaced it was the container row: every arm calls
`_archive_conflict_sidecar`, and the office projection reads those sidecars into
`conflict_actor_keys` (`snapshot.office_summary_row`, off
`OfficeStore.scan_conflicts`). No `office_actor` patch carried that field, and
the launcher's `_applyOfficeActorPatch` never wrote it — it is one of the
office-row keys `_officeSurfaceFields` deliberately refuses to let any patch
move. A covered batch would have folded the resolved desk and left the sync
strip's conflict pill lit for the rest of the session: a conflict rendered on the
row whose conflict that very gesture resolved.

**The conflict ledger got its producer on 2026-09-04, and the event is now
covered.** `OFFICE_CONFLICT_ENTITY = "office_conflict"` (`state_patches/models.py`) is a
third office entity with exactly ONE op: a `remove` whose id is
`office_actor_patch_id`'s `"<workspace_id>/<actor_key>"`, saying that one key has
left `conflict_actor_keys`. `OfficeStore._emit_conflict_resolved_patch` emits it
from inside `office_lock`, after the sidecar archive and before the domain event,
on **all three arms** — the `take="local"` arm included, which writes no actor
row at all and whose ledger move was the second, independent reason the event
could not be covered. `office_patch_scope` routes the row by sharing the actor
arm's split, so the office subscribe lane forwards it instead of dropping it.

The event rides `TOKEN_GATED_DOMAIN_EVENT_TYPES` with the **entity name as its
own token**, the trade WS1 made for `scope`: one entity with one op makes "can
you fold the paired row" and "may this event free-ride" the same question, so a
fifth capability string could only ever agree with the entity declaration. That
gate is what let the hermes half land first — a client that has not declared
`office_conflict` is sent no such row and may not promote the event, so its wire
is byte-for-byte what it was. **The launcher half is still owed**: the fold that
splices the id out of `conflict_actor_keys`, and `office_conflict` added to
`kMissionFoldDeclaredEntities`. Until it lands, every fielded client keeps taking
the full core on a resolve, which is exactly today's behaviour.

The alternative the queue row named — widening the office row and giving it a
capability token on the `office_surface_fold` pattern — was rejected: it would
put a second writer on the row `OFFICE_SURFACE_PATCH_FIELDS` exists to keep to
one. There is deliberately no ARRIVAL op either. A conflict sidecar is written by
realm sync rather than by a chokepointed office write, so the batch that first
RAISES a conflict has no row to ride and keeps demoting.

### The fold fence, and why it stopped firing

Two subscribers carry the same rows into one `MissionReadModel` — the NDJSON
`harness stream` child and the `runtime.office.subscribe` push lane — on purpose,
with the stale gate as the intended dedup. The gate ran at `prepareFold` while the
fold was prepare → off-isolate re-projection → commit, so two deliveries inside
one window both passed against the same base: a check-then-act race whose outcomes
were a fenced resubscribe, or the same batch committed twice.

Both halves are fixed and both fixes are live. `_foldChain`
(`data/mission_control_bridge.dart`, serialized with `_enqueueFold`) orders every
fold from both lanes, so the loser stale-drops at prepare having paid no
projection; `MissionReadModel` records `coreRevisionWriter` at each of
its bump sites so a surviving fence NAMES the writer that moved the base
(`mission_control_bridge.dart`) instead of leaving it to adjacency
inference. Live evidence, 2026-08-22 diag log: **zero** `fold:fenced`, **zero**
`REFUSED fenced`, **zero** `push:full_core` resubscribes in the ISO-timestamped
era; the only residual causes are `fold:no_base` (6) and `fold:gap` (2).

`fold:no_base` is itself a fix, not a defect. A full-core apply that supplies no
raw core now NULLS the retained fold base (`mission_read_model.dart`), so
the next patch takes the typed `patch_without_base` refusal → `no_base` resync
→ a forced hydrate on the one lane that provably supplies a core. The
alternative — folding onto a stale base and publishing it as truth — was
silently discarding whatever the poll's core carried, invisibly to the fence.
The rejected repair is recorded too: threading a raw core through the CLI poll
would make a fallback lane MORE capable, against rulings #42/#60.

The subscribe carries an optional `reason` so the server log can join the client's
resubscribe ladder — boundary-validated (≤64 chars, `[a-z0-9_:.-]`, refused
`-32602 reason_invalid` before any store, hub or producer call) and stamped on the
receipt, with absence printed as `-`. The docstring states the rule out loud: *a
cause the client chose is evidence, never authority* — a server that branched on
it would be taking dispatch orders from an untrusted string
(`serve_rpc/office_read.py:75-90`).

## Optimistic rendering vs snapshot truth

The page used to hold a whole-layout override, and on 2026-08-15 a predicate
redefined in a different file for a correct and unrelated reason caused the paint
path to discard that override on every frame of a drag — the office's optimistic
paint died for every gesture at once, with no test to say so.

That class is now unrepresentable. The office runs an **intent ledger**
(`office/mission_office_intent.dart`), keyed by surface id, and the paint path
reads the layout provider UNCONDITIONALLY and exactly once, then applies
`withPendingIntents(surfaceId:, server:)` on top
(`mission_control_page.dart`). `_officeLayoutOverride`,
`_hasPendingOfficeSave`, the override branch and the paint-path `isSettled` caller
are deleted, each with a row in `mission_control_tombstone_registry_test.dart`
so they cannot come back. The ledger is keyed by SURFACE rather
than workspace deliberately: not every surface is harness-backed, and a ledger
hanging off `_WorkspaceSync` would have left SharedPreferences-backed surfaces
flickering on every gesture.

The ledger deliberately drops two of the five fields UP-1 sketched. `move` vs
`create` is not a kind — the distinction is `knownToServer`, which already lives
in `serverKeys`; and `predictedRevision` is not on the record, because the
revision authority sits at SEND time and a number stamped at STAGE time would be
the staler of two answers to one question.

**A drag is now one write, not hundreds.** `_handlePanUpdate` no longer calls
`onMoveSceneItem`; it records the commit position and asks the game to echo the
node at the cursor with no write at all
(`office/mission_office_mount.dart`, `office/mission_office_game.dart`).
`_handlePanEnd` emits the move and the commit **together or not at all** — firing
the commit alone would ask the write lane to flush somebody else's staged edit
early, which a camera pan or an unmoved node press would otherwise do.
The `'Moved '` display-string gate that used to route the debounce — control flow
on operator-facing text — is deleted (`mission_control_page.dart`).

**Snapshot truth is joined separately, and the type is the guard.** The
`roster_confirmed` mark reads `MissionControlSnapshot.offices[].actors[].actorKey`
— the producer's own folded state — never the page's overlaid layout
(`mission_control_page.dart`). Joining on the overlaid layout would find
the actor in the very turn that placed it and report near-zero on every drop
forever. The parameter TYPE is a `MissionControlSnapshot`, so rewiring it to the
overlay does not type-check.

**The drop pipeline** is instrumented end to end by `MissionDropTimeline`
(`data/mission_drop_timeline.dart`, 954 lines) with five phases —
`drop_started`, `layout_mutated`, `rpc_settled`, `roster_confirmed` and
`first_paint` — emitted as one
`[MissionDropTiming]` line at settle. Four honesty rules are enforced by the file:
an unresolved phase is ABSENT, never a fake `0`; marks come off a monotonic
`Stopwatch`; first mark wins within a drop; and the line ships in RELEASE, unlike
the chat timings that sit inside `assert` and compiled out of the 2026-08-09
analysis entirely. `rpc_instance_ms` is hermes' own `phases.instance_ms` ECHOED,
never derived by subtracting a launcher stamp from a hermes stamp — the diag log
is local-with-no-dates and hermes records are UTC, and that boundary produced two
misreads in one day.

**The pending-chip lane** (`office/mission_drop_pending_chips.dart`,
`office/mission_drop_pending_chip_layer.dart`) draws one chip per in-flight drop,
anchored to the placement's WORLD position and pushed through the scene's own
camera projector, because office actors are Flame components with no render box.
It says *placed, waiting for the runtime to confirm* and it may **never** say
"ready" — readiness is the roster's verdict, rendered where the roster is. With
no projector it degrades to a corner rail that still names the persona: "no
anchor" degrades to "wrong place", never to "gone".

## Drop latency — current numbers

The receipt's field list is catalogued in
[07 — Observability](07-observability.md), and the headline numbers are carried in
[08 — Performance and debt](08-performance-and-debt-ledger.md); this table is the
office's own read of them, boot by boot. From the live diag log
(`%TEMP%\eternia_launcher_diag.log`), one boot per row:

| Boot | Drop | `layout_mutate_ms` | `rpc_ms` | `rpc_instance_ms` | `roster_confirmed_ms` |
|---|---|---|---|---|---|
| 14:50Z | drop-1 (cold) | 19 | 2086 | 2030 | 8309 |
| 14:50Z | drop-2 (warm) | 16 | 121 | 78 | 4506 |
| 17:43Z | drop-1 (cold) | 20 | 1093 | 1046 | 4645 |
| 17:43Z | drop-2 | 15 | 360 | 78 | 841 |
| 17:43Z | drop-3 | 13 | 224 | 186 | 506 |

The node lands in ~20 ms every time; what the operator felt was the roster window.
The 14:50Z `roster_confirmed=8309` decomposed server-side into THREE full demote
builds at the SAME offset; the 17:43Z row is the same gesture after same-offset
demote reuse landed, and the tail is down by ~44%.

**The cold-create attribution is closed.** The 14:50Z open row said the 2,030 ms
first create was not a prewarm miss and needed one live drop on the new build to
name its owner. That drop happened. `agent_create_phases persona=qa
instance_ms=1046 phases=… create_patch_ms:984, chat_lane_scope_ms:859,
tool_visibility_ms:125 …` (serve `agent.log`, 13:43:53 local = the 17:43Z drop-1):
the cold cost is the **chat-lane tool-scope application**, 859 of 1,046 ms, and
the warm drop-2 pays `chat_lane_scope_ms:0` for a 78 ms create. `sprite_source=absent`
on every row — the `qa` persona binds no sheet, so `first_paint` is correctly
absent and the sprite lane owns none of this.

## The parity warnings the office raises

Moved here from [07 — Observability](07-observability.md) on 2026-09-03 (operator
ruling): 07 owns the RULE — a list that was shortened is as much a silent zero as
a phase that defaulted, so a row carrying a list carries every way that list can
be short — and this file owns the SUBJECT. A reader asking "what warns, and why"
reads one file, and the two stop being free to drift.

**Two ways an actor list can be short, and the row says both.**
`actors_truncated` is the cut WE chose; `actors_unreadable` is files the platform
would not open. Both are counted once, by the office's one projection
(`office/projection.py::project_office`), against the scan's own length, and every reader
(`runtime.office.get`, its subscribe baseline, `hermes harness office`) re-keys that one object.

**`conflict_guessed_keys` rides the row beside `conflict_actor_keys`** and names
the subset the scan had to GUESS from a filename. A sidecar that will not decode
still contributes a key, and that key is
`office_models.actor_file_token(actor_key)` — for a long key NOT the actor key,
so `harness office resolve-conflict --actor <it>` finds nothing. It rides the
ROW rather than being re-derived at each reader, for the reason `orphan_reason`
does: one scan decides it, and a second derivation is free to disagree with the
list it explains. Both readers act on it — the parity warning
`office_actor_conflict` carries a `guessed` boolean FIELD (the `orphaned_office`
rule: **discrimination in a field, never in the code**, or every existing census
of the condition zeroes) and appends "filename guess — resolve-conflict will not
find this key" to the operator sentence; the CLI prints the guess list under
`--full` beside the keys it qualifies and only there, because the skinny row
hands over a count and no tokens. Both keys are additive — a row from an older
core has no such list, which reads as exactly the claim the bare list used to
make silently.

**Taking the team's copy settles every baseline it touched** (2026-11-19,
RT-REALM-ADOPTING-THE-TEAMS-COPY-SETTLES-EVERY-BASELINE, review w1118a.40 D11). A pull
applier, a take-remote resolve and a revert record, for each key they adopted, the
hash the drift walk computes for the body as written, and drop a baseline entry whose
owner left the walk's scope — `agent_runtime/realms/sync/realm_sync/settle.py`, with
an arm per family (the arms a family's own pull runs live in that family's module): the office actor (take-remote), the office surface (the pull writes
its tombstone union, so it stamps that, not the remote hash), the drawing (the walk's
scope, `drift.flow_graph_walk_scope`, at the pull, take-remote and revert). The
persona-instance arm is the pull's dropped-steering ledger (308a54da63). A pull that
finds a held desk is no longer a conflict retires its sidecar (`OfficeStore.retire_hold`,
D17; the pull summary's `holds_retired`).

**`conflict_kinds` says what the team did to each held desk** (2026-11-19,
RT-OFFICE-HELD-DESK-SAYS-WHAT-THE-TEAMMATE-DID): `{actor_key: "changed" | "removed"}`,
read by `scan_conflicts` (the one sidecar reader) off the sidecar's `remote_actor`
— the team's desk, or `null` when the team removed it — through
`ConflictTeamSide.of_sidecar`, the field `resolve_conflict`'s take-remote arm
branches on. A guessed key gets no kind. Additive: an older Eternia ignores it, and
Eternia's desk-conflict dialog reads it to say "deleted" or "changed".

**Office realm-sync holds on RPC revision 17.** The [office read and subscription
baseline](03-transport-and-wire.md#agent-map-at-revision-17) return the keys, guesses,
team dispositions and review versions from one scan under the office lock.
`agent_runtime/office/conflicts.py::park_hold` gives each new hold a unique ID.
The version covers the full sidecar including this ID, so even a repeat of the
same conflict needs a fresh review. Both the RPC and `harness office resolve-conflict`
require the version. For the CLI, copy the actor's value from
`harness office show --full` into `--review-version`.

Subscribe installs the watch before taking the baseline. A successfully
parked, resolved, or retired hold wakes that workspace's subscribers on the
same serve with `runtime.office.patch` and `{workspace_id}`. The subscriber
re-reads the workspace, including the empty conflict collections after the
last hold clears. A pull whose hold cannot be written reports it under
`office_sync.holds_failed` and keeps the local actor and baseline.

**The `unplaced_persona_instance` warning (2026-10-18, RT-SNAPSHOT-UNPLACED-INSTANCE).**
`_offices_summary` also gathers, per workspace, the instances an ARCHIVED actor of that
office was bound to and no live actor there still is (`scan_actors(include_archived=True)`,
bounded by the archive retention above; `None` when either directory had an unreadable
file). That evidence is BUILD-ONLY: `OfficesProjection.archived_placement_instance_ids`
reaches `parity_envelope(office_evidence=)` as an argument and never rides the frame, so
the byte-pinned stream goldens do not move. The parity check runs
`classify_unplaced_persona_instances` (the classifier the reconcile lane prunes by) and
emits `unplaced_persona_instance` / `held_unplaced_persona_instance`; it says nothing when
the evidence is absent or `None`, or any office row's live list is truncated or unreadable.
The launcher shows it through its generic `warningCodes`; no launcher change is needed.

**`office_actors_unreadable` out of `copy_workspace_content`**, same commit and
same shape: it skipped an undecodable source actor and emitted NOTHING, while
every other fault in that module (a broken surface, a folder write, a refused
class key, a failed upsert) degraded to a named row. It now warns with the count
and the SOURCE workspace id (`workspace_template.py:123`) — the id an operator
has to go back to, not the one being created.

All three landed 2026-08-31 (H1, `2638504f9b`).

## HUD chips — what the investigation concluded, what shipped

Three header chips read from one parity envelope. The 2026-08-17 investigation's
verdict was that two were true alarms caused by *that week's own tooling*, and the
third was an observability artifact over a real 24 s window.

- **`projection drops N`** counted the residue of the operator's own first-class
  retires as anomalies. Fixed at the emission site: a session whose binding
  resolves in the persona-instance archive now drops as `instance_retired` with
  `by_design=True` (`agent_runtime/chats/sessions/persona_chat_history/summary.py:43`), so the count means *lost*
  data. The chip also gained the disclosure the other two had —
  `anomalousDropSummaries` (`data/mission_control_snapshot.dart`, parsed and
  passed to the alert from that same file).
- **`parity warnings N`** was a live-store pollution alarm with a smoking gun: a
  test called `monkeypatch.undo()` mid-body, which unwound the package's autouse
  root pin and let the next line write the operator's real store. Both halves
  landed — a structural gate (`tests/agent_runtime/test_no_midtest_monkeypatch_undo.py`)
  and a teardown tripwire, hoisted 2026-08-18 to `tests/conftest.py::_shared_monkeypatch_pin_tripwire`
  (the incident narrative stays in
  `tests/agent_runtime/conftest.py`'s docstring) — plus a
  first-class `archive_orphaned_surface` verb so the operator can clear the
  leaked surface without hand surgery.
- **`snapshot build Nms`** was ONE build wearing three log lines: the line is
  emitted per *hydrate caller* and measures that caller's WAIT. The vocabulary
  now says so — `led` / `rode` / `shared_next` (`snapshot/receipts.py`) plus a
  fourth, `cache`, added when the persisted-core fingerprint hit — printed on
  `snapshot_build_core role=… caller=… generation=… build_ms=… offset=…`
  (`snapshot/build_log.py`). **A boot's build count is the count of `led` lines, never
  the count of lines.** The provider prewarm was moved behind the read-model
  build on one thread (`serve.py`, injected rather than hardcoded) so
  its SDK import stops contending with the boot-critical build.

## The agent console — the dead lane and the limits chip

The 2026-08-16 investigation found the two defects did not share a cause but
shared an unnamed aggravator: **the console and the operator's shell interrogate
two different Hermes homes**, so `hermes auth list` in a shell was never a
diagnostic for the console. It also *corrected* the proposed mechanism — a failing
lane is NOT filtered out of the catalog; its 91 models load and the lane renders
with its verbatim 401 under "Not connected". What was genuinely silent was the
search gesture, the all-lanes-down collapse, and home provenance.

All four surfacings shipped: `searchMissionAgentUnavailableModels`
(`mission_agent_model_switcher_view_model.dart`, rendered by
`agent_model_menu.dart`) so typing a model name on a dead lane no longer
renders copy identical to a typo; the `catalogUnavailable` collapse carries the
lane reasons (`agent_chat/mission_agent_model_switcher_view_model.dart`);
`probedHomeCaption` puts the probed home on screen
(`agent_model_menu.dart`); and the swallowed 401 became a stated status —
`usage {phase} failed (HTTP {status} — re-auth may be required)`
(`agent_runtime/providers/usage_lanes/detect.py::_usage_failure_reason`), with class-name-only discipline preserved for
everything that is not an HTTP status, because a bare status code leaks nothing.

## The todo board

A workspace's todo board is the union of the `type: queue` notes of every repo slot the workspace
binds — `<bound path>/<brain dir>/*.md`, the brain dir pinned in the slot's `context.brain_dir` or
discovered as `*_Brain/20 — Active Initiatives`. A workspace can keep its own local default brain
(slot `brain`, `Work_Brain/`) beside its repo boards. Discovery reports a missing brain without
creating one. Use `runtime.work.create_brain` to ensure the default or personal board explicitly.
The machine-local binding at `<store_root>/work/<ws>/default_brain.json` carries the remote URL
after promotion. When adopting a declared brain, the writer folds existing local rows into that
brain in one commit, preserving their IDs. A row in the ADR 0011 grammar
IS a task; nothing is copied, and tasks are keyed `(slot, ID)` (plan
[work-on-markdown-2026-10-18.md](archive/work-on-markdown-2026-10-18.md) §2, §4; the wire is doc 03 §
Native Work methods).

The default brain has four states, and promotion is the one door from binding to slot
(`RT-WORK-DEFAULT-BRAIN-REMOTE`, plan [p10-work-2026-10-19.md](archive/p10-work-2026-10-19.md) §2.5). A remote is
made only when the person asks: the owner's 2026-11-02 sitting on Eternia `MC-BRAIN-MAKE-REMOTE-ON-GIT-CONNECT`
("never silent, never automatic") retired the 2026-10-18 automatic promotion (`RT-BRAIN-REMOTE-ONLY-WHEN-ASKED`,
after QA serves made repositories in a signed-in account). **Local**: no remote; `capabilities` says
`reason: needs_git_account` with no account, and `reason: remote_offered` + `git_account` (the login) when the
machine's chain answers — an offer Eternia shows as "Make this brain remote". On the press
(`runtime.work.create_brain` with `promote: true`), when the machine's own GitHub chain (`GITHUB_TOKEN`/`GH_TOKEN`, `gh auth token`, the git credential helper) answers
`GET /user`, `brain_promotion.promote_default_brain` creates a PRIVATE `eternia-work-<workspace slug>` repo (a name
that exists is refused `remote_exists`, never adopted), pushes the brain with upstream through
`agent_runtime/workspaces/slots/git_remote_adopt.py::adopt_remote`, and records `remote_url`. **Remote**: where this machine may
publish (no realm, a server-less realm) slot `brain` is declared with `workspace_slots.declare_one_slot` (nothing
else is touched) and bound here, and the declared slot lists the board. **Remote, pending declare**: in a
server-bound realm the entry is staged in the binding and the Launcher's next credentialed `slots.declare` carries
it; meanwhile the default board is listed with its remote and the writer pushes. **Refused**: a refused press is
recorded and read as `remote_refused` (+ `reason`, `retry_after`); the next press retries at once. A second machine
that finds a declared `brain` slot it has not bound clones it instead of creating a brain; a local default brain
it already had moves its rows in through the normal move.

The write path (plan §5), in six lines:

1. hermes keeps its OWN worktree of each slot's clone (`<store_root>/work/<ws>/worktrees/<slot>-<checkout token>`,
   keyed by the clone's git common dir so two boards over one checkout share it and two checkouts never collide; branch
   `work/<machine_id>`, `--no-checkout` + a sparse checkout of the brain folder); the operator's index and
   tree are never touched.
2. Each write fetches the tip, `reset --hard`s the worktree to it, and replays by `request_id` when the
   tip already carries the commit.
3. The op's precondition is read at the tip (claim: present and untaken; release: held by `who`;
   re-status / delete / assign: a taken row answers only its holder or the operator).
4. The edit is one line by ID (`agent_runtime/work/boards/work_store/grammar/edits.py::apply`), never a text merge; a note
   whose rows fail the grammar is never edited (`grammar_invalid`).
5. The commit carries hermes's identity as `-c` pairs (`Eternia Harness <harness+<machine>@eternia.local>`);
   the push is fast-forward only, and a rejection replays from the fetch, at most 8 times
   (`push_contended`). A local slot moves its branch with a compare-and-swap `update-ref`.
6. Done = the row deleted; the deleting commit's body carries `result:`, which `runtime.work.inspect`
   answers as the gone row's `ending`.

Receipts are log lines, one per write: `work.row_append | row_claim | row_release | row_set_status |
row_delete | row_assign`, `work.brain_create` and `work.default_brain_move` (`agent_runtime/work/boards/work_store/receipts.py`).

The worker engine (plan §6.3, `agent_runtime/work/boards/work_store/engine.py`) runs in the socket-owning serve only and
never claims: every 15 s it hands each row `**TAKEN <date> persona:<instance_id>**` with no live run to
that instance as ONE chat turn — `PersonaTurnExecutor` (`persona_turn.py`, behind the dispatcher's EXECUTOR
contract `executor.py`) enqueues the brief on the instance's chat root through the busy-root send queue, so
the turn runs when the root is idle; a session lane's claim is never touched. The turn's ending is the LAST
fenced `work_report` block of its reply, read when the queued-send runner settles it
(`RunnerPolicy.on_settle`): done deletes the row; blocked writes `DECISION <date>: <question> ·
Recommend: …` and releases; stopped releases and writes `DEFERRED <date>: stopped — …`; an unreadable
ending, or a run that ended while the serve was down, releases and writes `NEEDS PLAN <date>: …` (re-claim
to retry). Each step is one writer op by row ID with a request id derived from the run's. A run is a file
under `<store_root>/work/<ws>/runs/` (the engine's whole state); a claim's `goal_mode: until_done` makes
the run keep going until done (03 § Chat goal methods and `UNTIL_DONE` Work runs). Receipts: `work.run_start | run_settle | run_refused | engine_tick` and the executor's
`work.exec_start | exec_settle | exec_stop`.

## The board — method twins on the hermes side, argv on the launcher

The board is the office's sibling surface and it is half way through the same
journey. Since 2026-10-10 (D2.11) each of the six board writes has a
console-tier method twin — `runtime.board.card.add`, `.edit`, `.move`,
`.archive`, `.restore` and `runtime.board.resolve_conflict`
(`agent_runtime/serve/rpc/serve_rpc/board.py`) — over the same `BoardStore` verb its argv
twin calls. The ack is `{"card": card_row(card, full=True)}` built from the
card the STORE returned (`agent_runtime/board/rows.py`, which the CLI
shares); a refusal is translated by `BOARD_WRITE_ERRORS` and is terminal;
`expect_revision` and `idempotency_key` pass through unchanged; the honoured
keys ride the manifest's `params` block (`BOARD_METHOD_PARAMS`). Card writes
fold as `board_card` rows produced inside `board_lock`
(`agent_runtime/board/patches.py`, plan
[`board-card-fold-2026-10-15.md`](planned/board-card-fold-2026-10-15.md)):
create / edit / move and a move's column rebalance under the `board_card`
entity, archive (a `remove`) and restore (a `created` upsert) under the
`board_card_lifecycle` token, whose client mirrors the board row's
`archived_card_ids`. A write no row can express — a cut or short card list, a
row over the value budget, a no-tombstone archive, a flip of a realm-bound
board's `unpublished` — emits the accounted `refresh`. Conflict resolve and the
board-def writes stay uncovered (`patch_coverage.py`), so those batches demote
to a full core. Eternia sends none of the six since 2026-11-04 (its planning
kanban retired; the Board tab draws `runtime.work` rows), so the twins' callers
today are the argv verbs and tests.

**Which board a card verb reaches.** Edit, move, archive, restore and
`resolve_conflict` each take an optional `board_id` (argv `--board`). Named,
the verb reaches that board's copy or answers `unknown_card`. Named by
`card_id` alone, it reaches the card's only board; when more than one board
holds that id — live, archived or as a conflict sidecar — it is refused
`card_ambiguous` (`-32602`, `data.board_ids`; CLI exit family 2) and nothing
is written (`board/files.py` `boards_holding_card`). One install holds
one id twice after a re-join: a card adopted from a Work row keeps the row's
id, a leave's re-key renames only board-minted cards, and the team's board
comes back fresh beside the local copy
(`tests/agent_runtime/test_card_id_on_two_boards.py`).

One asymmetry worth knowing: the board's argv verbs DO take
`--expect-revision` (Eternia's retired kanban sent it from `card.revision`),
while the office's argv arms deliberately omit it — the office's revision
guard lives on the RPC lane only.

### The pull's adopt arms, and the day they started emitting

The office and board families' half of the realm pull. The LANE itself — the
ledgers, the authorization, drift and revert, the instance-replication
projection — is [01 — System architecture](01-system-architecture.md#realm-sync)
§ Realm sync; what is here is what these two families do when a pull reaches
them, which is a fact about the families.

The board family reached the office's H1 shape on 2026-09-02, two days after the
office did. Until then `board_sync.apply_board_pull` wrote both halves of a
`WRITE_REMOTE` — the board def and each adopted or converged card — with a raw
`atomic_json_write`, past `BoardStore` entirely. The asymmetry that made it a
defect is the one `OfficeStore.adopt_remote_actor`'s docstring names: the pull's
ARCHIVE arm already went through `archive_card` and emitted
`board.card.archived`, so a pull that TOOK a card away advanced the EventLog
watermark and reached the delta lane, the serve hub and `harness events tail`,
while a pull that GAVE you one reached none of them — and neither did a pull
that rewrote the column taxonomy the launcher renders as lanes.

`BoardStore.adopt_remote_board` / `adopt_remote_card` are the twins of
`adopt_remote_surface` / `adopt_remote_actor`, and carry the same four
properties: the revision is the REMOTE's (no `+1`, or the next
`classify_three_way_pull` reads an untouched row as locally edited), `updated_by`
records the sync, nothing is re-derived from the write, and the event emitted is
the one a LOCAL write of the same shape emits — `board.card.created` for a card
this board did not have, `board.card.edited` for one it did, `board.created` /
`board.updated` for the def. The absence question is asked under the same
`board_lock` that holds for the write. `realm_revert._adopt_from_upstream`
routes through them too, keeping its own `realm_sync_revert` attribution, so the
revert lane's "writes nothing a pull could not have written" promise holds for
four families through four store doors.

One thing deliberately did not change: board events stay uncovered on the patch
lane (`patch_coverage.py`), so what a pull now reaches is the honest
full-core delta, not a promotion.

**The one field an adopt does NOT take verbatim is `archived_card_ids`** — it is
UNIONED with the local ledger (operator ruling 2026-09-03, the board family's
half of the office surface's C1). The 2026-09-02 event lane deliberately left it
alone because it moves the resurrection guard, which is a decision about DATA
rather than about events; the ruling closed it. The rule itself is
`sync_merge.merge_archived_ledgers`, which both families now call with their own
`ARCHIVED_LEDGER_CAP` — one rule, one copy, because a rule with two copies is
free to disagree with itself. Adopting a peer's ledger wholesale erases any
tombstone the peer never heard of, which deletes the exact evidence
`classify_three_way_pull(..., locally_archived=…)` reads to refuse a resurrection;
publish records the LOCAL hash, so an install that archives a card and publishes
is `unchanged` on its next pull and one peer edit away from `take_remote` over
its own ledger. The peer's list leads in the peer's order, so a local SUBSET
re-hashes to the remote's exact list and a converged pull stays a no-op; a
local-only id survives at the tail (the end the cap keeps) and leaves the board
honestly classified as locally edited until the next publish carries the fuller
ledger back to the realm.

### One idempotency key names ONE verb

The board's receipt namespace is one directory per BOARD
(`paths.board_idempotency_path`), and `add_card`, `edit_card` and `move_card`
all consult it through the same `BoardStore._idempotent_replay`. Until
2026-09-02 a receipt recorded only `{idempotency_key, card_id, recorded_at}`, so
a key presented to a SECOND verb replayed the first verb's card and the second
write silently did not happen — `move_card` under `add_card`'s key returned the
freshly-added card, unmoved, with a card-shaped ack no caller could tell from a
real move.

The receipt now records the `verb` that wrote it (`BoardStore
._record_idempotency`), and a replay whose recorded verb is not the presenting
one refuses `errors.IdempotencyKeyVerbMismatch` — a message naming BOTH verbs,
CLI code `idempotency_key_verb_mismatch`, exit family 2, never retryable.

Two decisions ride with it:

- **It is a different class from `IdempotentReplayUnresolved`, not a reuse.**
  The two refusals disagree about `retryable`: unresolved means a damaged FILE
  an operator repairs before the identical call succeeds (exit 7, retryable),
  and this means a wrong REQUEST that will be refused identically forever (exit
  2, cure = a key of its own). One code would have made the envelope's
  `retryable` half lie about half the calls carrying it.
- **A receipt with no `verb` is honoured exactly as before.** Those predate the
  field; refusing them would turn every in-flight key on every existing board
  into a hard failure at upgrade, to protect against a crossing that already
  happened. Only a receipt that STATES a different verb is refused, and the
  fence closes as receipts are rewritten.

## Invariants

1. **A refusal is terminal; only `Unavailable` falls back.** The argv lane is not
   a second chance at a guard the store already refused.
2. **The canvas renders `server state + pending intents`.** A gesture is visible
   because it is in the ledger, never because a caller remembered to poke an
   override. There is no retire decision on the paint path to get wrong.
3. **The paint path always reads.** A predicate that suppressed the only read
   which could clear it shut the office lane for a whole process once
   (`mission_office_lane_reattach_test.dart`); a path that always reads cannot.
4. **An unresolved phase is absent, never zero.** `sprite_ms=0` would claim the
   sheet arrived instantly, which is the opposite of what happened.
5. **Never cross the wire with a clock.** Server-measured spans are echoed, never
   derived from a launcher stamp minus a hermes stamp.
6. **A client's declared cause is evidence, never authority.** No server dispatch
   branches on a `reason` string.
7. **One uncovered event demotes the whole batch**, and a covered event with no
   patch beside it is data loss — hence the accounted `refresh`.
8. **A boot's build count is the count of `led` lines.**
9. **Fold coverage is negotiated per client by capability token**, so an
   undeclared client keeps today's full cores and never receives a patch it
   cannot fold.
10. **A staged office change is never silently dropped.** A terminal hold keeps
    the intent alive, bills what it masks (`hold: N staged, lane=terminal`), and
    waits for delivery or a loud refusal with the repair surface on screen.
11. **The office fences pass byte-unchanged or the stage stops.**
    `mission_office_optimistic_paint_test.dart`,
    `mission_office_lane_reattach_test.dart`,
    `mission_office_mass_archive_incident_repro_test.dart` — an edit to any of
    them is a stage-stopping event, not a test update.
12. **A desk is FURNITURE: one generic kind, unlimited per workspace, owned by
    nobody.** RULED 2026-09-18. This invariant read "one persona, one live desk
    per level, refused at the STORE" until that date, and the fence that
    enforced it is deleted. An item's `persona_id` is an ADDRESS, never an
    owner, so no store predicate may ask whether a persona "already has" a desk.
    What remains was never a desk rule: one item id held by two live actors is
    READ by `placement_census.duplicate_placements`, a defect only for
    `same_instance`.
13. **Dead-symbol claims are repo-scoped or they are nothing.** A file-scoped grep
    answers "is it used here", not "is it dead"; and a `file:line` citation goes
    on reading as verified long after the code at it has moved.
14. **One create writes both stores or neither — and the skills phase is
    deliberately OUTSIDE that join.** The reservation compensates a failed
    placement by retiring the row; it never retires a PLACED agent to undo a
    file copy, so a skills refusal stamps `rolled_back: false` and names the
    agent that is standing.
15. **A placement is noticed through the fold, never through a counter.** The
    office surface's `revision` does not move on an actor write and must not be
    made to: bumping it would turn every placement into a `stale_revision`
    hazard for a concurrent folder edit, which is the guard that counter exists
    for. Do not re-propose it as "so clients notice".

## Open rows

- **The delete lane SHIPPED end to end** (R1/D1/D2/D4 hermes, R2/R3/D3/D4
  launcher, 2026-08-27) and its plan file was deleted by the landing that folded
  it into this doc and 01. Landing record and every escalation it raised: the
  launcher brain's `mission-control-queue.md` rows of 2026-08-27 (the sync-pull
  tombstone bypass, the migration seed's third store, two bare-name surfaces,
  the placement verb's discoverability) plus the field notes kept in both repos
  (`archive/agent-delete-field-notes.md` here). Left open here:
  `office_sync.apply_office_pull` still writes actor files past the tombstone
  fence (`CARVED_OUT_ACTOR_WRITERS`' known hole — the last resurrection door),
  and the launcher's replay verdict deliberately lags D2 (see its 04 §delete
  lane).

  **The resurrection door MOVED on 2026-08-30 and is not what this row
  described.** H1 (`f810bd2ac`) took the raw write out of `apply_office_pull`
  and put it in `OfficeStore.adopt_remote_actor`, which is still deliberately
  unfenced — a pull has no operator behind it to give the consent the tombstone
  and desk fences exist to demand. The resurrection question is now
  answered UPSTREAM instead: `classify_three_way_pull(..., locally_archived=True)`
  never returns `WRITE_REMOTE` for a key this store archived, so the verb is not
  reached with a tombstoned key. So the carve-out is a ruling with a stated
  reason rather than a hole. What remains is the two halves that upstream answer
  leans on: the tombstone ledger must MERGE on pull rather than adopt the peer's
  list wholesale (`adopt_remote_surface`), or a locally-archived key can be
  forgotten by a peer that never heard of it; and the pull's archive arm must
  account for itself instead of swallowing failures. Both are staged as **C1 and
  C2 of the launcher's
  `EterniaLauncher/docs/archive/mission_control/realm-actor-lifecycle-refactor.md`**
  (cross-repo, cited as prose).

- **The placement verb SHIPPED end to end** (S0–S9, both repos, 2026-08-26/27)
  and its plan file was deleted by the commit that folded it into this doc,
  01, 03, 05 and 07. Nothing about it is planned any more; the landing record —
  slice, sha, review verdict — is the launcher's
  `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/agent-placement-verb-handoff.md`,
  and every escalation it raised is a row in that brain's
  `mission-control-queue.md`. What it left open here:
  - **Authorization is at the chokepoint — CLOSED 2026-08-27.** Stages A1–A4 of
    [archive/authorization-chokepoint.md](archive/authorization-chokepoint.md)
    landed the tier declaration, the proven caller, the front-door gate and the
    CLI mirror (`8d69f8858b`, `4d60060dc3`, `dba7ed19b6`, `290f6f461b`;
    launcher `2cf887b47`). The gate is at the RPC dispatch layer with a
    `local_console` mirror at CLI entry, per Ruling A option (b) — the scope
    parameter this row used to propose is the optional BACKSTOP (Stage A6, not
    built, and only reachable under rulings (a)/(c) which were not taken). What
    is still open belongs to the gateway, not here: Stage A5 — the policy the
    gate evaluates stays "allow every caller that exists" until
    `gateway/devices.json` mints a device credential with a tier.
  - **Realm pull writes actor files with no office event — CLOSED 2026-08-30**
    (`f810bd2ac`, stage H1 of
    [archive/realm-pull-live-projection.md](archive/realm-pull-live-projection.md)).
    The adopt arm's raw `atomic_json_write` inside `apply_office_pull` is gone;
    it now goes through `OfficeStore.adopt_remote_actor`, so a `WRITE_REMOTE`
    becomes a patch and reaches the office subscribe lane, the patch fold and
    anything tailing `office.*` — the twin of `adopt_remote_surface`, and the
    half that actually puts a desk on somebody's canvas. Three properties the
    raw write had are kept and each is pinned by a test, not by a sentence: the
    revision stays the REMOTE's (no `base_revision + 1`, or every later pull of
    an untouched desk would read as a conflict), `updated_by` records the sync,
    and nothing is re-derived from the write.
  - **D6 — RULED 2026-08-27, deliberately not implemented.** Duplicate desks are
    allowed; only a duplicate on the same INSTANCE is not. Superseded in the same
    breath by the direction it was ruled inside: desks are a placeholder for
    artifacts, artifacts are standalone, and the fence should then key on neither
    persona nor instance. See the fence section above for why re-keying now would
    be the wrong move — and, in the same place, the dated 2026-08-30 ADDITION in
    which the operator ruled the model that ruling was waiting on: one item, one
    kind, nothing pairs them. Still one D6; the keying direction is unchanged.
  - **D10(iii) — RULED and SHIPPED 2026-08-27.** Un-aimed adds still omit
    `position` (the server decides), and the server's answer is now the world
    origin with a full-grid-step climb on collision. Both repos and the
    byte-pinned `cases.json` moved together; see the placement section above.
  - **D10(ii) — REOPENED and SHIPPED 2026-08-27.** "Skills set on the context
    panel do not reach the next agent placed from that persona" was closed once
    as out of scope; that was the wrong call, and the gap was real. The template
    tier now has an operator door — `harness persona set-skills` and launcher
    capability `persona.set_skills`, with the sheet's APPLY TO control defaulting
    to this agent — writing the STORE row, because
    `config.ensure_persisted_personas` merges `{**catalog, **stored}` with the
    store winning wholesale and every live persona is a store row, so the config
    `skills` / `skills_remove` merge is dead for them. Receipts: hermes
    `9cfb63769e` (verb + `skills_override_issued_at`), `f515d6bbfe` (the
    inheritance proof), `9c79143346` (root observability on all four payload
    sites); launcher `008f7be3c` (capability + the post-capture roster the
    byte-equal gate was keying on by accident), `4d3d30c3f` (the sheet, the
    scope control, the stale-docstring sweep). Its plan file is DELETED, per the
    index rule ([00-index.md](00-index.md) § planned/) —
    its deletion is `cf69a0d842`, in the history folded before the 2026-09-15
    `main`, so not reachable from `main` or any remote ref. **The one named gap it left open is
    now CLOSED** (operator ruling 2026-09-03): the instance re-inherit door is
    `update-profile --inherit-skills`, which writes `None` where
    `--clear-skills` writes `[]`. See § "`skill_overrides` is a TRI-state"
    above for the three values and the two seams that had collapsed two of them.
  - **Owner decisions still standing on their defaults**, none blocking: D10(iv) `console`
    scope for both methods is no longer prose — it is declared on `rpc.tiers`
    and evaluated at the front door (A1/A3 above); WHICH tiers exist beyond
    `read`/`console` is still the gateway's R11.
  - **No Stage C visual proof** of a CLI placement appearing on a live level.
    No slice's done-when carried one; S0's frame receipt is the lane's evidence
    and it is a hand-recorded capture, not a gated harness.
- Gesture prediction's ONE remaining stage — an unpinned create-refusal
  retraction. Its second row (adoption trusting the client's own content key)
  was discharged 2026-08-27 by the placement verb's S7 →
  [planned/office-gesture-prediction-remainder.md](planned/office-gesture-prediction-remainder.md)
- Collapsing the office write lane to one transport (argv-arm deletion, the
  guarded remove over a population the placement verb shrank, the unbuilt
  restore verb) → replanned launcher-side; its withhold step and the guarded
  remove are built, the argv-arm deletion was dropped by owner triage
  (2026-11-09) and the plan archived 2026-11-15 as
  `EterniaLauncher/docs/archive/mission_control/OFFICE_WRITE_LANE_COLLAPSE_2026-10-27.md`
  (the superseded hermes plan: [archive/office-write-lane-collapse.md](archive/office-write-lane-collapse.md))
- The page-open write storm and the `laneAbsent` window on cold open →
  [planned/office-page-open-write-storm.md](planned/office-page-open-write-storm.md)
  (un-archived and MEASURED 2026-10-28, lane w1028p-officestorm). The storm is
  a hermes fact: a page-open replay whose payloads equal server truth rewrites
  N+1 files, bumps N+1 revisions and appends 2(N+1) events per open, because
  neither `OfficeStore.upsert_actor` nor `update_surface` has a dirty check.
  BUILT 2026-10-29 (S1a, S1b, S2 `RT-OFFICE-NOOP-RECEIPT`) — § No-op writes
  above is the shipped rule. The `laneAbsent`
  window is the serve child's spawn-to-`ready` (5.6 s on the measuring box,
  21.9 s cold on record) and closes on the greeting that carries the method
  manifest; what the launcher lets fall into it is the launcher's
  `MC-OFFICE-ARGV-WRITE-ARMS` observation, defined in the plan's §8.
- The board surface's missing RPC lane and fold coverage →
  [planned/board-surface-rpc-lane.md](planned/board-surface-rpc-lane.md)
- Remaining console lane-ambiguity: browsable catalog under a failing lane, the
  bare-token paste path, catalog empties →
  [archive/agent-console-lane-honesty.md](archive/agent-console-lane-honesty.md)

## Supersedes

- `planned/agent-placement-verb.md` — **deleted 2026-08-27 by the S10 fold-in
  commit** (sha `1295212f2e`, in the history folded before the 2026-09-15 `main`, so not
  reachable from `main` or any remote ref). Its §0 verdict, §A decisions D1–D12
  and §A.11's gateway table are the shipped truth stated above; the launcher
  half is `EterniaLauncher/docs/mission_control/04-office-scene.md`; its §C
  killing-mutation table lives on in `tests/mutation_claims.json` and the
  launcher's group docstrings; its §B slice strip and §D risk list are history
  in the commit and in the brain's handoff note.
- [OFFICE_WRITE_VERBS_RPC_PLAN_2026-08-16.md](archive/2026-08-22-pre-consolidation/OFFICE_WRITE_VERBS_RPC_PLAN_2026-08-16.md) — all four verbs shipped; its remaining deferrals are in `planned/`.
- [OFFICE_FOLD_FENCE_CONTENTION_PLAN_2026-08-16.md](archive/2026-08-22-pre-consolidation/OFFICE_FOLD_FENCE_CONTENTION_PLAN_2026-08-16.md) — FC-0/FC-H1/FC-L2 all shipped; the fence class is zero on live receipts.
- [OFFICE_GESTURE_FOLD_PROMOTION_PLAN_2026-08-16.md](archive/2026-08-22-pre-consolidation/OFFICE_GESTURE_FOLD_PROMOTION_PLAN_2026-08-16.md) — the fold model and its `R#nn` register; the mechanism it designed is the one described above.
- [OFFICE_OPTIMISTIC_RENDER_REGRESSION_PLAN_2026-08-16.md](archive/2026-08-22-pre-consolidation/OFFICE_OPTIMISTIC_RENDER_REGRESSION_PLAN_2026-08-16.md) — OR-1/OR-2 shipped and were then SUBSUMED by the intent ledger, exactly as OR-4 required. OR-0 and OR-3 have no separately recorded disposition — the shipped surface is the intent ledger described in the body; consult the archived plan before citing either stage.
- [UNIFIED_GESTURE_PREDICTION_PLAN_2026-08-16.md](archive/2026-08-22-pre-consolidation/UNIFIED_GESTURE_PREDICTION_PLAN_2026-08-16.md) — UP-0/1/2 shipped and UP-4 struck at source; UP-3/5 in `planned/office-gesture-prediction-remainder.md`.
- [HUD_CHIPS_INVESTIGATION_PLAN_2026-08-17.md](archive/2026-08-22-pre-consolidation/HUD_CHIPS_INVESTIGATION_PLAN_2026-08-17.md) — all five stages shipped.
- [AGENT_CONSOLE_DEAD_LANE_AND_LIMITS_PLAN_2026-08-16.md](archive/2026-08-22-pre-consolidation/AGENT_CONSOLE_DEAD_LANE_AND_LIMITS_PLAN_2026-08-16.md) — S1–S4 shipped; the two-homes split is the standing finding.
- [SCOUT_LAUNCHER_LANE_MAP_2026-08-17.md](archive/2026-08-22-pre-consolidation/SCOUT_LAUNCHER_LANE_MAP_2026-08-17.md) — its Hazard A and Hazard B are both CLOSED (see the fold section and `onReconnected`'s production caller in `mission_office_subscribe_lane.dart`); do not re-quote them as open.
