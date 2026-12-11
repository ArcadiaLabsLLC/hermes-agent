# Planned — where Hermes is knotted, and how layered packages would untie it (2026-12-03)

**Status:** AUDIT + DESIGN 2026-12-03 (lane w1127m-hmknots, wave w1127m). Analysis only: nothing here
is built. Its rows are the task `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` in
`Harness_Brain/20 — Active Initiatives/runtime-queue.md` (§7 lists them in order).

**The owner's question.** Eternia turned out to be knotted: frozen folders whose features import each
other in cycles, god files, logic in widgets and providers, one big snapshot frame instead of separate
calls, capabilities scattered across sub-apps. Eternia is untying it by moving each capability into
its own package behind one interface, built once by a start-up root, with layered packages whose edges
point down only (`EterniaLauncher/docs/MASTER_PROMPT.md`,
`EterniaLauncher/docs/development/CAPABILITY_EXTRACTION_AND_PAGE_PULL_RUNBOOK.md`,
`EterniaLauncher/docs/architecture/planned/FEATURE_DEPENDENCY_MAP_2026-11-30.md`). Does Hermes have
the same knots, and how could packages solve them here?

**How it was read.** At `origin/main` `8d8a50aac2`, merge base with upstream `3b42157858` (v0.23.1,
2026-11-09), `upstream/main` `403e210263` (2026-12-03). A throwaway AST walk (not committed) over
every tracked production `.py` file outside `tests/`, `scripts/`, `evals/`, `website/` and the skill
trees: 4,097 modules, 53,253 import edges, each marked module-level or function-body and
`TYPE_CHECKING` or not; Tarjan strongly connected components (SCCs) over the module graph, over a
top-level-area graph, and over `agent_runtime/`'s own sub-packages. Ownership is a file's presence in
the merge base's upstream tree (`git ls-tree -r 3b42157858`), the Fork Boundary Map's rule. Labels:
**read** = counted or read in code; **guessed** = inferred, not checked.

## 1. The answer in one page

1. **Yes, Hermes is knotted, but in a different place than Eternia.** At import time it is almost
   clean: only 10 small module cycles (the largest is 5 modules, all inside one upstream facade family
   such as `cron.scheduler*` or `hermes_cli.kanban_db*`) (**read**). The knot is hidden in
   function-body imports: count those and **2,342 modules sit in one cycle**, spanning `hermes_cli`
   (685), `agent_runtime` (419), `gateway` (330), `agent` (328), `tools` (286), `tui_gateway` (85),
   the `hermes_state*` files (57) and `cron` (48) (**read**). Upstream's own rule,
   "siblings late-import the facade" (`AGENTS.md` § Facade + siblings layout), is what keeps the
   import-time graph clean, and it is also what lets every area reach every other one.
2. **Inside the fork's runtime the same holds.** `agent_runtime/` has 1,104 modules (278,532 lines),
   **442 of them flat at its root** (117,442 lines) beside 60 sub-packages and a few package-less folders (**read**). Grouped by
   sub-package or flat module, its import-time graph has 4 small cycles (largest 8); with function-body
   imports, **265 of its 519 groups are one cycle, including 49 sub-packages**: `store`, `config`,
   `serve_rpc`, `serve_socket`, `snapshot`, `stream`, `running_work`, `persona_assignments`,
   `mission_chat_turns`, `work_store`, `board_store`, `office_store` and more (**read**).
3. **No fork god files of Eternia's size.** The fork's god-file programme already capped fork modules:
   the largest fork-only file is `hermes_cli/harness_parts/serve/session.py` at 1,282 lines (code-line
   ceiling 800), then `serve/handle_message.py` (1,226) and `agent_runtime/mission_chat_outcome.py`
   (1,130) (**read**). The 90 files over 1,500 lines are all upstream's, led by
   `agent/auxiliary_client.py` (8,296), the Discord, Slack and Telegram adapters (6,700-7,300) and
   `agent/context_compressor.py` (5,725) (**read**); the fork does not touch them.
