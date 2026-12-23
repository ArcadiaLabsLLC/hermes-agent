# 06 — The office surface: how Mission Control's level writes and reads scene state

The Mission Office is the canvas where a drag is a write and a palette drop mints
an agent. A placement is a `kind: "agent"` item; a desk is furniture nobody owns.
This doc covers that surface: which verbs the level may call, the guards a write
passes, and the todo board.

---

## The write verbs — the level's mutations, one RPC lane

Every office mutation is one of these verbs, and all of them are registered
JSON-RPC methods on the serve child (`agent_runtime/rpc_methods/`,
`@method(...)`):

| Gesture | Method | Handler (all in `agent_runtime/rpc_methods/`) | Ack |
|---|---|---|---|
| place / move | `runtime.office.upsert` | `_runtime_office_upsert` | `{actor_key, revision}` |
| delete | `runtime.office.remove` | `_runtime_office_remove` | `{actor_key, revision, state}` |
| folder taxonomy | `runtime.office.surface.update` | `_runtime_office_surface_update` | `{workspace_id, folders, revision}` |
| realm-sync resolve | `runtime.office.resolve_conflict` | `_runtime_office_resolve_conflict` | `{actor_key, take, state, revision?}` |
| create a NEW agent (its own persona + profile, then roster row + chat root + actor) | `runtime.agent.create` | `_runtime_agent_create` | `{persona_instance_id, persona_id, profile_id, actor_key, revision, position, actor, actor_fresh, phases, …}` |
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

`runtime.agent.create` resolves the canonical workspace record, not the
existence of a previously rendered office. A valid cold workspace can create
its first agent without opening Mission Control; the existing locked placement
writer creates the default surface. A missing workspace still refuses before
reservation or roster writes, including when an orphaned scene file survives.
Live and regression evidence: [cold workspace creation](evidence/cold-workspace-agent-create-2026-11-13/README.md).

The `runtime.agent.*` verbs cross BOTH stores, the roster and the office. The
`runtime.office.*` verbs are office-only and remain the verbs for what a
placement verb cannot reach: an authored desk, a class-keyed actor, a folder
taxonomy, a realm-sync sidecar, and a pulled placement whose `persona_instances/`
row this install does not hold. `runtime.office.remove` needs only the surface and
the actor file, while `runtime.agent.retire` refuses `not_found` there.

A realm pull recreates placement-backed instances:
`apply_persona_instance_pull` mints a local row through
`PersonaInstanceStore.replicate_instance` for a desk that arrived without an agent
behind it. Which `PersonaInstance` fields travel is stated in the docstring of
`agent_runtime/realm_families/persona_instance_sync/`; see also
[01 §Realm sync](01-system-architecture.md#realm-sync). A placement can still be
row-less on this install, for a row the pull refused (canonical channel rows are
refused `canonical_channel_not_replicable`) or one the realm stopped carrying. A
steering edge dropped because its parent was absent is healed by a later pull
(`steering_healed` on the ack).

**Intent semantics at this verb (ruled 2026-08-30).** A `runtime.office.remove`
carrying an operator's click is AUTHORED intent: the tombstone it mints and that
tombstone's realm-wide propagation are CORRECT, on whichever machine the click
happened — that is what tombstones are for, and propagating one implements the
delete the operator asked for. What must never mint a realm-visible tombstone is a DIAGNOSTIC
eviction — a repair aimed only at local projection; that lane has its own
local-only mode.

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
invisible byte apart.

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
and
`test_office_noop_surface_write.py`. Built from
[planned/office-page-open-write-storm.md](planned/office-page-open-write-storm.md).

### The fences a placement write passes

`runtime.office.upsert` and `harness office actor-upsert` are two doors onto one
store method, and every guard lives in that method rather than in either door
(`OfficeStore.upsert_actor`, all of it inside `office_lock`). In order:
`_guard_no_conflict` (an unresolved realm-sync sidecar),
`_guard_archived_actor` (the tombstone fence, asked only
when no live row exists), then `check_revision`. Each door keeps only a
TRANSLATION of the typed refusal into its own taxonomy — never a copy of the
predicate — so deleting a fence does not leave either door guarded.

**Furniture.** The payload's additive `actor_kind: "persona" | "furniture"` (default
`persona`, `RT-GENERIC-DESK-WRITE-PAYS`, 2026-10-19) is the typed answer to "is this actor's
`persona_id` a class or an address". A generic desk is `furniture`: its address is freshly
minted. The store refuses a `furniture` payload carrying any non-desk item before the lock
(`ActorKindMismatch`, `actor_kind_mismatch`: 4090 on `runtime.office.upsert`, `invalid_request`
on `harness office actor-upsert`), so the word cannot carry an agent placement; an unknown word
is `actor_kind_invalid` (-32602). A `desk_` prefix test was rejected as a gate that proves only a
spelling.

