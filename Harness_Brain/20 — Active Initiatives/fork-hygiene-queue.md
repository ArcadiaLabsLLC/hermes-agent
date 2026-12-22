---
type: queue
program: fork-hygiene
status: open
tags: [queue, program/fork-hygiene]
---

# Fork hygiene — open queue

## Filed on arrival — 2026-12-20 (lane w1220r-hmfootprint: the fork's footprint in upstream files)

- **`FH-FOOTPRINT-SKILLS-TOOL-BACK-TO-UPSTREAM-BYTES` — The skills tools file goes back to upstream's bytes once upstream offers a skill-lookup hook** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1220r-hmfootprint) · read 2026-12-20: `tools/skills_tool.py` +56/-66 routes candidate lookup, pointed skills, nested categories and the runtime-surface visibility filter through `agent_runtime.skills`; upstream has no resolver or visibility hook (`on_skill_lifecycle` only observes; `register_skill` adds plugin skills; `ToolRegistry.register(override=True)` would replace whole tools, a copy of upstream's skill_view) (read) · architecture: needs an upstream skill-lookup and visibility hook; no upstream PR while the owner's no-PR ruling holds; the fork side stays in `agent_runtime/skills/` · done when: the file reads upstream's bytes and the fixture is lowered · waits: owner-ruling · DEFERRED 2026-12-20: waits on an upstream hook that does not exist; an upstream PR for one needs the owner's go (no upstream PRs for now)
- **`FH-FOOTPRINT-GATEWAY-AND-SIGN-IN-HUNKS-WAIT-FOR-THE-RUNTIME-PACKAGES` — The gateway turn, approval and sign-in files leave upstream once the runtime's packages have their homes** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1220r-hmfootprint) · read 2026-12-20: the woven hunks in `tui_gateway/{rpc_dispatch,prompt_turn,methods_session,server,methods_config_set,host_supervisor}.py`, `approval/detection/{patterns,self_repo_guard}.py`, `hermes_cli/web_server_oauth.py` and `hermes_cli/web_routers/oauth.py` (about 130 deleted upstream lines) call `agent_runtime/{chats,chat_turn,chat_tools,providers}`, which lane w1220q-hmtargetmap is placing; the two OAuth files' names are read at call time (`LateState("_OAUTH_PROVIDER_CATALOG", ...)`, `_oauth_provider_disconnect_command`), so a fork install step behind the providers door could set them and both files return to upstream bytes (read) · architecture: per the target map's homes for chats, chat turns, chat tools and providers — each file's fork behaviour moves behind its feature's door and, where upstream reads the name at call time, is installed from the fork side · done when: each listed file reads upstream's bytes or its remaining hunk names the hook it waits on, fixture lowered · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · DEFERRED 2026-12-20: waits on `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (the target map's homes for chats, chat_turn, chat_tools, providers)
- **`FH-FOOTPRINT-WOVEN-START-UP-TOOL-AND-CONFIG-HUNKS-WAIT-FOR-UPSTREAM-HOOKS` — The start-up, command-line, tool registry and config files go back to upstream's bytes once upstream offers the hooks they need** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1220r-hmfootprint) · read 2026-12-20: `hermes_bootstrap.py` -27 (the relaunch adds an interpreter-ABI re-entry and a phone-safe import; it runs before plugins and config, so no hook reaches it; PR #129413), `hermes_cli/main.py` -29 (plugin CLI commands with a `parent=`, which `register_cli_command` lacks; boot clock; namespace dispatch), `tools/registry.py` -23 (long tool calls and the check_fn cache wrap `dispatch`; the tool hooks only observe), `hermes_cli/config.py` -13 (read-only invocations and the secret-file view; no store hook), `agent/pet/generate/atlas.py` -14 (PR #128650) — each is already a bucket c ledger row naming its hook (read) · architecture: no fork seam reaches these today; each returns when its upstream hook ships; no upstream PR while the owner's no-PR ruling holds · done when: each file reads upstream's bytes or keeps only a hunk its ledger row names, fixture lowered · waits: owner-ruling · DEFERRED 2026-12-20: waits on upstream hooks that do not exist; an upstream PR for any needs the owner's go
- **`FH-FOOTPRINT-THE-GATEWAY-METHOD-AND-SESSION-RECOVERY-EDITS-WAIT-FOR-A-PLUGIN-GATEWAY-SEAM` — The gateway contract, prompt busy flag and session recovery edits leave upstream's files once upstream lets a plugin register gateway methods and session hooks** · read in the ledger: tui_gateway/contracts/prompt_voice.py +3 (reject_if_busy on prompt.submit), tui_gateway/contracts/sessions.py +4 (native recovery fields), tui_gateway/session_auto_continue.py +1/-1, tui_gateway/session_reaper.py +10/-2 (retirement ordering), tui_gateway/session_transports.py +5/-2 (scoped transport release for the shared operator peer), and the generated apps/shared/src/gateway-contract.openrpc.json +811 and gateway-contract.generated.ts +119 (regenerated from the contracts, cheap to carry) · group: upstream-footprint-ledger · from: `RT-END-EVERY-FORK-EDIT-CARRIED-IN-AN-UPSTREAM-FILE-HAS-A-ROW-OR-A-REASON` (coordinator check 2026-12-20: these ledger carry entries had no row) · architecture: fork route first; the fork edit leaves the upstream file only through an upstream hook or public API, never by patching; no upstream edit or PR draft while the owner's 2026-12-20 ruling holds · done when: each file listed is back to upstream's bytes and the ledger falls, or its ledger reason says why it stays · size: M · filed 2026-12-20 by coordinator · waits: owner-ruling · DEFERRED 2026-12-20: every file here needs an upstream hook or merged upstream PR, and upstream edits are off for now (owner 2026-12-20)
- **`FH-FOOTPRINT-THE-CONFIG-READ-AND-REASONING-EFFORT-EDITS-WAIT-FOR-UPSTREAM-HOOKS` — The image, vision, reasoning-effort and model-router edits leave upstream's files once upstream offers a read-only config hook and a reasoning-capabilities hook** · read in the ledger: tools/image_generation_tool.py +2/-2 and tools/vision_tools.py +4/-4 (load_config_readonly read projection, rides the config hook in `FH-FOOTPRINT-WOVEN-START-UP-TOOL-AND-CONFIG-HUNKS-WAIT-FOR-UPSTREAM-HOOKS`), agent/reasoning_effort.py +2/-1 (codex effort asks the provider profile first), plugins/model-providers/router/__init__.py +10/-5 (allow_warm efforts cache and a NameError fix upstream has a PR for) · group: upstream-footprint-ledger · from: `RT-END-EVERY-FORK-EDIT-CARRIED-IN-AN-UPSTREAM-FILE-HAS-A-ROW-OR-A-REASON` (coordinator check 2026-12-20: these ledger carry entries had no row) · architecture: fork route first; the fork edit leaves the upstream file only through an upstream hook or public API, never by patching; no upstream edit or PR draft while the owner's 2026-12-20 ruling holds · done when: each file listed is back to upstream's bytes and the ledger falls, or its ledger reason says why it stays · size: M · filed 2026-12-20 by coordinator · waits: owner-ruling · DEFERRED 2026-12-20: every file here needs an upstream hook or merged upstream PR, and upstream edits are off for now (owner 2026-12-20)
- **`FH-FOOTPRINT-SIX-SMALL-UPSTREAM-EDITS-EACH-WAIT-FOR-THEIR-OWN-UPSTREAM-HOOK` — Six small fork edits leave upstream's files as their own hooks or upstream fixes arrive** · read in the ledger: hermes_cli/auth_codex_browser.py +8/-1 (on_verification/on_expiry callbacks; retires with an upstream PR the owner chose not to send), pm/testenv.py +5 (fork default test extras; a default-extras hook with pm/install.py), speech/synthesis/local.py +13/-3 (Piper voice download switch and HF_HUB_OFFLINE; a voice-download policy hook), tools/builtin/files/tracking.py +4 (per-clock read tracking), agent/secret_sources/bitwarden.py +5/-2 (cryptography import guard for the phone bundle), persistence/sqlite/gateway/_hosted_store.py +4/-2 (PRAGMA synchronous=NORMAL, owner-ruled carry, import-time code with no hook) · group: upstream-footprint-ledger · from: `RT-END-EVERY-FORK-EDIT-CARRIED-IN-AN-UPSTREAM-FILE-HAS-A-ROW-OR-A-REASON` (coordinator check 2026-12-20: these ledger carry entries had no row) · architecture: fork route first; the fork edit leaves the upstream file only through an upstream hook or public API, never by patching; no upstream edit or PR draft while the owner's 2026-12-20 ruling holds · done when: each file listed is back to upstream's bytes and the ledger falls, or its ledger reason says why it stays · size: M · filed 2026-12-20 by coordinator · waits: owner-ruling · DEFERRED 2026-12-20: every file here needs an upstream hook or merged upstream PR, and upstream edits are off for now (owner 2026-12-20)

## Filed on arrival — 2026-12-09 (Windows terminal upstream backlog)

- **`FH-UPSTREAM-PR-WINDOWS-TERMINAL-TIMEOUT-STOPS-SHIM-DESCENDANTS` — A timed-out Windows terminal command stops the processes started through its command shim** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` · seen in `RT-FU-A-TIMED-OUT-TERMINAL-COMMAND-KEEPS-RUNNING-ON-WINDOWS`: a Dart worker launched through Git Bash wrote after the timeout reply. Fork commit `208d567b14` reports the uncertain outcome. · destination: a separate future PR to `NousResearch/hermes-agent` for guaranteed OS-level termination of shim descendants, with a native Windows backend proof · waits: owner-ruling · DEFERRED 2026-12-09: the owner requested an upstream PR backlog note only; resume when the owner opens an upstream PR lane

## Filed on arrival — 2026-12-09 (lane w1209p-socket)



## Filed on arrival — 2026-12-09 (lane w1209p-recall)


## Filed on arrival — 2026-12-04 (lane w1127m-hmfix: the v0.23.6 merge's red fork test files; waits for a review batch)


## Filed on arrival — 2026-12-04 (lane w1127m-hmgate: the v0.23.6 release merge gate; waits for a review batch)


## Filed on arrival — 2026-12-03 (lane w1127m-hmrelease: the v0.23.6 release merge; waits for a review batch)

- **`FH-FU-THE-V0236-MERGE-RUNS-ITS-OWED-RUNBOOK-STEPS` — The v0.23.6 release merge finishes the release-merge steps the lane did not run** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmrelease, the v0.23.6 release merge on `merge/upstream-v0.23.6`) · the lane ran steps 1, 3, 4, 4a, 5 (one --since-merge gate, then re-runs of its reds), 5b and 5b-bis in part (lane C2), 5d; not run: 2b (rerere replay; `integration/upstream-daily` idle since 2026-10-24), 4b (daily-branch fix(merge) cherry-picks), 5c-bis (live-shape profile roots, the operator's), 5e (measured e2e walls), the step 7 lint `--judge-all` row, and a full `--since-merge` gate after the fix lanes (the lane re-ran only the first gate's red files plus touched tests) · done when: each step is run or ruled not needed · size M · RULED 2026-12-04: owner ("yes to all") — the harness_core token estimate change 7323 → 7359 is accepted; Hermes main is fast-forwarded only after the full `--since-merge` gate and the skipped steps run · RULED 2026-12-04: owner — step 5c-bis does not hold main; the operator runs `scripts/sanitize_profile_config.py` on the Windows root later and a lane commits the cut · reviewed 2026-12-04 w1127m.50 (meant to: the v0.23.6 merge finishes every release-merge step; w1127m-hmgate's handoff ran or ruled out every step but 5c-bis, and the merge is on main (`4e3afc5136` is an ancestor of `ff5bdabbc8`); the owner ruled that 5c-bis does not hold main and is run by the operator on the Windows root, so what is left is on that box: the operator runs `scripts/sanitize_profile_config.py` on the Windows Hermes root, where the live-shape profiles live, and a lane there reads and commits the cut; READY with `REQUIRES windows`, nothing for a Linux lane) · REQUIRES windows · READY 2026-12-04 · handoff 2026-12-04 (w1127m-hmgate): run on merge/upstream-v0.23.6: full gate scripts/run_tests_bundled.sh --since-merge b2e1bdd115 tests on 4e3afc5136 (4,522 files; 62 red after the runner's alone re-run, 46 isolation leaks green alone): 35 red on origin/main too (pre-merge), 3 UPSTREAM_RED on the pure tag (step 5d: test_search_completeness, test_search_git_fsmonitor_hardening, test_sudo_askpass_delivery), 2 green alone (serve_skill_maintenance, web_memory_provider_storage), 22 merge-caused (21 already red at e795e88a44; fixed here: measured_e2e walls, refactor fence; import census narrowed to an owner question; the other 19 filed as FH-FU-THE-V0236-MERGE-LEAVES-NINETEEN-FORK-TEST-FILES-RED); 2b not needed (integration/upstream-daily idle since 2026-10-24, before the v0.23.1 merge that already replayed it); 4b nothing to carry (3 contract-catalog regens: gen_contract_catalog --check green at the tag; fix(daily) 8ec2635560 superseded by main's runs_here seam, 21e02913fa); 5e done at 5fca3336ae (64 walls re-measured, 1 deleted-file row dropped); step 7 --judge-all: 1 upstream finding, filed FORK-UPSTREAM-LINT-V0.23.6. Left: 5c-bis only — this box's Hermes root holds only the base profile, the live-shape profiles (base neko launcher-qa gpt-launcher) live on the operator's Windows root, so the operator runs scripts/sanitize_profile_config.py there and a lane reads and commits the cut

## Filed on arrival — 2026-12-03 (lane w1127m-hmfoot: the v0.23.6 merge shrinks the footprint; waits for a review batch)

- **`FH-FOOT-INSTALL-BORROW-BEHIND-INSTALL-STATE-DIR` — A lane's Hermes borrows the installed dependencies through upstream's install-state setting instead of fork code in the installer** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmfoot, plan `docs/agent-runtime-harness/planned/upstream-merge-shrinks-the-fork-2026-12-03.md`) · read 2026-12-03: upstream 4f676af2cf adds `HERMES_INSTALL_STATE_DIR`, `named_install_state_dir` and `refuse_dependency_change()` (called by `pm/install.py::sync_venv`); the fork's `HERMES_DEPENDENCY_ROOT` borrow arm in `pm/environments.py` (+65) and `refuse_sync_while_borrowing` in `pm/install.py` (+8) do the same job partly; the borrowed-home lookup and the `.hermes` sibling are not covered (read) · order: after the v0.23.6 release merge (`FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE`) is green, one commit on the merge branch (owner question 1 in the plan) · architecture: needs a design read first — which of the borrow's three jobs the setting serves; the rest stays a carry; no new upstream edit · done when: a plan section names each borrow job as served / kept, and the served part is dropped with the pm tests and a QA launch from a lane tree green · defect found 2026-12-03 (coordinator's repair of the machine install): a bare `hermes` launch pins `HERMES_HOME` to the platform default `~/.hermes`, a borrower whose owner is the Eternia data root; `pm.environments.activate_dependencies` runs the borrowed-home lookup (`pm/_fork_borrowed_home.py`) only when the borrower has no state dir for the install key, but every launch writes `installs/<key>/bootstrap/<profile>.json` under the active home (`hermes_cli/boot_bootstrap.py` `record_path`), so after one launch the state-dir branch finds no `facts.json` and the store Python runs with no dependencies (`hermes --version`: "OpenAI SDK: Not installed"; `hermes doctor`: no ruamel); repaired on this machine by giving `~/.hermes` its own environment (`hermes pm install` with the owner's extras), so two environments for one checkout now drift until this is fixed; the borrow keeps the owner lookup in the state-dir branch when there is no `facts.json`, and the second environment is collected after · done when (added): a bare launch from a borrower home with only a `bootstrap/` state dir runs on the owner's environment, pinned by a pm test that goes red with the old branch · size M · reviewed 2026-12-04 w1127m.50 (meant to: a lane's Hermes borrows the installed dependencies through upstream's own install-state setting, with less fork code in the installer, and a bare launch from a borrower home runs on the owner's environment; premise: upstream `4f676af2cf` read by the filer; the bare-launch defect (seen by the coordinator, repaired by hand on the machine install) comes from the borrow's shape, so by the bug rule (`EterniaLauncher/docs/agent_context/WORK_TRACKING.md`) it is the plan's first slice, designed into the borrow's interface, not a patch on `pm/environments.py`; architecture: the fork's `pm/` hunks only, no new upstream edit; mandate: the upstream-footprint ledger task; same-file: `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` comes first by this row's own order line, and its claim names w1127m-hmrelease, a lane not running (a stale claim for the coordinator); status NEEDS PLAN stands) · NEEDS PLAN 2026-12-03: read which borrow jobs `HERMES_INSTALL_STATE_DIR` serves

## Filed on arrival — 2026-12-03 (lane w1127m-hmknots: the Hermes knots audit; waits for a review batch)

