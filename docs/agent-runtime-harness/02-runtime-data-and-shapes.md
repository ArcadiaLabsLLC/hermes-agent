# 02 — Runtime Data and Shapes

Where runtime state lives, what shape it takes, and which file is the authority for which question.
Three kinds of storage answer three questions: an append-only **event log** owns ordering, a tree of
**atomic JSON files** owns durable entities, and **SQLite** in each agent's own profile owns its chats.

---

## The store root

`roots.store_root()` (`agent_runtime/install_roots/roots.py`) answers the store: the `agent-runtime` folder of
the Hermes root in use. Under Eternia that root is a namespace (below).

**A probe run cannot write the live store.** Set `HERMES_REQUIRE_ISOLATED_ROOT=1` for it: `store_root()` then raises
unless `HERMES_AGENT_RUNTIME_ROOT` names a folder called `agent-runtime-probe-…`
(`install_roots/runtime_resolution.py::assert_probe_isolation`).

Every durable JSON file is written to a temp file and moved into place with `os.replace`. Entity stores use
`utils.atomic_json_write`; the serve's own records use `agent_runtime/vocabulary/serde.py::write_json_atomic`.
Each feature names its own files in its `locations.py`; add a path there, never as a string at the call.

| Path under the store | Named in | What it holds |
| --- | --- | --- |
| `events.jsonl`, `events_archive/`, `events_manifest.json` | `store/locations.py`, `store/event_rotation.py` | the event log, its later slices, the slice table (below) |
| `events_journal.json` | `store/locations.py` | the id of this log, which a `runtime.events.after` cursor carries |
| `workspaces/`, `realms/`, `active_workspace.json`, `active_realm.json` | `store/locations.py` | topology and the active pointers |
| `agents/`, `persona_instances/` | `agents/locations.py` | agent definitions; one file per placed agent |
| `agent_create_reservations/` | `agents/locations.py` | one receipt per retry key of `runtime.agent.create`: what was asked, then the answer |
| `office/<ws>/` | `office/locations.py` | the Office document, `actors/`, `archive/`, `conflicts/` |
| `levels/` | `realm_kit/realm_locations.py` | one file per workspace level (below) |
| `flow_graphs/` | `flow_charts/flow_graph.py` | flow charts |
| `realm_sync/`, `realm_sync_state/` | `realm_kit/locations.py`, `realm_kit/sync_state.py` | each realm's git clone (`realm_git/realm_clone.py::sync_repo_path`) and sync state |
| `work/<ws>/`, `workspace_slots/` | `work/locations.py`, `workspaces/locations.py` | a workspace's brain and worktrees; the folder each slot stands for on this computer |
| `chat_folders/c/<26 letters>/` | `chat_turn/locations.py` | where a chat works when its agent has no repository slot and no `repo_scope`; made on the first turn that needs it. The name is a digest of the chat's id, short because Windows starts no program in a path over 258 characters. A chat that began in a `<instance>/<chat>/` folder goes on there: nothing is moved (`chat_turn/engine/chat_folder_choice.py`). No code of ours removes a folder when its chat or agent goes |
| `persona_chat_leases/`, `persona_chat_moves.json` | `chats/locations.py` | per-chat leases; chats moved to another placement of the same agent |
| `workspace_chats/<ws>/state.db` | `chats/locations.py` | a workspace's shared chats (below) |
| `run_records/` | `turn_requests/run_record.py` | what a sender lends one run; the owner removes it when the turn ends |
| `prompt_observability/`, `prompt_observability_archive/` | `prompt_observability/context_store.py` | stored prompt contexts; read only |
| `prompt_observability_catalogs/` | `prompt_observability/catalog_store.py` | skill catalogs named by content hash, written only if absent |
| `lens_recipes/` | `lens/locations.py` | the monitors a workspace shares (below) |
| `derived_cache/` | `store/locations.py` | per-machine caches, safe to delete; never synced |
| `serve_instances/` | `serve/registry/serve_files.py` | running and ended serves (below) |
| `locks/` | `store/locations.py` | lock files |

Removed entities move to an archive (`persona_instances_archive/`, `agents_archive/`, `office_archive/`,
`office/<ws>/archive/`, `flow_graphs_stale/`); they are not deleted.

