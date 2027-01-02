# 04 — Boot and lifecycle

What happens between `Process.start` and a runtime that can answer, in the order the code runs it, and how
that runtime ends. Most stages leave a named duration on the `ready` frame (`boot_timeline`): a cold boot is
one nobody watches a console for.

**Stage 0 is Eternia's:** its app composition (`EterniaLauncher/lib/app/hermes/`,
`EterniaLauncher/packages/agents/eternia_hermes_adapter/`) hands the serve the installation, the namespace and the
home. Never assume a fixed `profiles/base` home: measuring another home measures another runtime.

## Before Stage 1 — the profile namespace (`HERMES_NAMESPACE`)

One code install per machine; N data namespaces inside it.
`hermes_cli/fork_install/namespace_bootstrap.py::apply_cli_namespace` is the first act of
`hermes_cli/main.py::_apply_profile_override`, before the modules that read `HERMES_HOME` at import. The id rules,
the layout and the refusals are in `agent_runtime/install_roots/namespace_layout.py`.

- **Contract.** `HERMES_NAMESPACE=<id>` or `--namespace <id>` anywhere before `--` (both must agree)
  resolves to `<HERMES_NAMESPACES_DIR or <base parent>/hermes-namespaces>/<id>`, beside the base root and never
  inside it. The base root is `HERMES_DEPENDENCY_ROOT`, else `HERMES_HOME`'s root, else the platform home. Ids are
  `[a-z0-9][a-z0-9-]{0,47}`, never a Windows device name; `base` names the base root. The process gets
  `HERMES_HOME=<ns>/profiles/base`, `HERMES_HEAD_HOME` and `HERMES_AGENT_RUNTIME_ROOT=<ns>/agent-runtime` when each is
  unset, and, where unset, `HERMES_DEPENDENCY_ROOT=<base>`, `HERMES_NAMESPACES_DIR`, `HERMES_REGISTRY_WRITE_FENCE=1`
  and `HERMES_DISABLE_LAZY_INSTALLS=1`; `namespace.json` is written on first resolve. A refusal is one JSON line on
  stderr and exit 2: nothing falls back to the base root.
- **Isolation.** A home, head home or store root named outside the namespace refuses at resolution (a `HERMES_HOME`
  that is the base root itself names the install and is replaced).
  `agent_runtime/install_roots/namespace.py::assert_namespace_isolation`, called by `roots.store_root`, raises for any
  of the three outside the namespace.
- **Outside Eternia** (`HERMES_LAUNCHER_SPAWNED` is not `1`) only the id in `<base>/namespace-active.json`
  (`{"schema": 1, "namespace": "<id>"}`, or schema 2 adding `"namespaces_dir": "<absolute dir>"`) is
  reachable; naming none follows it. With no record, and for `base`, `pm` and `update`, the process stays on
  the base root. With `HERMES_NAMESPACES_DIR` unset, a schema-2 record's `namespaces_dir` is the namespaces dir.
- **Stamp.** The socket owner's record, the `serve_instances` row, the `ready` frame, every service-log line and every
  `observability.emit` receipt carry `namespace` (`""` for the base root).
- **A checkout may borrow an environment.** `HERMES_DEPENDENCY_ROOT` lends another root's dependency environment; the
  running checkout's code still runs. A run from another checkout also names the lender's, `HERMES_DEPENDENCY_CHECKOUT`,
  as an absolute path. It is refused when that is given alone or is not installed, and when the dependency inputs of the
  two differ. A borrower never syncs or repairs the lender (`hermes_cli/fork_install/dependency_borrow.py`).
- **On a phone** the host app calls `configure_app_folder(app_dir, namespace=…)`
  (`agent_runtime/serve_process/in_memory.py`): base root `<app>/hermes`, namespaces `<app>/hermes-namespaces`, decided by
  the same resolver. A refusal changes nothing. `delete_namespace(app_dir, id)` is the phone's `delete`: call it before the
  runtime starts, since its own namespace is refused afterwards (`namespace_in_use_by_this_process`).

**`hermes namespace probe | list | seed | reset | delete | move`** (`hermes_cli/namespace_cmd.py`,
`agent_runtime/namespace_admin/`). Each prints one JSON object; a refusal exits 2, except `probe`'s, which rides its
`refusal`.

