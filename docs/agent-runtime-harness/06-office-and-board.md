# 06 — The office surface: how the agent map writes and reads

The agent map (the Mission Office) is the canvas where a drag is a write and a drop from the palette makes
an agent. An agent's place is an actor with a `kind: "agent"` item; a desk is furniture nobody owns. This
page is the map's calls, the guards a write passes, and the todo board.

---

## The write verbs — the level's mutations, one RPC lane

All are methods of `agent_runtime/rpc_methods/`, tier `console`:

| Gesture | Method | Answer |
|---|---|---|
| place or move something | `runtime.office.upsert` | `{actor_key, revision}` |
| remove a desk or a placement with no agent here | `runtime.office.remove` | `{actor_key, revision, state}` |
| settle a held sync conflict | `runtime.office.resolve_conflict` | `{actor_key, take, state, revision?}` |
| make a NEW agent and seat it | `runtime.agent.create` | the seat and the stored actor, below |
| seat an EXISTING agent once more | `runtime.agent.place` | the same |
| take an agent off the map | `runtime.agent.retire` | what left, below |
| delete an agent copy you made | `runtime.agent.delete` | what was archived and what was kept, below |

The surface's folder list is written by `harness office set-folders` alone; no method writes it.

**Two stores, two families.** `runtime.agent.*` writes the agent and its place together. `runtime.office.*`
writes the map alone; use it for what the others cannot reach: a desk, an actor keyed by a persona, a sync
hold, and a pulled placement whose agent this install does not hold (a retire answers `not_found` there).