4. **The "one big frame" exists and is still the main read.** `agent_runtime/snapshot/` builds it
   (`build.build_snapshot` → `sections.SnapshotFrameBuild`, eleven phases); `agent_runtime/stream/`
   ships it as the hydrate frame and patches it. It bundles the agent roster with each agent's model,
   skills and toolsets, persona templates, workspaces, realms, boards, offices, running work, the Lens
   fold, chat lists, operator channels, the runtime default and the runtime config (§3). Several of
   those already have their own RPC; **six reads are still snapshot-only** (§4; the runtime default left the list when `runtime.default_model.get` landed during this audit).
5. **The flat sprawl the brief names is upstream's, and upstream is already packaging it.** The 68
   `hermes_state*.py` files at the root were upstream's at the merge base (66 of them; 2 are the
   fork's). Since then upstream moved session storage into a `persistence/` package (170 files:
   `core`, `conversation`, `authority`, `gateway`, `workers`, `housekeeping` contracts and a `sqlite`
   backend) behind one door, `persistence_assembly.py`, and turned `hermes_state.py` into a
   compatibility module removed in v0.27.0; `model_tools.py` and `toolsets.py` became forwarding
   shims to `tools/schemas.py`, `tools/calls.py` and `tools/toolsets.py` (**read**, upstream/main and
   tags v0.23.3-v0.23.6). That is Eternia's pattern exactly: contracts in a package, one backend, one
   assembly point. The fork has not merged it yet: `main` is on v0.23.1, four stable tags behind.
6. **The fork's real knots, in order of harm:** (a) six snapshot-only reads, so every Eternia view
   that needs one fact still waits on a whole-frame build (9-13 s cold after an update, per
   `RT-FU-ETERNIA-SHOWS-THE-SAVED-AGENT-LIST-AT-LAUNCH-EVEN-AFTER-AN-UPDATE`); (b) per-RPC reads that do
   exist are built inside the snapshot package (`serve_rpc/console_operations.py` imports
   `snapshot.details` for `runtime.persona.instance.detail`, `runtime.prompt_observability.agent` and
   `runtime.skills.catalog`), so "its own call" still lives in the read model; (c) upward reaches:
   domain code importing the transport (`chat_turn`, `messaging`, `work`, `batch`,
   `persona_open_chat` → `serve_rpc`), stores importing the read model (`board_store`,
   `state_patches`, `core_cache` → `snapshot`), and the runtime importing CLI verbs (19 sites into
   `hermes_cli.harness_parts`, e.g. `serve_rpc.characters` → `harness_parts.characters.operation`);
   (d) 76 upstream modules reach 61 different fork modules (§2.4), so the seam surface has no one
   door; (e) 442 flat runtime modules with no domain home.
7. **How bad compared with Eternia:** milder in shape, similar in the one place Eternia feels it.
   Hermes has no frozen folder of mutual imports at load time, no logic-in-widgets problem, already a
   layer gate inside the fork (W0-G6) and a file ceiling that holds. Its knot is the read model and
   function-body cycles. The snapshot is the twin of Eternia's `MissionControlSnapshot`, and untying it
   per read is the step both sides need next.

## 2. Shape and knots

### 2.1 Top-level modules (production `.py`, tests excluded)

| module | files | lines | fork-only files (lines) | owner |
|---|---:|---:|---|---|
| `hermes_cli/` | 1,010 | 362,613 | 171 (47,941): `harness.py`, `harness_parts/` (122 files, 36,924 lines), the fork modules the Fork Boundary Map lists | upstream package; fork modules inside it |
| `agent_runtime/` | 1,104 | 278,532 | all | **fork** |
| `agent/` | 469 | 164,402 | 52 (12,835): `charsheet/`, `pet/` | upstream |
| `tools/` | 413 | 140,818 | 183 (56,467): `agent_chat*`, `board_tool`, toolset manifest/scan | upstream package; fork modules inside it |
| `gateway/` | 375 | 134,956 | 5 (335) | upstream |
| `plugins/` | 328 | 91,916 | 70 (18,893): `eternia-harness`, `eternia-lens`, `model-providers/` | upstream package; fork plugins inside it |
| `tui_gateway/` | 127 | 50,935 | 0 | upstream (21 files carry fork seam lines, §2.4) |
| `hermes_state*.py` (root) | 68 | 28,763 | 2 (`hermes_state_ro_snapshot`, `hermes_state_history_controls`) | upstream; moved to `persistence/` upstream |
| `cron/` | 54 | 20,438 | 0 | upstream |
| `pm/` | 66 | 16,135 | 9 (617) | upstream |
| `acp_adapter/` | 22 | 6,726 | 0 | upstream |
| `hermes_platform/` | 15 | 2,054 | 0 | upstream |
| `providers/` | 2 | 1,719 | 0 | upstream |
| root files | `cli.py` 1,792, `run_agent.py` 1,572, `hermes_constants.py` 1,492, `model_tools.py` 1,030, `toolsets.py` 507, `utils.py` 869 | | `utils.py` differs from upstream's new `utils/` package | upstream |
| `crates/project_files_match/` | Rust, 472 lines, C ABI for `agent_runtime/project_files/native_match.py` | | all | **fork** |

