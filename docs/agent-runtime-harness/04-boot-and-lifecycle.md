# 04 — Boot and lifecycle

What happens between `Process.start` and a runtime that can answer authoritatively, in the
order the code runs it. Every stage is named by the receipt it emits, because a cold boot is
the boot nobody is watching a console for — the instrument is the only witness. The serve
process is not the slow part: typically ~1.5-3 s, with a tail to 4.3 s (Stage 6).

**Stage 0 is Launcher's:** app composition supplies the selected installation,
profile home and runtime root to the shared core service. Never assume a fixed
`profiles/base` home. The spawn/attach receipt records the effective selection;
measuring another home measures another runtime. Launcher composition lives in
`EterniaLauncher/lib/app/hermes/`, transport ownership in
`EterniaLauncher/lib/core/services/hermes/`.

## Before Stage 1 — the profile namespace (`HERMES_NAMESPACE`)

One code install per machine; N data namespaces inside it (plan
`EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md`).
`hermes_cli.fork_install.namespace_bootstrap.apply_cli_namespace` is the first act of `_apply_profile_override`,
before any hermes module imports:

- **Contract.** `HERMES_NAMESPACE=<id>` or `--namespace <id>` anywhere before `--` (both must agree)
  resolves to `<HERMES_NAMESPACES_DIR or <base parent>/hermes-namespaces>/<id>`, a sibling of the
  base root (`HERMES_DEPENDENCY_ROOT`, else `HERMES_HOME`'s root, else the platform home). Ids are
  `[a-z0-9][a-z0-9-]{0,47}`; `base` names the base root. The process gets `HERMES_HOME=<ns>/profiles/base`,
  `HERMES_HEAD_HOME`, `HERMES_AGENT_RUNTIME_ROOT=<ns>/agent-runtime` when unset, and `setdefault`s
  `HERMES_DEPENDENCY_ROOT=<base>`, `HERMES_REGISTRY_WRITE_FENCE=1`, `HERMES_DISABLE_LAZY_INSTALLS=1`;
  `namespace.json` is written on first resolve. Any refusal is one JSON line on stderr and exit 2.
- **Isolation.** An explicit home outside the namespace refuses at resolution;
  `agent_runtime.install_roots.namespace.assert_namespace_isolation` (in `paths.store_root`) raises for any store,
  home or head home in the base root, another namespace or elsewhere.
- **Outside the launcher** (`HERMES_LAUNCHER_SPAWNED` unset) only the id in `<base>/namespace-active.json`
  (`{"schema": 1, "namespace": "<id>"}`, or schema 2 adding `"namespaces_dir": "<absolute dir>"`) is
  reachable; unset with a record follows it; unset with no record, `base`, `pm` and `update` stay on
  the base root. With `HERMES_NAMESPACES_DIR` unset, a schema-2 record's `namespaces_dir` IS the
  namespaces dir (the launcher's shared folder outside both installs; `list` and `probe` read it too)
  and is exported to every child; schema 1 keeps the base-sibling default (RT-NAMESPACE-ACTIVE-RECORD-DIR).
- **Chats on the session owner.** Every chat runs there, whoever started Hermes. The first `gw` frame a paired device
  sends for a profile settles that profile's old chats, and the owner settles an old chat as it opens it; both make a
  backup first. `hello_ok` says `session_owner_chats: true`, so an Eternia replaces a kept serve from before this.
- **Stamp.** The owner record, the `serve_instances` row, the `ready` frame, every service-log line and
  receipt line carry `namespace` (`""` for the base root).
- **`hermes namespace probe | list | seed | reset | delete`** (`hermes_cli.namespace_cmd`,
  `agent_runtime.namespace_admin.namespace_admin`, `agent_runtime.namespace_admin.namespace_seed`): `probe` is the launcher's pre-spawn
  capability check (exit 0 + JSON); `seed` copies the allowlist once, at creation, and accounts every
  source entry as copied, skipped with a reason, or borrowed (`seed --dry-run` prints that plan and
  writes nothing; `--with-memories` adds each home's `memories/` and is refused unless the target is
  `acct-<16 hex>` or its sandbox `acct-<16 hex>-dev`, which `list` reports as kind `account-sandbox` and
  which seeds only from `acct-<the same hex>`, at most once — RT-NAMESPACE-SANDBOX-KIND); `seed` also carries every persona instance (hired and canonical) and the alias
  registry REBASED — source-root paths re-rooted under the namespace, session/run/heartbeat bindings
  cleared, `state: idle` — refusing `namespace_instance_not_rebased` if a value still names the source,
  and lists each office placement as resolved or "placed but no source instance"
  (`namespace_seed.instances`); `reset`/`delete` refuse a busy namespace. **`seed` is Developer Edition
  only** (owner 2026-10-19): on the bundled edition (build stamp `payload: bundled`,
  `hermes_cli.steward.is_bundled_payload`) it refuses `namespace_dev_only` before importing anything,
  and both bundled profiles switch its modules off;
  `probe`, `list`, `reset` and `delete` ship everywhere.
- **The store shape guard** (`agent_runtime/install_roots/namespace_manifest.py`; 02 § "The namespace
  manifest and the store epoch"). An older build refuses a store a newer one shaped, with no consent
  and no migrations (owner 2026-12-11, "Keep the refusal"). `ServeSession.run` runs
  `namespace_manifest.refuse_newer_store` as its first act after `booting`, BEFORE
  the skill install, the install identity and the serve token, each of which writes into the store.
  The manifest's `epoch.value` (absent = 0) above `STORE_EPOCH`, or unreadable, refuses
  `namespace_epoch_newer` ("This data was made by a newer Hermes. Update to open it."): one
  `namespace_refused` frame, a stderr line, exit 2, nothing written. Otherwise the store opens and the
  open stamps `epoch.value = STORE_EPOCH` and `last_written_by`. `hermes namespace probe <id>` prints
  `epoch {stored, mine, verdict}` (`ok`, `newer` or `unscoped`; `newer` also rides `refusal`); `seed`
  from a newer source and the phone's `configure_app_folder` refuse the same way; `reset`, `seed` and
  a new namespace stamp this build's shape.

---

## Before Stage 1 — the bundled-desktop build: what the interpreter is given

The Eternia Harness (bundled Hermes inside the Launcher) runs from a build, not a checkout. The
build is `scripts/bundle_profile_package.py --profile bundled-desktop --target <target>`, driven by
the Launcher's release stage step (`EterniaLauncher/scripts/ci/bundled_hermes/layout.py`) and by
its QA bundle cache (`EterniaLauncher/tool/stagec_qa_mcp_server/lib/qa_harness_bundle.dart`). The
measured closure and its owner rulings of 2026-09-28 are in
[`docs/downstream/bundled-desktop-closure-2026-09-28.md`](../downstream/bundled-desktop-closure-2026-09-28.md);
this section is the build as it stands.

**What the desktop bundle leaves out.** The import walk cannot see a lazy import inside a switched-off module that ships,
a module named by a string in a table, or a plugin folder the core looks up by name. The build refuses each one that
`bundled-desktop.yaml` neither ships (`packaging.roots`, `forced_modules`, `plugins`) nor names with its reason under
`packaging.left_out` (`scripts/bundles/judged_absences.py`). After an upstream merge a new entry there is a judgement to make:
ship what a player can reach. `python -m scripts.bundles.absence_check` asks the same of both profiles without a build, in
about ten seconds once it has seen the tree. `tests/scripts/test_desktop_bundle_runs_a_chat_owner.py` assembles the profile's tree and runs a
chat on its session owner, with its tools and without the shell family.

**What the profile ships.** `agent_runtime/install_roots/bundle_profiles/bundled-desktop.yaml` names the walk's
`packaging.roots` (the serve entry `hermes_cli.main`, `hermes_cli.harness_parts.entry`, `run_agent`,
`model_tools`, `agent_runtime`, `cron.scheduler`, `hermes_cli.local_runtime`, and the local speech
roots), the switched-off modules the walk never enters, the bundled plugin directories, the
resources (`skills`, `locales`, `docs/agent-runtime-harness/harness-skills`) and the extras the
core carries (`anthropic`, `mcp`, `fal`). The core output holds `app/` (first-party modules the
closure keeps, their package data and the resources), `site-packages/` (only the third-party
distributions the closure needs), `bundle-manifest.json`, `licenses.json` and `sbom.cdx.json`.
Measured 2026-10-16 (win32-x64, the commit this section landed with): 2,816 first-party modules in
3,328 files, 76 distributions in 6,049 files; 9,387 files, 152.9 MiB on disk in all.

**Engine packs.** `packaging.packs` names extras the core does NOT carry. Each is built beside the
core as `<out>-<pack>-pack/` holding only the distributions its selection ships and the core's does
not, with its own `engine-pack.json`, `licenses.json` and `sbom.cdx.json`. Measured 2026-10-16
(win32-x64, files and bytes on disk of the whole pack directory):

| pack | extras | distributions | files | size | why it exists, and the code path that imports it |
|---|---|---|---:|---:|---|
| `speech` | `speech-tts`, `stt-onnx` | flatbuffers, numpy, onnx-asr, onnxruntime, protobuf | 894 | 73.9 MiB | local TTS and STT (`runtime.speech.*`, [runtime-speech-methods](runtime-speech-methods.md)): `agent_runtime/speech/onnx_voice.py` and `agent_runtime/speech/stt_engines.py` import onnxruntime / onnx-asr; local embeddings and image tags (`runtime.embed.texts`, `runtime.vision.tag`, [runtime-local-inference-methods](runtime-local-inference-methods.md)) run on the same onnxruntime (`agent_runtime/local_inference/runners.py`) |
| `provider-bedrock` | `bedrock` | boto3, botocore, jmespath, s3transfer | 2,079 | 19.8 MiB | the AWS Bedrock provider: `agent/bedrock_adapter.py` imports boto3 (`_PROVIDER_PACKAGE_REQUIREMENTS["bedrock"]` in `agent_runtime/providers/runtime_environment.py`) |
| `provider-vertex` | `vertex` | google-auth, pyasn1, pyasn1-modules | 270 | 1.9 MiB | the Google Vertex AI provider: `agent/vertex_adapter.py` imports google.auth (`_PROVIDER_PACKAGE_REQUIREMENTS["vertex"]`) |
| `provider-azure-identity` | `azure-identity` | azure-core, azure-identity, msal, msal-extensions | 224 | 1.7 MiB | Entra ID auth for azure-foundry (`model.auth_mode: entra_id`): `agent/azure_identity_adapter.py` imports azure.identity; `runtime.provider.list` offers it on the azure-foundry row with `needed_when: {auth_mode: entra_id}` (`_PROVIDER_MODE_PACKAGE_REQUIREMENTS` in `agent_runtime/providers/runtime_environment.py`; re-measured 2026-10-16 after the closure resolved the shared `azure` namespace by its dotted import) |

There is no Mistral pack: owner ruling 2026-10-16 dropped `provider-mistral` (mistralai), which no
`runtime.provider.list` row and no Launcher surface reached.

**Owner ruling (2026-10-15): provider packs are desktop-only, and mobile works without them.** The
phone edition is SDK-free (`agent.provider_sdks: false`; `agent_runtime/providers/dependencies.py`
answers `sdk_free: true` and never names a pack).

**How the Launcher fetches a pack.** The release seal step
(`EterniaLauncher/scripts/ci/bundled_hermes/seal.py`) archives each pack and writes
`engine-packs.json` beside the core (archive, size, SHA-256, URL); the publish step
(`EterniaLauncher/scripts/deploy/publish_engine_packs.py`) uploads the archives behind the
backend's gated download route. The Launcher downloads a pack through its Download Center, unpacks
it into its own engine-packs folder and writes a `.ready` marker carrying the archive's SHA-256
(`EterniaLauncher/lib/core/services/hermes/hermes_bundled_engine_packs.dart`): the speech pack the
first time speech is enabled, a provider pack when the user signs in to a provider whose row in
`runtime.provider.list` `dependencies` says `pack_available`
(`EterniaLauncher/lib/core/services/hermes/hermes_provider_packs.dart`). A runtime started after the
unpack finds every ready pack through `HERMES_ENGINE_PACKS` and the core's
`site-packages/hermes-engine-packs.pth` (next section); a runtime already up takes one with
`runtime.provider.pack.activate` ([runtime-provider-methods](runtime-provider-methods.md),
`agent_runtime/providers/packs.py`). No pack = the engine's imports fail = that provider or engine
reports unavailable, never a crash and never a download by the runtime.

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

**Which copy of a pack is used.** Each install of a pack has a folder of its own, so a repaired one stands beside the
old. A process keeps the folder it has: another copy of the same pack (known by the name in its `engine-pack.json`) is
refused `pack_copy_in_use` before anything changes, and a start that was handed two takes the first and passes only that
one on. The way to a repaired copy is a restart of the serve. Its start compares the engine folders of the chats' process
with its own; one of this same install that has others is asked to leave, once: it goes on answering, leaves by itself
when nothing runs in it, and the next attach starts one with the current folders
(`agent_runtime/serve/lifecycle/owner_change.py`). A pack turned on in a running serve is followed by the same look, in the
background. `runtime.engines.in_use` (this machine's console alone) answers, for the serve and for the chats' process,
the folder each really uses a pack from, whether it was started from this install, and whether it is replaced by
itself once idle: `{contract, processes: [{process: "serve" | "chats", this_install, answered, restarts_when_idle,
engines: {pack: folder}, problems: {pack: "damaged" | "held" | "unverified"}}]}` (`agent_runtime/serve/lifecycle/engine_report.py`). `this_install` is null when it cannot be
told; a pack in `problems` was handed to the process and is not used by it; `engines` and `problems` are null, with `answered: false`, when the process does not say; `chats` is absent when none runs.

**The build phases, measured.** Every phase prints `phase <name>: <s>s` into the build log, flushed
as it ends, and the build closes with `phase total` (`phase` in `scripts/bundle_profile_package.py`),
so the QA bundle log says where its time went. The closure step plans the core and every pack in
ONE child interpreter over one walk of the profile (`distribution_plans` →
`scripts/bundle_profile_closure.py` `plan_jobs`: `WalkFacts` once, then one `GraphFacts` per set of
site directories, each file parsed once per process), and re-plans the written core and packs from
their OWN metadata in one more child (`verify_jobs`). Measured 2026-10-16, win32-x64, both runs on
the same box with other lanes' work on it (CPU 60-100%), so the absolute seconds are load-inflated
and the ratio is the claim:

| phase | before (22 closure children) | after (2 children) |
|---|---:|---:|
| `pool` (uv install of the pins) | 40.4 s | 18.2 s (uv cache warm) |
| `plan` (core; before: `plan core`) | 243.1 s | 81.0 s — one child for the core and all five packs, 47.2 s |
| `copy core` | 53.9 s | 54.6 s |
| `plan pack <p>` ×5 | 252–291 s each | folded into `plan` |
| `copy pack <p>` ×5 | 1–18 s each | 1–18 s each |
| `verify plan` (one child, six site sets) | — | 46.0 s |
| `verify core` (incl. the serve import probe) | 315.7 s | 55.3 s |
| `verify pack <p>` ×5 | 207–303 s each | 0.1–0.9 s each |
| `total` | **3,384 s** | **297 s** |

Both builds' outputs are identical file for file except the commit stamps (proof in `68e1b687bae`,
the commit that landed the one-walk planner).

The planning child reports progress (its step and its parse count) every 5 s; it is stopped when
that report stands still for `PLAN_STALL_SECONDS` (300 s) or runs past `PLAN_TIMEOUT_SECONDS`
(1,800 s), and the build then exits `EXIT_RETRYABLE` (75) with a `RETRYABLE:` line — a stop on a
loaded machine is not a verdict on the inputs.

---

## Stage 1 — interpreter and import tax (`interpreter_ms` and its segments)

`_cmd_serve` starts a `BootTimeline` as its first instruction (`serve.py`).
Everything before that instant is `interpreter_ms`: process creation → the command's own first
statement, resolved through psutil and **simply absent when the platform will not give a
creation time** (`agent_runtime/serve/registry/boot_timeline.py:108-118`). That one number used to be the
whole story, and on the 2026-08-17 cold boot it was 20,421 ms. It is now split by
module-global anchors written by the four places that can see the boundaries
(`hermes_cli/fork_install/boot_clock.py:47-61`), merged on by `_annotate_import_tax`
(`serve.py`):

`interpreter_boot_ms` (process creation → `main.py`'s first statement: interpreter + `site` +
package import) · `main_import_ms` (`main.py`'s 71 module-scope import statements, 166 imported
names) · `dispatch_ms`
(`main()` entry → this command's first instruction) · and, as DURATIONS inside `dispatch_ms`,
`bytecode_sweep_ms` (the launch-time stale-`__pycache__` sweep) and `harness_parser_ms`
(importing the harness parser tree + parser registration).

`_boot_clock` is **stdlib only, and must stay that way**: `main.py` imports it at its very top,
so anything it reached for would be paid before the first anchor is readable — the measurement
inside the thing measured (`boot_clock.py:29-31`).

Two segments have had work aimed at them, and both landed. **`bytecode_sweep_ms`** — a commit
that moved no runtime file keeps its bytecode, and the sweep is timed on every path
(`hermes_cli/fork_install/bytecode_sweep.py::single_winner_sweep`, wrapping upstream's
`main_web_build._sweep_stale_bytecode_if_checkout_changed` in one fork line); two processes sweeping
at once each purge, which costs time, never correctness. **`harness_parser_ms`** — the
`hermes_cli.harness` import used to drag a full plugin-discovery walk in through
`tool_visibility` → `model_tools`; it is now function-local (`agent_runtime/chat_tools/registry_population.py::ensure_tool_registry_populated`).

**The declared-command scan** (`RT-HARNESS-ARGV-MANIFEST-SCAN`, 2026-10-19). Every `hermes harness …`
process — each CLI call, each serve boot, each test child — runs
`hermes_cli/fork_install/plugins_declared_cli.py::discover_declared_cli_commands` to find the manifest that
declares `harness`. It no longer parses every `plugin.yaml` to do so: a fingerprint cache at
`<HERMES_HOME>/cache/declared_cli_commands.json` (`hermes_cli/fork_install/plugins_declared_cli_cache.py`, the home
resolved at call time) keys the declaring winners on an over-approximating stat enumeration of every
manifest-named file the upstream walk could read (the bundled, user and opt-in project roots, depth two,
no skip list) plus `HERMES_ENABLE_PROJECT_PLUGINS`. A hit re-parses only the declaring manifest(s); a miss
runs the full walk and rewrites the file; an unwritable or corrupt file is a miss, never an error. The
enable gate is never cached — it runs on the re-parsed manifest against the live config on every call —
so **a hit never changes which plugin wins or whether it is enabled**. Measured in-process 2026-10-19,
n = 20 each, box at 100 % load (upper bounds): miss median 134 ms, hit median 18.5 ms (102 files
stat'ed). Receipt at debug: `declared_cli_scan cache=hit|miss|unwritable files=N ms=N`. The superset is
pinned by the gate `tests/hermes_cli/test_declared_cli_cache_superset.py`.

**The declared-command parser** (`RT-HARNESS-SERVE-SKIP-UPSTREAM-PARSERS`, 2026-11-12). `hermes_cli/main.py::main`
asks `hermes_cli/fork_install/main_declared_parser.py::declared_command_parser` for the parser before it builds
upstream's whole tree: for an argv whose first positional is a top-level manifest-declared plugin command
(`hermes harness …`) it answers the top-level flags, `chat` and that one command, and `main()` goes on
unchanged — container routing, the parse, startup discovery, dispatch. Any other argv, a plugin that fails
to attach, `HERMES_SAFE_MODE`, or `HERMES_DISABLE_FAST_DECLARED_LAUNCH=1` answers None and the whole tree
is built as before. The one seam in upstream's file is the owner's ruling of 2026-11-12 (one import, one
call; the footprint ledger's `hermes_cli/main.py` row). Measured on the Linux dev box 2026-11-12, warm
bytecode, 11 interleaved runs each at load 42: `hermes harness serve --help` 1.50 s → 1.24 s median, the
parser build inside it 0.76 s → 0.49 s (76 subcommands → 2); what was left of the build was the transient
harness plugin load, removed next. Pinned by `tests/hermes_cli/fork_install/test_main_declared_parser.py`.

**The `harness` parser without the plugin load** (`RT-HARNESS-PARSER-PLUGIN-LOAD-TWICE`, 2026-11-12). A
`cli_commands:` row may name its parser setup, `setup: "<module>:<function>"`
(`hermes_cli/fork_install/plugins_manifest_cli_commands.py::cli_command_entry`); the CLI then builds that command's parser
by importing the one function (`hermes_cli/fork_install/plugins_declared_cli.py::_run_declared_setup`) and loads no
plugin. `plugins/eternia-harness/plugin.yaml` names `hermes_cli/harness_parts/entry.py::setup_harness_parser`
for `harness` (the same function `register(ctx)` registers); `postinstall` names none and keeps the
transient load. What the load used to do as a side effect of the parse — the start-time migrations, the
mission-chat door, `harness_core`, process presence, the registry-spelled filesystem reads — is one function,
`hermes_cli/harness_parts/start_time_setup.py::run_start_time_setup`, the process entry's one call: every
harness verb's entry (`hermes_cli/harness_parts/entry.py::_harness_entry`, before the handler) runs it. The plugin's
`register(ctx)` installs only the four globals (`install_harness_globals`, idempotent, every load) and runs no
start-time migration (`RT-FU-CLOSING-A-SESSION-DOES-NOT-COLD-LOAD-PLUGINS`, 2026-12-04): a plugin load happens
wherever discovery first runs, and a conversation process's first chat close ran every migration inside
`_close_session_by_id` (the fork's share of that close 0.15 s → 0.08 s, 3 cold runs each). The processes that
load the plugin with no harness verb (the gateway and the chat command line among them)
get the globals and need no migration: the serve, a harness verb, owns the stores' start-time rewrites. The migrations run once per process for one set
of stores (profile home, head home, pinned store root). `harness --help` and a mistyped verb run none of it. Counted on a sandbox `harness serve` boot: the
harness plugin's `register(ctx)` runs once (post-ready discovery) instead of twice, and the modules imported
by `ready` go 1,636 → 1,612. Measured on the Linux dev box 2026-11-12, warm bytecode, interleaved, load
32–41: `harness serve` spawn → `ready` median 2.04 s → 1.93 s (12 boots each; 1.84–2.37 → 1.74–2.82);
`harness serve --help` 1.26 s → 0.93 s, `harness bogus` 1.22 s → 0.90 s (9 runs each); `harness doctor`
5.1–6.6 s → 3.5–5.3 s (8 runs each, same store, same output). `harness_parser_ms` keeps its meaning
(harness import + tree build) and reads about 40 ms higher (60–98 → 104–158), because imports the plugin
load used to pay first are now paid inside the mark. Not built: letting the serve defer process presence
past `ready` (the plan's S3) — everything the load did that the serve does not need by `ready` is 123
modules, about 0.1–0.15 s, and the start-time setup is most of it. Pinned by
`tests/hermes_cli/test_harness_start_time_setup.py` and `tests/hermes_cli/test_plugin_declared_cli_commands.py`.

## Stages 2-3 — `booting`, then head pointer

The `booting` frame is emitted before ANY heavy boot work, carrying `boot: timeline.stamps()`
(`serve.py`). A supervising launcher can tell a live cold boot from a wedged child by
this frame alone — which is what keeps a short watchdog from killing a cold boot mid-flight and
respawning into another cold boot forever (2026-07-26 kill-loop incident).

Then one cheap marked phase:

- `head_publish_ms` — `publish_chat_head_home()`, the ONE writer of the shared chat-head pointer
  (`serve.py`). Without it a later plain CLI turn degrades to its own profile database
  and mints transcripts where the cockpit never looks.

A serve writes its own place into no other home's `config.yaml`. `agent_runtime.store_root` and
`agent_runtime.head_home` are read there when an operator wrote them; one that names a home that is
gone is skipped, said once in the log, and the start keeps to its own place.

### Running a chat-binding maintenance verb OUTSIDE the launcher's serve — set `HERMES_HEAD_HOME`

The serve child is spawned with `HERMES_HEAD_HOME` (Stage 0 above). An operator's own shell
usually is not, and that changes what the chat-binding verbs are allowed to conclude — so the
skip below is the fence working, not the runtime broken.

Anything that could call a live chat binding STALE fails closed unless **this process** named
the head home, by `HERMES_HEAD_HOME` or a relay context
(`persona_assignments._session_presence_probe`). The recorded head pointer for the shared runtime root is enough to
read or mint a transcript and deliberately not enough to clear a binding: without the rule, a
verb run under a profile home probes THAT profile's populated database and reads every operator
chat as absent — which is not hypothetical, it is the 2026-07-25 incident, where a reconcile
under the `alice` profile home cleared 10 live bindings on a false
`session_missing_from_session_db` verdict.

What an operator sees, and the way through:

- `harness persona-instance chat-bindings` prints `chat bindings: NOT ANSWERED
  (head_home_not_authoritative)` and **exits 1** — the question was not answered, which is not
  the same as "nothing is stale" (`runtime_commands.py:118-128`).
- `harness persona-instance reconcile` runs its other phases and reports
  `session_binding_skipped: "head_home_not_authoritative"` with zero repairs
  (see `_Run.report` in `persona_instance_identity.py`).
- Re-run with `HERMES_HEAD_HOME=<the head home>` set — the same value the launcher spawns the
  serve with, i.e. the **base profile home** (`<root>/profiles/base`), not the state root.

The two nearby preconditions fail closed the same way and for the same reason: a database that
does not resolve is `session_db_unavailable`, and one that enumerates zero sessions is
`session_db_empty` — because "the home moved" must never present as "every chat was deleted".

## Stage 4 — service foundations (`service_foundations_ms`)

Four things, all BEFORE `ready`, because `ready` is the frame that carries them — a client that
must ask a second question to learn what code it connected to has a window in which it does not
know (`serve.py`):

1. **Which code** — `build_stamp().frame_payload()`. A durable service that silently pins last
   week's code is the shape of the dispatch dead-flag-proxy incident. The block is
   `commit` / `dirty` / `source` / `resolved_at` plus RS-6's three plus `uv_lock_sha256` /
   `uv_lock_reason`, and it rides the register row (`serve_instances/<pid>.json`'s `build`) and
   the socket greeting unchanged, because a reader that has to ask a second question is the
   window this stage exists to close.

   **The build triple.** "The same debug build" is `(code_tree, commit, dirty, uv_lock_sha256)`
   (`EterniaLauncher/docs/embedded_hermes/planned/ONE_HERMES_INSTALL_PROFILE_NAMESPACE_2026-10-19.md`
   §0): a QA run label and a serve's ready frame compare on all four. `uv_lock_sha256` is sha256
   over the checkout's working-tree `uv.lock` bytes — the digest `pm` keys its venv sync on — and
   is measured in every arm, git or not. The bundled edition reports what the bundle stamps: the
   commit from `.hermes_build_sha`, `dirty: null`, and `uv_lock_reason: lock_missing` when the
   bundle ships no lock (`no_root` / `lock_unreadable` are the other tokens). Pinned by
   `tests/agent_runtime/test_build_stamp.py::test_the_frame_carries_the_build_triple_with_the_checkouts_uv_lock_hash`.

   **RS-6: a commit is not a build.** `code_tree` is a sha1 over the tracked files a runtime can
   actually load — `git ls-tree -r HEAD` minus `docs/`, `tests/`, `.github/` and the repo-root
   markdown (a path with no `/` in it whose name ends in `.md`; markdown deeper in the tree is
   runtime data — the skills tree reads it) — sorted by the path's UTF-8 bytes and framed
   `<path>`, NUL, `<blob>`, newline per entry. `code_tree_rule` publishes that rule as
   `{"prefixes": […], "root_suffixes": […]}` so the launcher applies the rule it was HANDED
   rather than a second copy that can drift, and `code_tree_reason` says why a null is null
   (`not_git:<source>` for a Docker image or an unresolvable checkout; a `git_*` token for a
   probe that failed). The launcher's RL-20 build-behind restart compares `code_tree`, not
   `commit`: on 2026-09-07 at 16:25:09Z a **docs-only** hermes landing moved the commit, drained
   a healthy runtime, and the replacement lost the socket lock for the rest of the session. The
   restart asks `drain_if_idle`; a refusal names its hold in `held_by`
   (`agent_runtime/serve/lifecycle/serve_idle.py::IdleDrainHold`), and a cron job running in this
   process (`cron.scheduler.get_running_job_ids()`, the set upstream's gateway drain reads) holds
   it as `cron_job`; a send-queue entry a scheduler fire or a platform message queued holds it as
   `scheduled_turn` / `messaging_turn` (`serve_idle._QUEUED_TURN_HOLDS`, one row per origin). All
   of it is `agent_runtime/build_identity/build_identity.py`, and the two implementations — this one and the
   launcher's Dart — are held to one answer by a byte-equal fixture hashed on both sides:
   `tests/fixtures/build_identity/code_tree_parity_tree.txt` and
   `EterniaLauncher/test/fixtures/build_identity/code_tree_parity_tree.txt`. The keys are pinned
   by `tests/agent_runtime/test_build_stamp.py::test_the_frame_block_is_the_keys_the_ready_frame_and_the_register_row_carry`
   and, on the row itself, by
   `tests/agent_runtime/test_serve_registry.py::test_the_row_carries_the_code_tree_and_the_rule_that_made_it`.
2. **The secret** — `ensure_token(store_root)`. The frame carries the POSTURE only; the token
   value must never appear in a frame, a log, or an event.
3. **The transport** — one serve per root owns the socket lane, decided by an OS-held exclusive
   lock rather than by who booted first. The loser keeps serving stdio and SAYS so on the ready
   frame. Bound here so the ready frame and the registry entry both carry the real port;
   accepting starts later, once the pool exists. **A dead owner yields** (R-L2): the identity
   sidecar outlives its process, so the lock proves the pid with `liveness.pid_alive` —
   the same probe behind `stale_dead_pid` one directory over — and, when it is provably gone,
   takes the lane and reports `took_over_from` / `owner_started_at`. A live owner is refused
   unchanged. Also the boot step that decides whether there is a LAN listener at all: the
   `gateway` block's `socket_unavailable` outcome exists because this lane failing is how the
   second door stays shut (§1.1 of `03-transport-and-wire.md`).
4. **Discovery** — `register_serve_instance(...)`, then `prune_stale_serve_instances(...)`, in
   that order on purpose: this serve's entry then classifies `live`, so the sweep can never remove
   it. Only `stale_dead_pid` is pruned — deleting on a failed probe is how a sweep removes a
   RUNNING service's record.

Liveness is proven at READ time, never trusted from the file: a clean exit removes its own entry,
a crash leaves it.

**The end-reason recorder is armed in the same step** (RL-16, 2026-09-05), immediately after the
row and its prune — it writes into the directory the row just created, and from `ready` onward
this runtime can be killed. Three mechanisms plus a floor: a Windows console control handler
(`SetConsoleCtrlHandler` via ctypes, all five events, installed whether or not the process has a
console); `SIGTERM`/`SIGHUP` handlers that record and then restore `SIG_DFL` and re-raise, so the
process still dies exactly as it did before; and an `atexit` hook. Retention runs here too —
`prune_serve_ended(...)` floors the directory at the newest `SERVE_ENDED_RETENTION = 20`, because
nothing ever consumes a reason. Armed ONLY when the caller passes `record_end_reason=True`
(`_cmd_serve` does; no `serve_loop` unit test does), for the same reason as
`skill_install`: arming it mutates the HOST process. The record's shape is in
`02-runtime-data-and-shapes.md`; which word each ending writes is in "How it ends" below.

**A `--service` runtime opens its own stderr log first** (RL-19, 2026-09-06), immediately BEFORE
the recorder — `open_serve_stderr_log(...)` puts `serve_instances/<pid>.stderr.log` in the same
directory, so it exists before `prune_serve_ended` runs (that prune now floors both families, and
this boot's own log is the newest of its family and therefore never a candidate). Three sinks are
wired to one file and they are not the same sink: the loop's stderr proxy MIRRORS every completed
line into it (so `_service_log`'s transport events survive having no reader on the frame lane);
`logging`'s root `StreamHandler` is repointed if — and only if — it was writing to stderr; and the
handle becomes the loop's `original_stderr`, which is what the `finally` restores when the loop
unwinds. Never closed: the writes worth having are the ones made on the way down, it is
line-buffered, and the OS closes it. `service` only — a serve started the old way is a child whose
parent is holding its stderr pipe open and reading it as frames, and moving that into a file would
take the output away from the process that asked for it. There is no fd-level `dup2`: a raw fd 2
would be inherited by every subprocess a handler spawns, which is a different question.

## Stage 5 — the hygiene sweeps

**Default scope** (`default_scope_ms`, `agent_runtime/serve_process/boot_sweeps.py` →
`agent_runtime/workspaces/manage/default_scope.py::ensure_default_scope`). The Default realm and workspace
(`realm_default` / `ws_default`) for the namespace being served. `harness init` runs once against
the base root, so a namespace created later had none until this phase; it is idempotent and
fail-open, it parks only empty active pointers (`boot=True`: an empty realm pointer takes the
default realm, an empty workspace pointer the active realm's default workspace, under a basis any
operator `use` beats; a chosen workspace never moves), and `default_scope_created: true` rides the
ready frame only on the boot that wrote it.

No boot sweep repairs a dead turn or a lost dispatch: each profile's session owner settles what its last process left when
it starts ([05](05-chat-turn-lane.md)).

## Stage 6 — `ready`

The ready frame carries `boot_id`, `build`, `auth`, `install`, `instance`, `socket`, `gateway`,
the RPC manifest, the ops manifest, and `boot_timeline` (`serve.py`). The blocks are
**always present, never conditional on success**: a missing block would read as "old runtime",
while a block whose fields say `error:…` reads as what it is.

**Present is not the same as informative**, and R-L1 is the ruling that cost a session to learn.
The `gateway` block was always there and always carried an outcome — but three different failures
all produced `disabled`, the word for "the operator never asked for a listener", and the one
reader that mattered had just asked. A block states its own outcome AND distinguishes its own
causes, or absence has merely moved inside the block.

The boot line then lands on `agent.log`:

```
harness serve boot timeline: interpreter_ms=1426 interpreter_boot_ms=114 main_import_ms=328
dispatch_ms=983 bytecode_sweep_ms=0 harness_parser_ms=514
head_publish_ms=0 store_root_ms=0 service_foundations_ms=125
orphaned_turn_sweep_ms=31 elapsed_ms=204 total_ms=1630
```

(Live serve, 2026-08-22 15:46:27.) `elapsed_ms` excludes the interpreter; `total_ms` counts
from process creation. **The 2026-08-21/22 population through this boot is 27 boots, `total_ms`
1,042 to 4,335** — typical ~1.5-3 s, with five boots over 3,000 and a tail at 4,335
(08-21 21:59:47).

## Stage 11 — agent-create phases

`agent_runtime/agent_lifecycle/agent_create_phases.py`, receipt at `:77-79` —
`agent_create_phases persona=%s instance_ms=%d phases=%s pid=%d`.

`PHASE_ORDER` (`:92-105`) is the authority and the order is a healthy mint's:
`bindable_ms`, `chat_root_ms`, `instance_write_ms`, `event_append_ms`, `spawned_by_write_ms`
(the create's wire-row projection spans went with the frame's patch rows). A key absent from the
tuple is a bug at the call site and `record` refuses it loudly rather than printing a span
nothing documents; only what was recorded is rendered, never a default.

## Shutdown

Two exits, different frames on purpose (`serve.py`).

**Ordinary.** The reader loop ends on a `shutdown` op or EOF, `pool.shutdown(wait=True)` joins,
`liveness_stop.set()` stops the pump, the socket lane closes, the registry entry is removed,
and a `{"event": "shutdown", "pid": …}` frame is emitted. Socket clients hear it BEFORE the
transport closes under them — an attached client whose socket simply died could not otherwise
tell a clean shutdown from a crash. Returns 0.

**Detached (`--service` only, L-h 2026-09-05).** Under `harness serve --ndjson --service`
those two endings stop being one. A `shutdown` op is an ORDER and takes the paragraph above,
unchanged. EOF is an OBSERVATION — *the starter detached* — so the loop logs
`stdio_owner_detached`, broadcasts it to attached socket clients, swaps the stdio frame sink
for a null sink (`_FrameWriter.detach`; a late write that loses the pipe latches the same
state from its `BrokenPipeError` rather than raising), keeps BOTH socket lanes serving, and
parks the main thread on a `service_stop` event ABOVE the finalization — so releasing it runs
the teardown above in its untouched order rather than a second copy. Three things release it:
`{"op":"drain","force":true}` over the socket (`_finish_drain` sets the event beside the
reader's existing `drain_wakeup`, at the same instant), `SIGTERM` where the platform delivers
one (which Windows does not — `os.kill(pid, SIGTERM)` is `TerminateProcess` and runs no
handler), and a stdio `shutdown` received before EOF, which never reaches the park. A
`--service` starter that LOSES the socket ownership lock exits 0 with
`{"event":"serve_owner_exists","pid":…,"port":…}` before a pool, a registry row or a `ready`
frame exists — a stdio loser still serves stdio, but a service loser would be a second
executor against one store that nothing discovers and nothing can stop.
`--service --no-socket` is refused: the socket is the only lane a drain can arrive on.

**Owned (`--parent-pid <pid>`, 2026-09-28).** A bundled runtime belongs to its Launcher
(embedded-hermes D1: a Launcher crash leaves no bundled Hermes running), and a crash runs no
stop verb. So the Launcher passes its OWN pid as `harness serve --ndjson [--service]
--parent-pid <pid>`; after the pool starts, `agent_runtime/vocabulary/parent_watch.py` watches it (Windows:
a `SYNCHRONIZE` handle opened at arm time, so a reused pid is never mistaken for the owner;
POSIX: `kill(pid, 0)` plus reparenting, polled every second). When it exits the runtime emits
`{"event":"parent_exited","pid":…,"boot_id":…,"parent_pid":…}` (stdio, if anyone is left, and
every socket client), notes the end reason `parent_exited`, and starts the same drain a stdio
`{"op":"drain"}` does — work in flight finishes under the drain deadline, then the process
exits. An owner already gone at boot drains at once. A non-positive pid is refused
(`invalid_parent_pid`, exit 2). The `ready` frame carries `parent_pid` (null when unwatched).
Without the flag nothing is watched: full Hermes is unchanged.

**Drained.** When a drain is in flight the DRAIN owns the terminal frame (`drain_complete` /
`drain_timeout`); emitting `shutdown` too would tell a consumer that a TIMED-OUT drain ended
cleanly. If the reader gets there first it waits `_DRAIN_ABANDON_GRACE_SECONDS = 5.0` for the
monitor and, failing that, emits a typed `drain_abandoned` frame and returns
`DRAIN_TIMEOUT_EXIT_CODE = 3` — the SAME code a timeout uses, so a supervisor can tell "drained"
from "gave up". A drain that exits silently is exactly the crash it exists to replace. After a
TIMEOUT the pool is joined with `wait=False` and the process leaves via `os._exit`:
`concurrent.futures` registers an atexit hook that JOINS every worker thread, so an interpreter
carrying a stuck worker hangs on the way out. Deadline `DEFAULT_DRAIN_DEADLINE_SECONDS = 30.0`.

`shutdown` is stdio-only (`OPS_STDIO_ONLY`, `serve.py`).

**Every ending names itself** (RL-16, 2026-09-05). Whichever of the paths above the runtime
takes, it writes `serve_instances/<pid>.ended.json` on the way out — see
`02-runtime-data-and-shapes.md` for the record and the closed vocabulary. Where each word is
written, and why there:

| ending | word | written by |
| --- | --- | --- |
| a drain (complete, timed out, or abandoned) | `drained` | `_finish_drain`, right after `_unregister_instance` — the tail can end in `os._exit`, which runs no `atexit` hook |
| a stdio `{"op":"shutdown"}` | `shutdown_op` | the shutdown path, latched off `stdio_shutdown` |
| stdin EOF on a NON-service serve | `stdin_eof` | the same path; unreachable under `--service`, where EOF parks |
| Ctrl-C / Ctrl-Break, or a `KeyboardInterrupt` | `ctrl_c` | the console handler, else `serve_loop`'s `except KeyboardInterrupt` |
| the console window closed | `ctrl_close` | the console handler (`CTRL_CLOSE_EVENT`) |
| logoff or machine shutdown | `logoff` | the console handler (`CTRL_LOGOFF`/`CTRL_SHUTDOWN`), and `SIGHUP` on POSIX |
| `SIGTERM` | `sigterm` | the boot handler, or the `--service` park's own handler while it holds the disposition |
| the `--parent-pid` owner exited | `parent_exited` | the parent watch, BEFORE it starts the drain (the latch is first-wins, so the drain's `drained` does not overwrite it) |
| an uncaught exception | `uncaught:<Type>` | `serve_loop`'s `except Exception`, which records, writes the TRACEBACK into the service stderr log (RL-19) and re-raises |
| anything else that unwound the interpreter | `unknown_exit` | the `atexit` hook |
| `TerminateProcess` / `taskkill /F` / a Job kill | **nothing** | nothing runs in the target; the ABSENCE is the reading, and the launcher words it `ended=absent` |

One word for all three drain outcomes on purpose: the sidecar answers *why did this runtime
end*, and the answer is "somebody drained it". HOW the drain went is already on the wire, in the
terminal frame, with the counters that make it meaningful.

The `uncaught:` row is the one where the word alone was never enough, and RL-19 measured why:
an uncaught exception out of a serve child produces **no traceback on any channel** — the harness
dispatch converts it into an error envelope that the `--ndjson` serve does not emit, so a faulting
child writes `booting`, `ready` and exits 1 having said nothing about the fault.
Restoring `sys.stderr` therefore restores a channel nobody was going to print to; the uncaught arm
writes the traceback into the service stderr log itself. A NON-service child still says nothing —
that is unchanged behaviour, not a regression, and its parent still has the exit code and the pipe.

**The messaging lane on the way down (p10-messaging M5).** The bridge
(`agent_runtime/messaging/platforms/serve_lane.py::MessagingLane`) watches the drain between ticks: the moment
`drain_state` is set it stops POLLING — an update its long poll still holds is dropped unhandled and
unacknowledged, so the next serve receives it — while the settle listener stays registered, so a turn
already queued still sends its reply. `liveness_stop` closes the bridge (listener and approval notifiers
unregistered). It starts with the Work engine, after the scheduler, and never on the boot path: its first
tick runs on its own thread one interval (5 s) after the boot. Absent from both bundle closures (`switched_off_modules`), off by default
everywhere (`messaging_enabled` false). Pinned by `tests/agent_runtime/messaging/test_serve_lane.py`.

---

## Invariants

1. **Absent means "not measured", never zero** — a fabricated zero cannot be told from a
   genuinely instant phase (`boot_timeline.py:18-21`, `boot_clock.py:33-36`).
2. **A phase is recorded as it COMPLETES**, so a boot that wedges before `ready` still carries
   what it finished; a phase recorded twice ACCUMULATES (`boot_timeline.py:140-151`).
3. **An instrument must never take the boot down.** Every emission, annotation and stamp
   resolution on the boot path is exception-guarded.
4. **`booting` precedes all heavy work**, and every block on `ready` is present unconditionally,
   saying `error:…` rather than being absent.
5. **`_boot_clock` imports stdlib only** — anything else is measured by what it delays.
6. **Turns serialize per chat ROOT, not per process** (run-serialization S5, 2026-10-16).
    `operator_turn_policy.OperatorTurn.scopes` holds `profile_runner.workdir.root_run_lock` for the whole
    run; another root runs alongside, including while one waits on an operator approval.
    That is sound because a turn writes no process state: the profile home, auth home and
    runtime root are bound in ContextVars (`persona_profile_context`,
    `agent_runtime/chat_turn/engine/run_context.py`, which also bridges them into every factory-built child
    env), and the workdir is bound in the run's terminal scope, never `os.chdir`
    (`tests/agent_runtime/test_serve_cwd_serialization_invariant.py` reds on a `chdir`).
    The one process write left is POSIX `HOME` (a profile's `home/`, where one exists), passed
    through `profile_runner.workdir._ProcessHomeGate`: runs wanting the same `HOME` — on a host,
    every run, since no profile has a `home/` and nothing is written — hold it together, and only
    a run wanting another value waits its turn (until 2026-11-12 one lock held every POSIX run
    for its whole body, so one agent's slow model call froze every other agent's next turn);
    `WORKDIR_LOCK` is now only the operator workspace writers' lock that a run passes
    through at entry.
7. **A Windows `python.exe` under a base `Python311\` in the process tree is HEALTHY** — the venv
    trampoline's target, not a re-exec; `gateway.py::_filter_venv_launcher_stubs` (`:588`) already
    collapses the duplicate PID.

## Supersedes

- [`archive/2026-08-22-pre-consolidation/MISSION_BOOT_WINDOW_PLAN_2026-08-17.md`](archive/2026-08-22-pre-consolidation/MISSION_BOOT_WINDOW_PLAN_2026-08-17.md)
  — the 47.5 s decomposition. Its naming is `BW = boot window, H = hermes, L = launcher` in
  one sequence: **BW-0, BW-H1, BW-H2, BW-H3, BW-L4, BW-L5, BW-L6, BW-L7** — eight stages, not
  `BW-1..N`/`L0..L6`. **All eight shipped**, verified against code 2026-08-22. The four
  hermes-side ones are carried above: BW-0 is Stage 1, BW-H1 is gone, BW-H2 and BW-H3 are
  the two segment fixes in Stage 1. BW-L4..L7 are launcher-side.
- [`.../harness-serve-design.md`](archive/2026-08-22-pre-consolidation/harness-serve-design.md)
  — the serve's original design record. Constants carried forward: `DEFAULT_POOL_SIZE = 4`.
- [`.../serve-runtime-truth.md`](archive/2026-08-22-pre-consolidation/serve-runtime-truth.md)
  — its live diagnostic tell is Invariant 7.
- [`.../env-determinism-audit.md`](archive/2026-08-22-pre-consolidation/env-determinism-audit.md)
  — §4's serve-cwd concurrency invariant carried forward as Invariant 6.

There is no `## Unverified carry-forward` section: every claim above cites a `path:line`, a named
function, or a quoted live receipt. Archived claims that could not be re-verified in today's code
were dropped rather than carried.

## Console suggestion lifecycle

`ConsoleSuggestions` is lazy and serve-owned. One metadata-only settings read on the
existing liveness cadence notices external config edits. Foreground turn start invalidates entries; post-settlement/root-release schedules work.

One scheduler holds at most 32 pending subjects and two actual synchronous facade calls,
one per exact root. Disable/navigation discards publication but never frees a provider slot
before its call returns. A slow host route retains host timeout/retry/fallback policy;
there is no feature-specific 15-second cutoff. Notification delivery is bounded/coalesced
off the foreground turn. No per-hidden-chat timer or draft-change generation exists.

The derived store is `<head>/state/console_suggestions.sqlite3`, separate from chat and
persona state. A transaction claims subject + source turn/revision + settings revision
before dispatch. At most 256 text payloads live for 24 hours; 4,096 content-free attempt
receipts last seven days. A full receipt store refuses new work rather than evicting dedup
evidence. Uncertain crashed dispatches are not retried. Native chat deletion removes its
derived rows within the existing ownership/lease admission, before canonical deletion.