`mission_chat_turns/`, `mission_chat_steer/` and `chat_root_send_queue/` belong to chats from before the session
owner. Nothing writes new records there. `store/chat_facts.py::last_turn_started_by_instance` reads when an agent
was last used, and `old_chats/waited_messages.py` shows a message or question that was still waiting, once.

**An Office actor** (`office/<ws>/actors/<key>.json`) stores `actor_kind`, checked by
`office/normalize.py::normalize_actor_kind`: `persona` by default, `furniture` for desks only. A record without
the field has an unknown kind, and `office/defaults.py::office_content_hash` leaves the field out of its hash then.

**A level** is the launcher's bytes, stored verbatim. `realm_families/level_sync.py` checks only that it is UTF-8
JSON with a `version`, and a realm syncs it as one whole document.

---

## Names and addresses

An address names one thing across computers. `agent_runtime/vocabulary/address.py` prints and parses it, and every segment
carries its kind:

    machine:<id>/namespace:<id>/persona-instance:<id>/chat:<id>/turn:<id>
    realm:<id>/realm-workspace:<id>/repo-slot:<name>
    machine:<id>/namespace:<id>/slot-folder:<ws>/<slot>

Any start of a chain that ends on a whole segment is an address; `chat:…` alone is not. The edition that ran a turn is no
segment.

- The machine id is one file per computer, `machine-id.json` in the namespaces folder
  (`install_roots/machine_identity.py`).
- The install id is one per store, `gateway/install.json`. A seeded namespace gets its own.
- `base` names two things: `namespace:base` is the base root, which is no namespace, and `profiles/base` is the profile
  that Eternia's serve runs under.

---

## Namespaces: one Hermes root per account

A namespace is a complete Hermes root of its own at `<namespaces dir>/<id>/`: profiles, `agent-runtime`, shared
folders, sign-ins and pairing. Eternia keeps one per signed-in account and names it `acct-` plus the first 16 hex
digits of the SHA-256 of the account's subject, so no account name appears in a path; its sandbox adds `-dev`. Both
Eternia editions open the same namespaces folder. How a process picks its namespace is
[04](04-boot-and-lifecycle.md)'s.

### The namespace manifest and the store epoch (`namespace.json`)

| Key | Written by | Shape |
| --- | --- | --- |
| `schema`, `id`, `origin`, `created_at` | `install_roots/namespace_manifest.py::ensure_manifest` at first use; `namespace_admin/namespace_admin.py::reset`, which adds `reset_at` | `1`, the id, who made it (`account` or `launcher-profile`), ISO time |
| `seeded_from`, `seeded_at`, and what was copied and skipped | `namespace_admin/namespace_seed/` | the receipt of the one seed |
| `epoch` | the three above and every open by a serve | `{"value": N}`; absent means 0; unreadable counts as newer |
| `last_written_by` | the same | `{"commit", "edition", "hermes_version", "at"}`; for people, never compared |
| `former_roots` | `namespace_admin.py::move` | the folders this namespace was moved from |
| `secure_store` | the first use of the OS secure store (`hermes_cli/fork_install/desktop_secure_store.py`); on Windows the agent service that took the key files in (`secure_store_move.py`) | `true`; on Windows `"kept_files"` |

- `STORE_EPOCH` in `namespace_manifest.py` is the store shape this build reads and writes. Raise it by one when a
  change leaves files an older build would misread. There is no migration registry and no consent path. What a build
  does with a newer store is in [04](04-boot-and-lifecycle.md).
- `python -m agent_runtime.install_roots.namespace_manifest` prints `{"schema": 1, "store_epoch": N}` for Eternia's
  release receipt.
- The epoch written is the one the stores have: 2 where `secure_store` is `"kept_files"`, else 1, so an older Hermes goes
  on opening every other namespace.
- With `secure_store: "kept_files"` a key file (`auth.json`, `.env`, `.anthropic_oauth.json`,
  `webhook_subscriptions.json`, `shared/nous_auth.json`, the `*.json` of `mcp-tokens`, `pairing` and `platforms/pairing`)
  stays at its path as a note naming its content under `secure-store/`. Read and write it through
  `agent_runtime.secret_files` (`secret_files.view`), never by opening it; to exist, to have a time, to be copied, renamed
  and deleted needs no such care. `agent_runtime/secret_files/host_store/kept_files.py` says how.
  Copies Hermes makes beside them (`.env.bak-<time>`, `auth.json.corrupt`, `<server>.client.json.bak`) go under
  `secure-store/set-aside` at the agent service's start.
