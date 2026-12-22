---
type: queue
program: fork-hygiene
status: open
tags: [queue, program/fork-hygiene]
---

# Fork hygiene — open queue

## Filed on arrival — 2026-12-20 (lane w1220r-hmfootprint: the fork's footprint in upstream files)

- **`FH-FOOTPRINT-GATEWAY-AND-SIGN-IN-HUNKS-WAIT-FOR-THE-RUNTIME-PACKAGES` — The gateway turn, approval and sign-in files leave upstream once the runtime's packages have their homes** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1220r-hmfootprint) · read 2026-12-20: the woven hunks in `tui_gateway/{rpc_dispatch,prompt_turn,methods_session,server,methods_config_set,host_supervisor}.py`, `approval/detection/{patterns,self_repo_guard}.py`, `hermes_cli/web_server_oauth.py` and `hermes_cli/web_routers/oauth.py` (about 130 deleted upstream lines) call `agent_runtime/{chats,chat_turn,chat_tools,providers}`, which lane w1220q-hmtargetmap is placing; the two OAuth files' names are read at call time (`LateState("_OAUTH_PROVIDER_CATALOG", ...)`, `_oauth_provider_disconnect_command`), so a fork install step behind the providers door could set them and both files return to upstream bytes (read) · architecture: per the target map's homes for chats, chat turns, chat tools and providers — each file's fork behaviour moves behind its feature's door and, where upstream reads the name at call time, is installed from the fork side · done when: each listed file reads upstream's bytes or its remaining hunk names the hook it waits on, fixture lowered · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (waits on the runtime packages) · DEFERRED 2026-12-20: waits on `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (the target map's homes for chats, chat_turn, chat_tools, providers)

## Filed on arrival — 2026-12-09 (Windows terminal upstream backlog)

- **`FH-UPSTREAM-PR-WINDOWS-TERMINAL-TIMEOUT-STOPS-SHIM-DESCENDANTS` — A timed-out Windows terminal command stops the processes started through its command shim** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` · seen in `RT-FU-A-TIMED-OUT-TERMINAL-COMMAND-KEEPS-RUNNING-ON-WINDOWS`: a Dart worker launched through Git Bash wrote after the timeout reply. Fork commit `208d567b14` reports the uncertain outcome. · destination: a separate future PR to `NousResearch/hermes-agent` for guaranteed OS-level termination of shim descendants, with a native Windows backend proof · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (owner asked for the note; the timeout still leaves shim children) · DEFERRED 2026-12-09: the owner requested an upstream PR backlog note only; resume when the owner opens an upstream PR lane

## Filed on arrival — 2026-12-09 (lane w1209p-socket)



## Filed on arrival — 2026-12-09 (lane w1209p-recall)


## Filed on arrival — 2026-12-04 (lane w1127m-hmfix: the v0.23.6 merge's red fork test files; waits for a review batch)


## Filed on arrival — 2026-12-04 (lane w1127m-hmgate: the v0.23.6 release merge gate; waits for a review batch)


## Filed on arrival — 2026-12-03 (lane w1127m-hmrelease: the v0.23.6 release merge; waits for a review batch)