**Authorization.** In a realm with a server a paired device's call is answered only where its account may publish
that realm; otherwise it reads as a missing workspace (`rpc_methods/account_fence.py::changes`). A map it
may not read is missing too. See
[09 § Whose account](09-multi-device-runtime.md#whose-account-a-device-acts-for).

**An add to a realm you may only read is refused** `4090 role_insufficient`, with a sentence to show, before
anything is made: the realm would never get the agent. Every add asks: a person's, a paired device's, an
agent's own `agent_add_instance` and the command line's (`agent_lifecycle/gates.py::refuse_only_read`). The
answer comes from the backend, or from what this computer's Eternia last handed the serve
(`runtime.realm.rights.set`), which other processes ask. When nobody knows, or the realm has no server, the
add goes on. Seats the person's own act already decided are not asked: the first message's seat and an
edit's copy.

**A new agent is named by its maker.** `runtime.agent.create` with no name refuses `agent_name_required`,
and a name another agent has (case and spacing ignored) `agent_name_taken`. A seat is labelled by the
runtime: `runtime.agent.place` with no name takes the agent's name, then "Name · 2", "· 3", the first
number none of its seats wears in any workspace (`display_name.py::numbered_instance_name`).

**A workspace nobody opened yet** can take its first agent: the workspace's record is what is asked, and the
placement creates the surface. A workspace with no record refuses `workspace_not_found` before anything is
written. The `runtime.office.*` writes do need a surface and refuse `workspace_not_found` without one, so a
mistyped id never makes a map.

**Delete a copy** (`agent_lifecycle/agent_copy_delete.py`) works on an agent you made, never on a shipped
one. Its seats are retired, its definition is archived, its own profile is archived unless another agent
uses it (`profile_kept` says so), and its chats stay. Refusals: `persona_not_found`, `shipped_agent`,
`not_a_copy`, `held_by_realm`, `instance_active`, `instances_unreadable`. Asked again it answers
`already_deleted: true`.

### Removing: what crosses the realm and what does not

A removal writes two things: an archived copy of the actor, and its key in the surface's
`archived_actor_keys` ledger, the tombstone.

- **Only the ledger crosses machines** (`office/adoption.py` merges it on a pull). A person's removal is
  meant for everyone, so it writes both.
- **A repair of this machine's own picture must not**: `harness office actor-remove --local-only` archives
  without a tombstone. A later pull may bring the row back. The answer warns
  `office_actor_local_eviction`.
- A workspace keeps its 20 newest archived copies (`ARCHIVED_ACTOR_FILES_RETAIN`); the ledger still refuses
  an older key, but `actor-restore` cannot bring it back.
- The answer's `revision` is the one after the archive: the number a later write on that key must present.
  Removing an archived actor again answers its archived row and writes nothing.

### The pull's adopt arms

A realm pull writes a teammate's surface and actors as they are, with the teammate's revision
(`adopt_remote_surface`, `adopt_remote_actor`); this machine's own tombstones stay in the ledger. It also
makes the local agent behind a desk that arrived without one
(`realm_families/persona_instance_sync/`; which fields travel is in that package's docstring;
[01 §Realm sync](01-system-architecture.md#realm-sync)). A placement can still have no agent here: the pull
refused it (`canonical_channel_not_replicable`) or the realm stopped carrying it. A steering edge whose
parent was missing is put back by a later pull (`steering_healed`).

**Taking the team's copy leaves nothing to publish.** A pull, a take-remote and a revert each record the
hash the drift walk computes for what they wrote, and drop the entry of an owner that left the walk
(`realm_sync/settle.py`, and each family's own module).

### Held conflicts

When both sides changed a desk the pull parks a hold beside it and keeps the local one
(`office/conflicts.py`). `runtime.office.get` lists it: `conflict_actor_keys`, `conflict_kinds` (`changed`
or `removed`, what the team did), `conflict_review_versions`, and `conflict_guessed_keys`: keys read from a
filename because the file would not decode. A guessed key is not always the actor's, so it cannot be
resolved by it.

`resolve_conflict` and `harness office resolve-conflict` need the hold's `review_version`
(`harness office show --full` prints it); a hold that changed since refuses `stale_review_version`.
`take=local` keeps this machine's desk, `take=remote` the team's; where the team removed it the answer is
`state: archived` with no `revision`. A conflict already settled refuses `4090 sync_conflict`: read the map
again. The answered key is the one the store wrote. A later pull that finds
no conflict any more clears the hold (`holds_retired`); one that cannot write a hold says so
(`holds_failed`).

### No-op writes

A write that changes nothing but its own stamps (`revision`, `updated_at`, `updated_by`, `created_at`)
writes no file and tells nobody; the answer is the live row (`office/noop.py`). It is decided last, so a
stale token is still refused. A write equal to an ARCHIVED row is a re-add and does write. The log line
`office_write` carries `noop=1` or `noop=0`.

### The fences a placement write passes

`runtime.office.upsert` and `harness office actor-upsert` are two doors onto
`OfficeStore.upsert_actor`, and every guard lives there, under `office_lock`: the held conflict
(`_guard_no_conflict`), the tombstone (`_guard_archived_actor`, only when no live row exists), then
`check_revision`. A door only translates the refusal; never copy a guard into one. `expect_revision` guards
only a live row: with none, any value is stale, so place something new without it.

- **The tombstone.** Adding an archived key back refuses `4090 actor_archived` and leaves the ledger and
  the copy alone. The cure is to drop it locally: placing it again is a new create with a new id. Only
  `harness office actor-upsert --resurrect` consents; `harness office actor-restore` un-archives.
- **Furniture.** `actor_kind` is `persona` (default) or `furniture`. A desk is `furniture`, with a fresh
  address; one that carries anything but desk items refuses `actor_kind_mismatch`.
- **No surface before the write.** A refused write creates nothing.

`office_lock` is a file lock and is not reentrant: inside it call the `_locked` half of a method.

### The placement verb — where an unaimed create lands, and what it hands back

`perform_agent_create` and `perform_agent_place` (`agent_lifecycle/perform.py`) are one sequence: the
refusals, then the agent or seat, its chat, and its desk. The desk is asked by a dry run first, so a desk
the office refuses makes no agent; the order and what a retry does are
[05 §9](05-chat-turn-lane.md#9-the-agent-create-path)'s.

**`position` absent or `null` means "I did not aim"**, and `office/layout_policy.py` answers: the first free
slot in the request's folder, from the world origin `(0, 0)` upward one row (`ROW_SPACING`) at a time, and
to the next column after `ROWS_PER_COLUMN` (5): to the right first, then on the left half. A row is as high as a
figure with its name, a column as wide as a long name. When the floor has no such place left (45 agents), the next
ones stand closer on it, where names may touch, and only a full floor (250) sends one beyond its edge. Agents placed
at an earlier step stay, and a new one keeps clear of them. An aim is written as sent; a malformed one refuses `position_invalid`. The cases are
`tests/fixtures/office_layout/cases.json`; read that folder's README before you change a constant.

**The slot is chosen inside the lock that writes it.** The store hands the policy the live actors
(`position_policy`), so two creates at once never take one slot; the one being placed is left out, or each
retry would move it a slot. An actor file that will not decode can cost
one overlap; it does not stop the add. A payload with several items is refused, since one point cannot
answer for them.

**The placement id must end in `_agent_<8 hex>`** (or the older `_agent_<number>`): it is how both
repositories tell a placed agent from an operator channel (`vocabulary/persona_records.py`;
`EterniaLauncher/packages/agents/eternia_hermes_adapter/lib/src/instances/agent_identity.dart`). Any other id refuses
`placement_id_not_discriminable`. An unknown persona's refusal names the ones that can be placed.

**The answer** is `{persona_instance_id, persona_id, profile_id, placement_id, display_name,
default_chat_session_id, workspace_id, actor_key, revision, position, actor, actor_fresh, phases,
idempotent_replay}`. `actor` is the stored row in the shape `runtime.office.get` renders: adopt it, not
your prediction. On a replay it is read again, and `actor_fresh: false` says it could not be. A create with
no workspace makes the agent alone, with no seat, chat or place. The create makes no desk furniture.

### Two tiers write skills, and only the template one reaches the next placement

An agent (persona) has a skill set, the template; a seat may have its own. A skill is named by a pointer,
`local/<skill>` or `realm/<realm>/<skill>`.

- **The template:** `runtime.persona.set_skills` or `harness persona set-skills <persona_id>`. It replaces
  the whole set. Seats that have none of their own follow it at once, not only new ones.
- **One seat:** `runtime.persona.instance.update_profile` or
  `harness persona instance update-profile`.

| A seat's `skill_overrides` | What it runs with | Written by |
|---|---|---|
| a list | exactly that | `--skill a --skill b` |
| `[]` | none | `--clear-skills` |
| `None` | the template, read at every use | `--inherit-skills` |

Saying nothing is never a write: `nothing_to_write`. Two of the three at once: `conflicting_args`. A blank
list: `invalid_value` (use the clear flag). An agent with no stored record: `persona_not_persisted`. An
older `issued_at` than the last skills write answers `status: superseded`; the clock is the skills' own, so
a model change never blocks one. A skill this machine cannot find is written and named in `unresolved`:
refusing it would make a shared agent uneditable here.

### The inverse — one call takes an agent off the level, and says what left

`runtime.agent.retire` and `harness persona instance retire` (also spelled `delete`) both run
`agent_lifecycle/agent_retire.py::perform_agent_retire`. It archives the agent's record to
`persona_instances_archive/<ts>_retire/` and every actor bound to it. Its chats stay.

- **What left:** `archived_actor_keys` names each actor taken off, `office_archive_failures` each one that
  was not (`{actor_key, workspace_id, error}`; `actor_key: null` when the map itself could not be read). An
  empty list means everything is off. A failure never undoes the retire.
- **Refused:** `not_found` for an id that never existed, `4090 instance_active` while the agent runs.
- **Twice is fine.** The second call answers `already_retired: true`, archives any actor that came back
  since, and carries `first_attempt`, the first call's stored answer (`receipts/<instance id>.json` in the
  archive folder; it is a subfolder because every `*.json` beside the record is read as a tombstone).
- `correlation_id` goes to the `office.actor.removed` event and back in the answer.

## What the office rows account for

`office/projection.py::project_office` is the one projection: `runtime.office.get`, the subscribe baseline
and `harness office` read it, under the office lock. A list can be short in two ways, and it says both:
`actors_truncated`, the ones past our bound of 200, and `actors_unreadable`, files that would not decode.

`runtime.office.subscribe` sets its watch before it reads the baseline, so no write is missed. Every
office write in the workspace pushes `runtime.office.patch {workspace_id}`, with no content: read again
([03](03-transport-and-wire.md#agent-map-and-documents)). A workspace with no surface answers "unknown
workspace", never an empty map, and stays watched, so the first agent placed there is pushed; each push asks
again whether the watcher's account may read the workspace. Copying a workspace warns `office_actors_unreadable` for the actors it had
to skip.

## The todo board

A workspace's board is the `type: queue` notes of every repository it binds: `<bound path>/<brain
dir>/*.md`, the folder named by the slot's `context.brain_dir` or found as
`*_Brain/20 — Active Initiatives`. A row of those notes is the task; nothing is copied, and a task is keyed
by its slot and ID. The calls are `runtime.work.*` ([03](03-transport-and-wire.md#native-work-methods)).

**The workspace's own brain** (slot `brain`, `Work_Brain/`) stands beside those. A missing one is reported,
never made by a read: `runtime.work.create_brain` makes it, on this machine
(`<store_root>/work/<ws>/default_brain.json`), with no remote. There is also one personal board per person,
`personal`.

**A remote only when the person asks**, never silently: `create_brain` with `promote: true` makes a private
`eternia-work-<workspace>` repository in the machine's GitHub account, pushes the brain and records its
address (`work_store/brain_promotion.py`). A repository already there is refused `remote_exists`, never
adopted. Before that `capabilities` says `needs_git_account` or `remote_offered`; a refused press reads
`remote_refused`, and the next press tries again. The slot is then declared, or, where this machine may not
publish the realm, waits for Eternia's next `slots.declare`. A second machine clones a declared brain
instead of making one, and moves the rows it already had into it with their IDs, once the press named them (`join`).

**Every write** (`work_store/writer.py`) is one row and one commit:

1. Hermes keeps its own worktree of each repository
   (`<store_root>/work/<ws>/worktrees/<slot>-<checkout token>`), holding only the brain folder. The person's
   checkout is not touched, except that a brain with no remote moves its checked-out branch forward.
2. It resets to the tip, fetched first only for a claim or a new worktree (with edits not sent yet: rebases them onto it), and answers a `request_id` that one of the newest 5,000 commits carries. Only
   the board the row is on is asked for its rules: another repository that is slow or gone refuses nothing here, and a stale board offers nothing on its own rows alone.
3. It checks the row at the tip: a claim wants it free; anything on a taken row is its holder's or the
   person's.
4. It edits one line by ID, never a text merge. A note whose rows break the grammar is not edited
   (`grammar_invalid`).
5. It commits under Hermes's own name: that is the save, and the caller is answered. The push follows on one thread per
   worktree. What waits is what the branch holds past the remote's (`refs/hermes/unsent/<worktree>` marks where), so a
   restart sends it on (`send_unsent`), and nothing runs while nothing waits. When a teammate pushed first, those commits
   are rebased. Git calls edits of neighbouring rows a conflict: the commit is then made again row by row, by ID. One whose
   own row moved is kept at `refs/hermes/attention/<worktree>/<id>` until the person dismisses it. A claim is pushed before
   its answer; a refused push starts again from the fetch, at most 8 times (`push_contended`).
6. Done means the row is deleted; the commit's `result:` is what `runtime.work.inspect` answers as `ending`.

**Running a row** (`work_store/engine.py`). A claim or a schedule starts the agent's turn at once; there is
no ticking engine and no run record. The row `**TAKEN <date> persona:<instance id> on <machine>**` is the
whole state: it runs while that agent's chat holds a turn or a goal naming the row. A start needs the agent
on this machine and a free place under the workspace's limit (`max_concurrent_lanes`, else 4). The agent
marks its own row with `work_row` (done, release or set_status). One it never marks stays claimed, except
when its turn never reached the chat's owner: `settle_runs` releases it. `goal_mode: until_done` keeps the
run going until done.

## Invariants

1. **A refusal is final; only "unavailable" may be tried another way.** A second door is not a second
   chance at a guard.
2. **No clock crosses the wire.** Spans the server measured are sent as they are.
3. **A client's stated reason is evidence, never authority.** No branch reads it.
4. **A desk is furniture:** one kind, any number, nobody's. Its `persona_id` is an address, so nothing may
   ask whether an agent "already has" one.
5. **The surface's `revision` does not move when an actor does**, and must not: it guards the folder list,
   and every drag would make that guard stale.