- With `secure_store: true` every edition uses the OS secure store, whatever its own `auth.os_secure_store` says.
  Binding it moves the plaintext sign-in files away, so an edition that read files would appear signed out.
- The socket owner's record and every `serve_instances` row carry `namespace` and `install {base_root, edition}`
  (`install_roots/namespace.py::store_identity`). A serve refused because another holds the store reports that
  owner's block as `owner_install`.

### Stored paths after a namespace move

`namespace_admin.py::move` copies the namespace, checks every file and its size, adds the old folder to `former_roots`, runs
the follow-up steps and only then removes the old folder (`--keep` leaves it). The steps
(`upstream_doors/moved_home.py::MOVED_HOME_STEPS` and `work.worktrees_follow`) mend config references, cron
folders and git worktrees, and have saved prompts made anew. A failed step undoes the copy.

Stores keep absolute paths exactly as they were written. **Code that reads an absolute path from a store must pass
it through `install_roots.path_here`** (`install_roots/former_roots.py`): it maps a path under a former root to this
one and returns any other unchanged. Without it, attachments, folders and run records from before the move point at
a folder that is gone.

---

## `serve_instances/`

### serve_instances — the row, the end-reason sidecar, and the service log

| File | Written | Removed |
| --- | --- | --- |
| `<pid>.json`, the row | at boot | on a clean exit, or by a later boot's prune |
| `<pid>.ended.json`, the end reason | on the way out | by the boot prune, newest 20 kept |
| `<pid>.stderr.log`, the service log | from boot, only under `--service` | by the boot prune, newest 20 kept |

**The end reason** has exactly four keys: `reason`, `at`, `boot_id`, `pid`. The words are closed
(`serve_process/end_reason.py::EndReason`), because the launcher switches on them: `drained`, `shutdown_op`,
`stdin_eof`, `ctrl_close`, `ctrl_c`, `sigterm`, `parent_exited`, `launcher_quit`, `launcher_restart_limit`,
`logoff`, `unknown_exit`, and `uncaught:<ExceptionTypeName>`. An unknown word is written as `unknown_exit`.
[04](04-boot-and-lifecycle.md) says which ending writes which.

1. It is a separate file because the row is removed on a clean exit and the reason must outlive it.
2. **A missing reason is a reading.** A forced kill runs no code, so a stale row without a reason says something
   killed the process. Never write a placeholder for an end nobody observed.
3. **Every reader of the folder leaves out `NON_ROW_SUFFIXES`.** `list_serve_instances` is the one scan;
   `resolve_socket_target`, the prune and `harness status` build on it. A reason read as a row would class as
   `unknown`, silently.
4. Never put `serve_instances/` in a freshness fingerprint.
5. **Never trust that a row means a running serve.** A crash leaves its row; `classify_serve_instance` judges it when it
   is read (`serve/registry/serve_liveness.py`).

**The service log** holds a service's own stderr, whose handles are otherwise closed to everyone: a header
(`# harness serve --service pid=… boot_id=… build=… started=…`), then what the process says. An uncaught fault
writes its traceback here and `uncaught:<Type>` in the end reason; `boot_id` joins the two. Nothing parses it. A
serve without `--service` writes none, because its parent reads its stderr as frames.

`prune_serve_ended` (`serve/registry/end_records.py`) keeps the newest 20 of each kind **separately**, ordered by
the time recorded inside the file: a copied store has false file times.

#### Who removed a row: `serve_registry_pruned`

After it registers itself, a serve runs `prune_stale_serve_instances` once. It removes rows whose process is dead
and emits one event for each row it acted on, into the service log or as a `stderr` frame:

```json
{"event": "serve_registry_pruned", "action": "removed", "pid": 101,
 "reason": "stale_dead_pid", "classification_reason": "pid_not_running",
 "by_pid": 202, "row_boot_id": "…", "boot_id": "…"}
```

- `action` is `removed`, `refused` (a recycled or unclassifiable pid, which stays) or `remove_failed`.
- `reason` and `classification_reason` are `classify_serve_instance`'s own words.
- `boot_id` is the pruning serve's, `row_boot_id` the pruned row's.
- Live rows and the serve's own row say nothing.
- The service log is opened before the prune, so a service's verdicts are kept.

---

## The event log is the ordering authority