`agent_runtime/`'s largest sub-packages: `serve_rpc/` (60 files, 13,518 lines, 271 registered
methods), `realm_sync/` (11,379), `lens/` (10,371), `work_store/` (7,561), `persona_assignments/`
(5,580), `core_cache/` (5,286), `running_work/` (5,115), `prompt_observability/` (4,950),
`persona_chat_history/` (4,735), `profile_runner/`, `discussions/`, `serve_socket/`, `snapshot/`
(3,907) (**read**).

### 2.2 Cycles

| graph | import-time only | with function-body imports |
|---|---|---|
| top-level areas | one SCC of 10 areas: root files, `agent`, `agent_runtime`, `cron`, `gateway`, `hermes_cli`, `hermes_state*`, `plugins`, `tools`, `tui_gateway` | one SCC of 14 areas (adds `acp_adapter`, `hermes_constants*`, `pm`, `providers`) |
| modules | 10 SCCs, largest 5 (`cron.scheduler*`, `hermes_cli.kanban_db*`, `tui_gateway.contracts.canonical*`, `hermes_cli.setup*`; two cross the fork line: `agent_runtime.checkpoint_reviewed_restore` ↔ `tools.checkpoint_manager`, `agent_runtime.gateway.rendered_contracts` ↔ `tui_gateway.contracts`) | 33 SCCs; the largest holds **2,342 modules** |
| `agent_runtime/` groups | 4 SCCs, largest 8 | 5 SCCs; the largest holds **265 of 519 groups** (49 sub-packages, 216 flat modules) |

All **read**. The two import-time cycles across the fork line are fork code inside an upstream
module's import chain and are the only ones an upstream merge can turn into an import error.

### 2.3 Cross-layer reaches (function-body imports included, `TYPE_CHECKING` excluded)

