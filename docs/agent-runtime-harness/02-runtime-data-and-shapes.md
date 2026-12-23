# 02 — Runtime Data and Shapes

Where runtime state lives, what shape it takes, and which artifact is authority
for which question. Three storage families answer three different questions: an
append-only **event log** that owns ordering, a tree of **atomic JSON stores**
that own durable entity state, and per-profile **SQLite** that owns chat
sessions. Chat is the only lane; the goal/task mission lane was removed 2026-07-30.

---

## The store root

`roots.store_root()` (`agent_runtime/install_roots/roots.py`) resolves the runtime root —
live, `X:\Eternia\hermes-namespaces\acct-26858805fff7de3b\agent-runtime` — a namespace's store since the
account namespace was seeded from the base root on 2026-10-20 (the base root's own `agent-runtime` is a stale
copy); machine → install → namespace → store is drawn in
[the naming and address map](planned/naming-and-address-map-2026-10-25.md). Every durable JSON write in this tree
goes through `utils.atomic_json_write` (stage a temp file, `os.replace` it into
position).

Directories present in the live root, with the module that owns each:

| Path | Owner | Shape |
| --- | --- | --- |
| `events.jsonl` | `agent_runtime/store/events.py`, `store/locations.py::events_path` | the base-0 slice — the live file until the first rotation, **sealed** after it (live: `end_offset` 81417412) |
| `events_archive/` | `agent_runtime/store/event_rotation.py` | where every post-rotation slice is minted — including the **live, actively-appended** one (live: `events.81417412.jsonl`); sealed slices here are immutable and offset-load-bearing |
| `events_manifest.json` | `event_rotation.manifest_path()` | slice table (below) |
| `persona_instances/`, `persona_instances_archive/` | `agent_runtime/agents/locations.py` | one `personainst_*.json` per instance |
| `persona_chat_leases/` | `agent_runtime/chats/sessions/persona_chat_continuity/lease.py::persona_chat_root_lease` | per-chat leases |
| `mission_chat_turns/` | `agent_runtime/store/chat_facts.py::TURN_JOURNAL_DIRNAME` | the turn records of chats from before the session owner, one file per chat; read only |
| `mission_chat_steer/` | `agent_runtime/store/chat_facts.py::MISSION_CHAT_STEER_DIRNAME` | steer drops from before the session owner; read only |
| `prompt_observability/`, `prompt_observability_archive/` | `agent_runtime/prompt_observability/context_store.py` | one `ctx_<id>.json` per stored prompt context; read only |
| `prompt_observability_catalogs/` | `agent_runtime/prompt_observability/catalog_store.py` | content-addressed `<hash>.json` skill catalogs, written iff absent |
| `agent_create_reservations/` | `agents/locations.py::agent_create_reservations_dir` | one receipt per retry key of `runtime.agent.create`: what was asked, then the answer |
| `office/`, `workspaces/`, `realms/`, `agents/` | `office/locations.py`, `store/locations.py`, `agents/locations.py` | Office and topology entities |
| `levels/` | `realm_kit/realm_locations.py::levels_root`, `agent_runtime/realm_families/level_sync.py` | one `<workspace token>.json` per workspace LEVEL — the launcher's `SceneSerializer` bytes VERBATIM. hermes validates only that it is UTF-8 JSON carrying a `version` and reformats nothing; realm-synced whole-document (adopt / converge / keep-local / HOLD) |
| `flow_graphs/` | `agent_runtime/flow_charts/flow_graph.py` | flow graphs |
| `realm_sync/`, `realm_sync_state/` | `realm_git/realm_clone.py` (`sync_repo_path`), `realm_kit/sync_state.py` (`realm_sync_sidecar_path`) | per-realm git worktrees + sync state |
| `derived_cache/` | `store/locations.py::DERIVED_CACHE_DIRNAME` | derived per-machine caches a new process reads instead of redoing work: `skill_frontmatter.json` (parsed SKILL.md frontmatter keyed by file stamp, `parse_cache.DiskTier`, flushed by the serve in `serve_process/owed_pass.py`; D1.05 CF-2). Out of realm sync by that constant |
| `serve_instances/` | `serve/registry/serve_files.py` (`SERVE_INSTANCES_DIRNAME`) | one `<pid>.json` per live serve, one `<pid>.ended.json` per serve that ended, one `<pid>.stderr.log` per `--service` runtime (below) |
| `deleted_archive/`, `locks/` | `store/locations.py` | archive-never-delete and lock trees |

