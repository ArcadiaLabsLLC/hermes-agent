# 02 — Runtime Data and Shapes

Where runtime state lives, what shape it takes, and which artifact is authority
for which question. Three storage families answer three different questions: an
append-only **event log** that owns ordering, a tree of **atomic JSON stores**
that own durable entity state, and per-profile **SQLite** that owns chat
sessions. Everything a surface reads is a *projection* over those three — the
snapshot core — and every projection is rebuilt, never incrementally maintained.
Chat is the only lane; the goal/task mission lane was removed 2026-07-30.

---

## The store root

`paths.store_root()` (`agent_runtime/install_roots/paths.py:12`) resolves the runtime root —
live, `X:\Eternia\hermes-namespaces\acct-26858805fff7de3b\agent-runtime` — a namespace's store since the
account namespace was seeded from the base root on 2026-10-20 (the base root's own `agent-runtime` is a stale
copy); machine → install → namespace → store is drawn in
[the naming and address map](planned/naming-and-address-map-2026-10-25.md). Every durable JSON write in this tree
goes through `utils.atomic_json_write` (stage a temp file, `os.replace` it into
position). That discipline is what makes the stat fingerprint below sound: a
rename always moves the target's mtime, even for a byte-identical rewrite.

Directories present in the live root, with the module that owns each:

| Path | Owner | Shape |
| --- | --- | --- |
| `events.jsonl` | `agent_runtime/store/events.py`, `paths.py:240` | the base-0 slice — the live file until the first rotation, **sealed** after it (live: `end_offset` 81417412) |
| `events_archive/` | `agent_runtime/store/event_rotation.py` | where every post-rotation slice is minted (`:258`) — including the **live, actively-appended** one (live: `events.81417412.jsonl`); sealed slices here are immutable and offset-load-bearing |
| `events_manifest.json` | `event_rotation.manifest_path()` | slice table (below) |
| `persona_instances/` + `_archive/` | `paths.py:20,24` | one `personainst_*.json` per instance |
| `persona_assignments/` + `_archive/` | `paths.py:37,41` | persona↔channel bindings |
| `persona_chat_mint_receipts/` | `paths.py:45` | durable idempotency receipts for server-minted chat roots |
| `persona_chat_leases/`, `persona_chat_clarify_tickets/` | `agent_runtime/chats/sessions/persona_chat_continuity/lease.py::persona_chat_root_lease`, `agent_runtime/chats/sessions/persona_chat_continuity/clarify_tickets.py::PersonaChatClarifyTicketStore` | per-chat leases and clarify tickets |
| `mission_chat_turns/` + `_archive/` | `mission_chat_turns/storage.py:33-42` | one `<safe_session_key>.json` + `.lock` per chat |
| `mission_chat_steer/` | `mission_chat_steer.py:328` | per-session steer drops |
| `tool_turn_context/`, `queued_skills/` | `tool_turn_history.py:132`, `agent_runtime/skills/queued.py` | per-turn tool context; skill inbox |
| `prompt_observability/` | `paths.py:450` | one `ctx_<id>.json` per captured prompt context |
| `prompt_observability_catalogs/` | `paths.py:454` | content-addressed `<hash>.json` skill catalogs, written iff absent |
| `prompt_observability_index.json` | `paths.py:468` | latest-pointer cache; **never authority** — a corrupt index falls back to a directory scan |
| `agent_create_reservations/` | `paths.py:54` | recorded-progress receipts for `runtime.agent.create` |
| `boards/`, `office/`, `workspaces/`, `realms/`, `agents/` | `paths.py:81,132,73,77,228` | Mission Board / Office / topology entities |
| `levels/` | `paths.py:302`, `agent_runtime/realms/sync/level_sync.py` | one `<workspace token>.json` per workspace LEVEL — the launcher's `SceneSerializer` bytes VERBATIM. hermes validates only that it is UTF-8 JSON carrying a `version` and reformats nothing; realm-synced whole-document (adopt / converge / keep-local / HOLD) |
| `flow_graphs/` | `checkpoint.py:62` | checkpoint flow graphs |
| `realm_sync/`, `realm_sync_state/` | `realm_sync/git.py` (`_sync_repo_path`), `realm_sync/sidecar.py` (`realm_sync_sidecar_path`) | per-realm git worktrees + sync state |
| `serve_read_model/` | `core_cache/vocabulary.py::CORE_CACHE_DIRNAME` | the persisted snapshot core (below) |
| `derived_cache/` | `paths.py::DERIVED_CACHE_DIRNAME` | derived per-machine caches a new process reads instead of redoing work: `skill_frontmatter.json` (parsed SKILL.md frontmatter keyed by file stamp, `parse_cache.DiskTier`, flushed on the idle keeper's tick; D1.05 CF-2). Out of the core fingerprint and of realm sync by that constant |
| `serve_instances/` | `serve_registry.py` (`SERVE_INSTANCES_DIRNAME`) | one `<pid>.json` per live serve, one `<pid>.ended.json` per serve that ended, one `<pid>.stderr.log` per `--service` runtime (below) |
| `deleted_archive/`, `migration_backups/`, `wt_reaped_patches/`, `locks/` | `paths.py:302`, `default_scope.py:552`, `delivery_directive.py:58` | archive-never-delete and lock trees |

An office actor file (`office/<ws>/actors/<key>.json`) is written by one store method,
`office_store/actor_writes.py::upsert_actor`, whose payload carries an additive, optional
`actor_kind` (`RT-GENERIC-DESK-WRITE-PAYS`, 2026-10-19): `ActorKind(StrEnum)` in
`office_store/models.py`, two words — `persona` (default, absent) and `furniture` (a generic desk,
whose `persona_id` is its own `desk_<8 base36>` address, CONTRACT 43). It is read by
`office_store/normalize.py::normalize_actor_kind` (an unknown word is `ActorKindInvalid`,
`actor_kind_invalid`) and decides the write, not the file: the actor file does not store it.

`paths.py` also declares `runs/`, `incidents/` and
`prompt_observability_archive/`. None exist in the live root — they are created
on first write, and a store with no such write has no directory.

One more path helper resolves to a file that can no longer exist:
`paths.snapshot_path()` → `snapshot.json` (`paths.py:275`). Its writer was
deleted at Stage 6 (2026-08-22) with the read-model lane, so the helper now
answers *where a legacy copy would be* rather than where a live file is. It is
kept deliberately: without it, a store that ran `harness snapshot` before the cut
has an orphan nothing in the tree can name. `read_model.db` was the other such
file and has no helper at all any more — `ReadModel` is deleted.

### The namespace manifest and the store epoch (`namespace.json`)

A namespace (`<namespaces dir>/<id>/`, 04 § "Before Stage 1 — the profile namespace") is named by its
`namespace.json`. Both editions open ONE shared namespaces dir — the launcher hands every child of
either edition the same `HERMES_NAMESPACES_DIR` (launcher plan
`EterniaLauncher/docs/archive/embedded_hermes/EDITION_SWITCH_NAMESPACE_STORE_2026-10-20.md` §2.1;
rule page `EterniaLauncher/docs/embedded_hermes/subsystems/EDITION_STORE_2026-10-20.md`) — so the
manifest records which store shape last wrote it:

| Key | Written by | Shape |
| --- | --- | --- |
| `schema`, `id`, `created_at` | `namespace_bootstrap.ensure_manifest` (first resolve), `namespace_admin.reset` | `1`, the id, ISO time |
| `seeded_from`, `seeded_at`, … | `namespace_seed.seed` | the one-time seed's receipt |
| `epoch` | `ensure_manifest` and `reset`/`seed` (this build's epoch), a consented raise at serve boot | `{"value": N, "raised_at": …, "raised_by": {"commit", "edition", "hermes_version"}}`; ABSENT means epoch 0 (every namespace made before 2026-10-20); a block that does not parse is treated as newer |
| `last_written_by` | every open by a serve | `{"commit", "edition", "hermes_version", "at"}` — provenance, never compared |
| `secure_store` | the first OS-secure-store bind in the namespace (`hermes_cli.fork_install.desktop_secure_store`) | `true`: sign-ins live in the OS secure store (`<namespace>/secure-store`) and EVERY edition binds it, whatever its own `auth.os_secure_store` says — the bundled edition moves plaintext `auth.json`/`.env` in and unlinks it, so a file-reading edition would otherwise be signed out (RT-NAMESPACE-SECURE-STORE-SHARED) |

**The rule** (owner 2026-10-20): the guard compares a breaking-change EPOCH, never the version.
`agent_runtime/store_epoch.py` is the one authority: `STORE_EPOCH` (what this build reads and writes,
always `1 + count(breaking entries)`), `MIGRATION_REGISTRY` (one entry per store-shape change:
`{id, date, store, breaking, reason, pins_sha256}`, a breaking one also `raises_to`), and
`python -m agent_runtime.store_epoch` → `{"schema": 1, "store_epoch": N}` for the release lane. An
additive change never raises the epoch. `agent_runtime/store_shape_pins.json` pins the shape an older
edition reads (`SCHEMA_VERSION`, the `SCHEMA_SQL` digest, `TURN_RECORD_SCHEMA_VERSION`,
`CURRENT_RUNTIME_SCHEMA_VERSION`, every `models.py` `schema_version` default, the `paths.py` path
table); `tests/agent_runtime/test_store_epoch_gate.py` reds when a pin differs from the tree, and
again until the newest registry entry names the re-pinned shape — so a shape change is always a
recorded `breaking: true|false` decision. The verdicts are 04's.

**Which install serves the store** (RT-NAMESPACE-OWNER-INSTALL-STAMP): the socket-owner record and
every `serve_instances` row carry `install {base_root, edition}` beside `namespace`
(`agent_runtime.install_roots.namespace.store_identity`; `edition` is the build stamp's, `bundled` or `developer`).
A contender that finds a live owner reports `lock_held_by` with `owner_install` — the owner's block —
so the launcher can name the edition holding the store; the takeover-on-drain rule is unchanged.

### serve_instances — the row, the end-reason sidecar, and the service log

Three file shapes, one directory. `<pid>.json` is the REGISTRY ROW: written at
boot, removed on any clean exit, classified at read time by
`list_serve_instances` (see `04-boot-and-lifecycle.md`).

`<pid>.ended.json` is the END-REASON SIDECAR (RL-16, 2026-09-05,
`serve_registry.py` "the end-reason sidecar"), written on the way out through
the same `write_json_atomic` helper the row uses:

```json
{
  "reason": "drained",
  "at": "2026-09-06T01:26:35.245Z",
  "boot_id": "1cb3ba7986944cff9968e67f7124bb67",
  "pid": 39584
}
```

Four keys, no `schema_version`: a fifth would be a fact about a process that no
longer exists to be asked about it. The vocabulary is CLOSED — `drained`,
`shutdown_op`, `stdin_eof`, `ctrl_close`, `ctrl_c`, `sigterm`, `parent_exited`,
`logoff`, `unknown_exit`, plus the one open-ended `uncaught:<ExceptionTypeName>` — because
the launcher's runtime sheet switches on it; a word the recorder does not
recognise is written as `unknown_exit` rather than passed through to an
operator's screen. Which ending writes which word is tabulated in
`04-boot-and-lifecycle.md`.

Three properties are load-bearing:

1. **It is a separate file** because the row is REMOVED on a clean exit and the
   reason has to outlive that removal.
2. **Absence is a reading.** `TerminateProcess` (a `taskkill /F`, a Job kill)
   runs no code in the target and writes nothing, so a stale row with no
   sidecar says *something killed this without asking* — the launcher words it
   `ended=absent`. Nothing may write a placeholder for an end it did not
   observe.
3. **Every reader of this directory filters the suffix.** `list_serve_instances`
   is the single scan the rest of the tree is built on (`resolve_socket_target`
   → `harness serve connect` and the launcher's `local_serve_attach`,
   `prune_stale_serve_instances`, `harness status`'s `serves=` count), and a
   sidecar read as a row is a pid-less record that classifies `unknown` — the
   fail-safe direction, and therefore silent. Since RL-19 the filter is a tuple
   (`_NON_ROW_SUFFIXES`), and the `.stderr.log` below is excluded twice over: it
   is not a `.json`, and it is named there anyway.

Retention is a boot-time floor: `prune_serve_ended` keeps the newest
`SERVE_ENDED_RETENTION = 20` by the record's own `at` (never mtime — a copied or
restored store's mtimes say when it was moved), because nothing ever consumes a
reason. It is blind to rows by construction.

`<pid>.stderr.log` is the SERVICE RUNTIME'S OWN STDERR (RL-19, 2026-09-06,
`serve_registry.py` "the service runtime's stderr"). Written only under
`--service`, opened by `open_serve_stderr_log` at boot — line-buffered UTF-8,
truncated per pid, never closed — and carrying one header line before anything
the runtime says:

```
# harness serve --service pid=8476 boot_id=e64d4601872544e694530de3b34586b0 build=f7b89826eb28eb825a2c99029887b857c01ce8f2 started=2026-09-06T09:55:48.649Z
```

It exists because RL-17 hands the launcher's runtime three `DEVNULL` handles: a
pipe nobody reads is a runtime that blocks on its first full buffer (the older
defect), and the price was that everything it wrote to stderr went nowhere.
Measured 2026-09-06: an uncaught fault in a serve child leaves NO traceback on
any channel — the harness dispatch turns it into an error envelope the `--ndjson`
serve never emits — so `serve_loop`'s uncaught arm writes the traceback into this
file itself, beside the `uncaught:<Type>` the sidecar records. Two records, one
death: the reason and the cause, joined by `boot_id`.

Not a contract and not parsed — the header is read back for one purpose only,
ordering the retention. `prune_serve_ended` floors this family at the same
newest-20, SEPARATELY from the reasons (pooling them would let twenty service
boots evict every reason a non-service serve wrote). A non-service serve writes
no log at all: its parent is holding its stderr pipe and reading it as frames.

#### Who removed a row: `serve_registry_pruned` (RO-3, 2026-09-06)

The boot prune (`serve_registry.prune_stale_serve_instances`, called once from
`serve_loop` right after this runtime registers itself) was this directory's one
silent writer. It reported only in aggregate — `serve_instances_pruned`, and only
when the count was non-zero — so the question the 2026-09-06 field run actually
asked, *who removed the row for pid 43244 and when*, had no answer on any channel
while `SocketOwnerLock`'s takeover and the end-reason sidecar each had one.

It now emits one event per row it ACTED ON, through the caller's sink (the serve
passes `_service_log`, so the line lands in `<pid>.stderr.log` under `--service`
and reaches the supervisor as an ordinary `stderr` frame otherwise):

```json
{"event": "serve_registry_pruned", "action": "removed", "pid": 43244,
 "reason": "stale_dead_pid", "classification_reason": "pid_not_running",
 "by_pid": 11728, "row_boot_id": "1cb3ba79...", "boot_id": "e64d4601..."}
```

Four things are load-bearing, and each is a rule a neighbouring lane already
follows:

* **`action` is three words** (`SERVE_REGISTRY_PRUNE_ACTIONS`): `removed`,
  `refused` — a recycled or unclassifiable row the prune deliberately KEEPS, the
  ruling's "and what it refuses" — and `remove_failed`. A deletion count cannot
  carry the middle one, and a surviving recycled pid is exactly what an operator
  wants told.
* **The vocabulary is `classify_serve_instance`'s, not a second one.** `reason`
  is the classification verbatim (`stale_dead_pid` / `stale_recycled_pid` /
  `unknown`) and `classification_reason` its finer word — the same two keys the
  aggregate report's rows already carry.
* **A `live` row says nothing.** That is this boot's own entry on every boot, and
  a line every boot is how a channel stops being read. The pruner's OWN row,
  matched by `boot_id`, says nothing whatever it classifies as. Its command
  line is only a hint, and under pytest, or in a checkout whose path lacks
  `hermes`, it reads `cmdline_not_serve_like` (2026-09-24).
* **`boot_id` is the PRUNER's**, so an event joins that boot's `ready` frame the
  way `serve_instances_pruned` does; the pruned row's own boot rides as
  `row_boot_id`. Best effort throughout: a sink that raises changes nothing about
  what the prune removed or kept.

Ordering moved with it: `open_serve_stderr_log` is now armed BEFORE the prune,
not after. Armed after, a `--service` runtime's verdicts went to the `DEVNULL`
stderr RL-17 hands it — which is the silence this event exists to end. The real
`--service` boot that removes a planted dead row and leaves the line in its own
log is `tests/agent_runtime/test_serve_socket_child_e2e.py::test_a_service_boots_and_writes_what_its_prune_removed_into_its_own_log`.

---

### mission_chat_turns

One file per chat session, `mission_chat_turns/<safe_session_key>.json`, holding
that session's `{client_message_id: record}` map, plus a co-located
`.lock` (`mission_chat_turns/storage.py:30-41`). Concurrent turns in *different* chats
never contend. The filename is a sanitized 80-char prefix plus a 12-char sha256
suffix, keeping the total under the Windows `MAX_PATH` budget
(`mission_chat_turns/storage.py:52-57`). The pre-2026-07-17 single-file monolith is
split once on first read/write and renamed to `mission_chat_turns.legacy.json`,
never deleted — that file is still on disk live. Retention is
`_RETENTION_MAX_TURNS_PER_SESSION = 100` turns per session (`:72`, applied
`:800-806` inside the per-session lock), which must stay comfortably above the
projection's displayable tail — `MAX_PERSONA_CHAT_MESSAGE_TAIL = 40` in
`agent_runtime/chats/sessions/persona_chat_history/vocabulary.py` — or a displayable agent row loses its
`turn_elements` (`agent_runtime/chats/sessions/persona_chat_history/curation_state.py`, which joins them through
`mission_chat_turn_elements` once per logical turn and attaches the list only to that turn's LAST
visible agent row — its earlier `:assistant:<n>` step rows carry text only); plus an opportunistic session-file GC under
`mission_chat_turns.gc.lock`. `_MAX_ELEMENTS = 80` (`:65`) is a DIFFERENT bound:
it caps the `elements` list inside ONE turn record (`_safe_elements`, `:1272`),
not the turns a session keeps. Live counts (2026-08-22): 50
session files, 234 locks, beside 18 persona instances and 19 prompt contexts.

---

## The event log is the ordering authority

`event_offset` is a **byte position**, and every watermark in the runtime is one.
`parity.events_watermark` (`agent_runtime/parity.py:284`) reads it via `stat`, in
O(1), without scanning the log.

**An unreadable log yields `None`, never `0`** (`parity.py:244-256`). Zero is the
single most damaging value the field can carry: every reader treats it as a real
position, so a swallowed stat error replays the entire log as fresh activity.

`read_model.snapshot_watermark` used to restate this rule on the write side and
was deleted with its module at Stage 6 (2026-08-22). The rule did not go with it
— it is a property of the producer, and `parity.events_watermark`'s docstring is
now its only home, which is why that docstring states the argument in full rather
than pointing at a neighbour.

### Rotation preserves logical offsets

`agent_runtime/store/event_rotation.py` seals slices in place rather than renaming or
truncating, because on Windows `os.replace` of a file with an open handle raises
`PermissionError` and a paused `iter_from_offset` generator holds exactly such a
handle across yields (`event_rotation.py:33-44`).

    logical_offset(x) = slice.start_offset + byte_position_within(slice)

The manifest lists sealed slices as `(file, start_offset, end_offset)` plus one
open-ended live slice carrying `base_offset` (`SliceRef`,
`event_rotation.py:76-86`). `offset_reads()` (`:190`) resolves which slice a
logical offset lives in and seeks there; `log_end_offset()` (`:181`) is
`live.start_offset + live_size`. Every existing reader keeps working unmodified
and stored watermarks resolve exactly as before. With no rotation the manifest is
absent, the single live slice is `events.jsonl` at base 0, and logical == byte
offset. Live cap: `DEFAULT_ROTATION_CAP_BYTES = 16 MiB` (`event_rotation.py:63`),
overridable by `event_log.rotation_cap_bytes` or the env equivalent. Live
manifest, verbatim:

```json
{"version":1,"slices":[{"file":"events.jsonl","start_offset":0,"end_offset":81417412}],
 "live":{"file":"events_archive/events.81417412.jsonl","base_offset":81417412}}
```

`CachedEventLog` (`events.py:323`) reads the log once per build and serves every
`for_task`/`for_session`/`tail` from the cached lines, concatenating slices
oldest-first so the flat cumulative byte position *is* the logical offset. It is
a point-in-time view by design: appends made during a build are not reflected,
and the next builder observes the changed size/mtime and loads a fresh view.
The uncached `EventLog.for_task`/`for_session` read each slice from its end in
1 MiB chunks (`events._reversed_slice_lines`), newest slice first, and stop at
`limit`; the lines are exactly `reversed(read_text().splitlines())`, so a
newest-N trace read costs the tail it needs, not the 11–81 MB slice.

---

## SessionDB — `state.db`

`hermes_state.SessionDB` owns chat sessions and lives at
`get_hermes_home() / "state.db"` (`hermes_state.py::_default_db_path`) — **per profile**,
not in the store root. Live: 10 of the 11 profile directories under
`.hermes/profiles/` carry one — `profiles/unbounded/` has none — plus a root
`.hermes/state.db`. The path is resolved at
call time, not at import: freezing it at import let a test that only set
`HERMES_HOME` write into the developer's live profile
(`hermes_state.py::_ensure_test_isolation`).

Journal mode is `WAL` by default, resolved by `resolve_journal_mode()`
(`hermes_state_wal.py::resolve_journal_mode`) from `database.journal_mode` in `config.yaml`.
`hermes_state_wal.py::apply_wal_with_fallback` falls back to `journal_mode=DELETE` when the
filesystem cannot support WAL's shared-memory and byte-range locking (NFS,
SMB/CIFS, some FUSE, WSL1) — and it treats a `PRAGMA journal_mode=WAL` that
returns a non-WAL mode *without raising* as a refusal, because that
PRAGMA is a query-that-sets. The upstream guard also refuses unsafe WAL use
with vulnerable SQLite builds; `hermes_state_wal.py::is_sqlite_wal_reset_vulnerable`
and `apply_wal_with_fallback` own that decision. Deployment must verify the
linked SQLite version rather than disabling the guard. The snapshot's `persona_chat` section reads this
database through `chat_session_db.open_chat_session_db` (`agent_runtime/snapshot/details.py::_default_persona_session_db`).

---

## The snapshot core

A **core** is one dict: the whole read model for the runtime, built by
`build_snapshot()` (`snapshot/build.py:49`) from the three storage families above.
Top-level sections include `summary`, `runtime_default`, `runtime_config`,
`migration`, `prompt_observability`, `repo_scopes`, `workspaces`, `realms`,
`boards` / `boards_unreadable`, `offices` / `offices_unreadable`,
`running_work`, `persona_chat`, and `parity`.

Seven sections are timed and land in `parity.sections_ms`: `events`,
`agents_readiness`, `prompt_observability`, `boards_offices`, `running_work`,
`persona_chat`, `parity` (`snapshot/sections.py:89-218,1030,1097`).

`parity` is the frame's self-describing provenance envelope
(`snapshot/envelope.py:329-357`), keyed in build order: `contract_version`,
`generated_at`, `redaction_mode`, `redaction_observed`, `build_ms`,
`sections_ms`, `snapshot_bytes`, `event_log_bytes`, `projection_age_ms`,
`watermark`, `runtime_root`, `resolution`, `profile`, `capabilities`,
`freshness`, `completeness`, `drops`, `warnings` — plus `core_source` and
`frame_source`, stamped afterwards by the core cache and the read-model
resolver.

**Generations and coalescing.** Builds inside a process are numbered; concurrent
callers coalesce. The coalescer is deliberately strict — a caller arriving while
a build runs waits for the *next* build, never the in-flight one, because an
in-flight build began earlier and may miss writes the caller already observed.
`accept_inflight=True` opts out, and both non-test callers are the same
boot-hydrate lane — `hydrate_frame` (`agent_runtime/stream/frames.py::hydrate_frame`) and the `stream_frames`
boot job that drives it (`agent_runtime/stream/session.py::stream_frames`) — because the hydrate's payload carries its own
watermark and the stream tails from exactly that offset
(`agent_runtime/snapshot/build.py::build_snapshot`). Roles:
`BUILD_ROLE_LED` / `RODE` / `SHARED_NEXT` / `CACHE` / `REUSED`
(`snapshot/receipts.py:136-165`).

`agent_runtime/demote_core_reuse.py` adds a second, *sequential* saving: one
demote build's core reused by the next demote build **at the same event offset**.
Its claim is about position, not time — which is what makes it safe where riding
an in-flight build is not.

### The build receipt

One line per **actual** build, emitted by the caller that ran it
(`_log_snapshot_build_core`, `snapshot/build_log.py:33`); every other line about a build
is a *wait*. Format, pinned:

```
snapshot_build_core role=%s caller=%s generation=%s build_ms=%s offset=%s sections_top=%s pid=%d
```

`pid` rides last deliberately — it is the join key between a launcher boot
receipt and a serve's `agent.log`. `sections_top` is the three most expensive
sections as `name:ms`, sorted cost-descending then by name, so consecutive boots
of the same shape print the same string and a diff means the shape moved
(`snapshot/receipts.py::_sections_top`). A sibling receipt splits the misleading `agents_readiness`
number into its two halves: `snapshot_agents_readiness walk_ms=%d
tool_visibility_ms=%d walked=%d pid=%d` (`snapshot/build_log.py:88`). The often-quoted numbers for
that split — 4,001 ms first build (3,054 tool visibility / 947 walk) against
183 ms steady state (36 / 146) — are the **bench from `25cd488d33`'s commit
body**, 5 personas against the operator's profiles root, and appear in no live
log. The live 2026-08-22 splits are `walk_ms=2133 tool_visibility_ms=2232` on
the cold boot (pid 30588) and `walk_ms=769 tool_visibility_ms=26` warm
(pid 32164).

**The walk binds each persona's profile CONTEXT-LOCALLY.**
`profile_readiness_for_persona` enters `profile_context.persona_profile_context`
(context-local only since its env mirror retired after run-serialization S5; the
walk's old `persona_profile_scope` entry point folded into it): it installs the ContextVars
(`set_hermes_home_override`, `set_hermes_auth_home_override`, the head-home
recording) and writes **no** `os.environ`. That matters because this walk runs
on the snapshot builder thread every 2–4 s in the same `harness serve` process
that hosts chat turns, and takes no `profile_runner.WORKDIR_LOCK` — so under
the old env mirror every ambient `get_hermes_home()` reader on every other
thread resolved the WALKED profile for the width of the walk. Measured cost of
that (2026-08-23 turns): a bundle-free turn built context in 453 ms, while turns
overlapping a walk billed 1,796 / 2,343 ms with `visibility_bundle_builds=3/6`,
because `chat_lane_bundle`'s key carries the ACTIVE `config.yaml`'s
`(mtime_ns, size)` and the race moved *which file that was*.

It is sound because the walk reaches no env-pinned reader: it spawns no
subprocess and drives no plugin; its skill, config and machine-root reads
resolve through `get_hermes_home()` (ContextVar-first) or an explicit path;
`get_default_hermes_root()` collapses to the same answer either way, because a
binding's `profile_home` is always `<root>/profiles/<name>`; and the one raw-env
reader it does reach — `hermes_cli.auth._global_auth_file_path`, on the provider
probe — now reads `agent_runtime.install_roots.profile_home.get_hermes_auth_home()`, which resolves the
ContextVar first and the `HERMES_AUTH_HOME` env var second. Upstream's credential readers reach
the bound owner through the providers door (`provider_secret`, `provider_credential_file`,
`provider_configuration`, in `agent_runtime/providers/credentials.py` and `configuration.py`),
which never runs plugin discovery; unbound, each takes the native path (the provider-access port
and its plugin registrar were deleted 2026-12-11; `archive/v0216-plugin-discovery-seams.md` §1). The named residue is
`HOME`: POSIX `os.path.expanduser` has no context-scoped hook, so a `~` expanded
under the binding (a `skills.external_dirs` entry, the `~/.codex` / `~/.qwen`
singletons) resolves to the process home rather than `<profile>/home`. Inert on
native Windows, where `expanduser` consults `USERPROFILE`.

**So does the prompt-observability section**, and it is the more expensive half:
`snapshot_prompt_observability` enters a binding once per roster instance
(`mission_chat_prompt_observability`'s `skill_profile_context`), and that section
bills `prompt_observability:4520` against `agents_readiness:4366` on the
2026-08-22 cold boot. Same switch, same reason. This site also has a **second
lane**: `persona.chat_turn_message._cmd_mission_chat_message` calls the same function at
`observability_built`, *before* `profile_runner` installs its own locked
binding — so under the env mirror a chat turn was rebinding the process for every
concurrent turn and for the builder, not only the other way round. Both lanes are
fixed by the one switch.

Its branch audit lands in the same place as readiness, with one axis doing more
work. Reached from inside the binding: no subprocess, no plugin dispatch, and no
`hermes_cli.auth` path at all (this block runs no provider probe, so the
`HERMES_AUTH_HOME` reader is not even reachable here). Skill discovery resolves
through `get_hermes_home()` — `skills_tool._skills_dir`, `skill_utils.get_skills_dir`,
`get_config_path` — and the per-persona hash check takes an **explicit**
`hermes_home=` from `resolve_persona_profile`, never the ambient one. The realm
rows are a sidecar file read (`read_realm_sync_sidecar`, "zero git calls in the
snapshot"), and `paths.store_root()` collapses because the env mode exports the
root it resolved *before* the override, which is what the ambient env resolves to
anyway. The identity-prompt, operative-rules, SOUL-overlay and profile-context-file
reads all run **outside** the binding and are unaffected either way.

The one axis that carries weight is `get_default_hermes_root()`, which reads
`HERMES_HOME` raw and is reached five ways from inside the binding
(`get_shared_skills_dir`, `hermes_cli.profiles.get_profile_dir`,
`skills/install.py::harness_skill_destination`, `skills/inventory.py::build_shared_catalog`,
and `skill_utils.skill_source_kind` per resolved candidate). It **collapses**, and
the reason is structural rather than incidental: a binding's `profile_home` always
comes from `get_profile_dir` — `get_default_hermes_root()/profiles/<name>` — and
that function is a fixed point over exactly those paths (a path under the native
home maps back to the native home; a custom `<root>/profiles/x` maps back to
`<root>`; with `HERMES_HOME` unset the profiles root *is* the platform default, so
the written home lands under it). `get_shared_skills_dir`'s docstring states the
same property for its own case. It is pinned by
`test_the_profiles_root_survives_dropping_the_HERMES_HOME_write`, parametrized
over all three ambient layouts, rather than left as an argument in prose.

---

### The contract version ledger

Relocated verbatim from the comment on `contract_version` in the parity envelope (`agent_runtime/snapshot/envelope.py::parity_envelope`) by lane R3 (rule 7 / ruling Q3): every contract-version bump and every KEPT ruling, and the two-part rule that decides them. A change to the snapshot contract adds its entry HERE.

S8 (DEEP SLIM inside live rows): the same history-eviction knife one
level deeper. Goal rows become compact HEADS (heavy detail →
``harness goal detail``); the ``skills_catalogs`` table leaves the frame
(rows keep ``*_ref`` hashes → ``harness skills catalog --hash``); the
``runs`` map keeps only ACTIVE runs (history → ``harness run list``);
``persona_assignments.recent`` and stale ``chat_contexts`` rows are
evicted to pointers; archived operator channels become pointer stubs
(transcript → ``harness task history``). Every eviction is accounted
(typed ``*_ref`` / ``detail_ref`` / ``evicted`` markers), never a silent
absence. S2/S3/S4 shape unchanged. Launcher pin
(kSupportedMissionContractVersion) moves in lockstep.

44 (snapshot residue-slim R1/R2/R5a, 2026-07-17; 43 was taken by the
office-realm-sync landing): the dead ``capabilities`` /
``observability.capabilities`` / ``event_contracts`` / ``blueprints`` /
``blueprint_runs`` frame sections (zero readers in all three repos) are
DELETED; ``persona_instances`` / ``agents`` rows evict the heavy
tool-detail payloads behind a typed ``visibility_ref`` (fetched via
``harness persona-instance detail``) and ``agent_hud_state`` is RETIRED;
45 removes mission rows while retaining chat/runtime graph projections.

46 (S47, 2026-08-01): two emitted fields whose values no code path
could move leave the frame — ``runtime_config.role_envelope`` (the
config block S44's store-family cut left governing nothing, shipping
``enabled: true``) and ``workspaces[].goals`` (a count over an
always-empty seed). Field removals, not section removals, but the
S9/S10 rule is the same: anything that leaves the wire bumps, and the
Launcher pin moves in the same wave.
47 (S56, 2026-08-01): one coherent wave, one bump. Leaving the frame:
every `worker_session` trace (the store is deleted — `status`'s
`worker_sessions` + `active_worker_sessions` rows, the
`observability` worker signals/rows, `dirty_state`'s four worker
counters, `persona_instances[].active_worker_session_id`); the
constant-by-construction repo-bundle wires `repo_bundles` /
`repo_bundle_closeout` / `bundle_queue` / `repo_locks` and the
duplicate `lanes` (doc 19 filed the last two as asserted-constant
debt); `production_envelope` (hand-written prose, several claims false
against this tree) with `swarm` / `swarm_budget`; and SEVEN
`runtime_config` blocks that no production code read —
`continuous_role_sessions`, `enterprise_worker_sessions`,
`normal_worker_flow`, `repo_bundle_routing`,
`simplified_agent_contract`, `swarm`, plus three of the four
`supervision` fields. The persona-instance roster stops being gated on
`enterprise_worker_sessions.persona_instance_runtime` and ships
unconditionally. The Launcher pin moves in the same wave.

48 (S57, 2026-08-01): the S56 reader-gate's `UNRULED_DEBT` bucket is
emptied and the last whole store of the repo-bundle lane goes. Leaving
the frame: TWENTY-NINE `runtime_config` scalars with no production
reader (the `daemon_*` family, the four `live_run_*` budgets, the four
`liveness_*` knobs, the three `artifact_storage_*` watermarks, the two
mission ceilings, the two neko caps, `heartbeat_ttl_seconds`,
`max_actions_per_tick`, `root_node_mode`,
`preferred_goal_execution_mode`, `scope_wait_deadline_seconds`,
`run_lease_seconds`, `tool_wait_timeout_seconds`,
`child_progress_min_interval_seconds`, `deploy_timeout_seconds`) —
all VERIFIED present on the live frame at contract 47, so this edits
the wire rather than only the code — together with the validator arms
that range-checked them, and `migration.counts.repo_bundles`, the last
wire trace of the `RepoBundleStore` deleted whole in the same wave. The
Launcher pin moves in the same wave.

49 (S58, 2026-08-01): ``runtime_config.migration`` was a byte-for-byte
duplicate of the authoritative top-level ``migration`` block. The
Launcher reads neither copy; its supported-contract pin moves in
lockstep with this emitted-field removal.
51 retires the last task/proof migration-count rows and the
run-summary conversation source. The legacy contract-hash wire names
remain compatibility aliases for the event-only registry.

52 (WP-H1, 2026-08-03) ADDS the ``running_work`` section — the first
additive move in several waves, and the reason the pin still has to
travel: the Launcher's ``MissionSnapshotEnvelope.health()`` requires
EXACT equality, so an additive section that arrives under an unbumped
version would be invisible rather than merely unread. The section
carries its own ``sources`` health block and a ``completeness``
accountant row of the same name. The Launcher pin
(``kSupportedMissionContractVersion``) moves to 52 in WP-L1, and the
live venv is refreshed only AFTER that lands — refreshing first
fail-closes the console with a ``newerContract`` banner.

52 KEPT (WP-H2, 2026-08-03) — ``running_work`` gained its sixth lane,
``dispatch``, and this entry records WHY that did not bump. The rule
this ledger actually states is not "any wire change bumps"; it is
(a) anything that LEAVES the wire bumps (the S9/S10 rule, cited at 46),
and (b) an ADDITION bumps when it would otherwise be "invisible rather
than merely unread" — the 52 entry above, where the Launcher had no
parse for the new section at all. Neither applies here: nothing left
the wire, and 52 itself published ``dispatch`` inside
``RUNNING_WORK_KINDS`` with the stated intent that "the wire
vocabulary is complete from the first landing and a consumer does not
have to re-derive it when the lane arrives". What arrives is a sixth
key in a health MAP plus rows carrying a ``kind`` string the version
already declared, both of which a consumer pinned at 52 consumes. The
Launcher pin has also not moved to 52 yet (WP-L1 is pending), so the
section and its sixth lane reach the Launcher in the SAME wave either
way. The constraint this puts on WP-L1 is explicit and load-bearing:
parse ``sources`` as a map and ``kind`` as an open string. An
exhaustive five-lane enum switch would turn this ruling into a
fail-closed frame and would have needed the bump instead.

52 KEPT AGAIN (WP-L2 attribution, 2026-08-03) — the operator
conversation gained a ``harness_delivery`` message ``kind`` and a
typed ``delivery`` sub-block ({dispatch_id, notify_operator}) on the
row a dispatch DELIVERY turn produces. The same two-part rule answers
it: (a) nothing LEFT the wire — the row still projects role="operator"
with the same id/text/timestamps, so a consumer that ignores the kind
renders exactly what it renders today; and (b) it is not "invisible
rather than merely unread" — the Launcher's conversation adapter falls
through unknown kinds to a generic bubble BY DESIGN, and it parses
this one in the SAME wave (WP-L2 lands both halves). The 52 entry
above bumped because the Launcher had no parse for a whole new
SECTION; here the section, the message list and the row are all
pre-existing and already parsed. The constraint this puts on the
consumer is the same one the dispatch lane put there: conversation
``kind`` stays an OPEN string. An exhaustive switch over it would turn
this ruling into a fail-closed frame and would have needed the bump.

52 KEPT, THIRD TIME (WP-L2 review fixes, 2026-08-03) — the
``delivery`` sub-block gained ``state`` (the settled dispatch outcome)
and the ``running_work`` dispatch lane gained terminal ``error`` rows
for completions whose delivery was ABANDONED. Both are additions to
blocks a consumer already parses, on a ``kind`` it already knows, and
both are consumed by the Launcher in the same wave. The reason
``state`` had to be added at all is worth recording: without it an
``error`` dispatch — which ``pending_deliveries`` selects and delivers
exactly like a successful one — was distinguishable from success only
in the prose body, so a consumer would have had to sentence-match to
phrase an honest notification. That is precisely what the typed marker
exists to prevent, so the fix belongs on the wire rather than in the
reader.

53 (Activity ownership correction, 2026-08-04) REMOVES the
``mcp_server`` running-work source and its rows. A connected MCP
transport is reusable capability infrastructure, not a background
task: it can stay warm after the admitting turn settles and several
persona instances can share the same profile/server. It therefore has
no single truthful owner and must not make an idle runtime say
"1 running". Active calls remain visible on their owning chat turn's
tool trace. This is a wire removal, so the contract and Launcher pin
move together under the removal rule recorded at 46.

54 (S70 persona-instance wire prune, 2026-08-09) REMOVES six keys from
every ``persona_instances`` row. Two were duplicate ALIASES that
projected byte-identical values to the canonical key beside them —
``current_work_assignment_id`` (= ``current_assignment_id``) and
``attached_task_id`` (= ``current_task_id``, stored-only and always null on a live
row since RT-TASK-BOUND-MISSION-LANES); ``attached_task_id`` also
leaves the ``state_patches`` projection in this wave, because a patch
lane that kept emitting a key the full rebuild dropped would make the
two lanes disagree about the row's shape. Four were writer-less since
the worker/goal lanes died, with no consumer past a Launcher model copy:
``context_receipt_id``, ``compression_receipt_id``, ``tool_budget_used``,
``watchdog_warning_count`` (these four also leave ``PersonaInstance``
itself; ``serde._coerce`` ignores the stale keys still on disk).

Two fields the deferred-debt ledger grouped with them deliberately DID
NOT move, and the distinction is the point of this entry: writer-less is
not the same as reader-less. ``token_budget_used`` feeds the Launcher's
token-total fallback (``totalTokens ?? tokenBudgetUsed``) and
``last_heartbeat_at`` is read by the Launcher's roster-recency tiebreak
AND re-emitted on the Agent Gateway state frame AND read here by
``classify_orphan_persona_instances`` as the heartbeat HOLD. Dropping
either would silently retire a live consumer, so retiring them is a
reader-side decision that needs its own ruling — not a wire cleanup.
This is a wire removal, so the contract and Launcher pin move together
under the removal rule recorded at 46.

54 KEPT (RT-TASK-BOUND-WIRE-PRUNE, 2026-11-02) — the task-bound wire keys
leave: ``current_task_id`` from every ``persona_instances`` row (snapshot
and ``state_patches`` lanes together), ``kind`` / ``live_mission`` from
every ``persona_chat_history`` row, ``task_id`` from every
``persona_chat_trace`` row and from every ``operator_channels`` row and
its ``conversation``; with them go the ``persona_chat_history.live_mission_shadow``
and ``trace_empty`` warnings, unreachable once no row carries a mission
kind or a task id. Each value was constant on a live frame since
RT-TASK-BOUND-MISSION-LANES (null / ``"chat"`` / ``false``), and the
Launcher removed every reader FIRST (``MC-TASK-BOUND-WIRE-READERS``
``9b9e989969``, ``MC-CHANNEL-TASK-ID-READERS`` ``cdc1613338``), the order
the plan (``planned/task-bound-mission-lanes-2026-10-28.md`` § S4) chose so
the pin need not travel. Why rule (a) does not bump here: it exists so a
consumer that still READS a leaving field learns of it through the pin;
none does, and a bump would fail-close every Launcher at 54 (``health()``
is exact equality) for a change it cannot observe. ``harness_trace``
entries keep their per-event ``task_id`` — that is the event's own field,
not the row key retired here.

54 KEPT (running_work contract/ambient split, 2026-08-09) — the
``running_work`` section stops folding MACHINE-LOCAL state into its
per-source ``detail`` prose, gains a typed ``live_enrichment_error`` on
a source entry, and gains a sibling ``ambient`` block naming the
resolved background-work home. The two-part rule recorded at "52 KEPT"
answers it, and the FIRST part needs stating carefully, because a key
does stop appearing on some entries:

(a) Nothing LEAVES the wire. ``detail`` is not removed — it keeps its
key, its type and its documented meaning ("bounded operator detail,
WHEN hermes attached one"), and on the entries a consumer actually
renders it from (``unavailable`` lanes, where it has always been a bare
exception class name) it is byte-identical. Its presence was ALREADY
conditional on both sides: three of the five lanes ship ``ok`` entries
with no ``detail`` today, and the Launcher models it as
``_string(json['detail'], fallback: '')``. What changes is which values
an optional diagnostic takes on the ``ok`` entries of two lanes — not
the schema. That is categorically different from 46/49/53/54, each of
which deleted a key or a section a consumer modelled and could no
longer find.

(b) The additions are "merely unread", not "invisible". ``sources`` is
parsed as a MAP with named-key reads — the constraint the WP-H2 ruling
put on the consumer, for exactly this reason — so an unknown
``live_enrichment_error`` is ignored; ``ambient`` is a new sibling key
on a section the Launcher already parses field-by-field, so a
pinned-54 reader ignores it rather than fail-closing.

Why it had to move at all: the old ``detail`` concatenated contract
with ambient filesystem state, and the filesystem half was perturbed by
the projection's OWN lazy import (``_collect_chat_turns`` reaches a
tool singleton whose constructor creates ``state.db``), so the same
producer emitted two different strings for identical work depending on
import order. A wire field no consumer can rely on and no test can pin
honestly is worse than no field.

54 KEPT, THIRD TIME (EG-3.1, the persisted core, 2026-08-17) — the
parity envelope gains ``core_source`` (+ ``core_stale``) and the office
rows gain ``actors_unreadable``. The two-part rule recorded at
"52 KEPT" answers both, and the SECOND part needs stating carefully
because the fixtures are the evidence:

(a) Nothing LEAVES the wire. No key, no section, no value a consumer
models is removed or narrowed.

(b) Neither addition is "invisible rather than merely unread".
``core_source`` is emitted ONLY when a persisted core was available to
decide between (see ``core_cache.label_core``) — a build in a root that
has never held one answers no such question and stamps nothing, which
is why every committed producer fixture is byte-unchanged by this
landing. The precedent for the shape is one file over: ``read_model``
already stamps ``parity.frame_source`` under the same reasoning ("one
location, additive, no contract bump"), and the ``delta_patches``
hydrate marker is absent when its lane is off for exactly this
golden-stability reason. ``actors_unreadable`` is a new key on an office
row the Launcher parses field-by-field, alongside the
``actors_truncated`` it already ignores.

The STALE label deliberately reuses an existing field rather than
adding one: a stale-served core sets ``parity.freshness.state =
"stale"``, which ``MissionSnapshotEnvelope`` already parses and
``health()`` already maps to ``MissionSnapshotHealth.stale``. So the
honesty half of EG-3.1 needs no launcher change and no bump — an
unvalidated projection reads as stale on a pinned-54 launcher today.

54 KEPT (AX2, the writerless assignment lane, 2026-08-31) — THE FIRST
KEPT RULING OVER A DEPARTURE, written at length because rule (a)
recorded at 46 ("anything that LEAVES the wire bumps") is unconditional
on its face and this entry does not pretend otherwise. Three things
leave: the whole ``persona_assignments`` block (with S8's
``recent_ref`` eviction pointer), ``persona_instance_runtime
.assignment_store_enabled`` (constant ``true`` since it was written),
and top-level ``warnings``.

Rule (a) exists to stop ONE failure: a consumer that modelled a key
keeps parsing, silently receives nothing, and a real surface goes blank
with no signal. Here that failure is not merely unlikely — it is PINNED
ABSENT IN THE CONSUMER'S OWN SUITE. The launcher deleted every read of
the block in the same wave (``6bf48ba26``: the model, the decoder, the
roster-fold parameter and five always-null fields) and keeps
``mission_agent_instance_test.dart`` feeding a payload that still
CARRIES the block while asserting nothing in it reaches the instance.
``warnings`` never had a launcher reader at all — the bridge mapper's
forward list does not carry it, so it never reached
``MissionControlSnapshot.fromJson``, and its one code
(``agent_already_assigned``) is already a launcher tombstone row.

And the bump is the RISKIER move here, which is what settles it.
``MissionSnapshotEnvelope.health()`` requires EXACT equality, so 55
against a pinned-54 launcher is ``newerContract`` — and
``MissionFrameTrust`` maps that to ``mayWrite == false``: an operator
who cannot delete or place anything until the launcher's own pin lands.
Moving the number would spend a live operator write-gate to defend a
read that provably does not exist; keeping it means neither repo has to
move in lockstep at all.

What this entry does NOT license: a departure whose consumer-side
absence is believed rather than measured and pinned. The evidence
standard is the launcher's test, not the removal's tidiness. The
goldens still move and still have to be mirrored — see
``tests/fixtures/stream_frames/README.md``.

54 KEPT (w6-hm, 2026-10-02) — ``parity.profile`` gained
``cli_active_profile`` and ``cli_active_profile_differs`` beside ``name``.
Rule (a) does not apply (nothing left the wire) and rule (b) does not either:
two keys on a block the launcher already parses as a map are "merely unread"
by a reader that predates them, never invisible. The goldens moved and the
launcher mirror is owed (``tests/fixtures/stream_frames/README.md``).

54 KEPT (h-jobvis, 2026-10-04) — ``running_work`` gained its seventh lane,
``mcp_job``: a job an MCP server runs for an agent (a QA build), read durably
from ``mcp_jobs.json`` beside ``processes.json``. Same ruling as the
``dispatch`` lane at "52 KEPT": nothing left the wire, ``sources`` is parsed as
a map, and the launcher parses ``kind`` as an open string with an ``unknown``
arm that still renders label, status and elapsed. The row is the shared shape
plus additive keys ``server``, ``job_id``, ``job_kind``, ``eta_ms``,
``expected_ms``, ``outcome``, ``finished_at``; ``status`` is ``running``
while pending, ``completed`` (outcome ``ready``) or ``error`` (outcome
``failed``, ``tail_preview`` = the bounded failure tail) once the finish
notification lands, and the row leaves when the drain settles the wake or at
the writer's ``expires_at``. The goldens moved and the launcher mirror is
owed (``tests/fixtures/stream_frames/README.md``).

54 KEPT (hb-a H4, 2026-10-04) — ``running_work`` gained its eighth lane,
``build`` (``docs/agent-runtime-harness/archive/build-running-work-2026-10-04.md``
§1): agent-started builds (a terminal row the Flutter recognizer reclassifies
IN PLACE, accounted ``reclassified_build``), builds a writer announces into
``<background-work home>/builds/``, and builds detected under a bound repo slot.
Same ruling as ``mcp_job``: nothing left the wire, ``sources`` is parsed as a
map, ``kind`` is an open string. The row is the shared shape plus additive
build keys (``source``, ``project``, ``workspace_id``, ``slot_id``,
``env_source``, ``started_by_instance``, ``unknowns``, ``toolchain``, ``target``,
``mode``, ``stage``, ``liveness``, ``outcome``, ``controls``, ``restart`` …, every
one present on every row); ``sources.build`` carries three sub-healths and the
detected source's cost. An announced build that names an MCP job folds that
job's ``mcp_job`` row (``folded_into_build``, by design). The row golden is
``tests/fixtures/builds/build_rows.json``; the goldens moved and the launcher
mirror is owed (``tests/fixtures/stream_frames/README.md``).

54 KEPT (hb-b, 2026-10-04) — each ``workspaces[]`` row gained ``repo_slots``:
``{"slots": {<name>: {"bound_here", "status", "checkout"}}, "reported_at"}`` —
every declared (non-tombstoned) slot's name and THIS machine's last-known state
(``status``/``checkout`` from its last report in the slot document, null when it
never reported; ``bound_here`` from the machine-root registry plus one stat), so
the launcher's Projects home has a slots table while no serve is up. Probe-free
(no git, no subprocess), no path, never a value. Same ruling as ``w6-hm``: one
additive key on a row the launcher parses as a map. One golden moved
(``delta_agent_create_narrow_profile.json``, the only generated frame with a
workspace row) and the launcher mirror is owed
(``tests/fixtures/stream_frames/README.md``).

54 KEPT (w2-turn, 2026-10-18) — ``running_work`` gained a ``tool_call`` SOURCE:
long tool calls promoted to the background (RT-LONG-TOOL-CALLS-BACKGROUND,
``agent_runtime/chat_tools/long_tool_calls.py``), read durably from ``tool_calls.json`` beside
``mcp_jobs.json``. The kind was already on the wire (the foreground child rows,
RW2); a promoted row adds ``background: true``, ``handle``, ``tool_name``,
``tool_call_id``, ``outcome``, ``cancel_requested``, ``finished_at`` and no
``parent_work_id``. A chat turn's ``current_tool`` gained ``promotable``. Same
ruling as ``mcp_job``: nothing left the wire, ``sources`` is a map, ``kind`` an
open string. The goldens and ``work_list_empty.json`` moved; the launcher mirror
is owed (``tests/fixtures/stream_frames/README.md``).

54 KEPT (w5-sched, 2026-10-18) — ``running_work`` gained a ``scheduled_turn`` kind
and SOURCE (RT-SCHEDULE-TURN-RUNNING-WORK, RULED: its own kind, not ``cron_job``):
a fire of ``work_store/serve_scheduler.py::ServeTickScheduler`` from the moment it
queues on its chat root until the runner removes the entry, read durably from the
send-queue entries whose origin names a schedule
(``running_work/lanes_schedule.py``). A row adds ``schedule_key``, ``fire``,
``phase`` (``queued`` | ``running``) and ``work_request``. Same ruling as
``tool_call``: nothing left the wire. The goldens and ``work_list_empty.json``
moved; the launcher mirror is owed (``tests/fixtures/stream_frames/README.md``).

54 KEPT (msg-b, 2026-10-19) — ``running_work`` gained a ``messaging_turn`` kind and
SOURCE (p10-messaging M4, the ``scheduled_turn`` precedent): a platform message the
messaging bridge queued on a bound instance's chat root, from the queue until the
runner removes the entry, read durably from the send-queue entries whose origin
carries a ``messaging`` block (``running_work/lanes_messaging.py``). A row adds
``platform``, ``chat_id``, ``thread_id`` and ``phase``; never the message text. Same
ruling: nothing left the wire. The goldens and ``work_list_empty.json`` moved; the
launcher mirror is owed (``tests/fixtures/stream_frames/README.md``).

54 KEPT (Projects connections, 2026-10-28) [RETIRED 2026-11-04 by RT-WS-ABSORB-RETIRE-PROJECT, below] — ``workspaces[]`` gains
``project_ids`` and ``project_assignment_revision``. These are references to
Launcher Projects, not a Project manifest, agent roster, slot declaration or
content export. Existing records default to an empty list and revision zero.
``runtime.workspace.project.set`` adds or removes one reference through
``WorkspaceStore.update_project_connections`` with ``workspace_id``,
``project_id``, ``connected``, ``expected_revision`` and optional realm
``credential``. It uses the existing console tier and realm publish right;
concurrent edits return ``stale_revision``. Ordinary workspace saves preserve
the latest references. The producer golden and manifest are mirrored in
EterniaLauncher's ``test/fixtures/harness_stream/`` in this cross-stack slice.
Deleting an account-local Launcher Project does not cascade into a shared or
offline workspace: an orphaned opaque reference is inert. Connections grant no
content access and do not alter slots or agent assignments.

54 KEPT (Projects record, 2026-10-29, RT-PROJECT-RECORD-STORE) [RETIRED 2026-11-04 by RT-WS-ABSORB-RETIRE-PROJECT, below] — no snapshot key
moved. Hermes now keeps a Project's record at ``store/projects/<token>.json``
(``paths.project_path``): ``slots`` in the workspace slot document's exact shape
(``workspace_slots.apply_declared_set``; ``context`` may carry ``document_dirs`` /
``adr_dirs``), ``categories.<chats|documents|boards|artifacts|guidance>`` as folder
declarations ``{slot, subpath, shared, issued_at, revision}``, ``guidance``
``{description, instructions, issued_at, revision}`` present only while
``categories.guidance.shared``, and ``machines``. The one writer is
``project_store.ProjectStore``; a folder category shares only on a slot with a
clone URL (``category_not_source_controlled``), and every write runs the realm
publish decision for each realm whose workspace holds the Project
(``realm_publish_denied`` names the realm). It syncs as realm family ``project``
(``project_sync.apply_project_pull``, envelope row ``project_sync``). Verbs, all
``console``: ``runtime.project.show`` / ``.declare`` / ``.category.set`` /
``.guidance.set``; their keys are in the manifest's ``params`` (the launcher mirror
in ``test/fixtures/harness_stream/``). Plan
[project-slots-and-shared-chats-2026-10-29.md](planned/project-slots-and-shared-chats-2026-10-29.md) §2.

54 KEPT (Project slot fill, 2026-10-29, RT-PROJECT-SLOT-REKEY) [RETIRED 2026-11-04 by RT-WS-ABSORB-RETIRE-PROJECT, below] — no snapshot key
moved. A slot is named ``<project>/<slot>``. ``machine_roots.json`` schema 4 adds
``project_roots.<project>.<slot>`` (one fill per Project per machine, kept by every
write that does not pass it) and ``machine_slot_env.json`` a ``projects`` collection;
``workspace_slot_fills.bound_path(slot, project_id=…)`` reads it and a workspace-keyed read
resolves through ``slot_owner`` to the Project declaring the slot. ``BoundSlot`` gains
``project_id``. Each workspace slot document migrates once, at serve boot, into Project
``ws-<workspace>`` (``project_migration``; receipt ``project_migration.completed``), its
fills COPIED (an older edition keeps its own) and the document stamped ``migrated_to``,
which the slot merge carries. Verbs ``runtime.project.slot.bind`` / ``.slot.env.set`` /
``.report`` are local-console only, like their workspace twins.

54 KEPT (Project slots for agents, 2026-10-29, RT-PROJECT-SLOTS-FOR-AGENTS) [RETIRED 2026-11-04 by RT-WS-ABSORB-RETIRE-PROJECT, below] — no
snapshot key moved. ``PersonaInstance.assigned_slots`` / ``primary_slot`` hold
``<project>/<slot>`` for a Project's slot (a bare name stays a slot of the workspace's
own, unmigrated document); ``persona_slots.visible_slots`` is what an instance may be
assigned — its workspace's document plus every Project in ``project_ids``.
``runtime.persona.instance.slots.show`` rows gain ``project_id`` and ``slot`` and the
result a ``projects`` grouping. Disconnecting a Project (``runtime.workspace.project.set``,
result key ``assignments_dropped``) drops ``<project>/*`` from that workspace's instances;
a Project slot's tombstone drops it everywhere. The migration re-keys assignments
(step 3). After it, ``runtime.workspace.slots.show`` / ``.declare`` / ``.report`` /
``.slot.bind`` / ``.slot.env.set`` answer ``slot_migrated`` with ``data.project_id``
(``workspace_slots.require_unmigrated``; the ``harness workspace slots`` CLI passes the
same door). Every other reader of a slot's declaration goes through
``workspace_slots.resolve_slot(workspace_id, slot, project_id=…)`` — owner-ordered like
``bound_path``, never the frozen document (2026-10-29, RT-PROJECT-SLOT-READERS-REKEY):
builds' restart unknowns, the batch dispatcher's roles and gates, the default brain, the
slot overlay, the recipe store and Clone / Run step. ``runtime.workspace.recipe.show``
keys a Project's slot ``<project>/<slot>``; ``recipe.set`` on one edits the Project record
(``ProjectStore.set_recipe``). Project-keyed twins: ``runtime.project.recipe.show`` /
``.recipe.set`` (publish decision per realm, ``credential`` / ``credentials``) and
``runtime.project.slot.clone`` / ``.recipe.run_step`` (local console; the run record
carries ``project_id`` and a clone binds the Project's fill).

54 KEPT (Project category folders, 2026-10-29, RT-PROJECT-CATEGORY-FOLDERS) [RETIRED 2026-11-04 by RT-WS-ABSORB-RETIRE-PROJECT, below] — no
snapshot key moved. ``categories.documents`` may carry ``context_files`` (relative
paths; ``runtime.project.category.set`` key ``context_files``); every instance of a
workspace holding the Project — assigned or not — gets the turn's ``project_context``
(``persona_slots.ProjectContext``, its own field beside ``slot_context``, so it never
supersedes the ``--agents-file`` alias; RT-PROJECT-CONTEXT-WITHOUT-ASSIGNMENT): each listed
file from this machine's documents folder as ``## <Project>/documents — <file>`` and, while
the guidance share is on, one ``## <Project> — guidance`` section, after the slot (or alias)
content, with ``kind: project_context`` receipts under the workspace receipt's
``projects`` key (``project_categories``). Work boards: ``Board.project_id``; a Project
lists a board per live slot, keyed ``(project, slot)`` — its boards category names
the Project's default board, never a filter (RT-WORK-BOARD-PER-PROJECT-SLOT,
2026-10-31; ``RowRef.project_id`` defaulted, so saved refs load) — and a migrated
document lists none of its own. ``runtime.project.artifacts.list`` answers
``{project_id, here, files: [{name, size}], truncated}``.

54 KEPT (Project chat turn logs, 2026-10-29, RT-PROJECT-CHAT-TURN-LOGS) — no snapshot
key moved. ``runtime.project.chat.share`` (``project_id``, ``session_id``, ``shared``,
realm ``credential(s)``) is refused ``category_not_shared`` unless the Project's chats
are shared, and runs the publish right of every realm the Project is in. A shared chat
is written as ``<chats folder>/<session>/<machine>.<namespace>.jsonl`` (one line per
ACTIVE message: ``turn_uid`` = ``messages.message_uid``, ``seq``, ``role``, ``ts``,
redacted ``content`` / ``tool_calls``, ``tool_name``, ``parent_turn_uid``, ``author``
``{persona_instance_id, profile_id, machine_id, namespace}``, ``address``; an attachment
declaration line — ``MEDIA:`` / ``FILE:`` path — leaves as ``ATTACHMENT:sha256:<hex>``,
or ``ATTACHMENT:unavailable`` when this disk cannot back it, with ``attachments``
``[{handle, media_type, size_bytes}]`` on the line and never a path:
``project_chat_export.shared_attachments``, RT-PROJECT-CHAT-ATTACHMENT-HANDLES) plus
``<session>/chat.json``, published by the Work writer's new ``chat_turns_appended``
operation in Hermes's own worktree of the chats slot (pseudo-workspace
``project_<id>``), on every turn end and as a backfill on enable; the cursor is
``store/project_chat_exports/<project>/<session>.json``. Unshare removes
``<session>/`` in one commit. ``runtime.project.show`` answers ``shared_chats``, the
sorted session ids THIS machine shares into the Project (each cursor's own
``session_id`` with ``shared: true``; ``project_chat_export.shared_sessions_of``,
2026-10-30, RT-PROJECT-CHAT-SHARE-READ).

54 KEPT (Project shared chat store, 2026-10-29, RT-PROJECT-CHAT-SHARED-FOLD) — no
snapshot key moved. ``store/project_chats/<project>.db`` is a
``project_chat_fold.ProjectSharedSessionDB`` (a ``SessionDB`` with a UNIQUE index on
``messages.message_uid``; ``is_canonical_session_persistence`` False), folded from every
writer's ``.jsonl`` in Hermes's worktree of the chats slot at the remote tip by recorded
byte offset (``store/project_chat_fold/<project>.json``), idempotent by ``turn_uid`` in
``(ts, seq)`` order; sessions carry ``source = "project_shared"``. It folds after each
local export, on ``runtime.project.chat.fold`` (local console), and after every realm
pull: the ``project_chat_fold`` pull applier (``project_chat_fold.fold_realm_projects``)
fetches and folds each Project a workspace of the realm holds whose chats are shared, at
most ``FOLD_ON_PULL_LIMIT`` (8) per pull, and the pull envelope reports it unconditionally
as ``project_chat_fold {folded: [{project_id, inserted, stale}], skipped: [{project_id,
reason}], deferred: [...]}`` (RT-PROJECT-CHAT-FOLD-WITHOUT-SENDING). It is dropped, with
its offsets and the export cursors and nothing else, when the chats share turns off or
the last workspace of the namespace disconnects the Project.

54 KEPT (slot context picks, 2026-11-01, RT-SLOT-CONTEXT-FILE-PICKS) — no snapshot key
moved. ``PersonaInstance.slot_context_files`` (``{<assigned slot>: [subset of CLAUDE.md /
AGENTS.md]}``, travels) and ``slot_context_custom`` (``{<assigned slot>: absolute .md}``,
this machine's own, LOCAL_ONLY) ride the slot-lane clock. ``runtime.persona.instance.slots.set``
takes optional ``context_files`` ``{<slot>: {files, custom_path} | null}`` — present it
REPLACES the override map (``{}`` clears all), absent it keeps the overrides of slots still
assigned; a bad pick is ``context_files_invalid``. ``instance.slots.show`` rows carry
``context_files`` (``null`` = no override: the declaration's list, else the one-file
default). The loader honours an override first; its receipts say ``override_choice:
slot_override`` (loaded) or ``override_off`` (toggled off).

54 KEPT (recall across stores, 2026-10-29, RT-PROJECT-CHAT-RECALL-ACROSS-STORES) — no
snapshot key moved. ``PersonaInstance.recall_shared_projects`` (default false; slot-lane
clock; ``runtime.persona.instance.recall.set`` ``{persona_instance_id, enabled,
issued_at}``; ``instance.slots.show`` reports it). With it on,
``agent_runtime/project_chat_recall.recall_session_search`` (upstream's public
``session_search`` per store; the agent's tool call reaches it through the append-only
seam at the end of ``tools/session_search_tool.py``, which wraps the registered handler
with ``route_registered_handler`` — owner ruling 2026-10-29) also searches, read-only, the shared store of
every Project the instance's workspace holds whose chats are shared: per-store discovery,
merged round-robin by per-store rank with the own store first; each shared hit carries
``shared_from {project, project_id, author, machine}``, ``shared_label`` and the link
``@project:<id>/<session>``, which read and scroll resolve against that store. The own
store's current-lineage exclusion is unchanged. Memory extraction opens no shared store.

54 KEPT (workspace content, 2026-11-04, RT-WS-ABSORB-CONTENT-DOC) — no snapshot key moved. The
workspace slot document (``store/workspace_slots/<ws>.json``, family ``WORKSPACE_SLOTS``) carries
``categories.<chats | documents | boards | artifacts | guidance>`` (``{slot, subpath, shared,
issued_at, revision[, context_files]}``) and, only while ``categories.guidance.shared``,
``guidance {description, instructions, issued_at, revision}`` beside ``slots`` and ``machines``
(``agent_runtime/workspaces/manage/workspace_categories.py``). The merge takes one side's whole category or guidance
by newer ``revision`` then ``issued_at``; a peer entry that fails drops alone (``invalid_category``
/ ``invalid_guidance``); ``enforce_share_rule`` runs after every declare (``slots.declare``
answers ``categories_unshared``) and every merge. Console verbs, each refusal a typed
``data.reason``: ``runtime.workspace.category.set {workspace_id, category, slot, subpath, shared,
issued_at, context_files?, credential?}`` → ``{workspace_id, category, record}``;
``runtime.workspace.guidance.set {workspace_id, description, instructions, issued_at,
credential?}`` → ``{workspace_id, guidance}``; ``runtime.workspace.artifacts.list
{workspace_id}`` → ``{workspace_id, here, files: [{name, size}], truncated}``;
``runtime.workspace.chat.share {workspace_id, session_id, shared, credential?}`` → ``{workspace_id,
session_id, exported, shared, commit?, pushed?}`` (stop: ``{workspace_id, session_id, shared:
false, commit, note}``); ``runtime.workspace.chat.fold {workspace_id}`` (local console) →
``{workspace_id, inserted, skipped, malformed, sessions, stale}``. ``runtime.workspace.slots.show``
answers ``shared_chats``. A workspace's shared chats live at ``store/workspace_chats/<ws>/state.db``,
``workspace_chat_fold/<ws>.json`` and ``workspace_chat_exports/<ws>/<session>.json``, published by
the Work writer under pseudo-workspace ``workspace_chats_<ws>``; the realm pull and the realm-less
tick fold every shared workspace as they fold Projects.

54 KEPT (workspace merge, 2026-11-04, RT-WS-ABSORB-MIGRATION) — no snapshot key moved. On every serve
boot ``project_migration.migrate_namespace`` (deleted 2026-12-10, no-legacy rule: a Project left
unfolded is no longer read) folded each Project into ONE home workspace — its
``ws-<ws>`` origin, else the first workspace (by id) listing it, else a new workspace in the default
realm named after it; a reference with no record and no listing workspace is dropped — and is a
no-op once nothing Project-keyed is left. The origin Project replaces its frozen document's slots and
reports; another Project's live slot whose name the home already holds becomes
``<project_slug>_<slot>`` (a root name has no ``-``); a held category keeps the workspace's own;
guidance moves only into a document without one. Rekeyed to the home: ``project_roots`` →
``slot_folders``, env ``projects`` → ``workspaces``, ``slot_worktrees/<project>/``, the shared chat
store / fold offsets / export cursors, instance keys ``<project>/<slot>`` (dropped outside the
home), Work run records' and schedules' row refs; ``<project>/<slot>`` Work worktrees and the chats
writer's ``project_<id>`` ones are removed for a recut. Then ``store/projects/``, the workspace
records' ``project_ids`` / ``project_assignment_revision`` and every ``migrated_to`` stamp go, with
``require_unmigrated`` and the ``slot_migrated`` refusal. Receipt ``workspace_merge.completed
{merged: [{project_id, workspace_id, created, renamed, …counts}], dropped, stamps_removed}``.

54 KEPT (Projects retired, 2026-11-04, RT-WS-ABSORB-RETIRE-PROJECT) — the workspace is the one record
(launcher plan ``WORKSPACE_ABSORBS_PROJECTS_2026-11-04.md``). ``workspaces[]`` rows lose ``project_ids``
and ``project_assignment_revision`` (``Workspace`` drops both fields); the Launcher's decode of them
already tolerates absence, so rule (a) does not bump, as for RT-TASK-BOUND-WIRE-PRUNE. Deleted with no
transition (every realm peer moves together): ``runtime.workspace.project.set``, every
``runtime.project.*`` verb and ``harness project …``; the realm family ``project`` with its pull and
publish legs; ``project_store`` / ``project_sync`` / ``project_categories`` / ``workspace_projects``;
``paths.projects_dir`` / ``project_path`` / ``project_chat_*_path``; the address ``project:`` chain
(``Kind.PROJECT``; ``slot-folder``'s pair is ``<ws>/<slot>``). Every slot is the workspace's own:
``machine_roots.json`` stays schema 3 with no ``project_roots``; ``BoundSlot`` / ``ResolvedSlot`` /
``VisibleSlot`` carry no ``project_id``; an instance's slot keys are bare. Work: ``Board`` has no
``project_id`` / ``project_name`` / ``projects`` / ``project_default`` — its key is its slot and
``board_default`` marks the ``boards`` category's slot, listed first; ``RowRef`` is ``(slot, note,
id)`` (list form ``[slot, note, id]``; ``runtime.batch.plan`` ``rows`` refuses a fourth item); the
``project_id`` param leaves ``runtime.work.list`` / ``.inspect`` / every row-addressed verb, task and
receipt refs carry none, ``runtime.work.list`` answers no ``projects``, ``runtime.work.pull`` answers
no ``project_id``, and the ``slot_ambiguous`` refusal is gone. The turn's category block is
``category_context`` (``persona_slots.CategoryContext`` from ``workspace_categories.category_context``:
``## <workspace>/documents — <file>`` and ``## <workspace> — guidance``), its receipts
``kind: workspace_category`` under the workspace receipt's ``categories`` key. Recall searches the
instance's own workspace's shared store: a hit carries ``shared_from {workspace, workspace_id, author,
machine}`` and the link ``@workspace:<id>/<session>``; the pull envelope's fold row is
``workspace_chat_fold {folded: [{workspace_id, inserted, stale}], skipped, deferred}``. ``brain_paths.json``
is schema 2: ``workspaces.<id>.slots[]`` (``{slot, path, brain_dir, behind}``) replaces
``projects[].slots[]``, fixture ``tests/fixtures/brain_paths_v2.json``.

54 KEPT (chat names, 2026-11-05, RT-WS-ABSORB-CHAT-NAMES-RESIDUE) — no snapshot key or wire name moved.
The chat modules are ``agent_runtime/chats/workspace_shared/workspace_chat_export`` / ``workspace_chat_fold`` /
``workspace_chat_recall`` (the ``tools/session_search_tool.py`` seam imports the last), the store class
is ``workspace_chat_fold.WorkspaceSharedSessionDB``, and the log receipts are ``workspace_chat.exported``
/ ``.unshared`` / ``.export_failed`` / ``.folded`` / ``.store_dropped`` / ``.export_hook_failed``. Kept
spelled Project because they are persisted or on the wire: the session source ``project_shared``, the
index ``project_shared_message_uid_unique``, ``PersonaInstance.recall_shared_projects`` (synced) and its
``runtime.persona.instance.slots.show`` key (RT-WS-ABSORB-PERSISTED-NAMES-MIGRATE).

54 KEPT (persisted names, 2026-11-05, RT-WS-ABSORB-PERSISTED-NAMES-MIGRATE) — no snapshot key moved.
The shared store's session source is ``workspace_shared`` and its UNIQUE index
``workspace_shared_message_uid_unique``; a store a Project edition wrote is migrated in place on its next
writable open (``workspace_chat_fold._migrate_project_names``: the old source UPDATEd, the old index
dropped, the new one created, one write; a read-only open migrates nothing). ``runtime.persona.instance.slots.show``
(and the ``.recall.set`` reply, which is its shape) answers ``recall_shared_workspaces`` beside
``recall_shared_projects``, one value, until the launcher reads the new key (MC-RECALL-SWITCH-KEY-REPOINT);
``.recall.set`` still takes ``{persona_instance_id, enabled, issued_at}``. ``PersonaInstance.recall_shared_projects``
keeps its name: it is persisted and in the sync allowlist, so a rename is a cross-edition sync change
(RT-WS-ABSORB-RECALL-FIELD-RENAME).

54 KEPT (recall field renamed locally, 2026-11-06, RT-WS-RECALL-RENAME-S2-FIELD / -S4-DROP-REPLY-KEY) — no
snapshot key moved. The field is ``PersonaInstance.recall_shared_workspaces``; the store writes that key and
reads either (``persona_instance_sync.contract.stored_instance_body``). The sync projection still PUBLISHES
``recall_shared_projects`` (``PERSONA_INSTANCE_PUBLISHED_KEYS``, field → published key; the allowlist is spelled
in published keys, ``PERSONA_INSTANCE_TRAVEL_FIELDS`` in field names), so the wire bytes and the projection hash
are unchanged until RT-WS-RECALL-RENAME-S3-PUBLISH. ``runtime.persona.instance.slots.show`` and the ``.recall.set``
reply answer ``recall_shared_workspaces`` only: the launcher's switch reads it since its
MC-RECALL-SWITCH-KEY-REPOINT (`053567a7ed`); a launcher build older than that reads the switch as off.

54 KEPT (recall key published, 2026-11-12, RT-WS-RECALL-RENAME-S3-PUBLISH) — no snapshot key moved. The
persona-instance sync projection (``store/persona_instances.yaml``) now PUBLISHES ``recall_shared_workspaces``:
the allowlist names it, ``PERSONA_INSTANCE_TRAVEL_FIELDS`` is the allowlist (every field publishes under its own
name), and a Project edition's ``recall_shared_projects`` is read as it at the pull door and the store decoder
(``contract.PERSONA_INSTANCE_KEY_ALIASES``, read-only, kept for a release). The projection HASH still reads the
key as ``recall_shared_projects`` (``contract.hash_spelled_body``), so the hash of every body is unmoved: old
baselines hold, and an S1/S2 member — whose door aliases the new key back to the old and hashes — agrees that a
rename-only body did not change. Edition floor (owner ruling 2026-11-12): v0.1, and no release predates S1
(`9331ad3247`, 2026-11-06). Risk (guess, not seen): a dev install built from hermes main older than 2026-11-06
refuses each recall-ON instance row ``unexpected_key`` until it pulls — the row is skipped and named in the pull's
``refused``, the pull goes on, its replica and baseline stay as they were; a recall-off row omits the key and is
unaffected.

An operator turn runs `session_search` through `agent.inline_tool_executors` and
`agent_runtime.chats.workspace_shared.workspace_chat_recall.recall_session_search`. Local searches keep the agent's
own persistence handle and current lineage. Discovery and links into the instance's workspace
use that workspace's read-only handle when both the instance recall switch and chat sharing are on.
Registry callers reach the same policy through `route_registered_handler`. The
[operator-turn receipt](evidence/workspace-session-search-2026-12-09.md) records the results with each switch off and on.

54 KEPT (Manage Workspace, 2026-11-12, RT-ACCOUNT-DEFAULT-REALM / RT-WORKSPACE-SUMMARY-ACTIVITY) — two
additive reads for the launcher's Manage Workspace page (launcher plan
``MANAGE_WORKSPACE_GENUI_2026-11-11.md``). Top-level ``default_realm_id``: the account's default realm,
resolved by ``agent_runtime/realms/membership/default_realm.py::default_realm_id`` (the stored pointer ``default_realm.json``
while it names a live realm, else ``realm_default``, else the active realm, else null). Each
``workspaces[]`` row gains ``tasks_running``, ``needs_you`` (ints) and ``last_activity_at`` (ISO-8601 UTC):
tasks on the workspace's boards carrying a claim, unclaimed tasks waiting on the owner (``DECISION`` or
``BLOCKED`` on an owner reason), and the newest commit to a board's queue notes — a task being a ``task:``
row or a row no task on those boards owns. All three are null until the Work engine has read every board
of the workspace on this machine whole (a workspace with no board is 0 / 0 / null). The snapshot path
reads ONE sidecar per workspace (``<work>/<workspace>/activity.json``,
``agent_runtime/work/boards/work_store/activity.py``), written by the engine's tick from the boards it already reads —
no board walk and no git call in a build. A changed count appends ``workspace.updated``
(``change: task_activity``); a moved ``last_activity_at`` alone appends nothing and rides the next build.
``last_activity_at`` is the newer of that task time and the workspace's last chat turn
(RT-WORKSPACE-LAST-ACTIVITY-COUNTS-CHATS): the chat turn's commit stamps
``<work>/<workspace>/chat_activity.json`` at turn end (``activity.record_chat_turn``, from
``workspace_chat_export.export_after_turn``) for the workspace the turn's persona instance is placed in and
every workspace the session is shared into; an instance placed in no workspace stamps nothing.
Additive keys on maps the launcher parses as maps: rule (a) does not bump.

54 KEPT (steerable, 2026-11-12, RT-CHAT-TURN-ROW-SAYS-WHETHER-IT-TAKES-A-STEER) — every ``running_work``
``chat_turn`` row gained ``steerable`` (bool): a steer sent now lands in that turn
(``running_work/running/lanes_chat_turn.py::_takes_steer`` over ``mission_chat_steer.turn_takes_steer``, the steer door's
own read; ``03-transport-and-wire.md`` has the per-kind table in prose). One additive key on a row the
launcher parses as a map: rule (a) does not bump. No golden moved (no generated frame holds a ``chat_turn``
row).

54 KEPT (phase, 2026-11-12, RT-CHAT-HELD-BETWEEN-UNTIL-DONE-PASSES-LISTS-NOTHING-RUNNING) — a ``running_work``
``chat_turn`` row may carry ``phase: "checking"``: not a turn but an until-done run checking the pass that ended
(``running_work/running/lanes_chat_turn.py::checking_row``; ``03-transport-and-wire.md``). A turn's row carries no ``phase``.
One additive key on a row the launcher parses as a map: rule (a) does not bump. No golden moved.

54 KEPT (steer_of, 2026-11-12, RT-STEER-NEXT-TURN-NAMES-THE-STEER-IT-DELIVERS) — the turn record of a late
steer's own turn (``steer-next-…``) gained ``steer_of`` (a list of client message ids, at most 16,
``mission_chat_turns/records.py::safe_steer_of``), and so did that turn's operator row in the persona chat
history and its operator-conversation message. Absent on every other turn. Additive: rule (a) does not bump.

54 KEPT (plan, 2026-11-14, RT-RUNNING-CHAT-TURN-CARRIES-PLAN-PROGRESS) — a live ``running_work`` ``chat_turn``
row (``source_lane: live``, read in the serve running the turn) carries ``plan: {done, total, current}`` off the
agent's own todo store (``live_turns.LiveTurn.plan`` → ``running_work/running/lanes_chat_turn.py::_plan_progress`` →
``profile_runner/tool_payloads.py::todo_plan_progress``): counted over the same 64-item bound ``todo_state``
uses, ``done`` counts ``completed`` and ``cancelled``, ``current`` is the first ``in_progress`` step's text (240
characters, ``…`` past it) or null. Absent when the turn has no plan or the row is durable-only. A summary, never
the list. One additive key on a row the launcher parses as a map: rule (a) does not bump. No golden moved.
RT-PLAN-PROGRESS-NAMES-THE-CURRENT-STEPS-POSITION (2026-11-15) adds ``current_index``: the in-progress step's 1-based
place in the outline's reading order (every step after its parent, children in the agent's order — Eternia's
``AgentPlan.outline``), null with ``current``; ``current`` is now that same step (the first ``in_progress`` one in
the outline's order). One more additive key: rule (a) does not bump.

54 KEPT (parent, 2026-11-14, RT-TODO-STATE-KEEPS-STEP-PARENT) — a ``todo_state`` item (the ``tool.finished``
payload, ``profile_runner/tool_payloads.py::todo_state_items``, and its saved twin
``mission_chat_turns/records.py::safe_todo_state``) may carry ``parent``: the id of ANOTHER item inside the
same capped list, the todo tool's subtask link. Dropped when it names nothing kept (cut by the cap, unknown,
itself). Live and saved stay byte-identical. Additive on a map: rule (a) does not bump.

54 KEPT (slot setup recipe in the repository, 2026-11-16, RT-SLOT-RECIPE-READ-FROM-REPO) — no snapshot key
moved. A slot's setup recipe is ``.eternia/setup/recipe.json`` in its checkout, read only by
``workspace_slot_repo_recipe.read_recipe(checkout, platform)`` (closed version 1, per platform, blank by default;
plan [slot-setup-recipe-2026-11-15.md](planned/slot-setup-recipe-2026-11-15.md) §2). The slot document's record
keeps ``repo``, ``context``, ``toolchain: {kind}`` and ``revision`` (the realm merge's rank; an older writer's
``recipe.revision`` is read, the next write drops ``recipe``); its machine row is ``bound, checkout, status,
unknowns`` (``adopted_existing_root`` once). ``runtime.workspace.recipe.show`` adds ``platform`` and per slot a
``recipe`` block (``{platform, blank, why}`` or ``{platform, source, items, script, left}``) beside its old keys;
``runtime.workspace.recipe.script`` (new, read-only) answers ``{slot, platform, path, commit, sha256, text}``;
``recipe.set`` answers ``recipe_in_repository``. Secret keys, the overlay's ``.env`` name and a Restart's
unknowns read the recipe.

54 KEPT (ended agent work, 2026-11-20, RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE) — a ``chat_turn``,
``dispatch``, ``delegation`` or ``terminal`` row stays in ``running_work`` for
``running_work/ended.py::ENDED_RETENTION_SECONDS`` (the finished-build window, 30 min) after the work ends:
``status`` ``completed`` when it finished, else ``error``; ``outcome`` in the build row's words
(``succeeded`` / ``failed`` / ``stopped`` / ``lost``); ``finished_at`` (UTC ISO); ``cancellable: false``, and
``runtime.work.cancel`` answers ``already_ended``. Each lane reads its own store's settle (the turn journal's
``updated_at``, the dispatch row's ``completed_at``, the delegation row's ``completed_at``, a terminal's
``logs/process-results`` receipt time), at most 50 per lane, newest first. Additive keys and statuses the
launcher already parses: rule (a) does not bump. A request's own turn row (``agent-dispatch-<id>``) carries
``parent_work_id: dispatch:<id>`` (RT-FU-AN-AGENT-REQUESTS-OWN-TURN-NAMES-ITS-REQUEST), the link field a
foreground tool call already carries. A harness-delivery marker carries the target's name with an empty thread
segment when no thread opened (``relay_policy.delivery_segments``, RT-FU-A-STOPPED-REQUESTS-RESULT-NAMES-NO-AGENT).
A real agent chat turn's Running Work row can carry ``model_route: {provider, model}``. While executing,
this is the route that took the last main model request. When finished, it is the accepted route that
provided the recorded reply, using the response's model ID when supplied. A turn that has no observed
route or finishes without a provider reply omits the field in the corresponding state. The turn's
existing attempt ledger records the execution boundary and the reply intake. A route change updates the
same journal and publishes one ``persona_chat.turn_model_route_changed`` invalidation to the Running Work
stream. Repeated attempts on an unchanged route cost no new journal write or stream event.

RT-SLOT-RECIPE-SCRIPT-RUN-ON-CLICK (2026-11-16): ``runtime.workspace.recipe.run_step`` takes ``step_id: script`` and
the ``sha256`` the person was shown (``script_changed`` otherwise, nothing spawned) and runs the platform script
through ``host_tools.script_shell`` (``pwsh``/``powershell -NoProfile -File`` on Windows, ``bash`` elsewhere);
``slot.env.set`` takes ``skipped`` (item ids, this computer's "Not needed here", kept in ``machine_slot_env.json``,
never synced; absent keeps the stored list), ``fill`` shows it, and an item reads ``skipped``.

The number itself lives at module scope as ``SNAPSHOT_CONTRACT_VERSION``
(``agent_runtime/snapshot/context.py``) so that consumers derive it instead
of restating it.

## The core cache — `serve_read_model/`

`agent_runtime/core_cache/` persists the built core so the next process pays
**validation** instead of reconstruction. Its module docstring is the design
authority; this is the distillation. **The directory name is a historical trap:
it is not, and never was, the `read_model.db` described below** — that lane is
retired and this one is live.

**A pair is a core plus the fingerprint of every input the build read.** The
on-disk unit is a trio inside a generation directory: `core.json`,
`sidecar.json`, `entries.json` (`core_cache/vocabulary.py:87-100`). The sidecar carries
the digest and the cheap facts read on every consult; `entries.json` holds the
full stat set the digest summarises, in its own file so the cheap half of the
judgement does not pay for the diagnostic half. `live.json` is a pointer naming
the live generation and is **the one file whose replacement publishes a
write-back** (`core_cache/vocabulary.py:111-115`) — a pointer, not a directory rename,
because between two renames there is no live generation at all.

Live pair (2026-08-22 15:46), sidecar verbatim:

```json
{"build_stamp":"git:74702c193e…:clean","contract_versions":{"parity_envelope":1,
 "snapshot_contract":54,"stream_schema":1},"core_sha256":"8bdf4fe4…",
 "event_offset":90007293,"fingerprint":"37f5a746…","fingerprint_entries":2461,
 "fingerprint_home":"X:\\Eternia\\.hermes\\profiles\\base",
 "fingerprint_home_authoritative":true,"generated_at":"…",
 "runtime_root":"X:\\Eternia\\.hermes\\agent-runtime"}
```

**The fingerprint decides validity, full stop.** It is a directory-level walk of
`(path, mtime_ns, size)` triples — directory-level because a file that did not
exist at the last build has no previous triple to compare, and per-file because
replacing an entry does not move the containing directory's mtime on NTFS. An
event-offset key is refused for cause — but only half of that cause is still
measured. The design-era argument reads "the events section is 3 ms of a 5,485 ms
build" (`planned/core-cache-input-closure.md` (the relocated module docstring)); that figure is **historical**, and this document's
own live receipt disagrees with it — the cold build's `events` section is 842 ms,
its third most expensive. What carries the refusal today is the other half: two
shipped incidents came from writers that mutate durable state with no EventLog
event at all, which an offset key cannot see no matter how cheap it is.
`event_offset` **is** recorded in the sidecar — as a diagnostic only, never read
into the match decision (`planned/core-cache-input-closure.md` (the relocated module docstring)).

SQLite is the one mtime-blind case covered explicitly: a WAL commit that has not
checkpointed leaves `state.db`'s mtime untouched, so the `-wal` and `-journal`
siblings are fingerprinted beside it, under a mask that stops *reading* the
database from looking like *writing* it (`core_cache/vocabulary.py:713-768`).

**Demote** is the read-side outcome: a persisted pair that is not served. Every
demote emits `snapshot_core_cache core_source=rebuilt caller=… reason=…`; the ten
reasons are enumerated at `core_cache/vocabulary.py:147-179`. `absent` is deliberately *not*
logged, so a census must never read "no demote line" as "no demote". Read entry
point `core_cache.consult()` (`:3112`); write-back `core_cache.write_back()`
(`:1708`), one unit by MCF-21 — a torn trio is unrepresentable.

A stale-labeled core sets `parity.freshness.state = "stale"`, which the launcher
already maps to `MissionSnapshotHealth.stale`
(`mission_control_snapshot.dart`, `MissionSnapshotHealth`; the `declaredStale`
predicate that mapping reads is in the same file). **A cached or stale core never deletes,
never refuses a write, and never wins a conflict** — the 2026-08-15 mass archive
was a projection that had acquired store powers.

Two receipts name the ways this lane fails *quietly* rather than wrongly:
`fingerprint_refused` (a walk hit its entry bound, cache off for this install)
and `never_converged` (consecutive write-backs never agreed, so no later process
can be served the cache at all). `agent_runtime/core_cache_census.py` executes
the census rules as code, run by `scripts/core_cache_demote_census.py`.

---

## The parse cache

`agent_runtime/store/parse_cache.py` is process-wide and mtime-keyed, for hot
idempotent leaf loads — YAML config/meta files, skill frontmatter, file hashes. A
build re-resolves the same profile and skill tree several times per persona
(readiness plus four tool-visibility passes), and YAML scanning profiled as the
dominant snapshot cost. Keyed on `(path, mtime_ns, size)`, bounded at
`_MAX_ENTRIES = 4096`, self-clearing on overflow. A loader error returns the
default and is **not** cached, so a transient failure self-heals
(`parse_cache.py:42-60`).

---

## The read model — `read_model.db` — RETIRED 2026-08-22

**There is no second cache of the snapshot core.** `serve_read_model/` above is
the only one. The `read_model.db` lane (module, schema, projector, both CLI
verbs, `write_snapshot` and the `snapshot.json` boot cache) was deleted at
Stage 6 of the duplicate-implementation retirement — the full what/why record
is that stage's row in
[archive/duplicate-implementation-retirement.md](archive/duplicate-implementation-retirement.md)
and the `fac754194e` commit body; the s74 rows in
`tests/agent_runtime/test_tombstone_registry.py` enforce it. `harness snapshot`
calls `build_snapshot()` directly and still stamps `parity.frame_source` — now
always `"built"`, because removing an envelope key is a contract change and the
additive rule cuts one way only.

**What survives, and why each one is not an oversight** (this table is the live
truth a reader needs; the lane's name still appears in a live config file and
six committed wire goldens):

| Survivor | Why |
| --- | --- |
| `serve_read_model/` (`core_cache/vocabulary.py::CORE_CACHE_DIRNAME`) | the LIVE core cache. Never was the read model; the rename that would have de-collided the name is cancelled, because with the other one gone there is nothing left to collide with |
| `read_model.delta_patches` (`runtime_config.py`) | gates the live S7-A patch producer. Its YAML key path is cross-repo wire — the launcher's base seed writes it |
| `ReadModelConfig.enabled` / `.serve_snapshot_from_db` / `.db_filename` | reader-less, but on the snapshot WIRE via `asdict(cfg)` → `core.runtime_config`, in six goldens the launcher mirrors byte-for-byte. Deleting them is a contract bump plus a two-repo manifest change, not a grep-clean cut — see the Open row |
| `paths.snapshot_path()` | the one authority for where a legacy `snapshot.json` lives, so an orphan left by an older build is still nameable |
| `core_cache._EXCLUDED_STORE_ENTRIES`' `read_model.db` trio | a store written before the cut still holds those files; dropping the exclusion would fold them into that store's fingerprint |

**Naming trap, still live.** `CORE_CACHE_DIRNAME = "serve_read_model"` is the
core cache's on-disk home and has never had anything to do with the database
above. Anyone reading this domain cold meets the phrase "read model" in a
directory name whose contents are `core.json` / `sidecar.json` / `entries.json`.
The warning outlives the module it used to disambiguate from.

---

## Every build re-projects the store

There is no incremental projection lane. `build_snapshot()` walks the store
trees, scans the event log, and reads SessionDB on every build; caching happens
*around* the build (core cache, parse cache, coalescing, demote reuse), never
*inside* it as a delta. The cost is real and measured — cold boot 2026-08-22
15:46, live serve log:

```
snapshot_build_core role=led caller=prewarm generation=1 build_ms=11235 offset=90007293
  sections_top=prompt_observability:4520,agents_readiness:4366,events:842 pid=30588
```

Warm builds in the same process land at 1,948–3,733 ms (generations 18–22, same
log, 13:45–13:46). The `events` section is not the problem; the two walks are.

---

## Invariants

1. **`event_offset` is a byte position, and unknown is `None` — never `0`.** A
   swallowed stat error must not render as the head of the log.
2. **Rotation preserves logical offsets.** Sealed slices are immutable and
   offset-load-bearing; nothing rewrites them. A reader mid-iteration keeps its
   handle and continues into the new live slice with no gap and no duplicate.
3. **Every durable JSON write is atomic** (`utils.atomic_json_write`: stage +
   `os.replace`). The stat fingerprint's soundness depends on it.
4. **The fingerprint alone decides cache validity.** No event-tail replay, ever
   — a second validity authority would drift from the first.
5. **The store decides; the projection serves.** A cached or stale-labeled core
   never deletes, never refuses a write, never wins a conflict.
6. **A cache miss is never silent.** Every demote emits a reason; the two quiet
   failure modes have their own named receipts. `absent` is the one deliberate
   exception and a census must account for it.
7. **A write-back is one unit.** The trio is published by replacing `live.json`;
   a torn trio is unrepresentable.
8. **A never-populated projection returns `None`, not `{}`**, and the
   observability index is a cache, never authority — a missing or corrupt
   `prompt_observability_index.json` falls back to a directory scan.
9. **Archive, never delete.** `events_archive/`, `deleted_archive/`, `*_archive/`
   and `mission_chat_turns.legacy.json` are all kept.

---

## Open rows

- **2026-08-22 — the core cache cannot serve boots reliably.**
  `snapshot_core_cache never_converged` fired 10 times between 2026-08-20 18:21
  and 2026-08-22 13:42 (`profiles/base/logs/agent.log`); the diff paths include
  runtime-authored `state.db-wal`, `state.db`, and the live events slice
  `events_archive/events.81417412.jsonl`. Five of the ten carry
  `diff_scope=every_pass` (self-perturbation, the class worth acting on).
  → [planned/core-cache-input-closure.md](planned/core-cache-input-closure.md)
- **2026-08-22 — cold boot costs 11.2 s of re-projection.**
  `build_ms=11235 sections_top=prompt_observability:4520,agents_readiness:4366,events:842`
  (prewarm, generation 1, pid 30588). Every build re-projects the whole store;
  RD3's incremental lane was retired 2026-08-01 with no successor.
  → [archive/incremental-projection.md](archive/incremental-projection.md) (parked 2026-10-27)
- **2026-08-22 — the retired lane's last traces have a removal plan.** Three
  dead config fields still ride the snapshot wire (contract-bump lockstep —
  rides the NEXT bump, never its own), the operator's live `config.yaml` still
  carries the inert `read_model.enabled: true` (operator-owned one-liner), and
  this doc's RETIRED section shrinks when the wire fields go.
  → [planned/read-model-residue-removal.md](planned/read-model-residue-removal.md)
- **2026-08-22 — RD4's push invalidation is still absent.** No change feed in the
  codebase; consumers poll. Unaffected by Stage 6 — the question is about the
  LIVE core-cache lane, not the retired database; any revival names a new
  producer (the projector is gone).
  → [archive/read-model-change-feed.md](archive/read-model-change-feed.md) (parked 2026-10-27)
- ~~**2026-08-22 — the Unverified carry-forward sections have no burn-down
  owner.**~~ **CLOSED 2026-10-28** (lane w1028a-h-plan): every claim was verified
  and promoted, refuted or kept with its date, every domain doc's section is
  gone, and the burn-down plan was deleted with the last one.

---

## Two store-write guards (verified 2026-10-28)

- **`state.reconciled` is the bounded-staleness backstop.** Every store mutation
  is meant to append an event; one that slips the rule would freeze
  watermark-gated consumers, which only converge on an offset advance. So each
  stream lane, at heartbeat cadence (`heartbeat_interval_seconds`, default 5.0),
  fingerprints the state that is not evented at runtime and, when the
  fingerprint moved while the offset did not, appends a synthetic
  `state.reconciled` with `source: stream_watchdog`
  (`agent_runtime/stream/session.py::stream_frames` docstring;
  `agent_runtime/stream/frames.py::_append_state_reconciled`, whose tail(1)
  duplicate guard and append share one lock so the hub and `harness stream`
  cannot both append). The declared SLO is client staleness ≤ 2× the heartbeat
  interval (~10 s) for ANY write — a design bound stated at the code, not a
  measurement — and every `state.reconciled` in a log names a producer bug to
  fix at source.
- **The supersede guard on the active pointers.** `WorkspaceStore.set_active`
  and `RealmStore.set_active` are one write,
  `agent_runtime/store/base.py::apply_activation`, whose compare-and-set
  (`_resolve_activation_write`) orders intents by their issue instant
  (`issued_at`, stored as `intent_issued_at`; a caller with none is stamped
  `now()`), not by arrival: an older basis answers `superseded`, the same basis
  and target answers `duplicate`, and both write nothing and emit nothing; only
  `apply` writes the pointer, then the scope patch, then the `<kind>.activated`
  event. The three words ride the RPC result as `reason`
  (`ACTIVATION_APPLY` / `ACTIVATION_SUPERSEDED` / `ACTIVATION_DUPLICATE`).

---

## Supersedes

- [archive/2026-08-22-pre-consolidation/05-runtime-data-enterprise-storage.md](archive/2026-08-22-pre-consolidation/05-runtime-data-enterprise-storage.md)
  — primary. Its SQLite DDL still creates `goals` / `runs` / `proofs` /
  `incidents`; those tables were removed with the mission lane, were then
  explicitly `DROP TABLE IF EXISTS`-ed on every connect, and finally went with
  the whole database at Stage 6 (2026-08-22).
  Its RD7 `(segment_seq, byte)` segmentation proposal was **not** built as
  specified — `event_rotation.py`'s manifest scheme shipped instead. Its header
  claim that the "NDJSON change feed … is live and current" is false.
- [14-snapshot-core-build-performance.md](archive/2026-08-22-pre-consolidation/14-snapshot-core-build-performance.md)
  — the `base_offset` design originates here, not in doc 05.
- [12-read-path-freshness-hardening.md](archive/2026-08-22-pre-consolidation/12-read-path-freshness-hardening.md)
  · [13-write-path-intent-integrity.md](archive/2026-08-22-pre-consolidation/13-write-path-intent-integrity.md)
  · [MC_DROPS_SNAPSHOT_CACHE_INVESTIGATION_2026-08-18.md](archive/2026-08-22-pre-consolidation/MC_DROPS_SNAPSHOT_CACHE_INVESTIGATION_2026-08-18.md)
  · [SCOPED_INVALIDATION_PLAN_2026-08-16.md](archive/2026-08-22-pre-consolidation/SCOPED_INVALIDATION_PLAN_2026-08-16.md)
  · [EG0_2_RECEIPTS_2026-08-17.md](archive/2026-08-22-pre-consolidation/EG0_2_RECEIPTS_2026-08-17.md)
  · [MISSION_CONTROL_ENTERPRISE_PLAN_2026-08-17.md](archive/2026-08-22-pre-consolidation/MISSION_CONTROL_ENTERPRISE_PLAN_2026-08-17.md)
  · [MISSION_CONTROL_LEDGER_REFACTOR_PLAN_2026-08-17.md](archive/2026-08-22-pre-consolidation/MISSION_CONTROL_LEDGER_REFACTOR_PLAN_2026-08-17.md)

## Lens state and retention

`agent_runtime/lens/store.py::LensStore` owns one WAL database at `<head home>/lens/lens.sqlite3` for manifests/drafts, observations, minute rollups, Episodes, receipts and ingress routes. `bcacd6935a` makes persona tools and RPC/poller use the same head-home store. Source credentials resolve separately through `lens/credentials.py::credentials_path` to `<head home>/lens/credentials.json`, not the upstream pool; only presence/rotation is returned externally. A credential is saved for one address (scheme, name, port): `lens/credentials.py::sign_in_host` reads it off the monitors that name the ref, never off the request, and `resolve_credential` refuses any other address as the gap `credential_host_mismatch`; a row written before addresses were recorded is never sent until it is saved again.

What a workspace SHARES of its monitors is a separate store, the recipe shelf: one document per shared monitor under `paths.py::lens_recipes_root` (`lens/recipe_shelf.py::LENS_RECIPE_FAMILY`, a whole-document family not yet wired into realm sync). It holds the sealed manifest only, and `recipe_shelf.py` does not import the Lens store. `runtime.lens.recipe.add` (`serve_rpc/lens_recipes.py`) turns a recipe into a DRAFT through `LensStore.create` with `recipe_shelf.py::localize`'s manifest (credential refs renamed, `automation.actions` dropped); `monitors.recipe_hash` marks which recipe version the sealed revision came from and `monitors.draft_recipe_hash` which one a waiting draft came from (dropped with the draft, moved at seal). Design and the unbuilt slices: [shared recipes](planned/lens-shared-recipes-2026-11-15.md).

`lens/retention.py::apply_retention` keeps 24 h raw observations and 7 d minute rollups. `fold_receipts` folds receipts older than 30 d into per-monitor/day/outcome counts, deletes old non-active Episodes and collects their artifact folders after the transaction. At the receipt budget `store.py::save_receipt` folds first; a still-full store settles the Episode with the `receipts_full` sentinel rather than retrying it forever. Built `61e98c9894`, `a2c894a501`, `b9920f49ae`; the [executed retention design](archive/lens-receipt-retention-2026-10-21.md) preserves the original tests and decisions. This does not add per-monitor retention, report supersession or export.

Remaining Lens work routes through [the open plan](planned/eternia-lens-in-hermes.md#current-implementation-and-queue-coverage) and the domain queues.