**`_guard_archived_actor` is the tombstone fence.** An upsert of an archived key
with no live row refuses `4090` / `data.reason: "actor_archived"` and leaves both
the ledger entry and the archive copy intact; the cure is delete-local on the
client, never a retry — re-placing is a NEW create with a fresh minted id.
Consent to resurrect is its own flag (`--resurrect` on `harness office
actor-upsert`); no other flag implies it. `harness office actor-restore` is the
documented un-archive.

### The placement verb — where an unaimed create lands, and what it hands back

`runtime.agent.create` is the door onto `perform_agent_create`
(`agent_runtime/agent_lifecycle/perform.py`), the one function that writes the
roster row, the durable chat root and the office actor together. Its `position`
is **optional**, and its ack returns what was written.

**Absent means "I did not aim", and hermes answers it.** With no `position`, the
service resolves the slot through `agent_runtime/office/layout_policy.py` — a
deterministic lattice scan over the workspace's live actors in the request's
folder, returning the first free slot. **That scan starts at the WORLD ORIGIN
and climbs** (operator ruling 2026-08-27, D10(iii)): the first unaimed placement
lands on `(0, 0)`, and a blocked slot sends the next one one full grid step UP
(`ROW_SPACING`), not one step across. It wraps sideways to the next column only
after `ROWS_PER_COLUMN` (8) are stacked. With a `position`, it is written
verbatim, exactly as it always was; a malformed one (a one-element list, a
string, a bool pair, an infinity) still refuses `position_invalid`, because a
transport that mangled an aim is not the same thing as an operator who had none.
An explicit JSON `null` is read as ABSENT, deliberately: a client spelling "no
opinion" as `null` means what one omitting the key means, and refusing one while
accepting the other would make the wire's meaning depend on a serializer's
omit-none setting.

**The placement id must be classifiable by both repos.** A deliberate placement
is told from an operator channel by the `_agent_<suffix>` marker:
`mint_placement_id` produces `{token}_agent_{hex8}`, the shape authority is
`looks_like_deliberate_placement`
(`agent_runtime/vocabulary/persona_records.py`), and Eternia's peer is
`_deliberatePlacementSuffix`
(`packages/agents/eternia_hermes_adapter/lib/src/instances/agent_identity.dart`).
A caller-supplied placement id that does not end in that shape refuses
`placement_id_not_discriminable` — refuses rather than canonicalizes, because the
id predicts the actor key.

**The unknown-persona refusal names the choices.** `persona_not_found_message`
(`agent_create/roster.py`) spells the placeable persona ids inline, bounded by
`PERSONA_CHOICE_LIST_LIMIT`. A persona is named by its own id only, never by its
profile.

The position cases are pinned in `tests/fixtures/office_layout/cases.json`; read
that directory's README before touching a constant. A blank `folder` is filled at
the write boundary through `layout_policy.folder_for_kind`, and the policy
resolves the same fallback when it scans.

**The verb authors no desk**, so the lane it scans is always the AGENT lattice
whatever the folder is called.