- **`FH-FU-THE-V0236-MERGE-RUNS-ITS-OWED-RUNBOOK-STEPS` — The v0.23.6 release merge finishes the release-merge steps the lane did not run** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmrelease, the v0.23.6 release merge on `merge/upstream-v0.23.6`) · the lane ran steps 1, 3, 4, 4a, 5 (one --since-merge gate, then re-runs of its reds), 5b and 5b-bis in part (lane C2), 5d; not run: 2b (rerere replay; `integration/upstream-daily` idle since 2026-10-24), 4b (daily-branch fix(merge) cherry-picks), 5c-bis (live-shape profile roots, the operator's), 5e (measured e2e walls), the step 7 lint `--judge-all` row, and a full `--since-merge` gate after the fix lanes (the lane re-ran only the first gate's red files plus touched tests) · done when: each step is run or ruled not needed · size M · RULED 2026-12-04: owner ("yes to all") — the harness_core token estimate change 7323 → 7359 is accepted; Hermes main is fast-forwarded only after the full `--since-merge` gate and the skipped steps run · RULED 2026-12-04: owner — step 5c-bis does not hold main; the operator runs `scripts/sanitize_profile_config.py` on the Windows root later and a lane commits the cut · reviewed 2026-12-04 w1127m.50 (meant to: the v0.23.6 merge finishes every release-merge step; w1127m-hmgate's handoff ran or ruled out every step but 5c-bis, and the merge is on main (`4e3afc5136` is an ancestor of `ff5bdabbc8`); the owner ruled that 5c-bis does not hold main and is run by the operator on the Windows root, so what is left is on that box: the operator runs `scripts/sanitize_profile_config.py` on the Windows Hermes root, where the live-shape profiles live, and a lane there reads and commits the cut; READY with `REQUIRES windows`, nothing for a Linux lane) · REQUIRES windows · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · READY 2026-12-04 · handoff 2026-12-04 (w1127m-hmgate): run on merge/upstream-v0.23.6: full gate scripts/run_tests_bundled.sh --since-merge b2e1bdd115 tests on 4e3afc5136 (4,522 files; 62 red after the runner's alone re-run, 46 isolation leaks green alone): 35 red on origin/main too (pre-merge), 3 UPSTREAM_RED on the pure tag (step 5d: test_search_completeness, test_search_git_fsmonitor_hardening, test_sudo_askpass_delivery), 2 green alone (serve_skill_maintenance, web_memory_provider_storage), 22 merge-caused (21 already red at e795e88a44; fixed here: measured_e2e walls, refactor fence; import census narrowed to an owner question; the other 19 filed as FH-FU-THE-V0236-MERGE-LEAVES-NINETEEN-FORK-TEST-FILES-RED); 2b not needed (integration/upstream-daily idle since 2026-10-24, before the v0.23.1 merge that already replayed it); 4b nothing to carry (3 contract-catalog regens: gen_contract_catalog --check green at the tag; fix(daily) 8ec2635560 superseded by main's runs_here seam, 21e02913fa); 5e done at 5fca3336ae (64 walls re-measured, 1 deleted-file row dropped); step 7 --judge-all: 1 upstream finding, filed FORK-UPSTREAM-LINT-V0.23.6. Left: 5c-bis only — this box's Hermes root holds only the base profile, the live-shape profiles (base neko launcher-qa gpt-launcher) live on the operator's Windows root, so the operator runs scripts/sanitize_profile_config.py there and a lane reads and commits the cut

## Filed on arrival — 2026-12-03 (lane w1127m-hmfoot: the v0.23.6 merge shrinks the footprint; waits for a review batch)

- **`FH-FOOT-INSTALL-BORROW-BEHIND-INSTALL-STATE-DIR` — A lane's Hermes borrows the installed dependencies through upstream's install-state setting instead of fork code in the installer** · group: upstream-footprint-ledger · from: `TASK-UPSTREAM-FOOTPRINT-LEDGER` (lane w1127m-hmfoot, plan `docs/agent-runtime-harness/planned/upstream-merge-shrinks-the-fork-2026-12-03.md`) · read 2026-12-03: upstream 4f676af2cf adds `HERMES_INSTALL_STATE_DIR`, `named_install_state_dir` and `refuse_dependency_change()` (called by `pm/install.py::sync_venv`); the fork's `HERMES_DEPENDENCY_ROOT` borrow arm in `pm/environments.py` (+65) and `refuse_sync_while_borrowing` in `pm/install.py` (+8) do the same job partly; the borrowed-home lookup and the `.hermes` sibling are not covered (read) · order: after the v0.23.6 release merge (`FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE`) is green, one commit on the merge branch (owner question 1 in the plan) · architecture: needs a design read first — which of the borrow's three jobs the setting serves; the rest stays a carry; no new upstream edit · done when: a plan section names each borrow job as served / kept, and the served part is dropped with the pm tests and a QA launch from a lane tree green · defect found 2026-12-03 (coordinator's repair of the machine install): a bare `hermes` launch pins `HERMES_HOME` to the platform default `~/.hermes`, a borrower whose owner is the Eternia data root; `pm.environments.activate_dependencies` runs the borrowed-home lookup (`pm/_fork_borrowed_home.py`) only when the borrower has no state dir for the install key, but every launch writes `installs/<key>/bootstrap/<profile>.json` under the active home (`hermes_cli/boot_bootstrap.py` `record_path`), so after one launch the state-dir branch finds no `facts.json` and the store Python runs with no dependencies (`hermes --version`: "OpenAI SDK: Not installed"; `hermes doctor`: no ruamel); repaired on this machine by giving `~/.hermes` its own environment (`hermes pm install` with the owner's extras), so two environments for one checkout now drift until this is fixed; the borrow keeps the owner lookup in the state-dir branch when there is no `facts.json`, and the second environment is collected after · done when (added): a bare launch from a borrower home with only a `bootstrap/` state dir runs on the owner's environment, pinned by a pm test that goes red with the old branch · size M · reviewed 2026-12-04 w1127m.50 (meant to: a lane's Hermes borrows the installed dependencies through upstream's own install-state setting, with less fork code in the installer, and a bare launch from a borrower home runs on the owner's environment; premise: upstream `4f676af2cf` read by the filer; the bare-launch defect (seen by the coordinator, repaired by hand on the machine install) comes from the borrow's shape, so by the bug rule (`EterniaLauncher/docs/agent_context/WORK_TRACKING.md`) it is the plan's first slice, designed into the borrow's interface, not a patch on `pm/environments.py`; architecture: the fork's `pm/` hunks only, no new upstream edit; mandate: the upstream-footprint ledger task; same-file: `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` comes first by this row's own order line, and its claim names w1127m-hmrelease, a lane not running (a stale claim for the coordinator); status NEEDS PLAN stands) · reviewed 2026-12-21 w1224.1 (still a second way to borrow an install; about 70 fork lines) · NEEDS PLAN 2026-12-03: read which borrow jobs `HERMES_INSTALL_STATE_DIR` serves

## Filed on arrival — 2026-12-03 (lane w1127m-hmknots: the Hermes knots audit; waits for a review batch)

- **`RT-PKG-CALLS-NOTHING-MAKES-ARE-RETIRED-WITH-THEIR-FEATURES` — Hermes stops serving calls no Eternia screen, Hermes instance or tool makes, so each feature's door holds only what is used** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-rpclink1, the fork map's "Calls served that Eternia never uses") · read in code, not reproduced, 2026-12-11 (grep of both repos, tests and docs aside): 28 served calls look dead: `runtime.admission.release`/`reserve` (only a test-only client), `runtime.agent.files.virtual`/`virtual.write`, all 8 `runtime.board.*` (`agent_runtime/serve_rpc/board.py` whole, plus `board.get`/`list` in `reads.py`), `runtime.course.checkout`/`commit`/`pull_request` (`agent_runtime/serve_rpc/course.py` whole), `runtime.gateway.peers.revoke`, `runtime.gateway.reverse.dial`/`hangup`, `runtime.lens.episodes`, `runtime.office.unsubscribe`, `runtime.persona.chat.list`, `runtime.persona.instance.create`, `runtime.skills.installed.get`, `runtime.vision.tag`, `runtime.workspace.assign_realm`/`chat.fold`/`guidance.set`/`recipe.set`; unsure: `runtime.channel.message` (an outside chat-bot gateway may make it); used by another Hermes, not dead: `runtime.gateway.reverse.offer`/`held`/`withdraw` · guess: the sort cannot mark `board.py` or `course.py` dead: unreached while the registry imports them, so each call goes with its feature's move · owner 2026-12-11: keep `runtime.speech.unload` for releasing the reservation of a direction turned off in Eternia, tracked by `RT-PKG-STOPPING-A-SPOKEN-REPLY-FREES-THE-VOICE-FOR-THE-NEXT-ONE` · done when: each listed call is retired or its maker is named on the map · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (about 500 lines of calls nobody makes) · folded here 2026-12-21 (row sweep w1224e): edited_at and edited_by on the slot answer (`RT-PKG-THE-SLOT-SETUP-SHEET-STOPS-READING-THE-OLDER-WRITERS-RECIPE-FIELDS`); the profile_groups and group_migration flags on the discussion answer, and compare_import beside them (`RT-PKG-THE-DISCUSSION-WIRE-STOPS-NAMING-THE-RETIRED-PROFILE-GROUPS`); the work list's `view: conversation` arm (`RT-FU-THE-WORK-LIST-DROPS-ITS-THIS-CHAT-VIEW-NOTHING-ASKS-FOR`); the media read's 50-file context walk (`RT-FU-PROMPT-OBSERVABILITY-MEDIA-READS-CONTEXTS-THROUGH-THE-INDEX`); the skill catalog's inline walk (`RT-FU-THE-SKILL-CATALOG-STORE-DROPS-ITS-INLINE-ROW-WALK`); edited_at and edited_by on the slot answer (same as the row above) (`RT-FU-THE-SLOT-RECIPE-ANSWER-DROPS-EDITED-AT-AND-EDITED-BY`); the unused omitted_ranked parameter and the frame names (`RT-FU-THE-LAST-SNAPSHOT-FRAME-NAMES-AND-HELPERS-GO`) · DEFERRED 2026-12-11: owner — rows found mid-task wait at the task's bottom for one churn review
- **`RT-PKG-THE-NAMESPACE-BOOTSTRAP-MOVES-BEHIND-THE-INSTALL-DOOR-AT-THE-NEXT-PIN-BUMP` — The namespace bootstrap moves behind the install door at the next bundled-Hermes pin bump, so upstream merges and Eternia reach it only through one door** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-install-and-update2, held from `RT-PKG-THE-FORKS-INSTALL-AND-UPDATE-CODE-LIVES-BEHIND-ONE-DOOR` slice 4c on the coordinator's ruling 2026-12-11) · seen 2026-12-11: Eternia's `installer/hermes/bundled-hermes.lock.json` pins Hermes 75c5913 (desktop) and 28e2758 (phone), neither with `hermes_cli/fork_install/`; Eternia's `scripts/ci/bundled_hermes/common.py` SMOKE_IMPORTS and `packages/agents/eternia_hermes_embedded/python/eternia_phone_entry.py:218` import `hermes_cli._namespace_bootstrap` at those pins, so moving the file now breaks bundle staging and the phone boot · what: Hermes half: `hermes_cli/_namespace_bootstrap.py` (697 lines, needs rewrite) moves into `hermes_cli/fork_install/` split into topic modules (id rules, layout, CLI pre-parse, QA pool lookup, manifest); its 10 features' importers, `hermes_cli/namespace_cmd.py`, the fork line at `hermes_cli/main.py:438`, the bundle profiles and the tests repointed to the door, no shim. Eternia half, ONE change at that bump: both pins moved to a Hermes commit whose door serves `NamespaceRefused` (landed by this lane) plus the two import edits (the phone entry and SMOKE_IMPORTS name `hermes_cli.fork_install` and the submodules the closure needs) · architecture: fork-extraction-runbook "What differs in Hermes" (folder and facade, no re-export shims) · mandate: owner 2026-12-11 "Yes, start them" on the fork extraction runbook · done when: the old path is gone, the map shows the file in its home, Eternia stages both bundles at the moved pins · size: L · waits: launcher `DIST-DESKTOP-INSTALLERS-SHIP-A-HARNESS-WITH-LIVE-MESSAGING` · reviewed 2026-12-21 w1224.1 (Hermes half done; Eternia half goes with the pin bump of the switch) · BLOCKED 2026-12-11: launcher — `DIST-DESKTOP-INSTALLERS-SHIP-A-HARNESS-WITH-LIVE-MESSAGING`: the desktop pin bump (the phone pin moves on its own and must reach a door commit too); a pin bump re-takes the signing lists and belongs to the release flow, not an extraction lane (coordinator 2026-12-11) · handoff 2026-12-19 (w1219ah-hmstores): Hermes half done (cf28dc4f4a, landed in 081ff4ba11; owner 2026-12-19: Hermes's foundation, its modules, is finished first): the bootstrap already lives at hermes_cli/fork_install/namespace_bootstrap.py, now split into the CLI pre-parse plus fork_install/qa_provider_pool.py, with the id rules, layout and refusals moved down into agent_runtime/install_roots/namespace_layout.py behind the install-roots door, and its importers repointed with no shim. Eternia's phone entry still reads NamespaceRefused from namespace_bootstrap, and SMOKE_IMPORTS' module path is unchanged. Left: the Eternia pin-bump half only (both pins at a commit with fork_install); BLOCKED reason unchanged.
- **`RT-PKG-THE-MCP-OPERATING-MANUALS-SAY-WHEN-THEIR-INSTALLED-COPY-IS-OLDER-THAN-THE-SHIPPED-ONE` — The MCP operating manuals' freshness check, which can no longer fire, is deleted, so no code claims a check that never runs** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-skillptr3, while working `RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES`) · seen 2026-12-11 (read in code, lane branch `lane/w1127m-skillptr3` at `7e9023d43e`): `agent_runtime/skills/freshness.py` `stale_skill` found the manuals' shipped copy only through the promotion provenance; with the promotion copy deleted (owner ruling 2026-12-11, no promotion copy) the only shipped source left is a built-in harness skill's own package (`harness_skill_source_package`), so the stale clause in `agent_runtime/mcp_admission/outcomes.py` never fires for the manuals; `tests/agent_runtime/test_skill_freshness.py` now fakes them as harness skills · siblings checked: no other skill used the provenance as its shipped source · do: delete `agent_runtime/skills/freshness.py` with its door names, `render_stale_manual_clause` in `agent_runtime/mcp/admission/outcomes.py` with its call in `agent_runtime/chat_tools/chat_lane_scope.py:282-285`, and `tests/agent_runtime/test_skill_freshness.py`; shipping the manuals as harness skills is not taken: they live in Eternia's `agent_prompts/skills/` and skills are pointers (owner 2026-12-11), so Hermes holds no shipped copy to compare · architecture: L2 skills and the mcp admission line, deletions only · mandate: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lean, dead code) · reviewed 2026-12-12 w1127m.61 (changed: the only caller passes the admitted MCP manuals, and `_shipped_copies` yields only for `HARNESS_SKILLS` (the four `harness-*` skills), so the clause cannot fire; restoring it would need a second copy the skill-pointer ruling removed; churn check: a reader gains no false check; guessed: no other server's manual is a harness skill, the admission vocabulary maps only `launcher_qa`'s two) · reviewed 2026-12-21 w1224.1 (the check cannot fire; about 270 lines with its test) · READY 2026-12-12 · unblocked 2026-12-12: `RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES` closed
- **`RT-PKG-A-REALM-RE-KEY-REFUSES-WHEN-THE-SERVE-REGISTRY-CANNOT-BE-READ` — A realm re-key started while the serve registry cannot be read waits instead of running beside a serve it could not see** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmdoors-serve, 2026-12-13) · read in code, not reproduced: the realm re-key triggers' serve probe (bound to `another_serve_is_live` at the serve boot and the argv adopt) gets the default `on_fault=False`, so an unreadable registry reads as no serve, while the probe's comments and the helper's docstring say a fault refuses · do: bind the probe with `on_fault=True` (or make the comments match a ruled answer), test the fault through the re-key's own door · done when: a re-key with an unreadable registry refuses, seen red without the change · size: S · reviewed 2026-12-13 w1127m.75 (churn review; holds as read: `another_serve_is_live(store_root, *, on_fault=False)` (`agent_runtime/serve/registry/listing.py:91`, docstring: each caller names the way it fails) is bound without `on_fault` at `hermes_cli/harness_parts/serve/boot_phases.py:866-868` and `hermes_cli/harness_parts/realm_commands.py:202-205`, while the trigger's comment (`agent_runtime/realms/rekey/realm_rekey_triggers.py`, near :121) says an unknown answer waits; the other caller names `on_fault=True` (`persona/chat_send_queue.py:138`); the bind sites are harness-cli code, not yet extracted, so it stays held; security: store integrity on this install (a re-key beside a live serve), no access change; status kept) · reviewed 2026-12-21 w1224.1 (boot_sweeps.py:87 passes no on_fault, so an unreadable registry reads as no other serve) · DEFERRED 2026-12-13: bugs recorded, checked after extraction · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`
- **`RT-END-CHAT-SENDS-AND-STEERS-MOVE-ONTO-THE-SESSION-AUTHORITYS-VERBS-INSTEAD-OF-A-FORK-QUEUE` — A chat's queued sends and steers live with the session that runs the turn, so no fork file queue, inbox or poller sits around a turn** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1221w-hmcoredel, R10 of the turn-engine check TURN_ENGINE_VS_UPSTREAM) · read 2026-12-21: upstream's busy queue never sees a fork send (the chat-root lease is taken before prompt.submit) and holds text only, merging consecutive texts into one turn, which loses per-message ids, queue_position, per-entry stop and idempotency; session.steer drops platform_id and metadata (steer_of / steer-next linkage). In-memory fork plan (owner ruling: restart drops queued and steers, wire unchanged): chat_root_send_queue API over serve-scoped memory (no new process global), runner on wake only, steer straight to the live agent, boot requeue gone; the one-shot CLI steer and the no-serve CLI busy send stop working cross-process · files: mission_chat_steer, chat_root_send_queue, chat_root_send_runner, send_runner_wake, chat_send_queue slice, leftover_steer ledger, boot_sweeps._requeue_dead_turn_steers · done when: no queue or steer files, no poll thread, runtime.chat.steer and the queued answer keep their shape · size: L · filed 2026-12-21 by w1221w-hmcoredel · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (carries the delete of the old chat engine) · carries since 2026-12-21 (row sweep w1224e): the delete of the old chat engine as a whole (step H6: _w1217a/FRONT_DOOR_DESIGN.md 9.1 as corrected by CUTOVER_AUDIT.md), and what these folded rows ask to be looked at once after it: a chat pruned or archived with `hermes sessions` leaves the open chat list (`RT-PKG-AN-AGENT-CHAT-PRUNED-OR-ARCHIVED-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH`); `hermes sessions delete` leaves no agent pointing at the chat (`RT-PKG-A-CHAT-DELETED-WITH-HERMES-SESSIONS-DELETE-LEAVES-NO-AGENT-POINTING-AT-IT`); closing markers are worded by Eternia from their kind (`RT-PKG-A-TURNS-CLOSING-MARKERS-ARE-WORDED-BY-ETERNIA-FROM-THEIR-TYPED-KIND`); the create-time prewarm goes (`RT-PKG-THE-PERSONA-PREWARM-IS-KEPT-ONLY-IF-A-PER-CALL-READ-STILL-GAINS-FROM-IT`); re-time send preparation on the new route (owner: keep parked) (`RT-FU-AN-EXISTING-MISSION-CHAT-PREPARES-ITS-NEXT-SEND-WITHIN-THE-TURN-BUDGET`); agent requests to a paired computer keep their address rules (`RT-FU-AN-AGENT-REQUEST-RUNS-ON-ITS-TARGETS-OWN-SERVE-FOUND-BY-THE-FULL-ADDRESS-ITS-INSTANCE-CARRIES`); an agent request to a paired computer is read live on two computers (`RT-FU-AN-AGENT-REQUEST-TO-A-PAIRED-MACHINE-IS-READ-LIVE-ON-TWO-MACHINES`); a question can be dismissed (`RT-PKG-A-QUESTION-AN-AGENT-ASKED-CAN-BE-DISMISSED-ON-EVERY-RUNTIME`); keep-warm has one timer (`RT-SM-KEEP-WARM-REGISTERS-WITH-THE-IDLE-TURN-KEEPER`); lock, pid and busy copies go, do not fold them first (`RT-END-THE-TURN-PIPELINE-FOLDS-ITS-DUPLICATES-BEFORE-IT-MOVES`); a question you moved past stops showing (`RT-FU-A-QUESTION-YOU-MOVED-PAST-LEAVES-THE-AGENT-LIST-WHEN-YOU-MOVE-ON`); measure memory per ready agent again if upstream keeps agents ready (owner asked) (`RT-FU-EACH-CHAT-AGENT-HERMES-KEEPS-READY-COSTS-A-KNOWN-AMOUNT-OF-MEMORY`); time the first reply after start once (`RT-FU-THE-FIRST-REPLY-AFTER-HERMES-STARTS-DOES-NOT-SPEND-HALF-A-SECOND-LOADING-THE-SEND-CODE`); a Home send reads no other chat (`RT-FU-OPENING-A-NEW-CHAT-DOES-NOT-SLOW-ITS-OWN-FIRST-REPLY-WITH-READS-OF-OTHER-CHATS`); a room turn runs for the agent that owns the room (`RT-FU-A-DISCUSSION-ROOM-TURN-IS-REFUSED-BECAUSE-ITS-TEST-AGENT-IS-NOT-THE-ROOMS-OWNER`); a room turn with an unknown outcome offers recovery (`RT-FU-A-DISCUSSION-TURN-WITH-AN-UNKNOWN-OUTCOME-OFFERS-RECOVERY-WITHOUT-A-RESTART`); getting a chat ready never makes a second agent (`RT-FU-GETTING-A-CHAT-READY-NEVER-MAKES-A-SECOND-COPY-OF-A-BUSY-AGENT`); re-time room turns (`RT-ROOM-TURN-CONNECTION-CHURN`); re-time the first room turn (`RT-GROUP-MEMBER-FIRST-TURN-COLD-START`); a warm turn does not re-read its history (`RT-WARM-AGENT-TURN-SKIPS-THE-HISTORY-REREAD`); a picture you sent shows as words and picture only (`RT-FU-A-PICTURE-SENT-TO-AN-AGENT-COMES-BACK-IN-THE-CHAT-HISTORY-WITH-ITS-SAVED-PATH-AND-A-SCREENSHOT-LINE`); a streamed reply keeps its line breaks (`RT-FU-A-STREAMED-REPLY-KEEPS-ITS-LINE-BREAKS-IN-THE-LIVE-TURN-RECORD`); a first send that failed leaves no stray agent (`RT-PKG-A-START-NOBODY-RETRIED-IS-SETTLED`); a repeated send never places two agents (`RT-PKG-EVERY-PLACER-PLACES-EXACTLY-ONCE`); a new agent is not taken by another send (`RT-PKG-A-CRASHED-STARTS-NEW-AGENT-IS-NOT-TAKEN-BY-ANOTHER-SEND`); a chat of another agent copy is refused (`RT-FU-A-PIN-NAMING-ANOTHER-INSTANCE-OF-THE-OWNERS-PERSONA-IS-REFUSED`); old turn-state words go (`RT-FU-A-TURN-RECORD-IS-WRITTEN-IN-JOURNAL-STATES-ONLY`); the cached sign-in refusal goes or is keyed by profile (`RT-FU-A-PROFILE-BOUND-AGENTS-CACHED-PROVIDER-REFUSAL-IS-FOUND-ON-ITS-FIRST-SEND`); live frames and refusals (`RT-FU-THE-CHAT-TURNS-FRAMES-AND-FRONT-DOOR-HOLD-NO-RACE-OR-LEAKED-READ`); live frame limits and default title (`RT-FU-THE-CHAT-TURN-BOUNDS-ITS-LIVE-FIELDS-AND-MINTS-ITS-ROOT-THROUGH-ONE-AUTHORITY`); a name you give a new chat shows on it (`RT-FU-A-NAME-ASKED-FOR-A-NEW-CHAT-IS-THE-NAME-ITS-SEAT-WEARS`); a turn that cannot run says why (`RT-PKG-A-TURN-WHOSE-SERVE-HAS-NO-HARNESS-PARSER-FAILS-OUT-LOUD`); the harness and serve import circle clears (`RT-PKG-THE-CLI-HANDLERS-READ-THE-SERVE-REQUEST-WITHOUT-IMPORTING-THE-SERVE-ENGINE`); the chat owner check has one home (`RT-PKG-THE-CHAT-OWNER-CHECK-SITS-WITH-THE-CHATS-STORE-WITH-THE-WORDS-IT-NEEDS`); accept receipts and steer records go (`RT-SM-THE-ACCEPT-RECEIPT-AND-THE-STEER-RECORD-READ-THE-JOURNAL-AND-THE-LEASE`); its test goes (`RT-FU-THE-PROJECTION-CRASH-CHAT-TEST-IS-RED-ON-CLEAN-MAIN`) · DEFERRED 2026-12-21: the owner accepted route D; waits for the gates in _w1217a/E6_NOTES.md, CUTOVER_AUDIT.md and CUTOVER_VERBS.md
- **`RT-END-THE-RUN-BUDGET-LEDGER-IS-DERIVED-ON-READ-WITH-ITS-BLOCK-SHAPE-KEPT` — A turn's run-budget block is built when it is read from what the turn recorded, so no fork ledger object rides the turn** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1221w-hmcoredel, R7 of the turn-engine check, rewritten) · read 2026-12-21: upstream run_budget_seconds enforces nothing (an 80% wrap-up notice in conversation_loop._maybe_inject_run_budget_wrapup and wait caps); turn_finalizer's budget_exhausted is the iteration budget, so the fork's wall checkpoint (lands_turn), tool-boundary gate, reserve math and hard wall stay fork-only; the cut is RunBudgetLedger/RunBudgetEntry in chat_turn/engine/run_budget.py replaced by one pure builder over the record (limits, elapsed, api_call_count, usage, budget_trigger), about -200 net · risks: (1) read_search counts and the checkpoint's remaining_at_checkpoint_seconds / iterations_reclaimed are not on the record, so they must stay persisted; (2) Eternia's harness_run_budget.dart and its golden tests pin the block's exact keys and enums · keep: --qa-checkpoint-after-seconds (no Dart sender, but the QA live scripts use it; the QA override delete planned after landing C must keep it or check those scripts first), checkpoint_summary, wall_budget, budget_exhausted · done when: no ledger object, the block reads identically, tests green · size: M · filed 2026-12-21 by w1221w-hmcoredel · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (about 200 lines (its own estimate)) · folded here 2026-12-21 (row sweep w1224e): a budget trip after the run keeps the reply (authority_policy.py:376) (`RT-PKG-A-CHAT-TURN-BUILDS-ITS-REQUEST-TARGET-AND-BUDGET-ONCE`) · DEFERRED 2026-12-21: a fresh lane after landing C
- **`RT-END-A-CHATS-OWN-QUEUED-MESSAGES-CAN-RUN-AS-SEPARATE-TURNS-HELD-ABOVE-UPSTREAMS-QUEUE` — When wanted, a chat's queued messages run one turn each, held by the fork plugin and submitted on turn end, so upstream never merges them** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (owner 2026-12-22 in the coordinator session: "file that as a deferred row for later", on keeping a real one-turn-per-message queue) · context: under the front-door switch (_w1217a/FRONT_DOOR_DESIGN.md, FRONT_DOOR_RULINGS.md) the person's own queued messages merge into one turn as upstream does (owner ruled "auto dynamic steering, fast and better UX"); automation keeps its own author ids · plan: the eternia-harness plugin holds the per-chat queue on the authority side and submits the next message from the turn-end hook (`on_session_prompt_settled`, the same hook the agent-to-agent round trip uses), so it survives Eternia closing and the phone killing the app; per-chat setting or per message kind; no upstream line edits · done when: with the setting on, three messages sent during a running turn run as three turns in order, Stop and Edit (cancel + resend) still work per row, and a kill -9 resolves as unknown without resending · size: M · filed 2026-12-22 by coordinator · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · DEFERRED 2026-12-22: after the front-door cut-over, only if the owner wants it

## Tasks — 2026-11-09 (owner: every row belongs to a task; plan QUEUE_TASKS_AND_SUBTASKS)

- **`TASK-HERMES-TEST-ISOLATION` — Agent engine tests: a run never hangs, leaks onto your machine or breaks on Windows** · task: hermes-test-isolation · 2 subtasks on 2026-11-16 (2 deferred; w1115e-ts closed FH-SEAL-LEFTOVER-THREADS-AND-CHILDREN DONE 3c2769a425); was "3 subtasks on 2026-11-16 (2 deferred, 1 ready: `FH-SEAL-LEFTOVER-THREADS-AND-CHILDREN`, scoped to its four leakers by review w1115e.18)" · review w1118a.66: passed `FH-FU-THE-SLOT-SETUP-SHELL-TESTS-FAIL-ON-WINDOWS` (READY, REQUIRES windows, test-only) · READY 2026-12-14 · waits: `FORK-LANE-HOMES-REAL-PATH` · reopened 2026-11-15 (w1115e-h8): its DEFERRED status was stale — FH-REKEY-CENSUS-BRAIN-WORKTREE-RED-ON-WINDOWS (READY 2026-11-13) and FH-AGENT-TESTS-READ-THE-REAL-INSTALL-FACTS (READY, reviewed w1115e.5) are open under it · reopened 2026-11-12: owner — deferred-task review, batch 1: "Yes, as recommended" — five of its rows are ready, two of them Windows test failures · was dEFERRED 2026-11-10: every subtask is deferred · unblocked 2026-11-10: owner deferral triage ("rest of the triage is good") reopened `RT-WRITING-COMMAND-HOME-SKELETON`; 9 deferred rows archived · handoff 2026-11-09: w1109a-hm-iso closed FH-LIVE-GUARD-PATH-READ-AS-SPAWN (3e0292cfe4) and FH-WORK-STORE-FIXTURE-LOST-IN-ONE-PROCESS (147d9316f6, a pytest 9.1 Dir-node conftest bug fenced by regrouping args); the two READY rows left (RT-WINDOWS-BASELINE-REGRESSIONS, FH-PYTEST-HOME-BIN-LEAKS-INTO-USER-PATH) need a Windows box, their rows carry the steps · handoff 2026-11-10 (w1110a-org): recounted — `FORK-BUNDLE-PROFILES-SDK-PACK-TEST-HANGS` (READY, filed today) was uncounted, and `FORK-NEMO-PYD-OLD-DELETE` (delete the retired shared test venv) moved in from embedded-hermes · handoff 2026-11-10 (w1110b-hm): closed FORK-BUNDLE-PROFILES-SDK-PACK-TEST-HANGS (137f34928f: nothing waited, a CPU-bound closure walk that re-parsed every installed METADATA per walk; memoized, reproduced timeout at a 1/16 core share now passes); READY left: FH-GUARD-PROBE-SCAN-RED-WINDOWS (a Windows box) · handoff 2026-11-10 (w1110d-hm2): closed RT-WRITING-COMMAND-HOME-SKELETON (2a10c0de0c: the control's SOUL.md expectation was stale on a box whose git reads no checkout identity; qualified both ways); no READY subtask left — every remaining subtask is DEFERRED · handoff 2026-11-12 (w1112a-hmtests): closed FH-WORK-WRITER-TZSET-WINDOWS-RED (f36529afb51: the day zone is injectable, no tzset) and FH-GROUP-COMPUTE-QUESTION-RED-WINDOWS (cdedd83a44b: a room view no longer waits on a member dispatch in flight); FH-MAIN-RED-SPAWN-FENCE-TOOL-NOT-ARGV0, FH-MAIN-RED-SILENT-PACKAGE-PATCHES-THREE and FH-MAIN-RED-SAFE-MODE-TIMEOUT were stale, closed on 366fc0773d, 71d93d0079 and f562dfe61c; no READY subtask left, claim released · reopened 2026-11-13 (w1112b-hm5): FH-MAIN-RED-COMMAND-DISCOVERY-SERVE-GUARD (READY) moved in from TASK-UPSTREAM-LOAD-FLAKES (review batch 6 §0) · handoff 2026-11-13 (w1112b-hm6): closed FH-MAIN-RED-COMMAND-DISCOVERY-SERVE-GUARD (5e33173642: the guard admits a `serve --isolated` whose HERMES_HOME and HOME are both re-homed; the discovery test passes, its strict xfail dropped); no READY subtask left, claim released · handoff 2026-11-16 (w1115e-fh): reopened: its DEFERRED was stale — FH-CHILD-STARTUP-FINDER-AND-SPAWN-STAND-INS-RECURSE (READY, reviewed w1115e.31) is open under it; 3 subtasks (1 ready, 2 deferred) · handoff 2026-11-16 (w1115e-fh): closed FH-CHILD-STARTUP-FINDER-AND-SPAWN-STAND-INS-RECURSE DONE e85721d9f1; 2 subtasks left, both deferred · triage 2026-11-19 (w1118a-triH): owner said "do all the deffered too actually see if it should be archived, its stale and should be archived or we should undefer it" — closed `FORK-P0-VALIDATED-SUITE-FROZE` as stale (ADR 0016 retired the whole-tree run that froze; the 2026-10-16 whole-tree gate and the 2026-10-17 every-file-alone pass ran its four files after the freeze) and `FH-WORK-ROW-SCRIPT-FOUR-REDS-ON-MAIN` as churn ("check for churn too"; a red on main is not a row); 1 subtask left, `FORK-LANE-HOMES-REAL-PATH`, kept deferred for the owner's workstation sitting; the task stays DEFERRED, waiting on it alone · handoff 2026-12-14 (w1214g-green): Windows slot setup (4a2db8a573c) and personal board cleanup (bb6c2a0eb89) are DONE. The November deferral count is stale. Six other checks remain READY and the workstation home-path check remains deferred.
- **`TASK-PREPUSH` — Agent engine checks: pre-push, CI and the full suite run fast and alike on every machine** · task: prepush · after review w1118a.84 2026-11-21: passed `FH-PREPUSH-TOUCHED-RAN-60-S-ON-SIXTEEN-CONFIG-AND-PROVIDER-TEST-FILES` narrowed (re-time two whole-fork walk files first, budget not raised; folds lane w1118a-tree's 66.9 s snapshot-fence sighting) and set this task READY, as review w1118a.27 D2 did under the owner's 2026-11-19 ruling: a task with a reviewed READY subtask is READY; one subtask more than the counts that follow · after review w1118a.83 2026-11-21: passed `FH-PREPUSH-TOUCHED-RAN-OVER-ITS-60-S-ON-THE-PHONE-WHEEL-SESSION-TEST` as a repeat of archived `FH-PREPUSH-TOUCHED-OVER-BUDGET-ON-THE-EMBEDDED-PHONE-SESSION-FILE` (READY XS: re-time first, budget not raised); one subtask more than the counts that follow · review w1118a.34: `FH-PREPUSH-TOUCHED-KILLS-THE-REAL-CLOSURE-BUNDLE-TESTS` (filed by w1118a-hbundle) triaged out as churn and DEFERRED for the owner; the task stays DEFERRED · 1 subtask open on 2026-11-16 (`FH-CI-MAIN-LARGE-RUNNER-QUEUE`, DEFERRED; w1115e-q4 closed `FH-PREPUSH-DOC-CITE-OVER-BUDGET-UNDER-LOAD` as churn, owner 2026-11-16 "sounds good" on review w1115e.19; w1115e-rr2 closed FORK-PR-RUN-TESTS-PARALLEL into FH-UPSTREAM-PRS-REBASE-V0231; earlier: w1114a-hfix2 closed `TOOL-FIVE-TESTS-UNWIND-THE-TEST-SANDBOX` and `FH-PREPUSH-DOC-CITE-REDS-UNDER-LOAD`, w1114a-hprepush closed `FH-PREPUSH-SKIPS-NAME-CENSUS-ON-PYTHON-CHANGE`; the 5 ready all need an idle Windows box) · w1118a-hfh2 closed the overrun-line subtask (9dc3831ac4: the line names a live row or this task, never a retired ID); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.26 D2: set the task READY; why: a task with a reviewed READY subtask is READY by the grammar, and this changes only the task's line, not the owner's deferral of the CI row; rejected: leaving it DEFERRED, which hides a takeable subtask · was deferred 2026-11-16 while its one open subtask was the owner-deferred CI row · reviewed 2026-11-19 w1118a.26 · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hfh2: back to DEFERRED once its READY subtask closed; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · w1118a-hfh3 closed the pushed-lane-branch close subtask (53b51dd55d: a row op lands on main and both close guards check origin/main); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.27 D2: set the task READY; why: it now holds a reviewed READY subtask, and only the task line changes; rejected: a new task for one row (a new task needs two subtasks) and leaving it DEFERRED · was deferred 2026-11-19 by w1118a-hfh2 when its overrun-line subtask closed · reviewed 2026-11-19 w1118a.27 · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hfh3: back to DEFERRED once its READY subtask closed, as w1118a-hfh2 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · waits: `FH-CI-MAIN-LARGE-RUNNER-QUEUE` · review w1118a.62: passed `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE`; closed DESKTOP-QJ7DDV2's two loaded-box overrun rows under the owner's rule that a slow push check is recorded as owed, not a row; two subtasks fewer than the counts that follow · RULED 2026-11-20: owner said "sure make sure it not churn first" (asked whether to reopen this task for `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE` alone) — coordinator churn check: not churn, it restores the recorded proof that the agent-create security backstop is tested (a correctness gain, size S); `FH-CI-MAIN-LARGE-RUNNER-QUEUE` stays the owner's deferral · was READY 2026-11-20 for that row · w1118a-hrt3 closed `FH-A-MUTATION-CLAIM-NAMES-A-CREATE-BACKSTOP-LINE-THAT-IS-GONE` DONE b8a965170a (hh13 targets `service_backstop(self.caller, method=self.METHOD)`, seen red under its mutation; landed 70ef963fbf); one subtask fewer than the counts that follow · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hrt3: back to DEFERRED once its READY subtask closed, as w1118a-hfh2 and w1118a-hfh3 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · review w1118a.63: filed and passed `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` (D1, READY); closed `FH-PREPUSH-TOUCHED-OVERRAN-WITH-44-NAMED-TEST-FILES` under the owner's rule that a slow push check is recorded as owed (D4) · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.63: the task READY again, since a reviewed READY subtask makes it so (review w1118a.26 D2) · RULED 2026-11-20: owner said "go as reccomended" (keep TASK-PREPUSH open for FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR only) · handoff 2026-11-20 (w1118a-hprep): was READY 2026-11-20 for `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` (review w1118a.63 D1) · w1118a-hprep closed `FH-PREPUSH-NEVER-CHECKS-THAT-MUTATION-CLAIMS-STILL-ANCHOR` DONE 95cb5eba4f (the eight claims re-anchored and each seen KILLED by its own test; prepush runs the anchor test in the touched lane when the registry or a claimed file changes, 2.4 s there); its one open subtask, `FH-CI-MAIN-LARGE-RUNNER-QUEUE`, stays DEFERRED, the owner's · RULED 2026-11-20: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-hprep: back to DEFERRED once its READY subtask closed, as w1118a-hfh2, w1118a-hfh3 and w1118a-hrt3 did; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, which would offer lanes a task with no takeable subtask · handoff 2026-11-22 (wave-start sweep w1122b-sweep): closed the gates hang-guard row as churn on the owner's 2026-11-15 call (iii) precedent and filed the design question `FH-A-PUSH-CHECK-THAT-RUNS-LONG-ON-A-BUSY-BOX-ASKS-FOR-NO-QUEUE-ROW` (DECISION): prepush's own overrun line asks for a new row under this task for every overrun, and since 2026-11-15 eleven such rows were closed as churn by the owner or by reviews on his precedent; open now: that DECISION, `FH-CI-MAIN-LARGE-RUNNER-QUEUE` and `FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT` (both DEFERRED, the owner's) · DEFERRED 2026-11-22: owner — its open subtasks FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT are both the owner's deferrals · RULED 2026-11-21: owner — "yea lets do it" (asked whether to wake TASK-PREPUSH so its push-time rows can run); FH-CI-MAIN-LARGE-RUNNER-QUEUE stays DEFERRED as launch-v1 work (owner 2026-11-19) · handoff 2026-11-10: w1110c-hmprepush closed LINE-ENDINGS-MEMO-RED-WINDOWS (7b3e61beeac) and cut the Windows gates step 98 s red -> 32 s (9d87a13109c) and made heavy files shard on Windows (60cb78a0020); the 4 READY rows left are measurement work for an idle Windows box: GATES-OVER-BUDGET (start-up cost, not a gate), TOUCHED-NAMED-HEAVY-OVER-BUDGET (one 36 s room test), and the new PREPUSH-SH-TEST-SLOW-WINDOWS and DOC-CITE-OVER-BUDGET · handoff 2026-11-10 (w1110c-hm2): closed HELPER-NAME-ANSWER-TWO-OWNERS (ca01c1e694e) and DOC-CITE-OVER-BUDGET (23b58f843ce, a suffix index; idle 1.9 -> 1.5 s), refuted PREPUSH-SH-TEST-SLOW-WINDOWS (designed waits, already sharded by 60cb78a0020), cut the row guard 3.75 -> 1.63 s toward GATES-OVER-BUDGET (92d119a3f68; gates 16.2 s at load 3, still over its 10 s budget on Windows start-up), filed CENSUS-OVER-BUDGET (36.3 s at load 14); READY left: GATES-OVER-BUDGET and CENSUS-OVER-BUDGET (need an idle Windows box, load < 2), TOUCHED-NAMED-HEAVY-OVER-BUDGET (untouched: speed the 36 s twelve-member room test) · handoff 2026-11-10 (w1110c-hm3): closed TOUCHED-NAMED-HEAVY-OVER-BUDGET (5cd83a166db: twelve-member test 35-38 s -> 23-25 s at CPU ~95 %) and verified WINDOWS-EOL-COLD-ARGV cold (e40ba3032b); filed EOL-GATE-COLD-TIMEOUT; READY left need an idle Windows box: GATES-OVER-BUDGET, CENSUS-OVER-BUDGET, WORK-V1-CLAIM-GATES-WINDOWS-BUDGET, plus EOL-GATE-COLD-TIMEOUT · handoff 2026-11-10 round 2 (w1110c-hm3, box at CPU 100 %): 8 -> 5 python starts before the first test (60ae94b5331) and imports found once per tree (11e28051026, no measured win); prepush on 11e28051026 still kills gates at 22.0 s (load 101) — the rest waits on `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` (owner decision) and idle-box readings; filed `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP`; touched step 85.3 s (load 64) and 68.5 s (load 61) here, all `tests/agent_runtime/test_discussion_runtime.py` (41-59 s alone) — belongs on w1110c-hmssh's `FH-PREPUSH-TOUCHED-OVER-BUDGET` once it lands; claim released · handoff 2026-11-10 (w1110c-hm3b): `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` ruled fork-side and worked — the bundled runner's leftovers scan 37.5 s -> 3 s (ab80b93d269); the gates stay per-file until the bundled runner has a small-run path (~20 s of landing-gate work); claim released · handoff 2026-11-10 round 2 (w1110c-hm3b): closed `FH-UPSTREAM-RUNNER-ONE-PROCESS-GROUP` (171b40979aa) — the gates run as bundles via `run_tests_bundled.sh --small`, 17.7-19.5 s vs 22.7-25.9 s per-file at CPU 80-93 %, still over the 10 s gates budget (`FH-PREPUSH-GATES-OVER-BUDGET`); claim released · handoff 2026-11-11 (w1110d-hmprepush, Linux): closed LINUX-BOX-NO-NODE-UPSTREAM-REDS, LINUX-BOX-NO-RIPGREP-SEARCH-REDS and LINUX-SOURCE-UPDATE-FILES-RED-ON-MAIN (57b6119257: host-tool reds skip by id-mark, update_finish's agent_runtime reds strict-xfail); EOL-GATE-COLD-TIMEOUT fixed for a cold memo (c929a655bd, cold fixture 7.5-9.5 s -> 3.9 s here), Windows cold run owed; the 5 READY rows left all need an idle Windows box (REQUIRES windows), with Linux readings on CENSUS (profile), GATES (Linux also overran at load 28), WORK-V1-CLAIM and TOUCHED · triage 2026-11-19 (w1118a-triH): owner said "check for churn too" — closed `FH-PREPUSH-TOUCHED-KILLS-THE-REAL-CLOSURE-BUNDLE-TESTS` and `FH-DUPLICATE-LITERAL-GATE-RED-ON-THE-GIT-PORT` as churn; `FH-CI-MAIN-LARGE-RUNNER-QUEUE` kept deferred as launch-v1 work (owner "the launch v1 tasks should remain deffered imho"); the task stays DEFERRED on it · handoff 2026-11-20 (w1118a-fulltime-hm): w1118a-fulltime-hm closed FH-DAILY-RUN-TIMES-EVERY-TEST (5abc9af657: the daily run times every test); back to DEFERRED on FH-CI-MAIN-LARGE-RUNNER-QUEUE · handoff 2026-11-21 (w1118a-retime): w1118a-retime closed FH-PREPUSH-TOUCHED-RAN-OVER-ITS-60-S-ON-THE-PHONE-WHEEL-SESSION-TEST REFUTED (f47d9c5540): one attempt of the file is 41.3 s, inside 60 s; the 81.9 s overrun is the [phone] red on main doubled by the runner's flake retry; its mention above (passed at review w1118a.83) is history; the open subtask is FH-CI-MAIN-LARGE-RUNNER-QUEUE, DEFERRED, the owner's · handoff 2026-11-21 (w1118a-retime): RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — w1118a-retime: back to DEFERRED once its READY subtask closed; why: its only open subtask is the owner-deferred CI row, so nothing in it can start; rejected: leaving it READY, a task with no takeable subtask · handoff 2026-11-21 (w1118a-hsmall): w1118a-hsmall closed FH-PREPUSH-TOUCHED-RAN-60-S-ON-SIXTEEN-CONFIG-AND-PROVIDER-TEST-FILES DONE b82cc57195: the snapshot fence freezes its kept trees, cutting the file from 71 s to 20 s; the import-layer walk takes 26 s when the box is quiet, so its overrun was load; one subtask fewer than the counts on this line · handoff 2026-11-22 (w1118a-blob): w1118a-blob closed FH-THE-BLOB-SIZE-GUARD-ACCEPTS-THE-COMMITTED-MATCHER-WHEELS DONE b0217eb52b: prepush gains a blob-size step (scripts/ci/fork_blob_size.py, 0.2 s, work ceiling 1) and fork-gates.yml a blob-size job; one subtask fewer than the counts on this line; open then: the gates hang-guard row READY (closed 2026-11-22 as churn by w1122b-sweep), FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT DEFERRED · handoff 2026-11-22 (w1122b-hmorigin): closed FH-A-PUSH-CHECK-THAT-RUNS-LONG-ON-A-BUSY-BOX-ASKS-FOR-NO-QUEUE-ROW DONE 0857356485 (landed 3554305b87): prepush's overrun line asks for no queue row for a step that only ran long; the one statement is Eternia docs/agent_context/PRE_PUSH_LANES.md's first rule, which hermes CLAUDE.md points at; its mentions above are history; open now: FH-CI-MAIN-LARGE-RUNNER-QUEUE and FH-INHERITED-E2E-TESTS-NEED-NO-SPECIAL-TIME-LIMIT, both DEFERRED, the owner's
- **`TASK-UPSTREAM-FOOTPRINT-LEDGER` — Agent engine: carry as little as possible on top of upstream, fixing bugs where they live** · task: upstream-footprint-ledger · 2 subtasks on 2026-11-15 (2 deferred: FH-UPSTREAM-PRS-REBASE-V0231 now holds the 22 held-PR rows folded by w1115e-rr2, RT-RECHECK-AFTER-THE-PRE-LAUNCH-HERMES-UPDATE the 33 re-checks after the update) · RULED 2026-12-03 (owner, "all recs are good", lane w1127m-hmfoot's four): (1) the drop slices land on the release-merge branch once it is green, so `main` takes one fast-forward with the ledger already lowered; (2) take upstream's skip-and-warn for a foreign-Python generation in `cron/worker_bootstrap.py` in place of the fork's refusal; (3) the fork's RPC methods move into a fork-owned contract file so the generated `gateway-contract.*` files return to upstream bytes, as its own plan after the seams package; (4) PR #124193 is closed once its credential-selection slice lands (owner approves the close; no comment without asking) · LIVE CHECK 2026-12-04 w1127m-hmlive (the archived FH-FOOT rows' live lines, owed until the primary fast-forward; YOURS = Eternia QA Debug build of origin/main `090fcabf0be` on the hermes primary 7fda3bf000, profile `stagec-smoke-2`, account `stagec-smoke`, staging, Linux Xvfb :251; pictures in Eternia tree qa-hmgone `_lane_logs/hmlive/live/`): `FH-FOOT-PLUGIN-HOME-KEY-IS-UPSTREAMS` done — the first chat turn after launch (fake model) answered inside 3 s of the send, not slower (a look, h4_t3s); `FH-FOOT-CREDENTIAL-PICK-OVERRIDES-UPSTREAMS-SELECTION` done — a pooled-provider chat: Base on Claude Fable 5.2 through the machine pool's Anthropic Account answered a real-model turn (h7_pooled_turn); left: `FH-FOOT-NOUS-LOGIN-URL-CHECK-IS-UPSTREAMS`'s Nous sign-in in Eternia Settings — Settings › Eternia Harness › Nous Portal runs `hermes portal` in a real terminal and needs a Nous account approved in a browser, which no lane may do; filed as `RT-FU-THE-NOUS-SIGN-INS-ARE-READ-LIVE-ON-THE-OWNERS-MACHINE` · READY 2026-12-03: 4 subtasks (1 needs plan, 1 ready from 2026-11-23, 2 deferred; the six FH-FOOT drop rows closed on merge/upstream-v0.23.6 by w1127m-hmrelease) · handoff 2026-12-03 (w1127m-hmfoot): the owner's "on upstream merge, we should try to reduce our code foot print" — its plan is cited on the `FH-FOOT-…` rows; census 234 files / +4,804 / −1,017 (218 production); against v0.23.6 upstream shipped or fixed only 2 S + 4 F + 2 H of 234 (no new plugin hook or reader lets a hook/carry row leave its file), so the merge re-seats ~40 edits and the seven `FH-FOOT-…` rows below drop about 8 files / 3% of lines (guessed); overtaken PRs: #125264 by #155424, most of #121642 by #155411, #124210's stdio `HERMES_HOME` part by #148129, and #124193 is served by upstream's `credential_pool_selection` override; the rows wait for a review batch and run after the release merge carried by `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` is green · was READY 2026-11-23: w1123o-forkledger filed `FH-UPSTREAM-FILE-LINE-COUNTS-UPDATED-IN-THE-SAME-COMMIT` READY on the owner's 2026-11-23 word; 3 subtasks (1 ready, 2 deferred) · was DEFERRED 2026-11-15: every subtask was deferred — the PR rebases wait on the owner (2026-11-12 "no force-push for now"), the re-checks on the pre-launch hermes update · unblocked 2026-11-15: `FORK-HERMES-GH-AUTH-STATUS` closed by the owner · handoff 2026-11-09: FH-UP-FP-FIXTURE-LAGS-MAIN filed READY by w1109a-hm-2 · handoff 2026-11-10 (hm-release): the v0.23.1 release merge (branch `merge/upstream-v0.23.1`) closed four upstream-settled rows and refuted UP-TOOL-REQUEST-MIDDLEWARE-ORIGINAL-ARGS; filed eleven READY rows (the stale sync-gate script, footprint moves the merge measured, main reds it met, the PR rebase list) and two owner decisions · handoff 2026-11-10 (w1110d-foot): footprint 241 files / 1,024 deleted lines → 234 / 905; ready left: FH-UPSTREAM-PRS-REBASE-V0231 (all 22 branches conflict on upstream/main: one rebase lane per PR) and FH-FOOTPRINT-FORK-TEST-HUNKS-OUT (three test files, each needing a door or a sibling); blocked: two owner decisions (FH-FOOTPRINT-PROVIDER-UA-LAZY, FH-HARNESS-CORE-BROWSER-AFTER-V0231) and FORK-HERMES-GH-AUTH-STATUS (upstream issue) · handoff 2026-11-10 (w1110d-foot, round 2): owner ruled both decisions (go with recommended) and both landed (UA rebind aee036c873, browser-use in harness_core d572176d5c); FH-FOOTPRINT-FORK-TEST-HUNKS-OUT done (2f4fdc47f4: drain id mark, tombstone fork copy, doctor helpers + test_doctor at upstream bytes); footprint now 224 files / 871 deleted lines; ready left: FH-UPSTREAM-PRS-REBASE-V0231 (upstream-facing PR branch rebases: held for the owner) (FH-FORK-MARKS-WINDOWS-SKIPS-SEEN closed DONE 2026-11-12 on Windows, lane w1112a-hmwork); blocked: FORK-HERMES-GH-AUTH-STATUS (upstream issue) · handoff 2026-11-11 (w1110d-uprebase): FH-UPSTREAM-PRS-REBASE-V0231 BLOCKED on an owner decision — 18 of 22 PR branches rebased onto v0.23.1 locally and green, push commands for the owner in the wave folder; #128649 and #124190 need work, #125263 split and #128841 close recommended; ready left: FH-FORK-MARKS-WINDOWS-SKIPS-SEEN (needs a Windows run) · triage 2026-11-19 (w1118a-triH): owner said "do all the deffered too actually see if it should be archived, its stale and should be archived or we should undefer it" — both subtasks kept deferred: `FH-UPSTREAM-PRS-REBASE-V0231` holds the owner's "no force-push for now" / "pr branches should remain idle", and `RT-RECHECK-AFTER-THE-PRE-LAUNCH-HERMES-UPDATE` is launch-v1 work (owner "the launch v1 tasks should remain deffered imho"); nothing archived · handoff 2026-12-14 (w1214a-chat-store): The release dependency for storage and tool imports is complete at ad799a394e3 with no upstream edits. The install-state borrowing design question remains open.

## Design-fix tasks — 2026-11-15 (review batch w1115e.9, B59; filed by lane w1115e-dfile)


## Design-fix tasks — 2026-11-15 (review batch w1115e.8, B58; filed by lane w1115e-dfile)


## Filed on arrival — 2026-11-24 (lane w1124b-hermespush)


## Filed on arrival — 2026-11-23 (lane w1123o-forkledger)

- **`FH-UPSTREAM-FILE-LINE-COUNTS-UPDATED-IN-THE-SAME-COMMIT` — Every upstream file the fork changes shows its true changed line count, updated in the same commit that changes the file** · group: upstream-footprint-ledger · from: owner 2026-11-23 ("yes file it and file line counts should be done as soon as they are added not seperate rows"), on lane w1123o-forkledger's fork-ledger read · RULED 2026-11-23: owner — reverses the 2026-11-09 closure of `FH-UPSTREAM-LEDGER-NUMBERS-STALE` ("Bookkeeping ratchet with no user value", `80 — Archive/Queues/fork-hygiene-queue-2026-11.md`); per-file counts are now kept true · seen 2026-11-23 by w1123o-forkledger, measured `git diff --numstat --no-renames 3b42157858 origin/main` (fork d4ad5bec89): the file set and the fixture totals match (228 files, 878 deleted lines, 1 heavy), but `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md` under-counts added lines on 7 rows and no check compares per-file numbers: `uv.lock` 28 (measured 85), `hermes_cli/_subprocess_compat.py` 2 (28), `pyproject.toml` 97 (104), `agent/conversation_loop.py` 76 (81), `agent/prompt_builder.py` 33 (35), `agent/turn_api_error.py` 8 (10), `hermes_cli/backup.py` 3 (5); added lines are not ratcheted (`tests/fixtures/upstream_footprint.json` holds files, deleted_lines and heavy only) · rule: a commit that edits an upstream-owned file updates that file's ledger row (added and deleted) in the same commit — no catch-up rows, so the check runs on every commit or prepush (`tests/scripts/test_upstream_footprint.py` in the touched lane when an upstream path or the ledger changes), never as a periodic sweep · architecture: `scripts/upstream_footprint.py` and `tests/scripts/test_upstream_footprint.py` only (fork-owned); no upstream file · done when: the footprint test compares every ledger row's added/deleted with the measured diff against the merge base and fails on any mismatch (red recorded with one row's count changed); added lines are held from rising the way deleted lines are (fixture field plus owner-ruling reason on a raise); the 7 rows above are corrected; the rule is written where hermes `CLAUDE.md` and `Harness_Brain/50 — Agent Handoffs/Merging upstream.md` point to it · size S · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · READY 2026-11-23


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

- **`FH-CI-MAIN-LARGE-RUNNER-QUEUE` — hermes CI on `main` never finishes: upstream's jobs ask for runner labels ArcadiaLabsLLC lacks; run 39494050964 (`79d3fa5754`) queued since 2026-10-20 holds `ci-refs/heads/main`, every later push pending → cancelled; 0 green in the last 200 runs** · group: prepush · fork CI · evidence `306a622a64` (branch `w1021h/tooling`) · RULED 2026-10-22: owner — no larger runners; a fork seam maps upstream's large-runner labels to standard runners through a repository variable whose default is upstream's label · RULED 2026-10-25: owner — zero upstream footprint: one fork-owned workflow on `ubuntu-latest` / `windows-latest` running `scripts/run_tests.sh` over the validated lanes on `main` pushes, then the owner disables upstream's `ci.yaml` for the fork in the repository's Actions settings (one click, after the fork workflow lands); supersedes the 2026-10-22 per-label seam · BUILT 2026-10-25 lane w1025a-hermes: `.github/workflows/fork-gates.yml` job `validated-suite` (ubuntu-latest + windows-latest, the validated scope then `tests/tooling tests/scripts`, push to `main`), pinned by `tests/ci/test_fork_suite_on_standard_runners.py` · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · DEFERRED 2026-11-09: owner — owner sittings parked for now ("those owner sitting rows should be deffered for now"); the sitting it waits on: in GitHub, ArcadiaLabsLLC/hermes-agent → Actions → "CI" (`ci.yaml`) → Disable workflow, and cancel queued run 39494050964 if it still holds `ci-refs/heads/main`; then read the first `Fork gates` run on `main` for the two `Validated suite` jobs · waits: owner-ruling · RULED 2026-11-19: owner said "the launch v1 tasks should remain deffered imho" — kept deferred as launch-v1 work (CI enablement); read 2026-11-19 with `gh`: run 39494050964 has completed (failure), so it no longer holds `ci-refs/heads/main`, and no Actions run of any workflow has started on ArcadiaLabsLLC/hermes-agent since 2026-11-06 — what is left is the owner's Actions step (disable upstream `CI`, read the first `Fork gates` run) when CI is switched on for launch · RULED 2026-11-22: owner said "yes go as reccomended" — w1122b owner list item 11, option (a): the owner disables upstream's "CI" workflow himself (GitHub → ArcadiaLabsLLC/hermes-agent → Actions → "CI" → Disable workflow; run 39494050964 has already completed); not taken: (b) keep deferred with no step; stays DEFERRED, its `owner-ruling` wait being that owner step, after which a lane reads the first `Fork gates` run on `main`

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

- **`FORK-LANE-HOMES-REAL-PATH` — Test and lane homes still land their `bin` on the operator's real user `Path` after the 2026-10-03 PATH fence: 14 of 30 leaked entries were created 2026-10-05 (`stage2-serve-*`, `stage4-gateway-*`, `rb7-identity-flip-*`, `ro9-boot-sweep-*`, `rs7-restart-fence-*`, `p-l-longrun-*`, a lane's `scratchpad/live`); the first one shadowed `hermes` and the operator's `hermes harness observe` died on a deleted interpreter** · group: hermes-test-isolation.design-sweep-d3 · fork hygiene / test isolation · evidence: `[Environment]::GetEnvironmentVariable('Path','User')` read 2026-10-06 00:35, dated by each dir's CreationTime; writers are `hermes_cli/_launchers.py` (user-Path merge) and `windows_env.py`, fence `hermes_cli/_registry_write_fence.py` · lane: find the writer the fence misses (a subprocess outside `install_path_fence`, or a root the fence counts as owned), make the gate a positive test, then a one-time cleanup verb the operator runs · designed in `docs/agent-runtime-harness/planned/design-sweep-d3-2026-10-10.md` § D3.15; stages 1–2 built (`805f8293c9` `4045fa25c8` `811fc986e7`) · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · DEFERRED 2026-11-09: owner — owner sittings parked for now ("those owner sitting rows should be deffered for now"); the sitting it waits on: on the workstation: stage 0 (Process Monitor on a launcher real-serve sandbox run) and `scripts/prune_user_path.ps1 -Apply` after reading its list; stage 3's -SkipUserPath upstream PR waits with the idle PR branches · waits: owner-ruling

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