- **Low state reaching up (upstream's):** `hermes_state*` imports `agent.message_metadata` (34 sites),
  `agent.context_compressor` (27), `agent.conversation_compression_archive` (13) and gateway
  modules (`gateway.runtime_ownership`, `gateway.session`, `gateway.owner_identity`) (**read**).
  Upstream's `persistence/` move is what cuts these; the fork should not.
- **Fork stores reaching the read model:** `board_store.rows` and `board_store.patches` →
  `snapshot.boards`; `state_patches` and `core_cache` → `snapshot` (**read**). A board's summary row
  is defined in the read model and the store borrows it back.
- **Fork domains reaching the transport:** `serve_rpc` is imported from 14 domains outside it, led by
  `persona_open_chat` (7), `hermes_cli.harness_parts.serve.handle_message` (6, expected: it is the
  serve), `messaging` (5), `chat_turn` (4), `batch` (3), `work` (3) (**read**). `serve_socket` is
  imported by `pair_call` (15) and `reverse_lane` (13) (**read**; those two are transports
  themselves, so guessed benign).
- **The runtime reaching CLI verbs:** 19 sites from `agent_runtime` into `hermes_cli.harness_parts`,
  e.g. `serve_rpc.characters` → `harness_parts.characters.operation`,
  `operator_session_models` → `harness_parts.persona.chat_request` (**read**). The canon says "every
  write verb is an RPC method; argv is a fallback marked for delete" (`CLAUDE.md`), so the RPC should
  own the operation and the CLI call it, not the reverse.
- **The runtime reaching upstream's transports:** `agent_runtime` → `tui_gateway.contracts` (22),
  `tui_gateway.server` (12), `gateway.status` (9), `gateway.platforms` (8), the hosted-room modules
  (**read**). Expected for a runtime that drives the gateway engine (one turn engine,
  `operator-chat-on-the-gateway-engine-2026-11-21.md`); it pins the fork above upstream's gateway.

### 2.4 The seam surface: upstream code reaching the fork

**76 upstream modules import 61 different `agent_runtime` modules** (**read**): `agent/` 24 files
(60 sites), `tui_gateway/` 21 files (52), `tools/` 11 files (34), `gateway/` 2 (4),
`model_tools.py` 1. The most-reached targets: `host_store.secret_files` (26),
`gateway.session_execution` (15), `conversations.worker_app_functions` (12), `module_presence` (11),
`terminal_policy` (9), `conversation_observability` (7), `skill_resolution` (6). Each is a carried
seam on `upstream-footprint-ledger.md` (`[up-fp]` 234 files on 2026-11-27); the good shape ("one import
and one call at a stable point", Fork Boundary Map) holds per site, but there is no one door: a
reader cannot tell from `agent_runtime/` which modules upstream code depends on.

### 2.5 Module-level state

Module-level mutable containers or primitives (`dict`/`list`/`set` literals, `Lock`, `ContextVar`,
`defaultdict`, …) and `global` statements, per area (**read**, a census that over-counts constant
tables): `hermes_cli` 301 / 158, `tools` 288 / 85, `agent_runtime` 239 / 80, `agent` 208 / 74,
`tui_gateway` 93 / 42, `gateway` 95 / 24. The fork's heaviest: `persona_chat_actor_prewarm`,
`operator_gateway_turn`, `turn_activity`, `core_cache.lane`, `snapshot_build_ledger`,
`chat_live_log.files`, `plugin_uses`. The serve-RPC registry (`serve_rpc/registry.py::_METHODS`,
filled by decorators at import) is the main global the transport hangs on. "One process serves many
profiles" (`AGENTS.md`) means every such global is a profile-leak risk; that is upstream's HX002 rule
and not new here. Hermes has no start-up root in Eternia's sense: the serve's boot phases
(`hermes_cli/harness_parts/serve/boot_phases.py`) start things, and modules build their own state on
first use (guessed from the census, not traced).

## 3. The one big frame

**Built by** `agent_runtime/snapshot/build.py::build_snapshot` (consult the fingerprint cache,
coalesce concurrent callers, lead one build, persist) → `snapshot/sections.py::SnapshotFrameBuild`,
phases in `SECTIONS` order: `read_events`, `resolve_scope`, `agents_readiness`, `persona_roster`,
`boards_offices`, `running_work`, `lens`, `frame`, `persona_rows`, `persona_chat`, `parity`.
**Shipped by** `agent_runtime/stream/` as the hydrate frame (`frames.py::hydrate_frame`), then delta,
patch-batch, running-work and per-turn frames; `core_cache/` keeps the cached copy (**read**).

**What it bundles** (top-level keys, **read**): contract stamps (`schema_version`,
`decision_contract_*`, `event_contract_version`, `generated_at`, `summary`); `runtime_default`
(model, provider, api_mode and their sources); `runtime_config`; `migration`; `repo_scopes`;
`workspaces` + `active_workspace_id`; `realms` + `active_realm_id` + `default_realm_id`; `boards` +
`boards_unreadable`; `offices` + `offices_unreadable`; `running_work`; `lens`; `agents` (persona
templates: skills, toolsets, effective toolsets, readiness, missing skills and MCP servers, tool
count); `available_personas`; `runtime_paths_diagnostic`; then `persona_instance_runtime`,
`identity_map`, `persona_instances` (each agent: model, provider, effective model and provider,
override flag, reasoning effort and capabilities, skills, skill overrides, skill manifest hash,
toolsets, toolset declaration, state, workspace, realm, chat session, current chat goal, heartbeat,
character assignment), `persona_chat_history`, `persona_chat_trace`, `operator_channels`, `parity`.

Eternia reads it whole: `persona_instances` is named in 12 Eternia files, `workspaces` in 18,
`running_work` in 7, `lens` in 10 (**read**, a key grep over `lib/` and `packages/` at Eternia
`origin/main`).

## 4. The RPC surface Eternia uses, and the snapshot-only reads

The serve registers **271 methods** (**read**: `@method("…")` and `METHOD_NAME = "…"` sites; the
recorded manifest is `python -m tests.agent_runtime._serve_rpc_manifest`). By family: `operator` 34,
`lens` 32, `workspace` 26, `gateway` 26, `persona` 23, `characters` 16, `provider` 15, `speech` 9,
`agent` 9, `office` 7, `character` 7, `chat` 6, `work` 5, `skills` 5, `realm` 5, the rest ≤ 4.

| fact Eternia needs | own RPC today | snapshot-only? |
|---|---|---|
| runtime default model | `runtime.default_model.set` (write); `runtime.default_model.get` (lane w1127m-hmdefault, `c680af6cd0`, landed while this audit ran) | no longer |
| **the agent roster** with each agent's model, skills, skill hash, toolsets, reasoning, state, goal | one agent by id: `runtime.persona.instance.detail`; an instance catalog: `runtime.agent.directory` (its fields against `persona_instances` not compared, guessed narrower) | **yes, as a list** |
| **persona templates** (`agents`, `available_personas`) with readiness and missing skills/MCP | `runtime.agent.templates` (the create roster; fields guessed narrower) | **yes** |
| **workspaces** and the active one; **realms**, the active and the default one | writes only (`runtime.workspace.*`, `runtime.realm.*`) | **yes** |
| **boards** (definitions and card rows) | none found | **yes** |
| **an agent's chat list** (`persona_chat_history`, with waiting-for-your-answer tokens) | one chat's history: `runtime.persona.chat.history` | **yes, as a list** (guessed: no list verb found) |
| **operator channels**, **identity map** | none found | **yes** |
| runtime config summary, repo scopes, paths diagnostic, parity | none | yes (diagnostic; Eternia reads `parity` in 4 files, `runtime_config` in 2) |
| running work | `runtime.work.running.list`, `…peek`, the `running_work` frame | no (Eternia still reads the section) |
| Lens | `runtime.lens.fold` and 31 more | no (the frame carries a copy) |
| skills catalog by hash | `runtime.skills.catalog` | no |
| toolset opt-ins | `runtime.persona.toolset.list` | no |
| models and model facts for a chat | `runtime.operator.conversation.models`, `…model.facts` | no |
| prompt observability | `runtime.prompt_observability.agent` (left the frame 2026-11-22) | no |
| offices | `runtime.office.get` | no |

Eternia's Agent Console plan (`EterniaLauncher/docs/architecture/planned/AGENT_CONSOLE_ONE_MODULE_2026-11-30.md`
§2.6) wants "each read is one call, made when something first watches it", and lists the runtime
default, persona and instance facts, the skills catalog, toolsets and running work as "snapshot until
split". The bold rows above are what Hermes must add for that.

**The rule each new read follows** (the knot in §1.6 b): the read is a domain function in the
domain's package (`persona_assignments`, `store`, `board_store`, …); the RPC handler and the snapshot
section both call it. The RPC handler never imports `agent_runtime.snapshot`, and the existing three
reads that do (`instance.detail`, `prompt_observability.agent`, `skills.catalog`) move their builders
down when their domain is next touched.

## 5. What "packages" can mean here

| option | what it is | cost under the fork constraint | verdict |
|---|---|---|---|
| A. **Sub-packages with a public `__init__`** | each domain of `agent_runtime/` a sub-package whose `__init__` names its public functions and types; other packages import only that | fork-only files; MOVE commits; zero upstream files | **yes** |
| B. **A layer gate that counts function-body imports** | a domain-layer arm on the fork's existing W0-G6 gate (`tests/tooling/test_fork_import_layers.py`, `scripts/god_file_probe.py`), shrink-only baseline | fork-only; no new dependency | **yes, first** |
| C. `import-linter` contracts | the same idea as a third-party tool | a new dev dependency in `pyproject.toml` / `uv.lock`, both upstream files the fork already fights on every merge; and import-linter's default graph does not separate function-body imports, which is exactly where the knot is (guessed from its docs, not run) | no |
| D. A `uv` workspace of separate distributions | `agent_runtime` and friends as their own installable projects | `pyproject.toml` is upstream's; `pm/` owns environments, bundles and phone wheels; every install path changes | not now; revisit at the plan's Stage 7 detach |

So "packages" in Hermes means **A + B**: Python sub-packages with explicit public APIs, held by a gate
on the fork's own import walk, the same way Eternia's package graph gate holds `packages/`.

### 5.1 The layer table (fork-owned code; upstream as the floor and the ceiling)

Since 2026-12-11 each fork module's layer is its feature's in `reference/fork-features.yaml`, and W0-G6's
domain arm reads it there (row `RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM`);
this table is the plan the feature layers came from.

| layer | holds | may import | today's knots this boundary cuts |
|---|---|---|---|
| U0 upstream core (not ours) | `persistence/` + `persistence_assembly` (after the release merge), `agent/`, `tools/`, `hermes_cli.config`, `hermes_constants`, `hermes_platform` | upstream only, plus the fork's seam doors (L-seam) | — |
| L-seam **seam doors** | one package, `agent_runtime/seams/`, the only fork modules upstream files import | L0-L2 | 76 upstream modules → 61 fork modules becomes 76 → one package (§2.4) |
| L0 **vocabulary** | `paths`, `serde`, `events`, ids, reason enums, the contract versions | U0 | — |
| L1 **state** | `store`, `config`, `work_store`, `board_store`, `office_store`, `dispatch_store`, `persona_assignments`, the event log | L0, U0 | stores → `snapshot` (board summary rows move down into `board_store`) |
| L2 **domains** | chat turn (`mission_chat_turns`, `chat_turn*`, `profile_runner`), running work, personas and agents, skills, realms and sync, Lens, discussions, messaging, office and board logic | L0-L1, U0, and a same-layer edge only with a written ordering | domains → `serve_rpc` (they publish events or return results instead); domains → CLI verbs (the operation moves here) |
| L3 **read models** | `snapshot`, `core_cache`, `state_patches`, `stream` | L0-L2 | per-RPC reads stop living in `snapshot` (§4 rule) |
| L4 **transport** | `serve_rpc`, `serve_socket`, `serve_registry`, `gateway_peers`, `pair_call`, `reverse_lane` | L0-L3 | nothing below imports `serve_rpc` |
| L5 **entry and wiring** | `hermes_cli/harness_parts/serve/` (the serve process: its boot phases are the closest thing to a start-up root), the harness CLI verbs, `plugins/eternia-harness` | everything | `agent_runtime` → `hermes_cli.harness_parts` (19 sites) |

Upstream's `gateway/`, `tui_gateway/` and `cli.py` sit beside L4/L5: the fork drives them and they
reach back only through L-seam.

### 5.2 The fork constraint, part by part

- **Packageable with no upstream file touched:** the layer gate (B); every move inside
  `agent_runtime/` and `hermes_cli/harness_parts/` (A); the per-RPC reads (§4); moving read builders
  out of `snapshot`; moving CLI-verb operations into domains. All of `agent_runtime/` is fork-only, so
  none of it can conflict on a merge.
- **Touches fork lines inside upstream files, not upstream's lines:** the seam doors. Repointing a
  carried `from agent_runtime.x import y` in an upstream file to `agent_runtime.seams` edits a
  fork-added hunk; `[up-fp] files=` stays the same and `deleted_lines` does not rise (guessed: the
  ratchet counts upstream lines the fork deletes, and these lines are the fork's). It still moves
  234 ledger rows' text, so it is its own planned slice, one upstream area at a time.
- **Not ours to package:** upstream's flat sprawl (`hermes_state*`, `model_tools`, `toolsets`, the
  god files in `agent/`, `gateway/`, the platform adapters). Upstream is doing it (`persistence/`,
  `tools/schemas`, `tools/calls`, `terminal_backends/`, `approval/`, `speech/`, `session_rules/`,
  `browser/`, `utils/`) with compatibility shims until v0.27.0. The fork's job is to **take it at a
  release merge and point fork code at the new doors**: today 128 fork modules import 292 upstream
  module paths that upstream has since moved or removed (**read**; 101 of those sites are `utils`,
  which still resolves as upstream's new `utils/` package, guessed; the rest are `hermes_state*`,
  `model_tools`, `toolsets` and `tools.*` siblings such as `tools.checkpoint_pruning`,
  `tools.delegate_tool_registry`, `tools.mcp_tool_schema`). Restructuring any of these files in the
  fork would be merge pain on every sync; waiting costs one heavy release merge.
- **Fork route first** (`hermes-fork-route-first` rule): every slice in §7 is fork-owned except the
  seam doors (fork lines in upstream files) and the release merge (upstream's own code arriving).

## 6. What it would buy, mapped to Eternia's next needs

| Eternia need (console plan §2.6, agent-views task) | Hermes slice |
|---|---|
| the agent roster, model, skills, toolsets, persona and instance facts in one call each | roster list read (§7 row 1) |
| workspaces and realms for the AI page and Mission Control without the frame | workspace and realm list read (row 2) |
| the runtime default model | done: `runtime.default_model.get` (lane w1127m-hmdefault) |
| running work as its own call | already exists (`runtime.work.running.list`); Eternia-side switch |
| a fix in one read reaching every screen | reads as domain functions, not snapshot sections (§4 rule, row 1-2) |
| the frame shrinking rather than growing | the layer gate stops new reads landing in `snapshot` (row 3) |

## 7. Order: the first slices, smallest and most valuable first

1. **`RT-PKG-ETERNIA-LISTS-THE-AGENTS-WITH-ONE-CALL`** — a read RPC listing every agent instance with
   the same row the frame carries, built by a function in `persona_assignments` that the snapshot's
   `persona_rows` phase also calls. Fork-only. First read: compare `runtime.agent.directory`'s rows
   with `persona_instances`; widen it if it is the same roster, else add the list verb.
2. **`RT-PKG-ETERNIA-LISTS-WORKSPACES-AND-REALMS-WITH-ONE-CALL`** — one read for workspaces with the
   active id, one for realms with the active and default ids, built in `store` and called by the
   frame. Fork-only.
3. **`RT-PKG-THE-RUNTIMES-PACKAGES-ONLY-IMPORT-DOWNWARD-COUNTING-LATE-IMPORTS`** — a domain-layer arm
   on W0-G6 that walks function-body imports too, with the §5.1 table and a shrink-only baseline of
   today's upward sites (stores → `snapshot`, domains → `serve_rpc`, runtime → `harness_parts`,
   `serve_rpc` → `snapshot`). Fork-only. Lands with its killing mutation.
4. **`RT-PKG-UPSTREAM-CODE-REACHES-THE-RUNTIME-THROUGH-ONE-SEAM-PACKAGE`** — plan, then one upstream
   area per slice (`tui_gateway` first: 21 files, 0 of its own fork files). Touches fork lines in
   upstream files; needs a plan for the ledger rows.
5. **`FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE`** — at the
   next release merge (v0.23.3 or later), repoint the fork's reads of `hermes_state*`, `model_tools`,
   `toolsets` and moved `tools.*` siblings at upstream's doors before v0.27.0 removes the shims. Waits
   on the owner's word for the release merge.
6. **`RT-PKG-THE-RUNTIMES-FLAT-MODULES-MOVE-INTO-THEIR-DOMAIN-PACKAGES`** — the 442 flat modules into
   their domains, MOVE-only commits, one domain per slice, starting with the domains rows 1-2 touch.
   Needs a plan (the domain list and each module's home, read off the import graph).

Later, filed when these land: chat lists, boards, operator channels and persona templates as their
own reads; the three existing reads' builders out of `snapshot`; the CLI-verb operations into their
domains.

## 8. Owner questions

1. **Gate tool:** extend the fork's own W0-G6 walk, or adopt `import-linter`? Recommend W0-G6: it is
   fork-owned, already runtime-positive, and import-linter means a `pyproject.toml` / `uv.lock` hunk
   in upstream files.
2. **Separate distributions (`uv` workspace)?** Recommend not now: sub-packages plus the gate buy the
   layering; distributions change every install path `pm/` owns. Revisit at the seams plan's Stage 7
   detach.
3. **The release merge:** `main` is on v0.23.1 and upstream's storage and tool packaging landed in
   v0.23.3. Recommend running the v0.23.6 release merge before any fork packaging of state, and taking
   upstream's `persistence_assembly` as the fork's state door rather than building one.
4. **Seam doors:** move the 76 upstream modules' fork imports behind one `agent_runtime/seams/`
   package? Recommend yes, planned first and done one upstream area at a time, because it edits only
   fork lines but rewrites many ledger rows.

**Owner ruling (2026-12-03):** the §7 order stands and all four questions go as recommended. The release merge should also shrink the fork's footprint (a planning lane reads what upstream added or fixed that the fork carries).