**Where the policy READ sits: INSIDE the lock.** The unaimed create's slot is
chosen by `OfficeStore.upsert_actor` itself, under the one
`office_lock(workspace_id)` acquisition that also writes the actor file. The
caller resolves nothing: `placement_actor_payload` builds an item with **no
`position` key at all** when the client sent no aim, and passes
`placement_position_policy(request)` beside it as the store's `position_policy`
hook. A positionless item with no policy is refused by the store. The store
supplies the SET (the workspace's live `ActorScan`) and the lock; the policy
supplies the arithmetic (`agent_runtime/office/layout_policy.py`, pure and
store-free) and skips the actor this create is about to write, without which an
idempotent replay walks one slot per retry. `office_lock` is a real file lock and
is not reentrant.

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
shape `runtime.office.get` renders (`office_actor_wire_row`,
`agent_runtime/office/defaults.py`). It is taken off the store's return value and never rebuilt from
the request, which is the whole point — the client stops trusting its predicted
key, position and revision and adopts the server's.

**A refused desk makes no agent.** The desk is asked by a dry run before the
agent is made; the order and what a retry does are in
[05 — chat turn lane §9](05-chat-turn-lane.md#9-the-agent-create-path).

### Two tiers write skills, and only the template one reaches the next placement

`harness persona instance update-profile --skill` writes ONE agent's
`skill_overrides` through `PersonaInstanceStore.update_profile`. A placement made
later inherits `persona.skills`, the template. `harness persona set-skills
<persona_id> [--skill]... [--clear-skills] [--issued-at] [--requested-by]
[--json]` (`_cmd_persona_set_skills`, the argv twin of
`runtime.persona.set_skills`) writes the template. A skill is named by a pointer,
`local/<skill>` or `realm/<realm>/<skill>`.

The write target is the stored persona row. A persona with no stored row is
refused `persona_not_persisted` rather than promoted. The supersede clock is its
own field, `AgentPersona.skills_override_issued_at`: a model write does not
supersede a skills write.

**Inheritance is LIVE, so a template write also moves agents that already
exist.** `apply_instance_model_overrides` falls back to `persona.skills` at every
resolution for an instance whose `skill_overrides` is `None`; instances carrying
their own keep them.

**Absent is NEVER a write at this tier.** The template is the root of the
cascade, so an omitted flag has nothing to inherit from.

| argv | answer |
|---|---|
| `--skill a --skill b` | REPLACE the template set with `[a, b]` (dedupe + cap 40 through `safe_skill_overrides`) |
| `--clear-skills` | the set becomes `[]`, `cleared: true` — every future inheriting placement starts with none |
| neither | `nothing_to_write`, exit 2, row untouched |
| both | `conflicting_args`, exit 2 |
| `--skill "   "` | `invalid_value` |
| persona with no stored row | `persona_not_persisted` |
| stale `--issued-at` | `status: "superseded"`, no write |

Unresolvable skill ids are **warned, not refused** — `unresolved: [...]` on the
ack. Hard-gating here would make a realm-synced persona uneditable on any machine
missing one of its skills.

Eternia's side is `MissionAgentSkillWrite.replaceTemplate`, over
`persona.set_skills`.

#### `skill_overrides` is a TRI-state, and all three values now have a door

| `skill_overrides` | what resolves | the verb that writes it |
|---|---|---|
| a non-empty list | exactly that set | `update-profile --skill a --skill b` |
| `[]` | NO skills — an explicit, pinned empty | `update-profile --clear-skills` |
| `None` | the persona template, LIVE, re-resolved at every use | `update-profile --inherit-skills` |

`--inherit-skills` is a separate arm, not a value of `--clear-skills`:
`skills=None` means "the caller expressed no opinion" through every layer. The
three are mutually exclusive. The wire carries `skill_overrides` as `None` or a
list, beside the resolved `skills`; Eternia reads it as `skillsFollowPersona`
(unknown, follows the persona, or customized).

### The inverse — one call takes an agent off the level, and says what left

`runtime.agent.retire` and `harness persona instance retire` are two doors onto
`perform_agent_retire` (`agent_runtime/agent_lifecycle/agent_retire.py`). Both
wrap `PersonaInstanceStore.retire`, which archives both halves: the roster row
into `persona_instances_archive/<ts>_retire/`, and every office actor bound to
the instance through `OfficeStore.archive_actors_for_instance`.

The ack carries the per-actor outcomes: `archived_actor_keys` names every actor
that left, `office_archive_failures` names every one that did not
(`{actor_key, workspace_id, error}`; a fault in the office projection itself
carries `actor_key: null`). An EMPTY failures list is the positive claim that
every bound actor is off the level. The roster archive stays authoritative either
way, so a failure is a report, never a refusal.

**The gesture token rides this verb too.** `correlation_id` is optional, threaded
`perform_agent_retire` → `PersonaInstanceStore.retire` →
`_archive_office_placements` → `OfficeStore.archive_actors_for_instance` →
`remove_actor`, stamped on the `office.actor.removed` event and echoed on the ack
(present only when sent). The CLI flag is `--correlation-id <token>`.

**Refusals are `PersonaInstanceRetireError`'s codes one-to-one**: `not_found` →
`ERR_NOT_FOUND` (4001); `instance_active` → `ERR_CONFLICT` (4090) with
`data.reason` carrying the code verbatim.

**Retiring the same id twice is an ANSWER, not an error — and idempotent is not
INERT.** The second call replays the ack with `already_retired: true` and
`archived_actor_keys` re-read from the office archive. Before answering, the
replay sweeps: any actor still live and bound to the retired instance is archived,
reporting per-actor failures as the fresh arm does. An id that never existed
refuses `not_found`: the replay reads a tombstone, and absence alone is not one.

**Every retire persists a RECEIPT.** `PersonaInstanceStore.retire` writes the
outcome to `persona_instances_archive/<ts>_retire/receipts/<instance_id>.json`
and the replay carries it as `first_attempt` (`null` when there is none). It sits
in a subdirectory because every `*.json` file directly inside a `*_retire` batch
is read as a tombstone by `retired_persona_instance_ids`. The write is
best-effort: the fresh ack carries `retire_receipt_path` (`null`, with
`retire_receipt_error` beside it, when nothing was written).

**The CLI also spells this verb `delete`.** `harness persona instance delete` is
an argparse alias of `persona instance retire`; the RPC method is still
`runtime.agent.retire`.

**Authorization.** `runtime.agent.create` and `runtime.agent.retire` declare the
`console` tier, checked in `serve_rpc`'s `handle_request` before any handler runs;
a refused caller gets `data.reason: "scope_denied"`. See
[03 §2](03-transport-and-wire.md#2-capability-advertisement--rpc-and-ops).

## What the office rows account for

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
list it explains. The CLI prints the guess list under `--full` beside the keys it
qualifies.

**Taking the team's copy settles every baseline it touched** (2026-11-19,
RT-REALM-ADOPTING-THE-TEAMS-COPY-SETTLES-EVERY-BASELINE, review w1118a.40 D11). A pull
applier, a take-remote resolve and a revert record, for each key they adopted, the
hash the drift walk computes for the body as written, and drop a baseline entry whose
owner left the walk's scope — `agent_runtime/realm_sync/settle.py`, with
an arm per family (the arms a family's own pull runs live in that family's module): the office actor (take-remote), the office surface (the pull writes
its tombstone union, so it stamps that, not the remote hash), the drawing (the walk's
scope, `drift.flow_graph_walk_scope`, at the pull, take-remote and revert). The
persona-instance arm is the pull's dropped-steering ledger. A pull that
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

Subscribe installs the watch before taking the baseline. Every office write wakes
that workspace's subscribers on the same serve with `runtime.office.patch` and
`{workspace_id}`, and the subscriber re-reads the workspace. A pull whose hold
cannot be written reports it under `office_sync.holds_failed` and keeps the local
actor and baseline.

**`copy_workspace_content` warns `office_actors_unreadable`** with the count and
the SOURCE workspace id when it skips an undecodable source actor.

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
made only when the person asks (owner: "never silent, never automatic"). **Local**: no remote; `capabilities` says
`reason: needs_git_account` with no account, and `reason: remote_offered` + `git_account` (the login) when the
machine's chain answers — an offer Eternia shows as "Make this brain remote". On the press
(`runtime.work.create_brain` with `promote: true`), when the machine's own GitHub chain (`GITHUB_TOKEN`/`GH_TOKEN`, `gh auth token`, the git credential helper) answers
`GET /user`, `brain_promotion.promote_default_brain` creates a PRIVATE `eternia-work-<workspace slug>` repo (or the
free `-<n>` name the offer named; an existing repository is refused `remote_exists`, never adopted), pushes the brain with upstream through
`agent_runtime/realm_git/git_remote_adopt.py::adopt_remote`, and records `remote_url`. **Remote**: where this machine may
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
row_delete | row_assign`, `work.brain_create` (`agent_runtime/observability/receipts.py`).

Row turns (`agent_runtime/work/boards/work_store/engine.py`): a claim or a schedule
fire starts its agent's turn at once; nothing ticks and no run state is kept. A row
claimed `**TAKEN <date> persona:<instance_id> on <machine>**` is running while the
claimant's chat holds a queued or running Work turn, or a goal binding, naming the
row. `start_row_turn` checks the agent is available on this machine and the
workspace's lane cap, renders the row's brief and queues it on the agent's chat
(`PersonaTurnExecutor`, `persona_turn.py`). The agent marks its own row with its
`work_row` tool (done, release, or set_status); nothing writes an ending back. A
row the agent never marks stays claimed, except one whose turn never reached its
chat's owner, which `settle_runs` releases. A claim's `goal_mode: until_done` makes
the run keep going until done (03 § Chat goal methods and `UNTIL_DONE` Work runs).

## Invariants

1. **A refusal is terminal; only `Unavailable` falls back.** The argv lane is not
   a second chance at a guard the store already refused.
2. **Never cross the wire with a clock.** Server-measured spans are echoed, never
   derived from a launcher stamp minus a hermes stamp.
3. **A client's declared cause is evidence, never authority.** No server dispatch
   branches on a `reason` string.
4. **A desk is FURNITURE: one generic kind, unlimited per workspace, owned by
   nobody.** An item's `persona_id` is an ADDRESS, never an owner, so no store
   predicate may ask whether a persona "already has" a desk.
5. **Dead-symbol claims are repo-scoped or they are nothing.** A file-scoped grep
   answers "is it used here", not "is it dead"; and a `file:line` citation goes
   on reading as verified long after the code at it has moved.
6. **The office surface's `revision` does not move on an actor write** and must
   not be made to: bumping it would turn every placement into a `stale_revision`
   hazard for a concurrent folder edit, which is the guard that counter exists
   for. Clients notice a placement through the `runtime.office.patch` push.

## Open rows

- Gesture prediction's remaining stage, an unpinned create-refusal retraction →
  [planned/office-gesture-prediction-remainder.md](planned/office-gesture-prediction-remainder.md)