An office actor file (`office/<ws>/actors/<key>.json`) stores the kind validated by
`agent_runtime/office/normalize.py::normalize_actor_kind`. On upsert, `actor_kind` defaults
to `persona`. The other allowed value is `furniture`, for desks only.
`agent_runtime/office/actor_writes.py::_next_actor` persists the value. A record without
that fact has unknown kind. `agent_runtime/office/defaults.py::office_content_hash`
keeps its semantic hash stable until the actor is authored.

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
| `epoch` | `ensure_manifest`, `reset`/`seed` and every open by a serve (this build's store shape) | `{"value": N}`; ABSENT means 0; a block that does not parse is treated as newer |
| `last_written_by` | every open by a serve | `{"commit", "edition", "hermes_version", "at"}` — provenance, never compared |
| `secure_store` | the first OS-secure-store bind in the namespace (`hermes_cli.fork_install.desktop_secure_store`) | `true`: sign-ins live in the OS secure store (`<namespace>/secure-store`) and EVERY edition binds it, whatever its own `auth.os_secure_store` says — the bundled edition moves plaintext `auth.json`/`.env` in and unlinks it, so a file-reading edition would otherwise be signed out (RT-NAMESPACE-SECURE-STORE-SHARED) |

**The rule** (owner 2026-12-11, "Keep the refusal"): `agent_runtime/install_roots/namespace_manifest.py`
holds `STORE_EPOCH`, the store shape this build reads and writes, raised by one when a change leaves the
stores in a shape an older build misreads. There is no migration registry, shape-pin file or consent
path. `python -m agent_runtime.install_roots.namespace_manifest` prints `{"schema": 1, "store_epoch": N}`
for Eternia's release receipt. The verdicts are 04's.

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
`serve/registry/end_records.py`), written on the way out through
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
   (`NON_ROW_SUFFIXES`), and the `.stderr.log` below is excluded twice over: it
   is not a `.json`, and it is named there anyway.

Retention is a boot-time floor: `prune_serve_ended` keeps the newest
`SERVE_ENDED_RETENTION = 20` by the record's own `at` (never mtime — a copied or
restored store's mtimes say when it was moved), because nothing ever consumes a
reason. It is blind to rows by construction.

`<pid>.stderr.log` is the SERVICE RUNTIME'S OWN STDERR (RL-19, 2026-09-06,
`serve/registry/end_records.py`). Written only under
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

The boot prune (`prune.prune_stale_serve_instances`, called once from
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

* **`action` is three words**: `removed`,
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

One file per chat of before the session owner, `mission_chat_turns/<name>_<hash>.json`, holding that chat's
`{client_message_id: record}` map; the hash is the first 12 digits of the chat id's sha256. Nothing writes
them. Two things are read: when an agent was last used (`agent_runtime/store/chat_facts.py::last_turn_started_by_instance`)
and a question left open at the end of such a chat (`agent_runtime/old_chats/waited_messages.py`).

---

## The event log is the ordering authority

`event_offset` is a **byte position**, and every watermark in the runtime is one.
`store.events_watermark` (`agent_runtime/store/event_watermark.py`) reads it via `stat`, in
O(1), without scanning the log.

**An unreadable log yields `None`, never `0`** (`event_watermark.py`, `events_position`). Zero is the
single most damaging value the field can carry: every reader treats it as a real
position, so a swallowed stat error replays the entire log as fresh activity.

### Rotation preserves logical offsets

`agent_runtime/store/event_rotation.py` seals slices in place rather than renaming or
truncating, because on Windows `os.replace` of a file with an open handle raises
`PermissionError` and a paused `iter_from_offset` generator holds exactly such a
handle across yields (the module docstring).

    logical_offset(x) = slice.start_offset + byte_position_within(slice)

The manifest lists sealed slices as `(file, start_offset, end_offset)` plus one
open-ended live slice carrying `base_offset` (`SliceRef`). `offset_reads()`
resolves which slice a logical offset lives in and seeks there; `log_end_offset()`
is the live slice's `start_offset` plus its size on disk. Every existing reader keeps working unmodified
and stored watermarks resolve exactly as before. With no rotation the manifest is
absent, the single live slice is `events.jsonl` at base 0, and logical == byte
offset. Live cap: `DEFAULT_ROTATION_CAP_BYTES = 16 MiB`,
overridable by `event_log.rotation_cap_bytes` or the env equivalent. Live
manifest, verbatim:

```json
{"version":1,"slices":[{"file":"events.jsonl","start_offset":0,"end_offset":81417412}],
 "live":{"file":"events_archive/events.81417412.jsonl","base_offset":81417412}}
```

`EventLog.iter_from_offset` is the one read of the log's rows; nothing filters it by task or chat.

---

## SessionDB — `state.db`

Chat sessions live in `state.db` under `get_hermes_home()` — **per profile**,
not in the store root. `persistence_assembly.open_persistence` opens it for a
profile scope and `store_location` answers its path. Live: 10 of the 11 profile
directories under `.hermes/profiles/` carry one — `profiles/unbounded/` has
none — plus a root `.hermes/state.db`. A test process is refused a production
database (`persistence/sqlite/_holder.py::_ensure_test_isolation`).

Journal mode is `WAL` by default, resolved by
`sqlite_support.py::resolve_journal_mode` from `database.journal_mode` in `config.yaml`.
`sqlite_support.py::apply_wal_with_fallback` falls back to `journal_mode=DELETE` when the
filesystem cannot support WAL's shared-memory and byte-range locking (NFS,
SMB/CIFS, some FUSE, WSL1) — and it treats a `PRAGMA journal_mode=WAL` that
returns a non-WAL mode *without raising* as a refusal, because that
PRAGMA is a query-that-sets. The upstream guard also refuses unsafe WAL use
with vulnerable SQLite builds; `sqlite_support.py::is_sqlite_wal_reset_vulnerable`
and `apply_wal_with_fallback` own that decision. Deployment must verify the
linked SQLite version rather than disabling the guard.