- **`FH-UPSTREAM-PRS-REBASE-V0231` — Our open upstream fixes apply to the current upstream release again** · group: upstream-footprint-ledger · NousResearch/hermes-agent PRs · recount 2026-12-03 (coordinator relay of a read-only `gh` check, w1127m; the merged PRs re-read at tag v0.23.6 by w1127m-hmfoot): 61 open; #125264 closed, applied upstream as #155424 (89ac20e412, in v0.23.2); #121642 mostly applied as #155411 (6ac1445adc — only `_heal_persisted_nous_inference_urls` stays ours); #124210's stdio-child `HERMES_HOME` part landed as #148129 (already in the base); 41 conflict against current upstream `main`; maintainer c2h5oh asked for a #121645 rebase on issue #121662 (2026-11-14), unanswered, held by the owner's no-force-push rule · older triage 2026-11-10 against v0.23.1: 62 open, 0 merged, 0 overtaken; 39 still apply (32 clean, 7 by 3-way); 22 conflict — simple rebases #121640 #124191 #124194 #125259 #125260 #125262 #125265 #128649 #128653 #128840 #129414 #131903 #131904 #132423, moderate #123978 #123979 #124190 #124210 #128648 #128654, non-trivial #125263 (drop the dead browser/service_manager hunks in #121640 #125262 #131903); #128841 unclear (upstream b9e983665c bounds grace re-probes for built lists; re-run the PR's repro) · folded 2026-11-15 (w1115e-rr2, owner 2026-11-15 "yes prioritize the ones that drop rows the most starting with launcher , do all of them that drop rows though for sure"): the 22 held-PR rows are closed into this one, each line in `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md` § Held upstream PRs — one record (2026-11-15): FH-AUTH-TRANSPORT-PRS feat/auth-on-verification + feat/plugin-cli-commands unopened; FH-DEFER-PR-128649-SHARED-TLS #128649 open, needs rework (certifi rotation); FH-DEFER-PR-REGISTRY-SNAPSHOT-RESTORE body drafted, not posted; FH-DEFER-PR-SELF-REPO-GUARD-VARS no branch, seam on main; FH-FOOTPRINT-WOVEN-CHECKPOINT-RPC two door asks, one lane each; FORK-18-CARRIED-PR-PAIRS #119069 #121642 #125259 #125261 #125263 #125264 #128648 #128652 differ in logic; FORK-24-UPSTREAM-PR-BRANCHES 24 idle branches, bodies in worktrees/pr-bodies/; FORK-FULL-RE-AUDIT-FOUND nine fixes, no branch; FH-SEAMS-PLAN-STAGE-3-AND-7 P1–P5 unopened; FH-DEFER-PR-J2A-HOSTED-ROOM-LIMITS / J2-B0-OMISSION-RESERVE / J2B-HOSTED-ROOM-PINS unopened, code on main; FH-RECORDED-PARALLELS-PAR-2-6 seven held branches; RT-DOOR-PR-LANDS-UPSTREAM the delete-the-hunks rule; RT-DOORS-SHEET-C-PART-B no branch; RT-FOUR-UPSTREAM-DOOR-PRS three door branches unbuilt on h-doors; RT-OFFER-SDK-FREE-HTTPX unopened; RT-QUALIFY-HELD-CHECKPOINT held, no submission authorized; RT-RECOVERY-DOOR-PRS four doors unopened; RT-HOSTED-ROOMS-CANNOT-MOVE widening PR unopened; RT-RETIRE-COMPUTE-HOST-COLD up/compute-host-hello-budget fd282272f8e unopened; FORK-PR-RUN-TESTS-PARALLEL runner series unopened, #125263 body to fix. Owner deferrals carried unchanged: 2026-10-16 "pr branches should remain idle", 2026-10-24 "defer prs but make sure the code needed is on our main", 2026-10-15 "no sign upstream wants them", 2026-10-10 "parked stays parked" · handoff 2026-12-03 (lane w1127m-uppush, on the owner's go: "yea do the force push and fix" for #121645, "recs are good" for the rest; pushes `--force-with-lease`, no comments): #121645 rebased onto upstream `7b9f91ecc9` as one commit (1ac464a066d → 2fd8380d886; the helper now `agent.file_safety.posix_match_forms()` beside upstream's moved device list), MERGEABLE, 235 passed on Linux; #121642 narrowed to the stored-URL re-check (c6085d22fea → bf14422ba19; title and body rewritten; #155411 took the login half), MERGEABLE, with a new lost-profile-scope guard (`UnscopedSecretError`: a load without the profile scope rewrites nothing) the fork's own copy lacks; #124210 rebased with the #148129 `HERMES_HOME` hunk dropped (0734aa902dc → b58e383e057), MERGEABLE, 1924 passed; #128841 closed as overtaken by upstream #146692 (the 5 s grace reuse). Still open: every other conflicting PR branch stays idle under "no force-push" · handoff 2026-12-03 (coordinator, owner "Post and fix"): the rebase reply posted on issue #121662 (issuecomment-7392508937); #124210's title no longer names `HERMES_HOME`; #121645's body names `agent.file_safety.posix_match_forms()` and says the post-rebase run was Linux only · reviewed 2026-12-21 w1224.1 (the one row for everything waiting on upstream) · folded here 2026-12-21 (row sweep w1224e): every row that only waits on upstream publishing a hook or a public name (`FH-FOOTPRINT-SKILLS-TOOL-BACK-TO-UPSTREAM-BYTES`, `FH-FOOTPRINT-WOVEN-START-UP-TOOL-AND-CONFIG-HUNKS-WAIT-FOR-UPSTREAM-HOOKS`, `FH-FOOTPRINT-THE-GATEWAY-METHOD-AND-SESSION-RECOVERY-EDITS-WAIT-FOR-A-PLUGIN-GATEWAY-SEAM`, `FH-FOOTPRINT-THE-CONFIG-READ-AND-REASONING-EFFORT-EDITS-WAIT-FOR-UPSTREAM-HOOKS`, `FH-FOOTPRINT-SIX-SMALL-UPSTREAM-EDITS-EACH-WAIT-FOR-THEIR-OWN-UPSTREAM-HOOK`, `FH-UP-CONFIG-SHARES-ITS-LOCK-AND-LAST-GOOD-READ`, `FH-UP-CONFIG-NAMES-THE-CREDENTIALS-IT-REFERENCES`, `FH-UP-SECRET-SOURCES-SHARE-THE-PROFILE-ALIAS-RULE`, `FH-UP-PLUGIN-STATE-SHARES-ITS-WRITE-LOCK`, `FH-UP-PROVIDER-SIGN-IN-FLOWS-ARE-PUBLIC`, `FH-UP-PROVIDER-STATUS-READS-ARE-PUBLIC`, `FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER`, `FH-UP-THE-SESSION-STORE-PUBLISHES-THE-READS-AND-WRITES-THE-FORK-USES`, `FH-UP-THE-MCP-CLIENT-PUBLISHES-ITS-SERVER-CACHE-AND-RE-REGISTRATION`, `FH-UP-THE-TERMINAL-FILE-AND-APPROVAL-TOOLS-PUBLISH-THEIR-GUARDS-PATHS-AND-TIMEOUTS`, `FH-UP-THE-SKILLS-TOOLS-PUBLISH-THEIR-LOOKUPS-AND-SYNC-HASH`, `FH-UP-THE-AGENT-LOOP-PUBLISHES-ITS-MODEL-COMPRESSION-AND-STREAM-READS`, `FH-UP-SUBAGENTS-PUBLISH-THEIR-REGISTRY-AND-DELEGATION-SETTINGS`, `FH-UP-THE-GATEWAY-PUBLISHES-ITS-PROCESS-AND-DELIVERY-STATE`, `FH-UP-THE-CLI-PUBLISHES-PROFILE-ROOTS-AND-DOCTOR-SECTIONS`, `FH-UP-MODEL-TRANSPORTS-PUBLISH-CACHE-KEYS-REASONING-CAPS-AND-GGUF-HEADERS`, `FH-UP-CREDENTIALS-PUBLISH-THE-ANTHROPIC-LADDER-AND-ACCOUNT-USAGE`, `FH-UP-LOCAL-TRANSCRIPTION-PUBLISHES-ITS-CONFIDENT-TEXT-JOIN`, `RT-PKG-THE-CONFIG-SWITCH-AND-PLUGIN-COMMAND-UPSTREAM-PRS-ARE-REDONE-FROM-THE-MOVED-FILES`, `FH-UP-PET-ART-PUBLISHES-FIT-TO-CELL`, `FH-UP-PET-ART-PUBLISHES-CLEAR-TRANSPARENT-RGB`, `FH-UP-PET-ART-PUBLISHES-ERASE-LONG-AXIS-LINES`, `FH-UP-PET-ART-PUBLISHES-FRAME-X-RANGES`, `FH-UP-PET-ART-PUBLISHES-SEVER-EXPECTED-GUTTERS`, `FH-UP-PET-ART-PUBLISHES-SPACING-SPEC`, `FH-UP-PET-ART-PUBLISHES-ASSUMED-STRIP-WIDTH`, `FH-UP-PET-ART-PUBLISHES-BACKGROUND`, `FH-UP-THE-TUI-GATEWAY-PUBLISHES-ITS-SESSION-STORE-INTERRUPT-AND-HISTORY-READS`, `FH-UP-THE-CHECKPOINT-STORE-PUBLISHES-ITS-GIT-RUNNER-PATHS-AND-LEDGER`, `FH-UP-GROUP-CHAT-PUBLISHES-ITS-ROOM-TRANSACTION-AUTHORITY-AND-PLANNER-PIECES`, `FH-UP-THE-GATEWAY-COMMAND-NAMES-THE-DEFAULT-PROFILE-IN-ITS-CHILD-ARGS`, `FH-UP-THE-UPDATER-PUBLISHES-ITS-CHECKOUT-BACKUP-PAUSE-AND-COMPLETION-OPERATIONS`, `FH-UP-THE-CLI-PUBLISHES-ITS-CHECKOUT-FINGERPRINT-AND-PROVIDER-SETUP-CHECK`, `FH-UP-LAUNCHERS-PUBLISH-THEIR-INTERPRETER-AND-BOOTSTRAP-SCRIPT`, `FH-UP-PLUGIN-ADMISSION-READS-BOTH-LISTS-FROM-ONE-CONFIG`, `FH-UP-THE-PLUGIN-LOADER-PUBLISHES-MODULE-EVICTION`, `FH-UP-PET-ART-PUBLISHES-THE-BLANK-FRAME-TEST`, `FH-UP-THE-TOOL-REGISTRY-PUBLISHES-ITS-REGISTRATION-GENERATION`, `FH-UP-THE-GATEWAY-PUBLISHES-BUNDLED-PLATFORM-NAMES`, `FH-UP-A-PLUGIN-CAN-SUPPLY-THE-CREDENTIAL-STORE`, `FH-UP-A-PLUGIN-SEES-EACH-FETCHED-MODEL-CATALOG`, `FH-UP-A-PLUGIN-EXTENDS-CORE-GATEWAY-METHODS`, `FH-UP-READ-ONLY-INVOCATIONS-NEVER-WRITE-THE-HOME`, `FH-UP-A-PLUGIN-OBSERVES-MCP-RESULTS-AND-LOGS`, `RT-PKG-THE-FORKS-CREDENTIAL-AND-SIGN-IN-DOORS-MOVE-TO-UPSTREAMS-NEAR-PUBLIC-CALLS`, `FH-UP-THE-GATEWAY-PUBLISHES-ATOMIC-READS-OF-ITS-REPLAY-RING-SUBAGENT-REGISTRY-AND-PID-CHECK`); what each asks for is in the archived row, the draft texts are in docs/agent-runtime-harness/upstream-prs/, and the private names still used are listed in tests/fixtures/import_layers_grandfathered.json; nothing is drafted or sent before the owner allows upstream PRs · DEFERRED 2026-11-12: owner — no force-push for now ("all as reccomended is good"; at the upstream PR limit since 2026-11-10); until the owner reopens it · waits: owner-ruling · was waiting since 2026-11-11 on the owner's word to force-push the 18 ready rebased PR branches (one commit each on v0.23.1; the lane's force-push was refused by the permission system, owner ruling 2026-11-11: no pushes, no new PRs, no comments) · Recommend: review and run `/home/nekwo/Eternia/worktrees/_w1110d/uprebase_v0231_push_commands.sh` on nekwo-ubuntu24 (--force-with-lease pinned to each PR's old head; local branches rebase-v0231/<pr> in the hermes repo); close #128841 as overtaken; after the push, a lane fixes #128649 and #124190 and splits #125263 (below) · handoff 2026-11-10 (w1110d-foot): dry-run rebase of all 22 conflict branches onto upstream/main 0325fc7c60 (1,093 commits past v0.23.1): every one conflicts — up/doc-accuracy (service_manager.py), up/skills-extra-dirs (prompt_builder, skill_utils, skills_tool), up/local-runtime-knobs (local_runtime bootstrap/presets), fix/readonly-config-reads (config.py, dashboard_auth/_shared, vision_tools, test_image_generation), fix/doctor-call-time-home (doctor_config, doctor_state), fix/win-path-identity (approval_detection, browser_tool_lifecycle), fix/updater-fork-history (desktop-update posix.sh, windows.ps1), up/tls-shared-platform-context (ssl_verify + test), feat/plugin-session-info-tool-names (system_prompt), fix/bytecode-sweep-lock (main_web_build), widen/processes (process_registry), widen/misc (profiles), feat/model-skill-search-tool (toolsets + two website refs), widen/per-call-usage-record (codex_runtime), widen/register-toolset (plugins, registry, toolsets), up/store-home-override (hermes_constants), up/persisted-row-hooks (6 agent/ files), feat/plugin-cli-commands (main, plugins, plugins_manifest), refactor/oauth-flow-catalog (web_server_oauth), fix/test-runner (run_tests_parallel), fix/tool-registry-probe-cache (registry), refactor/tui-gateway-methods-pdf (methods_prompt, server); nothing pushed. Likely fix: one rebase lane per PR (or 3-4 PRs per lane by shared file), each re-running the PR's own tests on upstream/main before a force-push; #129412/#129413/#129414 are no longer carried by the fork (psutil stand-in, launch_relaunch, pdf.attach upstream bytes) — owner call whether to keep offering them upstream · handoff 2026-11-11 (w1110d-uprebase): rebased LOCAL ONLY onto v0.23.1 3b42157858 as one squashed commit per PR (the net PR diff; the branches' upstream-main merges dropped; each commit body lists the original commits and every resolution), each PR's touched tests plus neighbours run on ~/.venvs/hermes-release-v0231, ruff clean on touched files; nothing pushed. READY (18): #121640 (dead service_manager hunk dropped) #124191 #124194 #125259 #125260 #125262 (dead browser_tool_lifecycle hunk dropped; 2 reds not its own: test_tts_mistral key_missing is red on bare v0.23.1 in the same file set, order pollution; test_repeated_launcher_words_scan_in_linear_time 2.05 s vs its 2 s budget under box load, 1.2-1.7 s alone like v0.23.1) #125265 (test_desktop_update_shim_profile_cleanup red on bare v0.23.1 here; handoff_protocol timing test passes alone) #128653 #128840 (v0.23.1's _prune_dropped_directories now runs inside the locked sweep) #129414 (fork no longer carries it: owner call to keep offering) #131903 (dead browser_tool_lifecycle hunks + test dropped; v0.23.1's new callers in process_registry_ownership and browser_launcher renamed) #131904 (re-derived as renames on v0.23.1, incl. new callers session_group_controls and windows_ssh_runtime) #132423 (skill_search first sentence shortened to fit v0.23.1's 80-char catalog check) #123978 #123979 (mixin moved to plugins_context.py) #124210 (its stdio-MCP HERMES_HOME part is upstream now, dropped) #128648 (parent= moved to plugins_context.py) #128654 (copilot-acp row dropped like upstream). NEEDS WORK (2): #128649 — under truststore it hands every caller one platform context, which skips v0.23.1's certifi-rotation repair: 4 v0.23.1 tests red, incl. the end-to-end test_rotated_process_keeps_trusting_the_bundle_it_was_configured_with (a private CA in the certifi bundle is no longer trusted); fix: build the shared context from the live certifi bundle (or keep True when a bundle is configured) and adapt the rotation tests; #124190 — tests green (one order-dependent red, test_a_split_unit_labels_its_failed_task_with_that_tasks_goal, passes alone), but v0.23.1's worker-delegation writer (gateway/session_worker_delegation.py) inserts async_delegations rows through the session DB in the profile's state.db, so with a background_work override those rows sit outside the ledger the sweep and replay read. ASSESSED (2): #125263 — applies with one conflict (-j default; trial branch rebase-v0231/125263), but red on v0.23.1's test_fork_server_reports_failures_and_kills_stragglers (asserts the old 'Ns exceeded; process tree SIGKILL'd' wording the PR rewrites), and its min(cpu_count, 8) worker cap runs against v0.23.1's fork-server runner (4ca478075f, 904418490c): recommend splitting it — keep the bounded isolation retry and the cygpath runner path with upstream's timeout wording, drop the cap or re-justify it with a measurement on the fork-server runner; #128841 — its repro (tests/tools/test_registry_grace_reprobe.py) is still red on v0.23.1 for direct _check_fn_cached lookups (3 probes where it wants 2), but upstream b9e983665c bounds the hot path it was for (tools[] builds and tool_call via check_fn_verdict_window, a grace-served list reused 5 s, same constant); what is left are per-pass memoized status reads (hermes tools, dashboard): recommend closing #128841 as overtaken · 2026-12-11: #128843 and #128648 closed by main on the owner's word ("just move them, delete the pr and mark it has to be redone later not now"); they leave this rebase list and their redo waits on `RT-PKG-THE-CONFIG-SWITCH-AND-PLUGIN-COMMAND-UPSTREAM-PRS-ARE-REDONE-FROM-THE-MOVED-FILES`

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
- **`FH-FU-A-PAIRED-DEVICE-CAN-OPEN-MEDIA-FROM-ITS-OWN-REMOTE-THREAD` — A paired device can open media from its own remote thread** · group: hermes-test-isolation · from: `TASK-HERMES-TEST-ISOLATION` · reproduced 2026-12-14 by w1214a-five on Windows with `--confirm-red` against `0b91c6f8f2` and separately at `1c0125c6b01`. `test_a_device_on_A_opens_a_picture_that_exists_only_on_B` in `tests/agent_runtime/test_gateway_peer_cross_install_media_e2e.py` gets no result for `get_0`. The fixture seeds a live log and completion. Verify the refusal and the authenticated source thread before changing expectations. · done when: the entitled device fetches the exact bytes over the paired edge, another principal cannot fetch them and revocation still refuses · reviewed 2026-12-21 w1224.1 (worse than written: a picture only a paired computer holds can no longer be opened since 3dca7c4bf6f) · READY 2026-12-14