- `probe` is Eternia's check before a spawn; it writes nothing.
- `reset` and `delete` refuse a namespace that a serve holds, or whose session owner works or gives no answer. An idle
  owner is ended first, and none can start until they are done (`agent_runtime/serve/lifecycle/owner_away.py`).
- `move <id> --to <dir>` copies, compares every file and its size, puts the copy right and only then removes the old folder
  (`--keep` leaves it), under the same hold. The caller saves the new namespaces dir; what stored paths mean afterwards is
  [02](02-runtime-data-and-shapes.md#stored-paths-after-a-namespace-move).
- `seed <id> --from <base|id>` copies an allowlist into a new namespace, once, and names every source entry as copied,
  skipped with a reason, or borrowed (`--dry-run` prints that and writes nothing). Agent instances go along with their
  paths re-rooted and their chats unbound. `--with-memories` is refused for a namespace that is no account's. A sandbox
  `acct-<16 hex>-dev` seeds only from `acct-<the same hex>`. The bundled edition refuses `seed`
  (`namespace_dev_only`) and does not ship it.

**The store shape guard** (`agent_runtime/install_roots/namespace_manifest.py`). An older build refuses a store that a
newer one shaped, with no consent and no migration (the owner's rule). `ServeSession` asks `refuse_newer_store` after
`booting`, before the chat head is published, the skill install, the install identity and the serve token; the
start-time seed before it (`start_time_setup.py`) skips such a store too, so only the log file has a new line. An `epoch.value` above `STORE_EPOCH`, or
an unreadable one, is `namespace_epoch_newer`: one `namespace_refused` frame, a stderr line, exit 2. Otherwise the open
stamps this build's epoch and `last_written_by`. `probe` shows the verdict; `seed` from a newer source and the phone's
`configure_app_folder` refuse the same way. The manifest's keys are in [02](02-runtime-data-and-shapes.md).

---

## Before Stage 1 — the bundled-desktop build: what the interpreter is given

The Eternia Harness (Hermes inside Eternia) runs from a build, not a checkout:
`scripts/bundle_profile_package.py --profile bundled-desktop --target <target>`, driven by Eternia's release stage
step (`EterniaLauncher/scripts/ci/bundled_hermes/layout.py`).

**What the profile ships.** `agent_runtime/install_roots/bundle_profiles/bundled-desktop.yaml` names the import walk's
`packaging.roots`, the switched-off modules it never enters, the plugin folders, the resources and the extras the core
carries (`anthropic`, `mcp`, `fal`, `telegram`, `discord`, `slack`). The output holds `app/` (first-party modules the walk keeps, with their data),
`site-packages/` (only the distributions they need), `bundle-manifest.json`, `licenses.json` and `sbom.cdx.json`. There is
no wheel (`setup.py` refuses one). The interpreter is not in the output: the installer places the build that
`bundle_profiles/interpreters.lock.json` pins. `packaging.omitted_distributions` names what is left out and what that
`degrades`.

**Before a release.** Each `licenses.json` row with `review: true` needs a person's ruling, after which it is `accepted`
(`scripts/bundle_licenses.py`). The ruling on python-telegram-bot (LGPL-3.0; owner 2026-12-24, desktop installs only) is
in `bundle_profiles/licence-texts/index.json` and holds for the version it names alone. `scripts/bundle_vuln_scan.py` exits 0 clean, 1 on a vulnerability nobody waived, 2 when it
could not scan, which is no pass. A waiver in `bundle_profiles/vulnerability-waivers.json` ends on its `expires` day.

**What it leaves out is judged by a person.** The walk cannot see an unguarded lazy import inside a forced module, a
module named by a string in a table, or a plugin folder the core looks up by name. The build refuses each one that the
profile neither ships (`roots`, `forced_modules`, `plugins`) nor names with its reason under `packaging.left_out`
(`scripts/bundles/judged_absences.py`). After an upstream merge: ship what a player can reach.
`python -m scripts.bundles.absence_check` asks the same without a build.
`tests/scripts/test_desktop_bundle_runs_a_chat_owner.py` assembles the tree and runs a chat on its session owner,
and a bot against a stand-in Telegram, Discord and Slack.

**Engine packs.** `packaging.packs` names extras the core does not carry. Each is built beside the core as
`<out>-<pack>-pack/` with only the distributions the core lacks, its own `engine-pack.json`, `licenses.json` and
`sbom.cdx.json`.

| pack | extras | for |
|---|---|---|
| `speech` | `speech-tts`, `stt-onnx` | local voices and transcription ([runtime-speech-methods](runtime-speech-methods.md)) and local embeddings ([runtime-local-inference-methods](runtime-local-inference-methods.md)), all on onnxruntime |
| `provider-bedrock` | `bedrock` | AWS Bedrock: `agent/bedrock_adapter.py` imports boto3 |
| `provider-vertex` | `vertex` | Google Vertex AI: `agent/vertex_adapter.py` imports google-auth |
| `provider-azure-identity` | `azure-identity` | Entra ID sign-in for azure-foundry (`model.auth_mode: entra_id`), which `runtime.provider.list` offers with `needed_when` |

Packs are for the desktop; the phone has no provider SDK and works without them (the owner's rule;
`agent_runtime/providers/dependencies.py` answers `sdk_free: true`).

**How a pack arrives.** Eternia's seal step (`EterniaLauncher/scripts/ci/bundled_hermes/seal.py`) archives each pack and
writes `engine-packs.json`; Eternia downloads one through its Download Center, unpacks it and writes a ready marker with
the archive's SHA-256: speech when it is first turned on, a provider's when a sign-in needs it. A runtime that starts
finds every ready pack in `HERMES_ENGINE_PACKS`; one that is up takes a pack with `runtime.provider.pack.activate`
([runtime-provider-methods](runtime-provider-methods.md), `agent_runtime/providers/packs.py`). Without a pack that
provider or engine reports itself unavailable. The runtime never downloads one.

**How a pack is held and checked** (`agent_runtime/install_roots/engine_door.py`; Eternia's decision page 0041 names the same
facts). Eternia installs, repairs and removes the folders; Hermes only reads them.
- **At the start of every Python of the bundle** the `.pth` line loads that one file. It takes a shared lock on
  `<install folder>.lock`, beside each folder it was handed, and keeps it until the process ends, so Eternia removes no
  engine a running process counts on. It does not wait, reads no engine file and puts nothing on the import path. An error
  in it leaves the engines out and never stops Python. The lock is `fcntl.lockf` on Linux and macOS and `LockFileEx`
  (offset 0, length 2^63 - 1) on Windows: Dart's file lock sees both.
- **At first use**, when an import finds nothing in the core or a turn, a speech load or `pack.activate` asks, every file
  in the pack is compared with `engine-packs.json` beside this very bundle: the same list, sizes and SHA-256, no link, no
  file more or less. Once per process; then its folder joins the import path. That replaces the comparison of commits: a
  pack's own records name none, and `-s` keeps the build folder out of its bytecode, so a pack that did not change is the
  same in every build. A list (`runtime.provider.list`, `runtime.speech.status`) only says what is known already.
- **A pack that does not fit is left out**, as if it were not installed, and only it: `damaged` (a file differs), `held`
  (Eternia holds it alone; asked again at the next use) or `unverified` (no lock file, or no catalog of this build). The
  hold is let go, so it can be repaired. A turn whose provider needs it ends before the model is asked, with the reason in
  the chat; speech answers `engine_missing` with `engine_problem`; other chats go on.
- **Bytecode:** a pack's modules run on the checked bytecode inside the pack, also where Python was given a cache of its
  own outside the app (`pycache_prefix`, macOS and AppImage), and none is ever written.
- **Cost, measured 2026-12-23 on Linux with the four real packs:** about 4 ms more for a Python that does nothing, of
  which the locks are under 0.5 ms; a serve's time to `ready` is unchanged (2.6 s); a first use takes 0.1 to 1.5 s.

**One copy of a pack per process.** Each install of a pack has its own folder, so a repaired one stands beside the old.
A process keeps the folder it has: another copy of the same pack is refused `pack_copy_in_use`, and a start that was
handed two takes the first and passes only that one on. The way to a repaired copy is a restart of the serve.
`runtime.engines.in_use` (this machine's console alone) answers the folder it really uses a pack from, and in `problems` each pack it was handed
and leaves out (`agent_runtime/serve/lifecycle/engine_report.py`). `ran` names the folders whose pack finished real
work in that process: a sound made, a take transcribed, a token given out, a reply received. Held, checked or imported is
not enough, and work that fails does not count (`engine_door.did_work`). When that answer changes, a subscriber of
`runtime.lists.subscribe` hears `engines` once.

**An owner that should leave gets its moment.** One that was asked to restart leaves when nothing runs in it. Under steady
work that moment may never come, so after two minutes a new reply first waits 15 s, then 30, 60 and at most 120, two
minutes apart, until the owner has left. A running reply is never cut (`agent_runtime/serve/lifecycle/owner_rest.py`).

**When the files are replaced under a running Hermes** (an update from a terminal, a `git pull`), what is loaded goes on and
what loads later is the new version's. A new message is taken and its turn waits, up to two minutes, for the restart that
Eternia asks for once Hermes is idle; a running reply is left alone. Where no Eternia listens (`runtime.lists.subscribe`),
as in a Hermes that a terminal started, nothing waits. A Hermes that started while an update was at work
takes no chats with its old code (`owner_changing`) (`agent_runtime/serve/lifecycle/files_replaced.py`).

**When the build stalls.** Every phase prints `phase <name>: <s>s` and the build ends with `phase total`. The closure is
planned in one child interpreter; when its progress report stands still for `PLAN_STALL_SECONDS`, or it runs past
`PLAN_TIMEOUT_SECONDS` (`scripts/bundles/plan.py`), the build exits 75 with a `RETRYABLE:` line: a stop on a loaded
machine is no verdict on the inputs.

---

## Before Stage 1 — the bundled-phone build

`scripts/bundle_profile_package.py --profile bundled-phone --target <android_arm64|ios_arm64> --python-version <X.Y>`,
from `bundled-phone.yaml`. The host app brings the interpreter, so its version is named and `--bake-with` is refused.
`android_x86_64` and `ios_arm64_simulator` are for tests: a profile that names one is refused.

**On a phone a feature is absent, not switched off**: no child process, no provider SDK, no MCP client. A change that needs
one must say so in words there.

**What goes in.**

- `pool: closure`: the import walk over a seed pool (`--seed-site`) picks the distributions, only their `uv.lock` entries are
  installed, and the same walk over what was installed is the one that counts. A distribution the seed missed fails the
  build, and so does a seed older than `uv.lock` or an entry without a hash.
- `phone_wheels.lock.json` pins the wheels the lock cannot hold (Pillow and its image libraries on Android, the search
  matcher), at the lock's own version unless `PHONE_ONLY_VERSION_EXCEPTIONS` (`scripts/bundles/phone_wheels.py`) names it.
  `agent_runtime/phone/native_libs.py` loads the image libraries by path before Pillow.
- `pure_wheels` names the distributions that must come as pure Python. An Android library aligned below 16 KB ends the
  build (`scripts/bundles/elf_alignment.py`).

The gate is `python3 scripts/bundle_profile_gate.py --profile bundled-phone`
([11](11-gate-directory.md#phone-bundle)); it exits 1 while any finding remains.

**How it starts.** `agent_runtime/serve_process/in_memory.py::EmbeddedServe.start` puts `phone_forced/` on the path and
refuses without a host store for secrets and a protected history folder. Then `prepare_embedded_process` puts the
stand-ins of `agent_runtime/phone/` over what a phone lacks; a stand-in whose target has moved stops the start
(`SpawnSeamStale`).

**Regex search** (`agent_runtime/phone/file_tools.py::_content_matcher`) takes plain text as it is, then ripgrep's
matcher in the process (`agent_runtime/project_files/native_match.py`), then the `regex` package, and otherwise refuses in
words. Never Python's `re`, which has no timeout. The matcher's wheels are Android's alone, built by hand with
`scripts/native/build_project_files_match.py`, kept in `crates/project_files_match/dist/` and pinned.

---

## Stage 1 — interpreter and import tax (`interpreter_ms` and its segments)

`_cmd_serve` (`hermes_cli/harness_parts/serve_commands.py`) starts a `BootTimeline` first. Everything before that
instant is `interpreter_ms`, counted from the process's creation as psutil gives it and absent when the platform does not
say. `hermes_cli/fork_install/boot_clock.py` splits it, merged on by `_annotate_import_tax`
(`agent_runtime/serve_process/boot.py`):

- `interpreter_boot_ms`: process creation to the first anchor in `main.py`.
- `main_import_ms`: `main.py`'s own imports.
- `dispatch_ms`: `main()` to the command's first instruction. Inside it, as durations of their own, `bytecode_sweep_ms`
  (the sweep of stale `__pycache__`, `fork_install/bytecode_sweep.py::single_winner_sweep`; only what was
  compiled from files the two commits differ in goes) and `harness_parser_ms` (importing and building the harness parser).
- A start that finds nothing compiled takes about twice as long, so an install (`hermes postinstall`) and every
  update end by compiling our own code: `fork_install/own_code_compiled.py`. Upstream's update compiles too, but not on
  Windows; there `around_upstream.py` has it call ours. After a `git pull` by hand the next start compiles what changed.

`boot_clock` imports the standard library alone and must stay so: `main.py` imports it at its top, and anything more would
be paid inside what it measures.

**The `harness` command is found and parsed without loading a plugin.**

1. `fork_install/plugins_declared_cli.py::discover_declared_cli_commands` finds the manifest that declares it. A
   fingerprint of every plugin manifest's size and time, kept in `<HERMES_HOME>/cache/declared_cli_commands.json`, saves
   re-reading them all. Whether the plugin is enabled is read live each time, so a hit never changes which plugin wins.
2. `fork_install/main_declared_parser.py::declared_command_parser` builds the top-level flags, `chat` and that one
   command instead of the whole tree. It answers None, and the whole tree is built, for any other command, a plugin
   that fails to attach, `HERMES_SAFE_MODE` or `HERMES_DISABLE_FAST_DECLARED_LAUNCH=1`.
3. The row's `setup: "<module>:<function>"` in `plugins/eternia-harness/plugin.yaml` names the function that builds the
   parser, so `harness --help` runs nothing else.

Each harness verb's entry (`harness_parts/entry.py::_harness_entry`) then runs `start_time_setup.run_start_time_setup`
before its handler: the process globals that the plugin's `register(ctx)` installs too, and, once per process and set of
stores, the seed of missing keys in each agent's `config.yaml`. No old format is rewritten at a start (the owner's rule).
For `serve` the git reads of the build stamp begin on their own thread before that.

## Stages 2-3 — `booting`, then the homes

The `booting` frame goes out before any heavy work and carries the segments above. A supervising Eternia tells a live
cold boot from a wedged child by it alone: put nothing in front of it.

Then `capture_serve_homes` (`agent_runtime/serve_process/serve_homes.py`, `head_publish_ms`) reads the home this serve's
requests run under, once, and publishes the chat head home into the store root (`publish_chat_head_home`, its one
writer) so that other processes on the root know it. A serve writes its own place into no `config.yaml`.

The store shape guard follows, then the skill install (`skill_install_ms`): every Harness skill is copied into this
namespace's `shared/skills`, which is where a chat loads it from. A failed copy is said and does not stop the start.

## Stage 4 — service foundations (`service_foundations_ms`)

All before `ready`, because `ready` carries them: a client never needs a second question to learn what it reached.

1. **Which code, which secret, which install** (`agent_runtime/serve_process/boot_greeting.py`). The `build` block is
   `commit`, `dirty`, `source`, `resolved_at`, `code_tree`, `code_tree_rule`, `code_tree_reason`, `uv_lock_sha256` and
   `uv_lock_reason`, also on the registry row and the socket greeting. Two serves run the same build when `code_tree`, `commit`,
   `dirty` and `uv_lock_sha256` agree. `code_tree` is a digest of the tracked files a runtime can load, `git ls-tree -r HEAD`
   less `docs/`, `tests/`, `.github/`, `Harness_Brain/` and the markdown in the repository's root
   (`agent_runtime/build_identity/build_identity.py`), so a commit that only wrote prose restarts nothing. The rule rides
   beside it because Eternia applies the one it is handed. `auth` says only the token's state, never its value: no frame,
   log or event may carry it.
2. **The transport** (`boot_sockets.py`). One serve per root holds the socket lane, decided by an OS lock
   (`agent_runtime/serve/socket/serve_socket/owner_lock.py`). A dead owner's lane is taken over (`took_over_from`). A
   live one that is leaving (`draining_at` on its record, or no registry row) is waited for up to 25 s. A healthy one is
   refused at once, and the loser serves stdio alone and says `lock_held_by` on `ready`; a `--service` loser emits
   `serve_owner_exists` and exits 0 before it has a pool, a row or a `ready` frame. The port is bound here and accepts
   only after `ready`. Without this lane there is no LAN listener either (`socket_unavailable`,
   [03](03-transport-and-wire.md)).
3. **The records** (`boot_records.py`), in this order: the registry row; the `--service` log; the prune of rows whose
   process is provably dead; the end-reason recorder. The log comes before the prune so that what the prune did can be
   read, and the row before both so that the prune sees this serve alive.

The end-reason recorder is a Windows console handler, `SIGTERM`/`SIGHUP` handlers that record and then die as before,
and an `atexit` hook. It is armed only when the caller passes `record_end_reason=True` (`_cmd_serve` does), because it
changes the host process.

The `--service` log is `serve_instances/<pid>.stderr.log`: every completed stderr line, the logging root handler when
it wrote to stderr, and what is written after the loop ends. A serve whose parent holds its pipes keeps no such file.
There is no `dup2`: every child would inherit it. The files' shapes are in
[02](02-runtime-data-and-shapes.md#serve_instances--the-row-the-end-reason-sidecar-and-the-service-log).

## Stage 5 — the sweeps, and the session owner's start

`agent_runtime/serve_process/boot_sweeps.py::run_boot_sweeps`, each step failing open:

- `default_scope_ms`: a namespace that holds no agent gets the shipped ones, and one without the Default realm and
  workspace gets them (`ensure_default_scope`). Only empty active pointers are set; a chosen workspace never moves.
  `default_scope_created: true` rides `ready` when this start made them.
- `cut_retires_ms`: an agent's removal that a stopped process left half done is finished, so its place leaves the map.
- `realm_rekey_ms`: a realm that owes a re-key gets it now, while nothing runs.

No sweep repairs a broken turn: the session owner settles what its last process left when it starts
([05](05-chat-turn-lane.md)).

Right after the sweeps the serve starts the **session owner** on a thread of its own, and does not wait for it
(next section).

## The session owner — what the chats run in

Every chat runs on upstream's gateway in sessions-only form: no cron ticker, and no messaging platform but the agents'
own bots (below). One owner serves a Hermes root and every agent profile in it, on a thread of the serve
(`agent_runtime/serve_process/embedded_authority.py`), on a computer as on a phone. It ends with the serve.

**Who starts it.** The serve that holds its root's socket lock, beside its own start, when Eternia set
`HERMES_SESSION_OWNER_CHATS=1` (`background_workers.py::_start_session_owner`). Otherwise the first
`runtime.gateway.attach` or a paired device's first chat frame does; each waits for a start under way and gets its
answer. Work, a schedule, Lens and an agent's request call it in the same process
(`agent_runtime/turn_requests/authority_client.py`). A second serve of the root runs no chats.

**Where its records lie.** Its lock, control socket and status are the root's, so a terminal's `hermes` attaches to this
owner and starts none. The process's own home stays the agent's that Eternia named, for the keys around the process are
that agent's: upstream reads them as belonging to whoever that home is (`embedded_authority.py::_fit_the_desktop`).

**When another Hermes runs the root's chats**, one that a terminal's `hermes` or a service started keeps them, and the
attach says who it is (`owner_not_ours`, [03](03-transport-and-wire.md#from-this-machine)). It ends only on the person's
word, `runtime.gateway.stop_other` (`owner_change.py::stop_other_hermes`): a service through `hermes gateway stop`, or its
manager would start it again. The chats' own process of an older Eternia is asked to leave once idle, and while an update
holds the install nobody takes the chats (`gateway_attach.py::make_room_for_the_owner`). One that is only starting, or has
left and not ended yet, is looked at again for up to 15 s (`embedded_authority.TRY_AGAIN_AFTER`).

**In a terminal** `hermes gateway status` says that the gateway runs inside Eternia, and `stop` and `restart` say to close
Eternia (`hermes_cli/fork_install/around_upstream.py`): upstream knows a gateway by its command line, and this is the serve's.

**What upstream changes in the whole program** holds for the serve too. Its `tui_gateway.server` makes stdout the stderr
as it is imported; the serve keeps its own, or no command would be answered (`frames.py::_KeepsTheServesOutput`).

**How it starts quickly.** It takes chats first and looks for its agents' tool servers (MCP) beside that, three profiles
at a time, the agent that gets a message first (`owner_tool_servers.py`, `agent_runtime/mcp/admission/start_search.py`).
A person's turn waits for a server until that has had 10 s from its own start, at most 30 s in all, and then runs
without it; a turn nobody watches waits up to 30 s. A Stop ends the wait. A full gateway still searches first.
What Eternia changes in the gateway goes on in one place, once `gateway.run` is whole (`owner_whole.put_on_the_owner`):
put a new change there, never at a plugin's load.

Tried to start it sooner, measured and dropped (the branches stay on `origin` with the code):

- Taking chats before the turn machinery is warm (`lane/w1260-warmafter`): with seven agents the attach came about 2.6 s
  sooner, but the first chat took about 2 s longer to make and its first answer came about 1.4 s later. Begun where
  upstream begins the warm-up, the gain was lost in the noise.
- Reading each plugin manifest once for all profiles (`lane/w1260-manifests`): no sooner start, at most about 0.4 s of
  processor time saved.

**How it ends.** With its serve, which waits up to 20 s for it. When the person closes Eternia while agents answer, those
answers end first ([09](09-multi-device-runtime.md#the-runtime-outlives-the-launcher)). `{"op":"stop_session_owner"}` ends it before this install's files are replaced: a working one is left alone and counted
unless `force`, and no new one can start until this serve ends or five minutes pass.

## Stage 6 — `ready`

After the pool and the LAN listener are up, `ready` carries `build`, `auth`, `install`, `instance`, `socket`,
`gateway`, the RPC manifest, the ops manifest, `boot_id`, `namespace`, `service`, `starter_pid`, `parent_pid` and
`boot_timeline` (`agent_runtime/serve_process/ready_frame.py`). The blocks are always present and each states its own
outcome (`error:…`): a missing one would read as an old runtime. The same numbers go to `agent.log` as
`harness serve boot timeline: …` ([07](07-observability.md)); `elapsed_ms` leaves the interpreter out, `total_ms`
counts from process creation.

After it start the background workers (`background_workers.py`): the liveness pump on every serve; the Work engine with its
schedules, the one-second pass over what is owed, and Lens on no serve whose root another one holds, since two runners over
one store would start one turn twice. Then the socket accepts.

## Console suggestion lifecycle

`agent_runtime/console/drafts/service.py::ConsoleSuggestions` belongs to the serve, is made on first use and holds only
the setting. The liveness pump reads the setting on its beat, so a change made outside the serve is noticed. Each
subscription has at most one change waiting. The suggestion itself is made by the session owner after a turn and kept in
its memory (`agent_runtime/turn_run/owner_suggestions.py`), so it ends with that process. The setting is in
[03](03-transport-and-wire.md#optional-console-follow-up-suggestions), the suggestions in
[05](05-chat-turn-lane.md#opt-in-follow-up-drafts).

## Agent-create phases

One `agent_create_phases persona=… instance_ms=… phases=… pid=…` line per new agent
(`agent_runtime/agent_lifecycle/agent_create_phases.py`). `PHASE_ORDER` names every phase: `bindable_ms`,
`chat_root_ms`, `instance_write_ms`, `event_append_ms`, `spawned_by_write_ms`. Only what ran is printed, and a key that is
not in the tuple is refused.

## Restart: what it waits for

A restart is a drain and a new start (`hermes harness serve recover`,
`agent_runtime/serve/lifecycle/serve_lifecycle/recovery.py`). Which drain decides what may hold it
(`agent_runtime/serve/lifecycle/serve_idle.py`):

| asked with | refused (`drain_deferred`, `held_by`) while |
|---|---|
| `drain_if_idle`, what Eternia sends by itself when the code changed | a chat replies in this program (`chat_turn`); a character is being generated (`long_run`); a cron job runs in this process (`cron_job`); a group discussion runs (`discussion`); or that cannot be read (`unreadable`) |
| `drain_for_restart`, a person's restart | a chat replies or a character is being generated. |
| `drain` | nothing |

A serve that does not greet within 10 s is answered as `unavailable` and nothing is ended; once it has greeted, a drain keeps
the whole deadline (90 s). Over the socket each needs `"force": true`. Reads and other short requests hold none of them: a drain waits for those anyway. The `busy` frame's `held_by` is the
answer `drain_if_idle` would get.

## Shutdown

`agent_runtime/serve_process/serve_ending.py`, `drain.py`, `drain_ops.py`.

**Ordinary.** A stdio `shutdown` waits for the pool and then gives up the lane; end of input gives up the lane first,
because the parent is gone. Giving up the lane tells the socket clients `shutdown`, closes the socket, removes the row and
writes the end reason. The wait for the pool ends after 15 s, unless a character is being generated; with work still
stuck the process leaves with code 3. `shutdown` is refused on a socket (`OPS_STDIO_ONLY`).

**Detached (`--service`).** End of input only means that the starter left: the serve says `stdio_owner_detached`, stops
writing to the pipe, keeps its sockets and waits. A forced `drain` over the socket or `SIGTERM` ends it (Windows delivers
none). A stdio `shutdown` before that is still an order. `--service --no-socket` is refused: no drain could reach it.

**Owned (`--parent-pid <pid>`).** Watched from before `booting`. When the owner exits, the serve tells its clients
`parent_exited` and drains; one that is still booting ends at once. A non-positive pid is refused
(`invalid_parent_pid`, exit 2). Each `launcher_beat` moves the watch to the Eternia that beats, and what its end then means is
[09](09-multi-device-runtime.md)'s. Without the flag nothing is watched until an Eternia beats.

**Drained.** New work is refused, work in flight finishes, and one terminal frame accounts for both: `drain_complete`, or
`drain_timeout` (exit 3) after `DEFAULT_DRAIN_DEADLINE_SECONDS` (30), which a running character generation and the answers of
agents extend: those end first and none begins ([09](09-multi-device-runtime.md)), and `draining` says `held_by: chat_turn`. A drain
never also says `shutdown`. If the input ends first, the serve waits 5 s for the drain's word and then says
`drain_abandoned` (exit 3). The wire is [03](03-transport-and-wire.md)'s.

**Every ending names itself** in `serve_instances/<pid>.ended.json`. The first word wins.

| ending | word |
| --- | --- |
| a drain, however it went (the terminal frame says how) | `drained` |
| a stdio `shutdown` | `shutdown_op` |
| end of input without `--service` | `stdin_eof` |
| Ctrl-C, Ctrl-Break, `KeyboardInterrupt` | `ctrl_c` |
| the console window closed | `ctrl_close` |
| logoff or machine shutdown; `SIGHUP` | `logoff` |
| `SIGTERM` | `sigterm` |
| the `--parent-pid` owner exited | `parent_exited` |
| Eternia said it quits, then left | `launcher_quit` |
| Eternia crashed or hung past its relaunch budget | `launcher_restart_limit` |
| an uncaught exception | `uncaught:<Type>`; the traceback is in the `--service` log alone |
| anything else that ended the interpreter | `unknown_exit` |
| `TerminateProcess`, `taskkill /F`, `SIGKILL` | none: the absence is the reading |

**The agents' bots** on chat apps run in the session owner. Upstream's gateway connects them, behind one
guard (`agent_runtime/messaging/platforms/guard.py`); if any part of it cannot be put on, no bot is connected and the
chats go on. The owner looks at the bots every 30 seconds and at each change. A bot stops when Eternia is closed, unless
it is set to keep answering and its Hermes runs on. No bundle has them today.

## One serve's scope

What a feature keeps for one serve lives in that serve's `ServeScope` (`agent_runtime/vocabulary/serve_scope.py`), not in
the process. A feature's owner object is made when it is first read, only that feature reads it, and the owners close at
the stop, the last made first. `agent_runtime/store/owner.py::StoreOwner` is one.

- The scope is bound around the serve's run, each frame and each job of the pool. A plain thread starts without it, so
  `agent_runtime/serve_process/` starts threads only through `vocabulary.start_serve_thread`
  (`tests/tooling/test_serve_threads_start_bound.py`).
- A `harness` command has a scope of its own (`harness_parts/entry.py::_harness_entry`).
- Outside one, or after it closed, `owner_of` gives None.
- State that stays with the process names its reset with `register_process_state`.

---

## Invariants

1. **Absent means "not measured", never zero** (`boot_timeline.py`, `boot_clock.py`).
2. **A phase is recorded as it completes**, and one recorded twice adds up, so a boot that hangs still shows what it
   finished.
3. **An instrument never takes the boot down.**
4. **`booting` comes before all heavy work**, and every block on `ready` is there whatever happened.
5. **`boot_clock` imports the standard library alone.**
6. **Turns wait per chat, not per process.** `agent_runtime/turn_run/operator_turn_scopes.py::scopes` holds the chat
   root's lock for the run; other chats run beside it, also while one waits for an approval. That holds because a turn
   binds its homes and its folder in context and never calls `os.chdir`
   (`tests/agent_runtime/test_serve_cwd_serialization_invariant.py`). No run writes `HOME`.
7. **A Windows `python.exe` under a base `Python3xx\` in the process tree is healthy**: it is what the venv's own
   `python.exe` starts (`hermes_cli/gateway.py::_filter_venv_launcher_stubs` folds the pair).