- **`RT-PKG-CALLS-NOTHING-MAKES-ARE-RETIRED-WITH-THEIR-FEATURES` — Hermes stops serving calls no Eternia screen, Hermes instance or tool makes, so each feature's door holds only what is used** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-rpclink1, the fork map's "Calls served that Eternia never uses") · read in code, not reproduced, 2026-12-11 (grep of both repos, tests and docs aside): 28 served calls look dead: `runtime.admission.release`/`reserve` (only a test-only client), `runtime.agent.files.virtual`/`virtual.write`, all 8 `runtime.board.*` (`agent_runtime/serve_rpc/board.py` whole, plus `board.get`/`list` in `reads.py`), `runtime.course.checkout`/`commit`/`pull_request` (`agent_runtime/serve_rpc/course.py` whole), `runtime.gateway.peers.revoke`, `runtime.gateway.reverse.dial`/`hangup`, `runtime.lens.episodes`, `runtime.office.unsubscribe`, `runtime.persona.chat.list`, `runtime.persona.instance.create`, `runtime.skills.installed.get`, `runtime.vision.tag`, `runtime.workspace.assign_realm`/`chat.fold`/`guidance.set`/`recipe.set`; unsure: `runtime.channel.message` (an outside chat-bot gateway may make it); used by another Hermes, not dead: `runtime.gateway.reverse.offer`/`held`/`withdraw` · guess: the sort cannot mark `board.py` or `course.py` dead: unreached while the registry imports them, so each call goes with its feature's move · owner 2026-12-11: keep `runtime.speech.unload` for releasing the reservation of a direction turned off in Eternia, tracked by `RT-PKG-STOPPING-A-SPOKEN-REPLY-FREES-THE-VOICE-FOR-THE-NEXT-ONE` · done when: each listed call is retired or its maker is named on the map · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · DEFERRED 2026-12-11: owner — rows found mid-task wait at the task's bottom for one churn review
- **`RT-PKG-THE-NAMESPACE-BOOTSTRAP-MOVES-BEHIND-THE-INSTALL-DOOR-AT-THE-NEXT-PIN-BUMP` — The namespace bootstrap moves behind the install door at the next bundled-Hermes pin bump, so upstream merges and Eternia reach it only through one door** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-install-and-update2, held from `RT-PKG-THE-FORKS-INSTALL-AND-UPDATE-CODE-LIVES-BEHIND-ONE-DOOR` slice 4c on the coordinator's ruling 2026-12-11) · seen 2026-12-11: Eternia's `installer/hermes/bundled-hermes.lock.json` pins Hermes 75c5913 (desktop) and 28e2758 (phone), neither with `hermes_cli/fork_install/`; Eternia's `scripts/ci/bundled_hermes/common.py` SMOKE_IMPORTS and `packages/agents/eternia_hermes_embedded/python/eternia_phone_entry.py:218` import `hermes_cli._namespace_bootstrap` at those pins, so moving the file now breaks bundle staging and the phone boot · what: Hermes half: `hermes_cli/_namespace_bootstrap.py` (697 lines, needs rewrite) moves into `hermes_cli/fork_install/` split into topic modules (id rules, layout, CLI pre-parse, QA pool lookup, manifest); its 10 features' importers, `hermes_cli/namespace_cmd.py`, the fork line at `hermes_cli/main.py:438`, the bundle profiles and the tests repointed to the door, no shim. Eternia half, ONE change at that bump: both pins moved to a Hermes commit whose door serves `NamespaceRefused` (landed by this lane) plus the two import edits (the phone entry and SMOKE_IMPORTS name `hermes_cli.fork_install` and the submodules the closure needs) · architecture: fork-extraction-runbook "What differs in Hermes" (folder and facade, no re-export shims) · mandate: owner 2026-12-11 "Yes, start them" on the fork extraction runbook · done when: the old path is gone, the map shows the file in its home, Eternia stages both bundles at the moved pins · size: L · waits: launcher `DIST-DESKTOP-INSTALLERS-SHIP-A-HARNESS-WITH-LIVE-MESSAGING` · BLOCKED 2026-12-11: launcher — `DIST-DESKTOP-INSTALLERS-SHIP-A-HARNESS-WITH-LIVE-MESSAGING`: the desktop pin bump (the phone pin moves on its own and must reach a door commit too); a pin bump re-takes the signing lists and belongs to the release flow, not an extraction lane (coordinator 2026-12-11) · handoff 2026-12-19 (w1219ah-hmstores): Hermes half done (cf28dc4f4a, landed in 081ff4ba11; owner 2026-12-19: Hermes's foundation, its modules, is finished first): the bootstrap already lives at hermes_cli/fork_install/namespace_bootstrap.py, now split into the CLI pre-parse plus fork_install/qa_provider_pool.py, with the id rules, layout and refusals moved down into agent_runtime/install_roots/namespace_layout.py behind the install-roots door, and its importers repointed with no shim. Eternia's phone entry still reads NamespaceRefused from namespace_bootstrap, and SMOKE_IMPORTS' module path is unchanged. Left: the Eternia pin-bump half only (both pins at a commit with fork_install); BLOCKED reason unchanged.
- **`FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ` — An upstream release that renames the config lock or the last-good config cache no longer breaks the fork, because upstream publishes both** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.config_last_expanded` and `plugin_config_write_lock` read `hermes_cli.config._CONFIG_LOCK` and `_LAST_EXPANDED_CONFIG_BY_PATH` · architecture: asks upstream for public `hermes_cli.config.config_lock()` and `last_loaded_config(path)`; draft body `docs/agent-runtime-harness/upstream-prs/config-lock-and-last-good-read-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES` — The fork names the env vars a config references with upstream's own parser through a public call, so a change to the ${VAR} grammar cannot drift or break it** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.config_env_ref_pattern`, `config_env_ref_var_name` and `config_credential_env_refs` read `hermes_cli.config._ENV_REF_RE`, `_env_ref_var_name` and `terminal_backends.local_env_policy._config_credential_env_refs` · architecture: asks upstream for public `hermes_cli.config.iter_env_refs(text)` and `terminal_backends.local_env_policy.config_credential_env_refs(raw)`; draft body `docs/agent-runtime-harness/upstream-prs/config-credential-env-refs-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE` — The fork recognizes a profile's credential aliases by upstream's own public rule, so a change to the alias suffixes cannot break it** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.secret_profile_name` and `secret_profile_alias_target` read `agent.secret_sources.registry._active_profile_name` and `_profile_alias_target` · architecture: asks upstream for public `active_profile_name(home)` and `profile_alias_target(var, profile)` exported from `agent.secret_sources`; draft body `docs/agent-runtime-harness/upstream-prs/secret-sources-profile-alias-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-PLUGIN-STATE-SHARES-ITS-WRITE-LOCK` — The fork's plugin settings writes take upstream's plugin-state lock by a public name, so a rename cannot break them** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.plugin_config_write_lock` reads `hermes_cli.plugins_state._locked_plugin_state` · architecture: asks upstream for public `hermes_cli.plugins_state.locked_plugin_state(path)`; draft body `docs/agent-runtime-harness/upstream-prs/plugin-state-write-lock-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-PROVIDER-SIGN-IN-FLOWS-ARE-PUBLIC` — Eternia's provider sign-ins drive upstream's Codex, xAI, MiniMax and Nous logins by public names, so an upstream rename cannot break signing in** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-providers-3, the providers extraction's step 3b; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11: `agent_runtime/providers/browser_login.py` reached nine private names (`hermes_cli.auth._auth_file_path`, `_persist_provider_state_to_store`, `hermes_cli.auth_codex._codex_device_code_login`, `_save_codex_tokens`, `hermes_cli.auth_codex_browser._codex_browser_login`, `hermes_cli.auth_xai._xai_oauth_device_code_login`, `hermes_cli.auth_minimax._minimax_oauth_login`, `hermes_cli.auth_nous._nous_device_code_login`, `_sync_nous_pool_from_auth_store`); they now go through eight doors under "provider sign-in flows" in `agent_runtime/_upstream_doors.py`; added 2026-12-11 with the provider-access port's deletion: `auth_store_paths` (`_auth_file_path`, `_global_auth_file_path`), read by the providers door's `authentication_owner_stamps`; 2026-12-11 (w1127m-hmdoors-upstream-doors): `hermes_cli.auth._auth_file_path` and `_auth_store_lock`, read by `providers.auth_extensions`, joined them in `agent_runtime/upstream_doors/sign_in.py` · architecture: asks upstream for public names for those flows a public `persist_provider_state(provider_id, state, *, set_active)` and public `auth_file_path()` / `global_auth_file_path()`; draft body `docs/agent-runtime-harness/upstream-prs/provider-sign-in-flows-body.md`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-providers-3 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-PROVIDER-STATUS-READS-ARE-PUBLIC` — Eternia's provider list says a credential's health and the status labels with upstream's own public reads, so an upstream rename cannot break the list** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-providers-3, the providers extraction's step 4; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11: the provider list (`provider_visibility`, moving into `agent_runtime/providers/`) and `agent_runtime/providers/auth_extensions.py` read eight private names (`agent.credential_pool._exhausted_until`, `hermes_cli.auth_commands._classify_exhausted_status`, `_format_exhausted_status`, `_display_source`, `hermes_cli.status._configured_model_label`, `_effective_provider_label`, `_first_env_value`, `hermes_cli.status_auth._API_KEYS`), moved from `hermes_cli/harness_parts/_upstream_doors.py` to the doors under "credential health and the status box" in `agent_runtime/_upstream_doors.py` · architecture: asks upstream for public names for those reads; draft body `docs/agent-runtime-harness/upstream-prs/provider-status-reads-body.md`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-providers-3 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER` — The fork ranks a tied tool search with upstream's own scorer by a public name, so an upstream change to the formula or its statistics cannot split the fork's ranking from upstream's** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-chat-tools-3; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11: `_upstream_doors.tool_search_corpus_stats` / `tool_search_bm25_score` read `tools.tool_search_catalog._corpus_stats` / `_bm25_score`, replacing the fork's own BM25 copy in `agent_runtime/chat_tools/tool_search_downstream.py` · architecture: asks upstream for public `corpus_stats` and `bm25_score` (optionally `_gate_token` admitting every tied rarest word, which retires the fork's tie wrapper); draft body `docs/agent-runtime-harness/upstream-prs/tool-search-bm25-scorer-body.md`, posted only by the owner; the doors stay on the shrink-only list until it merges · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-chat-tools-3 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-SESSION-STORE-PUBLISHES-THE-READS-AND-WRITES-THE-FORK-USES` — The fork reads and writes chat history through public session-store verbs, so an upstream rename inside the conversation store cannot break chats** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/sessions.py` reads the store holder's `_read_all` and `_execute_write`, a handle's `_store`, and eleven SQL helpers of `persistence/sqlite/conversation/_store/` (`_active_clause`, `_row_to_message_dict`, `_dedupe_display_generations`, `_fetch_conversation_rows`, `_rows_to_conversation`, `_check_transcript_write_guards`, `_clone_message_rows`, `_active_transcript_counts`, `_session_turn_lease_key_on_conn`, `_list_row`, `_chain_search_where`, `_NON_CONTINUATION_CHILD_FILTER_SQL`, `_sql_preview_raw`, `_sql_session_last_active`) by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-MCP-CLIENT-PUBLISHES-ITS-SERVER-CACHE-AND-RE-REGISTRATION` — The fork's MCP admission keeps warm servers through public MCP client calls, so an upstream rename in the MCP client cannot break tool admission** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/mcp_client.py` reads `tools.mcp.client._MCP_AVAILABLE`, `_servers`, `_lock`, `tools.mcp.scope._key_name`, `_resolve_server_key`, `tools.mcp.loop._wait_for_server_session_ready` and `tools.mcp.registration._register_server_tools` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-TERMINAL-FILE-AND-APPROVAL-TOOLS-PUBLISH-THEIR-GUARDS-PATHS-AND-TIMEOUTS` — The fork's terminal policy, file tools and approval guardian use public tool helpers, so an upstream rename in those tools cannot break them** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/tool_guards.py` reads `tools.terminal_tool_guards._looks_like_help_or_version_command`, `_strip_quotes`, `tools.terminal_tool._ensure_terminal_env_bridged` and `_get_env_config`, `ProcessRegistry._terminate_host_pid`, `terminal_backends.workspace_paths._resolve_path_for_task` and `approval.smart._verdict_reasoning` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · extension 2026-12-14 (w1214b-private-doors): include `approval.context._get_approval_mode and approval.context._VALID_MODES` via `agent_runtime/upstream_doors/tool_guards.py`. Request effective approval mode and ordered choices with hosted policy taking precedence. Retire this checked dependency with its public replacement · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-SKILLS-TOOLS-PUBLISH-THEIR-LOOKUPS-AND-SYNC-HASH` — The fork finds, inspects and publishes skills through public skills-tool calls, so an upstream rename cannot break the skill views** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/skill_lookups.py` reads `tools.skill_manager_tool._find_skill` and the skills tool's walker, lookup and sync-hash helpers the doors hand out by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-AGENT-LOOP-PUBLISHES-ITS-MODEL-COMPRESSION-AND-STREAM-READS` — The fork reads the main model, a model's compression threshold and whether a call streams through public agent-loop calls, so an upstream rename cannot break the context budget or prewarm** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/agent_loop.py` reads `agent.auxiliary_client._read_main_model`, `_read_main_provider`, `_compression_threshold_for_model`, `agent.message_sanitization._sanitize_surrogates`, `agent.turn_api_call._should_stream` and `agent.process_bootstrap._load_openai_cls` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-SUBAGENTS-PUBLISH-THEIR-REGISTRY-AND-DELEGATION-SETTINGS` — The Agent Console lists live subagents and their delegation settings through public subagent calls, so an upstream rename cannot break it** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/subagents.py` reads `agent.subagents.registry._active_subagents`, `_active_subagents_lock`, `_subagent_transport_matches`, `tui_gateway.server._current_session_steer_authority`, `_session_uses_compute_host`, `tui_gateway.methods_subagents._visible_subagent_records`, and the `agent.subagents.config._get_*` knob getters with `spawn._child_compression_cap_tokens` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-GATEWAY-PUBLISHES-ITS-PROCESS-AND-DELIVERY-STATE` — The fork reads pid liveness, async delivery and cron pools through public gateway calls, so an upstream rename cannot break the serve registry or delivery** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/gateway_state.py` reads `gateway.status._pid_exists`, `gateway.session_context._SESSION_ASYNC_DELIVERY`, `_UNSET`, `gateway.run._AGENT_PENDING_SENTINEL` and `cron.scheduler._parallel_pools` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · extension 2026-12-14 (w1214b-private-doors): include `gateway.config.Platform._scan_bundled_plugin_platforms` via `agent_runtime/upstream_doors/gateway_state.py`. The separate request for this scan and its retirement are tracked by `FH-UP-THE-GATEWAY-PUBLISHES-BUNDLED-PLATFORM-NAMES` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-CLI-PUBLISHES-PROFILE-ROOTS-AND-DOCTOR-SECTIONS` — The fork finds profile roots and writes doctor sections through public CLI calls, so an upstream rename cannot break the snapshot or doctor** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/cli_home.py` reads `hermes_cli.profiles._get_profiles_root`, `_get_default_hermes_home`, `_iter_named_profile_dirs` and `hermes_cli.doctor_report._section` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · extension 2026-12-14 (w1214b-private-doors): include `hermes_constants._get_platform_default_hermes_home` via `agent_runtime/upstream_doors/cli_home.py`. Request the platform default under the current environment, independent of profile selection. Retire this checked dependency with its public replacement · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-MODEL-TRANSPORTS-PUBLISH-CACHE-KEYS-REASONING-CAPS-AND-GGUF-HEADERS` — The fork routes prompt caches, reads reasoning levels and local model headers through public transport calls, so an upstream rename cannot break the model picker or caching** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/model_transports.py` reads `agent.transports.codex._bounded_prompt_cache_key`, `_cache_scope_from_session_id`, `_content_cache_key`, `_profile_declared_efforts`, `hermes_cli.models_reasoning_caps._load_reasoning_caps_disk`, `_save_reasoning_caps_disk`, `_REASONING_CAPS_DISK_TTL_SECONDS` and `hermes_cli.local_runtime.gguf._read_part`, and since the providers' reaches moved in `hermes_cli.codex_models._ranked_slugs` and `_add_context_variants` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-CREDENTIALS-PUBLISH-THE-ANTHROPIC-LADDER-AND-ACCOUNT-USAGE` — The fork picks a credential source and reads account usage through public credential calls, so an upstream rename cannot break the provider cards or usage gauges** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/credentials.py` reads the six rungs of `agent.anthropic_credentials` (`_first_env`, `_available_anthropic_token`, `_prefer_refreshable_claude_code_token`, `_resolve_anthropic_pool_token`, `_resolve_claude_code_token_from_credentials`, `_get_hermes_oauth_file`), `agent.account_usage._fetch_anthropic_account_usage`, `_fetch_codex_account_usage`, `_fetch_openrouter_account_usage`, `_codex_snapshot_identity`, `hermes_cli.auth._load_auth_store`, `hermes_cli.auth_constants._decode_jwt_claims` and `agent.credential_pool._is_manual_source`, and since the providers' reaches moved in (same lane) `hermes_cli.auth_codex._read_codex_tokens`, `_pool_codex_credential`, `_codex_access_token_is_expiring`, `hermes_cli.auth_commands._normalize_provider` and `_provider_base_url` by private name, each a door older than the ruling, and since 2026-12-12 (w1127m-hmusage1, `RT-FU-A-CHATS-USAGE-NAMES-THE-EXACT-BILLED-LANE`) `agent.account_usage_cache._identity_id_for` (door `account_identity_id`: a chat's billed lane is named by the `provider_usage` account id, never minted again) (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-LOCAL-TRANSCRIPTION-PUBLISHES-ITS-CONFIDENT-TEXT-JOIN` — The fork's speech service joins Whisper's confident segments with upstream's public rule, so an upstream rename cannot break transcription** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/transcription.py` reads `speech.transcription.local._join_confident_segments` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`RT-PKG-THE-CONFIG-SWITCH-AND-PLUGIN-COMMAND-UPSTREAM-PRS-ARE-REDONE-FROM-THE-MOVED-FILES` — The config-switch reader and the manifest-declared plugin commands are offered upstream again, cut from the moved files, later, not now** · group: hermes-runtime-packages · from: `RT-PKG-THE-INSTALL-FILES-HELD-AT-THEIR-UPSTREAM-PR-PATHS-MOVE-BEHIND-THE-INSTALL-DOOR` (lane w1127m-hmdoors-install-and-update3) · seen 2026-12-11: upstream PRs NousResearch/hermes-agent #128843 (the `config_switch` reader, branch `feat/config-switch-keys`) and #128648 (manifest-declared plugin CLI commands, `parent=`, branch `feat/plugin-cli-commands`) were closed 2026-12-11 by main on the owner's word, and their files moved into `hermes_cli/fork_install/` · what: re-cut both PRs from the files at their new home when the owner opens an upstream PR lane; until then the upstream footprint ledger's rows and `FORK-18-CARRIED-PR-PAIRS` that waited on #128843 or #128648 wait on this row, and their `tests/fixtures/carried_prs.json` entries are dropped (a closed PR carries no hunk; the reviewed fragments stay in git history) · architecture: fork-extraction-runbook.md "Adding a feature" step 1 (the owner opens upstream PRs; bodies drafted under `docs/agent-runtime-harness/upstream-prs/`) · mandate: RULED 2026-12-11: owner, in chat through coordinator w1127m (brief hmdoors-install-and-update3), on the files held at their upstream-PR paths: "just move them, delete the pr and mark it has to be redone later not now" · done when: both are open upstream again from the moved files and the ledger rows name the new PRs · size: S · waits: owner-ruling · DEFERRED 2026-12-11: owner — "has to be redone later not now"; waits for the owner to open an upstream PR lane
- **`RT-PKG-THE-MCP-OPERATING-MANUALS-SAY-WHEN-THEIR-INSTALLED-COPY-IS-OLDER-THAN-THE-SHIPPED-ONE` — The MCP operating manuals' freshness check, which can no longer fire, is deleted, so no code claims a check that never runs** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-skillptr3, while working `RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES`) · seen 2026-12-11 (read in code, lane branch `lane/w1127m-skillptr3` at `7e9023d43e`): `agent_runtime/skills/freshness.py` `stale_skill` found the manuals' shipped copy only through the promotion provenance; with the promotion copy deleted (owner ruling 2026-12-11, no promotion copy) the only shipped source left is a built-in harness skill's own package (`harness_skill_source_package`), so the stale clause in `agent_runtime/mcp_admission/outcomes.py` never fires for the manuals; `tests/agent_runtime/test_skill_freshness.py` now fakes them as harness skills · siblings checked: no other skill used the provenance as its shipped source · do: delete `agent_runtime/skills/freshness.py` with its door names, `render_stale_manual_clause` in `agent_runtime/mcp/admission/outcomes.py` with its call in `agent_runtime/chat_tools/chat_lane_scope.py:282-285`, and `tests/agent_runtime/test_skill_freshness.py`; shipping the manuals as harness skills is not taken: they live in Eternia's `agent_prompts/skills/` and skills are pointers (owner 2026-12-11), so Hermes holds no shipped copy to compare · architecture: L2 skills and the mcp admission line, deletions only · mandate: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lean, dead code) · reviewed 2026-12-12 w1127m.61 (changed: the only caller passes the admitted MCP manuals, and `_shipped_copies` yields only for `HARNESS_SKILLS` (the four `harness-*` skills), so the clause cannot fire; restoring it would need a second copy the skill-pointer ruling removed; churn check: a reader gains no false check; guessed: no other server's manual is a harness skill, the admission vocabulary maps only `launcher_qa`'s two) · READY 2026-12-12 · unblocked 2026-12-12: `RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES` closed
- **`FH-UP-PET-ART-PUBLISHES-FIT-TO-CELL` — Character sheet cells are fitted by upstream's public cell-fit rule, so an upstream rename cannot break drawing a character** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::fit_to_cell` reads `agent.pet.generate.atlas._fit_to_cell` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.fit_to_cell`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-CLEAR-TRANSPARENT-RGB` — Character sheets clear see-through pixels by upstream's public residue rule, so an upstream rename cannot break saving a sheet** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::clear_transparent_rgb` reads `agent.pet.generate.atlas._clear_transparent_rgb` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.clear_transparent_rgb`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-ERASE-LONG-AXIS-LINES` — Character strips lose stray floor and divider lines through upstream's public eraser, so an upstream rename cannot break cropping poses** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::atlas_erase_long_axis_lines` reads `agent.pet.generate.atlas._erase_long_axis_lines` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.erase_long_axis_lines`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-FRAME-X-RANGES` — Character poses are cropped at upstream's public frame bounds, so an upstream rename cannot break finding where each pose starts and ends** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::atlas_frame_x_ranges` reads `agent.pet.generate.atlas._frame_x_ranges` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.frame_x_ranges`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-SEVER-EXPECTED-GUTTERS` — Touching character poses are split by upstream's public gutter cut, so an upstream rename cannot break cropping them** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::atlas_sever_expected_gutters` reads `agent.pet.generate.atlas._sever_expected_gutters` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.sever_expected_gutters`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-SPACING-SPEC` — Character drawing prompts space their poses with upstream's public spacing math, so an upstream rename cannot break asking for a sheet** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::prompt_spacing_spec` reads `agent.pet.generate.prompts._spacing_spec` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.prompts.spacing_spec`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-ASSUMED-STRIP-WIDTH` — Character drawing prompts name the strip width from upstream's public constant, so an upstream rename cannot break asking for a sheet** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::prompt_assumed_strip_width` reads `agent.pet.generate.prompts._ASSUMED_STRIP_WIDTH` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.prompts.ASSUMED_STRIP_WIDTH`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-BACKGROUND` — Character drawing prompts ask for upstream's public chroma-key background, so an upstream rename cannot break cutting the character out** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::prompt_background` reads `agent.pet.generate.prompts._BACKGROUND` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.prompts.BACKGROUND`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`RT-PKG-THE-SLOT-SETUP-SHEET-STOPS-READING-THE-OLDER-WRITERS-RECIPE-FIELDS` — The slot setup answer stops carrying the older writer's edited-at and edited-by fields, which nothing reads** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (found by lane w1127m-hmdoors-workspaces-2, workspace_slot_recipe_store rebuild) · seen 2026-12-11 in code: `agent_runtime/workspaces/slots/workspace_slot_recipe_store.py` `_slot_checklist` still answers `edited_at` / `edited_by` from an older writer's in-declaration `recipe` ("kept for Eternia's Set up until it moves", plan slot-setup-recipe §6 slice 3) and `show_recipe` keeps the `ready` / `checklist` / `steps` / `blocking` / `notes` readiness fields "until it reads the new block"; siblings checked: `workspace_slots_sync` drops the in-declaration recipe on pull already · proposal: drop `edited_at` / `edited_by` and the read of the in-declaration `recipe` from `_slot_checklist`; the readiness fields (`ready`, `checklist`, `steps`, `blocking`, `notes`) stay, because Eternia's Set up reads them today (`packages/eternia_workspace_slots/lib/src/client/rpc/mission_workspace_recipe_rpc.dart:352-365`); retiring them is an Eternia move first and a hermes row after, both owed · architecture: fork-extraction-runbook.md "No legacy paths"; L2 workspaces, one file (`workspaces/slots/workspace_slot_recipe_store.py`) · done when: `runtime.workspace.recipe.show` answers no `edited_at` / `edited_by` and Eternia's Set up still renders · size: XS · reviewed 2026-12-12 w1127m.61 (changed: Eternia reads neither field (no hit in `packages/eternia_workspace_slots/lib`) and `workspace_slots_sync` drops the in-declaration recipe on pull, so those two go now; the readiness half was wrongly called a mirror; churn check: the answer gains no field from an older writer; security: no reach change) · READY 2026-12-12 · unblocked 2026-12-12: `RT-PKG-WORKSPACES-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` closed
- **`FH-UP-THE-TUI-GATEWAY-PUBLISHES-ITS-SESSION-STORE-INTERRUPT-AND-HISTORY-READS` — A TUI chat's store handle, its stop button and its recovered history pages go through public upstream calls, so an upstream rename inside the TUI server cannot break recovering, stopping or paging a chat** · group: hermes-runtime-packages · from: `RT-PKG-THE-CHAT-TURN-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-chat-turn, slice S5; merges `FH-UP-TUI-GATEWAY-PUBLISHES-SESSION-DB`, `FH-UP-TUI-GATEWAY-PUBLISHES-INTERRUPT-SESSION-TURN`, `FH-UP-TUI-GATEWAY-PUBLISHES-HISTORY-TO-MESSAGES`; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-12 in code at `d292b712fa`: `agent_runtime/upstream_doors/tui_sessions.py` reads `tui_gateway.server._session_db`, `_interrupt_session_turn` and `_history_to_messages` by private name (upstream homes `tui_gateway/session_workdir.py:911`, `session_lifecycle.py:830`, `session_history.py:300`, bound on `server` by `register`; no public equivalent) · architecture: asks upstream for public `session_db(session)`, `interrupt_session_turn(sid, session, *, expected_execution_id)` and `history_to_messages(history, *, profile_home)`; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public names and its three W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · mandate: the 2026-12-11 hook-PR ruling, no widening · done when: upstream merged it (or refused it) and the door's three private rows are gone from the fixture · filed 2026-12-12 by w1127m-hmdoors-chat-turn · waits: owner-ruling · reviewed 2026-12-12 w1127m.60 · DEFERRED 2026-12-12: waits for the owner to open the PR
- **`FH-UP-THE-CHECKPOINT-STORE-PUBLISHES-ITS-GIT-RUNNER-PATHS-AND-LEDGER` — Reviewed restore and Undo use the checkpoint store's git runner, paths and agent-write ledger through public calls, so an upstream rename inside the checkpoint manager cannot break restoring a chat's file changes** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-chats-2, slice R12; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-12 in code at `8854b07b37`: `agent_runtime/upstream_doors/checkpoints.py` reads `agent.checkpoints.manager` `_run_git`, `_GIT_TIMEOUT`, `_store_path`, `_resolve_checkpoint_base`, `_index_path`, `_project_hash`, `_ref_name`, `_validate_file_path`, `_hash_file`, `_load_ledger` and `_save_ledger` by private name for `agent_runtime/chats/history/checkpoint_reviewed_restore.py` (no public equivalent) · architecture: asks upstream for public store reads (a git runner, store and project ref/index paths, the path check, the file hash, ledger load/save), or rides the held reviewed-restore PR (`upstream-footprint-ledger.md` row `agent/checkpoints/manager.py`) that carries the mixin back as native methods; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public names and its eleven W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · mandate: the 2026-12-11 hook-PR ruling, no widening · done when: upstream merged it (or refused it) and the door's eleven private rows are gone from the fixture · filed 2026-12-12 by w1127m-hmdoors-chats-2 · waits: owner-ruling · DEFERRED 2026-12-12: waits for the owner to open the PR
- **`RT-PKG-AN-AGENT-CHAT-PRUNED-OR-ARCHIVED-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH` — An agent chat removed or archived by `hermes sessions prune` or `archive` leaves Eternia's open chat list at once, as a single delete does** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (found 2026-12-12 by lane w1127m-hmchatlist2 while working `RT-PKG-A-CHAT-MADE-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH`) · read in code, not reproduced: `hermes_cli/sessions_cmd.py::_cmd_prune_or_archive` removes or hides many sessions through the store's bulk verbs and never passes the chats door, so only `sessions delete` (through `_delete`) and `sessions rename` announce; the store's own delete and archive hook (`on_session_delete`) fires after the rows are gone, so their owners cannot be read there · what: the bulk verbs read the listed chats among their candidates before the write and announce each through `chats.stored_chat_delete_notice` (or an archive twin), one fork line beside the existing seam · architecture: fork feature `chats` (`chat_list_moves.py`), upstream `sessions_cmd.py` already carries the seam (owner ruling 2026-12-12 on the parent row) · size: S · waits: `RT-PKG-A-CHAT-MADE-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH` · DEFERRED 2026-12-12: found mid-task; waits for review
- **`RT-PKG-A-CHAT-DELETED-WITH-HERMES-SESSIONS-DELETE-LEAVES-NO-AGENT-POINTING-AT-IT` — Deleting an agent's chat with `hermes sessions delete` also clears every agent still pointing at it, as `persona chat delete` does** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (found 2026-12-12 by lane w1127m-hmchatlist2 while working `RT-PKG-A-CHAT-MADE-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH`) · read in code, not reproduced: `hermes_cli/harness_parts/persona/chat_delete.py` clears each instance's `default_chat_session_id` / `session_id` naming the deleted root (`clear_chat_session_binding`), but `sessions_cmd.py::_delete` deletes the row only, so the binding dangles until the reconcile sweep; guessed, not checked: the next open of that agent mints a fresh chat or reports `session_not_in_db` · what: one delete for an agent chat, the chats door's, whichever verb runs it · architecture: fork feature `chats`; the seam in `sessions_cmd.py::_delete` exists · size: S · waits: `RT-PKG-A-CHAT-MADE-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH` · DEFERRED 2026-12-12: found mid-task; waits for review
- **`RT-PKG-THE-DISCUSSION-WIRE-STOPS-NAMING-THE-RETIRED-PROFILE-GROUPS` — The discussion wire no longer advertises the retired profile groups, so Eternia stops reading a feature that cannot exist** · group: hermes-runtime-packages · from: `RT-PKG-DISCUSSIONS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-discussions-2, R2; coordinator 2026-12-12: keep the flags in that lane, file this) · read in code 2026-12-12: after R2 deleted every profile-group path in `agent_runtime/discussions/`, `contract.py` still answers `features.profile_groups: false` and `features.group_migration: false` (`tests/fixtures/discussion_wire_v1.json:409`); Eternia reads `profile_groups` (launcher `packages/agents/eternia_hermes_adapter/lib/src/discussion/codec/capabilities.dart:51`, group scope only when true) and mirrors the fixture (`test/fixtures/discussion_wire_v1.json`, generated mirror per `tool/test_quality/hermes_mirrors.json`), so dropping a flag on one side alone reds the other's mirror check · what: drop both flags from the discussion contract and wire fixture, regenerate Eternia's mirror, and remove Eternia's `profile_groups` read with its group-scope branch, in one paired landing; no converter, no fallback for an older serve (legacy rule) · Eternia half: launcher `CORE-FU-ETERNIAS-DISCUSSION-SETUP-STOPS-READING-THE-RETIRED-PROFILE-GROUPS-FLAG` (filed by review w1127m.69) · architecture: fork feature `discussions` (contract only); Eternia's discussion codec in `eternia_hermes_adapter` · done when: neither repo names `profile_groups` or `group_migration` on the discussion wire and both mirror checks are green · size: S · premise checked 2026-12-12 (review w1127m.69, hermes `439087651c`, Eternia `5d17fad7c6`): holds — `agent_runtime/discussions/contract.py:139` still answers both flags false, the fixture has them at `tests/fixtures/discussion_wire_v1.json:408-409`, Eternia reads only `profile_groups` (`capabilities.dart:51-53`, `groupScope` set only when true, consumer `DiscussionCapabilities.groupScope` in `packages/agents/eternia_agent_client/lib/src/discussion/ports.dart:33,44,54`) and never `group_migration`, and Eternia's copy is the generated mirror `discussion wire v1` (`tool/test_quality/hermes_mirrors.json:33-38`, sha pinned); status left for the churn review · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · DEFERRED 2026-12-12: waits at the task's bottom for the churn review (lane-filed)
- **`FH-UP-GROUP-CHAT-PUBLISHES-ITS-ROOM-TRANSACTION-AUTHORITY-AND-PLANNER-PIECES` — A discussion's history pins, its scheduled conclusion and its round read go through public Group Chat calls, so an upstream rename inside the hosted-room code cannot break keeping a meeting's transcript or concluding a discussion** · group: hermes-runtime-packages · from: `RT-PKG-DISCUSSIONS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-discussions-2, slice R4; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-12 in code: `agent_runtime/upstream_doors/hosted_rooms.py` (new in R4; the reaches moved out of `agent_runtime/discussions/hosted_room_history_pins.py` and `hosted_room_limits.py`) reads by private name the room file transaction (`store.hosted_rooms._files._hosted_write` / `_hosted_read` under `persistence.sqlite._backend.translated`, `persistence.sqlite.gateway._hosted_rooms_common.table_exists`), the backend's `_room_row`, `_SELECT_ROOM_WITH_BYTES` and `_require_authority`, the room verbs' `_room_id`, `_actor_id` and `_require_positive_int` (`gateway/hosted_rooms.py`), and the Discussion policy's `_identifier`, `_TERMINAL_EVENT_KINDS`, `_thread_messages`, `_bounded_task_delta`, `_build_prompt`, `_make_task_plan`, `_TURN_ID_RE` and `_bounded_int` (`gateway/hosted_room_discussion.py`); no public equivalent · architecture: asks upstream for a public room-retention verb (pin, unpin, live pins) on the hosted-room repository and public planner pieces for a host-scheduled conclusion turn and a task's round, as door J2 of `docs/agent-runtime-harness/planned/upstream-doors-2026-10-06.md` (Group Chat host surface, issue #125258) proposed; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the door stays until it merges, then calls the public names · mandate: the 2026-12-11 hook-PR ruling, no widening · done when: upstream merged it (or refused it) and `upstream_doors/hosted_rooms.py` calls only public names · size: M · waits: owner-ruling · DEFERRED 2026-12-12: waits for the owner to open the PR
- **`FH-UP-THE-GATEWAY-COMMAND-NAMES-THE-DEFAULT-PROFILE-IN-ITS-CHILD-ARGS` — A gateway or serve relaunched for the default profile is started with that profile named, through a public upstream call, so an upstream rename inside the gateway command cannot send it to the sticky profile** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-messaging, slice R3; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-12: `agent_runtime/upstream_doors/cli_home.py::gateway_profile_arg` reads `hermes_cli.gateway._profile_arg` by private name for `agent_runtime/messaging/upstream_gateway/gateway_boot.py::explicit_profile_arg` (RT-EXPLICIT-PROFILE-ARGS-SEAM, owner 2026-11-16), which three upstream fork lines call (hermes_cli/gateway.py `_gateway_run_args_for_profile`, gateway_windows.py `_current_profile_cli_args`, update_cmd_windows.py serve relaunch); the footprint ledger row `hermes_cli/gateway.py` already says it retires with an upstream PR making `_profile_arg` name the default · architecture: one upstream PR: `_profile_arg` (or a public successor) answers `--profile default` for the default home, so the fork seam and this door both go; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner · mandate: the 2026-12-11 hook-PR ruling, no widening · done when: upstream merged it (or refused it) and the `cli_home.py|hermes_cli.gateway|_profile_arg` row is gone from `tests/fixtures/import_layers_grandfathered.json` · filed 2026-12-12 by w1127m-hmdoors-messaging · waits: owner-ruling · DEFERRED 2026-12-12: waits for the owner to open the PR
- **`RT-PKG-A-REALM-RE-KEY-REFUSES-WHEN-THE-SERVE-REGISTRY-CANNOT-BE-READ` — A realm re-key started while the serve registry cannot be read waits instead of running beside a serve it could not see** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-serve, 2026-12-13) · read in code, not reproduced: the realm re-key triggers' serve probe (bound to `another_serve_is_live` at the serve boot and the argv adopt) gets the default `on_fault=False`, so an unreadable registry reads as no serve, while the probe's comments and the helper's docstring say a fault refuses · do: bind the probe with `on_fault=True` (or make the comments match a ruled answer), test the fault through the re-key's own door · done when: a re-key with an unreadable registry refuses, seen red without the change · size: S · reviewed 2026-12-13 w1127m.75 (churn review; holds as read: `another_serve_is_live(store_root, *, on_fault=False)` (`agent_runtime/serve/registry/listing.py:91`, docstring: each caller names the way it fails) is bound without `on_fault` at `hermes_cli/harness_parts/serve/boot_phases.py:866-868` and `hermes_cli/harness_parts/realm_commands.py:202-205`, while the trigger's comment (`agent_runtime/realms/rekey/realm_rekey_triggers.py`, near :121) says an unknown answer waits; the other caller names `on_fault=True` (`persona/chat_send_queue.py:138`); the bind sites are harness-cli code, not yet extracted, so it stays held; security: store integrity on this install (a re-key beside a live serve), no access change; status kept) · DEFERRED 2026-12-13: bugs recorded, checked after extraction · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`
- **`FH-UP-THE-UPDATER-PUBLISHES-ITS-CHECKOUT-BACKUP-PAUSE-AND-COMPLETION-OPERATIONS` — Hermes can keep checking and applying a reviewed update when upstream renames its internal update helpers** · group: hermes-runtime-packages · from: `RT-PKG-THE-UPDATE-COMMANDS-REACH-UPSTREAM-ONLY-THROUGH-THE-UPSTREAM-DOOR` (owner approved the install and update door and its checked dependency contract 2026-12-14) · seen in code on `c9cd9d59db2`: `hermes_cli/harness_parts/update/commands.py` uses `hermes_cli.update_cmd_pause_gate._checkout_move`, `hermes_cli.update_cmd` names `_base_git_cmd`, `_git_run`, `_map_ssl_cert_file_for_git`, `_resolve_update_options`, `_refuse_before_commit_point`, `_begin_update_receipt_and_plan`, `_record_pre_update_backup_outcome`, `_record_snapshot_stage`, `_pause_gateways_for_update`, `_source_completion_request`, `_complete_source_update`, `_resume_paused_gateways_at_exit` and `_m`, whose `hermes_cli.main` supplies `PROJECT_ROOT`, `_run_pre_update_backup`, `_desktop_packaged_executable`, `_desktop_dist_exists` and `_installed_desktop_apps`, plus `git_operation_in_progress`, `interrupted_pull_marker` and `is_object_id` in `hermes_cli._early_recovery` · architecture: ask upstream for public source update and recovery operations that preserve the existing admission, lock, pause and completion protocol. Retire each private dependency in `agent_runtime/upstream_doors/install_and_update.py` and its checked contract when replaced. Draft under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner · extension 2026-12-14 (w1214b-private-doors): include `hermes_cli.update_cmd_fleet_verify._is_serve_unit` via `agent_runtime/upstream_doors/install_and_update.py`. Request fleet verification's serve and dashboard unit classification for restart recovery. Retire this checked dependency with its public replacement · done when: upstream has accepted or declined the request and the result and remaining dependencies are recorded · filed 2026-12-14 by w1214u-update-door · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`FH-UP-THE-CLI-PUBLISHES-ITS-CHECKOUT-FINGERPRINT-AND-PROVIDER-SETUP-CHECK` — Startup checks the checkout revision and provider setup without loading the updater** · group: hermes-runtime-packages · from: `RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES` · seen in code 2026-12-14 (w1214b-private-doors): `agent_runtime/upstream_doors/install_and_update.py` depends on `hermes_cli.main._read_git_revision_fingerprint and hermes_cli.main._has_any_provider_configured` · architecture: ask upstream for public startup reads that retain the checkout root and default provider scope without importing update_cmd. Draft under `docs/agent-runtime-harness/upstream-prs/` for the owner to post · done when: upstream's decision is recorded and the checked dependency is retired or explicitly retained · filed 2026-12-14 by w1214b-private-doors · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`FH-UP-LAUNCHERS-PUBLISH-THEIR-INTERPRETER-AND-BOOTSTRAP-SCRIPT` — A refreshed command keeps its interpreter and runs the current bootstrap** · group: hermes-runtime-packages · from: `RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES` · seen in code 2026-12-14 (w1214b-private-doors): `agent_runtime/upstream_doors/install_and_update.py` depends on `hermes_cli._launchers._launcher_python and hermes_cli._launchers._launcher_script` · architecture: ask upstream for public interpreter inspection and bootstrap rendering without changing the kept interpreter or command format. Draft under `docs/agent-runtime-harness/upstream-prs/` for the owner to post · done when: upstream's decision is recorded and the checked dependency is retired or explicitly retained · filed 2026-12-14 by w1214b-private-doors · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`FH-UP-PLUGIN-ADMISSION-READS-BOTH-LISTS-FROM-ONE-CONFIG` — One read of plugin settings determines which commands are available** · group: hermes-runtime-packages · from: `RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES` · seen in code 2026-12-14 (w1214b-private-doors): `agent_runtime/upstream_doors/plugins.py` depends on `hermes_cli.plugins._get_disabled_plugins and hermes_cli.plugins._get_enabled_plugins` · architecture: ask upstream for public filters accepting the same read-only config, preserving disabled precedence and absent versus empty opt-in. The shared-config change is tracked with #125259. Draft under `docs/agent-runtime-harness/upstream-prs/` for the owner to post · done when: upstream's decision is recorded and the checked dependency is retired or explicitly retained · filed 2026-12-14 by w1214b-private-doors · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`FH-UP-THE-PLUGIN-LOADER-PUBLISHES-MODULE-EVICTION` — Restoring a plugin clears its previous modules without evicting unrelated plugins** · group: hermes-runtime-packages · from: `RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES` · seen in code 2026-12-14 (w1214b-private-doors): `agent_runtime/upstream_doors/plugins.py` depends on `hermes_cli.plugins_loader._evict_modules` · architecture: ask upstream for public eviction of one plugin and its children for isolated test runs. Draft under `docs/agent-runtime-harness/upstream-prs/` for the owner to post · done when: upstream's decision is recorded and the checked dependency is retired or explicitly retained · filed 2026-12-14 by w1214b-private-doors · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`FH-UP-PET-ART-PUBLISHES-THE-BLANK-FRAME-TEST` — Pet animation stops at the same blank frame in Hermes and Eternia** · group: hermes-runtime-packages · from: `RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES` · seen in code 2026-12-14 (w1214b-private-doors): `agent_runtime/upstream_doors/pet_art.py` depends on `agent.pet.render._frame_is_blank` · architecture: ask upstream for a public blank-frame predicate using the renderer's alpha threshold for every physical sheet row. Draft under `docs/agent-runtime-harness/upstream-prs/` for the owner to post · done when: upstream's decision is recorded and the checked dependency is retired or explicitly retained · filed 2026-12-14 by w1214b-private-doors · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`FH-UP-THE-TOOL-REGISTRY-PUBLISHES-ITS-REGISTRATION-GENERATION` — Tool discovery can detect registry changes through a public counter on every release** · group: hermes-runtime-packages · from: `RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES` · seen in code 2026-12-14 (w1214b-private-doors): `agent_runtime/upstream_doors/tool_guards.py` depends on `tools.registry.ToolRegistry.generation` · architecture: ask upstream for upstream publication of the fork's existing lock-protected property for equality checks. Keep the release check until the carried property can retire. Draft under `docs/agent-runtime-harness/upstream-prs/` for the owner to post · done when: upstream's decision is recorded and the checked dependency is retired or explicitly retained · filed 2026-12-14 by w1214b-private-doors · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`FH-UP-THE-GATEWAY-PUBLISHES-BUNDLED-PLATFORM-NAMES` — Pairing lists every bundled platform with a stored pairing, even before plugins load** · group: hermes-runtime-packages · from: `RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES` · seen 2026-12-14 in `agent_runtime/upstream_doors/gateway_state.py::scan_bundled_platform_names`: `gateway.config.Platform._scan_bundled_plugin_platforms` supplies fresh canonical directory names to `agent_runtime/store/host_store/secret_files.py::with_slotted_platforms`. A cached list can miss a newly installed platform and a manifest alias is not a storage key · architecture: request a public fresh scan of canonical names with no plugin imports. Preserve the built-in and registered platform paths on installations without bundled plugins. Draft under `docs/agent-runtime-harness/upstream-prs/` for the owner to post · done when: the upstream decision is recorded and an available public replacement passes the pairing test before the private dependency leaves the checked contract · filed 2026-12-14 by w1214p-lastdoors · waits: owner-ruling · DEFERRED 2026-12-14: waits for the owner to open the PR
- **`RT-PKG-A-TURNS-CLOSING-MARKERS-ARE-WORDED-BY-ETERNIA-FROM-THEIR-TYPED-KIND` — A turn that the provider refused, that was interrupted or that hit its wall budget is titled by Eternia from the marker kind and status Hermes sends, so the two stop holding two sets of words for one marker** · group: hermes-runtime-packages · from: `RT-PKG-A-CHATS-TURN-STEPS-ARE-WORDED-BY-ETERNIA-FROM-A-TYPED-STEP-KIND` (left out of that slice; filed 2026-12-20 by Eternia lane w1220g-stepsui on the coordinator's word) · read in code 2026-12-20: `agent_runtime/chats/console/operator_channels/vocabulary.py` `_TERMINAL_TURN_MARKER_PRESENTATION` still sends `display_title` "Provider could not run this request" (provider_refused), "Turn interrupted" (turn_interrupted) and "Wall budget reached" (budget_exhausted), stamped by `history_messages.py` (near :254) · Eternia readers: launcher `packages/agents/eternia_agent_chat/lib/policy/agent_console_conversation_canonical_messages.dart` `_turnInterruptedFlowMessage` (falls back to "Turn interrupted"), `_budgetExhaustedFlowMessage` (falls back to "Wall budget reached") and the generic bubble's title for a provider_refused row (with `agentConsoleFailedTurnNotice` for its body); the decoder `packages/agents/eternia_hermes_adapter/lib/src/snapshot/harness_snapshot_operator_conversations.dart` reads `display_title` for these rows · do: Hermes drops `display_title` from the three markers (kind and status stay); Eternia words provider_refused from its kind as it already does the other two; paired landing, no older-serve fallback · done when: no closing marker carries `display_title`, grep plus one live read of each marker · size: S · DEFERRED 2026-12-20: found mid-task; waits for review · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`
- **`RT-END-CHAT-SENDS-AND-STEERS-MOVE-ONTO-THE-SESSION-AUTHORITYS-VERBS-INSTEAD-OF-A-FORK-QUEUE` — A chat's queued sends and steers live with the session that runs the turn, so no fork file queue, inbox or poller sits around a turn** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1221w-hmcoredel, R10 of the turn-engine check TURN_ENGINE_VS_UPSTREAM) · read 2026-12-21: upstream's busy queue never sees a fork send (the chat-root lease is taken before prompt.submit) and holds text only, merging consecutive texts into one turn, which loses per-message ids, queue_position, per-entry stop and idempotency; session.steer drops platform_id and metadata (steer_of / steer-next linkage). In-memory fork plan (owner ruling: restart drops queued and steers, wire unchanged): chat_root_send_queue API over serve-scoped memory (no new process global), runner on wake only, steer straight to the live agent, boot requeue gone; the one-shot CLI steer and the no-serve CLI busy send stop working cross-process · files: mission_chat_steer, chat_root_send_queue, chat_root_send_runner, send_runner_wake, chat_send_queue slice, leftover_steer ledger, boot_sweeps._requeue_dead_turn_steers · done when: no queue or steer files, no poll thread, runtime.chat.steer and the queued answer keep their shape · size: L · filed 2026-12-21 by w1221w-hmcoredel · waits: owner-ruling · DEFERRED 2026-12-21: held by the owner — waits on the upstream Desktop front door spike (_w1217a/CHAT_FRONT_DOOR_ROUTES.md route D); if it passes, sends and steers move onto the session authority's verbs instead of a fork queue
- **`RT-END-THE-RUN-BUDGET-LEDGER-IS-DERIVED-ON-READ-WITH-ITS-BLOCK-SHAPE-KEPT` — A turn's run-budget block is built when it is read from what the turn recorded, so no fork ledger object rides the turn** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1221w-hmcoredel, R7 of the turn-engine check, rewritten) · read 2026-12-21: upstream run_budget_seconds enforces nothing (an 80% wrap-up notice in conversation_loop._maybe_inject_run_budget_wrapup and wait caps); turn_finalizer's budget_exhausted is the iteration budget, so the fork's wall checkpoint (lands_turn), tool-boundary gate, reserve math and hard wall stay fork-only; the cut is RunBudgetLedger/RunBudgetEntry in chat_turn/engine/run_budget.py replaced by one pure builder over the record (limits, elapsed, api_call_count, usage, budget_trigger), about -200 net · risks: (1) read_search counts and the checkpoint's remaining_at_checkpoint_seconds / iterations_reclaimed are not on the record, so they must stay persisted; (2) Eternia's harness_run_budget.dart and its golden tests pin the block's exact keys and enums · keep: --qa-checkpoint-after-seconds (no Dart sender, but the QA live scripts use it; the QA override delete planned after landing C must keep it or check those scripts first), checkpoint_summary, wall_budget, budget_exhausted · done when: no ledger object, the block reads identically, tests green · size: M · filed 2026-12-21 by w1221w-hmcoredel · waits: owner-ruling · DEFERRED 2026-12-21: a fresh lane after landing C
- **`RT-END-A-CHATS-OWN-QUEUED-MESSAGES-CAN-RUN-AS-SEPARATE-TURNS-HELD-ABOVE-UPSTREAMS-QUEUE` — When wanted, a chat's queued messages run one turn each, held by the fork plugin and submitted on turn end, so upstream never merges them** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (owner 2026-12-22 in the coordinator session: "file that as a deferred row for later", on keeping a real one-turn-per-message queue) · context: under the front-door switch (_w1217a/FRONT_DOOR_DESIGN.md, FRONT_DOOR_RULINGS.md) the person's own queued messages merge into one turn as upstream does (owner ruled "auto dynamic steering, fast and better UX"); automation keeps its own author ids · plan: the eternia-harness plugin holds the per-chat queue on the authority side and submits the next message from the turn-end hook (`on_session_prompt_settled`, the same hook the agent-to-agent round trip uses), so it survives Eternia closing and the phone killing the app; per-chat setting or per message kind; no upstream line edits · done when: with the setting on, three messages sent during a running turn run as three turns in order, Stop and Edit (cancel + resend) still work per row, and a kill -9 resolves as unknown without resending · size: M · filed 2026-12-22 by coordinator · waits: owner-ruling · DEFERRED 2026-12-22: after the front-door cut-over, only if the owner wants it

## Tasks — 2026-11-09 (owner: every row belongs to a task; plan QUEUE_TASKS_AND_SUBTASKS)

- **`TASK-HERMES-TEST-ISOLATION` — Agent engine tests: a run never hangs, leaks onto your machine or breaks on Windows** · task: hermes-test-isolation · 2 subtasks on 2026-11-16 (2 deferred; w1115e-ts closed FH-SEAL-LEFTOVER-THREADS-AND-CHILDREN DONE 3c2769a425); was "3 subtasks on 2026-11-16 (2 deferred, 1 ready: `FH-SEAL-LEFTOVER-THREADS-AND-CHILDREN`, scoped to its four leakers by review w1115e.18)" · review w1118a.66: passed `FH-FU-THE-SLOT-SETUP-SHELL-TESTS-FAIL-ON-WINDOWS` (READY, REQUIRES windows, test-only) · READY 2026-12-14 · waits: `FORK-LANE-HOMES-REAL-PATH` · reopened 2026-11-15 (w1115e-h8): its DEFERRED status was stale — FH-REKEY-CENSUS-BRAIN-WORKTREE-RED-ON-WINDOWS (READY 2026-11-13) and FH-AGENT-TESTS-READ-THE-REAL-INSTALL-FACTS (READY, reviewed w1115e.5) are open under it · reopened 2026-11-12: owner — deferred-task review, batch 1: "Yes, as recommended" — five of its rows are ready, two of them Windows test failures · was dEFERRED 2026-11-10: every subtask is deferred · unblocked 2026-11-10: owner deferral triage ("rest of the triage is good") reopened `RT-WRITING-COMMAND-HOME-SKELETON`; 9 deferred rows archived · handoff 2026-11-09: w1109a-hm-iso closed FH-LIVE-GUARD-PATH-READ-AS-SPAWN (3e0292cfe4) and FH-WORK-STORE-FIXTURE-LOST-IN-ONE-PROCESS (147d9316f6, a pytest 9.1 Dir-node conftest bug fenced by regrouping args); the two READY rows left (RT-WINDOWS-BASELINE-REGRESSIONS, FH-PYTEST-HOME-BIN-LEAKS-INTO-USER-PATH) need a Windows box, their rows carry the steps · handoff 2026-11-10 (w1110a-org): recounted — `FORK-BUNDLE-PROFILES-SDK-PACK-TEST-HANGS` (READY, filed today) was uncounted, and `FORK-NEMO-PYD-OLD-DELETE` (delete the retired shared test venv) moved in from embedded-hermes · handoff 2026-11-10 (w1110b-hm): closed FORK-BUNDLE-PROFILES-SDK-PACK-TEST-HANGS (137f34928f: nothing waited, a CPU-bound closure walk that re-parsed every installed METADATA per walk; memoized, reproduced timeout at a 1/16 core share now passes); READY left: FH-GUARD-PROBE-SCAN-RED-WINDOWS (a Windows box) · handoff 2026-11-10 (w1110d-hm2): closed RT-WRITING-COMMAND-HOME-SKELETON (2a10c0de0c: the control's SOUL.md expectation was stale on a box whose git reads no checkout identity; qualified both ways); no READY subtask left — every remaining subtask is DEFERRED · handoff 2026-11-12 (w1112a-hmtests): closed FH-WORK-WRITER-TZSET-WINDOWS-RED (f36529afb51: the day zone is injectable, no tzset) and FH-GROUP-COMPUTE-QUESTION-RED-WINDOWS (cdedd83a44b: a room view no longer waits on a member dispatch in flight); FH-MAIN-RED-SPAWN-FENCE-TOOL-NOT-ARGV0, FH-MAIN-RED-SILENT-PACKAGE-PATCHES-THREE and FH-MAIN-RED-SAFE-MODE-TIMEOUT were stale, closed on 366fc0773d, 71d93d0079 and f562dfe61c; no READY subtask left, claim released · reopened 2026-11-13 (w1112b-hm5): FH-MAIN-RED-COMMAND-DISCOVERY-SERVE-GUARD (READY) moved in from TASK-UPSTREAM-LOAD-FLAKES (review batch 6 §0) · handoff 2026-11-13 (w1112b-hm6): closed FH-MAIN-RED-COMMAND-DISCOVERY-SERVE-GUARD (5e33173642: the guard admits a `serve --isolated` whose HERMES_HOME and HOME are both re-homed; the discovery test passes, its strict xfail dropped); no READY subtask left, claim released · handoff 2026-11-16 (w1115e-fh): reopened: its DEFERRED was stale — FH-CHILD-STARTUP-FINDER-AND-SPAWN-STAND-INS-RECURSE (READY, reviewed w1115e.31) is open under it; 3 subtasks (1 ready, 2 deferred) · handoff 2026-11-16 (w1115e-fh): closed FH-CHILD-STARTUP-FINDER-AND-SPAWN-STAND-INS-RECURSE DONE e85721d9f1; 2 subtasks left, both deferred · triage 2026-11-19 (w1118a-triH): owner said "do all the deffered too actually see if it should be archived, its stale and should be archived or we should undefer it" — closed `FORK-P0-VALIDATED-SUITE-FROZE` as stale (ADR 0016 retired the whole-tree run that froze; the 2026-10-16 whole-tree gate and the 2026-10-17 every-file-alone pass ran its four files after the freeze) and `FH-WORK-ROW-SCRIPT-FOUR-REDS-ON-MAIN` as churn ("check for churn too"; a red on main is not a row); 1 subtask left, `FORK-LANE-HOMES-REAL-PATH`, kept deferred for the owner's workstation sitting; the task stays DEFERRED, waiting on it alone · handoff 2026-12-14 (w1214g-green): Windows slot setup (4a2db8a573c) and personal board cleanup (bb6c2a0eb89) are DONE. The November deferral count is stale. Six other checks remain READY and the workstation home-path check remains deferred.
- **`TASK-PREPUSH` — Agent engine checks: pre-push, CI and the full suite run fast and alike on every machine** · task: prepush · after review w1118a.84 2026-11-21: passed `FH-PREPUSH-TOUCHED-RAN-60-S-ON-SIXTEEN-CONFIG-AND-PROVIDER-TEST-FILES` narrowed (re-time two whole-fork walk files first, budget not raised; folds lane w1118a-tree's 66.9 s snapshot-fence sighting) and set this task READY, as review w1118a.27 D2 did under the owner's 2026-11-19 ruling: a task with a reviewed READY subtask is READY; one subtask more than the counts that follow · after review w1118a.83 2026-11-21: passed `FH-PREPUSH-TOUCHED-RAN-OVER-ITS-60-S-ON-THE-PHONE-WHEEL-SESSION-TEST` as a repeat of archived `FH-PREPUSH-TOUCHED-OVER-BUDGET-ON-THE-EMBEDDED-PHONE-SESSION-FILE` (READY XS: re-time first, budget not raised); one subtask more than the counts that follow · review w1118a.34: `FH-PREPUSH-TOUCHED-KILLS-THE-REAL-CLOSURE-BUNDLE-TESTS` (filed by w1118a-hbundle) triaged out as churn and DEFERRED for the owner; the task stays DEFERRED · 1 subtask open on 2026-11-16 (`FH-CI-MAIN-LARGE-RUNNER-QUEUE`, DEFERRED; w1115e-q4 closed `FH-PREPUSH-DOC-CITE-OVER-BUDGET-UNDER-LOAD` as churn, owner 2026-11-16 "sounds good" on review w1115e.19; w1115e-rr2 closed FORK-PR-RUN-TESTS-PARALLEL into FH-UPSTREAM-PRS-REBASE-V0231; earlier: w1114a-hfix2 closed `TOOL-FIVE-TESTS-UNWIND-THE-TEST-SANDBOX` and `FH-PREPUSH-DOC-CITE-REDS-UNDER-LOAD`, w1114a-hprepush closed `FH-PREPUSH-SKIPS-NAME-CENSUS-ON-PYTHON-CHANGE`; the 5 ready all need an idle Windows box) · w1118a-hfh2 closed the overrun-line subtask (9dc3831ac4: the line names a live row or this task, never a retired ID); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.26 D2: set the task READY; why: a task with a reviewed READY subtask is READY by the grammar, and this changes only the task's line, not the owner's deferral of the CI row; rejected: leaving it DEFERRED, which hides a takeable subtask · was deferred 2026-11-16 while its one open subtask was the owner-deferred CI row · reviewed 2026-11-19 w1118a.26 · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hfh2: back to DEFERRED once its READY subtask closed; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · w1118a-hfh3 closed the pushed-lane-branch close subtask (53b51dd55d: a row op lands on main and both close guards check origin/main); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.27 D2: set the task READY; why: it now holds a reviewed READY subtask, and only the task line changes; rejected: a new task for one row (a new task needs two subtasks) and leaving it DEFERRED · was deferred 2026-11-19 by w1118a-hfh2 when its overrun-line subtask closed · reviewed 2026-11-19 w1118a.27 · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hfh3: back to DEFERRED once its READY subtask closed, as w1118a-hfh2 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · waits: `FH-CI-MAIN-LARGE-RUNNER-QUEUE` · review w1118a.62: passed `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE`; closed DESKTOP-QJ7DDV2's two loaded-box overrun rows under the owner's rule that a slow push check is recorded as owed, not a row; two subtasks fewer than the counts that follow · RULED 2026-11-20: owner said "sure make sure it not churn first" (asked whether to reopen this task for `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE` alone) — coordinator churn check: not churn, it restores the recorded proof that the agent-create security backstop is tested (a correctness gain, size S); `FH-CI-MAIN-LARGE-RUNNER-QUEUE` stays the owner's deferral · was READY 2026-11-20 for that row · w1118a-hrt3 closed `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE` DONE b8a965170a (hh13 targets `service_backstop(self.caller, method=self.METHOD)`, seen red under its mutation; landed 70ef963fbf); one subtask fewer than the counts that follow · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hrt3: back to DEFERRED once its READY subtask closed, as w1118a-hfh2 and w1118a-hfh3 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · review w1118a.63: filed and passed `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` (D1, READY); closed `FH-PREPUSH-TOUCHED-OVERRAN-WITH-44-NAMED-TEST-FILES` under the owner's rule that a slow push check is recorded as owed (D4) · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.63: the task READY again, since a reviewed READY subtask makes it so (review w1118a.26 D2) · RULED 2026-11-20: owner said "go as reccomended" (keep TASK-PREPUSH open for FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR only) · handoff 2026-11-20 (w1118a-hprep): was READY 2026-11-20 for `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` (review w1118a.63 D1) · w1118a-hprep closed `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` DONE 95cb5eba4f (the eight claims re-anchored and each seen KILLED by its own test; prepush runs the anchor test in the touched lane when the registry or a claimed file changes, 2.4 s there); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hprep: back to DEFERRED once its READY subtask closed, as w1118a-hfh2, w1118a-hfh3 and w1118a-hrt3 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · handoff 2026-11-22 (wave-start sweep w1122b-sweep): closed the gates hang-guard row as churn on the owner's 2026-11-15 call (iii) precedent and filed the design question `FH-A-PUSH-CHECK-THAT-RUNS-LONG-ON-A-BUSY-BOX-ASKS-FOR-NO-QUEUE-ROW` (DECISION): prepush's own overrun line asks for a new row under this task for every overrun, and since 2026-11-15 eleven such rows were closed as churn by the owner or by reviews on his precedent; open now: that DECISION, `FH-CI-MAIN-LARGE-RUNNER-QUEUE` and `FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT` (both DEFERRED, the owner's) · DEFERRED 2026-11-22: owner — its open subtasks FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT are both the owner's deferrals · RULED 2026-11-21: owner — "yea lets do it" (asked whether to wake TASK-PREPUSH so its push-time rows can run); FH-CI-MAIN-LARGE-RUNNER-QUEUE stays DEFERRED as launch-v1 work (owner 2026-11-19) · handoff 2026-11-10: w1110c-hmprepush closed LINE-ENDINGS-MEMO-RED-WINDOWS (7b3e61beeac) and cut the Windows gates step 98 s red -> 32 s (9d87a13109c) and made heavy files shard on Windows (60cb78a0020); the 4 READY rows left are measurement work for an idle Windows box: GATES-OVER-BUDGET (start-up cost, not a gate), TOUCHED-NAMED-HEAVY-OVER-BUDGET (one 36 s room test), and the new PREPUSH-SH-TEST-SLOW-WINDOWS and DOC-CITE-OVER-BUDGET · handoff 2026-11-10 (w1110c-hm2): closed HELPER-NAME-ANSWER-TWO-OWNERS (ca01c1e694e) and DOC-CITE-OVER-BUDGET (23b58f843ce, a suffix index; idle 1.9 -> 1.5 s), refuted PREPUSH-SH-TEST-SLOW-WINDOWS (designed waits, already sharded by 60cb78a0020), cut the row guard 3.75 -> 1.63 s toward GATES-OVER-BUDGET (92d119a3f68; gates 16.2 s at load 3, still over its 10 s budget on Windows start-up), filed CENSUS-OVER-BUDGET (36.3 s at load 14); READY left: GATES-OVER-BUDGET and CENSUS-OVER-BUDGET (need an idle Windows box, load < 2), TOUCHED-NAMED-HEAVY-OVER-BUDGET (untouched: speed the 36 s twelve-member room test) · handoff 2026-11-10 (w1110c-hm3): closed TOUCHED-NAMED-HEAVY-OVER-BUDGET (5cd83a166db: twelve-member test 35-38 s -> 23-25 s at CPU ~95 %) and verified WINDOWS-EOL-COLD-ARGV cold (e40ba3032b); filed EOL-GATE-COLD-TIMEOUT; READY left need an idle Windows box: GATES-OVER-BUDGET, CENSUS-OVER-BUDGET, WORK-V1-CLAIM-GATES-WINDOWS-BUDGET, plus EOL-GATE-COLD-TIMEOUT · handoff 2026-11-10 round 2 (w1110c-hm3, box at CPU 100 %): 8 -> 5 python starts before the first test (60ae94b5331) and imports found once per tree (11e28051026, no measured win); prepush on 11e28051026 still kills gates at 22.0 s (load 101) — the rest waits on `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` (owner decision) and idle-box readings; filed `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP`; touched step 85.3 s (load 64) and 68.5 s (load 61) here, all `tests/agent_runtime/test_discussion_runtime.py` (41-59 s alone) — belongs on w1110c-hmssh's `FH-PREPUSH-TOUCHED-OVER-BUDGET` once it lands; claim released · handoff 2026-11-10 (w1110c-hm3b): `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` ruled fork-side and worked — the bundled runner's leftovers scan 37.5 s -> 3 s (ab80b93d269); the gates stay per-file until the bundled runner has a small-run path (~20 s of landing-gate work); claim released · handoff 2026-11-10 round 2 (w1110c-hm3b): closed `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` (171b40979aa) — the gates run as bundles via `run_tests_bundled.sh --small`, 17.7-19.5 s vs 22.7-25.9 s per-file at CPU 80-93 %, still over the 10 s gates budget (`FH-PREPUSH-GATES-OVER-BUDGET`); claim released · handoff 2026-11-11 (w1110d-hmprepush, Linux): closed LINUX-BOX-NO-NODE-UPSTREAM-REDS, LINUX-BOX-NO-RIPGREP-SEARCH-REDS and LINUX-SOURCE-UPDATE-FILES-RED-ON-MAIN (57b6119257: host-tool reds skip by id-mark, update_finish's agent_runtime reds strict-xfail); EOL-GATE-COLD-TIMEOUT fixed for a cold memo (c929a655bd, cold fixture 7.5-9.5 s -> 3.9 s here), Windows cold run owed; the 5 READY rows left all need an idle Windows box (REQUIRES windows), with Linux readings on CENSUS (profile), GATES (Linux also overran at load 28), WORK-V1-CLAIM and TOUCHED · triage 2026-11-19 (w1118a-triH): owner said "check for churn too" — closed `FH-PREPUSH-TOUCHED-KILLS-THE-REAL-CLOSURE-BUNDLE-TESTS` and `FH-DUPLICATE-LITERAL-GATE-RED-ON-THE-GIT-PORT` as churn; `FH-CI-MAIN-LARGE-RUNNER-QUEUE` kept deferred as launch-v1 work (owner "the launch v1 tasks should remain deffered imho"); the task stays DEFERRED on it · handoff 2026-11-20 (w1118a-fulltime-hm): w1118a-fulltime-hm closed FH-DAILY-RUN-TIMES-EVERY-TEST (5abc9af657: the daily run times every test); back to DEFERRED on FH-CI-MAIN-LARGE-RUNNER-QUEUE · handoff 2026-11-21 (w1118a-retime): w1118a-retime closed FH-PREPUSH-TOUCHED-RAN-OVER-ITS-60-S-ON-THE-PHONE-WHEEL-SESSION-TEST REFUTED (f47d9c5540): one attempt of the file is 41.3 s, inside 60 s; the 81.9 s overrun is the [phone] red on main doubled by the runner's flake retry; its mention above (passed at review w1118a.83) is history; the open subtask is FH-CI-MAIN-LARGE-RUNNER-QUEUE, DEFERRED, the owner's · handoff 2026-11-21 (w1118a-retime): RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-retime: back to DEFERRED once its READY subtask closed; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, a task with no takeable subtask · handoff 2026-11-21 (w1118a-hsmall): w1118a-hsmall closed FH-PREPUSH-TOUCHED-RAN-60-S-ON-SIXTEEN-CONFIG-AND-PROVIDER-TEST-FILES DONE b82cc57195: the snapshot fence freezes its kept trees, cutting the file from 71 s to 20 s; the import-layer walk takes 26 s when the box is quiet, so its overrun was load; one subtask fewer than the counts on this line · handoff 2026-11-22 (w1118a-blob): w1118a-blob closed FH-THE-BLOB-SIZE-GUARD-ACCEPTS-THE-COMMITTED-MATCHER-WHEELS DONE b0217eb52b: prepush gains a blob-size step (scripts/ci/fork_blob_size.py, 0.2 s, work ceiling 1) and fork-gates.yml a blob-size job; one subtask fewer than the counts on this line; open then: the gates hang-guard row READY (closed 2026-11-22 as churn by w1122b-sweep), FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT DEFERRED · handoff 2026-11-22 (w1122b-hmorigin): closed FH-A-PUSH-CHECK-THAT-RUNS-LONG-ON-A-BUSY-BOX-ASKS-FOR-NO-QUEUE-ROW DONE 0857356485 (landed 3554305b87): prepush's overrun line asks for no queue row for a step that only ran long; the one statement is Eternia docs/agent_context/PRE_PUSH_LANES.md's first rule, which hermes CLAUDE.md points at; its mentions above are history; open now: FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT, both DEFERRED, the owner's
- **`TASK-UPSTREAM-FOOTPRINT-LEDGER` — Agent engine: carry as little as possible on top of upstream, fixing bugs where they live** · task: upstream-footprint-ledger · 2 subtasks on 2026-11-15 (2 deferred: FH-UPSTREAM-PRS-REBASE-V0231 now holds the 22 held-PR rows folded by w1115e-rr2, RT-RECHECK-AFTER-THE-PRE-LAUNCH-HERMES-UPDATE the 33 re-checks after the update) · RULED 2026-12-03 (owner, "all recs are good", lane w1127m-hmfoot's four): (1) the drop slices land on the release-merge branch once it is green, so `main` takes one fast-forward with the ledger already lowered; (2) take upstream's skip-and-warn for a foreign-Python generation in `cron/worker_bootstrap.py` in place of the fork's refusal; (3) the fork's RPC methods move into a fork-owned contract file so the generated `gateway-contract.*` files return to upstream bytes, as its own plan after the seams package; (4) PR #124193 is closed once its credential-selection slice lands (owner approves the close; no comment without asking) · LIVE CHECK 2026-12-04 w1127m-hmlive (the archived FH-FOOT rows' live lines, owed until the primary fast-forward; YOURS = Eternia QA Debug build of origin/main `090fcabf0be` on the hermes primary 7fda3bf000, profile `stagec-smoke-2`, account `stagec-smoke`, staging, Linux Xvfb :251; pictures in Eternia tree qa-hmgone `_lane_logs/hmlive/live/`): `FH-FOOT-PLUGIN-HOME-KEY-IS-UPSTREAMS` done — the first chat turn after launch (fake model) answered inside 3 s of the send, not slower (a look, h4_t3s); `FH-FOOT-CREDENTIAL-PICK-OVERRIDES-UPSTREAMS-SELECTION` done — a pooled-provider chat: Base on Claude Fable 5.2 through the machine pool's Anthropic Account answered a real-model turn (h7_pooled_turn); left: `FH-FOOT-NOUS-LOGIN-URL-CHECK-IS-UPSTREAMS`'s Nous sign-in in Eternia Settings — Settings › Eternia Harness › Nous Portal runs `hermes portal` in a real terminal and needs a Nous account approved in a browser, which no lane may do; filed as `RT-FU-THE-NOUS-SIGN-INS-ARE-READ-LIVE-ON-THE-OWNERS-MACHINE` · READY 2026-12-03: 4 subtasks (1 needs plan, 1 ready from 2026-11-23, 2 deferred; the six FH-FOOT drop rows closed on merge/upstream-v0.23.6 by w1127m-hmrelease) · handoff 2026-12-03 (w1127m-hmfoot): the owner's "on upstream merge, we should try to reduce our code foot print" — its plan is cited on the `FH-FOOT-…` rows; census 234 files / +4,804 / −1,017 (218 production); against v0.23.6 upstream shipped or fixed only 2 S + 4 F + 2 H of 234 (no new plugin hook or reader lets a hook/carry row leave its file), so the merge re-seats ~40 edits and the seven `FH-FOOT-…` rows below drop about 8 files / 3% of lines (guessed); overtaken PRs: #125264 by #155424, most of #121642 by #155411, #124210's stdio `HERMES_HOME` part by #148129, and #124193 is served by upstream's `credential_pool_selection` override; the rows wait for a review batch and run after the release merge carried by `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` is green · was READY 2026-11-23: w1123o-forkledger filed `FH-UPSTREAM-FILE-LINE-COUNTS-UPDATED-IN-THE-SAME-COMMIT` READY on the owner's 2026-11-23 word; 3 subtasks (1 ready, 2 deferred) · was DEFERRED 2026-11-15: every subtask was deferred — the PR rebases wait on the owner (2026-11-12 "no force-push for now"), the re-checks on the pre-launch hermes update · unblocked 2026-11-15: `FORK-HERMES-GH-AUTH-STATUS` closed by the owner · handoff 2026-11-09: FH-UP-FP-FIXTURE-LAGS-MAIN filed READY by w1109a-hm-2 · handoff 2026-11-10 (hm-release): the v0.23.1 release merge (branch `merge/upstream-v0.23.1`) closed four upstream-settled rows and refuted UP-TOOL-REQUEST-MIDDLEWARE-ORIGINAL-ARGS; filed eleven READY rows (the stale sync-gate script, footprint moves the merge measured, main reds it met, the PR rebase list) and two owner decisions · handoff 2026-11-10 (w1110d-foot): footprint 241 files / 1,024 deleted lines → 234 / 905; ready left: FH-UPSTREAM-PRS-REBASE-V0231 (all 22 branches conflict on upstream/main: one rebase lane per PR) and FH-FOOTPRINT-FORK-TEST-HUNKS-OUT (three test files, each needing a door or a sibling); blocked: two owner decisions (FH-FOOTPRINT-PROVIDER-UA-LAZY, FH-HARNESS-CORE-BROWSER-AFTER-V0231) and FORK-HERMES-GH-AUTH-STATUS (upstream issue) · handoff 2026-11-10 (w1110d-foot, round 2): owner ruled both decisions (go with recommended) and both landed (UA rebind aee036c873, browser-use in harness_core d572176d5c); FH-FOOTPRINT-FORK-TEST-HUNKS-OUT done (2f4fdc47f4: drain id mark, tombstone fork copy, doctor helpers + test_doctor at upstream bytes); footprint now 224 files / 871 deleted lines; ready left: FH-UPSTREAM-PRS-REBASE-V0231 (upstream-facing PR branch rebases: held for the owner) (FH-FORK-MARKS-WINDOWS-SKIPS-SEEN closed DONE 2026-11-12 on Windows, lane w1112a-hmwork); blocked: FORK-HERMES-GH-AUTH-STATUS (upstream issue) · handoff 2026-11-11 (w1110d-uprebase): FH-UPSTREAM-PRS-REBASE-V0231 BLOCKED on an owner decision — 18 of 22 PR branches rebased onto v0.23.1 locally and green, push commands for the owner in the wave folder; #128649 and #124190 need work, #125263 split and #128841 close recommended; ready left: FH-FORK-MARKS-WINDOWS-SKIPS-SEEN (needs a Windows run) · triage 2026-11-19 (w1118a-triH): owner said "do all the deffered too actually see if it should be archived, its stale and should be archived or we should undefer it" — both subtasks kept deferred: `FH-UPSTREAM-PRS-REBASE-V0231` holds the owner's "no force-push for now" / "pr branches should remain idle", and `RT-RECHECK-AFTER-THE-PRE-LAUNCH-HERMES-UPDATE` is launch-v1 work (owner "the launch v1 tasks should remain deffered imho"); nothing archived · handoff 2026-12-14 (w1214a-chat-store): The release dependency for storage and tool imports is complete at ad799a394e3 with no upstream edits. The install-state borrowing design question remains open.

## Design-fix tasks — 2026-11-15 (review batch w1115e.9, B59; filed by lane w1115e-dfile)


## Design-fix tasks — 2026-11-15 (review batch w1115e.8, B58; filed by lane w1115e-dfile)


## Filed on arrival — 2026-11-24 (lane w1124b-hermespush)


## Filed on arrival — 2026-11-23 (lane w1123o-forkledger)

- **`FH-UPSTREAM-FILE-LINE-COUNTS-UPDATED-IN-THE-SAME-COMMIT` — Every upstream file the fork changes shows its true changed line count, updated in the same commit that changes the file** · group: upstream-footprint-ledger · from: owner 2026-11-23 ("yes file it and file line counts should be done as soon as they are added not seperate rows"), on lane w1123o-forkledger's fork-ledger read · RULED 2026-11-23: owner — reverses the 2026-11-09 closure of `FH-UPSTREAM-LEDGER-NUMBERS-STALE` ("Bookkeeping ratchet with no user value", `80 — Archive/Queues/fork-hygiene-queue-2026-11.md`); per-file counts are now kept true · seen 2026-11-23 by w1123o-forkledger, measured `git diff --numstat --no-renames 3b42157858 origin/main` (fork d4ad5bec89): the file set and the fixture totals match (228 files, 878 deleted lines, 1 heavy), but `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md` under-counts added lines on 7 rows and no check compares per-file numbers: `uv.lock` 28 (measured 85), `hermes_cli/_subprocess_compat.py` 2 (28), `pyproject.toml` 97 (104), `agent/conversation_loop.py` 76 (81), `agent/prompt_builder.py` 33 (35), `agent/turn_api_error.py` 8 (10), `hermes_cli/backup.py` 3 (5); added lines are not ratcheted (`tests/fixtures/upstream_footprint.json` holds files, deleted_lines and heavy only) · rule: a commit that edits an upstream-owned file updates that file's ledger row (added and deleted) in the same commit — no catch-up rows, so the check runs on every commit or prepush (`tests/scripts/test_upstream_footprint.py` in the touched lane when an upstream path or the ledger changes), never as a periodic sweep · architecture: `scripts/upstream_footprint.py` and `tests/scripts/test_upstream_footprint.py` only (fork-owned); no upstream file · done when: the footprint test compares every ledger row's added/deleted with the measured diff against the merge base and fails on any mismatch (red recorded with one row's count changed); added lines are held from rising the way deleted lines are (fixture field plus owner-ruling reason on a raise); the 7 rows above are corrected; the rule is written where hermes `CLAUDE.md` and `Harness_Brain/50 — Agent Handoffs/Merging upstream.md` point to it · size S · READY 2026-11-23


## Filed on arrival — 2026-11-21 (lane w1118a-bundle)


## Owner request — 2026-11-08 (hermes prepush: a tight cap, an overrun report, fast)


## Filed on arrival — 2026-11-20 (lane rt-never-ran-field)


## Filed on arrival — 2026-11-20 (lane rt-chat-rebind)


## Filed on arrival — 2026-11-19 (lane bundled-facts)


## Filed on arrival — 2026-11-19 (lane bundled-realm)


## Filed on arrival — 2026-11-16 (lane w1115e-fh3: what the hermes test seal reported)


## Filed on arrival — 2026-11-15 (lane w1115e-rr2)


## Filed on arrival — 2026-11-15 (lane w1115r-h3)

## Filed on arrival — 2026-11-15 (lane w1115r-h2)

## Filed on arrival — 2026-11-15 (lane w1115k-hlens: the end-of-lane run of the Lens recipe rows)


## Filed on arrival — 2026-11-13 (lane w1113-slotclonehome)


## Filed on arrival — 2026-11-12 (lane w1112b-hm3: review batch w1112b-4 §6)


## Filed on arrival — 2026-11-12 (lane w1112b-hm-speed: running the tests beside `RT-HARNESS-PARSER-PLUGIN-LOAD-TWICE`)


## Filed on arrival — 2026-11-12 (lane w1112a-hmscan)


## Filed on arrival — 2026-11-12 (lane w1112a-hmwork)


## Filed on arrival — 2026-11-10 (lane w1110c-hm3)


## Filed on arrival — 2026-11-09 (lane w1109a-hm-2)


## Filed on arrival — 2026-11-09 (lane w1109a-hm-iso)


## Filed on arrival — 2026-11-09 (stale-headers lane)


## Filed on arrival — 2026-11-08 (lane w1108c-hm-reds-upstream)


## Filed on arrival — 2026-11-08 (lane w1108a-hm-reds)


## Filed on arrival — 2026-11-08 (lane w1108a-land-hm)


## Filed on arrival — 2026-11-06 (lane w1106b-hm)


## Filed on arrival — 2026-11-06 (lane w1106a-hm)


## Filed on arrival — 2026-11-05 (lane w1105h-hm)


## Filed on arrival — 2026-11-02 (appearance acceptance)


## Filed on arrival — 2026-11-02 (landing w1101e, hermes)


## Filed on arrival — 2026-11-01 (profile artwork qualification)


## Filed on arrival — 2026-10-30 (owner: push checks hang)


## Filed on arrival — 2026-10-29 (land w1029a-h)


## Filed on arrival — 2026-10-29 (lane w1029a-h-fork)


## Filed on arrival — 2026-10-27 (lane w1027k-plan-misc, launcher)


## Filed on arrival — 2026-10-27 (lane w1027j-h-tri-b, planned/ triage)


## Filed on arrival — 2026-10-27 (lane w1027i-h-fork)


## Filed on arrival — 2026-10-27 (lane w1027h-h-reds)


## Filed on arrival — 2026-10-27 (lane w1027a-h-fork)


## Filed on arrival — 2026-10-26 (lane w1026c-h-rt-b)


## Filed on arrival — 2026-10-26 (lane w1026c-h-fork)


## Filed on arrival — 2026-10-26 (lane poller-requeue)


## Filed on arrival — 2026-10-26 (next-prompt implementation)






















## Filed on arrival — 2026-10-25 (lane w1025a-hermes)


## Filed on arrival — 2026-10-22 (release merge rel-v0224)


## Filed on arrival — 2026-10-22 (land w1022d)


## Filed on arrival — 2026-10-22 (land w1022a)


## Filed on arrival — 2026-10-21 (lane w1021h-tooling, branch `w1021h/tooling`)

- **`FH-CI-MAIN-LARGE-RUNNER-QUEUE` — hermes CI on `main` never finishes: upstream's jobs ask for runner labels ArcadiaLabsLLC lacks; run 39494050964 (`79d3fa5754`) queued since 2026-10-20 holds `ci-refs/heads/main`, every later push pending → cancelled; 0 green in the last 200 runs** · group: prepush · fork CI · evidence `306a622a64` (branch `w1021h/tooling`) · RULED 2026-10-22: owner — no larger runners; a fork seam maps upstream's large-runner labels to standard runners through a repository variable whose default is upstream's label · RULED 2026-10-25: owner — zero upstream footprint: one fork-owned workflow on `ubuntu-latest` / `windows-latest` running `scripts/run_tests.sh` over the validated lanes on `main` pushes, then the owner disables upstream's `ci.yaml` for the fork in the repository's Actions settings (one click, after the fork workflow lands); supersedes the 2026-10-22 per-label seam · BUILT 2026-10-25 lane w1025a-hermes: `.github/workflows/fork-gates.yml` job `validated-suite` (ubuntu-latest + windows-latest, the validated scope then `tests/tooling tests/scripts`, push to `main`), pinned by `tests/ci/test_fork_suite_on_standard_runners.py` · DEFERRED 2026-11-09: owner — owner sittings parked for now ("those owner sitting rows should be deffered for now"); the sitting it waits on: in GitHub, ArcadiaLabsLLC/hermes-agent → Actions → "CI" (`ci.yaml`) → Disable workflow, and cancel queued run 39494050964 if it still holds `ci-refs/heads/main`; then read the first `Fork gates` run on `main` for the two `Validated suite` jobs · waits: owner-ruling · RULED 2026-11-19: owner said "the launch v1 tasks should remain deffered imho" — kept deferred as launch-v1 work (CI enablement); read 2026-11-19 with `gh`: run 39494050964 has completed (failure), so it no longer holds `ci-refs/heads/main`, and no Actions run of any workflow has started on ArcadiaLabsLLC/hermes-agent since 2026-11-06 — what is left is the owner's Actions step (disable upstream `CI`, read the first `Fork gates` run) when CI is switched on for launch · RULED 2026-11-22: owner said "yes go as reccomended" — w1122b owner list item 11, option (a): the owner disables upstream's "CI" workflow himself (GitHub → ArcadiaLabsLLC/hermes-agent → Actions → "CI" → Disable workflow; run 39494050964 has already completed); not taken: (b) keep deferred with no step; stays DEFERRED, its `owner-ruling` wait being that owner step, after which a lane reads the first `Fork gates` run on `main`

## Filed on arrival — 2026-10-20 (launcher orchestrator w1020r)


## Filed on arrival — 2026-10-18 (land w4)


## Filed on arrival — 2026-10-16 (landing land-h5, reds proven on `origin/main` `b11585e6424` by `scripts/run_tests.sh` alone)


## Filed on arrival — 2026-10-16 (build lane h-bundle-speed, reds proven on `origin/main` `aba5fec098c`)


## Filed on arrival — 2026-10-16 (build lane h3-runser)


## Filed on arrival — 2026-10-15 (audit lane a1015-hfh)


## Filed on arrival — 2026-10-15 (audit lane a1015-hrt)


## Filed on arrival — 2026-10-15 (lane w1015h-rt-h)


## Filed on arrival — 2026-10-15 (landing land-w1015j-h, reds proven on `origin/main` `88414c8d13e`)


## Filed on arrival — 2026-10-15 (landing land-w1015e, pre-existing reds proven on `origin/main` `ef2a4492272`)


## Filed on arrival — 2026-10-15 (lane w1015b-fh-a)


## Filed on arrival — 2026-10-13 (upstream merge v0.21.7)


## Filed on arrival — 2026-10-09 (final gates)


## Filed on arrival — 2026-10-08 (lane opus-w1-hermes)


## Filed on arrival — 2026-10-08 GenUI qualification


## Filed on arrival — 2026-10-06 (lane console-generated-content)



The repository AS A FORK: upstream sync and the boundary, CI, the suite and its gates, the god-file refactor, this vault. Runtime and Mission Control rows do NOT go here — the hermes half is [[runtime-queue]], the launcher half is `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md`. Rows: one line + a pointer, never a restatement; claim with `**TAKEN <date> <who>**` before starting; a landing deletes its row.

## Filed on arrival — 2026-10-06 (lane h-prereq-window)


## Filed on arrival — 2026-10-05 (owner ask: a usable suite)


## Filed on arrival — 2026-10-05 (lane h-turn1-title)


## Filed on arrival — 2026-10-05 (lane h-turnws, the workstation freeze)

## Filed on arrival — 2026-10-05 (lane h-turnws)


## Filed on arrival — 2026-10-04 (lane hb-a)


## Filed on arrival — 2026-10-03 (resident identity verification)


## Filed on arrival — 2026-10-02 (lane h-rows)


## Filed on arrival — 2026-10-02 (instance foundation)


## Filed on arrival — 2026-10-02 (lane w13-hm, filed by the orchestrator)


## Filed on arrival — 2026-10-02 (lane w10-s7h)


## Filed on arrival — 2026-10-02 (lane w5-fh)


## Filed on arrival — 2026-09-30 (GenUI invocation)


## Filed on arrival — 2026-10-01 (lane w3-turn)


## Filed on arrival — 2026-10-01 (lane w3-perf)


## Release validation — 2026-09-23


**Provider-boundary qualification, October 1:** the existing TLS setup stall and duplicate-name/routing-ladder gate failures were reproduced, not waived; [evidence](../../docs/downstream/provider-access-boundary-2026-10-01.md#qualification). Native provider, plugin and execution checks pass; this does not certify a whole-repository green run.




**Additional evidence for the claimed validated-suite residuals:** 68 gateway/TLS failures reproduce on clean primary with Python 3.13.15; this does not supersede the separate Python 3.12 green receipt. [Comparison](../../docs/downstream/chat-first-group-qualification-2026-09-29.md#baseline-comparison). Filed 2026-09-29 chat-first-groups.








### Filed on arrival — 2026-10-15 (owner screenshot during land-w1015h)


### Filed on arrival — 2026-09-29 (h11-mcp landing)


### Filed on arrival — 2026-09-29 (lane h10-fhrest)


### Filed on arrival — 2026-09-29 (lane h7-phone)


### Filed on arrival — 2026-09-28 (lane w5-hstt)

### Filed on arrival — 2026-09-29 (lane h10b-triage — the three-directory triage, one row per class)


### Filed on arrival — 2026-09-28 (lane w4-hfix2)

### Filed on arrival — 2026-09-27 (Windows console signal safety)


### Filed on arrival — 2026-09-26 (native Hermes qualification)


  EVIDENCE 2026-10-06 console-generated-content: the 895-file fork gate's exact
  115 failure/error nodes in 33 files reproduce on unchanged `5c0f130723`;
  the 35 unique helper/legibility/citation violation lines also match.
  [Receipt and remaining native acceptance](../../docs/downstream/console-generated-content-2026-10-06.md).

### Filed on arrival — 2026-09-26 (lane FIX-TRIAGE, filed by the orchestrator)





## Filed on arrival — 2026-09-30 (Stage 2 G4 landing, filed by the orchestrator)




## Filed on arrival — 2026-09-30 (launcher engine-build diagnosis, filed by the launcher orchestrator)


## Filed on arrival — 2026-09-29 (footprint attribution, filed by the orchestrator)


## Filed on arrival — 2026-09-29 (lane h10-fhrel, filed by the orchestrator)


## Filed on the move — 2026-09-22 (fork rows the launcher queue had carried since 2026-09-02)

Moved verbatim from `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md`; they are about the repository as a fork, not about the surface. Upstream-owned ones are tagged so: never patched here, a marker or an upstream issue.


- The unrun-gate class on hermes `main`: nothing on any push lane runs the full suites, so reds accumulate silently. Two instances measured and FIXED 2026-08-30 (hermes `00fa94dd75` (pre-rewrite)): `tests/scripts/test_run_tests_script.py` (pins now follow `$RUNNER_PATH` and the import-pytest venv probe) and `tests/hermes_cli/test_error_exit_code_producers.py` (`runtime_unavailable` left `_KEPT_UNSPENDABLE` — the gateway lane mints it at five sites). The CLASS is NARROWED 2026-09-02: hermes' push gate now exists (`fc2e16349e` (pre-rewrite) — Lane B runs the validated 4-dir lane on `main` pushes), so what stays open is only the dirs outside that lane, e.g. `tests/scripts`, home of the first instance. Evidence: the misc-batch landing report (hermes `5fa9000b2`), both fixes `00fa94dd75` (pre-rewrite); hermes `AGENTS.md` §Testing. · moved from the launcher queue 2026-09-22 (wave 8 sheet) · READY 2026-10-16
- Hermes's focused suites cannot be trusted under multi-agent load: the named instance is RETIRED by suite-perf Stage 6 — `test_realm_sync.py` now drives `run_harness_in_process` (`tests/agent_runtime/_harness_cli`) and carries no `timeout` at all (verified 2026-09-01). The CLASS survives: an in-test subprocess cap `--timeout` cannot raise is invisible to the runner. Original filing: it timed out at load average ~400 on a command the diff never touched; fifteen failures across two suites on 2026-08-30 were all this class. Either the in-test cap becomes environment-scalable or the wave serializes pytest across agents. Evidence: the misc-batch landing report. **RULED 2026-09-04 evening (operator, recommended answer adopted):** Option 1. There is no scaling helper anywhere today — a repo-wide grep for `HERMES_TEST_SUBPROCESS_TIMEOUT` / `timeout_scale` finds only an unrelated audio test — while 474 test files carry a `timeout=`, so the class is broad and nothing currently absorbs load. Option 2 needs exactly the cross-agent orchestrator the shared-index row above says does not exist, and serializing test runs is a direct tax on the multi-agent workflow this house runs by default. Next: hermes: add the scaled-timeout helper plus its env knob, convert the subprocess caps in the test tree to use it, and add a gate refusing a bare numeric subprocess `timeout=` in `tests/`. · moved from the launcher queue 2026-09-22 (wave 8 sheet) · READY 2026-10-16

## Filed on arrival — 2026-09-24 (lane CARRY2A)



## Filed on arrival — 2026-09-24 (lanes UPPR2, REDS)


### Filed on arrival — 2026-09-29 (lane h12-upnew)


## Filed on arrival — 2026-09-24 (disposition wave)


## Filed on arrival — 2026-09-23 (seam Stage 0 lanes)


## Filed on arrival — 2026-09-21 (upstream sync assessment)


## Filed on arrival — 2026-09-21 (god-file refactor plan)


## Filed on arrival — 2026-09-21 (brain)


## Filed on arrival — 2026-09-24 (lane CARRY2B)


## Filed on arrival — 2026-09-24 (lane REDS2)


## Filed on arrival — 2026-09-24 (lane CARRY3)


## Filed on arrival — 2026-09-24 (lane TESTS)


## Filed on arrival — 2026-09-24 (lane REDS3)


## Filed on arrival — 2026-09-24 (lane CLOSE)


## Filed on arrival — 2026-09-24 (program-end gate on `c7652475cd`)


## Filed on arrival — 2026-09-24 (lane LEDGER-DOCS)



## Filed on arrival — 2026-09-24 (lane DOORS-A)


## Filed on arrival — 2026-09-24 (lane W0)


## Filed on arrival — 2026-09-24 (lane MERGE)


## Filed on arrival — 2026-09-24 (lane H1)
## Filed on arrival — 2026-09-25 (lane R4)


## Filed on arrival — 2026-09-25 (lane S2B)


## Filed on arrival — 2026-09-25 (lane S2A)


## Filed on arrival — 2026-09-25 (lane 2B-A)


## Filed on arrival — 2026-09-25 (lane Q-DEAD-A)

## Filed on arrival — 2026-09-25 (lane B2)


## Filed on arrival — 2026-09-25 (lane Q-GATES)

## Filed on arrival — 2026-09-25 (lane B3)


## Filed on arrival — 2026-09-30 (lane h13-test)


## Filed on arrival — 2026-09-26 (lane TRIAGE)


## Filed on arrival — 2026-09-26 (lane ACP-DROP, filed by the orchestrator)


## Filed on arrival — 2026-09-25 (program-end suite on `7df3bee189`, filed by the orchestrator)


## Filed on arrival — 2026-09-25 (batch gates on `6bae3f2484`, filed by the orchestrator)


## Filed on arrival — 2026-09-25 (lane LAYERS-DESIGN, filed by the orchestrator)


## Filed on arrival — 2026-09-25 (lane LLAMA-ALIAS, filed by the orchestrator)


## Filed on arrival — 2026-09-25 (lane W3-A)

## Filed on arrival — 2026-09-25 (round-2 gate pass)


## Filed on arrival — 2026-09-25 (lane W3-C)


## Filed on arrival — 2026-09-27 (lane MERGE-0927)

## Filed on arrival — 2026-09-30 (lane h12-upfix)



## Filed on arrival — 2026-10-04 (lane h-qaeff)


## Filed on arrival — 2026-10-05 (lane upstream-PR review replies)


## Filed on arrival — 2026-10-06 (turn-latency session)

- **`FORK-LANE-HOMES-REAL-PATH` — Test and lane homes still land their `bin` on the operator's real user `Path` after the 2026-10-03 PATH fence: 14 of 30 leaked entries were created 2026-10-05 (`stage2-serve-*`, `stage4-gateway-*`, `rb7-identity-flip-*`, `ro9-boot-sweep-*`, `rs7-restart-fence-*`, `p-l-longrun-*`, a lane's `scratchpad/live`); the first one shadowed `hermes` and the operator's `hermes harness observe` died on a deleted interpreter** · group: hermes-test-isolation.design-sweep-d3 · fork hygiene / test isolation · evidence: `[Environment]::GetEnvironmentVariable('Path','User')` read 2026-10-06 00:35, dated by each dir's CreationTime; writers are `hermes_cli/_launchers.py` (user-Path merge) and `windows_env.py`, fence `hermes_cli/_registry_write_fence.py` · lane: find the writer the fence misses (a subprocess outside `install_path_fence`, or a root the fence counts as owned), make the gate a positive test, then a one-time cleanup verb the operator runs · designed in `docs/agent-runtime-harness/planned/design-sweep-d3-2026-10-10.md` § D3.15; stages 1–2 built (`805f8293c9` `4045fa25c8` `811fc986e7`) · DEFERRED 2026-11-09: owner — owner sittings parked for now ("those owner sitting rows should be deffered for now"); the sitting it waits on: on the workstation: stage 0 (Process Monitor on a launcher real-serve sandbox run) and `scripts/prune_user_path.ps1 -Apply` after reading its list; stage 3's -SkipUserPath upstream PR waits with the idle PR branches · waits: owner-ruling

## Filed on arrival — 2026-10-06 (lane h-turn1-conn)


## Filed on arrival — 2026-10-07 (owner: upstream integration jobs)


## Filed on arrival — 2026-10-06 (upstream PR triage)


## Filed on arrival — 2026-10-06 (landing w16)


## Filed on arrival — 2026-10-07 (upstream PR lanes up-drafts / up-door-*)


## Filed on arrival — 2026-10-07 (landing prep/hermes-waves-reviewed)


## Found fixing main's reds — 2026-10-07 (lanes h-red-cli/-runtime/-gates/-inherited)


## Filed by isolated lifecycle fixture — 2026-10-07


## Filed on arrival — 2026-10-08 final GenUI gate


Process-dock product-half recurrence, 2026-10-08 GenUI qualification: `tests/gateway/test_abandoned_turn_process_cleanup.py` times out in `test_timed_out_turn_reaps_only_its_own_job_on_a_shared_container_key`, at `tools/process_registry.py::_release_finished_handles` → `stream.close()`. The candidate full gate and isolated run hang; untouched `7ea1c17366` first passes all 15 tests, then an isolated repeat hangs at the identical site. This is additional evidence for the existing process-dock/upstream-PR row above. No timeout, environment fence or production cleanup code was changed.

## Filed on arrival — 2026-10-08 (release merge v0.21.6)


## Filed on arrival — 2026-10-09 (lane opus-fix-toolsets-refusal)


## Filed on arrival — 2026-10-09 (perf programme close-out sweep)


## Filed on arrival — 2026-10-09 (landing lane land-h-toolvis; red on detached origin/main 440cba12ce, after the upstream v0.21.6 merge)


## Filed on arrival — 2026-10-10 (release merge v0.21.6 reds, branch `fix/v0216-fork-reds`)


## Filed on arrival — 2026-10-10 (chat content integrity)


## Filed on arrival — 2026-10-10 (chat-content boundary qualification)




## Filed on arrival — 2026-10-10 (queue sweep lane-1010, filed by the orchestrator)


## Filed on arrival — 2026-10-10 (fork-fixable sweep lane-1011, filed by the orchestrator)


## Filed on arrival — 2026-10-10 (build batch 1, build-1011-B1..B5, filed by the orchestrator)


## Filed on arrival — 2026-10-10 (fast-gate design, guard fix, build batch 2 C1–C4, filed by the orchestrator)


## Filed on arrival — 2026-10-10 (fast gate FG1, filed by the orchestrator)


## Filed on arrival — 2026-10-11 (fast-gate landing, whole-tree gate, filed by the orchestrator)



## Filed on arrival — 2026-10-11 (Console history final qualification)







## Filed on arrival — 2026-10-13 shutdown-test repair




## Filed on arrival — 2026-10-15 (land-w1015b)


## Filed on arrival — 2026-10-15 (owner: "testing commands should be optimised")


## Filed on arrival — 2026-10-15 (lane w1015h-fh-h)


## Filed on arrival — 2026-10-15 (upstream PR sync lanes up-sync-1015-*)


## Filed on arrival — 2026-10-15 (owner: the footprint ratchet only goes up)

### Filed on arrival — 2026-10-16 (Phase B lanes pb-*, release gate triage rel-0222-reds)







## Filed on arrival — 2026-10-15 (lane w1015j-hermes)


## Filed on arrival — 2026-10-16 (h2-redact)


## Filed on arrival — 2026-10-16 (land-h234)



## Filed on arrival — 2026-10-16 (lane h5-deadcode)


## Filed on arrival — 2026-10-17 (footprint audit)


## Filed on arrival — 2026-10-17 (lane r-plugins)


## Filed on arrival — 2026-10-18 land/q6




## Filed on arrival — 2026-10-18 (lane r-quiet)

## Filed on arrival — 2026-10-18 (lane q-gates)

## Filed on arrival — 2026-10-18 (lane q-stale)

## Filed on arrival — 2026-10-18 (lane r-turn)

## Filed on arrival — 2026-10-18 (lane h1-setup)

## Filed on arrival — 2026-10-18 (lane h2-sleep)

## Filed on arrival — 2026-10-18 (lane h3-plugins)

## Filed on arrival — 2026-10-18 (lane h6-collect)

## Filed on arrival — 2026-10-18 (land h1018)

## Filed on arrival — 2026-10-18 (lane w2-reds)

## Filed on arrival — 2026-10-18 (lane w2-speed-b)

## Filed on arrival — 2026-10-18 (landing land-w2)

## Filed on arrival — 2026-10-18 (landing land-ww2)

## Filed on arrival — 2026-10-18 (landing land-w3)

## Filed on arrival — 2026-10-18 (land w6)

## Filed on arrival — 2026-10-18 (session r-perf close-out)


## Filed on arrival — 2026-10-19 (land w10, b05ccafe29)


## Filed on arrival — 2026-10-19 (ns + rt-model landing ab8578f8f5: reds on main after land w10)


## Filed on arrival — 2026-10-19 (lane rt-ns-seed)


## Filed on arrival — 2026-10-20 (parent session)

## Filed on arrival — 2026-10-25 (lane w1024t-hermes2)



## Filed on arrival — 2026-10-26 (next-prompt landing baseline)

## Filed on arrival — 2026-10-27 (owner: triage every plan in planned/)



## Filed on arrival — 2026-10-28 (lane w1028a-h-persona)


## Windows baseline qualification — 2026-10-27


## Filed on arrival — 2026-10-28 (lane w1028a-h-rt)



## Filed on arrival — 2026-10-28 (lane w1028a-h-triage)


## Filed on arrival — 2026-10-29 (orchestrator, found running the CLAUDE.md-reading tests)



## Filed on arrival — 2026-10-30 (character migration validation)




## Character completion qualification findings — 2026-10-31


## Filed on arrival — 2026-11-01 (owner ruling, launcher ADR 0038 amendment)

## Filed on arrival — 2026-11-01 (release merge lane, branch `merge/upstream-v0.22.5`)


## Profile artwork qualification findings — 2026-11-01


## Filed on arrival — 2026-11-02 (landing w1101f)

## Filed on arrival — 2026-11-03 (lane w1103a-h1)


## Windows cold EOL census — 2026-11-03


## Baseline gates observed during suggestion modes — 2026-11-03



## Filed on arrival — 2026-11-04 (landing hm-land-w1104a)



## Filed on arrival — 2026-11-08 (lane w1108b-hfh)


## Filed on arrival — 2026-11-09 (lane queue-tasks-s2)


## Filed on arrival — 2026-11-10 (lane hm-rel-fix-a, v0.23.1 release gate)


## Filed on arrival — 2026-11-10 (lane hm-release, branch `merge/upstream-v0.23.1`)

- **`FH-UPSTREAM-PRS-REBASE-V0231` — Our open upstream fixes apply to the current upstream release again** · group: upstream-footprint-ledger · NousResearch/hermes-agent PRs · recount 2026-12-03 (coordinator relay of a read-only `gh` check, w1127m; the merged PRs re-read at tag v0.23.6 by w1127m-hmfoot): 61 open; #125264 closed, applied upstream as #155424 (89ac20e412, in v0.23.2); #121642 mostly applied as #155411 (6ac1445adc — only `_heal_persisted_nous_inference_urls` stays ours); #124210's stdio-child `HERMES_HOME` part landed as #148129 (already in the base); 41 conflict against current upstream `main`; maintainer c2h5oh asked for a #121645 rebase on issue #121662 (2026-11-14), unanswered, held by the owner's no-force-push rule · older triage 2026-11-10 against v0.23.1: 62 open, 0 merged, 0 overtaken; 39 still apply (32 clean, 7 by 3-way); 22 conflict — simple rebases #121640 #124191 #124194 #125259 #125260 #125262 #125265 #128649 #128653 #128840 #129414 #131903 #131904 #132423, moderate #123978 #123979 #124190 #124210 #128648 #128654, non-trivial #125263 (drop the dead browser/service_manager hunks in #121640 #125262 #131903); #128841 unclear (upstream b9e983665c bounds grace re-probes for built lists; re-run the PR's repro) · folded 2026-11-15 (w1115e-rr2, owner 2026-11-15 "yes prioritize the ones that drop rows the most starting with launcher , do all of them that drop rows though for sure"): the 22 held-PR rows are closed into this one, each line in `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md` § Held upstream PRs — one record (2026-11-15): FH-AUTH-TRANSPORT-PRS feat/auth-on-verification + feat/plugin-cli-commands unopened; FH-DEFER-PR-128649-SHARED-TLS #128649 open, needs rework (certifi rotation); FH-DEFER-PR-REGISTRY-SNAPSHOT-RESTORE body drafted, not posted; FH-DEFER-PR-SELF-REPO-GUARD-VARS no branch, seam on main; FH-FOOTPRINT-WOVEN-CHECKPOINT-RPC two door asks, one lane each; FORK-18-CARRIED-PR-PAIRS #119069 #121642 #125259 #125261 #125263 #125264 #128648 #128652 differ in logic; FORK-24-UPSTREAM-PR-BRANCHES 24 idle branches, bodies in worktrees/pr-bodies/; FORK-FULL-RE-AUDIT-FOUND nine fixes, no branch; FH-SEAMS-PLAN-STAGE-3-AND-7 P1–P5 unopened; FH-DEFER-PR-J2A-HOSTED-ROOM-LIMITS / J2-B0-OMISSION-RESERVE / J2B-HOSTED-ROOM-PINS unopened, code on main; FH-RECORDED-PARALLELS-PAR-2-6 seven held branches; RT-DOOR-PR-LANDS-UPSTREAM the delete-the-hunks rule; RT-DOORS-SHEET-C-PART-B no branch; RT-FOUR-UPSTREAM-DOOR-PRS three door branches unbuilt on h-doors; RT-OFFER-SDK-FREE-HTTPX unopened; RT-QUALIFY-HELD-CHECKPOINT held, no submission authorized; RT-RECOVERY-DOOR-PRS four doors unopened; RT-HOSTED-ROOMS-CANNOT-MOVE widening PR unopened; RT-RETIRE-COMPUTE-HOST-COLD up/compute-host-hello-budget fd282272f8e unopened; FORK-PR-RUN-TESTS-PARALLEL runner series unopened, #125263 body to fix. Owner deferrals carried unchanged: 2026-10-16 "pr branches should remain idle", 2026-10-24 "defer prs but make sure the code needed is on our main", 2026-10-15 "no sign upstream wants them", 2026-10-10 "parked stays parked" · handoff 2026-12-03 (lane w1127m-uppush, on the owner's go: "yea do the force push and fix" for #121645, "recs are good" for the rest; pushes `--force-with-lease`, no comments): #121645 rebased onto upstream `7b9f91ecc9` as one commit (1ac464a066d → 2fd8380d886; the helper now `agent.file_safety.posix_match_forms()` beside upstream's moved device list), MERGEABLE, 235 passed on Linux; #121642 narrowed to the stored-URL re-check (c6085d22fea → bf14422ba19; title and body rewritten; #155411 took the login half), MERGEABLE, with a new lost-profile-scope guard (`UnscopedSecretError`: a load without the profile scope rewrites nothing) the fork's own copy lacks; #124210 rebased with the #148129 `HERMES_HOME` hunk dropped (0734aa902dc → b58e383e057), MERGEABLE, 1924 passed; #128841 closed as overtaken by upstream #146692 (the 5 s grace reuse). Still open: every other conflicting PR branch stays idle under "no force-push" · handoff 2026-12-03 (coordinator, owner "Post and fix"): the rebase reply posted on issue #121662 (issuecomment-7392508937); #124210's title no longer names `HERMES_HOME`; #121645's body names `agent.file_safety.posix_match_forms()` and says the post-rebase run was Linux only · DEFERRED 2026-11-12: owner — no force-push for now ("all as reccomended is good"; at the upstream PR limit since 2026-11-10); until the owner reopens it · waits: owner-ruling · was waiting since 2026-11-11 on the owner's word to force-push the 18 ready rebased PR branches (one commit each on v0.23.1; the lane's force-push was refused by the permission system, owner ruling 2026-11-11: no pushes, no new PRs, no comments) · Recommend: review and run `/home/nekwo/Eternia/worktrees/_w1110d/uprebase_v0231_push_commands.sh` on nekwo-ubuntu24 (--force-with-lease pinned to each PR's old head; local branches rebase-v0231/<pr> in the hermes repo); close #128841 as overtaken; after the push, a lane fixes #128649 and #124190 and splits #125263 (below) · handoff 2026-11-10 (w1110d-foot): dry-run rebase of all 22 conflict branches onto upstream/main 0325fc7c60 (1,093 commits past v0.23.1): every one conflicts — up/doc-accuracy (service_manager.py), up/skills-extra-dirs (prompt_builder, skill_utils, skills_tool), up/local-runtime-knobs (local_runtime bootstrap/presets), fix/readonly-config-reads (config.py, dashboard_auth/_shared, vision_tools, test_image_generation), fix/doctor-call-time-home (doctor_config, doctor_state), fix/win-path-identity (approval_detection, browser_tool_lifecycle), fix/updater-fork-history (desktop-update posix.sh, windows.ps1), up/tls-shared-platform-context (ssl_verify + test), feat/plugin-session-info-tool-names (system_prompt), fix/bytecode-sweep-lock (main_web_build), widen/processes (process_registry), widen/misc (profiles), feat/model-skill-search-tool (toolsets + two website refs), widen/per-call-usage-record (codex_runtime), widen/register-toolset (plugins, registry, toolsets), up/store-home-override (hermes_constants), up/persisted-row-hooks (6 agent/ files), feat/plugin-cli-commands (main, plugins, plugins_manifest), refactor/oauth-flow-catalog (web_server_oauth), fix/test-runner (run_tests_parallel), fix/tool-registry-probe-cache (registry), refactor/tui-gateway-methods-pdf (methods_prompt, server); nothing pushed. Likely fix: one rebase lane per PR (or 3-4 PRs per lane by shared file), each re-running the PR's own tests on upstream/main before a force-push; #129412/#129413/#129414 are no longer carried by the fork (psutil stand-in, launch_relaunch, pdf.attach upstream bytes) — owner call whether to keep offering them upstream · handoff 2026-11-11 (w1110d-uprebase): rebased LOCAL ONLY onto v0.23.1 3b42157858 as one squashed commit per PR (the net PR diff; the branches' upstream-main merges dropped; each commit body lists the original commits and every resolution), each PR's touched tests plus neighbours run on ~/.venvs/hermes-release-v0231, ruff clean on touched files; nothing pushed. READY (18): #121640 (dead service_manager hunk dropped) #124191 #124194 #125259 #125260 #125262 (dead browser_tool_lifecycle hunk dropped; 2 reds not its own: test_tts_mistral key_missing is red on bare v0.23.1 in the same file set, order pollution; test_repeated_launcher_words_scan_in_linear_time 2.05 s vs its 2 s budget under box load, 1.2-1.7 s alone like v0.23.1) #125265 (test_desktop_update_shim_profile_cleanup red on bare v0.23.1 here; handoff_protocol timing test passes alone) #128653 #128840 (v0.23.1's _prune_dropped_directories now runs inside the locked sweep) #129414 (fork no longer carries it: owner call to keep offering) #131903 (dead browser_tool_lifecycle hunks + test dropped; v0.23.1's new callers in process_registry_ownership and browser_launcher renamed) #131904 (re-derived as renames on v0.23.1, incl. new callers session_group_controls and windows_ssh_runtime) #132423 (skill_search first sentence shortened to fit v0.23.1's 80-char catalog check) #123978 #123979 (mixin moved to plugins_context.py) #124210 (its stdio-MCP HERMES_HOME part is upstream now, dropped) #128648 (parent= moved to plugins_context.py) #128654 (copilot-acp row dropped like upstream). NEEDS WORK (2): #128649 — under truststore it hands every caller one platform context, which skips v0.23.1's certifi-rotation repair: 4 v0.23.1 tests red, incl. the end-to-end test_rotated_process_keeps_trusting_the_bundle_it_was_configured_with (a private CA in the certifi bundle is no longer trusted); fix: build the shared context from the live certifi bundle (or keep True when a bundle is configured) and adapt the rotation tests; #124190 — tests green (one order-dependent red, test_a_split_unit_labels_its_failed_task_with_that_tasks_goal, passes alone), but v0.23.1's worker-delegation writer (gateway/session_worker_delegation.py) inserts async_delegations rows through the session DB in the profile's state.db, so with a background_work override those rows sit outside the ledger the sweep and replay read. ASSESSED (2): #125263 — applies with one conflict (-j default; trial branch rebase-v0231/125263), but red on v0.23.1's test_fork_server_reports_failures_and_kills_stragglers (asserts the old 'Ns exceeded; process tree SIGKILL'd' wording the PR rewrites), and its min(cpu_count, 8) worker cap runs against v0.23.1's fork-server runner (4ca478075f, 904418490c): recommend splitting it — keep the bounded isolation retry and the cygpath runner path with upstream's timeout wording, drop the cap or re-justify it with a measurement on the fork-server runner; #128841 — its repro (tests/tools/test_registry_grace_reprobe.py) is still red on v0.23.1 for direct _check_fn_cached lookups (3 probes where it wants 2), but upstream b9e983665c bounds the hot path it was for (tools[] builds and tool_call via check_fn_verdict_window, a grace-served list reused 5 s, same constant); what is left are per-pass memoized status reads (hermes tools, dashboard): recommend closing #128841 as overtaken · 2026-12-11: #128843 and #128648 closed by main on the owner's word ("just move them, delete the pr and mark it has to be redone later not now"); they leave this rebase list and their redo waits on `RT-PKG-THE-CONFIG-SWITCH-AND-PLUGIN-COMMAND-UPSTREAM-PRS-ARE-REDONE-FROM-THE-MOVED-FILES`

## Filed on arrival — 2026-11-10 (lane w1110d-foot)


## Filed on arrival — 2026-11-12 (lane w1112b-hm-realm2)


## Filed on arrival — 2026-11-12 (lane w1112b-hm-settle)



## Filed by review batch w1114a.9 — 2026-11-14 (qashell's NEEDS line)

## Filed on arrival — 2026-11-15 (wave w1115k landing)


## Filed on arrival — 2026-11-17 (lane w1116b-rtfu)


## Filed on arrival — 2026-11-18 (side session w1118-slotstatus)


## Filed on arrival — 2026-11-20 (Eternia lane w1120a-unseated)


## Filed on arrival — 2026-11-20 (review w1118a.63: what hermes lane w1118a-hrt3 reported)


## Filed on arrival — 2026-11-20 (lane w1120a-slotrules: a red the prepush met)
- **`FH-FU-THE-PHONE-BUILD-CAN-FINISH-A-PRIVATE-CHAT-TURN` — The phone build can sign in and finish a private chat turn** · group: hermes-test-isolation · from: `TASK-HERMES-TEST-ISOLATION` · reproduced 2026-12-14 by w1214a-chat-store on Windows with `--confirm-red` against `f2403eb3f0`. The phone case of `tests/agent_runtime/test_embedded_phone_session.py` cannot import `agent_runtime.serve.registry.listing` from the packaged modules. The full build passes. Verify which dependency the phone needs before changing the package contents. · done when: the packaged phone and full builds both complete the turn and prove that no secret remains on disk and chat history stays protected · READY 2026-12-14
- **`FH-FU-A-PAIRED-DEVICE-CAN-OPEN-MEDIA-FROM-ITS-OWN-REMOTE-THREAD` — A paired device can open media from its own remote thread** · group: hermes-test-isolation · from: `TASK-HERMES-TEST-ISOLATION` · reproduced 2026-12-14 by w1214a-five on Windows with `--confirm-red` against `0b91c6f8f2` and separately at `1c0125c6b01`. `test_a_device_on_A_opens_a_picture_that_exists_only_on_B` in `tests/agent_runtime/test_gateway_peer_cross_install_media_e2e.py` gets no result for `get_0`. The fixture seeds a live log and completion. Verify the refusal and the authenticated source thread before changing expectations. · done when: the entitled device fetches the exact bytes over the paired edge, another principal cannot fetch them and revocation still refuses · READY 2026-12-14

## Filed on arrival — 2026-11-21 (lane w1118a-switch: a prepush overrun)

## Filed on arrival — 2026-11-22 (wave-start sweep w1122b-sweep: the archive design sweep)

## Filed on arrival — 2026-11-22 (lane w1122g-promptobs: a duplicate-body red on main seen at prepush)


## Filed on arrival — 2026-11-23 (lane w1123c-scope: fork gate reds on main seen at landing)


## Filed on arrival — 2026-11-23 (lane w1123b-serveboot: the serve's git stamp on a clone of 8,624 packs)

- **`FH-A-HERMES-CLONE-WITH-THOUSANDS-OF-PACKS-MAKES-EVERY-GIT-READ-TAKE-TWO-SECONDS` — Git answers in a fraction of a second again on the Windows box, so the agent runtime's boot and every lane stop waiting about 2 s on each git command that reads the repo** · group: prepush · from: runtime-queue `RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER` (lane w1123b-serveboot) · seen 2026-11-23 on DESKTOP-QJ7DDV2, the shared `.git` of the primary hermes clone: `git count-objects -v` packs 8,624, in-pack 6,779,243, size-pack 6.2 GB, garbage 59 (orphan `pack-*.idx` / `.promisor` / `.rev` with no `.pack`, one `tmp_pack_*`); per command from a worktree: `rev-parse HEAD` 40 ms and `ls-files -s` 0.2 s (no object reads) but `cat-file -t HEAD` 2.1 s, `status --porcelain -uno` 2.0-2.2 s, `ls-tree -r HEAD` 2.1-2.5 s, `rev-parse HEAD^{tree}` 3.1 s — the cost is opening the packs, not the work; the serve's build stamp hit its 2 s status bound and published `dirty: null` on every boot (the RT row cut the boot's two HEAD reads to one, so ~2 s is still on the boot here) · guessed: partial-clone (promisor) fetches each leave a pack and no maintenance consolidates them · proposed: on a quiet box, `git -C <clone> repack -a -d` then `git -C <clone> maintenance register`, measuring `count-objects -v` and `time git cat-file -t HEAD` before and after; not run by the lane (coordinator 2026-11-23: seven lanes share that `.git` and it is a partial clone) · done when: `count-objects -v` reports under 50 packs and `git cat-file -t HEAD` answers under 0.2 s on this box · BLOCKED 2026-11-23: owner decision — repack the shared hermes clone on a quiet box? · Recommend: yes, one `repack -a -d` plus `maintenance register`, with the lanes stopped · waits: owner-ruling

## Filed on arrival — 2026-12-04 (lane w1127m-charmig: a gate red on main seen at a lane's touched-test run)


## Filed on arrival — 2026-12-18 (lane w1218zv-acctwrites: what lane w1218ws-acctreads saw at its landing)