`event_offset` is a **byte position**, and so is every watermark. `store/event_watermark.py::events_watermark` reads
it with `stat`, without scanning the log. `EventLog.iter_from_offset` is the one read of the log's rows.

**An unreadable log answers `None`, never `0`.** Readers take zero as a real position and would replay the whole log
as new. **Take the position before a long read, not after it**, or what happened meanwhile is lost.

### Rotation preserves logical offsets

`store/event_rotation.py` seals a full slice where it lies and starts a new one in `events_archive/`. It never
renames or truncates, because Windows refuses that on a file a paused reader still holds open.

    logical_offset(x) = slice.start_offset + byte_position_within(slice)

`events_manifest.json` lists the sealed slices and the live one; `log_end_offset()` is the live slice's start plus
its size. Without a rotation there is no manifest and `events.jsonl` starts at 0.

```json
{"version":1,"slices":[{"file":"events.jsonl","start_offset":0,"end_offset":16777300}],
 "live":{"file":"events_archive/events.16777300.jsonl","base_offset":16777300}}
```

The cap is `DEFAULT_ROTATION_CAP_BYTES`, 16 MiB; `event_log.rotation_cap_bytes` or
`HERMES_EVENT_LOG_ROTATION_CAP_BYTES` changes it, and 0 or less turns rotation off. Sealed slices never change:
stored offsets point into them.

---

## Chats

### Which store holds a chat

An agent's chat is in the `state.db` of **that agent's own profile**, not in the store root. The placed agent's
record names the home (`chat_head_home`, `chat_head_kind: per_profile`), stamped at its first chat by
`chat_binding/chat_bind.py`. If that home is gone the chat does not open (`chat_head_missing`); it never falls back
to another store. For an agent without that stamp, `chats/sessions/chat_session_scope.py` finds the process's head
home. Reading never creates a store; writing does (`chats/sessions/chat_session_db.py`).

Turns, the send queue and results that wait are rows the session owner keeps in the same `state.db`
([05](05-chat-turn-lane.md)).

**Journal mode** is WAL unless `database.journal_mode` says otherwise (`sqlite_support.py`). A filesystem that
cannot carry WAL gets `DELETE`, and so does a new database on a SQLite build with the WAL-reset fault: update SQLite,
do not disable that guard. A test process is refused a production database.

### The account stamp

A new chat is stamped once with whose it is (`chat_binding/authority_chat_owner.py::stamp_chat_owner`). The facts go
in the row's `model_config`: the placed agent, the root chat, and `client_scope`, a digest of the account and never a
credential. Only a new, empty chat without an owner takes a stamp. A branch, a reset and a compressed continuation
read as their origin's (`chats/sessions/continuation_owner.py`), and so does a fact named in its
`KEPT_BY_CONTINUATIONS`. A branch also keeps what its chat began with, and the owner writes both on the branch's own row
as it makes it, so they stand when that chat is deleted. A thread an agent opens and the first chat of an
agent it adds are whose the asking chat is, or nobody's when that is nobody's
(`chat_history/agent_recall.py::recall_reader`).

A chat begun as a story (`chat_settings/chat_beginning.py`) stays apart both ways, by `chats.is_story`: its turns are sent
no saved notes and write none, its agent reads that chat alone, no agent's search or list finds it, it is not shared into
a workspace, it asks no other agent, and it never is its agent's own chat: begun as one, it gives the agent back its newest ordinary
chat. Its agent may call the tools `turn_run/story_turn.py` names, which work on this computer, on the web or in the story
itself; any other is refused. Schedules are listed and changed only from a chat that may read the one they run in. A
request that starts with an opening gets a user line before it, in the request alone. A chat holding only the agent's opening is in
no chat list until somebody writes there.

One rule decides who may open a chat (`chats/sessions/conversation_owner.py::require_session_owner`):

- The computer's own operator, who names no account, sees every chat.
- A caller that names an account sees that account's chats and chats that name none. Using an unnamed chat does not
  claim it.
- Chats from another computer, Lens Episodes nobody is named for, and chats the owner made that nobody stamped are
  the operator's alone.
- A connection that names an account is held to it for its whole life (`chat_binding/acting_account.py`). A paired
  device is held to the account it was paired under ([09](09-multi-device-runtime.md)).

Every door that lists or opens chats asks this rule. Do not write a second one.

### Old chats

A chat from before agents had their own stores lies in the head home's `state.db`.
`agent_runtime/old_chats/legacy_adoption.py` brings it to its agent's profile with its rows, metadata and goal. The
head's copy is archived, not deleted. An old chat already in the right store is only settled for the session owner.