An operator turn runs `session_search` through `agent.inline_tool_executors` and
`agent_runtime.shared_chats.workspace_chat_recall.recall_session_search`. Local searches keep the agent's
own persistence handle and current lineage. Discovery and links into the instance's workspace
use that workspace's read-only handle when both the instance recall switch and chat sharing are on.
Registry callers reach the same policy through `route_registered_handler`. The
[operator-turn receipt](evidence/workspace-session-search-2026-12-09.md) records the results with each switch off and on.

---

## The parse cache

`agent_runtime/vocabulary/file_memo.py` is a process-wide, stamp-keyed memo for hot
idempotent leaf loads — YAML config/meta files, skill frontmatter, file hashes. It
is keyed on `(path, device, inode, ctime_ns, mtime_ns, size)`, bounded at
`_MAX_ENTRIES = 4096` and self-clearing on overflow; a stamp younger than
`RACY_STAMP_NS` is never memoized. `agent_runtime/store/parse_cache.py::DiskTier`
is the cross-process tier under it (`derived_cache/`).

---

## Invariants

1. **`event_offset` is a byte position, and unknown is `None` — never `0`.** A
   swallowed stat error must not render as the head of the log.
2. **Rotation preserves logical offsets.** Sealed slices are immutable and
   offset-load-bearing; nothing rewrites them. A reader mid-iteration keeps its
   handle and continues into the new live slice with no gap and no duplicate.
3. **Every durable JSON write is atomic** (`utils.atomic_json_write`: stage +
   `os.replace`).
4. **Archive, never delete.** `events_archive/`, `deleted_archive/` and `*_archive/`
   are all kept.

---

## The supersede guard on the active pointers (verified 2026-10-28)

`WorkspaceStore.set_active` and `RealmStore.set_active` are one write,
`agent_runtime/store/base.py::activate_together`, whose compare-and-set
(`_resolve_activation_write`) orders intents by their issue instant
(`issued_at`, stored as `intent_issued_at`; a caller with none is stamped
`now()`), not by arrival: an older basis answers `superseded`, the same basis
and target answers `duplicate`, and both write nothing and emit nothing; only
`apply` writes. A workspace selection and the realm it implies (or the reverse)
are decided together: both pointers are written, then both `<kind>.activated`
events are told, or nothing moves. The two refusals ride the RPC result as `reason`
(`ACTIVATION_SUPERSEDED` / `ACTIVATION_DUPLICATE`).

---

## Supersedes

- [archive/2026-08-22-pre-consolidation/05-runtime-data-enterprise-storage.md](archive/2026-08-22-pre-consolidation/05-runtime-data-enterprise-storage.md)
  — primary.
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

What a workspace SHARES of its monitors is a separate store, the recipe shelf: one document per shared monitor under `lens/locations.py::lens_recipes_root` (`lens/recipe_shelf.py::LENS_RECIPE_FAMILY`, a whole-document realm-sync family). It holds the sealed manifest only, and `recipe_shelf.py` does not import the Lens store. `runtime.lens.recipe.add` (`rpc_methods/lens_recipes.py`) turns a recipe into a DRAFT through `LensStore.create` with `recipe_shelf.py::localize`'s manifest (credential refs renamed, `automation.actions` dropped); `monitors.recipe_hash` marks which recipe version the sealed revision came from and `monitors.draft_recipe_hash` which one a waiting draft came from (dropped with the draft, moved at seal). Design and the unbuilt slices: [shared recipes](planned/lens-shared-recipes-2026-11-15.md).

`lens/retention.py::apply_retention` keeps 24 h raw observations and 7 d minute rollups. `fold_receipts` folds receipts older than 30 d into per-monitor/day/outcome counts, deletes old non-active Episodes and collects their artifact folders after the transaction. At the receipt budget `store_receipts.py::save_receipt` folds first; a still-full store settles the Episode with the `receipts_full` sentinel rather than retrying it forever. Built `61e98c9894`, `a2c894a501`, `b9920f49ae`; the [executed retention design](archive/lens-receipt-retention-2026-10-21.md) preserves the original tests and decisions. This does not add per-monitor retention, report supersession or export.

Remaining Lens work routes through [the open plan](planned/eternia-lens-in-hermes.md#current-implementation-and-queue-coverage) and the domain queues.