## Filed on arrival — 2026-11-21 (lane w1118a-switch: a prepush overrun)

## Filed on arrival — 2026-11-22 (wave-start sweep w1122b-sweep: the archive design sweep)

## Filed on arrival — 2026-11-22 (lane w1122g-promptobs: a duplicate-body red on main seen at prepush)


## Filed on arrival — 2026-11-23 (lane w1123c-scope: fork gate reds on main seen at landing)


## Filed on arrival — 2026-11-23 (lane w1123b-serveboot: the serve's git stamp on a clone of 8,624 packs)

- **`FH-A-HERMES-CLONE-WITH-THOUSANDS-OF-PACKS-MAKES-EVERY-GIT-READ-TAKE-TWO-SECONDS` — Git answers in a fraction of a second again on the Windows box, so the agent runtime's boot and every lane stop waiting about 2 s on each git command that reads the repo** · group: prepush · from: runtime-queue `RT-FU-A-COLD-HARNESS-SERVE-REGISTERS-SECONDS-SOONER` (lane w1123b-serveboot) · seen 2026-11-23 on DESKTOP-QJ7DDV2, the shared `.git` of the primary hermes clone: `git count-objects -v` packs 8,624, in-pack 6,779,243, size-pack 6.2 GB, garbage 59 (orphan `pack-*.idx` / `.promisor` / `.rev` with no `.pack`, one `tmp_pack_*`); per command from a worktree: `rev-parse HEAD` 40 ms and `ls-files -s` 0.2 s (no object reads) but `cat-file -t HEAD` 2.1 s, `status --porcelain -uno` 2.0-2.2 s, `ls-tree -r HEAD` 2.1-2.5 s, `rev-parse HEAD^{tree}` 3.1 s — the cost is opening the packs, not the work; the serve's build stamp hit its 2 s status bound and published `dirty: null` on every boot (the RT row cut the boot's two HEAD reads to one, so ~2 s is still on the boot here) · guessed: partial-clone (promisor) fetches each leave a pack and no maintenance consolidates them · proposed: on a quiet box, `git -C <clone> repack -a -d` then `git -C <clone> maintenance register`, measuring `count-objects -v` and `time git cat-file -t HEAD` before and after; not run by the lane (coordinator 2026-11-23: seven lanes share that `.git` and it is a partial clone) · done when: `count-objects -v` reports under 50 packs and `git cat-file -t HEAD` answers under 0.2 s on this box · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · BLOCKED 2026-11-23: owner decision — repack the shared hermes clone on a quiet box? · Recommend: yes, one `repack -a -d` plus `maintenance register`, with the lanes stopped · waits: owner-ruling

## Filed on arrival — 2026-12-04 (lane w1127m-charmig: a gate red on main seen at a lane's touched-test run)


## Filed on arrival — 2026-12-18 (lane w1218zv-acctwrites: what lane w1218ws-acctreads saw at its landing)