- **When:** as a list asks for it, as the owner opens one, or as a paired device first uses that agent. Nothing
  sweeps at start.
- **One backup first:** `old_chats/switch_backup.py` copies the chats to `<root>/backups/chat-backup-before-switch`.
  Code never overwrites or deletes it, and `hermes backup` leaves it out. Without the backup nothing moves.
- **A chat that cannot move leaves its own store as it was**, and the answer says why (`session_busy`,
  `backup_no_space`, `chat_diverged` and others).
- Chats of a head in another Hermes root are left alone.
- After an agent's last old chat has moved, its record names its own store.

### Shared workspace chats

`workspace_chats/<ws>/state.db` holds chats that arrived through a workspace's shared chats folder. It is never an
agent's chat store. Its one writer is the fold (`shared_chats/workspace_chat_fold.py`), which can refill it from the
folder.

- **Sharing** (`runtime.workspace.chat.share`) is refused unless the workspace shares `chats`, its chats folder is bound on
  this computer and the caller may publish; an account shares only its own chats. The whole chat goes out first, then each
  turn.
- **The files** are `<session>/<machine>.<namespace>.jsonl`, one per chat and writer and only ever appended to, so two
  computers never edit one file. Secret values are masked, and an attachment leaves as a handle, never as its bytes.
- **Stopping** removes the chat's folder from the repository. Its git history, and copies others have pulled, stay. When the
  workspace stops sharing chats, this computer's folded store goes (`drop_chats`); its agents' own chats stay.

`session_search` always searches the agent's own store. It reads the workspace's shared store, read-only, only when
the agent's `recall_shared_workspaces` and the workspace's `chats` share are both on
(`shared_chats/workspace_chat_recall.py`). A chat that may read only itself never reads it. The agent's switch is off until `runtime.persona.instance.recall.set` turns
it on. A hit from the shared store names its workspace in `shared_from`. Any new way to run that tool must go through
this module.

---

## The parse cache

`agent_runtime/vocabulary/file_memo.py` remembers parsed small files in one process: YAML, skill headers, file
hashes. The key is path, device, inode, ctime, mtime and size. It holds 4096 entries and empties itself when full. A
file changed within the last 100 ms is not remembered, because a second write could carry the same stamp.
`store/parse_cache.py::DiskTier` keeps parsed skill headers in `derived_cache/` for the next process.

---

## The active workspace and realm

`WorkspaceStore.set_active` and `RealmStore.set_active` share one write, `store/base.py::activate_together`. It
orders choices by when they were **made** (`issued_at`), not by when they arrive. An older choice answers
`superseded`, the same one `duplicate`; both write nothing and emit nothing, and the RPC result carries the word as
`reason`. A workspace and the realm it implies are decided together: both pointers are written before either
`<kind>.activated` event is told.

---

## Lens state and retention

`agent_runtime/lens/store.py::LensStore` owns one WAL database, `<head home>/lens/lens.sqlite3`: manifests and
drafts, observations, minute rollups, Episodes, receipts and ingress routes.

**Sign-ins** are in `<head home>/lens/credentials.json` (`lens/credentials.py`), outside upstream's pool; callers
only learn whether one is present and when it changed. A sign-in is saved for one scheme, host and port, which
`sign_in_host` takes from the monitors that name it, never from the request. `resolve_credential` refuses any other
address, and a saved row without one, as `credential_host_mismatch`.

**Shared monitors** are a separate store, `lens_recipes/<ws>/`: one sealed manifest per shared monitor
(`lens/recipe_shelf.py`), synced as whole documents. That module does not import the Lens store, so nothing that
syncs can start a monitor. `runtime.lens.recipe.add` makes a **draft** from a recipe, with sign-in names localised
and actions dropped. `recipe_hash` and `draft_recipe_hash` say which version a revision or draft came from. More
is in [shared recipes](lens.md#shared-recipes).

**Retention** (`lens/retention.py::apply_retention`): raw observations 24 hours, minute rollups 7 days. Receipts
older than 30 days become counts per monitor, day and outcome, and their Episodes and folders go, except each rule's
newest Episode. At the receipt limit `save_receipt` folds first; a store still full settles the Episode as
`receipts_full` instead of trying forever.

How Lens works: [Lens](lens.md).
