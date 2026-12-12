---
type: queue
program: fork-hygiene
status: open
tags: [queue, program/fork-hygiene]
---

# Fork hygiene — open queue

## Filed on arrival — 2026-12-09 (Windows terminal upstream backlog)

- **`FH-UPSTREAM-PR-WINDOWS-TERMINAL-TIMEOUT-STOPS-SHIM-DESCENDANTS` — A timed-out Windows terminal command stops the processes started through its command shim** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` · seen in `RT-FU-A-TIMED-OUT-TERMINAL-COMMAND-KEEPS-RUNNING-ON-WINDOWS`: a Dart worker launched through Git Bash wrote after the timeout reply. Fork commit `208d567b14` reports the uncertain outcome. · destination: a separate future PR to `NousResearch/hermes-agent` for guaranteed OS-level termination of shim descendants, with a native Windows backend proof · waits: owner-ruling · DEFERRED 2026-12-09: the owner requested an upstream PR backlog note only; resume when the owner opens an upstream PR lane

## Filed on arrival — 2026-12-09 (lane w1209p-socket)

- **`FH-FU-SERVE-RESTART-CHECK-USES-THE-CURRENT-GATEWAY-LISTEN-SETTING` — The restart check exercises the configured gateway listener** · group: hermes-test-isolation · from: `TASK-HERMES-TEST-ISOLATION` · seen on Windows at `390d58f464` and `4ad3aef997`: `test_a_killed_serves_successor_takes_the_lane_and_opens_the_listener` stops before killing its first serve. Its local socket listens, but its gateway reports `disabled`. The fixture supplies the retired top-level `remote_gateway` block, which `gateway_listen_config` ignores. · done when: the fixture uses the supported `remote_gateway_listen` and `remote_gateway_port` plugin settings, the first gateway listens on loopback, and the real-process check reaches and verifies the successor takeover and listener · filed 2026-12-09 by w1209p-socket (unreviewed) · READY 2026-12-09

- **`FH-FU-CONVERSATION-CHECKS-LOAD-WITH-THE-CURRENT-TURN-FIXTURES` — The surviving conversation checks run against the current turn engine** · group: hermes-test-isolation · from: `TASK-HERMES-TEST-ISOLATION` · seen on Windows at `390d58f464` and `4ad3aef997`: twelve files fail during collection because they still import `test_native_conversation`, `test_native_conversation_roundtrip`, or `test_subagent_native_roundtrip` after `d1c8c2ce5d` retired the profile-scoped turn path. · done when: checks for supported behavior collect and run against a current fixture, and checks exclusively for retired behavior are removed · filed 2026-12-09 by w1209p-socket (unreviewed) · READY 2026-12-09

## Filed on arrival — 2026-12-09 (lane w1209p-recall)

- **`FH-FU-MEMORY-PROVIDER-LOG-CHECKS-RECOGNISE-WINDOWS-PROFILE-PATHS` — A memory provider keeping its original profile passes its log checks on Windows** · group: hermes-test-isolation · from: `TASK-HERMES-TEST-ISOLATION` · seen on Windows: the two profile-rebind log assertions in `tests/agent/test_memory_provider_caller_profile.py` compare a literal Windows path with its escaped representation in the log. The lane's confirmation runner reproduced both failures on main at `9510539aab` as well as on the workspace search change · done when: the tests recognise the retained profile on Windows and still fail if the provider binds the second profile · filed 2026-12-09 by w1209p-recall (unreviewed) · READY 2026-12-09

## Filed on arrival — 2026-12-04 (lane w1127m-hmfix: the v0.23.6 merge's red fork test files; waits for a review batch)


## Filed on arrival — 2026-12-04 (lane w1127m-hmgate: the v0.23.6 release merge gate; waits for a review batch)


## Filed on arrival — 2026-12-03 (lane w1127m-hmrelease: the v0.23.6 release merge; waits for a review batch)

- **`FH-FU-ID-MARKER-TABLES-NAME-ONLY-TESTS-THAT-EXIST` — Fork test marks always apply to a test that exists** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmrelease, the v0.23.6 release merge on `merge/upstream-v0.23.6`) · seen 2026-12-03 (lane C2): `tests/_downstream/id_markers/fork_marks.py`, `posix_marks`, `distributions` name about 23 test paths v0.23.6 moved or removed; no gate checks those tables (only the upstream_reds tables have `test_upstream_reds_rows_resolve`) · done when: one resolve gate covers every id-marker table and the stale rows are repointed or dropped · size S · reviewed 2026-12-04 w1127m.50 (meant to: every fork test mark lands on a test that exists, so a moved upstream test never silently loses its mark or marks the wrong one; premise holds in code at `ff5bdabbc8`: `tests/_downstream/id_markers/fork_marks.py`, `tests/_downstream/id_markers/posix_marks.py` and `tests/_downstream/id_markers/distributions.py` have no resolve check, and `tests/tooling/test_upstream_reds_rows_resolve.py` reads only the `upstream_reds*` tables; w1127m-hmgate saw one wrong mark (an XPASS(strict) in `tests/gateway/test_local_session_recovery.py`); owner sweep: widen that existing gate to every id-marker table rather than add a second one, with its killing mutation named; architecture: fork test tooling, no upstream file; mandate: fork hygiene, a gate needs no ruling of its own; same-file: `FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT` (DEFERRED by the owner) also names `fork_marks.py` and stays out; status READY) · READY 2026-12-03 · handoff 2026-12-04 (w1127m-hmgate): seen at step 5e: tests/gateway/test_local_session_recovery.py::test_real_daemon_recovers_only_authorized_never_started_local_work goes XPASS(strict) under a fork mark whose reason names the eternia-lens plugin toolset — a table row that points at the wrong test after the merge
- **`FH-FU-UPSTREAMS-TOOL-DISCOVERY-CHECK-KNOWS-THE-FORK-TOOLS` — Upstream's tool-discovery check passes on the fork tree** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmrelease, the v0.23.6 release merge on `merge/upstream-v0.23.6`) · read 2026-12-03: `scripts/check_tool_discovery.py` (scripts/check `tool-discovery`) reports `tools.agent_chat_tool`, `tools.board_tool`, `tools.course_tool` as unlisted; they load through the harness plugin (`agent_runtime/plugin_doors/fork_tools.py`, held equal to the check's list by `tests/agent_runtime/test_fork_tool_modules.py`) · architecture: move the three fork modules out of `tools/` into a fork-owned package, or teach a fork wrapper of the check the plugin list; no `_TOOL_MODULES` edit · size S · reviewed 2026-12-04 w1127m.50 (meant to: upstream's tool-discovery check passes on the fork, so a sync reads its result plainly; premise read by the filer at the merge; of the two routes the row names, the first: move `tools/agent_chat_tool.py`, `tools/board_tool.py` and `tools/course_tool.py` (fork-owned files in upstream's folder, absent from `upstream/main`) into a fork-owned package and point `agent_runtime/plugin_doors/fork_tools.py` at them, which also takes three fork files out of an upstream folder; the second route, a fork wrapper of the check holding the plugin's list, would be a second reader of a list whose one owner is `agent_runtime/plugin_doors/fork_tools.py` (held by `tests/agent_runtime/test_fork_tool_modules.py`) and keeps the files in `tools/`; architecture: fork-owned, one MOVE commit then one CHANGE commit, no `_TOOL_MODULES` edit, no upstream file; mandate: fork hygiene; same-file: none open; status READY) · READY 2026-12-03
- **`FH-FU-THE-V0236-MERGE-RUNS-ITS-OWED-RUNBOOK-STEPS` — The v0.23.6 release merge finishes the release-merge steps the lane did not run** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmrelease, the v0.23.6 release merge on `merge/upstream-v0.23.6`) · the lane ran steps 1, 3, 4, 4a, 5 (one --since-merge gate, then re-runs of its reds), 5b and 5b-bis in part (lane C2), 5d; not run: 2b (rerere replay; `integration/upstream-daily` idle since 2026-10-24), 4b (daily-branch fix(merge) cherry-picks), 5c-bis (live-shape profile roots, the operator's), 5e (measured e2e walls), the step 7 lint `--judge-all` row, and a full `--since-merge` gate after the fix lanes (the lane re-ran only the first gate's red files plus touched tests) · done when: each step is run or ruled not needed · size M · RULED 2026-12-04: owner ("yes to all") — the harness_core token estimate change 7323 → 7359 is accepted; Hermes main is fast-forwarded only after the full `--since-merge` gate and the skipped steps run · RULED 2026-12-04: owner — step 5c-bis does not hold main; the operator runs `scripts/sanitize_profile_config.py` on the Windows root later and a lane commits the cut · reviewed 2026-12-04 w1127m.50 (meant to: the v0.23.6 merge finishes every release-merge step; w1127m-hmgate's handoff ran or ruled out every step but 5c-bis, and the merge is on main (`4e3afc5136` is an ancestor of `ff5bdabbc8`); the owner ruled that 5c-bis does not hold main and is run by the operator on the Windows root, so what is left is on that box: the operator runs `scripts/sanitize_profile_config.py` on the Windows Hermes root, where the live-shape profiles live, and a lane there reads and commits the cut; READY with `REQUIRES windows`, nothing for a Linux lane) · REQUIRES windows · READY 2026-12-04 · handoff 2026-12-04 (w1127m-hmgate): run on merge/upstream-v0.23.6: full gate scripts/run_tests_bundled.sh --since-merge b2e1bdd115 tests on 4e3afc5136 (4,522 files; 62 red after the runner's alone re-run, 46 isolation leaks green alone): 35 red on origin/main too (pre-merge), 3 UPSTREAM_RED on the pure tag (step 5d: test_search_completeness, test_search_git_fsmonitor_hardening, test_sudo_askpass_delivery), 2 green alone (serve_skill_maintenance, web_memory_provider_storage), 22 merge-caused (21 already red at e795e88a44; fixed here: measured_e2e walls, refactor fence; import census narrowed to an owner question; the other 19 filed as FH-FU-THE-V0236-MERGE-LEAVES-NINETEEN-FORK-TEST-FILES-RED); 2b not needed (integration/upstream-daily idle since 2026-10-24, before the v0.23.1 merge that already replayed it); 4b nothing to carry (3 contract-catalog regens: gen_contract_catalog --check green at the tag; fix(daily) 8ec2635560 superseded by main's runs_here seam, 21e02913fa); 5e done at 5fca3336ae (64 walls re-measured, 1 deleted-file row dropped); step 7 --judge-all: 1 upstream finding, filed FORK-UPSTREAM-LINT-V0.23.6. Left: 5c-bis only — this box's Hermes root holds only the base profile, the live-shape profiles (base neko launcher-qa gpt-launcher) live on the operator's Windows root, so the operator runs scripts/sanitize_profile_config.py there and a lane reads and commits the cut

## Filed on arrival — 2026-12-03 (lane w1127m-hmfoot: the v0.23.6 merge shrinks the footprint; waits for a review batch)

- **`FH-FOOT-INSTALL-BORROW-BEHIND-INSTALL-STATE-DIR` — A lane's Hermes borrows the installed dependencies through upstream's install-state setting instead of fork code in the installer** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmfoot, plan `docs/agent-runtime-harness/planned/upstream-merge-shrinks-the-fork-2026-12-03.md`) · read 2026-12-03: upstream 4f676af2cf adds `HERMES_INSTALL_STATE_DIR`, `named_install_state_dir` and `refuse_dependency_change()` (called by `pm/install.py::sync_venv`); the fork's `HERMES_DEPENDENCY_ROOT` borrow arm in `pm/environments.py` (+65) and `refuse_sync_while_borrowing` in `pm/install.py` (+8) do the same job partly; the borrowed-home lookup and the `.hermes` sibling are not covered (read) · order: after the v0.23.6 release merge (`FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE`) is green, one commit on the merge branch (owner question 1 in the plan) · architecture: needs a design read first — which of the borrow's three jobs the setting serves; the rest stays a carry; no new upstream edit · done when: a plan section names each borrow job as served / kept, and the served part is dropped with the pm tests and a QA launch from a lane tree green · defect found 2026-12-03 (coordinator's repair of the machine install): a bare `hermes` launch pins `HERMES_HOME` to the platform default `~/.hermes`, a borrower whose owner is the Eternia data root; `pm.environments.activate_dependencies` runs the borrowed-home lookup (`pm/_fork_borrowed_home.py`) only when the borrower has no state dir for the install key, but every launch writes `installs/<key>/bootstrap/<profile>.json` under the active home (`hermes_cli/boot_bootstrap.py` `record_path`), so after one launch the state-dir branch finds no `facts.json` and the store Python runs with no dependencies (`hermes --version`: "OpenAI SDK: Not installed"; `hermes doctor`: no ruamel); repaired on this machine by giving `~/.hermes` its own environment (`hermes pm install` with the owner's extras), so two environments for one checkout now drift until this is fixed; the borrow keeps the owner lookup in the state-dir branch when there is no `facts.json`, and the second environment is collected after · done when (added): a bare launch from a borrower home with only a `bootstrap/` state dir runs on the owner's environment, pinned by a pm test that goes red with the old branch · size M · reviewed 2026-12-04 w1127m.50 (meant to: a lane's Hermes borrows the installed dependencies through upstream's own install-state setting, with less fork code in the installer, and a bare launch from a borrower home runs on the owner's environment; premise: upstream `4f676af2cf` read by the filer; the bare-launch defect (seen by the coordinator, repaired by hand on the machine install) comes from the borrow's shape, so by the bug rule (`EterniaLauncher/docs/agent_context/WORK_TRACKING.md`) it is the plan's first slice, designed into the borrow's interface, not a patch on `pm/environments.py`; architecture: the fork's `pm/` hunks only, no new upstream edit; mandate: the upstream-footprint ledger task; same-file: `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` comes first by this row's own order line, and its claim names w1127m-hmrelease, a lane not running (a stale claim for the coordinator); status NEEDS PLAN stands) · NEEDS PLAN 2026-12-03: read which borrow jobs `HERMES_INSTALL_STATE_DIR` serves

## Filed on arrival — 2026-12-03 (lane w1127m-hmknots: the Hermes knots audit; waits for a review batch)

- **`FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` — The fork keeps working when upstream removes its old storage and tool module names, because it reads upstream's new doors** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmknots audit, plan `docs/agent-runtime-harness/planned/hermes-knots-and-layered-packages-2026-12-03.md`) · read in code 2026-12-03: `main` is on upstream v0.23.1 (merge base `3b42157858`); since v0.23.3 upstream keeps session storage in a `persistence/` package behind `persistence_assembly.py`, made `hermes_state.py` a compatibility module "removed in v0.27.0", and made `model_tools.py` / `toolsets.py` forwarding shims to `tools/schemas.py`, `tools/calls.py`, `tools/toolsets.py`; 128 fork modules import 292 upstream module paths upstream has since moved or removed (101 sites are `utils`, which still resolves as upstream's `utils/` package, guessed; the rest `hermes_state*`, `model_tools`, `toolsets`, `tools.checkpoint_pruning`, `tools.delegate_tool_registry`, `tools.mcp_tool_schema` and other `tools.*` siblings) · architecture: upstream's own packaging is the fork's state layer (U0 in the plan's §5.1); the fork builds no state package of its own and edits no upstream file for it; the repointing is fork lines only, done in the release merge's worktree · done when: after a release merge to v0.23.3 or later, no fork module imports a path upstream marks deprecated, and a fork test fails on a new import of one · RULED 2026-12-03: owner (on `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`, "proposed order and questions reccomendations are solid") — run the v0.23.6 release merge before any fork packaging of state, and take upstream's `persistence_assembly` as the fork's state door · handoff 2026-12-03 (w1127m-hmfoot): this row carries the release merge itself (no separate merge row); plan `docs/agent-runtime-harness/planned/upstream-merge-shrinks-the-fork-2026-12-03.md` §4 adds its merge-time verdicts — read in a trial merge of v0.23.6 onto `origin/main` 3d10da942e: 83 conflicted files / 126 units (v0.23.1 cost 66 / 110); the fork's `SessionHistoryControlsMixin` and `snapshot_when_unwritable` can no longer ride `hermes_state.SessionDB` (a forwarder now) and re-home onto the store handle, adopting upstream's pinned `rewind_user_turn` for undo (§2.1); silent-loss risks to name in the touched run: about 30 `tools/*` paths became alias shims (a fork edit left there is dead), `tools/registry.py::discover_builtin_tools` imports an explicit `_TOOL_MODULES` list (3bb8a40b45) so self-registering fork tools move to plugin registration, and phone-wheel `runs_here` guards key on moved module names (§2.2, §2.5); the drop slices after the merge is green are filed under `TASK-UPSTREAM-FOOTPRINT-LEDGER` (`FH-FOOT-…`) · READY 2026-12-03 · handoff 2026-12-03 (w1127m-hmrelease): the v0.23.6 release merge is on merge/upstream-v0.23.6 (merge b2e1bdd115, tip after this commit), not yet on main; done: every MOVES-retired tools.* name and every removed module repointed (tests run the compat finder STRICT, so a new import of a moved name already reds), history controls + RO snapshot + ~130 retired SessionDB calls on persistence_assembly's store through agent_runtime/_upstream_doors.py, resident chat writer on the shared store; left for done-when: fork modules still import the deprecated forwarders hermes_state (chat-door factories, RT-FU-CHAT-DOORS-OPEN-THE-STORE-THROUGH-UPSTREAMS-DOOR) and model_tools, and no gate refuses a new hermes_state/model_tools import; close this row after the coordinator fast-forwards main and that row lands · handoff 2026-12-04 (w1127m-review8): rescope: lane w1127m-hmrelease stopped and is not running; its claim is released; what is left is the done-when part named above (the deprecated hermes_state and model_tools imports and their gate), which the reviewed row RT-FU-CHAT-DOORS-OPEN-THE-STORE-THROUGH-UPSTREAMS-DOOR shares, one lane for both, this row's remainder first; its old tree hm-transcriptread still carries a w1122d lock and a merge branch, left as found
- **`RT-PKG-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` — Each Hermes call Eternia makes is a thin hand-off to one feature, so a feature's logic and its fixes live in one place** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-rpclink1, the runbook's "RPC methods are the wiring") · read in code 2026-12-11 at `4dfb2dbc9a` (an ast scan of 316 `@method` functions; same-file helpers not followed): 59 break the rule. 23 hold over 25 lines of logic: `serve_rpc/map.py` (`runtime.map.set` 83, `runtime.map.clear` 46), `office_surface_writes.py` (`runtime.office.resolve_conflict` 79, `runtime.office.surface.update` 59), `level.py` (`runtime.level.set` 73, `runtime.level.clear` 50), `office_actor_writes.py` (`runtime.office.remove` 66, `runtime.office.upsert` 51), `gateway_peers.py` (`runtime.gateway.peers.roster` 62, `.subscribe` 31), `peer.py` (`peer.media.get` 61, `peer.thread.read` 56, `peer.announce` 43, `peer.agent_chat.cancel` 35, `peer.roster.list` 35), `office_read.py` (`runtime.office.subscribe` 60), `media.py` (`runtime.media.context_file.write` 47, `runtime.media.get` 33), `prefab.py` (`runtime.prefab.set` 47, `runtime.prefab.clear` 26), `events_after.py` (`runtime.events.after` 41), `reverse_lane.py` (`runtime.gateway.call.dial` 27), `running_work_scoped.py` (`runtime.work.running.scoped` 27). 36 import past an existing door: `serve_rpc/lens.py` (22 `runtime.lens.*` methods) and `lens_recipes.py` (4) reach `agent_runtime/lens/` inner modules; `reads.py` (`runtime.workspace.list`/`get`, `runtime.realm.list`/`get` into `store.listing`; `runtime.skills.installed.list`/`get` into `prompt_observability.installed_skills`); `console_operations.py` (`runtime.prompt_observability.agent`, `runtime.skills.catalog` into `snapshot.details`). Not counted: 275 method imports of flat modules whose feature has no door yet (they become door imports when the feature moves) · done when: each listed method calls one facade and holds no logic of its own, moved with its feature's extraction · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · DEFERRED 2026-12-11: owner — counted, not fixed (brief rpclink1, "count, don't fix"); each method moves with its feature's extraction · handoff 2026-12-11 (w1127m-hmdoors-install-and-update2): install-and-update read 2026-12-11: no serve_rpc method imports hermes_cli.fork_install, _namespace_bootstrap or config_switches; the two that reach the feature (runtime.health via agent_runtime.provider_health, runtime.provider.dependency.install via agent_runtime.provider_dependencies) already check, call one module and shape, and both modules import the door, so nothing to thin for this feature; the in_memory.py namespace helpers are embedded-boot helpers, not methods · handoff 2026-12-11 (w1127m-hmdoors-chat-tools-4): chat-tools' four methods thinned in serve_rpc/console_operations.py: `runtime.persona.toolset.approve` / `.list` check, find the persona and call the door's `approve_persona_toolset` / `persona_toolset_offers` (no `bundled_toolsets` inner import, the write and log moved into the feature); `runtime.persona.permission.preview` / `.set` check, resolve the subject and call `persona_tool_diff` / `profile_permission_preview` / `set_chat_permission` (new `chat_tools/permission_operations.py`), no longer driving the CLI's `permission_operation_result` with a fake argv (deleted; the CLI prints the same door answers). Left: the permission methods still resolve a persona through `hermes_cli.harness_parts.persona.chat_target._persona_by_id` (persona resolution is not chat-tools' job; it goes with the agents/harness-cli extraction) · handoff 2026-12-11 (w1127m-hmdoors-providers-3): providers feature: runtime.provider.key.set (set_key, refusal code and default-model seed now providers.save_provider_key) and runtime.provider.models (upstream registry read now providers.models_dev_entries) thinned; runtime.health, runtime.provider.* others, runtime.default_model.*, runtime.admission.* and runtime.local_inference.* already check, call the providers door and shape; local_llama verbs dispatch through handler tables (rpc.py LIFECYCLE/SETUP) · handoff 2026-12-11 (w1127m-hmdoors-vocabulary-4): vocabulary read 2026-12-11: serve_rpc/events_after.py (runtime.events.after) reaches the event words through the vocabulary door and the event log through the store door; imports repointed only, no logic to move out (it checks the cursor, reads the store and shapes the page); no other serve_rpc method holds vocabulary logic · handoff 2026-12-11 (w1127m-hmdoors-store): store read 2026-12-11: no serve_rpc method holds store logic; reads.py's runtime.workspace.list/get and runtime.realm.list/get now import workspaces' workspace_lists (moved up from store.listing, so they no longer pass the store door); events_after reaches the event log through the store door (vocabulary-4's read stands); imports repointed only · handoff 2026-12-11 (w1127m-hmdoors-observability): observability: no serve_rpc method reaches the feature, nothing to thin; the eternia-harness plugin door names the observability facade · handoff 2026-12-11 (w1127m-hmdoors-places): board and office read 2026-12-11: runtime.prefab.set / .clear thinned (the label-taken refusal and the compare-and-set moved into office PrefabStore.save / remove); runtime.office.upsert / .remove / .surface.update / .resolve_conflict already check, make one OfficeStore call through the office door and shape (their length is input checks, the error table and the log line); runtime.board.* and runtime.flow.* (console_operations) already check, call the board door and shape; runtime.office.subscribe rides the legacy push hub (serve_office_subscriptions, dead: legacy with the frame); runtime.map.* / runtime.level.* reach realms' map_sync / level_sync stores, filed as RT-PKG-THE-MAP-AND-LEVEL-STORES-LIVE-IN-THE-OFFICE-THAT-SERVES-THEIR-CALLS · handoff 2026-12-11 (w1127m-hmdoors-speech): speech: serve_rpc/speech.py's nine runtime.speech.* methods check the context, call agent_runtime.speech's door (the serve-owned SpeechService via RpcContext.speech) and shape the answer; no logic was left in them to move (call_settings answers from voice_call_rules, unchanged) · handoff 2026-12-11 (w1127m-hmdoors-devices5): devices thinned (lanes hmdoors-devices4 and devices5): runtime.gateway.peers.list, .subscribe, .roster, listen.set and access.set (one devices or peer_calls door each); peer.media.get (devices.read_peer_media), peer.roster.list (devices.peer_roster), peer.announce (devices.receive_peer_announce), peer.thread.read (one-line reason map), peer.agent_chat.execute and .cancel (shared proven-peer read); runtime.media.get (devices.resolve_media_handle) and runtime.media.context_file.write (devices.save_context_file). Read and left as is: runtime.gateway.call.dial, already input checks plus one lanes.calls.dial call · handoff 2026-12-11 (w1127m-hmdoors-skills-3): skills: runtime.harness.skills.sync thinned (which personas' Harness skills to install moved into the door's `sync_harness_skills`, which the `harness install-harness-skills` CLI twin now calls too); runtime.workspace.skills.*, runtime.persona.instance.skills.give_from_realm (serve_rpc/skill_grants.py) and runtime.skills.pending.* / runtime.skills.changes.list (serve_rpc/skills_pending.py) already check, call the skills door and shape. Not skills' code: runtime.skills.catalog calls prompt-observability's door; runtime.skills.installed.list/get (reads.py) import prompt_observability.installed_skills past its door; runtime.persona.set_skills drives harness-cli's set_skills_operation_result; runtime.chat.queue_skill calls chat_verbs.queue_skill. Those go with their own features' extractions
- **`RT-PKG-AN-UNSCOPED-WORKSPACE-LIST-ANSWERS-ONLY-THE-FIVE-MOST-RECENT` — A workspace list asked with no realm answers only the five most recent workspaces, once Eternia asks realm by realm** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmcalls1, split from `RT-PKG-THE-WORKSPACE-LIST-CARRIES-WHEN-EACH-WORKSPACE-WAS-LAST-USED-AND-EACH-REALMS-DEFAULT` on the coordinator's word 2026-12-11) · seen in code 2026-12-11: `runtime.workspace.list` now takes `realm_id` and `limit`, but called with no scope it still answers every workspace (`agent_runtime/store/listing.py` `read_workspace_list`), because Eternia's `packages/agents/eternia_hermes_adapter/lib/src/runtime/hermes_workspace_reads.dart:110` asks it with no params and expects every workspace (workspace slots, workspace sharing, Mission Control's workspace names) · what: the RULED 2026-12-04 cut: unscoped answers the 5 most recent (by `last_activity_at`) · architecture: `store/listing.py` only · done when: an unscoped call answers at most 5, the most recent, pinned in `tests/agent_runtime/test_frame_list_reads.py` with its killing mutation named · size: XS · mandate: owner 2026-12-04 ("recs are good") · BLOCKED 2026-12-11: launcher — `CORE-FU-THE-WORKSPACE-READS-ARE-BUILT-ONCE-BY-THE-START-UP-ROOT`: Eternia reads the unscoped list whole until its reads ask per realm
- **`RT-PKG-THE-REALM-HISTORY-PAGE-LISTS-PUBLISHED-VERSIONS-THROUGH-ITS-OWN-CALL` — A realm's History page lists its published versions and can restore one, instead of saying history is not supported** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-rpclink1, the fork map's "Calls Eternia uses that no feature serves") · read in code, not reproduced, 2026-12-11: Eternia asks `runtime.realm.sync.history` (`EterniaLauncher/packages/eternia_realms/lib/src/realm_versions.dart`), no Hermes code names it and `REALM_METHODS` in `agent_runtime/serve_rpc/realm.py` has no history verb, so the read answers null and the sheet shows its unsupported state; the job exists argv-only (`hermes_cli/harness_parts/realm_commands.py::_cmd_realm_sync_history` over `agent_runtime/realm_sync/history.py::realm_sync_history`) · do: register the call in `REALM_METHODS` over `realm_sync_history` (`realm_id`, `limit`) through the realm feature's door · done when: the History page lists versions live · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · DEFERRED 2026-12-11: owner — rows found mid-task wait at the task's bottom for one churn review
- **`RT-PKG-CALLS-NOTHING-MAKES-ARE-RETIRED-WITH-THEIR-FEATURES` — Hermes stops serving calls no Eternia screen, Hermes instance or tool makes, so each feature's door holds only what is used** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-rpclink1, the fork map's "Calls served that Eternia never uses") · read in code, not reproduced, 2026-12-11 (grep of both repos, tests and docs aside): 28 served calls look dead: `runtime.admission.release`/`reserve` (only a test-only client), `runtime.agent.files.virtual`/`virtual.write`, all 8 `runtime.board.*` (`agent_runtime/serve_rpc/board.py` whole, plus `board.get`/`list` in `reads.py`), `runtime.course.checkout`/`commit`/`pull_request` (`agent_runtime/serve_rpc/course.py` whole), `runtime.gateway.peers.revoke`, `runtime.gateway.reverse.dial`/`hangup`, `runtime.lens.episodes`, `runtime.office.unsubscribe`, `runtime.persona.chat.list`, `runtime.persona.instance.create`, `runtime.skills.installed.get`, `runtime.vision.tag`, `runtime.workspace.assign_realm`/`chat.fold`/`guidance.set`/`recipe.set`; unsure: `runtime.channel.message` (an outside chat-bot gateway may make it); used by another Hermes, not dead: `runtime.gateway.reverse.offer`/`held`/`withdraw` · guess: the sort cannot mark `board.py` or `course.py` dead: unreached while the registry imports them, so each call goes with its feature's move · owner 2026-12-11: keep `runtime.speech.unload` for releasing the reservation of a direction turned off in Eternia, tracked by `RT-PKG-STOPPING-A-SPOKEN-REPLY-FREES-THE-VOICE-FOR-THE-NEXT-ONE` · done when: each listed call is retired or its maker is named on the map · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · DEFERRED 2026-12-11: owner — rows found mid-task wait at the task's bottom for one churn review
- **`RT-PKG-THE-NAMESPACE-BOOTSTRAP-MOVES-BEHIND-THE-INSTALL-DOOR-AT-THE-NEXT-PIN-BUMP` — The namespace bootstrap moves behind the install door at the next bundled-Hermes pin bump, so upstream merges and Eternia reach it only through one door** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-install-and-update2, held from `RT-PKG-THE-FORKS-INSTALL-AND-UPDATE-CODE-LIVES-BEHIND-ONE-DOOR` slice 4c on the coordinator's ruling 2026-12-11) · seen 2026-12-11: Eternia's `installer/hermes/bundled-hermes.lock.json` pins Hermes 75c5913 (desktop) and 28e2758 (phone), neither with `hermes_cli/fork_install/`; Eternia's `scripts/ci/bundled_hermes/common.py` SMOKE_IMPORTS and `packages/agents/eternia_hermes_embedded/python/eternia_phone_entry.py:218` import `hermes_cli._namespace_bootstrap` at those pins, so moving the file now breaks bundle staging and the phone boot · what: Hermes half: `hermes_cli/_namespace_bootstrap.py` (697 lines, needs rewrite) moves into `hermes_cli/fork_install/` split into topic modules (id rules, layout, CLI pre-parse, QA pool lookup, manifest); its 10 features' importers, `hermes_cli/namespace_cmd.py`, the fork line at `hermes_cli/main.py:438`, the bundle profiles and the tests repointed to the door, no shim. Eternia half, ONE change at that bump: both pins moved to a Hermes commit whose door serves `NamespaceRefused` (landed by this lane) plus the two import edits (the phone entry and SMOKE_IMPORTS name `hermes_cli.fork_install` and the submodules the closure needs) · architecture: fork-extraction-runbook "What differs in Hermes" (folder and facade, no re-export shims) · mandate: owner 2026-12-11 "Yes, start them" on the fork extraction runbook · done when: the old path is gone, the map shows the file in its home, Eternia stages both bundles at the moved pins · size: L · waits: launcher `DIST-DESKTOP-INSTALLERS-SHIP-A-HARNESS-WITH-LIVE-MESSAGING` · BLOCKED 2026-12-11: launcher — `DIST-DESKTOP-INSTALLERS-SHIP-A-HARNESS-WITH-LIVE-MESSAGING`: the desktop pin bump (the phone pin moves on its own and must reach a door commit too); a pin bump re-takes the signing lists and belongs to the release flow, not an extraction lane (coordinator 2026-12-11)
- **`FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ` — An upstream release that renames the config lock or the last-good config cache no longer breaks the fork, because upstream publishes both** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.config_last_expanded` and `plugin_config_write_lock` read `hermes_cli.config._CONFIG_LOCK` and `_LAST_EXPANDED_CONFIG_BY_PATH` · architecture: asks upstream for public `hermes_cli.config.config_lock()` and `last_loaded_config(path)`; draft body `docs/agent-runtime-harness/upstream-prs/config-lock-and-last-good-read-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES` — The fork names the env vars a config references with upstream's own parser through a public call, so a change to the ${VAR} grammar cannot drift or break it** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.config_env_ref_pattern`, `config_env_ref_var_name` and `config_credential_env_refs` read `hermes_cli.config._ENV_REF_RE`, `_env_ref_var_name` and `terminal_backends.local_env_policy._config_credential_env_refs` · architecture: asks upstream for public `hermes_cli.config.iter_env_refs(text)` and `terminal_backends.local_env_policy.config_credential_env_refs(raw)`; draft body `docs/agent-runtime-harness/upstream-prs/config-credential-env-refs-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE` — The fork recognizes a profile's credential aliases by upstream's own public rule, so a change to the alias suffixes cannot break it** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.secret_profile_name` and `secret_profile_alias_target` read `agent.secret_sources.registry._active_profile_name` and `_profile_alias_target` · architecture: asks upstream for public `active_profile_name(home)` and `profile_alias_target(var, profile)` exported from `agent.secret_sources`; draft body `docs/agent-runtime-harness/upstream-prs/secret-sources-profile-alias-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-PLUGIN-STATE-SHARES-ITS-WRITE-LOCK` — The fork's plugin settings writes take upstream's plugin-state lock by a public name, so a rename cannot break them** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmupdoors1; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11 at `03d96ed045`: `_upstream_doors.plugin_config_write_lock` reads `hermes_cli.plugins_state._locked_plugin_state` · architecture: asks upstream for public `hermes_cli.plugins_state.locked_plugin_state(path)`; draft body `docs/agent-runtime-harness/upstream-prs/plugin-state-write-lock-body.md`, posted only by the owner; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmupdoors1 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-PROVIDER-SIGN-IN-FLOWS-ARE-PUBLIC` — Eternia's provider sign-ins drive upstream's Codex, xAI, MiniMax and Nous logins by public names, so an upstream rename cannot break signing in** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-providers-3, the providers extraction's step 3b; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11: `agent_runtime/providers/browser_login.py` reached nine private names (`hermes_cli.auth._auth_file_path`, `_persist_provider_state_to_store`, `hermes_cli.auth_codex._codex_device_code_login`, `_save_codex_tokens`, `hermes_cli.auth_codex_browser._codex_browser_login`, `hermes_cli.auth_xai._xai_oauth_device_code_login`, `hermes_cli.auth_minimax._minimax_oauth_login`, `hermes_cli.auth_nous._nous_device_code_login`, `_sync_nous_pool_from_auth_store`); they now go through eight doors under "provider sign-in flows" in `agent_runtime/_upstream_doors.py`; added 2026-12-11 with the provider-access port's deletion: `auth_store_paths` (`_auth_file_path`, `_global_auth_file_path`), read by the providers door's `authentication_owner_stamps`; 2026-12-11 (w1127m-hmdoors-upstream-doors): `hermes_cli.auth._auth_file_path` and `_auth_store_lock`, read by `providers.auth_extensions`, joined them in `agent_runtime/upstream_doors/sign_in.py` · architecture: asks upstream for public names for those flows a public `persist_provider_state(provider_id, state, *, set_active)` and public `auth_file_path()` / `global_auth_file_path()`; draft body `docs/agent-runtime-harness/upstream-prs/provider-sign-in-flows-body.md`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-providers-3 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-PROVIDER-STATUS-READS-ARE-PUBLIC` — Eternia's provider list says a credential's health and the status labels with upstream's own public reads, so an upstream rename cannot break the list** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-providers-3, the providers extraction's step 4; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11: the provider list (`provider_visibility`, moving into `agent_runtime/providers/`) and `agent_runtime/providers/auth_extensions.py` read eight private names (`agent.credential_pool._exhausted_until`, `hermes_cli.auth_commands._classify_exhausted_status`, `_format_exhausted_status`, `_display_source`, `hermes_cli.status._configured_model_label`, `_effective_provider_label`, `_first_env_value`, `hermes_cli.status_auth._API_KEYS`), moved from `hermes_cli/harness_parts/_upstream_doors.py` to the doors under "credential health and the status box" in `agent_runtime/_upstream_doors.py` · architecture: asks upstream for public names for those reads; draft body `docs/agent-runtime-harness/upstream-prs/provider-status-reads-body.md`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-providers-3 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER` — The fork ranks a tied tool search with upstream's own scorer by a public name, so an upstream change to the formula or its statistics cannot split the fork's ranking from upstream's** · group: hermes-runtime-packages · from: `RT-PKG-THE-FORK-READS-EVERY-PRIVATE-UPSTREAM-NAME-THROUGH-ONE-DOORS-FILE` (lane w1127m-hmdoors-chat-tools-3; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/_upstream_doors.py` gets a hook-PR row) · seen 2026-12-11: `_upstream_doors.tool_search_corpus_stats` / `tool_search_bm25_score` read `tools.tool_search_catalog._corpus_stats` / `_bm25_score`, replacing the fork's own BM25 copy in `agent_runtime/chat_tools/tool_search_downstream.py` · architecture: asks upstream for public `corpus_stats` and `bm25_score` (optionally `_gate_token` admitting every tied rarest word, which retires the fork's tie wrapper); draft body `docs/agent-runtime-harness/upstream-prs/tool-search-bm25-scorer-body.md`, posted only by the owner; the doors stay on the shrink-only list until it merges · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-chat-tools-3 · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-SESSION-STORE-PUBLISHES-THE-READS-AND-WRITES-THE-FORK-USES` — The fork reads and writes chat history through public session-store verbs, so an upstream rename inside the conversation store cannot break chats** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/sessions.py` reads the store holder's `_read_all` and `_execute_write`, a handle's `_store`, and eleven SQL helpers of `persistence/sqlite/conversation/_store/` (`_active_clause`, `_row_to_message_dict`, `_dedupe_display_generations`, `_fetch_conversation_rows`, `_rows_to_conversation`, `_check_transcript_write_guards`, `_clone_message_rows`, `_active_transcript_counts`, `_session_turn_lease_key_on_conn`, `_list_row`, `_chain_search_where`, `_NON_CONTINUATION_CHILD_FILTER_SQL`, `_sql_preview_raw`, `_sql_session_last_active`) by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-MCP-CLIENT-PUBLISHES-ITS-SERVER-CACHE-AND-RE-REGISTRATION` — The fork's MCP admission keeps warm servers through public MCP client calls, so an upstream rename in the MCP client cannot break tool admission** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/mcp_client.py` reads `tools.mcp.client._MCP_AVAILABLE`, `_servers`, `_lock`, `tools.mcp.scope._key_name`, `_resolve_server_key`, `tools.mcp.loop._wait_for_server_session_ready` and `tools.mcp.registration._register_server_tools` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-TERMINAL-FILE-AND-APPROVAL-TOOLS-PUBLISH-THEIR-GUARDS-PATHS-AND-TIMEOUTS` — The fork's terminal policy, file tools and approval guardian use public tool helpers, so an upstream rename in those tools cannot break them** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/tool_guards.py` reads `tools.terminal_tool_guards._looks_like_help_or_version_command`, `_strip_quotes`, `tools.terminal_tool._ensure_terminal_env_bridged` and `_get_env_config`, `ProcessRegistry._terminate_host_pid`, `terminal_backends.workspace_paths._resolve_path_for_task` and `approval.smart._verdict_reasoning` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-SKILLS-TOOLS-PUBLISH-THEIR-LOOKUPS-AND-SYNC-HASH` — The fork finds, inspects and publishes skills through public skills-tool calls, so an upstream rename cannot break the skill views** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/skill_lookups.py` reads `tools.skill_manager_tool._find_skill` and the skills tool's walker, lookup and sync-hash helpers the doors hand out by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-AGENT-LOOP-PUBLISHES-ITS-MODEL-COMPRESSION-AND-STREAM-READS` — The fork reads the main model, a model's compression threshold and whether a call streams through public agent-loop calls, so an upstream rename cannot break the context budget or prewarm** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/agent_loop.py` reads `agent.auxiliary_client._read_main_model`, `_read_main_provider`, `_compression_threshold_for_model`, `agent.message_sanitization._sanitize_surrogates`, `agent.turn_api_call._should_stream` and `agent.process_bootstrap._load_openai_cls` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-SUBAGENTS-PUBLISH-THEIR-REGISTRY-AND-DELEGATION-SETTINGS` — The Agent Console lists live subagents and their delegation settings through public subagent calls, so an upstream rename cannot break it** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/subagents.py` reads `agent.subagents.registry._active_subagents`, `_active_subagents_lock`, `_subagent_transport_matches`, `tui_gateway.server._current_session_steer_authority`, `_session_uses_compute_host`, `tui_gateway.methods_subagents._visible_subagent_records`, and the `agent.subagents.config._get_*` knob getters with `spawn._child_compression_cap_tokens` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-GATEWAY-PUBLISHES-ITS-PROCESS-AND-DELIVERY-STATE` — The fork reads pid liveness, async delivery and cron pools through public gateway calls, so an upstream rename cannot break the serve registry or delivery** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/gateway_state.py` reads `gateway.status._pid_exists`, `gateway.session_context._SESSION_ASYNC_DELIVERY`, `_UNSET`, `gateway.run._AGENT_PENDING_SENTINEL` and `cron.scheduler._parallel_pools` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-THE-CLI-PUBLISHES-PROFILE-ROOTS-AND-DOCTOR-SECTIONS` — The fork finds profile roots and writes doctor sections through public CLI calls, so an upstream rename cannot break the snapshot or doctor** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/cli_home.py` reads `hermes_cli.profiles._get_profiles_root`, `_get_default_hermes_home`, `_iter_named_profile_dirs` and `hermes_cli.doctor_report._section` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-MODEL-TRANSPORTS-PUBLISH-CACHE-KEYS-REASONING-CAPS-AND-GGUF-HEADERS` — The fork routes prompt caches, reads reasoning levels and local model headers through public transport calls, so an upstream rename cannot break the model picker or caching** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/model_transports.py` reads `agent.transports.codex._bounded_prompt_cache_key`, `_cache_scope_from_session_id`, `_content_cache_key`, `_profile_declared_efforts`, `hermes_cli.models_reasoning_caps._load_reasoning_caps_disk`, `_save_reasoning_caps_disk`, `_REASONING_CAPS_DISK_TTL_SECONDS` and `hermes_cli.local_runtime.gguf._read_part`, and since the providers' reaches moved in `hermes_cli.codex_models._ranked_slugs` and `_add_context_variants` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-CREDENTIALS-PUBLISH-THE-ANTHROPIC-LADDER-AND-ACCOUNT-USAGE` — The fork picks a credential source and reads account usage through public credential calls, so an upstream rename cannot break the provider cards or usage gauges** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/credentials.py` reads the six rungs of `agent.anthropic_credentials` (`_first_env`, `_available_anthropic_token`, `_prefer_refreshable_claude_code_token`, `_resolve_anthropic_pool_token`, `_resolve_claude_code_token_from_credentials`, `_get_hermes_oauth_file`), `agent.account_usage._fetch_anthropic_account_usage`, `_fetch_codex_account_usage`, `_fetch_openrouter_account_usage`, `_codex_snapshot_identity`, `hermes_cli.auth._load_auth_store`, `hermes_cli.auth_constants._decode_jwt_claims` and `agent.credential_pool._is_manual_source`, and since the providers' reaches moved in (same lane) `hermes_cli.auth_codex._read_codex_tokens`, `_pool_codex_credential`, `_codex_access_token_is_expiring`, `hermes_cli.auth_commands._normalize_provider` and `_provider_base_url` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`FH-UP-LOCAL-TRANSCRIPTION-PUBLISHES-ITS-CONFIDENT-TEXT-JOIN` — The fork's speech service joins Whisper's confident segments with upstream's public rule, so an upstream rename cannot break transcription** · group: hermes-runtime-packages · from: `RT-PKG-THE-DOORS-ONTO-UPSTREAM-INTERNALS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-upstream-doors, the doors older than the ruling; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in the doors gets a hook-PR row) · seen 2026-12-11: `agent_runtime/upstream_doors/transcription.py` reads `speech.transcription.local._join_confident_segments` by private name, each a door older than the ruling (the held widening rows in `upstream-footprint-ledger.md`) · architecture: asks upstream for public names for those reads; draft body owed under `docs/agent-runtime-harness/upstream-prs/`, posted only by the owner; the doors stay on the shrink-only list until it merges, then each door calls the public name and its W0-G6 rows leave `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the doors' private rows are gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-upstream-doors · waits: owner-ruling · DEFERRED 2026-12-11: waits for the owner to open the PR
- **`RT-PKG-WORKS-REMOTE-DISPATCH-TAKES-ITS-DIAL-FROM-THE-TRANSPORT` — Asking an agent on another of your devices dials through the transport, so the dial can leave devices and pairing never reaches up to the serve** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-devices3, 2026-12-11) · what: tools/agent_chat_remote.py and tools/agent_chat_dispatch/remote.py (feature work, L2) import devices.dial_peer; moving the dial to peer_calls (L4) made W0-G6 flag work|peer-calls, so the dial stayed in devices with its one serve edge (devices|serve 4). Fix: the remote dispatch takes its dialler from its caller (the serve-side entry, as media_proxy already allows), then gateway_peers/dial.py moves to agent_runtime/peer_calls/ · architecture: fork-extraction-runbook.md (facades, downward imports only) · size: S · DEFERRED 2026-12-11: waits on the work extraction lane · waits: RT-PKG-RUNNING-WORK-AND-THE-TODO-BOARDS-BECOME-TWO-FEATURES
- **`RT-PKG-THE-MAP-AND-LEVEL-STORES-LIVE-IN-THE-OFFICE-THAT-SERVES-THEIR-CALLS` — Saving a map or a level is one office call, so its compare-and-set lives in the feature, not in the RPC method** · group: hermes-runtime-packages · from: `RT-PKG-THE-MISSION-BOARD-THE-OFFICE-FLOOR-AND-FLOW-CHARTS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR-EACH` (lane w1127m-hmdoors-places, RPC thinning) · seen in code 2026-12-11: `runtime.map.*` and `runtime.level.*` are the office feature's calls on the map, but `MapStore` / `LevelStore` live in realms' `agent_runtime/map_sync.py` / `level_sync.py`, and `serve_rpc/map.py` (`runtime.map.set` 83, `.clear` 46 lines) and `serve_rpc/level.py` (`runtime.level.set` 73, `.clear` 50) hold the label/name check and the compare-and-set themselves · proposal: the map and level stores (not their realm-sync family halves) move into `agent_runtime/office/` behind its door, and the four methods thin to one save/remove call as `runtime.prefab.set` / `.clear` did (`PrefabStore.save` / `remove`) · architecture: fork-extraction-runbook.md (RPC methods are the wiring; code moves into the feature whose job it is); the office does-line already names workspace levels and maps · done when: no serve_rpc map/level method reads a store and compares a sha itself, and the stores sit behind the office door · size: M · waits: TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES · DEFERRED 2026-12-11: waits at the task's bottom for the churn review (lane-filed)
- **`RT-PKG-A-SHELF-COMPARE-AND-SET-HOLDS-ITS-SHELF-WHILE-IT-COMPARES` — Two saves of one prefab, map or level based on the same version cannot both win** · group: hermes-runtime-packages · from: `RT-PKG-THE-MISSION-BOARD-THE-OFFICE-FLOOR-AND-FLOW-CHARTS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR-EACH` (lane w1127m-hmdoors-places) · read in code 2026-12-11 (not reproduced): `agent_runtime/office/prefabs.py` `PrefabStore.save` / `remove` read the stored bytes, compare the caller's `expect_sha256` and then write with no lock held (the same read-compare-write the map and level methods do in `serve_rpc/map.py` / `level.py`), so two writers holding the same sha can both pass the compare and the later write silently replaces the earlier · proposal: hold one named per-shelf lock from the store's lock catalogue (`agent_runtime/store/locks.py`) across the compare and the write · architecture: the store's named locks; office feature only · done when: a test racing two saves on one expected sha sees exactly one `sha256_mismatch`, killing mutation named · size: S · waits: TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES · DEFERRED 2026-12-11: waits at the task's bottom for the churn review (lane-filed)
- **`RT-PKG-PAIRING-READS-THE-LIVE-LISTENER-WITHOUT-REACHING-INTO-THE-SERVE` — A pairing code names the live listener port from a published discovery record, so device code never reaches up into the serve's socket lock** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-devices5, 2026-12-11) · seen 2026-12-11 (read in code): `agent_runtime/devices/gateway_endpoints/candidates.py` (the devices file sorted needs rewrite) `listener_endpoint` imports `serve_socket.owner_lock.read_socket_owner` and the private `_owner_pid_alive` to read the serve's owner sidecar `gateway` block (written by `hermes_cli/harness_parts/serve/boot_phases.py` through `gateway_listener.owner_gateway_entry`); it is one of the 3 sites behind W0-G6 `devices|serve`; `read_socket_owner` has 11 callers, so moving it is the serve's work, not a devices slice · what: the owner sidecar's path and read (`socket_owner_path`, `read_socket_owner`, the record parse) move down to `install_roots` as this root's published-serve discovery record (the serve's owner lock still writes it); `candidates.listener_endpoint` reads it through the install-roots door and asks liveness through `upstream_doors.pid_exists` (what `serve_registry.pid_alive` already calls); W0-G6 `devices|serve` 3 -> 2 in the same commit · architecture: fork-extraction-runbook.md (downward imports only, facades) · size: M · DEFERRED 2026-12-11: waits on the serve extraction (it moves serve_socket files) · waits: `RT-PKG-THE-RUNTIMES-FLAT-MODULES-MOVE-INTO-THEIR-DOMAIN-PACKAGES`
- **`RT-PKG-THE-CONFIG-SWITCH-AND-PLUGIN-COMMAND-UPSTREAM-PRS-ARE-REDONE-FROM-THE-MOVED-FILES` — The config-switch reader and the manifest-declared plugin commands are offered upstream again, cut from the moved files, later, not now** · group: hermes-runtime-packages · from: `RT-PKG-THE-INSTALL-FILES-HELD-AT-THEIR-UPSTREAM-PR-PATHS-MOVE-BEHIND-THE-INSTALL-DOOR` (lane w1127m-hmdoors-install-and-update3) · seen 2026-12-11: upstream PRs NousResearch/hermes-agent #128843 (the `config_switch` reader, branch `feat/config-switch-keys`) and #128648 (manifest-declared plugin CLI commands, `parent=`, branch `feat/plugin-cli-commands`) were closed 2026-12-11 by main on the owner's word, and their files moved into `hermes_cli/fork_install/` · what: re-cut both PRs from the files at their new home when the owner opens an upstream PR lane; until then the upstream footprint ledger's rows and `FORK-18-CARRIED-PR-PAIRS` that waited on #128843 or #128648 wait on this row, and their `tests/fixtures/carried_prs.json` entries are dropped (a closed PR carries no hunk; the reviewed fragments stay in git history) · architecture: fork-extraction-runbook.md "Adding a feature" step 1 (the owner opens upstream PRs; bodies drafted under `docs/agent-runtime-harness/upstream-prs/`) · mandate: RULED 2026-12-11: owner, in chat through coordinator w1127m (brief hmdoors-install-and-update3), on the files held at their upstream-PR paths: "just move them, delete the pr and mark it has to be redone later not now" · done when: both are open upstream again from the moved files and the ledger rows name the new PRs · size: S · waits: owner-ruling · DEFERRED 2026-12-11: owner — "has to be redone later not now"; waits for the owner to open an upstream PR lane
- **`RT-PKG-THE-MCP-OPERATING-MANUALS-SAY-WHEN-THEIR-INSTALLED-COPY-IS-OLDER-THAN-THE-SHIPPED-ONE` — The MCP operating manuals (launcher-mcp-operations, eternia-level-editing) say again when the installed copy is older than the one Hermes ships, instead of never** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-skillptr3, while working `RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES`) · seen 2026-12-11 (read in code, lane branch `lane/w1127m-skillptr3` at `7e9023d43e`): `agent_runtime/skills/freshness.py` `stale_skill` found the manuals' shipped copy only through the promotion provenance; with the promotion copy deleted (owner ruling 2026-12-11, no promotion copy) the only shipped source left is a built-in harness skill's own package (`harness_skill_source_package`), so the stale clause in `agent_runtime/mcp_admission/outcomes.py` never fires for the manuals; `tests/agent_runtime/test_skill_freshness.py` now fakes them as harness skills · siblings checked: no other skill used the provenance as its shipped source · do: either give the manuals a real shipped source (ship them as harness skills) or delete the freshness check and its stale clause · architecture: L2 skills (`agent_runtime/skills/freshness.py`, door `agent_runtime/skills/__init__.py`); `agent_runtime/mcp_admission/` reads it through that door · mandate: none needed (restores a lost check) · DEFERRED 2026-12-11: found mid-task by lane w1127m-skillptr3; waits at the task bottom for the churn review after the row it came from · waits: `RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES`
- **`RT-PKG-A-MERGED-AGENT-KEEPS-THE-NEWER-SESSION-NAME-AND-PROFILE-AND-A-TEST-SAYS-SO` — When two copies of one agent are merged, a test proves the kept row takes the newer conversation, display name and profile, so a change that keeps the older one is caught** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-agents-5, slice 7d-3) · seen 2026-12-11 at `28a8d6b5be` (mutation run): making `persona_instance_identity._legacy_surface_wins` always False survives every reconcile test, so the newer-surface rule of the instance fold is unguarded · proposal: one door test through `reconcile_persona_instances` with two rows of one alias, the newer holding a different session, name and profile, asserting the canonical row carries the newer three (killing mutation: `_legacy_surface_wins` returns False) · architecture: agents door test, no production change · done when: that mutant goes red · size: S · DEFERRED 2026-12-11: rows found mid-task wait at the bottom · waits: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR`
- **`FH-UP-PET-ART-PUBLISHES-FIT-TO-CELL` — Character sheet cells are fitted by upstream's public cell-fit rule, so an upstream rename cannot break drawing a character** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::fit_to_cell` reads `agent.pet.generate.atlas._fit_to_cell` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.fit_to_cell`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-CLEAR-TRANSPARENT-RGB` — Character sheets clear see-through pixels by upstream's public residue rule, so an upstream rename cannot break saving a sheet** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::clear_transparent_rgb` reads `agent.pet.generate.atlas._clear_transparent_rgb` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.clear_transparent_rgb`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-ERASE-LONG-AXIS-LINES` — Character strips lose stray floor and divider lines through upstream's public eraser, so an upstream rename cannot break cropping poses** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::atlas_erase_long_axis_lines` reads `agent.pet.generate.atlas._erase_long_axis_lines` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.erase_long_axis_lines`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-FRAME-X-RANGES` — Character poses are cropped at upstream's public frame bounds, so an upstream rename cannot break finding where each pose starts and ends** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::atlas_frame_x_ranges` reads `agent.pet.generate.atlas._frame_x_ranges` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.frame_x_ranges`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-SEVER-EXPECTED-GUTTERS` — Touching character poses are split by upstream's public gutter cut, so an upstream rename cannot break cropping them** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::atlas_sever_expected_gutters` reads `agent.pet.generate.atlas._sever_expected_gutters` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.atlas.sever_expected_gutters`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-SPACING-SPEC` — Character drawing prompts space their poses with upstream's public spacing math, so an upstream rename cannot break asking for a sheet** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::prompt_spacing_spec` reads `agent.pet.generate.prompts._spacing_spec` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.prompts.spacing_spec`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-ASSUMED-STRIP-WIDTH` — Character drawing prompts name the strip width from upstream's public constant, so an upstream rename cannot break asking for a sheet** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::prompt_assumed_strip_width` reads `agent.pet.generate.prompts._ASSUMED_STRIP_WIDTH` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.prompts.ASSUMED_STRIP_WIDTH`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`FH-UP-PET-ART-PUBLISHES-BACKGROUND` — Character drawing prompts ask for upstream's public chroma-key background, so an upstream rename cannot break cutting the character out** · group: hermes-runtime-packages · from: `RT-PKG-YOUR-AGENTS-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (lane w1127m-hmdoors-agents-5; RULED 2026-12-11 (owner, "Yes, both"): each private upstream reach in `agent_runtime/upstream_doors/` gets a hook-PR row) · seen 2026-12-11 at `ee7ca78c2d`: `agent_runtime/upstream_doors/pet_art.py::prompt_background` reads `agent.pet.generate.prompts._BACKGROUND` by private name (moved from `agent_runtime/agents/characters/charsheet/_upstream_doors.py`, a door older than the ruling; the held widening row in `upstream-footprint-ledger.md`) · architecture: asks upstream for public `agent.pet.generate.prompts.BACKGROUND`; PR #129700 (open, `widen/pet`, Closes #129699) already asks for it; the door stays on the shrink-only list until it merges, then the door calls the public name and its W0-G6 row leaves `tests/fixtures/import_layers_grandfathered.json` · done when: upstream merged it (or refused it) and the door's private row is gone from the fixture · filed 2026-12-11 by w1127m-hmdoors-agents-5 · waits: owner-ruling · DEFERRED 2026-12-11: waits for upstream to merge PR #129700
- **`RT-PKG-MAKING-CHARACTERS-AND-PETS-RUNS-BEHIND-THE-AGENTS-DOOR-AND-THE-CLI-ONLY-CALLS-IT` — Drawing a character and installing or browsing pets runs behind the agents door, so the RPC methods and the command line call one feature instead of the RPC reaching into command-line code** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-agents-5, slice 8b RPC thinning) · seen 2026-12-11 at `3b7b16a6ef`: serve_rpc's runtime.characters.base and the other character generation verbs, runtime.pets.gallery/sprite/install and runtime.persona.instance.update_profile run harness-cli (L5) handlers (`hermes_cli.harness_parts.characters.operation`, `pets_commands.pets_operation_result`, `persona.instance_commands.update_profile_operation_result`) and read the private `characters.auto._CHARACTERS_AUTO_STEPS`, an RPC importing an inner module of a higher feature · proposal: the generation steps, the auto table, the operation table and the pet verbs (~2,000 lines of hermes_cli/harness_parts/characters/ and pets_commands) move into agent_runtime/agents/characters/ behind the agents door, the CLI handlers and the RPC methods become thin callers · architecture: fork-extraction-runbook.md (RPC methods are the wiring; other features reach only facades); no upstream edit · done when: no serve_rpc method imports hermes_cli.harness_parts for characters, pets or the profile update, and the CLI verbs call the agents door · size: L · DEFERRED 2026-12-11: rows found mid-task wait at the bottom · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`
- **`RT-PKG-THE-PERSONA-READS-GET-THE-SKILL-RESOLVER-THROUGH-THE-PROMPT-OBSERVABILITY-DOORS-PUBLIC-NAME` — The persona list and detail calls get the skill resolver under a public name on the prompt-observability door, so no RPC reads a private name off another feature** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-agents-5, slice 8b) · seen 2026-12-11 at `3b7b16a6ef`: serve_rpc/reads.py runtime.persona.list and runtime.persona.get import `prompt_observability._SkillObservabilityResolver`, a private name on the door (agents cannot take it, L2 below L3) · proposal: publish it as `SkillObservabilityResolver` on the prompt-observability door and repoint its readers · architecture: facade hygiene, prompt-observability feature · done when: no reader outside prompt_observability names `_SkillObservabilityResolver` · size: S · DEFERRED 2026-12-11: rows found mid-task wait at the bottom · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`
- **`RT-PKG-THE-SLOT-SETUP-SHEET-STOPS-READING-THE-OLDER-WRITERS-RECIPE-FIELDS` — The slot setup sheet reads only the repository recipe block, so Hermes stops answering the older in-document recipe fields beside it** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (found by lane w1127m-hmdoors-workspaces-2, workspace_slot_recipe_store rebuild) · seen 2026-12-11 in code: `agent_runtime/workspaces/slots/workspace_slot_recipe_store.py` `_slot_checklist` still answers `edited_at` / `edited_by` from an older writer's in-declaration `recipe` ("kept for Eternia's Set up until it moves", plan slot-setup-recipe §6 slice 3) and `show_recipe` keeps the `ready` / `checklist` / `steps` / `blocking` / `notes` readiness fields "until it reads the new block"; siblings checked: `workspace_slots_sync` drops the in-declaration recipe on pull already · proposal: once Eternia's Set up reads only the `recipe` block, drop the older fields from the `runtime.workspace.recipe.show` answer (no legacy rule: an older Eternia just shows the new block) · architecture: fork-extraction-runbook.md "No legacy paths"; a wire change to runtime.workspace.recipe.show, so the Eternia caller moves first · done when: recipe.show answers no edited_at / edited_by and no readiness mirror, and Eternia's Set up still renders · size: S · DEFERRED 2026-12-11: waits for `RT-PKG-WORKSPACES-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (rows found mid-task wait at the bottom) · waits: `RT-PKG-WORKSPACES-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR`
- **`RT-PKG-A-SLOT-DECLARATION-ASKS-THE-REALMS-DOOR-FOR-THE-PUBLISH-RIGHT` — Declaring a workspace's slots asks the realms feature's door whether you may publish, instead of reaching into realm sync's private check** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (found by lane w1127m-hmdoors-workspaces-2, workspace_slots rebuild) · seen 2026-12-11 in code: `agent_runtime/workspaces/slots/workspace_slots.py` `require_publish_right` imports `agent_runtime.realm_sync.git._authorize` (a private name, inner module) and `realm_sync.models.RealmSyncError`; siblings checked: the other workspaces modules reach realms only through `agent_runtime.realm_sync` names · proposal: the realms door publishes one `may_publish(realm, credential)` answer and `require_publish_right` calls it (realms is extracted later; the edge is workspaces -> realms, inside the 1-cycle) · architecture: fork-extraction-runbook.md "Other features reach only facades too" · done when: no workspaces module imports realm_sync.git · size: S · DEFERRED 2026-12-11: waits for `RT-PKG-WORKSPACES-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (rows found mid-task wait at the bottom) · waits: `RT-PKG-WORKSPACES-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR`

## Tasks — 2026-11-09 (owner: every row belongs to a task; plan QUEUE_TASKS_AND_SUBTASKS)

- **`TASK-HERMES-TEST-ISOLATION` — Agent engine tests: a run never hangs, leaks onto your machine or breaks on Windows** · task: hermes-test-isolation · 2 subtasks on 2026-11-16 (2 deferred; w1115e-ts closed FH-SEAL-LEFTOVER-THREADS-AND-CHILDREN DONE 3c2769a425); was "3 subtasks on 2026-11-16 (2 deferred, 1 ready: `FH-SEAL-LEFTOVER-THREADS-AND-CHILDREN`, scoped to its four leakers by review w1115e.18)" · review w1118a.66: passed `FH-FU-THE-SLOT-SETUP-SHELL-TESTS-FAIL-ON-WINDOWS` (READY, REQUIRES windows, test-only) · DEFERRED 2026-11-16: every open subtask is deferred (FORK-LANE-HOMES-REAL-PATH; FORK-P0-VALIDATED-SUITE-FROZE closed stale 2026-11-19) · waits: `FORK-LANE-HOMES-REAL-PATH` · reopened 2026-11-15 (w1115e-h8): its DEFERRED status was stale — FH-REKEY-CENSUS-BRAIN-WORKTREE-RED-ON-WINDOWS (READY 2026-11-13) and FH-AGENT-TESTS-READ-THE-REAL-INSTALL-FACTS (READY, reviewed w1115e.5) are open under it · reopened 2026-11-12: owner — deferred-task review, batch 1: "Yes, as recommended" — five of its rows are ready, two of them Windows test failures · was dEFERRED 2026-11-10: every subtask is deferred · unblocked 2026-11-10: owner deferral triage ("rest of the triage is good") reopened `RT-WRITING-COMMAND-HOME-SKELETON`; 9 deferred rows archived · handoff 2026-11-09: w1109a-hm-iso closed FH-LIVE-GUARD-PATH-READ-AS-SPAWN (3e0292cfe4) and FH-WORK-STORE-FIXTURE-LOST-IN-ONE-PROCESS (147d9316f6, a pytest 9.1 Dir-node conftest bug fenced by regrouping args); the two READY rows left (RT-WINDOWS-BASELINE-REGRESSIONS, FH-PYTEST-HOME-BIN-LEAKS-INTO-USER-PATH) need a Windows box, their rows carry the steps · handoff 2026-11-10 (w1110a-org): recounted — `FORK-BUNDLE-PROFILES-SDK-PACK-TEST-HANGS` (READY, filed today) was uncounted, and `FORK-NEMO-PYD-OLD-DELETE` (delete the retired shared test venv) moved in from embedded-hermes · handoff 2026-11-10 (w1110b-hm): closed FORK-BUNDLE-PROFILES-SDK-PACK-TEST-HANGS (137f34928f: nothing waited, a CPU-bound closure walk that re-parsed every installed METADATA per walk; memoized, reproduced timeout at a 1/16 core share now passes); READY left: FH-GUARD-PROBE-SCAN-RED-WINDOWS (a Windows box) · handoff 2026-11-10 (w1110d-hm2): closed RT-WRITING-COMMAND-HOME-SKELETON (2a10c0de0c: the control's SOUL.md expectation was stale on a box whose git reads no checkout identity; qualified both ways); no READY subtask left — every remaining subtask is DEFERRED · handoff 2026-11-12 (w1112a-hmtests): closed FH-WORK-WRITER-TZSET-WINDOWS-RED (f36529afb51: the day zone is injectable, no tzset) and FH-GROUP-COMPUTE-QUESTION-RED-WINDOWS (cdedd83a44b: a room view no longer waits on a member dispatch in flight); FH-MAIN-RED-SPAWN-FENCE-TOOL-NOT-ARGV0, FH-MAIN-RED-SILENT-PACKAGE-PATCHES-THREE and FH-MAIN-RED-SAFE-MODE-TIMEOUT were stale, closed on 366fc0773d, 71d93d0079 and f562dfe61c; no READY subtask left, claim released · reopened 2026-11-13 (w1112b-hm5): FH-MAIN-RED-COMMAND-DISCOVERY-SERVE-GUARD (READY) moved in from TASK-UPSTREAM-LOAD-FLAKES (review batch 6 §0) · handoff 2026-11-13 (w1112b-hm6): closed FH-MAIN-RED-COMMAND-DISCOVERY-SERVE-GUARD (5e33173642: the guard admits a `serve --isolated` whose HERMES_HOME and HOME are both re-homed; the discovery test passes, its strict xfail dropped); no READY subtask left, claim released · handoff 2026-11-16 (w1115e-fh): reopened: its DEFERRED was stale — FH-CHILD-STARTUP-FINDER-AND-SPAWN-STAND-INS-RECURSE (READY, reviewed w1115e.31) is open under it; 3 subtasks (1 ready, 2 deferred) · handoff 2026-11-16 (w1115e-fh): closed FH-CHILD-STARTUP-FINDER-AND-SPAWN-STAND-INS-RECURSE DONE e85721d9f1; 2 subtasks left, both deferred · triage 2026-11-19 (w1118a-triH): owner said "do all the deffered too actually see if it should be archived, its stale and should be archived or we should undefer it" — closed `FORK-P0-VALIDATED-SUITE-FROZE` as stale (ADR 0016 retired the whole-tree run that froze; the 2026-10-16 whole-tree gate and the 2026-10-17 every-file-alone pass ran its four files after the freeze) and `FH-WORK-ROW-SCRIPT-FOUR-REDS-ON-MAIN` as churn ("check for churn too"; a red on main is not a row); 1 subtask left, `FORK-LANE-HOMES-REAL-PATH`, kept deferred for the owner's workstation sitting; the task stays DEFERRED, waiting on it alone
- **`TASK-PREPUSH` — Agent engine checks: pre-push, CI and the full suite run fast and alike on every machine** · task: prepush · after review w1118a.84 2026-11-21: passed `FH-PREPUSH-TOUCHED-RAN-60-S-ON-SIXTEEN-CONFIG-AND-PROVIDER-TEST-FILES` narrowed (re-time two whole-fork walk files first, budget not raised; folds lane w1118a-tree's 66.9 s snapshot-fence sighting) and set this task READY, as review w1118a.27 D2 did under the owner's 2026-11-19 ruling: a task with a reviewed READY subtask is READY; one subtask more than the counts that follow · after review w1118a.83 2026-11-21: passed `FH-PREPUSH-TOUCHED-RAN-OVER-ITS-60-S-ON-THE-PHONE-WHEEL-SESSION-TEST` as a repeat of archived `FH-PREPUSH-TOUCHED-OVER-BUDGET-ON-THE-EMBEDDED-PHONE-SESSION-FILE` (READY XS: re-time first, budget not raised); one subtask more than the counts that follow · review w1118a.34: `FH-PREPUSH-TOUCHED-KILLS-THE-REAL-CLOSURE-BUNDLE-TESTS` (filed by w1118a-hbundle) triaged out as churn and DEFERRED for the owner; the task stays DEFERRED · 1 subtask open on 2026-11-16 (`FH-CI-MAIN-LARGE-RUNNER-QUEUE`, DEFERRED; w1115e-q4 closed `FH-PREPUSH-DOC-CITE-OVER-BUDGET-UNDER-LOAD` as churn, owner 2026-11-16 "sounds good" on review w1115e.19; w1115e-rr2 closed FORK-PR-RUN-TESTS-PARALLEL into FH-UPSTREAM-PRS-REBASE-V0231; earlier: w1114a-hfix2 closed `TOOL-FIVE-TESTS-UNWIND-THE-TEST-SANDBOX` and `FH-PREPUSH-DOC-CITE-REDS-UNDER-LOAD`, w1114a-hprepush closed `FH-PREPUSH-SKIPS-NAME-CENSUS-ON-PYTHON-CHANGE`; the 5 ready all need an idle Windows box) · w1118a-hfh2 closed the overrun-line subtask (9dc3831ac4: the line names a live row or this task, never a retired ID); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.26 D2: set the task READY; why: a task with a reviewed READY subtask is READY by the grammar, and this changes only the task's line, not the owner's deferral of the CI row; rejected: leaving it DEFERRED, which hides a takeable subtask · was deferred 2026-11-16 while its one open subtask was the owner-deferred CI row · reviewed 2026-11-19 w1118a.26 · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hfh2: back to DEFERRED once its READY subtask closed; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · w1118a-hfh3 closed the pushed-lane-branch close subtask (53b51dd55d: a row op lands on main and both close guards check origin/main); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.27 D2: set the task READY; why: it now holds a reviewed READY subtask, and only the task line changes; rejected: a new task for one row (a new task needs two subtasks) and leaving it DEFERRED · was deferred 2026-11-19 by w1118a-hfh2 when its overrun-line subtask closed · reviewed 2026-11-19 w1118a.27 · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hfh3: back to DEFERRED once its READY subtask closed, as w1118a-hfh2 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · waits: `FH-CI-MAIN-LARGE-RUNNER-QUEUE` · review w1118a.62: passed `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE`; closed DESKTOP-QJ7DDV2's two loaded-box overrun rows under the owner's rule that a slow push check is recorded as owed, not a row; two subtasks fewer than the counts that follow · RULED 2026-11-20: owner said "sure make sure it not churn first" (asked whether to reopen this task for `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE` alone) — coordinator churn check: not churn, it restores the recorded proof that the agent-create security backstop is tested (a correctness gain, size S); `FH-CI-MAIN-LARGE-RUNNER-QUEUE` stays the owner's deferral · was READY 2026-11-20 for that row · w1118a-hrt3 closed `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE` DONE b8a965170a (hh13 targets `service_backstop(self.caller, method=self.METHOD)`, seen red under its mutation; landed 70ef963fbf); one subtask fewer than the counts that follow · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hrt3: back to DEFERRED once its READY subtask closed, as w1118a-hfh2 and w1118a-hfh3 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · review w1118a.63: filed and passed `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` (D1, READY); closed `FH-PREPUSH-TOUCHED-OVERRAN-WITH-44-NAMED-TEST-FILES` under the owner's rule that a slow push check is recorded as owed (D4) · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.63: the task READY again, since a reviewed READY subtask makes it so (review w1118a.26 D2) · RULED 2026-11-20: owner said "go as reccomended" (keep TASK-PREPUSH open for FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR only) · handoff 2026-11-20 (w1118a-hprep): was READY 2026-11-20 for `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` (review w1118a.63 D1) · w1118a-hprep closed `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` DONE 95cb5eba4f (the eight claims re-anchored and each seen KILLED by its own test; prepush runs the anchor test in the touched lane when the registry or a claimed file changes, 2.4 s there); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hprep: back to DEFERRED once its READY subtask closed, as w1118a-hfh2, w1118a-hfh3 and w1118a-hrt3 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · handoff 2026-11-22 (wave-start sweep w1122b-sweep): closed the gates hang-guard row as churn on the owner's 2026-11-15 call (iii) precedent and filed the design question `FH-A-PUSH-CHECK-THAT-RUNS-LONG-ON-A-BUSY-BOX-ASKS-FOR-NO-QUEUE-ROW` (DECISION): prepush's own overrun line asks for a new row under this task for every overrun, and since 2026-11-15 eleven such rows were closed as churn by the owner or by reviews on his precedent; open now: that DECISION, `FH-CI-MAIN-LARGE-RUNNER-QUEUE` and `FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT` (both DEFERRED, the owner's) · DEFERRED 2026-11-22: owner — its open subtasks FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT are both the owner's deferrals · RULED 2026-11-21: owner — "yea lets do it" (asked whether to wake TASK-PREPUSH so its push-time rows can run); FH-CI-MAIN-LARGE-RUNNER-QUEUE stays DEFERRED as launch-v1 work (owner 2026-11-19) · handoff 2026-11-10: w1110c-hmprepush closed LINE-ENDINGS-MEMO-RED-WINDOWS (7b3e61beeac) and cut the Windows gates step 98 s red -> 32 s (9d87a13109c) and made heavy files shard on Windows (60cb78a0020); the 4 READY rows left are measurement work for an idle Windows box: GATES-OVER-BUDGET (start-up cost, not a gate), TOUCHED-NAMED-HEAVY-OVER-BUDGET (one 36 s room test), and the new PREPUSH-SH-TEST-SLOW-WINDOWS and DOC-CITE-OVER-BUDGET · handoff 2026-11-10 (w1110c-hm2): closed HELPER-NAME-ANSWER-TWO-OWNERS (ca01c1e694e) and DOC-CITE-OVER-BUDGET (23b58f843ce, a suffix index; idle 1.9 -> 1.5 s), refuted PREPUSH-SH-TEST-SLOW-WINDOWS (designed waits, already sharded by 60cb78a0020), cut the row guard 3.75 -> 1.63 s toward GATES-OVER-BUDGET (92d119a3f68; gates 16.2 s at load 3, still over its 10 s budget on Windows start-up), filed CENSUS-OVER-BUDGET (36.3 s at load 14); READY left: GATES-OVER-BUDGET and CENSUS-OVER-BUDGET (need an idle Windows box, load < 2), TOUCHED-NAMED-HEAVY-OVER-BUDGET (untouched: speed the 36 s twelve-member room test) · handoff 2026-11-10 (w1110c-hm3): closed TOUCHED-NAMED-HEAVY-OVER-BUDGET (5cd83a166db: twelve-member test 35-38 s -> 23-25 s at CPU ~95 %) and verified WINDOWS-EOL-COLD-ARGV cold (e40ba3032b); filed EOL-GATE-COLD-TIMEOUT; READY left need an idle Windows box: GATES-OVER-BUDGET, CENSUS-OVER-BUDGET, WORK-V1-CLAIM-GATES-WINDOWS-BUDGET, plus EOL-GATE-COLD-TIMEOUT · handoff 2026-11-10 round 2 (w1110c-hm3, box at CPU 100 %): 8 -> 5 python starts before the first test (60ae94b5331) and imports found once per tree (11e28051026, no measured win); prepush on 11e28051026 still kills gates at 22.0 s (load 101) — the rest waits on `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` (owner decision) and idle-box readings; filed `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP`; touched step 85.3 s (load 64) and 68.5 s (load 61) here, all `tests/agent_runtime/test_discussion_runtime.py` (41-59 s alone) — belongs on w1110c-hmssh's `FH-PREPUSH-TOUCHED-OVER-BUDGET` once it lands; claim released · handoff 2026-11-10 (w1110c-hm3b): `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` ruled fork-side and worked — the bundled runner's leftovers scan 37.5 s -> 3 s (ab80b93d269); the gates stay per-file until the bundled runner has a small-run path (~20 s of landing-gate work); claim released · handoff 2026-11-10 round 2 (w1110c-hm3b): closed `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` (171b40979aa) — the gates run as bundles via `run_tests_bundled.sh --small`, 17.7-19.5 s vs 22.7-25.9 s per-file at CPU 80-93 %, still over the 10 s gates budget (`FH-PREPUSH-GATES-OVER-BUDGET`); claim released · handoff 2026-11-11 (w1110d-hmprepush, Linux): closed LINUX-BOX-NO-NODE-UPSTREAM-REDS, LINUX-BOX-NO-RIPGREP-SEARCH-REDS and LINUX-SOURCE-UPDATE-FILES-RED-ON-MAIN (57b6119257: host-tool reds skip by id-mark, update_finish's agent_runtime reds strict-xfail); EOL-GATE-COLD-TIMEOUT fixed for a cold memo (c929a655bd, cold fixture 7.5-9.5 s -> 3.9 s here), Windows cold run owed; the 5 READY rows left all need an idle Windows box (REQUIRES windows), with Linux readings on CENSUS (profile), GATES (Linux also overran at load 28), WORK-V1-CLAIM and TOUCHED · triage 2026-11-19 (w1118a-triH): owner said "check for churn too" — closed `FH-PREPUSH-TOUCHED-KILLS-THE-REAL-CLOSURE-BUNDLE-TESTS` and `FH-DUPLICATE-LITERAL-GATE-RED-ON-THE-GIT-PORT` as churn; `FH-CI-MAIN-LARGE-RUNNER-QUEUE` kept deferred as launch-v1 work (owner "the launch v1 tasks should remain deffered imho"); the task stays DEFERRED on it · handoff 2026-11-20 (w1118a-fulltime-hm): w1118a-fulltime-hm closed FH-DAILY-RUN-TIMES-EVERY-TEST (5abc9af657: the daily run times every test); back to DEFERRED on FH-CI-MAIN-LARGE-RUNNER-QUEUE · handoff 2026-11-21 (w1118a-retime): w1118a-retime closed FH-PREPUSH-TOUCHED-RAN-OVER-ITS-60-S-ON-THE-PHONE-WHEEL-SESSION-TEST REFUTED (f47d9c5540): one attempt of the file is 41.3 s, inside 60 s; the 81.9 s overrun is the [phone] red on main doubled by the runner's flake retry; its mention above (passed at review w1118a.83) is history; the open subtask is FH-CI-MAIN-LARGE-RUNNER-QUEUE, DEFERRED, the owner's · handoff 2026-11-21 (w1118a-retime): RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-retime: back to DEFERRED once its READY subtask closed; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, a task with no takeable subtask · handoff 2026-11-21 (w1118a-hsmall): w1118a-hsmall closed FH-PREPUSH-TOUCHED-RAN-60-S-ON-SIXTEEN-CONFIG-AND-PROVIDER-TEST-FILES DONE b82cc57195: the snapshot fence freezes its kept trees, cutting the file from 71 s to 20 s; the import-layer walk takes 26 s when the box is quiet, so its overrun was load; one subtask fewer than the counts on this line · handoff 2026-11-22 (w1118a-blob): w1118a-blob closed FH-THE-BLOB-SIZE-GUARD-ACCEPTS-THE-COMMITTED-MATCHER-WHEELS DONE b0217eb52b: prepush gains a blob-size step (scripts/ci/fork_blob_size.py, 0.2 s, work ceiling 1) and fork-gates.yml a blob-size job; one subtask fewer than the counts on this line; open then: the gates hang-guard row READY (closed 2026-11-22 as churn by w1122b-sweep), FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT DEFERRED · handoff 2026-11-22 (w1122b-hmorigin): closed FH-A-PUSH-CHECK-THAT-RUNS-LONG-ON-A-BUSY-BOX-ASKS-FOR-NO-QUEUE-ROW DONE 0857356485 (landed 3554305b87): prepush's overrun line asks for no queue row for a step that only ran long; the one statement is Eternia docs/agent_context/PRE_PUSH_LANES.md's first rule, which hermes CLAUDE.md points at; its mentions above are history; open now: FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT, both DEFERRED, the owner's
- **`TASK-UPSTREAM-FOOTPRINT-LEDGER` — Agent engine: carry as little as possible on top of upstream, fixing bugs where they live** · task: upstream-footprint-ledger · 2 subtasks on 2026-11-15 (2 deferred: FH-UPSTREAM-PRS-REBASE-V0231 now holds the 22 held-PR rows folded by w1115e-rr2, RT-RECHECK-AFTER-THE-PRE-LAUNCH-HERMES-UPDATE the 33 re-checks after the update) · RULED 2026-12-03 (owner, "all recs are good", lane w1127m-hmfoot's four): (1) the drop slices land on the release-merge branch once it is green, so `main` takes one fast-forward with the ledger already lowered; (2) take upstream's skip-and-warn for a foreign-Python generation in `cron/worker_bootstrap.py` in place of the fork's refusal; (3) the fork's RPC methods move into a fork-owned contract file so the generated `gateway-contract.*` files return to upstream bytes, as its own plan after the seams package; (4) PR #124193 is closed once its credential-selection slice lands (owner approves the close; no comment without asking) · LIVE CHECK 2026-12-04 w1127m-hmlive (the archived FH-FOOT rows' live lines, owed until the primary fast-forward; YOURS = Eternia QA Debug build of origin/main `090fcabf0be` on the hermes primary 7fda3bf000, profile `stagec-smoke-2`, account `stagec-smoke`, staging, Linux Xvfb :251; pictures in Eternia tree qa-hmgone `_lane_logs/hmlive/live/`): `FH-FOOT-PLUGIN-HOME-KEY-IS-UPSTREAMS` done — the first chat turn after launch (fake model) answered inside 3 s of the send, not slower (a look, h4_t3s); `FH-FOOT-CREDENTIAL-PICK-OVERRIDES-UPSTREAMS-SELECTION` done — a pooled-provider chat: Base on Claude Fable 5.2 through the machine pool's Anthropic Account answered a real-model turn (h7_pooled_turn); left: `FH-FOOT-NOUS-LOGIN-URL-CHECK-IS-UPSTREAMS`'s Nous sign-in in Eternia Settings — Settings › Eternia Harness › Nous Portal runs `hermes portal` in a real terminal and needs a Nous account approved in a browser, which no lane may do; filed as `RT-FU-THE-NOUS-SIGN-INS-ARE-READ-LIVE-ON-THE-OWNERS-MACHINE` · READY 2026-12-03: 4 subtasks (1 needs plan, 1 ready from 2026-11-23, 2 deferred; the six FH-FOOT drop rows closed on merge/upstream-v0.23.6 by w1127m-hmrelease) · handoff 2026-12-03 (w1127m-hmfoot): the owner's "on upstream merge, we should try to reduce our code foot print" — its plan is cited on the `FH-FOOT-…` rows; census 234 files / +4,804 / −1,017 (218 production); against v0.23.6 upstream shipped or fixed only 2 S + 4 F + 2 H of 234 (no new plugin hook or reader lets a hook/carry row leave its file), so the merge re-seats ~40 edits and the seven `FH-FOOT-…` rows below drop about 8 files / 3% of lines (guessed); overtaken PRs: #125264 by #155424, most of #121642 by #155411, #124210's stdio `HERMES_HOME` part by #148129, and #124193 is served by upstream's `credential_pool_selection` override; the rows wait for a review batch and run after the release merge carried by `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` is green · was READY 2026-11-23: w1123o-forkledger filed `FH-UPSTREAM-FILE-LINE-COUNTS-UPDATED-IN-THE-SAME-COMMIT` READY on the owner's 2026-11-23 word; 3 subtasks (1 ready, 2 deferred) · was DEFERRED 2026-11-15: every subtask was deferred — the PR rebases wait on the owner (2026-11-12 "no force-push for now"), the re-checks on the pre-launch hermes update · unblocked 2026-11-15: `FORK-HERMES-GH-AUTH-STATUS` closed by the owner · handoff 2026-11-09: FH-UP-FP-FIXTURE-LAGS-MAIN filed READY by w1109a-hm-2 · handoff 2026-11-10 (hm-release): the v0.23.1 release merge (branch `merge/upstream-v0.23.1`) closed four upstream-settled rows and refuted UP-TOOL-REQUEST-MIDDLEWARE-ORIGINAL-ARGS; filed eleven READY rows (the stale sync-gate script, footprint moves the merge measured, main reds it met, the PR rebase list) and two owner decisions · handoff 2026-11-10 (w1110d-foot): footprint 241 files / 1,024 deleted lines → 234 / 905; ready left: FH-UPSTREAM-PRS-REBASE-V0231 (all 22 branches conflict on upstream/main: one rebase lane per PR) and FH-FOOTPRINT-FORK-TEST-HUNKS-OUT (three test files, each needing a door or a sibling); blocked: two owner decisions (FH-FOOTPRINT-PROVIDER-UA-LAZY, FH-HARNESS-CORE-BROWSER-AFTER-V0231) and FORK-HERMES-GH-AUTH-STATUS (upstream issue) · handoff 2026-11-10 (w1110d-foot, round 2): owner ruled both decisions (go with recommended) and both landed (UA rebind aee036c873, browser-use in harness_core d572176d5c); FH-FOOTPRINT-FORK-TEST-HUNKS-OUT done (2f4fdc47f4: drain id mark, tombstone fork copy, doctor helpers + test_doctor at upstream bytes); footprint now 224 files / 871 deleted lines; ready left: FH-UPSTREAM-PRS-REBASE-V0231 (upstream-facing PR branch rebases: held for the owner) (FH-FORK-MARKS-WINDOWS-SKIPS-SEEN closed DONE 2026-11-12 on Windows, lane w1112a-hmwork); blocked: FORK-HERMES-GH-AUTH-STATUS (upstream issue) · handoff 2026-11-11 (w1110d-uprebase): FH-UPSTREAM-PRS-REBASE-V0231 BLOCKED on an owner decision — 18 of 22 PR branches rebased onto v0.23.1 locally and green, push commands for the owner in the wave folder; #128649 and #124190 need work, #125263 split and #128841 close recommended; ready left: FH-FORK-MARKS-WINDOWS-SKIPS-SEEN (needs a Windows run) · triage 2026-11-19 (w1118a-triH): owner said "do all the deffered too actually see if it should be archived, its stale and should be archived or we should undefer it" — both subtasks kept deferred: `FH-UPSTREAM-PRS-REBASE-V0231` holds the owner's "no force-push for now" / "pr branches should remain idle", and `RT-RECHECK-AFTER-THE-PRE-LAUNCH-HERMES-UPDATE` is launch-v1 work (owner "the launch v1 tasks should remain deffered imho"); nothing archived
- **`TASK-AGENT-CONTEXT-STAYS-LEAN` — Hermes sessions load only the rules they need, and every rule they read is current** · task: agent-context-lean · 8 subtasks on 2026-12-11 (2 ready, 6 deferred for the churn review) · owner 2026-12-11: "Yes, start it", then "agressive trim" and "check for all stale context" · READY 2026-12-11
- **`FH-THE-FORK-CONTRACT-STOPS-NAMING-THE-RETIRED-WHOLE-SUITE-RUN` — The fork contract tells a lane only the test runs that exist today** · group: agent-context-lean · from: `TASK-AGENT-CONTEXT-STAYS-LEAN` · seen 2026-12-11 (lane w1127m-hmslim1 sweep): `docs/downstream-development.md` still presents the three-or-four-directory "validated suite", a full-suite lane and a release-merge full run, which ADR 0016 (2026-10-17) retired; it names the missing `tests/hermes_state`, says both "three" and "four" directories, and caps `HERMES_TEST_WORKERS` at 8 · guessed: some of the section (worker cap, collection notes) is still true and belongs in `Running the tests.md` · done when: the sections are cut or moved, nothing in them contradicts ADR 0016 · size S · waits: `FH-LANE-FACING-DOCS-NAME-ONLY-PATHS-AND-RULES-THAT-ARE-CURRENT` · DEFERRED 2026-12-11: found mid-task, waits for the task's one churn review
- **`FH-THE-CANON-INDEX-LISTS-EVERY-LIVE-PLAN-AND-ROOT-DOC` — The runtime canon index routes every live plan and doc, and no built plan reads as planned** · group: agent-context-lean · from: `TASK-AGENT-CONTEXT-STAYS-LEAN` · seen 2026-12-11 (lane w1127m-hmslim1 sweep): `docs/agent-runtime-harness/00-index.md` lists 11 of about 80 `planned/` files; seven root docs (`provider-setup.md`, `runtime-*-methods.md`, `profile-*.md`) are routed nowhere against its own no-new-root-files rule; the naming-map plan header still says not implemented while the index says its hermes half shipped; the chat-head and three task-bound-lane plans were not checked against Decision 0008 · done when: each plan is listed, folded or archived and each root doc is routed or folded · size M · waits: `FH-LANE-FACING-DOCS-NAME-ONLY-PATHS-AND-RULES-THAT-ARE-CURRENT` · DEFERRED 2026-12-11: found mid-task, waits for the task's one churn review
- **`FH-THE-EXTRACTION-RUNBOOK-NAMES-THE-REAL-WORKER-FLAG` — The extraction runbook's test-run line uses a worker flag the fork runner accepts** · group: agent-context-lean · from: `TASK-AGENT-CONTEXT-STAYS-LEAN` · seen 2026-12-11 (lane w1127m-hmslim1 sweep): `docs/agent-runtime-harness/reference/fork-extraction-runbook.md` says `-n 8` at most, while `Dispatching a lane.md` and `Running the tests.md` say never write `-n` (no pytest-xdist in the test venv; the runner takes `-j`) · guessed: `-j 8` was meant · done when: the runbook and the handoffs agree on one flag · size XS · left alone by w1127m-hmslim1 because the extraction lanes are editing the runbook · waits: `FH-LANE-FACING-DOCS-NAME-ONLY-PATHS-AND-RULES-THAT-ARE-CURRENT` · DEFERRED 2026-12-11: found mid-task, waits for the task's one churn review
- **`FH-THE-PROGRAM-ORDER-NOTES-FOLLOW-THE-FACADE-DOOR-RULING` — The brain's program notes give today's order of work, not the retired single seams plan** · group: agent-context-lean · from: `TASK-AGENT-CONTEXT-STAYS-LEAN` · seen 2026-12-11 (lane w1127m-hmslim1 sweep): `Harness_Brain/TODO.md` and the Brain Index route ADR 0013's order (seam Stage 0b/1, god-file refactor, seam Stage 2), and the notes in `Harness_Brain/10 — Programs/` carry cursors from 2026-08/09 with no pointer to the fork-extraction runbook's per-feature facade doors (owner 2026-12-11) · done when: ADR 0013 is marked superseded where the runbook replaced it and each program note points at the runbook · size S · design call: which program notes retire · waits: `FH-LANE-FACING-DOCS-NAME-ONLY-PATHS-AND-RULES-THAT-ARE-CURRENT` · DEFERRED 2026-12-11: found mid-task, waits for the task's one churn review
- **`FH-FORK-SCRIPTS-CITE-THE-GIT-RULES-WHERE-THEY-NOW-LIVE` — The fork scripts' comments point at the git rules where they now live** · group: agent-context-lean · from: `TASK-AGENT-CONTEXT-STAYS-LEAN` · seen 2026-12-11 (lane w1127m-hmslim1): `scripts/prepush.sh`, `scripts/work_row.py`, `scripts/run_tests_bundled_confirm.py`, `scripts/mutation_check/__init__.py` and `scripts/changed_line_mutation_check.py` cite `CLAUDE.md` § Git discipline / § Git, which moved to `docs/agent_context/GIT_DISCIPLINE.md`; `run_tests_bundled_confirm.py` also says the base worktree is cut under `worktrees/` while the rule is `.worktrees/` · done when: the comments cite the new doc and the folder matches · size XS · code, so left out of a docs-only lane · waits: `FH-LANE-FACING-DOCS-NAME-ONLY-PATHS-AND-RULES-THAT-ARE-CURRENT` · DEFERRED 2026-12-11: found mid-task, waits for the task's one churn review
- **`FH-THE-OPEN-QUESTIONS-FOR-ETERNIA-ARE-ANSWERED-OR-CLOSED` — The questions the fork keeps open for Eternia are either answered or closed** · group: agent-context-lean · from: `TASK-AGENT-CONTEXT-STAYS-LEAN` · seen 2026-12-11 (lane w1127m-hmslim1 sweep): `Harness_Brain/40 — Cross-Brain/Open Questions for Launcher.md` Q2–Q4 have been open since 2026-09 with no later date · done when: each is answered from the code, closed as stale, or asked of the owner · size XS · waits: `FH-LANE-FACING-DOCS-NAME-ONLY-PATHS-AND-RULES-THAT-ARE-CURRENT` · DEFERRED 2026-12-11: found mid-task, waits for the task's one churn review

## Design-fix tasks — 2026-11-15 (review batch w1115e.9, B59; filed by lane w1115e-dfile)


## Design-fix tasks — 2026-11-15 (review batch w1115e.8, B58; filed by lane w1115e-dfile)


## Filed on arrival — 2026-11-24 (lane w1124b-hermespush)

- **`FH-A-HELPERS-APPROVAL-WAIT-TEST-FAILS-WHEN-THE-BOX-IS-BUSY` — The check that an agent request's target waiting on your approval is not stopped for running over its time budget passes whether or not the machine is busy** · group: hermes-test-isolation · seen 2026-11-24 by lane w1124b-hermespush (Windows, load from parallel lanes): `tests/agent_runtime/test_dispatched_helper_approvals.py::test_a_manual_leads_helper_waits_past_its_budget_then_runs` failed 3 of 4 one-file runs (`exit_reason='budget_exceeded'`, then `resolve_gateway_approval(...) == 0`), red as often with the lane's `approval_raised` hook removed as with it; `scripts/run_tests_bundled.sh --confirm-red` on the quiet slot: HEAD green alone, verdict `load` · guessed: the test sleeps a fixed 2.5 s against a 1.0 s budget with 0.02 s supervise polls, so a starved supervisor or turn thread tips it · done when: the test drives its clocks (or waits on the wait counter) instead of wall sleeps, and passes 10 runs at `-j 8` beside a busy box · rewritten 2026-12-04 (w1127m-hmaddr, owner's two words, `RT-FU-AGENTS-AND-DOCS-SAY-SUB-AGENT-AND-AGENT-REQUEST-NEVER-HELPER-OR-WORKER`; ID kept): was 'The check that a helper waiting on your approval…' · READY 2026-11-24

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

- **`FH-BUNDLE-OPENTELEMETRY-API-KNOWN-VULNERABILITY` — Bundled Hermes ships an OpenTelemetry API version without a known denial-of-service flaw** · group: engine-suite-green-followups · seen 2026-11-15 (w1115c-h1, same Linux stage and verify as above): `bundle_vuln_scan.py` reports `opentelemetry-api==1.45.1` GHSA-mf5v-w3w3-f6cg / CVE-2026-126360, fixed in 1.45.2, unwaived, so D4 gates fail; not checked whether the release lane already waives or bumps it elsewhere · architecture (B44): hermes owns the pins and the lock; a lock-only bump is impossible because upstream's `[otlp]` extra pins `opentelemetry-sdk==1.45.1` and `opentelemetry-exporter-otlp-proto-http==1.45.1` (`pyproject.toml:480-481`) and sdk 1.45.2 requires `opentelemetry-api==1.45.2`; a `[tool.uv]` constraint conflicts with those pins, so no fork route avoids them — footprint is upstream `pyproject.toml` +2/−2 plus a regenerated `uv.lock`, both already carried files, ledgered first as drop-when-upstream-bumps; no waiver, no Eternia change beyond the next bundled pin · done when: the bundle vuln scan reports 0 unwaived and the bundle verify stays green · NEW 2026-11-15 · BLOCKED 2026-11-15: upstream — owner held the fork bump; the pre-launch hermes update is expected to carry opentelemetry 1.45.2 · reviewed 2026-11-15 w1115c.1 · RULED 2026-11-15: owner — "yes" (to: update the packages — two version numbers plus a re-lock, ledger first, drop when upstream bumps) · handoff 2026-11-15 (w1115c-otel): pins moved to 1.45.2 and uv lock re-resolved (only the 11 opentelemetry packages move) on branch lane/w1115c-otel at 3d355a7fef, ledger rows updated; HELD unlanded because tests/scripts/test_upstream_footprint.py goes red: deleted_lines rises 874 to 911 (+2 pyproject.toml, +35 uv.lock), a fixture raise the lane may not make without a ruling that names the footprint raise (orchestrator asked) · handoff 2026-11-15 (w1115c-otel): owner 2026-11-15: "hold the fix" / "we will likely update hermes before launch" — the 1.45.2 bump (3d355a7fef on lane/w1115c-otel, not landed) is held; the footprint ceiling stays 874; the pre-launch hermes update is expected to carry opentelemetry 1.45.2 · handoff 2026-11-19 (w1118a-coord): w1118a-hotel 2026-11-19: upstream fixed it in 3b2610d01e (pyproject +2/-2, uv.lock; in v0.23.3 / rc.1-v0.23.3); a cherry-pick applies cleanly but upstream_footprint reads deleted_lines 915 vs ceiling 879 (the footprint base 3b42157858 is 8970 commits before the fix), so taking it now means raising a shrink-only ratchet, which the owner's rule forbids — RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended": recommended = the fix arrives with the next hermes upstream update (merge to v0.23.3+) at zero footprint; still BLOCKED on upstream for that reason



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
- **`FH-UPSTREAM-PR-ANTHROPIC-OAUTH-LOGIN-TAKES-LINK-AND-CODE-CALLBACKS` — Eternia's Anthropic sign-in shows its link and reads the pasted code through upstream's own callbacks, so an upstream change to that login's terminal text cannot break it** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmdoors-providers-3, the providers extraction's step 3a, `RT-PKG-MODEL-PROVIDERS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR`) · read 2026-12-11: `agent/anthropic_credentials.py::run_hermes_oauth_login_pure` prints the authorize link and calls `input()` for the pasted `code#state`, and opens a browser when `hermes_cli.auth._can_open_graphical_browser` says yes; the fork's `agent_runtime/providers/browser_login.py::_anthropic` reaches it through `hermes_cli.auth_commands.auth_add_command` and, for its own context only (`_route`, a ContextVar table), stands in for that module's `print`, `input` and `run_hermes_oauth_login_pure` and for `_can_open_graphical_browser`, and regex-scrapes the link out of the printed banner; every other upstream login (codex, xai, minimax, nous) already takes `open_browser=False, on_verification=...` · destination: one PR to `NousResearch/hermes-agent`, drafted: title "anthropic oauth: let callers receive the authorize link and supply the pasted code"; body "`run_hermes_oauth_login_pure()` is the only OAuth login that a caller cannot drive without a terminal: the codex, xai, minimax and nous logins take `open_browser` and `on_verification`, this one prints its link and reads `input()`. This adds three keyword-only parameters with today's behaviour as the default: `open_browser: bool = True` (skip the webbrowser attempt), `on_verification: Callable[[str], None] | None = None` (receives the authorize URL instead of the printed banner) and `read_code: Callable[[], str] | None = None` (returns the pasted `code#state` instead of `input()`; EOFError/KeyboardInterrupt keep returning None). `_anthropic_oauth_login` in `hermes_cli/auth_commands.py` passes the three through from `args` when present. Tests: a caller-supplied link sink receives the URL with the generated state, a caller-supplied reader's `code#state` reaches the exchange, a wrong state still returns None, and no browser opens with `open_browser=False`." · done when: the PR merges and a release carrying it is merged into the fork; then `browser_login._anthropic` passes the callbacks, and `_route`, `_ROUTES`, `_ANTHROPIC_AUTHORIZE_URL` and the four stand-ins are deleted · waits: owner-ruling · DEFERRED 2026-12-11: the owner opens upstream PRs; this is the drafted text only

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
- **`FH-FU-THE-SLOT-SETUP-SHELL-TESTS-FAIL-ON-WINDOWS` — Four slot set-up script tests fail on Windows, so every Windows prepush that touches slots reads red** · group: hermes-test-isolation · from: `MC-A-FOLDER-SLOT-CHOOSES-WHICH-RULES-FILE-ITS-AGENT-READS` (EterniaLauncher, lane w1120a-slotrules) · seen 2026-11-20 on DESKTOP-QJ7DDV2 (Windows): `tests/agent_runtime/test_workspace_slot_clone.py` 4 failed (`test_run_needs_the_script_the_person_was_shown`, `test_nothing_runs_on_its_own`, `test_run_step_refusals_are_typed`, `test_the_shell_door_runs_powershell_on_windows`); one reads `script_shell(Path("/r/linux.sh"), windows=False)` as `['bash', '\r\linux.sh']`; `--confirm-red` verdict pre-existing (red on origin/main) · guess: the tests build POSIX paths with `Path` and compare strings, so Windows renders backslashes · done when: the file is green on Windows and Linux · REQUIRES windows · review w1118a.66: passed; one of the four read in code and confirmed — `tests/agent_runtime/test_workspace_slot_clone.py::test_the_shell_door_runs_powershell_on_windows` builds `Path("/r/linux.sh")` and compares the string `"/r/linux.sh"`, which a Windows `Path` writes with backslashes; the other three are not read, the guess stands for them · the fix is test-only (`PurePosixPath`, or comparing paths rather than strings); the product's `agent_runtime/host_tools.py::script_shell` is right on its own host · the Windows host requirement stays: the reds are seen only on Windows and a Windows run confirms the fix · no decision; not churn: it reds every Windows prepush that touches slots · file map: `tests/agent_runtime/test_workspace_slot_clone.py` · no other open row in the file (swept) · size XS · reviewed 2026-11-20 w1118a.66 · READY 2026-11-20
- **`FH-FU-SNAPSHOT-TESTS-FINISH-THEIR-CACHE-WRITES` — Snapshot tests finish writing their temporary data before the next test starts** · group: hermes-test-isolation · seen in a test: a passing Windows run of tests/agent_runtime/test_snapshot_history_eviction.py reported harness-core-cache-write still running at teardown for six tests. Outside a sealed folder the observer samples without a grace period, so this reading does not establish a permanent leak · read in code, not reproduced: agent_runtime/core_cache/write_queue.py already provides drain_write_backs and exits its worker once the queue empties · done when: repeated runs of the affected tests finish their pending writes before their temporary store is torn down and retain the existing leftover-thread check · READY 2026-11-24
- **`FH-FU-A-REFUSED-PERSONAL-BOARD-JOIN-CLEANS-UP-ITS-STAGED-CHECKOUT-ON-WINDOWS` — A refused personal board join cleans up its staged checkout on Windows** · group: hermes-test-isolation · from: `TASK-HERMES-TEST-ISOLATION` · seen 2026-12-09: the non-brain repository is correctly refused, but the adjacent `brain-remote` directory remains in the Windows fixture at `tests/agent_runtime/work_store/test_default_brain.py:402` on both 46f10478fe and 784cd40f89 · done when: a real refused personal board join leaves its existing binding and local board intact, removes only its staged checkout, and the Windows regression passes · READY 2026-12-09
- **`FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT` — The inherited real-gateway e2e tests run fast enough to need no special time limit** · group: prepush · from: `owner 2026-11-21` ("a don't forget to track upstream code", option (a): land the measured limits, file the speed-up separately; lane w1118a-hlimits) · seen 2026-11-21 (daily full run, hermes origin/main, -j 24): 57 upstream test files killed at the fork's 30 s per-test default with no result and 64 more killed once then green on retry; the retry phase outran the 5400 s step cap · read in code: each test boots one or more `python -m gateway.run` daemons (~5 s quiet, 10+ s under suite load), often twice across a restart, or spawns managed workers; slowest test per file 10-152 s at -j 24 · held for now by 99 measured per-file limits, `tests/_downstream/id_markers/fork_marks.py::_MEASURED_E2E_WALLS` (3x the wall, floor 90 s; 526c3c3eae), pinned to each file's upstream blob by `tests/tooling/test_measured_e2e_limits_track_upstream.py` · guess: one gateway daemon shared by every test in a file (a module-scoped fixture beside the per-test one, reset between tests) and a faster gateway boot (lazy imports, no plugin scan or state.db migration on a test home) would bring each test under 30 s; the fix lives in fork-owned fixtures or seams (these are upstream files, edited additively or not at all) · done when: every file leaves `_MEASURED_E2E_WALLS` because its slowest test runs under 30 s at -j 24 on this box, the table is empty and its gate deleted with it · review w1118a.76: passed; owner-ruled option (a) 2026-11-21 (land the measured limits, file the speed-up); a speed row, so a fork-hygiene speed lane takes it, never a feature lane; `TASK-PREPUSH` stays DEFERRED (not touched) · architecture: test-side and fork-owned only — a module-scoped gateway fixture beside the per-test one, reset between tests, and a lighter gateway boot for a test home, both in fork seams (`tests/_downstream/`, fork conftest hooks); upstream test files are not edited (additive only, owner's upstream-footprint rule); `_MEASURED_E2E_WALLS` is shrink-only — a file leaves it when it runs under 30 s, the table never grows or loosens · security: a shared gateway must not carry one test's tokens, pairing state or home into the next (reset proves it); test-only otherwise · split: by file family (gateway restart, managed workers, platform adapters) so several lanes can take slices without touching the same fixture · edge cases documented, not worked: a test whose restart is the thing under test keeps its own daemon · same-file sweep: `fork_marks.py` and `_MEASURED_E2E_WALLS` are cited by no other open row; the prepush touched-step rows touch `scripts/prepush.sh`, not these · size L · reviewed 2026-11-21 w1118a.76 · DEFERRED 2026-11-21: RULED owner — "keep the table": no upstream-PR route (lazy gateway imports, warm worker zygote); `_MEASURED_E2E_WALLS` stays, shrink-only and tracked against upstream blobs; the fork-only speed-ups were tried by w1118a-prepush with no gain; picked up again only if an upstream release makes the gateway boot or per-turn worker faster · handoff 2026-11-21 (w1118a-prepush): measured 2026-11-21 on this box, all 99 files at -j 24 with per-test timings (load ~13): 252 s whole, slowest test per file matches the table (median 0.92 of its wall; 15 files at 30 s or more, 52 under 20 s; top: compress_managed 137 s, compress 114 s, authority_automation 75 s, group_peer_setup_daemons 58 s). Seen, not guessed: a bare gateway.run boot is 3.1-3.7 s to ready at idle (imports ~2 s: run_agent 0.6 s, fastapi, aiohttp), and the slow files spend their wall on TURNS, not boots: test_session_mutation_compress[safe] alone at idle 85 s = 17 turns, each in a fresh worker interpreter (~1.5 s spawn + agent init + ~0.2 s context-length probe + ~0.5 s call), by the product's own per-turn process design. Tried, no gain, not landed: PRAGMA synchronous=OFF in every spawned child through the fork child seam tests/_downstream/child_site/sitecustomize.py (hermes_state._connect_tracked_db and hermes_state_wal.apply_wal_with_fallback hooked): same 99 files 252.2 s off vs 255.7 s on, sum of slowest tests 2321 vs 2345 s. What is left needs what the row's architecture rules out: a shared daemon per file is an edit to upstream test files (each test builds its own home in tmp_path, so a fork conftest cannot share one), and a faster boot or per-turn worker spawn is upstream gateway/agent code. No limit removed: no file got faster. Recommend the owner rule between an upstream-PR route (lazy gateway imports, a warm worker zygote) and keeping the table; the claim is released · waits: `RT-RECHECK-AFTER-THE-PRE-LAUNCH-HERMES-UPDATE`

## Filed on arrival — 2026-11-21 (lane w1118a-switch: a prepush overrun)

## Filed on arrival — 2026-11-22 (wave-start sweep w1122b-sweep: the archive design sweep)

## Filed on arrival — 2026-11-22 (lane w1122g-promptobs: a duplicate-body red on main seen at prepush)

- **`FH-THE-DUPLICATE-HELPER-GATE-IS-RED-ON-MAIN-OVER-THE-PHONE-WHEEL-IMPORT-MEMO` — Every lane's push check passes its duplicate-code gate again, instead of failing on a copy it did not write** · group: prepush · from: lane w1122g-promptobs prepush 2026-11-22 · seen 2026-11-22 (hermes `bash scripts/prepush.sh`, census step, branch on 5f5e8ad78323): `tests/agent_runtime/test_duplicate_helper_bodies.py::test_no_new_duplicate_anywhere_in_the_fork` red, NEW `agent_runtime/workspace_slots.py::load_document_from == tests/_downstream/import_rows_memo.py::_read`; the lane touched neither file, and `tests/_downstream/import_rows_memo.py` arrived in c0efe1803262 (FH-PREPUSH-TOUCHED-OVER-BUDGET-ON-THE-EMBEDDED-PHONE-SESSION-FILE) · guess: fold the memo's `_read` onto the one reader, or ledger the pair if a test helper may not import the runtime · done when: the gate is green on main · READY 2026-11-22 · handoff 2026-11-23 (w1123f-reds): fixed on main 7a4a40b8f5cc: import_rows_memo reuses serde.read_json_dict and eleven colliding helper names are renamed; test_duplicate_helper_bodies is green. Not closed only because TASK-PREPUSH is DEFERRED; close DONE 7a4a40b8f5cc when the task reopens

## Filed on arrival — 2026-11-23 (lane w1123c-scope: fork gate reds on main seen at landing)

- **`FH-THREE-FORK-GATES-ARE-RED-ON-MAIN-OVER-CODE-NO-LANE-TOUCHED` — A lane's landing check of the fork gates reads clean again, instead of red on code it did not write** · group: prepush · from: lane w1123c-scope landing run 2026-11-23 · seen 2026-11-23 (Windows, DESKTOP-QJ7DDV2, `bash scripts/run_tests.sh` on the lane tip over origin/main 165f506e1821; the lane's own files appear in none of the reds): `test_fork_import_layers.py` 5 red (undeclared NEW `agent_runtime/reverse_lane/__init__.py`; private upstream imports NEW in `agent_runtime/persona_chat_history/history_rows.py` and `agent_runtime/phone_file_tools.py`; private attributes NEW in `agent_runtime/instance_history.py` and `agent_runtime/plugin_uses.py`, STALE `scripts/bundle_profile_closure.py|pm|_HOME`; layers: `agent_runtime.project_files.writer` (stores) imports `agent_runtime.namespace_config_guard` (lanes)); `test_function_legibility_floor.py` 2 red (5 NEW incl. `agent_runtime/agent_create/request.py|normalize_agent_create`, 4 GREW incl. `agent_runtime/call_authorization.py|authorize_call`); `test_rebind_seams_have_positive_controls.py` red on `tools/tool_search.py::search_catalog` · guess: lanes landed without running the tooling gates; each owning lane declares, ledgers or lifts its site · done when: the three files are green on main · READY 2026-11-23 · handoff 2026-11-23 (w1123f-reds): split by the coordinator: the sites outside the fenced lanes moved to RT-FU-THE-FORK-GATES-PASS-AGAIN-ON-THE-SITES-NO-FENCED-LANE-OWNS (w1123f-reds); left here for their owning lanes — agent_runtime/plugin_uses.py private PluginManager._load_plugin (w1123a); agent_runtime/persona_chat_history/history_rows.py private hermes_state_common imports, agent_runtime/stream/build.py::_full_core_batch_frames NEW, hermes_cli/harness_parts/persona/chat_open.py::_cmd_persona_instance_open_new_chat NEW and agent_runtime/persona_runtime.py::GPTPersonaRuntime.mission_chat_reply GREW (w1122i) · handoff 2026-11-23 (w1122i-residentframe): `agent_runtime/stream/build.py|_full_core_batch_frames` was this lane's (its resident-core section arm took it past 150 lines): fixed in 00faefb588c8, the W3-H2 reuse arm moved to `_reused_core_frames`; test_function_legibility_floor no longer names it. Not this lane's, by `git log`: `persona_chat_history/history_rows.py` private `hermes_state_common` imports (7c0f1704485f, w1122f-agentlist), `scripts/generate_agent_runtime_stream_fixtures.py|_build_agent_create_frames` growth (69703fdb0a47), `persona_runtime.mission_chat_reply` and `persona/chat_open.py|_cmd_persona_instance_open_new_chat` · handoff 2026-11-23 (w1123a-plugins): the plugin_uses site is fixed in bc9f28e4f2be: it records a load through the new thin seam hermes_cli.plugins.set_plugin_load_observer (a PluginManager._load_plugin override runs each load inside it) instead of rebinding upstream's private _load_plugin; ledger row hermes_cli/plugins.py updated. Run on the lane tip (the three gate files): private_upstream_attributes no longer names agent_runtime/plugin_uses.py; still red there and not this lane's: instance_history.py _chain_search_where (NEW), STALE scripts/bundle_profile_closure.py|pm|_HOME, undeclared agent_runtime/reverse_lane/__init__.py, 4 private_upstream_imports, the layers red, legibility NEW/GREW (none in this lane's files), rebind seam tools/tool_search.py::search_catalog. Also seen at landing: duplicate-bodies NEW agent_runtime/workspace_slots.py::load_document_from == tests/_downstream/import_rows_memo.py::_read (not this lane's files). · handoff 2026-11-23 (w1123g-frame2): w1122i's sites fixed: persona_chat_history/history_rows.py's private hermes_state_common imports and its and deliveries.py's getattr reaches into SessionDB moved behind four doors in agent_runtime/_upstream_doors.py the gate sees (ledgered, fc4dc0caf0f3; coordinator ruling: no getattr round a gate); chat_open.py::_cmd_persona_instance_open_new_chat under 150 lines and GPTPersonaRuntime.mission_chat_reply back under its floor (0d47898d7fe9); stream/build.py::_full_core_batch_frames was fixed in 00faefb588c8; left: w1123a's plugin_uses.py and the sites now on RT-FU-THE-FORK-GATES-PASS-AGAIN-ON-THE-SITES-NO-FENCED-LANE-OWNS (w1123f-reds)

## Filed on arrival — 2026-11-23 (lane w1123b-serveboot: the serve's git stamp on a clone of 8,624 packs)

- **`FH-A-HERMES-CLONE-WITH-THOUSANDS-OF-PACKS-MAKES-EVERY-GIT-READ-TAKE-TWO-SECONDS` — Git answers in a fraction of a second again on the Windows box, so the agent runtime's boot and every lane stop waiting about 2 s on each git command that reads the repo** · group: prepush · from: runtime-queue `RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER` (lane w1123b-serveboot) · seen 2026-11-23 on DESKTOP-QJ7DDV2, the shared `.git` of the primary hermes clone: `git count-objects -v` packs 8,624, in-pack 6,779,243, size-pack 6.2 GB, garbage 59 (orphan `pack-*.idx` / `.promisor` / `.rev` with no `.pack`, one `tmp_pack_*`); per command from a worktree: `rev-parse HEAD` 40 ms and `ls-files -s` 0.2 s (no object reads) but `cat-file -t HEAD` 2.1 s, `status --porcelain -uno` 2.0-2.2 s, `ls-tree -r HEAD` 2.1-2.5 s, `rev-parse HEAD^{tree}` 3.1 s — the cost is opening the packs, not the work; the serve's build stamp hit its 2 s status bound and published `dirty: null` on every boot (the RT row cut the boot's two HEAD reads to one, so ~2 s is still on the boot here) · guessed: partial-clone (promisor) fetches each leave a pack and no maintenance consolidates them · proposed: on a quiet box, `git -C <clone> repack -a -d` then `git -C <clone> maintenance register`, measuring `count-objects -v` and `time git cat-file -t HEAD` before and after; not run by the lane (coordinator 2026-11-23: seven lanes share that `.git` and it is a partial clone) · done when: `count-objects -v` reports under 50 packs and `git cat-file -t HEAD` answers under 0.2 s on this box · BLOCKED 2026-11-23: owner decision — repack the shared hermes clone on a quiet box? · Recommend: yes, one `repack -a -d` plus `maintenance register`, with the lanes stopped · waits: owner-ruling

## Filed on arrival — 2026-12-04 (lane w1127m-charmig: a gate red on main seen at a lane's touched-test run)

