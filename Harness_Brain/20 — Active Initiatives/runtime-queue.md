---
type: queue
program: mission-control
status: open
tags: [queue, program/mission-control, runtime]
---

# Runtime — the hermes half of the Mission Control queue




## Filed on arrival — 2026-12-23 (Eternia lane w1244-elred: a running helper could not be stopped; taken at once by order of the coordinator)


## Filed on arrival — 2026-12-18 (Eternia lane w1218zn-detailreask: an agent written from the command line is never pushed; waits for a review batch)

- **`RT-PKG-AN-AGENT-RETIRED-FROM-THE-COMMAND-LINE-IS-PUSHED-TO-AN-OPEN-ETERNIA` — An agent you retire, rename or move from the command line while Eternia is open leaves Eternia's lists and its details at once, as one changed through Eternia does** · group: hermes-runtime-packages · from: Eternia lane w1218zn-detailreask's live read (Eternia `CORE-FU-AN-AGENTS-DETAIL-IS-ASKED-AGAIN-WHEN-HERMES-SAYS-THE-AGENT-MOVED`) · kind: hermes · seen live 2026-12-18 (Eternia QA copy, Windows): a `harness persona instance retire` run as its own process left the open Eternia showing the retired agent (Eternia lane w1218zm-detailgaps), while the same retire run inside the serve (its argv lane) moved Eternia within one push · read in code: `runtime.lists.changed {kind: agents}` is sent only from `persona_instance_changes.add_listing_listener`, an in-process listener, so a `harness persona instance retire` run as its own process writes the store and pushes nothing to a subscribed Eternia; the chats kind already tails the event log for writes by another process (`list_changes.follow_chat_moves`) · do: follow agent list moves written by another process the way chats are followed (the write announces it on the event log, the serve tails it while anyone subscribes), one notice per move, never a second sender for the serve's own writes · done when: a retire, rename and re-place run from the command line while Eternia subscribes each push one `agents` notice naming the agent and its workspaces, and a write through the serve still pushes exactly one, each proved with a killing mutation · related: `RT-PKG-THE-CHATS-LIST-PUSH-ALSO-FIRES-WHEN-A-CHAT-IS-DELETED-RENAMED-OR-ARCHIVED` · filed 2026-12-18 by w1218zn-detailreask (unreviewed) · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (seen live; one design fix for every change the list push misses) · folded here 2026-12-21 (row sweep w1224e): profile added, renamed or edited (`RT-PKG-ETERNIA-HEARS-WHEN-AN-AGENT-PROFILE-IS-ADDED-RENAMED-OR-CHANGED-WITHOUT-THE-FRAME`); folder slot or last activity changed (`RT-PKG-ETERNIA-HEARS-WHEN-A-WORKSPACES-FOLDER-SLOT-OR-LAST-ACTIVITY-MOVES-WITHOUT-THE-FRAME`) · DEFERRED 2026-12-18: lane-filed from Eternia's detail re-ask lane, waits for a review batch

## Filed on arrival — 2026-12-18 (Eternia lane w1218zn-discaudit: the discussions runs door at revision 19; waits for a review batch)
- **`RT-PKG-ONE-WATCH-HEARS-A-DISCUSSION-CHANGE-IN-ANY-OF-YOUR-WORKSPACES` — An open Eternia hears a discussion start or change in any of your workspaces at once, from one watch instead of one per workspace** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`, `EterniaLauncher/docs/architecture/skeletons/discussions-extraction.md` H8 (lane w1218zn-discaudit re-audit at revision 19) · kind: hermes · read in code, not reproduced: `runtime.discussion.run.list` reads one account without a workspace since revision 19 (`RT-PKG-ACCOUNT-DISCUSSIONS-LIST`, done at `7cf1a391583`), but `runtime.discussion.subscribe` still requires `workspace_id` (`agent_runtime/discussions/contract.py::METHODS`, `"subscribe"`), so a client listing the account's discussions hears only the workspaces it subscribed one by one; Eternia's account list therefore refreshes an unwatched workspace's rows only on open, reconnect or the next page · do: one account-scoped subscription (a `subscribe` with no `workspace_id`, or a named account watch) whose baseline carries the account's run marks with their `workspace_id` and whose `runtime.discussion.changed` notices are delivered for every workspace the dispatcher principal may read, with the same per-delivery account and workspace checks the workspace subscription makes; definition notices stay per workspace unless the producer review says otherwise · done when: one subscription hears a run start, phase move and removal in each of two authorized workspaces, never one in a workspace the principal cannot read or another account's, and survives a reconnect through its baseline, each proved with a killing mutation · related: `RT-PKG-ACCOUNT-DISCUSSIONS-LIST`; Eternia `CORE-DISCUSSIONS-YOUR-DISCUSSIONS-AND-THEIR-TABLES-ARE-LISTED-BEHIND-ONE-ACCOUNT-DOOR` (its account list goes live with this; it does not wait on it) · filed 2026-12-18 by w1218zn-discaudit (unreviewed) · reviewed 2026-12-21 w1224.1 (subscribe still needs one workspace) · reviewed 2026-12-23 w1258.1 (kept: read in code, subscribe still requires one workspace; Eternia hears it only once its own half asks for the account watch) · READY 2026-12-23 · **TAKEN 2026-12-23 w1258-hmrealm on nekwo-ubuntu24 as nekwo in w1258-hmrealm**
- **`RT-PKG-A-PAIRED-ACCOUNT-HEARS-A-REALM-IT-COULD-READ-GO-AWAY-WHEN-IT-IS-ARCHIVED` — When a realm an account could read is archived, that account's open Eternia hears the realm and its workspaces leave its lists at once** · group: hermes-runtime-packages · from: `RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE` (lane w1218ws-acctreads) · read in code, not reproduced: the workspace access rule answers an archived realm, and every workspace in it, as denied to any account (`agent_runtime/workspaces/access.py::AccessCheck.realm` and `_holds`), and since that row `runtime.lists.changed` reaches an account only for a realm or workspace it may read now (`serve_rpc/account_fence.py::list_notice_readable`), so the archive notice itself is withheld from the members who could read the realm a moment before and their list keeps the realm until a reread · do: decide the notice by the reader's access before the change or after it, whichever admits, in `list_notice_readable`, so the change that hides a realm reaches whoever it hides it from; no second rule · done when: a test shows a member's open `lists.subscribe` hears a realm archive and the removal of its workspaces, and a stranger hears neither · reviewed 2026-12-21 w1224.1 (the archive notice is held back from the account that was showing the realm (account_fence.py:361); read, not run) · reviewed 2026-12-23 w1258.1 (kept: read in code; Eternia re-reads the realm list and the workspace list on one realms notice, so the realm notice alone is enough and no workspace notice is added) · READY 2026-12-23 · **TAKEN 2026-12-23 w1258-hmrealm on nekwo-ubuntu24 as nekwo in w1258-hmrealm**

## Filed on arrival — 2026-12-14 (Eternia device pairing, live gateway listener, waits for a review batch)
- **`RT-FU-A-REALM-OR-COURSE-WHOSE-REPOSITORY-WAS-RENAMED-ON-ITS-HOST-STILL-SYNCS` — A realm or course whose repository was renamed on its git host still syncs, or says the repository was renamed** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1217f-gitsecret) · kind: defect · read in code and reproduced with loopback servers 2026-12-17, not seen on a real GitHub repository: git sends a sign-in header to wherever a followed redirect leads, so `agent_runtime/vocabulary/git_cmd.py` turns redirects off for a signed-in call; a host that answers a renamed repository's old address with a redirect then reads `sync_remote_unreachable` ("The requested URL returned error: 301"), where git used to follow it; the backend builds `git_url` from its stored repository name (`eternia-backend/realms/github.py` `clone_url_for`) and a keyword search found no rename handling there · do: prefer the backend keeping the repository's current name by its id; else a typed refusal that names a redirect · architecture: the backend owns the binding; Hermes only reports · security: never follow with the sign-in to another host · mandate: none of its own · done when: a renamed repository syncs or is refused in those words · size: S · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (a renamed repository still reads as unreachable (git_cmd.py)) · reviewed 2026-12-23 w1258.1 (kept, waits for the owner: Recommend the small half in Hermes, a refusal that says the repository moved, never following with the sign-in) · DEFERRED 2026-12-17: found mid-task; waits for a review batch

## Filed on arrival — 2026-12-13 (Eternia lane w1127m-mcchats8: the frame's last change signals; waits for a review batch)

## Filed on arrival — 2026-12-12 (Eternia lane w1127m-speech3: why speech is lost after a serve restart on a QA copy; waits for a review batch)

## Filed on arrival — 2026-12-12 (Eternia lane w1127m-qatools5: the provider-mark live check; waits for a review batch)

## Filed on arrival — 2026-12-12 (lane w1127m-hmdoors-work-2: a red on main the touched-test run met; waits for a review batch)


## Filed on arrival — 2026-12-11 (lane w1127m-skillptr1: the owner's skill-pointer ruling, the Hermes half; waits for a review batch)


## Filed on arrival — 2026-12-10 (lane w1127m-hmmap1: the hermes halves of Eternia's Mission Control fact reads, and what the fork feature map's sort found; waits for a review batch)


## Filed on arrival — 2026-12-09 (w1209p, fork-owned turn preparation)


## Filed on arrival — 2026-12-08 (Eternia Add workspace, fork-owned)


## Filed on arrival — 2026-12-08 (Eternia workspace scope audit, fork-owned)

- **`RT-FU-SELECTING-A-WORKSPACE-IN-ANOTHER-REALM-CHANGES-BOTH-SCOPE-POINTERS-TOGETHER` — A workspace selection changes its workspace and realm together, and an older selection cannot split them** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS`, Eternia's workspace picker · evidence: reproduced through the registered methods at `e9370574ab` on Windows with two live realms A and B and a workspace in each. Call `runtime.workspace.use(A, issued_at=1)`, `runtime.realm.use(A, issued_at=3)`, then `runtime.workspace.use(B, issued_at=2)` with ordered ISO timestamps. The last call answers `applied: true`, leaves workspace B selected and the active realm A. An ordinary fresh A→B selection publishes (workspace B, realm A) before (workspace B, realm B). A missing destination realm also leaves the first write applied · done when: one `runtime.workspace.use` settles both pointers under the existing intent order; a declined or failed selection leaves the prior coherent pair, and readers and scope events see only settled pairs. Pin the three calls, refused follow and emitted scope pairs through the registered method. Preserve same-realm, realmless and duplicate selections · handoff 2026-12-08: start at `agent_runtime/scope_activation.py::activate_workspace` and the shared store activation path. The realm follow discards its CAS result. The supposedly unreachable case in `tests/agent_runtime/test_scope_straddle_invariant.py::test_the_follow_arm_never_overrides_a_strictly_newer_realm_intent` is reachable through three requests. Pair with Eternia `CORE-FU-SWITCHING-REALM-OR-WORKSPACE-REACHES-HERMES-BY-ONE-TYPED-CALL` in `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/core-packages/cap-workspaces.md` · filed 2026-12-08 by w1208scopeproof (unreviewed) · reviewed 2026-12-21 w1224.1 (ran the three steps on 3fc1d0c578c in a scratch home through activate_workspace and activate_realm, not the RPC methods: workspace B stays selected with realm A) · reviewed 2026-12-23 w1258.1 (kept: read in code, the workspace is written before the realm and the realm's refusal is dropped) · READY 2026-12-23 · **TAKEN 2026-12-23 w1258-hmrealm on nekwo-ubuntu24 as nekwo in w1258-hmrealm**

## Filed on arrival — 2026-12-08 (lane w1127m-hmreads2: what publishing the picture limits showed; waits for a review batch)


## Filed on arrival — 2026-12-08 (review w1127m.16, lane w1127m-review16: the hermes half of the launcher Batches row)


## Filed on arrival — 2026-12-08 (review w1127m.15, lane w1127m-review15: the hermes half of the launcher agent status row)


## Filed on arrival — 2026-12-07 (Eternia lane w1127m-queuesplit: Eternia's queues are split one file per task; waits for a review batch)


## Filed on arrival — 2026-12-07 (Eternia lane w1127m-consolec4: the hermes half of the Agent Console's first design fix; waits for a review batch)



## Filed on arrival — 2026-12-06 (Eternia lane w1127m-designaudit2: the hermes halves of the owner's dead-or-bad-design sweep; waits for a review batch)


## Filed on arrival — 2026-12-04 (lane w1127m-hmrun: what dropping This chat left on the work wire; waits for a review batch)


## Filed on arrival — 2026-12-04 (review w1127m.56, lane w1127m-review13: the hermes halves of two Eternia Running now and Work rows from lane w1127m-rwlive's live read)


## Filed on arrival — 2026-12-04 (lane w1127m-hmstart: what deleting the start-time migrations left behind; waits for a review batch)


## Filed on arrival — 2026-12-04 (Eternia lane w1127m-teampanel4: the Team panel's placements read; waits for a review batch)


## Filed on arrival — 2026-12-04 (Eternia lane w1127m-breakdown2: a custom-provider model's window never reaches the context budget; waits for a review batch)


## Filed on arrival — 2026-12-04 (owner, in chat with the Eternia coordinator: where an agent request runs and how it finds its target; waits for a review batch)


## Filed on arrival — 2026-12-04 (lane w1127m-hmaddr4: what the no-wait ruling left unreachable; waits for a review batch)


## Filed on arrival — 2026-12-04 (Eternia lane w1127m-teampanel2: the hermes half of the Team panel's S3; waits for a review batch)


## Filed on arrival — 2026-12-15 (lane w1127m-rows1: the Hermes calls Eternia's ideal skeletons need, from the data-demand sum; waits for a review batch)

Every row under this heading is built by [the fork extraction runbook, "Adding a feature"](../../docs/agent-runtime-harness/reference/fork-extraction-runbook.md#adding-a-feature) (owner 2026-12-15: "make sure we employ the feature adding runbook, it has standards on how it should be in a new or existing module behind a door", then "all our code should be like that"): find the owning feature on the fork map, put the call or field in that feature's module behind its facade, and keep the RPC method thin.

- **`RT-PKG-THE-WORKSPACE-LIST-ROW-NAMES-ITS-AGENTS` — Eternia's Manage workspaces cards show who works in every workspace of every realm from the one list read, not a read per workspace or per realm** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · read in code 2026-12-15 (filed by Eternia lane w1127m-wsextract1, slice 2b, row `CORE-WORKSPACES-WORKSPACES-DOOR-SLICE`): `agent_runtime/workspaces/manage/workspace_lists.py` `WORKSPACE_LIST_FIELDS` keeps only the `agents` count of `workspace_rows.workspace_summary`, which already computes `live_scoped_agent_ids` from the one `offered_persona_instances()` read per call; the lean row drops the ids, so Eternia gets names only from `runtime.persona.instance.list` with `realm_id` (one read per realm; unscoped answers only the 5 most recently updated), and fills them for the shown realm alone · do: add `live_scoped_agent_ids` and each placed agent's `display_name` (e.g. `agent_names`, in the frame's order) to `WORKSPACE_LIST_FIELDS`, from the instances the call already reads, with a test that a list row names the agents placed in it and no other workspace's · architecture: fork-owned workspace list read, no upstream edit, no new read per row · mandate: `RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL` (owner 2026-12-03, "make sure we are doing rpc too not reading from the big frame"), no widening · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (the list still sends only a count) · DEFERRED 2026-12-15: filed from the workspaces extraction (owner 2026-12-15, "should we do all the skeletons first to get an idea of what data they all need?" then "yes"), not worked; waits for a review batch

## Filed on arrival — 2026-12-04 (lane w1127m-hmgate: the v0.23.6 release merge gate; waits for a review batch)


## Filed on arrival — 2026-12-03 (lane w1127m-hmrelease: the v0.23.6 release merge; waits for a review batch)


## Tasks — 2026-12-20 (coordinator: only consumer and security tests, owner 2026-12-20)

- **`TASK-HERMES-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` — Hermes keeps only consumer and security tests, and old tests that are neither are deleted** · task: test-trim · 1 open subtask on 2026-12-20 (`RT-TT-A-FEATURE-IS-TRIMMED-BY-THE-NEXT-LANE-THAT-TOUCHES-IT`, deferred: the next lane that touches a feature trims its tests; the five per-group rows and the moved-feature row folded into it and into the four move landings' tests: segment, plan sweep 2026-12-20 section 1.7) · from: owner 2026-12-20 in the coordinator session ("do we have a hermes repo rule on consumer and security only tests and tests only get written at the end, old tests that dont meet this criteria get deleted?" then "Add rule and file task") · rule: the repo CLAUDE.md, "Tests" (which tests exist), added with this task · trimmed inside the lane that touches each feature (the RULED below) · filed 2026-12-20 by coordinator · RULED 2026-12-20 (owner, in the coordinator session) ("we should just do this as we extract no need to spend time on tests now, lines of code should drop it shouldn't just churn"): no separate test effort now; each feature's tests are cut to consumer and security tests in the landing that moves or splits it, and that landing's test lines fall (delete, never rewrite) · waits: `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` · DEFERRED 2026-12-20: rides each move or split landing
- **`RT-TT-A-FEATURE-IS-TRIMMED-BY-THE-NEXT-LANE-THAT-TOUCHES-IT` — Every feature, moved or not, has its tests cut to consumer and security tests by the next lane that changes its code** · group: test-trim · from: `TASK-HERMES-KEEPS-ONLY-CONSUMER-AND-SECURITY-TESTS` (plan sweep 2026-12-20 sections 1.3, 1.7 and 5 question 2; coordinator's call) · replaces the five per-group rows (realm and workspace, base, install and CLI, skills to peer calls, serve process and RPC methods), which could not run: most of their features never move or split, so "in the landing that moves or splits it" never came · do: the next delete, cut, fold or split lane that touches a feature trims that feature's tests to consumer-door and security tests in the same commit (delete, never rewrite; never repoint a test that goes); every move landing does the same for what it moves; the "pinned equal by a test" copies (plan sweep 3.4) fold before their pin tests go; the serve-process and RPC-methods trim runs first inside `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER` · no separate pass: this row stays open as the rule and closes when the four move landings are done and each feature has been touched once · done when: each feature's tests are consumer-door or security tests only and test lines fell at each touch · size: L · filed 2026-12-20 by lane w1220zp-hmqueuefix · waits: `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES` · reviewed 2026-12-21 w1224.1 (the owner tests ruling, still being carried out) · DEFERRED 2026-12-20: rides every lane that touches a feature; checked once after the chats landing

## Tasks — 2026-12-20 (coordinator: redundant and duplicate state machines, owner 2026-12-20)

- **`TASK-HERMES-NO-STATE-MACHINE-KEEPS-WHAT-A-TURN-ALREADY-RECORDS` — No Hermes state machine keeps what an agent turn, upstream or the store already records** · task: state-machine-cuts · 9 subtasks on 2026-12-20, 11 more on 2026-12-20 from the daemon sweep (9 ready, 1 needs plan, 3 deferred: `RT-SM-THE-SERVE-PUSHES-NO-5-S-BUSY-OR-TURN-PROGRESS-BEAT`, `RT-SM-BRAIN-UPSTREAM-COUNTS-ARE-FETCHED-WHEN-THE-WORK-VIEW-OPENS` (DONE b30ba3e34b), `RT-SM-THE-FORK-DRAIN-STOPS-READING-THE-COMPLETION-QUEUE-UPSTREAMS-POLLER-ALREADY-DRAINS` (closed DONE 3dca7c4bf6f), `RT-SM-THE-WORK-TICKS-RIDERS-GET-A-HOME-OR-GO-WITH-THE-TICK`, `RT-SM-A-DISPATCHED-TURN-HAS-NO-SUPERVISION-LOOP-RETRY-LOOP-OR-LEND-SWEEP-OF-ITS-OWN` (closed DONE 3dca7c4bf6f), `RT-SM-NATIVEPEER-WHICH-NOTHING-CONSTRUCTS-IS-DELETED`, `RT-SM-A-LENS-MONITORS-SCHEDULE-RIDES-THE-SERVE-SCHEDULER` (DONE b30ba3e34b), `RT-SM-AN-ORPHANED-TURN-IS-READ-AS-INTERRUPTED-NOT-REPAIRED-BY-A-BOOT-SWEEP`, `RT-SM-A-DEAD-TURNS-STEERS-STAY-QUEUED-UNTIL-THE-TURN-IS-REVIVED`, the re-key ticker (folded 2026-12-20 into the realms split), `RT-SM-KEEP-WARM-REGISTERS-WITH-THE-IDLE-TURN-KEEPER`, `RT-SM-A-QUEUED-TURN-THAT-RAISES-SETTLES-ON-THE-FIRST-RAISE`, `RT-SM-THE-LOOP-DEFECTS-THE-DAEMON-SWEEP-SAW-ARE-SETTLED`) (5 ready: `RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS`, `RT-SM-THE-DEAD-SEAT-STATE-GOES-AND-THE-AGENT-IS-WORKING-GUARD-READS-LIVE-TURNS`, `RT-SM-CLARIFY-SLOT-SETUP-AND-BACKGROUND-ROWS-KEEP-NO-SECOND-COPY` (DONE b30ba3e34b), `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` (closed DONE 3dca7c4bf6f), `RT-SM-A-TURN-KEEPS-ONE-RECORD-OF-ITS-STATE`; the native-execution read closed 2026-12-20 as cut by `RT-END-SESSION-RECOVERY-IS-DELETED-WHOLE`; 1 deferred: `RT-SM-A-LENS-RECEIPT-LEFT-FORGING-IS-SETTLED`; the live-log and settle-push rows folded 2026-12-20 into `RT-END-THE-CHAT-LIVE-LOG-IS-DELETED-WHOLE` (closed DONE 0ca95bdacc1) and `RT-SM-THE-SETTLE-PUSH-IS-DELETED-AND-ETERNIA-READS-A-TURNS-END-BY-CURSOR`) · from: owner 2026-12-20 in the coordinator session ("we need to check for duplicate and redundant state machines"; the work engine's run records over a normal agent turn were "hardcoding") · evidence: the coordinator's read-only sweep STATE_MACHINES (lane w1220zd-hmstatesweep, hermes 3fc7bdb4ba; 101 machines: 9 redundant, 8 duplicate, 82 needed, 2 undecided),; ids below are the sweep's · about 3,800 production lines go if all cuts land, about 1,860 more from the daemon sweep's new rows, plus tests; the two undecided machines hold about 1,700 more · order against the end-state landings (`TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR`): the work run records before the outer landing; dispatch, the turn's older records and the agents-side seat state before the chat core landing; the turn's small copies and the native execution record read before the turn pipeline landing; the live log and worker conversations before the chats landing · Eternia: the seat `state` in runtime.persona.instance.changed and the run / incident counts in runtime.health are constants today; fields stay, their removal becomes an Eternia row when these cuts land · filed 2026-12-20 by coordinator · READY 2026-12-20 · RULED 2026-12-20 (owner, in the coordinator session): no state machine in general; board work is daemonless and stateless for the most part, and the agent marks its own rows complete (through its row tool in the turn), so the engine writes no outcome back and keeps no run state; a claim or a schedule fire only starts a normal agent turn (applies to every subtask: prefer deleting a machine over moving its state elsewhere) · RULED 2026-12-20 (owner, in the coordinator session, on the plan sweep plan-sweep-2026-12-20): a request to another agent is an ordinary queued message in the target's chat plus one reply turn back, no request record ("yes important to find things like this"; lane w1220zo-hmdispatch, `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` (closed DONE 3dca7c4bf6f)); "yes" to deleting the settle push and the fork's goal loop · 2026-12-20 (lane w1220zp-hmqueuefix): `RT-SM-THE-SETTLE-PUSH-IS-DELETED-AND-ETERNIA-READS-A-TURNS-END-BY-CURSOR` and `RT-SM-THE-FORKS-GOAL-LOOP-GOES-UPSTREAM-RUNS-THE-GOAL` filed; the settle-push decision row and the live-log row folded into whole-delete rows · 2026-12-20 (lane w1220zp-hmqueuefix, plan sweep section 4): `RT-SM-A-REVOKED-DEVICE-IS-PRUNED-WHEN-IT-IS-REVOKED-NOT-AT-BOOT` (certain; closed DONE f9a67f56136) and `RT-SM-THE-DOUBTFUL-BOOT-AND-BACKGROUND-PASSES-ARE-READ-FOR-DELETE` (closed DONE 9e66d90db2d) (doubtful and unsure, one read) filed; the two certain chat-open passes ride `RT-END-CHATS-FOLD-THEIR-DUPLICATES-AND-OPEN-PASSES-BEFORE-THE-CHATS-LANDING`, the undelivered-backlog alarm goes with the dispatch delete
- **`RT-SM-A-LENS-RECEIPT-LEFT-FORGING-IS-SETTLED` — A Lens receipt left forging after a crash is settled** · group: state-machine-cuts · from: owner 2026-12-20 in the coordinator session ("we need to check for duplicate and redundant state machines"; the work engine's run records over a normal agent turn were "hardcoding") · evidence: the coordinator's read-only sweep STATE_MACHINES (lane w1220zd-hmstatesweep, hermes 3fc7bdb4ba; 101 machines: 9 redundant, 8 duplicate, 82 needed, 2 undecided), in `docs/agent-runtime-harness/planned/state-machine-sweep-2026-12-20.md`; ids below are the sweep's · seen by the sweep (helper inventory, not read): a serve that dies between the receipt write and the turn leaves the receipt forging (lens/store_receipts.py, trigger.py); re-entry answers the same chat but nothing settles the receipt; read it first, and if real settle it from the chat's state, not a new sweep · architecture: read state where it already lives (the chat's send queue, turn journal, session store, live-turn registry, the board row) instead of a second copy; each cut is its own commit before the landing that moves its file, or after it for files already moved (runbook "Move-only commits"); legacy state files are not converted; no upstream edit; no RPC name or field change · done when: a forging receipt whose turn ended reads settled after a restart, with a test · size: S · filed 2026-12-20 by coordinator · reviewed 2026-12-21 w1224.1 (the receipt still stays forging after a crash (lens/trigger.py:540); after the new sender lands) · reviewed 2026-12-23 w1258.1 (kept: read in code, the new sender keeps the same gap, a restart never settles the receipt; the turn's submission id is stable, so asking the session owner again gives its outcome) · READY 2026-12-23 · **TAKEN 2026-12-23 w1258-hmrealm on nekwo-ubuntu24 as nekwo in w1258-hmrealm**
- **`RT-SM-A-CLAIM-FOR-AN-AGENT-ON-ANOTHER-MACHINE-STARTS-ITS-TURN-THROUGH-REMOTE-DISPATCH` — A claim for an agent that lives on another machine starts its turn there, through the existing remote dispatch** · group: state-machine-cuts · from: lane w1220zh-hmdaemoncuts (owner ruling 2026-12-20, DAEMONS question 5) · read in code: since d525c4e647 a claim or schedule fire checks the agent is on this machine (`work_store/engine.py::start_refusal`, through `PersonaTurnExecutor.can_start`) and refuses `persona_unavailable` before the claim is written; sending the claim to the agent's home install needs new code in remote dispatch, which the ruling says becomes a deferred row · do: the claiming machine sends the claim to the agent's home install through the existing remote dispatch, where it starts the turn like a local claim (`start_row_turn`); nothing polls boards · done when: a claim made on machine A for an agent on machine B starts exactly one turn on B, and a refused start there leaves the row untouched, each with a killing mutation · size: M · filed 2026-12-20 by w1220zh-hmdaemoncuts · waits: `TASK-HERMES-NO-STATE-MACHINE-KEEPS-WHAT-A-TURN-ALREADY-RECORDS` · reviewed 2026-12-21 w1224.1 (owner asked for the row; not built) · DEFERRED 2026-12-20: needs new remote-dispatch code (owner ruling: defer)

## Tasks — 2026-12-20 (coordinator: the Hermes end state, owner 2026-12-20)


- **`TASK-HERMES-EACH-SERVE-OWNS-ITS-LIVE-STATE` — Each Hermes serve owns its live state, and a new process global is refused** · task: serve-owned-state · 1 open subtask on 2026-12-20 (the census, `RT-PKG-EVERY-FORK-PROCESS-GLOBAL-HAS-AN-OWNER-AND-THE-CENSUS-IS-ENFORCED`, deferred last); the serve scope closed DONE 6226a8dfa6; the providers, running-work threads, RPC registry and approval-half rows folded 2026-12-20 (plan sweep 1.7) into their carriers `RT-PKG-THE-LOCAL-LLAMA-BINDING-AND-THE-MODEL-ADMISSION-ARE-BUILT-BY-THE-SERVE`, `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER` (closed DONE 3dca7c4bf6f), two end-state rows that closed on 2026-12-23; what those two left (the method table and the live approval state) is in the census row · from: owner 2026-12-20 (stricter globals; option B: one serve scope built at start-up, bound around each request, turn and serve thread, each feature reading only its own owner object through its own door) · done so far: lane w1220n-hmglobals2 landed 5 slices (turn tokens and turn secrets per serve, the tooling globals reasoned, connection keys random); 42 globals and 6 reason-owed rows remain · plan: the serve scope skeleton after the serve engine's landing, owners created on first use, owner slices batched into 2 or 3 landings, then the census refuses a new global · filed 2026-12-20 by coordinator · READY 2026-12-20: the serve move landed (79035213cf); lane w1220ze-hmservescope starts the serve scope · waits: the serve move (closed DONE 79035213cf)

## Tasks — 2026-12-03 (lane w1127m-hmknots: the Hermes knots audit; waits for a review batch)

- **`TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` — Hermes's agent engine is untied into layered packages, so Eternia asks it for one thing at a time** · task: hermes-runtime-packages · 16 subtasks on 2026-12-04 (15 here, `FH-PKG-THE-FORK-READS-UPSTREAMS-NEW-STORAGE-AND-TOOL-DOORS-AFTER-THE-RELEASE-MERGE` in fork-hygiene-queue) · from: owner question to lane w1127m-hmknots ("does Hermes have the same kind of knotting, and how could packages solve it there") · the audit and plan are named on each subtask · the answer: import-time cycles are small (largest 5 modules), but counting function-body imports 2,342 modules are one cycle, and inside `agent_runtime/` 265 of 519 groups; six facts Eternia needs are reachable only through the whole snapshot frame; no fork file is over 1,282 lines · Eternia side: launcher `TASK-AGENT-VIEWS-ASK-HERMES-ONLY-FOR-WHAT-THEY-SHOW` and the Agent Console plan §2.6 (each read one call) · RULED 2026-12-03 (owner, "proposed order and questions reccomendations are solid"): the §7 order stands, and the four §8 questions go as recommended: (1) extend the fork's own W0-G6 walk, no `import-linter`; (2) no `uv` workspace now, sub-packages plus the gate; (3) run the v0.23.6 release merge before any fork packaging of state, and take upstream's `persistence_assembly` as the fork's state door; (4) one `agent_runtime/seams/` package, planned first, one upstream area per slice. Owner, same day: the release merge should also shrink the fork's footprint; a planning lane reads what upstream added or fixed that the fork carries · RULED 2026-12-03 (owner, "All as recommended"): on the lean list calls — one agent's chat list keeps the frame's limit (recent chats, live ones pinned; the full paged history is `runtime.operator.conversation.list`); a scoped board list still counts `boards_unreadable` across all workspaces (a broken board names none); the agent list row stays `{persona_instance_id, persona_id, display_name, state, effective_model, character_assignment, workspace_id, updated_at}`; "most recent" sorts by `updated_at` (`last_heartbeat_at` has no writer) · RULED 2026-12-03 (owner, "Yes, as recommended", lane hmskillsreads' two): `runtime.skills.installed.list` takes no `category` scope (the picker offers every skill, the list is capped at 160, skills carry no recency for a recent-5 cut); `runtime.settles.list` stays as it is until an Eternia screen reads it, then gets its own lean-call row · READY 2026-12-03 · handoff 2026-12-14 (w1214a-chat-store): The storage and tool migration and its chat follow-up landed at ad799a394e3. Fork imports now use native persistence and tool modules. The W0-G6 checks and the new deprecated-import check pass. · handoff 2026-12-17 (g9-1217): G9 single lane. B13 d2a33421058 and B15 5ca0438c728 complete. Six open rows for start and move, standing rules, output origin, retry, prompt breakdown and Room receipts. Keep contract 1 and revision 15 until the complete revision 16 set lands with one rule setter added and idle lookup removed. Keep the launcher pin at 13 through coordinated G9 cutover. No changes to protected paths or upstream files. Use the existing scoped chat notifications and reserve_chat_read_revision. Keep per-row concurrency, named mutation and capped prepush proofs. · handoff 2026-12-17 (g9-chat16): G9 checkpoint at contract 1 revision 15. Room 2b97035ff13 and B12 5b8e6ef76b3 passed their named mutation controls and capped Windows prepush runs. Four READY rows remain unclaimed for the single lane. Start and move need shared fencing across every writer. Rules need root CAS and effective API input proofs. The distinct G11 keys k:0 and k_0 still collided in an isolated invocation probe. B16 needs serialized capture publication and stable latest ordering during late enrichment. Keep idle lookup until the coordinated cut. No launcher cutover or live phone proof yet. The three G14 office rows filed in 7e83ed63243 remain owner-deferred until G9 finishes. · handoff 2026-12-17 (g9-phase2-18): B16 landed in 07fb900bbad and 1e14b5dcbce with the shared chat read clock exported through chats. Contract 1 revision 15 remains. Three READY G9 rows unclaimed for the single lane. First send and move require fencing every writer and proving recovery before retiring idle lookup. Standing rules require root writer CAS and API-time delivery. Generated Pages need the exact six-field origin and native output binding. Keep revision 16 for the coordinated cut. No launcher or phone cutover. Additional drain test failed identically at e114c290896, already tracked under FH-FU-THE-CHAT-DRAIN-CHECK-USES-THE-CONNECTIONS-ROUTE-OWNER. · handoff 2026-12-17 (g9-19): G11 landed at 584db931dea. The six fields bind the raw request to an exact stored reply. Display records matter because model history can merge replies and display ordering can renumber them. The 21 mutations went red and the capped Windows prepush went green. Separate drain failure reproduced on 62fce90d454 under FH-FU-THE-CHAT-DRAIN-CHECK-USES-THE-CONNECTIONS-ROUTE-OWNER. No launcher, phone, curation or upstream changes. Two G9 rows remain READY and unclaimed for the single lane. Prove root writer CAS and API-time rules on every execution, then shared staffing fences, move and crash recovery. Keep contract 1 revision 15 and idle lookup until the coordinated revision 16 cut. G14 stays deferred.
- **`TASK-HERMES-PUBLIC-ACCESS` — Public access: a turn another install or a channel bot starts has its own security, apart from yours** · task: public-access · 3 subtasks on 2026-12-20 (3 deferred: `RT-PUB-AN-ALWAYS-ANSWER-COVERS-ONE-PUBLIC-REQUESTER-NOT-EVERY-ONE`, `RT-PUB-THE-REST-OF-PUBLIC-FACING-SECURITY`, `RT-PKG-A-REMOTE-REQUESTERS-TURN-RUNS-IN-A-SANDBOX-THAT-CANNOT-READ-THE-STORE`) · from: owner 2026-12-20, relayed by the coordinator to lane w1220c-hmauthz: anything public facing is its own feature, not mixed into the signed-in user's security module · feature: `public-access` (`agent_runtime/public_access/`, `docs/agent-runtime-harness/reference/fork-features.yaml`); today it holds the approval flags for a peer's or channel's turn · filed 2026-12-20 by w1220c-hmauthz · waits: owner-ruling · DEFERRED 2026-12-20: the owner focuses on the signed-in user's experience and security for now
- **`RT-PKG-UPSTREAM-CODE-REACHES-THE-RUNTIME-THROUGH-ONE-SEAM-PACKAGE` — Upstream Hermes code reaches each fork feature only through that feature's own door, so a sync shows at a glance what it may break** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1127m-hmknots audit, plan `docs/agent-runtime-harness/planned/hermes-knots-and-layered-packages-2026-12-03.md`) · read in code 2026-12-03 (plan §2.4): 76 upstream modules import 61 different `agent_runtime` modules (`agent/` 24 files, `tui_gateway/` 21, `tools/` 11, `gateway/` 2, `model_tools.py`); most-reached `host_store.secret_files` (26 sites), `gateway.session_execution` (15), `conversations.worker_app_functions` (12), `module_presence` (11); each is a carried row on `docs/agent-runtime-harness/planned/upstream-footprint-ledger.md`, but nothing in `agent_runtime/` says which modules upstream depends on · architecture: RULED 2026-12-11 (owner, to the coordinator): "i don't think limiting us to one seam is smart" and "we aren't doing seperate installs we are just doing it for structure and doors": no single `agent_runtime/seams/` package; each fork feature is a folder whose `__init__.py` is its door (upstream `AGENTS.md`, "Packages and Python shape": the docstring names each module's job, `__all__` is the surface, no re-export shim), and upstream code imports a fork feature only through its door, never its internals, so a sync shows what it may break as the doors upstream imports; edits only the fork's own added import lines in upstream files, so `[up-fp] files=` is unchanged (guessed for `deleted_lines`, check on the plan) · the plan must decide: the ledger rows' new text, the gate arm that holds upstream -> a feature's door only, and the area order · done when: one upstream area's files import fork code only through feature doors, its ledger rows updated, the arm red on a new import of a feature's internals · reviewed 2026-12-04 w1127m.50 (meant to: upstream code reaches the fork's engine through one marked door, so a sync shows what it may break; mandate: the same hmknots plan ruling; architecture: an `agent_runtime/seams/` package on the `agent_runtime/plugin_doors/` precedent, touching only the fork's own added import lines in upstream files (footprint unchanged, guessed for deleted lines and checked on the plan); same-file: `RT-PKG-THE-RUNTIMES-FLAT-MODULES-MOVE-INTO-THEIR-DOMAIN-PACKAGES` moves the modules these doors import, so the two plans name one order; status NEEDS PLAN stands) · map 2026-12-10 (lane w1127m-hmmap1): the doors are the features of `docs/agent-runtime-harness/reference/fork-feature-map.md`, and its "Upstream areas that reach the fork" table is the per-area reach list (on `origin/main` `ceb8c5d08d`: `agent/` 35 upstream files, `hermes_cli/` 38, `tui_gateway/` 23, `tools/` 17, `pm/` 6, `terminal_backends/` 5, `gateway/` 4, `approval/` 3, `persistence/` 2, `hermes_bootstrap.py`, `plugins/`, `speech/` 1 each; most-reached features `devices` (`agent_runtime/gateway/`), `chats` (`conversations/`), `providers`, `install-and-update`, `store` (`host_store/secret_files`)) · buckets 2026-12-10 (lane w1127m-hmfoot1, `RT-PKG-UPSTREAM-FILES-KEEP-A-FORK-EDIT-ONLY-WHERE-NO-UPSTREAM-HOOK-SERVES`): every footprint ledger row now opens with its bucket (a hookable now, b test marker, c needs an upstream hook or PR, d no other way with the feature door named); of 239 files a 2 + b 1 went back to upstream bytes (236 left), c 217, d 19; the (d) lines that import fork code reach `phone`, `chats` and `chat-tools` modules, none of whose doors is made yet (the `discussions` row imports no fork module), so the repoint waits for those features' move slices; no (c) line was repointed in this sort · reviewed 2026-12-21 w1224.1 (owner ruling on doors, not finished) · NEEDS PLAN 2026-12-10: the ledger rewrite, the gate arm and the order of upstream areas (the door layout is the map's) · handoff 2026-12-11 (w1127m-hmdoors-install-and-update2): install-and-update as the plan by example: every fork line in an upstream file that reached the feature imports its door hermes_cli.fork_install (hermes_bootstrap.py; hermes_cli main, config, _launchers, gateway_windows, update_cmd, update_cmd_windows, update_inventory, update_receipt, version_info, terminal_notify, sqlite_runtime, mcp_config, local_runtime/devices; pm client, environment, environments, install, packages, testenv; main_web_build.py now a two-line tail wrapping upstream's own sweep, which put 45 deleted lines back: [up-fp] 236/986/2 to 236/941/2). Held in place until 2026-12-11, then moved (lane w1127m-hmdoors-install-and-update3, `153dbb2219`, PRs #128843/#128648 closed by owner word): config_switches, main_plugin_cli, plugins_declared_cli, plugins_manifest_cli_commands and read_only_invocation now sit in hermes_cli/fork_install/, and their upstream fork lines (gateway/run_adapters, cli_voice_mixin, terminal_backends/backends, tools/mcp/common, tui_gateway git_probe and methods_voice, hermes_cli main/plugins/plugins_manifest, and the four one-line read-only guards spelled `__import__("hermes_cli.fork_install", fromlist=[...])`, which the bundle walk now resolves through the door table) import the door, [up-fp] unchanged; _namespace_bootstrap waits for the bundled-Hermes pin bump (RT-PKG-THE-NAMESPACE-BOOTSTRAP-MOVES-BEHIND-THE-INSTALL-DOOR-AT-THE-NEXT-PIN-BUMP); two upstream-owned tests untouched. Ledger paragraph Fork feature doors records it · handoff 2026-12-11 (w1127m-hmdoors-chat-tools): chat-tools as the plan by example (lane w1127m-hmdoors-chat-tools, slices 9d6d5b45c5..a112de1187): its 41 good files moved into agent_runtime/chat_tools/ behind a lazy PEP 562 facade that resolves on every read (module:attr entries name clashing functions apart, a name equal to a submodule exports the module); every fork line in upstream files (terminal_backends 3, agent 4, approval 5, gateway 2, speech 1, tools 11, tui_gateway 2) imports the door only, line counts unchanged, [up-fp] 236 files never rose; the door is in scripts/bundle_profile_closure.py FACADE_TABLES and declares __layer__ models · handoff 2026-12-11 (w1127m-hmdoors-providers): plan by example 2026-12-11 (lane w1127m-hmdoors-providers, the providers feature): the door is a lazy PEP 562 facade, agent_runtime/providers/__init__.py (_LAZY_EXPORTS, 'module' or 'module:attr' values, 135 names); all 21 upstream files with a fork line into providers (agent/ 13, hermes_cli/ 7, tui_gateway/ 1) now import the door only; a module alias such as _fork_source becomes 'from agent_runtime import providers as _fork_source', so only the import line changes; each ledger row carries a door note; [up-fp] files and deleted lines unchanged; the W0-G6 probe now keys a lazy door's name to the module its table names (scripts/god_file_scope.py _lazy_export_target), so the gate arm 'upstream imports a feature's door only' can read any lazy door; still open: the arm itself and the other features' areas · handoff 2026-12-11 (w1127m-hmdoors-install-roots-2): install-roots as the plan by example (lanes w1127m-hmdoors-install-roots, move 7a942f9b41, and -2): the feature lives in agent_runtime/install_roots/ behind a lazy PEP 562 facade (_LAZY_EXPORTS, a name equal to a submodule exports the module, so a module named like its function is renamed: build_stamp.py became process_stamp.py, execution_identity.py became execution_id.py); all 15 upstream files with a fork line into it (agent 6, gateway/run.py, hermes_cli inventory, main and mcp_config, tui_gateway 5) import the door only, line counts unchanged, [up-fp] 236 / 941 / 2 never rose; each ledger row carries a door note; the door is in scripts/bundle_profile_closure.py FACADE_TABLES and three door tests pin it (tests/agent_runtime/test_install_roots_door.py: build_stamp and execution_identity resolve to functions, and a bundle walk follows the door to bundle_profiles.manifest); the rebuilds behind the door (root_anchor, process_stamp, machine_roots walk) touched no upstream line · handoff 2026-12-11 (w1127m-hmdoors-providers-3): providers feature as the plan by example: every fork line in an upstream file that reached a provider module imports the providers door (agent_runtime.providers) and nothing else; the low agent/provider_access.py port with its plugin registrar kind is deleted (13 upstream lines in 10 files changed import text only, hermes_cli/plugins_registrars.py back to upstream bytes, up-fp files 236 to 235); private upstream names the feature reads go through agent_runtime/_upstream_doors.py with FH-UP hook-PR rows (FH-UP-PROVIDER-SIGN-IN-FLOWS-ARE-PUBLIC, FH-UP-PROVIDER-STATUS-READS-ARE-PUBLIC, FH-UPSTREAM-PR-ANTHROPIC-OAUTH-LOGIN-TAKES-LINK-AND-CODE-CALLBACKS); left in the feature: auth_extensions, auth_noninteractive and picker_policy still read private names in their own files (W0-G6 rows), for the next lane that opens them · handoff 2026-12-11 (w1127m-hmdoors-chat-tools-5): chat-tools by example: upstream files (tools/, terminal_backends/, approval/) reach chat-tools only through agent_runtime.chat_tools, its lazy door; no upstream line imports a chat_tools submodule or call_authorization; the fork lines were repointed import-only by lanes hmdoors-chat-tools 1-4 with one fork-line comment renamed in tools/deferral.py; the [up-fp] ratchet did not rise. · handoff 2026-12-11 (w1127m-hmdoors-upstream-doors): the upstream-doors feature is the plan by example: agent_runtime/upstream_doors/ is one folder behind a lazy facade, twelve modules by upstream area each naming its FH-UP hook-PR rows; every fork importer (134 files) and the upstream fork lines that reached agent/steering.py and plugins/memory/_module_publish.py (agent/agent_runtime_helpers.py, agent/interrupt_control.py x4, agent/turn_iteration_prep.py, plugins/memory/__init__.py) import the facade, import text only, so the up-fp counts are unchanged; the reaches still outside are RT-PKG-THE-LAST-PRIVATE-UPSTREAM-REACHES-OUTSIDE-THE-DOOR-MOVE-IN-WITH-THEIR-FEATURES · handoff 2026-12-11 (w1127m-hmdoors-vocabulary-4): vocabulary as the plan by example (lanes w1127m-hmdoors-vocabulary..-4): upstream files reach the shared words only through agent_runtime.vocabulary, its lazy door (terminal_backends/process_registry_wait.py wait_ceiling_seconds, process_registry.py now asks agent_runtime.install_roots for process_checkpoint_path since the checkpoint path moved up); no upstream line names a vocabulary module; footprint ledger row updated, [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-store): store read 2026-12-11: 33 fork import lines in 17 upstream files (host_store secret_files seams in agent/, gateway/, hermes_cli/ auth/config/env_loader/webhook, tools/agent_chat, tools/mcp/oauth; harness_settings in agent/charsheet/_upstream_doors.py) import agent_runtime.store, never a store module; hermes_cli/main.py's desktop bind now imports hermes_cli.fork_install's door; [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-observability): observability: the 14 fork import lines in 8 agent/ files (agent_init, client_lifecycle, codex_runtime, conversation_loop, turn_api_call, turn_context, turn_response_check, turn_response_intake) import agent_runtime.observability, its lazy door; the door serves 4 private names upstream reads (_emit_conversation_timing, _emit_phase_marker, _emit_tool_defs_receipt, _tool_defs_cache_misses); [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-places): board and office (the places split) read 2026-12-11: no upstream file imports a board or office module, so nothing to repoint; tools/board_tool.py (the fork's tool registrar, loaded by plugin_doors/fork_tools.py) imports the board door; [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-speech): speech read 2026-12-11: no upstream file imports a speech module (gateway/platforms/base_auto_tts.py's speech_text is a local name), so nothing to repoint; the serve's runtime.speech.* methods reach only agent_runtime.speech's lazy door and get the serve-owned service through RpcContext.speech; [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-devices5): devices (lanes hmdoors-devices to devices5): no upstream file imports a devices module (the map's reached-from-upstream column is empty for all 43 files), so nothing was repointed and the up-fp ratchet is unchanged; the serve, the CLI and other fork features reach it only through agent_runtime/devices/__init__.py · handoff 2026-12-11 (w1127m-hmdoors-skills-3): skills read 2026-12-11: 2 fork import lines in 2 upstream files (agent/prompt_builder.py, tools/skills_tool.py) import agent_runtime.skills, its lazy door, never a skills module; the private upstream names skills reads go through agent_runtime/upstream_doors (skill_manage_target, skills_sync_primitives, skills_tool_inspection_doors, default_hermes_home, profiles_root); the eternia-harness plugin door names the skills door for every skills hook; [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-agents-5): agents (plan by example): every upstream fork line reaching agents imports the agents door only - tui_gateway/compute_host.py 504, tools/agent_chat/addressing.py 49-50 and 170-171, threads.py 49 and 166, query.py 18, instances.py 53, tools/board_tool.py 70; the charsheet's 8 private agent.pet reaches moved to upstream_doors/pet_art.py (FH-UP-PET-ART-PUBLISHES-* rows, PR #129700); no upstream line edited beyond its import, [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-mcp): mcp: 4 fork import lines in 2 upstream files import agent_runtime.mcp, its lazy door, never an mcp module: hermes_cli/mcp_config.py 30 (ENV_VAR_NAME_RE as _ENV_VAR_NAME_RE), tools/mcp/config.py 217 (last_good_credential_sources), 247 and 766 (get_process_mcp_env_overrides and resolve_machine_root_tokens aliased to their old local names); the door names upstream reads are public, so no private name crosses; the MCP client's private names stay behind upstream_doors/mcp_client.py (PR #129695); no upstream line edited beyond its import, [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-workspaces-2): workspaces (lanes hmdoors-workspaces and -2): every upstream fork line reaching workspaces imports agent_runtime.workspaces, its lazy door, never a workspaces module - hermes_cli/_subprocess_compat.py 553 (user_line_ending_overrides, after git_line_endings moved in from hermes_cli/), terminal_backends/local.py 383 and 1445 (the slot env overlay and spawn cwd), tools/agent_chat/addressing.py 47 and threads.py 48 and 165 (workspace_scope), hermes_cli/harness_support.py 51; no private upstream name is reached; no upstream line edited beyond its import, [up-fp] unchanged · handoff 2026-12-11 (w1127m-hmdoors-phone): phone (RT-PKG-HERMES-ON-A-PHONE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR): no upstream file imported a phone module, so 0 upstream lines repointed and [up-fp] unchanged; its 7 files sit behind agent_runtime/phone/__init__.py and other fork features (serve in_memory, serve_rpc/provider, gateway_extensions, plugin_doors, bundle gate script) import only the door · handoff 2026-12-12 (w1127m-hmdoors-console): console (lane hmdoors-console): every upstream fork line reaching console imports agent_runtime.console, its lazy door, never a console module - hermes_cli/doctor.py 114 (check_gateway_launcher and _check_gateway_launcher_interpreter, from doctor/doctor_extensions.py) and tools/schemas.py 170 (app_function_tool_scope); the harness plugin's door names agent_runtime.console for its four console names; [up-fp] files=235 deleted_lines=941 heavy=2 before and after; no private upstream name added · handoff 2026-12-12 (w1127m-hmdoors-chat-turn): chat-turn (w1127m-hmdoors-chat-turn, S1-S8): upstream lines reach the turn engine only through agent_runtime/chat_turn's lazy door (public names only; 51 private names dropped, 9 used across features renamed public); the turn engine's own reads of upstream tui_gateway private names (session db, turn interrupt, history-to-messages, replay ring) go through agent_runtime/upstream_doors/tui_sessions.py with hook-PR rows FH-UP-THE-TUI-GATEWAY-PUBLISHES-ITS-SESSION-STORE-INTERRUPT-AND-HISTORY-READS and RT-PKG-A-RECONNECTING-TUI-CLIENT-CATCHES-UP-THROUGH-UPSTREAMS-PUBLIC-REPLAY-READS; the RPC chat methods call the door and map a refusal kind to a code · handoff 2026-12-12 (w1127m-hmdoors-work-2): running-work and work (lanes hmdoors-work and -2, S0-S8): no upstream file imported a running-work or work module, so 0 upstream lines were repointed and the `[up-fp]` ratchet did not move; the one fork reach the other way, dispatch delivery claiming the TUI gateway's parked notifications, now goes through `agent_runtime.upstream_doors` (`tui_claim_parked_notifications` / `tui_unhold_parked_notifications`, public upstream names, no hook row) · handoff 2026-12-12 (w1127m-hmdoors-chats-2): chats (lanes w1127m-hmdoors-chats and -2, M1-M5b then u12/rb/rb2/C1/C2): upstream lines reach saved chats only through agent_runtime/chats's lazy door, public names only (59 private door names gone, 18 renamed public, 41 dropped; 12 generic names qualified); 20 upstream import lines repointed by the moves (M1 2, M2 2, M5a 13, M5b 3), and 7 more import lines aliased in C1 (agent/checkpoints/manager.py:68 imports agent_write_evidence as _agent_write_evidence, tui_gateway compute_host/session_registry/prompt_turn/session_lifecycle import the qualified app-function names as their old local spellings) so no call site changed; the [up-fp] ratchet stayed 235 files / 941 deleted / 2 heavy; the fork's reach the other way, checkpoint_reviewed_restore into 12 private names of agent/checkpoints/manager.py, now goes through agent_runtime.upstream_doors.checkpoints (10 doors, FH-UP-THE-CHECKPOINT-STORE-PUBLISHES-ITS-GIT-RUNNER-PATHS-AND-LEDGER); left: chats' 5 links to serve's contract_seam (RT-PKG-THE-GATEWAY-CONTRACT-SWITCH-SITS-BELOW-THE-FEATURES-THAT-READ-IT) · handoff 2026-12-12 (w1127m-hmdoors-discussions-2): discussions (lanes w1127m-hmdoors-discussions and -2, E1 M1 R1-R5): upstream lines reach discussions only through agent_runtime/discussions's lazy door - the 5 fork import lines in gateway/hosted_room_discussion.py (2), persistence/sqlite/gateway/hosted_room_policy.py, gateway/hosted_room_driver.py and tui_gateway/hosted_room_driver.py were repointed by M1 when the four gateway/hosted_room_* helpers moved into the folder, and the [up-fp] ratchet did not move; the other direction, the history pins' and limits' 14 private Group Chat reaches (room file transaction, row and authority checks, room argument checks, Discussion planner pieces), now go through agent_runtime/upstream_doors/hosted_rooms.py on the shrink-only list, hook-PR row FH-UP-GROUP-CHAT-PUBLISHES-ITS-ROOM-TRANSACTION-AUTHORITY-AND-PLANNER-PIECES; the fork line at gateway/hosted_room_discussion.py:970 (task_round_index limits=) is left as is · handoff 2026-12-12 (w1127m-hmdoors-messaging): messaging: the 4 upstream fork lines that reached hermes_cli/gateway_downstream.py (hermes_cli/gateway.py 937 and 5587, gateway_windows.py 255, update_cmd_windows.py 441) import agent_runtime.messaging, its lazy door, the old private local names aliased in the import line so no call site changed; the venv-lookup copy is folded onto upstream hermes_constants.project_venv_dir; the private hermes_cli.gateway._profile_arg read goes through agent_runtime.upstream_doors.gateway_profile_arg (FH-UP-THE-GATEWAY-COMMAND-NAMES-THE-DEFAULT-PROFILE-IN-ITS-CHILD-ARGS); the eternia-harness plugin door names agent_runtime.messaging for answer_queue_status; [up-fp] unchanged · handoff 2026-12-12 (w1127m-hmdoors-lens): lens (RT-PKG-THE-LENS-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR): no upstream file imports the Lens, so 0 upstream lines repointed and the [up-fp] ratchet unchanged; every fork caller (serve_rpc, realms, snapshot, core cache, stream, plugin door, harness serve/persona parts) now imports agent_runtime/lens/__init__.py · handoff 2026-12-13 (w1127m-hmdoors-realms): realms (RT-PKG-REALMS-AND-SYNC-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR): one upstream-side file imported realms modules, hermes_cli/harness_support.py (RealmManageRefused, RealmSyncError): its 2 import lines now import agent_runtime/realms/__init__.py; the [up-fp] ratchet unchanged; every other fork caller (serve_rpc, workspaces, agents, skills, office, board, lens, install_roots, snapshot, harness parts) imports the realms door · handoff 2026-12-13 (w1127m-hmdoors-serve): serve (RT-PKG-THE-SERVE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR): the upstream fork lines that imported serve modules now import agent_runtime/serve/__init__.py: hermes_cli/namespace_cmd.py (registry and socket imports), tui_gateway/contracts/__init__.py:28, tui_gateway/server.py:58 and :2000, tui_gateway/server_requests.py:184, tui_gateway/methods_voice.py:541 (the contract proxy is the door name gateway_contracts, since the door's registry/ folder shadows a name `registry`); import statements only, the [up-fp] ratchet unchanged; rendered_contracts.py no longer renders at import (the ledger wording follows)
- **`RT-PKG-WHERE-THIS-INSTALL-KEEPS-ITS-FILES-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` — Where this install keeps its files (its root, profile homes, machine id, namespaces and edition) lives in one folder behind one door, so upstream merges stop tripping over it** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator w1127m, brief hmdoors-install-roots; owner 2026-12-11: "Yes, start them") · what: the fork feature `install-roots` (`docs/agent-runtime-harness/reference/fork_feature_map/install-roots.md`: 46 files, 10,304 lines; 40 good, 5 needs rewrite, 1 dead) moves into `agent_runtime/install_roots/` behind its `__init__.py` facade by move-only commits, the dead legacy `store_epoch.py` is deleted with its tests, every upstream fork line and other fork feature importing it repoints to the facade, and the 5 needs-rewrite files (`paths`, `machine_roots`, `root_anchor`, `namespace_admin`, `build_stamp`) are rebuilt lean · architecture: fork-extraction-runbook.md (folder and facade, no re-export shim, upstream and other features reach only facades); upstream lines touched only on their import · done when: no flat install-roots module is left, upstream reaches it only through the door, the map's `--check` is green and door tests pin the consumer's end effect · size: L · handoff 2026-12-12 (w1127m-hmdoors-install-roots-3, left list rewritten by w1127m-hminstall4): done before: move, safe_path_token fold, root_anchor split, machine_roots one walk, process_stamp memo plus checkout_probe, door tests (w1127m-hmdoors-install-roots-2); brain_remote moved into work as work_store/checkout_remote (install-roots to work 22 -> 4 links), namespace_admin takes the serve's marks as ServeEvidence (install-roots to serve 6 -> 0) (w1127m-hmdoors-install-roots-3); done by w1127m-hminstall4: the store epoch is one refusal in namespace_manifest with no consent or migrations (RT-PKG-AN-OLDER-EDITION-JUST-DOES-NOT-OPEN-A-NEWER-NAMESPACE, DONE 32843515e7; install-roots to install-and-update 44 -> 42) and the machine roots file has one shape (RT-PKG-THE-MACHINE-ROOTS-FILE-HAS-ONE-SHAPE-AND-NO-MIRROR-FOR-OLDER-BUILDS, branch tip c7fba04238); left, read from the map at that tip 2026-12-12 (1 needs-rewrite file, 51 upward links): brain_paths (work, 4 links: lines 90, 97, 108, 123) moves into work through RT-PKG-THE-WORKSPACE-STORE-TELLS-ITS-CHANGES-BY-EVENT-SO-THE-BRAIN-LIST-CAN-MOVE-INTO-WORK (filed unreviewed); the namespace id rules and layout that namespace, namespace_admin, machine_identity and namespace_seed import from the namespace bootstrap, and model_downloads' config_switch link, are the 42 install-and-update links, held until RT-PKG-THE-NAMESPACE-BOOTSTRAP-MOVES-BEHIND-THE-INSTALL-DOOR-AT-THE-NEXT-PIN-BUMP moves the bootstrap; paths.py (1,120 lines, the one needs-rewrite file: every store's path catalogue in one file; its office group gives 3 office links at 349, 360, 371) shrinks as each owning feature's extraction takes its group; namespace_seed/instances' office (40) and realms (133) reads stay until those features' doors carry them · reviewed 2026-12-12 w1127m.73 (left list checked against the code at `374ce2de4c`: brain_paths' 4 work links are taken by `RT-PKG-THE-WORKSPACE-STORE-TELLS-ITS-CHANGES-BY-EVENT-SO-THE-BRAIN-LIST-CAN-MOVE-INTO-WORK`, reviewed READY with its event names and per-process registration corrected; `paths.py`'s rebuild is now its own row, `RT-PKG-EACH-STORES-FILE-LOCATIONS-LIVE-WITH-THE-FEATURE-THAT-OWNS-THE-STORE`, whose office slice removes the 3 office links; the 42 install-and-update links stay held by the bootstrap row at the next pin bump, and `namespace_seed/instances`' office (40) and realms (133) reads by those features' doors; this row closes when those four close) · READY 2026-12-12 · handoff 2026-12-13 (w1127m-hmstore1): left list after w1127m-hmstore1: brain_paths moved into work (RT-PKG-THE-WORKSPACE-STORE-TELLS-ITS-CHANGES-BY-EVENT-SO-THE-BRAIN-LIST-CAN-MOVE-INTO-WORK DONE; install-roots|work 0); paths.py 1,120 -> 160 lines, its 3 office links gone (install-roots|office 1: namespace_seed/instances 40); still held: the 42 install-and-update links (bootstrap row at the next pin bump), namespace_seed/instances' office and realms reads, and paths.py's slice 5 (roots rename, the serve constants after the frame retires) under RT-PKG-EACH-STORES-FILE-LOCATIONS-LIVE-WITH-THE-FEATURE-THAT-OWNS-THE-STORE · handoff 2026-12-19 (w1219ah-hmstores): w1219ah-hmstores (owner 2026-12-19: Hermes's foundation, its modules, is finished first): the namespace rules moved down into install_roots/namespace_layout (cf28dc4f4a, install-roots|install-and-update 44 -> 1); the namespace verbs own the busy-serve filter (6e1091ce82); paths.py is roots.py (c9ea689067). Left: model_downloads' config_switch link (install-and-update 1) and namespace_seed/instances' office read (office 1), plus RT-PKG-EACH-STORES-FILE-LOCATIONS-LIVE-WITH-THE-FEATURE-THAT-OWNS-THE-STORE's close. · **TAKEN 2026-12-19 w1219ah-hmstores on nekwo-ubuntu24 as nekwo in w1218yk-hmrealm**

## Filed on arrival — 2026-11-24 (Eternia architecture study lane w1123r-loadarch: the hermes halves of task `TASK-AGENT-VIEWS-ASK-HERMES-ONLY-FOR-WHAT-THEY-SHOW`; waits for a review batch)


## Shipped agents stay one agent — 2026-11-19 (owner; task row in Eternia `mission-control-queue`)



## Tasks — 2026-11-09 (owner: every row belongs to a task; plan QUEUE_TASKS_AND_SUBTASKS)


- **`TASK-AGENT-CONFIG-CLEANUP` — Agent settings: each agent's folders, data, options and abilities live in one clear place** · task: agent-config-cleanup · 1 subtask open on 2026-11-19 (Eternia `MC-OWNER-NAMESPACES-ADOPT`; the other 9 are closed in the archives, the five hermes RT rows on 2026-11-15) · RULED 2026-11-19: owner said "same thing with this undefer it and see if its stale" (the same thing = "undefer it and have an aggent see and fix if need be") · checked 2026-11-19 (w1118a-hcfg): nothing stale was left to close — the five hermes subtasks (`RT-DELEGATION-KNOB-ENV-DEAD`, `RT-NAMESPACE-ADOPT`, `RT-ROOT-CONFIG-MISPLACEMENT-CURE`, `RT-MACHINE-ROOTS-FOLD-BREAKING`, `RT-READ-MODEL-RESIDUE-NEXT-BUMP`) were already archived CLOSED on owner words 2026-11-15; the one open subtask is real and is only the owner's own sitting on the Windows PC · BLOCKED 2026-11-19: launcher — `MC-OWNER-NAMESPACES-ADOPT` waits on the owner sitting at the Windows PC to pick the Agent data folder in Settings · was DEFERRED 2026-11-16: `FH-REPLICA-TRAVEL-ALLOWLIST-TWO-COPIES` closed as churn (owner 2026-11-16 — "Close as churn"); the one subtask left, Eternia `MC-OWNER-NAMESPACES-ADOPT`, was DEFERRED by the owner (2026-11-09) · unblocked 2026-11-15: `FH-REPLICA-TRAVEL-ALLOWLIST-TWO-COPIES` woken READY by w1115e-rr2 (deep sweep 2026-11-15 §D) · waits: `MC-OWNER-NAMESPACES-ADOPT`
- **`TASK-RUNTIME-FOLLOWUPS` — Agent runtime: what the tasks behind this queue's rows found on the way gets fixed after them** · after review w1122d.45 2026-11-26: launcher `MC-FU-YOUR-COMPUTER-TAKES-YOUR-PHONE-BACK-AFTER-EITHER-RESTARTS-OR-ALLOW-ACCESS-GOES-OFF-AND-ON` closed DONE 616315f904b there (lane w1122d-phonereads2, queue commit d18baad42ad: computer relaunch, Allow access off and on and phone relaunches all recovered with no press), so its mention below ("woken READY, pins hermes >= b1f32d688b") is history; counts unchanged · after lane w1122d-hmreoffer 2026-11-26: `RT-FU-YOUR-PHONE-OFFERS-AGAIN-TO-A-COMPUTER-THAT-NO-LONGER-HOLDS-ITS-GRANT` closed DONE 02beadffd4 (computer `reverse.held`, phone `reverse.reoffer`, withdraw names its grant ids; Eternia `MC-FU-YOUR-COMPUTER-TAKES-YOUR-PHONE-BACK-AFTER-EITHER-RESTARTS-OR-ALLOW-ACCESS-GOES-OFF-AND-ON` woken READY, pins hermes >= b1f32d688b) · after lane w1122d-hmcuts 2026-11-26: `RT-FU-THE-PHONE-ENGINE-DOWNLOAD-STAYS-UNDER-ITS-LIMIT-WITH-THE-LISTENERS-CRYPTOGRAPHY` closed DONE 6655b110b1 (Android cryptography 48 built against the interpreter OpenSSL, cffi Python half and pycparser out: arm64 per file 28.274 -> 26.895 MiB) · after lane w1122d-hmauthz 2026-11-24: `RT-FU-AN-EXTERNAL-CHANNELS-UNPROVEN-MACHINE-SAYS-WHY-IT-IS-UNPROVEN` closed DONE 370ec836ea (a channel's routing key says `machine:unproven:outside_spec`, any other machine-less caller `machine:unproven:not_proven`), so its mentions below are history, one subtask fewer; `RT-FU-A-COMPUTER-DRIVING-A-PHONE-READS-THE-PHONES-GENERATED-DOCUMENTS` premise re-checked (hermes half green; look-grant part moot since account-only pairing) and set BLOCKED on launcher `MC-PHONE-FILES-THE-ENGINE-READS-ETERNIAS-VIRTUAL-TREES-BY-ASKING-ETERNIA` for its live read · after review w1122d.31 2026-11-24: passed `RT-FU-AN-EXTERNAL-CHANNELS-UNPROVEN-MACHINE-SAYS-WHY-IT-IS-UNPROVEN` (READY XS: the routing key's machine segment says `outside_spec` for a channel and `not_proven` for a caller that should have proved one; a channel works as now), counts unchanged · after lane w1122d-hmonecall 2026-11-24: `RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST` (a subtask of Eternia's `TASK-PAIRING-THROUGH-YOUR-ACCOUNT-ONLY`, not of this task) closed DONE 8f7285815d, so its mentions below are history; filed `RT-FU-AN-EXTERNAL-CHANNELS-UNPROVEN-MACHINE-SAYS-WHY-IT-IS-UNPROVEN` (READY, owner ruling on arrival, needs review), one subtask more · after lane w1122d-hmmachine 2026-11-24: `RT-ACCOUNT-ONLY-A-CONNECTION-FROM-ANOTHER-MACHINE-THAN-THE-ONE-YOUR-DEVICE-PAIRED-WITH-IS-DROPPED-FIRST` (a subtask of Eternia's `TASK-PAIRING-THROUGH-YOUR-ACCOUNT-ONLY`, not of this task) closed DONE f3dacaa347, so its mention below is history; its close woke `RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST` (READY) · after lane w1122d-hmroute 2026-11-24: `RT-FU-A-PHONE-AND-THE-LOCAL-APP-ON-THE-SAME-CONNECTION-NUMBER-GET-EACH-OTHERS-ANSWERS` closed DONE 30653d6ea9 (+e6334a98fa; every per-connection map keys on `RpcCaller.route_owner()`, a device and the local app on one connection number each get only their own answers), so its mentions below are history; the close woke `RT-ACCOUNT-ONLY-A-CONNECTION-FROM-ANOTHER-MACHINE-THAN-THE-ONE-YOUR-DEVICE-PAIRED-WITH-IS-DROPPED-FIRST` (READY); one subtask fewer · after review w1122d.27 2026-11-23: passed `RT-FU-A-PHONE-AND-THE-LOCAL-APP-ON-THE-SAME-CONNECTION-NUMBER-GET-EACH-OTHERS-ANSWERS` (filed READY by lane w1122d-hmdiag at f408dc03ea, which left this line unchanged), one subtask more · after lane w1122d-hmdiag 2026-11-23: `RT-FU-A-PAIRED-DEVICE-CAN-READ-THIS-COMPUTERS-THREAD-STACKS-AND-ITS-CONNECTION-LIST` closed DONE c1e1da80ec (+ef3c43eb70, +e0f9b237fe; a device or peer is refused `stacks` and `connections` at the dispatcher door, and a device's `version` carries no connections block), so its mentions below are history; filed `RT-FU-A-PHONE-AND-THE-LOCAL-APP-ON-THE-SAME-CONNECTION-NUMBER-GET-EACH-OTHERS-ANSWERS` (READY, awaiting review); count unchanged · after review w1122d.26 2026-11-23: passed `RT-FU-A-PAIRED-DEVICE-CAN-READ-THIS-COMPUTERS-THREAD-STACKS-AND-ITS-CONNECTION-LIST` (filed READY by lane w1122d-hmaccess at 2c0c2c9056, which left this line unchanged), one subtask more · after coordinator-w1122d 2026-11-23: closed `RT-FU-CHAT-AND-FILE-LISTS-STOP-WORKING-OUT-READ-AND-EDIT-FLAGS-FOR-A-VIEW-ONLY-LEVEL-THAT-IS-GONE` as churn on the owner's words ("3 yes alot of this sounds like churn"), one subtask fewer · after lane w1122d-hmnoread 2026-11-23: `RT-FU-HERMES-PAIRS-A-DEVICE-ONLY-AT-FULL-CONTROL-WITH-NO-VIEW-ONLY-LEVEL` closed DONE 606f2b83c0 (+71322c206d; every paired device has full control, the view-only level and the path projection are gone) and `RT-FU-A-VIEW-ONLY-DEVICE-IS-SENT-WHERE-THIS-COMPUTER-KEEPS-ITS-CHARACTERS` closed REFUTED as superseded by it, so their mentions below are history; filed `RT-FU-CHAT-AND-FILE-LISTS-STOP-WORKING-OUT-READ-AND-EDIT-FLAGS-FOR-A-VIEW-ONLY-LEVEL-THAT-IS-GONE` (READY, awaiting review); one subtask fewer · after review w1122d.18 2026-11-23: filed and passed `RT-FU-HERMES-PAIRS-A-DEVICE-ONLY-AT-FULL-CONTROL-WITH-NO-VIEW-ONLY-LEVEL` (BLOCKED on launcher `QA-FU-A-LANES-PAIRING-MINT-MAKES-ONLY-FULL-CONTROL-CODES`; the owner-asked check found no user of the view-only pairing level outside QA copies and tests), and set `RT-FU-A-VIEW-ONLY-DEVICE-IS-SENT-WHERE-THIS-COMPUTER-KEEPS-ITS-CHARACTERS` BLOCKED on it, superseded (its lane closes it REFUTED), one subtask more · after lane w1122d-hmacctonly 2026-11-23: Eternia-task row `RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN` closed DONE 7b71fd8a84 (a phone's engine answers a paired computer only at the account level), so its mentions below are history; filed `RT-FU-A-VIEW-ONLY-DEVICE-IS-SENT-WHERE-THIS-COMPUTER-KEEPS-ITS-CHARACTERS` (READY, awaiting review; found by the re-pointed read-tier path census), one subtask more · after lane w1122d-hmprobe 2026-11-23: `RT-FU-THE-PHONE-ENGINE-BUILD-CHECKS-THAT-THE-PHONES-OWN-ENTRY-STARTS-INSTEAD-OF-THE-DESKTOP-COMMAND-LINE` closed DONE 6d8db21923 (a bundled-phone build verifies with the serve import probe on: the probe starts the profile's own entry from packaging.roots), so its mention below is history, one subtask fewer · after review w1122d.16 2026-11-23 (Eternia): filed and passed `RT-FU-THE-PHONE-ENGINE-BUILD-CHECKS-THAT-THE-PHONES-OWN-ENTRY-STARTS-INSTEAD-OF-THE-DESKTOP-COMMAND-LINE` (READY), one subtask more · after review w1122d.15 2026-11-23: closed `RT-FU-A-PHONE-PAIRED-AGAIN-BY-QR-OR-PASTED-CODE-REPLACES-ITS-EARLIER-PAIRING-ON-THE-COMPUTER` on the owner's words (account pairing only), so its mentions below are history, one subtask fewer; the look and chat levels' removal is `RT-ACCOUNT-ONLY-A-PHONE-ANSWERS-A-PAIRED-COMPUTER-ONLY-AS-ONE-OF-YOUR-OWN` under Eternia `TASK-PAIRING-THROUGH-YOUR-ACCOUNT-ONLY` · after review w1122d.14 2026-11-23: filed and passed `RT-FU-A-PHONE-PAIRED-AGAIN-BY-QR-OR-PASTED-CODE-REPLACES-ITS-EARLIER-PAIRING-ON-THE-COMPUTER` (READY M, the owner's 2026-11-23 parity ruling: a QR or pasted-code re-pair retires the earlier pairing on proof of its old credential; its Eternia half is Eternia `MC-FU-A-PHONE-PAIRED-AGAIN-BY-QR-OR-PASTED-CODE-PROVES-ITS-EARLIER-PAIRING-SO-THE-COMPUTER-ENDS-IT`, BLOCKED on it), one subtask more · after lane w1122d-hmhealth 2026-11-23: `RT-FU-A-LOOK-COMPUTER-IS-SENT-WHERE-A-PHONE-KEEPS-HERMES-BY-ITS-HEALTH-CHECK-AND-AGENT-LIST` closed DONE ee2e283d60 (a Look or Run chats computer's health-check and agent-list replies carry no absolute local path; the census's `_FILED` is empty), so its mentions below are history; one subtask fewer · after lane w1122d-hmredact 2026-11-23: `RT-FU-A-LOOK-COMPUTER-IS-SENT-WHERE-A-PHONE-KEEPS-ITS-AGENTS-CONTEXT-FILES` closed DONE 754baf9892 (a Look or Run chats computer's prompt-details reply carries no absolute local path; census over every computer-reach verb), so its mentions below are history; it wakes Eternia `MC-FU-A-COMPUTER-USING-A-PHONES-AGENT-SHOWS-THE-PHONES-FULL-FILE-PATH-IN-EVIDENCE-AND-PROVENANCE`; filed `RT-FU-A-LOOK-COMPUTER-IS-SENT-WHERE-A-PHONE-KEEPS-HERMES-BY-ITS-HEALTH-CHECK-AND-AGENT-LIST` (the census's finding), subtask count unchanged · after review w1122d.12 2026-11-23 (Eternia): filed and passed `RT-FU-A-LOOK-COMPUTER-IS-SENT-WHERE-A-PHONE-KEEPS-ITS-AGENTS-CONTEXT-FILES` (READY S, the hermes half of Eternia `MC-FU-A-COMPUTER-USING-A-PHONES-AGENT-SHOWS-THE-PHONES-FULL-FILE-PATH-IN-EVIDENCE-AND-PROVENANCE`), one subtask more · after coordinator relay 2026-11-22 (Eternia lane w1122d-delkeys): Eternia `MC-FU-DELETING-A-SAVED-CHAT-NAMES-THIS-ACCOUNT-SO-IT-NEVER-DELETES-ANOTHER-ACCOUNTS-CHAT` closed DONE (Eternia 9b79577d844, read live against 9981dbd360: own chat deleted, another account's chat refused 'This conversation belongs to another account.'), so its mentions below are history · after coordinator relay 2026-11-22 (Eternia lane w1122d-phonechat's emulator read): `RT-FU-A-COMPUTER-SENDS-ONLY-UNDER-ITS-OWN-CHAT-SCOPE` closed DONE 9c21ff1c61 and `RT-FU-A-PHONE-AGENTS-FIND-AND-REPLACE-EDIT-SHOWS-NO-VIEW-DIFF` closed DONE e6b5f24fd1, so their mentions below are history; two subtasks fewer · after lane w1122d-hmdelete 2026-11-22: `RT-FU-DELETING-A-SAVED-CHAT-CHECKS-WHICH-ACCOUNT-IT-BELONGS-TO-AS-ARCHIVING-DOES` closed DONE 9981dbd360 (`runtime.persona.chat.delete` refuses another account's chat `conversation_owner_changed` in archive's order; an unscoped call keeps its authority), so its mentions below are history; it wakes Eternia `MC-FU-DELETING-A-SAVED-CHAT-NAMES-THIS-ACCOUNT-SO-IT-NEVER-DELETES-ANOTHER-ACCOUNTS-CHAT`; one subtask fewer · after lane w1122d-hmgone 2026-11-22: `RT-FU-A-REMOVED-INSTANCES-SAVED-CHAT-MOVES-ONTO-A-LIVE-INSTANCE-OF-ITS-AGENT` closed DONE d5575d537e (a removed instance's saved chat in its own profile moves onto a live instance of its agent; read live on Linux), so its mentions below are history; filed `RT-FU-DELETING-A-SAVED-CHAT-CHECKS-WHICH-ACCOUNT-IT-BELONGS-TO-AS-ARCHIVING-DOES` and `RT-FU-A-CHAT-MOVED-ONTO-A-NEW-INSTANCE-STILL-SHOWS-IN-CHAT-HISTORY-BESIDE-ITS-ACTIVE-AGENT-ROW` (both need review); one subtask closed, two filed · after lane w1122d-hmworkdir 2026-11-22: `RT-FU-A-CHAT-TURNS-RECORD-KEEPS-WHERE-THE-TURN-RAN` closed DONE 6d0026472c (a chat turn's disk record keeps its workdir receipt under `mission_chat_workdir`, never on the terminal frame or a history row), so its mentions below are history; Eternia `QA-FU-A-LANE-CANNOT-READ-A-TURNS-WORKDIR-RECEIPT` woken by hand for its live read; one subtask fewer · after lane w1122d-hmport 2026-11-22: `RT-FU-TURNING-REACHABLE-BACK-ON-KEEPS-THE-PORT-THE-COMPUTER-LISTENS-ON` closed DONE ac404176db (a disabled listener's greeting names the stored port) and `RT-FU-A-PAIRING-CODE-IS-REFUSED-WHEN-THE-RUNNING-SERVES-PAIRING-DOOR-FAILED-TO-OPEN` closed DONE a340e59b50 (pair, peers pair and introduce refuse `gateway_not_listening` while the running serve's bind failed), so their mentions below are history; Eternia `MC-FU-A-PAIRING-CODE-IS-OFFERED-FOR-A-PAIRING-DOOR-THAT-NEVER-OPENED` is woken by hand; two subtasks fewer · after review w1122d.8 2026-11-22: passed `RT-FU-TURNING-REACHABLE-BACK-ON-KEEPS-THE-PORT-THE-COMPUTER-LISTENS-ON` as filed; filed and passed `RT-FU-A-PAIRING-CODE-IS-REFUSED-WHEN-THE-RUNNING-SERVES-PAIRING-DOOR-FAILED-TO-OPEN` (READY S, the hermes half of Eternia `MC-FU-A-PAIRING-CODE-IS-OFFERED-FOR-A-PAIRING-DOOR-THAT-NEVER-OPENED`) and `RT-FU-A-CHAT-TURNS-RECORD-KEEPS-WHERE-THE-TURN-RAN` (READY XS, the fix behind Eternia `QA-FU-A-LANE-CANNOT-READ-A-TURNS-WORKDIR-RECEIPT`); two subtasks more · after Eternia lane w1122d-gwport 2026-11-22: filed `RT-FU-TURNING-REACHABLE-BACK-ON-KEEPS-THE-PORT-THE-COMPUTER-LISTENS-ON` (READY XS, awaits a review batch), one subtask more · after lane w1122d-hmsave 2026-11-22: `RT-FU-A-CONTEXT-FILE-OPENED-FROM-ANOTHER-DEVICE-IS-SAVED-BACK-THROUGH-THIS-ENGINE-BY-HANDLE` closed DONE 3207136fef (`runtime.media.context_file.write`, console tier, no computer reach: SOUL.md or AGENTS.md saved by the handle it was read at, the new handle answered), so its mentions below are history; it wakes Eternia `MC-FU-A-CONTEXT-FILE-OPENED-FROM-ANOTHER-DEVICES-ENGINE-CAN-BE-EDITED-AND-SAVED-BACK-THROUGH-IT`; one subtask fewer · after lane w1122d-hmpath 2026-11-22: `RT-FU-A-LOOK-DEVICE-IS-SENT-THE-PATH-OF-AN-AGENTS-SETTINGS-FILE` closed DONE 4aaa99b7ad (the agent detail verb names no absolute local path to a view-only device or a Look / Run-chats computer; the console keeps them), so its mentions below are history; one subtask fewer · after lane w1122d-hmsafe 2026-11-22: `RT-FU-ANOTHER-DEVICE-SEES-A-SHORT-LIST-OF-SAFE-AGENT-SETTINGS-NEVER-THE-CONFIG-FILE` closed DONE aadf168665 (the agent detail verb carries a `settings` block, model, provider and toolsets, at read tier and Look), so its mentions below are history; it wakes Eternia `MC-FU-ANOTHER-DEVICES-AGENT-SHOWS-ITS-MODEL-PROVIDER-AND-TOOLSETS-WHERE-ITS-SETTINGS-FILE-WAS-LISTED`; filed `RT-FU-A-LOOK-DEVICE-IS-SENT-THE-PATH-OF-AN-AGENTS-SETTINGS-FILE` (READY S, awaits review); one subtask fewer, one more · after lane w1122d-hmpins 2026-11-22: `RT-FU-A-NEW-TOP-LEVEL-SERVE-MANIFEST-KEY-EDITS-ONE-EXPECTATION-NOT-SIX-TESTS` closed DONE cccf3f8073 (the six key-set pins read the expectation file), so its mentions below are history (one subtask fewer); `RT-FU-A-PHONE-AGENTS-FIND-AND-REPLACE-EDIT-SHOWS-NO-VIEW-DIFF` built e6b5f24fd1, LIVE CHECK on the next emulator sitting, so its READY mentions below are history · after review w1122d.4 2026-11-22 (second part): filed and passed `RT-FU-A-PHONE-AGENTS-FIND-AND-REPLACE-EDIT-SHOWS-NO-VIEW-DIFF` (READY S, from lane w1122d-emu's emulator sitting: a phone agent's replace-mode patch answers no diff); to proposed lane H4 w1122d-hmpins in `hm-liveuse`, after `RT-FU-A-NEW-TOP-LEVEL-SERVE-MANIFEST-KEY-EDITS-ONE-EXPECTATION-NOT-SIX-TESTS`; one subtask more than the counts that follow · after review w1122d.4 2026-11-22: passed `RT-FU-A-NEW-TOP-LEVEL-SERVE-MANIFEST-KEY-EDITS-ONE-EXPECTATION-NOT-SIX-TESTS` (READY XS: the six key-set pins read the expectation file's keys; proposed lane H4 w1122d-hmpins in `hm-liveuse`); counts unchanged · after lane w1122d-hmreach 2026-11-22: `RT-FU-A-LOOK-COMPUTER-LISTS-THE-PHONES-EXISTING-CHATS` built 64e7914196 and `RT-FU-A-COMPUTER-SENDS-ONLY-UNDER-ITS-OWN-CHAT-SCOPE` built 9c21ff1c61, both LIVE CHECK on the next emulator sitting (sub-wave C, L7); the stated-reach design fix closed DONE f156e08997 (wakes Eternia `MC-FU-EVERY-CALL-A-COMPUTER-MAKES-TO-A-PHONES-AGENTS-IS-ONE-THE-PHONE-SAYS-IT-ANSWERS`, whose serve rpc manifest mirror is now stale); filed `RT-FU-A-NEW-TOP-LEVEL-SERVE-MANIFEST-KEY-EDITS-ONE-EXPECTATION-NOT-SIX-TESTS` (READY S, awaits review); one subtask fewer, one more · after review w1122d.3 2026-11-22: passed `RT-FU-A-RETIRED-HOLDERS-CHAT-IN-ITS-OWN-PROFILE-STAYS-IN-THE-CHAT-LISTS` (READY S: one fan-out helper in `chat_heads.py` opens retired holders' heads for both chat readers; files disjoint from H1, so its own lane, proposed H3 w1122d-hmretired in `qacopy-hm`); counts unchanged · after review w1122d.2 2026-11-22 (part 2): passed `RT-FU-A-CONTEXT-FILE-OPENED-FROM-ANOTHER-DEVICE-IS-SAVED-BACK-THROUGH-THIS-ENGINE-BY-HANDLE` for when it wakes (stays BLOCKED; the handle is the read digest, writes SOUL.md and AGENTS.md only); counts unchanged · after review w1122d.2 2026-11-22 (part 1): passed `RT-FU-A-COMPUTER-SENDS-ONLY-UNDER-ITS-OWN-CHAT-SCOPE` (READY, security, now M: a Run chats computer can also send with no scope and resolve the owner's turns; the grant row owns the computer's scope, bound at dispatch), lane H1 after the reach refactor; counts unchanged · after review w1122d.1 2026-11-22: passed `RT-FU-A-LOOK-COMPUTER-LISTS-THE-PHONES-EXISTING-CHATS` (READY S, first slice of the design fix, lane H1), the stated-reach design fix (closed DONE f156e08997 by w1122d-hmreach) (READY M, lane H1) and `RT-FU-ANOTHER-DEVICE-SEES-A-SHORT-LIST-OF-SAFE-AGENT-SETTINGS-NEVER-THE-CONFIG-FILE` (READY S, lane H2); filed `RT-FU-A-COMPUTER-SENDS-ONLY-UNDER-ITS-OWN-CHAT-SCOPE` (READY, security, awaits review w1122d.2) and `RT-FU-A-CONTEXT-FILE-OPENED-FROM-ANOTHER-DEVICE-IS-SAVED-BACK-THROUGH-THIS-ENGINE-BY-HANDLE` (BLOCKED on `RT-FU-A-DEVICE-DRIVING-THIS-ENGINE-OPENS-THE-DIFFS-AND-CONTEXT-FILES-ITS-AGENT-WROTE`'s live read); two subtasks more than the counts that follow · after review w1122b.5 2026-11-22: passed `RT-FU-A-COMPUTER-USING-A-PHONES-AGENTS-IS-HANDED-THE-PICTURES-IN-THE-CHATS-IT-MAY-READ` (READY S: chat pictures only, on the look list) and `RT-FU-A-COMPUTER-GIVEN-RUN-CHATS-OPENS-THE-CHAT-IT-STARTED-AND-STARTS-ONE-BY-AGENT` (READY S: on the chat list only, the attach read requiring the computer's own scope), and filed and passed `RT-FU-A-PHONE-CHANGING-A-COMPUTERS-LEVEL-KEEPS-ITS-CREDENTIAL-AND-ITS-ACCEPT` (READY S, from Eternia `MC-FU-A-COMPUTER-LOSES-THE-PHONES-AGENTS-UNTIL-IT-ACCEPTS-AGAIN-AFTER-A-LEVEL-CHANGE`; one subtask more); the three are one hermes lane, in that order · after lane w1122b-hmsplit 2026-11-22: `RT-FU-A-COMPUTER-DRIVING-A-PHONE-READS-THE-PHONES-GENERATED-DOCUMENTS` built c6332a4d2f (reads `runtime.agent.files.virtual` in the look allowlist, writes the new `runtime.agent.files.virtual.write` in no computer allowlist), LIVE CHECK (waits on Eternia `MC-PHONE-FILES-THE-ENGINE-READS-ETERNIAS-VIRTUAL-TREES-BY-ASKING-ETERNIA`'s reverse-route read), so its READY mentions below are history · after lane w1122b-emu2 2026-11-22: closed `RT-FU-A-PHONES-REVOKE-TELLS-THE-COMPUTER-SO-IT-DROPS-ITS-ACCEPT` DONE 41d43752a4 (read live on the emulator: the phone's Off dropped the computer's accept), so its mentions below are history (one subtask fewer) · after lane w1122b-hmfour 2026-11-22 (rows 2-4): `RT-FU-A-PHONES-REVOKE-TELLS-THE-COMPUTER-SO-IT-DROPS-ITS-ACCEPT` built 41d43752a4 and `RT-FU-A-DEVICE-DRIVING-THIS-ENGINE-OPENS-THE-DIFFS-AND-CONTEXT-FILES-ITS-AGENT-WROTE` built f5d28a5ab3, both LIVE CHECK (each waits on its Eternia row's live read), so their READY mentions below are history; `RT-PHONE-FILES-THE-ENGINE-ASKS-THIS-DEVICES-ETERNIA-FOR-A-VIRTUAL-TREE-WITH-NO-TURN` (group phone-harness) built cd23f961b9, LIVE CHECK; filed `RT-FU-A-COMPUTER-DRIVING-A-PHONE-READS-THE-PHONES-GENERATED-DOCUMENTS` (READY S, awaits a review batch; one subtask more) · after lane w1122b-hmfour 2026-11-22: `RT-FU-A-SAVED-FAILED-TURNS-HISTORY-READ-DROPS-THE-STORED-PROVIDER-CODE` closed DONE fd0389c226 (Eternia mirror re-synced; Eternia `MC-FU-A-PROVIDER-THAT-FORBIDS-THIS-SIGN-IN-IS-SHOWN-AS-A-SIGN-IN-TO-REDO` woken for its saved-row live read), so every mention of it below is history (one subtask fewer) · after review w1122b.3 2026-11-22: passed `RT-FU-A-SAVED-FAILED-TURNS-HISTORY-READ-DROPS-THE-STORED-PROVIDER-CODE` (READY, XS), `RT-FU-A-PHONES-REVOKE-TELLS-THE-COMPUTER-SO-IT-DROPS-ITS-ACCEPT` (READY, S; the offline retry triaged out) and `RT-FU-A-DEVICE-DRIVING-THIS-ENGINE-OPENS-THE-DIFFS-AND-CONTEXT-FILES-ITS-AGENT-WROTE` (READY, M; `config.yaml` held back until the owner answers); the last two (filed by w1122b-emu and w1122b-agentfiles) were never counted here: two subtasks more than the counts that follow; the two mentions of Eternia's Qwen sign-in name row (closed DONE c675c5d0cd0) now name it in words; `RT-PHONE-FILES-THE-ENGINE-ASKS-THIS-DEVICES-ETERNIA-FOR-A-VIRTUAL-TREE-WITH-NO-TURN` (passed, phone-harness) is not counted here · after lane w1122b-refusal2 2026-11-22: `RT-FU-A-SEAT-MOVED-TO-A-COPY-IS-ANNOUNCED-UNDER-THE-COPY-AT-ONCE` closed DONE 43903e8528 (read live: the seat is listed under the copy right after Make my own copy), so every mention of it below is history (one subtask fewer); filed `RT-FU-A-SAVED-FAILED-TURNS-HISTORY-READ-DROPS-THE-STORED-PROVIDER-CODE` (READY, awaits a review batch; the history read drops the `provider_code` ee150f7b7e stores; Eternia `MC-FU-A-PROVIDER-THAT-FORBIDS-THIS-SIGN-IN-IS-SHOWN-AS-A-SIGN-IN-TO-REDO` waits on it; one subtask more) · after lane w1122b-hmseat 2026-11-22: closed `RT-FU-A-FAILED-TURNS-SAVED-ERROR-CARD-DROPS-THE-PROVIDERS-OWN-REFUSAL-CODE` DONE ee150f7b7e (a saved failed turn's `error_surface` carries `provider_code`; Eternia `MC-FU-A-PROVIDER-THAT-FORBIDS-THIS-SIGN-IN-IS-SHOWN-AS-A-SIGN-IN-TO-REDO` woken), so every mention of it below is history and open is now 7 subtasks; the uncounted `RT-FU-A-SEAT-MOVED-TO-A-COPY-IS-ANNOUNCED-UNDER-THE-COPY-AT-ONCE` is built (43903e8528) and now LIVE CHECK · after review w1122b.2 2026-11-22: passed `RT-FU-A-FAILED-TURNS-SAVED-ERROR-CARD-DROPS-THE-PROVIDERS-OWN-REFUSAL-CODE` (READY, filed by w1122b-refusal; Eternia `MC-FU-A-PROVIDER-THAT-FORBIDS-THIS-SIGN-IN-IS-SHOWN-AS-A-SIGN-IN-TO-REDO` waits on it), one subtask more; `RT-FU-AN-AGENT-PLACED-NOWHERE-TELLS-ETERNIA-IT-SHIPS-WITH-ETERNIA-OR-WHAT-IT-IS-BASED-ON` (filed by w1122b-agentsD, passed by review w1122b.1) closed DONE b0394fbb6b (w1122b-hmorigin) and was never counted here; the copy rows `RT-FU-CREATE-INDEPENDENT-COPY-LEAVES-AN-INSTANCE-PLACED-NOWHERE` and `RT-FU-A-NEW-AGENT-MADE-WITH-NO-WORKSPACE-HAS-NO-INSTANCE-UNTIL-IT-IS-PLACED` (DONE eb70a3779c), the second-copy row `RT-FU-AN-ETERNIA-PRESS-AFTER-A-CHAT-TURN-IS-JUDGED-AS-THAT-CHATS-AGENT` (DONE 220ed9afac) and the refusal-code row `RT-FU-A-PROVIDERS-OWN-REFUSAL-CODE-INSIDE-ITS-ERROR-DETAILS-IS-DROPPED` (DONE 9ef9e164fa) are closed, so every mention of them below, the "Open subtasks now 9" list included, is history; `RT-FU-A-SEAT-MOVED-TO-A-COPY-IS-ANNOUNCED-UNDER-THE-COPY-AT-ONCE` and `RT-FU-A-CHAT-MOVED-ONTO-AN-INSTANCE-LEAVES-NO-EMPTY-CHAT-BEHIND` serve Eternia `TASK-BUNDLED-AGENTS-STAY-ONE-AGENT` and are not counted here; open now, 8 subtasks: `RT-FU-A-FAILED-TURNS-SAVED-ERROR-CARD-DROPS-THE-PROVIDERS-OWN-REFUSAL-CODE` (READY), `RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH` (READY, owner GitHub step), `RT-FU-A-PLACED-AGENTS-LENS-TRIGGER-AND-HARNESS-QUERY-ARE-READ-LIVE-IN-ETERNIA` (LIVE CHECK), `RT-FU-A-PHONE-SERVE-STARTS-NO-WORK-GIT-OR-MESSAGING-STEP-ITS-PROFILE-SWITCHES-OFF` (LIVE CHECK, handed off by w1122b-emu after its emulator read), `RT-FU-RIPGREPS-MATCHER-LOADS-ON-A-PHYSICAL-ANDROID-PHONE` (owner sitting), and DEFERRED `RT-FU-AN-ANDROID-PHONE-WHOSE-MATCHER-DOES-NOT-LOAD-STILL-SEARCHES-WITH-THE-REGEX-PACKAGE`, `RT-SCHEDULE-SYNC-AND-KNOB-2` and `RT-MESSAGING-DISCORD-THROUGH-UPSTREAM-CONNECTOR` · handoff 2026-11-22 (w1122b-rulings): owner said "yes go as reccomended" to w1122b owner list item 5, option (a) — moved to Eternia `TASK-MISSION-CONTROL-ON-MAC`, statuses kept: `RT-PHONE-REGEX-SEARCH-SHIPS-ON-IPHONE` and its waiter `RT-PHONE-FILE-TOOLS-TAKE-THE-SAME-ARGUMENTS-AS-ON-DESKTOP-WITH-RIPGREPS-ENGINE-IN-PROCESS`; two subtasks fewer than the counts on this line · after review w1118a.92 2026-11-22: passed the device read `RT-FU-A-PHONE-SERVE-STARTS-NO-WORK-GIT-OR-MESSAGING-STEP-ITS-PROFILE-SWITCHES-OFF` and the QA-copy read `RT-FU-A-PLACED-AGENTS-LENS-TRIGGER-AND-HARNESS-QUERY-ARE-READ-LIVE-IN-ETERNIA` (both LIVE CHECK); filed `RT-FU-CREATE-INDEPENDENT-COPY-LEAVES-AN-INSTANCE-PLACED-NOWHERE` (READY, S, moved from Eternia) · after lane w1118a-helperappr 2026-11-22: closed `RT-FU-A-DISPATCHED-HELPERS-APPROVAL-EXPIRES-UNSEEN-IN-60-SECONDS` DONE 626b56a694 (archived; landed 9589e9ab15: a dispatched helper's approvals follow its root lead's policy, no expiry on a person-wait, read live on Linux) and filed Eternia `QA-FU-THE-MODEL-FIXTURE-RUNS-A-DIRECTIVE-QUOTED-IN-A-HELPERS-DELIVERED-REPLY` (seen live); one subtask fewer than the counts that follow · after lane w1118a-gates 2026-11-22: closed the class row `RT-FU-A-PHONE-RUNS-A-FEATURE-ONLY-WHEN-ITS-PROFILE-SWITCHES-IT-ON` DONE 21e02913fa (archived; every feature gate over a switched-off module asks `module_presence.runs_here`) and filed `RT-FU-A-PHONE-SERVE-STARTS-NO-WORK-GIT-OR-MESSAGING-STEP-ITS-PROFILE-SWITCHES-OFF` (LIVE CHECK, the device read, awaiting review); no change to the counts that follow · after lane w1118a-phfiles 2026-11-22: closed `RT-FU-THE-PHONE-GATE-JUDGES-THE-CODE-BEHIND-A-PHONE-AGENTS-FILE-TOOLS` DONE 3bfe7ac796 and `RT-FU-A-PHONE-NEVER-ASKS-THE-GIT-PROGRAM-TO-CHECK-A-PROJECT-BRAINS-REMOTE` DONE 8b2479b1c3 (both archived; the first woke `RT-FU-A-REGEX-SEARCH-ON-THE-ANDROID-EMULATOR-RUNS-THE-SHIPPED-MATCHER` to READY), and filed the class row `RT-FU-A-PHONE-RUNS-A-FEATURE-ONLY-WHEN-ITS-PROFILE-SWITCHES-IT-ON` (READY, awaiting review); no change to the counts that follow · after lane w1118a-regex 2026-11-21: closed `RT-PHONE-REGEX-SEARCH-SHIPS-ON-ANDROID` DONE 8bfedd71b4 (archived) and filed `RT-FU-A-REGEX-SEARCH-ON-THE-ANDROID-EMULATOR-RUNS-THE-SHIPPED-MATCHER` (BLOCKED on `RT-FU-THE-PHONE-GATE-JUDGES-THE-CODE-BEHIND-A-PHONE-AGENTS-FILE-TOOLS`) and `RT-FU-AN-ANDROID-PHONE-WHOSE-MATCHER-DOES-NOT-LOAD-STILL-SEARCHES-WITH-THE-REGEX-PACKAGE` (NEEDS PLAN), both awaiting review; no change to the counts that follow · after review w1118a.88 2026-11-21: filed and passed the hermes half of Eternia `MC-FU-A-RETIRED-AGENTS-SAVED-CHAT-REOPENS-FROM-THE-AI-CHAT-HISTORY`, closed DONE c6450855be 2026-11-21 by w1118a-pairs (archived); no change to the counts that follow · task: runtime-followups · after review w1118a.87 2026-11-21: passed the regex plan's three build rows (the Android one, closed DONE 8bfedd71b4 2026-11-21 by w1118a-regex, archived; `RT-PHONE-REGEX-SEARCH-SHIPS-ON-IPHONE`, filed by w1118a-rgplan, not yet counted here; the third, the native matcher, closed DONE 8e59cd8580 2026-11-21 by w1118a-rgA, archived, and filed `RT-FU-THE-PHONE-GATE-JUDGES-THE-CODE-BEHIND-A-PHONE-AGENTS-FILE-TOOLS`, not yet counted here); three subtasks more than the counts that follow · after review w1118a.86 2026-11-21: passed and split `RT-PHONE-FILE-TOOLS-TAKE-THE-SAME-ARGUMENTS-AS-ON-DESKTOP-WITH-RIPGREPS-ENGINE-IN-PROCESS` (filed by w1118a-coord on the owner's ruling, not yet counted here) into `RT-PHONE-FILE-TOOLS-ACCEPT-EVERY-DESKTOP-ARGUMENT` (READY, M, ships first) and itself (NEEDS PLAN, L: the in-process regex engine); two subtasks more than the counts that follow · after review w1118a.85 2026-11-21: passed `RT-FU-A-HIDDEN-COPY-IS-IN-LIVE-USE-WHEN-IT-HOLDS-A-LIVE-CHAT-NOT-BY-A-14-DAY-WINDOW` (filed by w1118a-coord on the owner's ruling, not yet counted here; done-when corrected: the cleanup tests the chat pointer apart from the move ledger's saved chats); one subtask more than the counts that follow · after review w1118a.84 2026-11-21: passed `RT-FU-A-NEW-AGENT-MADE-WITH-NO-WORKSPACE-HAS-NO-INSTANCE-UNTIL-IT-IS-PLACED`, `RT-FU-A-CHAT-OPENED-ON-AN-AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW` and `RT-FU-THE-LAST-READERS-THAT-GUESS-AN-AGENTS-HIDDEN-COPY-NAME-ASK-FOR-ITS-PLACED-INSTANCE` (filed by w1118a-mint, not yet counted here; they start after w1118a-mint's two TAKEN rows land), passed `RT-FU-A-BUNDLED-INSTALLS-SWITCHES-READ-OUTSIDE-THE-READ-SEAM-HOLD-TOO` narrowed to its one live guess (already counted by w1118a-overlay), filed `RT-FU-A-VIEW-ONLY-DEVICE-CANNOT-READ-AN-AGENTS-PROJECT-FILES` (READY XS, security: a view-only device reads an agent's project files); four subtasks more than the counts that follow · after review w1118a.83 2026-11-21: passed `RT-FU-A-BUNDLED-AGENT-CANNOT-START-A-LOCAL-MCP-SERVER-BY-WRITING-ANOTHER-PROFILES-CONFIG` (READY, urgent, filed by w1118a-bundle and not yet counted here: confirmed in code; fork seam the eternia-harness `pre_tool_call` hook); `RT-FU-A-BUNDLED-DESKTOP-WRITES-ITS-PROFILE-SWITCHES-TO-ITS-CONFIG` stays DECISION with its question re-asked plainly; `RT-FU-A-BUNDLED-AGENT-PROFILE-TURNS-ON-LOCAL-MCP-SERVERS-ONLY-WITH-AN-APPROVAL` closed DONE da76b6b947 meanwhile; one subtask more than the counts that follow · after review w1118a.82 2026-11-21: passed `RT-FU-A-CHAT-WITH-AN-AGENT-ON-ITS-OWN-PROFILE-RUNS-WHEN-IT-IS-THE-FIRST-TURN-AFTER-HERMES-STARTS` (READY, now XS: its fix landed in 901df41f03 under the pydantic row; a Linux live read is left) and `RT-FU-A-CHAT-WHOSE-FIRST-TURNS-FAILED-SENDS-THE-AGENTS-FULL-PROMPT-AFTERWARDS` (READY; its own root, not folded); passed as DECISIONs, questions kept, `RT-FU-A-BUNDLED-DESKTOP-WRITES-ITS-PROFILE-SWITCHES-TO-ITS-CONFIG` and `RT-FU-A-BUNDLED-AGENT-PROFILE-TURNS-ON-LOCAL-MCP-SERVERS-ONLY-WITH-AN-APPROVAL` (filed by w1118a-switch, not yet counted here); two subtasks more than the counts that follow · after review w1118a.80 2026-11-21: passed `RT-FU-A-SWITCHED-OFF-PROVIDER-STAYS-OUT-OF-THE-PROVIDER-LISTS-SIGN-INS` (READY, already counted by w1118a-e1), `RT-FU-A-PHONE-AGENT-WITH-ITS-OWN-PROFILE-SENDS-WITHOUT-PYDANTIC` (filed by w1121-hpc and not yet counted here; since closed DONE 901df41f03, read live on the owner's phone) and the corrected design on `RT-FU-A-SAVED-PROFILE-CONVERSATION-OUTSIDE-A-GROUP-IS-KEPT-BUT-NEVER-BECOMES-AN-AGENTS-CHAT` (BLOCKED on the Windows census); filed `RT-FU-A-BUNDLED-INSTALLS-SWITCHES-HOLD-ON-EVERY-PROFILE` (READY, awaits a review batch: the root flaw under the pydantic row); two subtasks more than the counts that follow · after review w1118a.79 2026-11-21: `RT-FU-A-SAVED-PROFILE-CONVERSATION-OUTSIDE-A-GROUP-IS-KEPT-BUT-NEVER-BECOMES-AN-AGENTS-CHAT` and `RT-FU-AN-AGENT-ROOMS-LAUNCHER-REQUESTS-HAVE-NO-TEST` (filed by w1118a-retireconv, not yet counted here) passed and stay READY (their source, `RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT`, closed DONE e0b7134111); two subtasks more than the counts that follow · after w1121-hdm 2026-11-21: filed and closed DONE `RT-FU-A-PHONE-SIGNED-IN-BEFORE-AN-UPGRADE-GETS-A-DEFAULT-MODEL-TOO` bd26283c77 (the upgrade edge of `RT-FU-A-PHONE-SIGNED-IN-TO-ONE-PROVIDER-GIVES-ITS-AGENTS-NO-MODEL`: serve start reconciles the default model of an install already signed in to exactly one provider), so its mention here is history; no new rows; counts unchanged · after w1118a-sw74-c 2026-11-21: filed `RT-FU-A-PHONE-SIGNED-IN-TO-ONE-PROVIDER-GIVES-ITS-AGENTS-NO-MODEL` (from Eternia `MC-PHONE-NEW-CHAT-STARTS-WITH-NO-MODEL`, which closed REFUTED onto it, so that mention is history; read in code, awaits a review batch); one subtask more than the counts that follow · after w1118a-sw73-mc 2026-11-21: filed `RT-FU-A-REALM-PULL-PREVIEW-COUNTS-THE-REALM-MANIFEST-AS-AN-ARTIFACT` (closed DONE ef51796310 by w1118a-sw74-hm 2026-11-21, so its mention here is history); Eternia `MC-FU-A-REALM-UPDATE-BANNER-NAMES-WHAT-A-PULL-WOULD-CHANGE` closed DONE e4b8385af63 (Eternia main 469b2934c6a), so its mention below is history · after w1118a-sw69-doors 2026-11-21: closed DONE `RT-FU-THE-FORK-PLUGINS-REACH-HERMES-CORE-ONLY-THROUGH-ITS-PUBLIC-DOORS` 8c3eaadc90 (upstream's boundary lint and the import-layers gate green on main with neither baseline raised: the fork plugins import the runtime only through published doors `agent_runtime/plugin_doors/`, serve_lane builds Telegram through `platform_registry`, the usage-fetcher set lives in the fork; plan docs/agent-runtime-harness/planned/fork-plugins-public-doors-2026-11-21.md; the merged `RT-FU-THE-USAGE-READ-FAILED-REASON-READS-A-PRIVATE-UPSTREAM-TABLE` is delivered by it and is left for the coordinator's owner close); no new rows; one subtask fewer than the counts that follow · after w1118a-hrt7 2026-11-20: closed DONE `RT-FU-A-REPLY-HERMES-STOPPED-AT-ITS-CONTINUATION-LIMIT-IS-MARKED-CUT-OFF-ON-ITS-TURN` a7eefb9362 (D2: typed `cut_off: "continuation_limit"` on the terminal frame, the turn record and the agent reply row on reload; read live on the Eternia model fixture's `[[qa:cut_off …]]` through the real chat door; Eternia's half, Eternia `MC-FU-A-REPLY-CUT-OFF-AFTER-ITS-CONTINUATIONS-SAYS-NOTHING-OF-IT`, re-vendors `tests/fixtures/reply_cut_off_v1.json`) and `RT-FU-A-QA-COPYS-QWEN-AND-COPILOT-SIGN-INS-COME-FROM-THIS-COMPUTERS-OWN-CLI-LOGINS` ed528b98c9 (D3: one per-provider `BORROWED_LOGINS` table; the Qwen seam sits on the CLI file's one reader, not the seed, RULED on the commit: the seed-only seam left the runtime rung reading and refreshing the owner's `~/.qwen`), both landed a7eefb9362; filed `RT-FU-A-QA-COPY-WITH-THE-COPILOT-PLUGIN-STILL-OFFERS-COPILOT-ACP-MODELS-ON-ITS-CLI-LOGIN` (read in code, awaits a review batch); two subtasks fewer and one more than the counts that follow · after w1118a-hrt5 2026-11-20: closed DONE `RT-FU-AN-AGENTS-TERMINAL-REALM-SYNC-REVERT-ARCHIVES-AGENTS-WITH-NO-COORDINATOR-REVIEW` 0e81629994 (D8: one removal review in `chat_coordinator`, called by office actor-remove and realm sync revert), `RT-FU-AN-AGENTS-THREAD-READ-OF-AN-AT-HANDLE-MISSES-THAT-AGENTS-THREAD` 4a44b2a9c7 (D9: every agent_chat door forwards `lane._instance_handle`'s one value) and `RT-FU-A-BUILT-IN-SKILL-THE-TEAM-CARRIES-AT-ANOTHER-HERMES-VERSION-IS-HELD-ON-PULL` 29a5e20e09 (D10: one shipped-copy predicate for drift, publish and pull), all landed 90e53f546a and read live on Linux, account C lane namespace (own HRT5 Realm with a file:// team remote); no new rows; three subtasks fewer than the counts that follow · after w1118a-hstream 2026-11-20: closed DONE `RT-FU-ADDING-AN-AGENT-SENDS-EVERY-OPEN-ETERNIA-A-FULL-REFRESH` 3241576394 (landed b2d5996941; D2: `persona.updated` rides beside a new `persona` patch and is covered only for a client declaring `persona`; the stream golden generator runs clean and the goldens are regenerated, carrying hrt3's owed `events[]`; read live on Linux, account C: a declaring subscriber read two patch frames per add and no core; Eternia's own copy still takes one core per add until its `persona` fold and the goldens' re-vendor land, handed to the coordinator for an Eternia lane); one subtask fewer than the counts that follow · after w1118a-hrt4 2026-11-20: closed DONE `RT-FU-A-HERMES-UPDATE-MAKES-EVERY-REALM-ASK-TO-PUBLISH-ITS-BUILT-IN-SKILL` 1d0b69ad73 (landed 572ed14b60; review w1118a.63 D5 (a): a built-in skill equal to this install's shipped copy is never drift and never published, read live on Linux, account C's own realm with a file:// team remote); handed `RT-FU-A-TIMED-OUT-TERMINAL-COMMAND-KEEPS-RUNNING-ON-WINDOWS` to the Windows box (REQUIRES windows: its check passes on Linux and is pinned, 895c398cce; the Windows read is on Eternia QA-WINDOWS-LIVE-READS-OWED-1); filed `RT-FU-A-BUILT-IN-SKILL-THE-TEAM-CARRIES-AT-ANOTHER-HERMES-VERSION-IS-HELD-ON-PULL` (seen live; since closed DONE 29a5e20e09 by w1118a-hrt5); one subtask fewer and one more than the counts that follow · after w1118a-hsec2 2026-11-20: closed DONE `RT-FU-AN-AGENTS-TERMINAL-OFFICE-REMOVE-SKIPS-THE-COORDINATOR-REVIEW` 01b3649916 (landed 9d796bbb98; an agent's terminal office actor-remove, --local-only included, goes through the one coordinator review; read live on Linux, account C), filed `RT-FU-AN-AGENTS-TERMINAL-REALM-SYNC-REVERT-ARCHIVES-AGENTS-WITH-NO-COORDINATOR-REVIEW` and `RT-FU-AN-AGENTS-THREAD-READ-OF-AN-AT-HANDLE-MISSES-THAT-AGENTS-THREAD` (read in code; both since closed DONE by w1118a-hrt5); one subtask fewer and two more than the counts that follow · after w1118a-hrt3 2026-11-20: closed DONE `RT-ANOTHER-REMOVAL-REACHES-ETERNIA-ONLY-WHEN-ITS-BATCH-FALLS-BACK` 63d2ed994c (D2 (a): a patch frame carries its batch's covered domain events as `events[]`, read live on Linux, account C — an agent's terminal removal rode a patch frame and Eternia's banner said who removed it; Eternia `MC-THE-ACTIVITY-LOG-SAYS-WHO-REMOVED-AN-AGENT` waited on it, since closed DONE 546219f4990) and `RT-FU-THE-DOCTOR-STILL-CALLS-AN-UNSEATED-AGENT-A-DESIGNED-ROSTER-ONLY-ROW` ba0cb6b927 (the doctor names `persona seat-unseated`, and `office actor-restore` for a deleted desk), landed 70ef963fbf; two subtasks fewer than the counts that follow · after w1118a-hsec 2026-11-20: closed DONE `RT-AN-AGENT-THAT-ADDS-INSTANCES-FROM-ITS-TERMINAL-SKIPS-ITS-SPAWN-BUDGET` 7d350bdaa9 (landed 8df9a730d4; review w1118a.62 D1 (a): every CLI coordinator door reads the asker from the terminal's session and the scope only from the store, the five argv scope flags deleted; read live on Linux, account C), filed `RT-FU-AN-AGENTS-TERMINAL-OFFICE-REMOVE-SKIPS-THE-COORDINATOR-REVIEW` (read in code; waits for a review batch); one subtask fewer and one more than the counts that follow · after w1118a-hrt2 2026-11-20: closed DONE d93b842da9 (landed f350c45d7a) Eternia's idle-instance read (`runtime.agent.idle_instances`, a shim over `staff.idle_instances`; review w1118a.53 D8 — Eternia `MC-A-NEW-CHAT-PICKS-THE-IDLE-INSTANCE-THE-RUNTIME-NAMES` was then unblocked, since closed DONE 87a0785a195), an agent's terminal removal recorded as that agent (D7 (a): the terminal carries `HERMES_SESSION_ID`; `request_actor` reads the session first, `--requested-by` never overrides it) and the shipped lead's add-instance refusal naming autonomy and `agent_runtime.coordinator_permissions.max_spawns` (RULED (b); also fixed a double-counted spawn budget), all read live on Linux, account C; filed `RT-AN-AGENT-THAT-ADDS-INSTANCES-FROM-ITS-TERMINAL-SKIPS-ITS-SPAWN-BUDGET` (seen live); three subtasks fewer and one more than the counts that follow · after w1118a-hrun 2026-11-20: closed DONE `RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE` f2f183a6db (review w1118a.58 D2: ended chat turns, requests, delegations and background terminals stay listed 30 min with outcome and finished_at, never a Stop; one policy, `running_work/ended.py`), `RT-FU-AN-AGENT-REQUESTS-OWN-TURN-NAMES-ITS-REQUEST` f2f183a6db (D3: the turn a request starts carries `parent_work_id`), `RT-FU-A-STOPPED-REQUESTS-RESULT-NAMES-NO-AGENT` def8927d28 (D5: the delivery marker names the target with no thread) and `RT-FU-A-QUEUED-MESSAGE-RUN-AFTER-A-RESTART-IS-ANSWERED-AS-ITSELF` 1d5de4ce1a (D9: the fork boot sweep closes the cut-off turn's transcript, unanswered tool calls included; upstream's repair untouched), all read live in Eternia on Linux, account C, with the Eternia half 59305679505 and 974c22f392a; filed `RT-FU-A-STOPPED-REQUESTS-TURN-STAYS-RUNNING-AFTER-STOP` (seen) and `RT-FU-AN-AGENTS-FIRST-CHAT-IS-WRITTEN-TO-THE-SHARED-STORE-NOT-ITS-OWN` (seen on disk; Eternia D6 moved here), both reviewed w1118a.59; four subtasks fewer and two more than the counts that follow · after w1118a-hwin 2026-11-20: closed DONE `RT-FU-WINDOWS-REQUEST-CHILD-ENDS-WITH-ITS-SERVES-OWN-JOB` fee580c6ca (review w1118a.57 D10: a Windows request child breaks away from the serve's job through one helper, `_subprocess_compat.popen_breaking_away`; pinned on Linux, the Windows read is on Eternia `QA-WINDOWS-LIVE-READS-OWED-1`) and `RT-FU-ADD-INSTANCE-CLI-REFUSALS-CONTRADICT-EACH-OTHER` 89d8b736a5 (D13: both --add-instance doors mint a missing placement id; read live), closed REFUTED `RT-FU-A-MESSAGE-QUEUED-BEHIND-A-BUSY-CHAT-RUNS-AFTER-A-SERVE-RESTART` fee580c6ca (D11: reproduced live, the queued send ran on the next serve); filed `RT-FU-DASHBOARD-GATEWAY-BUTTONS-SPAWN-THROUGH-THE-ONE-WINDOWS-BREAKAWAY-RULE` (read in code) and `RT-FU-A-QUEUED-MESSAGE-RUN-AFTER-A-RESTART-IS-ANSWERED-AS-ITSELF` (seen), both waiting for a review batch; three subtasks fewer and two more than the counts that follow · after w1118a-hfu3 (2) 2026-11-20: closed DONE `RT-A-DUPLICATE-YOU-MADE-MAY-ALSO-BE-LISTED-AS-A-PROFILE-TEMPLATE` 7fc184a5f2 (review w1118a.53 D10: one check, `persona_lifecycle.is_agent_copy`, serves the template skip and the copy delete; read live in Eternia on Linux, account C: Presets 2 with a duplicate made, which Delete agent then removed); one subtask fewer than the counts that follow · after w1118a-hfu3 2026-11-19: closed DONE `RT-A-COPYS-OWN-PROFILE-IS-LISTED-AS-A-PROFILE-TEMPLATE` 5fa36a548f (an independent copy's own profile is no profile template, judged by the persona record; read live in Eternia on Linux, account C: Presets 2 before and 2 with a copy made, Roster and Local 3; wakes Eternia `MC-A-COPY-IS-COUNTED-UNDER-PRESETS`, closed DONE with it) and `RT-MESSAGING-TESTS-LEAVE-SERVE-AND-SIGNAL-THREADS-RUNNING` 4260057ce0 (a drained serve joins its settle pusher, delivery drain and queued-send dispatcher, the upstream adapter shim shuts its loop's default executor down, a conftest stops the build sweep; `tests/agent_runtime/messaging/` sealed); filed `RT-A-DUPLICATE-YOU-MADE-MAY-ALSO-BE-LISTED-AS-A-PROFILE-TEMPLATE` (read in code; waits for a review batch); one subtask fewer than the counts that follow · after w1118a-hgroup 2026-11-19: closed DONE `RT-GROUP-CHAT-OF-AGENTS-WITH-THEIR-OWN-PROFILE-REFUSES-EVERY-TURN` 168017b784 (a group chat of agents that each have their own profile answers every member's turn; read live through a real `harness serve` and in Eternia on Linux) and `RT-ETERNIA-SHOWS-A-SETTING-WRITTEN-IN-THE-WRONG-CONFIG-FILE` (read live in Eternia's tool console: row, summary and fix); two subtasks fewer than the counts that follow · review w1118a.51 2026-11-19: passed `RT-TELEGRAM-STAND-IN-TESTS-LEAVE-THE-GATEWAY-STATUS-THREAD-RUNNING` (D12, fork fixture) and `RT-A-BOARD-CLOSE-IN-THE-LAUNCHER-OR-BACKEND-BRAIN-NEVER-ARCHIVES-ITS-TASK` (D14, not an edge: the owner's board path), both READY; closed `RT-TWO-PLACEMENTS-AT-ONCE-CAN-GIVE-ONE-AGENT-THE-SAME-NUMBER` (D10) and `RT-AN-AGENTS-DONE-UNDER-A-PARKED-TASK-CLOSES-WHERE-A-LANES-CLOSE-IS-REFUSED` (D13) as edge cases and `RT-OWNERS-OLD-NEKO-MEMORY-STAYS-IN-THE-TEAM-REPO` (D11) on the ruling; three subtasks fewer than the counts that follow · after w1118a-hwork 2026-11-19: closed DONE `RT-A-ROW-CLOSED-FROM-THE-BOARD-LEAVES-ITS-TASK-AND-WAITING-ROWS-AS-THEY-WERE` 92d350be97 (a close from Eternia's board, an agent's done and the engine's done now wake the rows waiting on the row and step its task, as a lane's close does; read live on Linux through a real `harness serve` on a sandbox brain: the owner's close woke the waiting subtask and turned the task READY, the agent's done of the last subtask archived the task) and filed `RT-AN-AGENTS-DONE-UNDER-A-PARKED-TASK-CLOSES-WHERE-A-LANES-CLOSE-IS-REFUSED` and `RT-A-BOARD-CLOSE-IN-THE-LAUNCHER-OR-BACKEND-BRAIN-NEVER-ARCHIVES-ITS-TASK` (read in code; edges; wait for a review batch); one subtask more than the counts that follow · after w1118a-hfu2 2026-11-19: closed DONE `RT-A-BOARD-CLOSE-IN-THE-LAUNCHER-OR-BACKEND-BRAIN-NEVER-ARCHIVES-ITS-TASK` fcdb0a5818 (a close from Eternia's board in a launcher- or backend-brain slot reads hermes's brain beside the checkout and archives the task when its last subtask closes; read live on Linux through a real `harness serve` on a sandbox launcher-brain slot: the owner's close of the last subtask archived the task, and with hermes's brain absent it stayed open) and `RT-TELEGRAM-STAND-IN-TESTS-LEAVE-THE-GATEWAY-STATUS-THREAD-RUNNING` c0718e44de (a messaging-folder fixture writes runtime status with no thread); filed `RT-MESSAGING-TESTS-LEAVE-SERVE-AND-SIGNAL-THREADS-RUNNING` (seen; waits for a review batch); one subtask fewer than the counts that follow · after w1118a-hfu 2026-11-19: closed DONE `RT-DUPLICATING-AN-AGENT-WITH-NO-PROFILE-GIVES-A-COPY-WITH-NO-MODEL` f16d71a002 (a duplicate of an agent on the main profile keeps the head home's model and none of its files; read live on Linux through a real `harness serve`: the copy's one real turn reached the source's endpoint) and `RT-MESSAGING-LIVE-CHECK-STAND-IN-RUN-NEEDS-A-HAND-WRITTEN-DRIVER` 3c21e4805c (the suite runs the Telegram live check against the stand-in); filed `RT-TELEGRAM-STAND-IN-TESTS-LEAVE-THE-GATEWAY-STATUS-THREAD-RUNNING` (seen; waits for a review batch); one subtask fewer than the counts that follow · review w1118a.50 filed and passed `RT-A-TEAM-PULL-PUTS-BACK-A-WORKSPACE-OR-REALM-CHANGED-HERE` from Eternia's sync-pull rename row (since closed DONE 7d5ba827252) (READY, D7: the workspace and realm records' pull merges against a baseline); one subtask more than the counts that follow · review w1118a.48 passed hknobs' `RT-GROUP-CHAT-OF-AGENTS-WITH-THEIR-OWN-PROFILE-REFUSES-EVERY-TURN` and `RT-ETERNIA-SHOWS-A-SETTING-WRITTEN-IN-THE-WRONG-CONFIG-FILE` (READY; D5: the second is a read the first's lane makes), hendpoint's `RT-DUPLICATING-AN-AGENT-WITH-NO-PROFILE-GIVES-A-COPY-WITH-NO-MODEL` (READY, D6; since closed DONE f16d71a002) and htele's `RT-MESSAGING-LIVE-CHECK-STAND-IN-RUN-NEEDS-A-HAND-WRITTEN-DRIVER` (READY, D8; since closed DONE 3c21e4805c), filed and passed `RT-A-ROW-CLOSED-FROM-THE-BOARD-LEAVES-ITS-TASK-AND-WAITING-ROWS-AS-THEY-WERE` from Eternia `MC-SUBTASK-HOLD-TO-ARCHIVE` (READY, D1b; Eternia's row since closed DONE 8810835e31f), and closed hdelete's `RT-A-COPY-DUPLICATED-BEFORE-THE-DELETE-DOOR-KEEPS-ITS-PROFILE` as an edge case (D7, on Eternia's sweep list); net unchanged against the counts that follow · after w1118a-hdelete 2026-11-19: closed DONE `RT-AN-INDEPENDENT-COPY-CANNOT-BE-DELETED` a2555090c4 (`runtime.agent.delete` deletes a copy you made in one step; read live on Linux through a real `harness serve`: after a retire the directory already drops the instance but the roster keeps the copy, after the delete neither lists it; wakes Eternia `MC-RETIRED-COPY-STAYS-IN-THE-AGENT-LIST`) and filed `RT-A-COPY-DUPLICATED-BEFORE-THE-DELETE-DOOR-KEEPS-ITS-PROFILE` (read in code; an edge; waits for a review batch); net subtask count unchanged · after w1118a-hendpoint 2026-11-19: closed DONE `RT-AGENT-COPY-DROPS-ITS-SOURCES-MODEL-ENDPOINT` 57facbaba6 (a copy and a duplicate keep the source's model endpoint and no credential; read live on Linux: a fresh copy of Base answered its first message; wakes Eternia `MC-NEW-COPY-CANNOT-ANSWER-ITS-FIRST-MESSAGE`) and filed `RT-DUPLICATING-AN-AGENT-WITH-NO-PROFILE-GIVES-A-COPY-WITH-NO-MODEL` (seen in a unit test; since closed DONE f16d71a002); no net change in subtask count · review w1118a.47 filed and passed `RT-AN-INDEPENDENT-COPY-CANNOT-BE-DELETED` from Eternia `MC-RETIRED-COPY-STAYS-IN-THE-AGENT-LIST` (READY, D5: one door deletes an independent copy; Eternia's row waits on it); one subtask more than the counts that follow · review w1118a.46 passed hphantom's `RT-A-CHAT-LANE-SETTING-IN-A-PROFILE-CONFIG-DOES-NOTHING-AND-SAYS-NOTHING` (READY, D3: one list of root-only keys, one typed issue per profile copy) and bundled-facts' `RT-GROUP-CHAT-NEVER-FINISHES-ENDING-AFTER-ITS-PROCESS-STOPPED-MID-TURN` (READY, D9: premise first through a real serve restart), and filed and passed `RT-AGENT-COPY-DROPS-ITS-SOURCES-MODEL-ENDPOINT` from Eternia `MC-NEW-COPY-CANNOT-ANSWER-ITS-FIRST-MESSAGE` (READY, D2: a copy carries its source's model endpoint, never a credential); one subtask more than the counts that follow · after w1118a-hknobs 2026-11-19: closed DONE `RT-A-CHAT-LANE-SETTING-IN-A-PROFILE-CONFIG-DOES-NOTHING-AND-SAYS-NOTHING` 16f69d75f9 (a profile-config copy of a root-only setting is one typed issue on the agent's declaration naming the root; read live on Linux through a real `harness serve`) and REFUTED `RT-GROUP-CHAT-NEVER-FINISHES-ENDING-AFTER-ITS-PROCESS-STOPPED-MID-TURN` (a real serve restart, SIGTERM or SIGKILL, ends the room); filed `RT-GROUP-CHAT-OF-AGENTS-WITH-THEIR-OWN-PROFILE-REFUSES-EVERY-TURN` (seen) and `RT-ETERNIA-SHOWS-A-SETTING-WRITTEN-IN-THE-WRONG-CONFIG-FILE` (live check), both waiting for a review batch; net subtask count unchanged · after w1118a-hphantom 2026-11-19: closed DONE `RT-AN-AGENT-SETTING-IN-CONFIG-FOR-NO-AGENT-LISTS-A-PHANTOM-AGENT` 6a913f1568 (a config entry declares an agent only with an identity key; a settings-only entry lists nothing, its knob still read by id; read live on Linux through a real `harness serve`) and filed `RT-A-CHAT-LANE-SETTING-IN-A-PROFILE-CONFIG-DOES-NOTHING-AND-SAYS-NOTHING` (read in code; waits for a review batch); net subtask count unchanged · after w1118a-hbase 2026-11-19: closed DONE `RT-SHIPPED-BASE-LEAVES-A-SECOND-BASE-IN-AN-OLDER-NAMESPACE` d28f26e14d (a placed shipped agent folds the unedited discovered persona on its profile; read live on Linux: one Base Agent plus Neko in Agents and `runtime.agent.directory`, and Base copies; wakes Eternia `MC-AGENTS-LISTS-A-PROFILE-ROW-INSTEAD-OF-THE-SHIPPED-AGENTS`) and filed `RT-AN-AGENT-SETTING-IN-CONFIG-FOR-NO-AGENT-LISTS-A-PHANTOM-AGENT` (seen on disk; waits for a review batch); net one subtask fewer and one more than the counts that follow · after w1118a-hscope 2026-11-19: closed DONE `RT-INSTANCE-CREATE-MAKES-A-CHAT-WITH-NO-ACCOUNT` 6d13964e96 (the instance verb takes `client_scope` / `--client-scope`, stamps it on all three mints and echoes it; read live on Linux through a real `harness serve`; wakes Eternia `MC-INDEPENDENT-COPY-CHAT-NOT-LINKED-TO-YOUR-ACCOUNT`, since closed DONE in Eternia 52e563fd665, w1118a-mcscope); one subtask fewer than the counts that follow · review w1118a.44 passed mccopy's `RT-SHIPPED-BASE-LEAVES-A-SECOND-BASE-IN-AN-OLDER-NAMESPACE` (READY, D4: not an edge case — a realm pull places the shipped Base beside a discovered one; the fold goes in `place_shipped`) and filed and passed `RT-INSTANCE-CREATE-MAKES-A-CHAT-WITH-NO-ACCOUNT` (READY, D3, security: the instance verb takes the account scope); mccopy's row was in no count, so two subtasks more than the counts that follow · after w1118a-hrealm7 2026-11-19: closed DONE `RT-REALM-HELD-DESK-THE-TEAM-PUT-BACK-STILL-SAYS-DELETED` 61a0d8c186 and design-fix `RT-REALM-ADOPTING-THE-TEAMS-COPY-SETTLES-EVERY-BASELINE` e357b28aba (both read live on Linux in QA Realm; the second wakes Eternia `MC-PHONE-REALM-REVERT-SAYS-RESTORED-BUT-THE-CHANGE-STAYS`, since closed DONE d07b7bca00, relayed by review w1118a.44); filed `RT-REALM-DESK-FILE-REMOVED-BY-HAND-LEAVES-A-PUBLISH-THAT-DROPS-THE-AGENT` (seen in a test; not seen live — the by-hand pull read nothing to publish), since closed by the owner; net two subtasks fewer than the counts that follow · after w1118a-hname 2026-11-19: closed DONE `RT-A-NEW-AGENT-MADE-FROM-ANOTHER-IS-NAMED-WITH-A-NUMBER` 1738e2ecae (a nameless create is refused `agent_name_required`, a taken name `agent_name_taken`; read live on Linux; wakes Eternia `MC-NEW-AGENT-WITHOUT-A-NAME-IS-ASKED-FOR-ONE`, since closed DONE 159a1f050a, relayed by review w1118a.43); one subtask fewer than the counts that follow · review w1118a.41 moved `RT-PAIRED-PHONE-CAN-STEER-A-CHAT-IT-MAY-NOT-SEND-TO` to Eternia as `MC-CONSOLE-SLASH-STEER-GOES-WITHOUT-THE-ACCOUNT-SCOPE` (D7: hermes already checks both verbs; Eternia's slash steer sends no scope), closed hrealm7's `RT-REALM-DESK-FILE-REMOVED-BY-HAND-LEAVES-A-PUBLISH-THAT-DROPS-THE-AGENT` as an edge case (D9: only a hand-edited realm) and passed bundled-place's `RT-A-NEW-AGENT-MADE-FROM-ANOTHER-IS-NAMED-WITH-A-NUMBER` (READY, D8: a nameless create is refused, as the design's section 4 rules); two subtasks fewer than the counts that follow · review w1118a.40 filed and passed the design-fix row `RT-REALM-ADOPTING-THE-TEAMS-COPY-SETTLES-EVERY-BASELINE` (READY, D11: every operation that adopts the team's copy settles the baseline the drift walk reads, in its own scope) and folded into it qafu18's `RT-REALM-PULL-OF-A-NET-ZERO-DESK-DELETE-LEAVES-OFFICE-LAYOUT-CHANGED` and hrealm6's `RT-REALM-TAKING-THE-TEAMS-COPY-OF-A-DESK-REMOVED-BY-HAND-OFFERS-ITS-DRAWING` (both closed), and passed hrealm6's `RT-REALM-HELD-DESK-THE-TEAM-PUT-BACK-STILL-SAYS-DELETED` (READY, D17: a pull that ends a hold clears its sidecar); one subtask fewer than the counts that follow (the design row in, the two folded rows out) · after w1118a-hrealm6 2026-11-19: closed DONE `RT-REALM-TAKING-THE-TEAMS-COPY-OF-A-HELD-DESK-LEAVES-UNPUBLISHED-CHANGES` cae912bae4 and `RT-OFFICE-HELD-DESK-SAYS-WHAT-THE-TEAMMATE-DID` 4468dd0c4d (both read live on Linux in QA Realm; the second woke Eternia `MC-OFFICE-DESK-CONFLICT-DIALOG-SAYS-MOVED-WHEN-THE-TEAMMATE-DELETED`, since closed DONE f0918262c7, relayed by review w1118a.42); filed `RT-REALM-TAKING-THE-TEAMS-COPY-OF-A-DESK-REMOVED-BY-HAND-OFFERS-ITS-DRAWING` and `RT-REALM-HELD-DESK-THE-TEAM-PUT-BACK-STILL-SAYS-DELETED`, both waiting for a review batch; net two subtasks fewer and two more than the counts that follow · review w1118a.39 filed and passed `RT-OFFICE-HELD-DESK-SAYS-WHAT-THE-TEAMMATE-DID` (READY, D8: the office snapshot names each held desk's team side, for Eternia's conflict dialog) and regrouped bundled-runtime's `RT-SHIPPED-AGENT-SEAT-EDIT-COUNTS-AS-A-CHANGE` into `bundled-agents-stay-one-agent` (D9, a defect in that task's own work; never counted here); one subtask more than the counts that follow · review w1118a.38 passed with corrections `RT-REALM-TAKING-THE-TEAMS-COPY-OF-A-HELD-DESK-LEAVES-UNPUBLISHED-CHANGES` (READY, D5: taking the team's copy settles the realm's office baseline through the office pull's own settling) and closed `RT-PHONE-PUSH-TO-A-LOCKED-LOCAL-REMOTE-RAISES-AN-UNTYPED-ERROR` as an edge case (D6, on Eternia's sweep list); net one subtask fewer than the counts that follow · after w1118a-hrealm5 2026-11-19: closed DONE dee4e42839 `RT-REALM-PUSH-LOST-RACE-READS-REMOTE-UNREACHABLE` and `RT-REALM-PUBLISH-RESTAMPS-UNCHANGED-FILES` (both read live), and design-fix `TASK-REALM-DELETE-MEETS-AN-EDIT` closed with both its subtasks; filed `RT-REALM-TAKING-THE-TEAMS-COPY-OF-A-HELD-DESK-LEAVES-UNPUBLISHED-CHANGES` and `RT-PHONE-PUSH-TO-A-LOCKED-LOCAL-REMOTE-RAISES-AN-UNTYPED-ERROR` (an edge), both waiting for a review batch; net two subtasks fewer and two more than the counts that follow · review w1118a.36 passed with corrections hbundle's `RT-REALM-PUSH-LOST-RACE-READS-REMOTE-UNREACHABLE` (READY: one owner of the push-refused tells, `cannot lock ref` added; a repeat of archived `RT-REALM-PUBLISH-RACE-SAYS-UNREACHABLE`) and `RT-REALM-PUBLISH-RESTAMPS-UNCHANGED-FILES` (READY: publish writes only what the content compare says changed), and moved `RT-PHONE-REALM-CONFLICT-HAS-NO-WAY-OUT` and `RT-REALM-LOCAL-EDIT-OUTLIVES-A-TEAMMATES-DELETE` out to design-fix task `TASK-REALM-DELETE-MEETS-AN-EDIT` (one gap: no rule for a delete meeting an edit); net two subtasks more and two fewer than the counts that follow · review w1118a.31 corrected the hsurf segment below: the Eternia Home row it woke is closed, not open (DONE a8c7bead20), and so is `TASK-HOME-SHELL-FOLLOWUPS-3` (099dc3c1bd) · review w1118a.30 closed `RT-SURFACE-PROMPT-CLEARED-MID-CHAT-IS-NOT-ANNOUNCED` as an edge case (D6) and filed and closed `RT-SURFACE-NOTE-RESENT-EVERY-TURN-IN-MOA-AND-CODEX-MODES` as an edge case (D7), both on Eternia's sweep list (one root: what the model was last told is read from the transcript); net one subtask fewer than the counts that follow · after w1118a-hsurf 2026-11-19: closed DONE `RT-SURFACE-INSTRUCTIONS-FROZEN-AT-A-CHATS-FIRST-TURN` 7787bd8a8f (a changed surface prompt rides the turn's tail; the stored prompt stays byte-identical), which wakes Eternia `HOME-AGENT-REQUEST-AFTER-A-REJECTED-UPDATE-SAYS-DOCUMENT-UNAVAILABLE` for its live read (since closed DONE in Eternia a8c7bead20, w1118a-home4; Eternia `TASK-HOME-SHELL-FOLLOWUPS-3` closed DONE 099dc3c1bd); filed `RT-SURFACE-PROMPT-CLEARED-MID-CHAT-IS-NOT-ANNOUNCED` (an edge, waits for a review batch) · was: review w1118a.29 filed and passed `RT-SURFACE-INSTRUCTIONS-FROZEN-AT-A-CHATS-FIRST-TURN` from Eternia `HOME-AGENT-REQUEST-AFTER-A-REJECTED-UPDATE-SAYS-DOCUMENT-UNAVAILABLE` (ready; one subtask more than the counts that follow) · after w1118a-folderedit 2026-11-19: closed DONE `RT-FOLDER-EDIT-ON-A-NEW-ACCOUNTS-EMPTY-OFFICE-IS-REFUSED` fff568201e, read live in Eternia before and after on fresh lane namespaces (the folder is saved, no sync banner) · was: review w1118a.23 moved w1118a-hrealm's two realm rows (the persona-api-mode one, since closed DONE 68a504deb7, and `RT-REALM-BOARD-CARD-ARCHIVED-BY-A-PULL-BLOCKS-IT-COMING-BACK`) out to `TASK-REALM-MEMBERS-SEE-WHAT-THE-OWNER-SHARES`; the counts that follow never held them · 5 subtasks open on 2026-11-19 after w1118a-hprov (closed DONE: the catalog's sign-in field 2e5f209c5d, which woke Eternia `MC-FU-COMPOSER-SILENT-WHEN-THE-CHATS-PROVIDER-IS-SIGNED-OUT` (since closed DONE in Eternia 9f1bb6eccd, w1118a-mcfu8); the phone readiness row cc78fac067, read first on a phone bundle; closed as churn on review w1118a.21 D6: the fresh Default office row, read on a desktop serve — the one effect found filed as `RT-FOLDER-EDIT-ON-A-NEW-ACCOUNTS-EMPTY-OFFICE-IS-REFUSED`, passed by review w1118a.22, since closed DONE; the other four wait on the owner) · was: review w1118a.21 filed and passed the sign-in-field and phone-readiness rows and rewrote the fresh-office row (w1118a-hphone2) · 6 subtasks open on 2026-11-19 after w1118a-hphone2 (filed `RT-FRESH-ENGINE-DEFAULT-WORKSPACE-HAS-NO-OFFICE`, waits for a review batch; the phone row the duplicate below merged onto, `RT-PHONE-TURN-NEEDS-THE-HARNESS-PARSER`, closed DONE 82d80229be in `TASK-PHONE-HARNESS`) · was 5 subtasks open on 2026-11-19 after w1118a-rtfu2 (closed DONE: `RT-PHONE-E2E-TURN-RUNS-WITH-THE-HOSTS-PSUTIL` efc2140d79, `RT-TWO-COMPUTER-REALM-TESTS-SHARE-ONE-SKILLS-FOLDER` 69aab89b99, `RT-MAKE-ME-A-CHARACTER-GETS-NO-CHARACTER` 4d43a3036c read live on a real model; filed `RT-PHONE-CHAT-TURN-HAS-NO-HARNESS-PARSER`, which review w1118a.19 closed as a duplicate of `RT-PHONE-TURN-NEEDS-THE-HARNESS-PARSER` (merged onto that row); the other four wait on the owner: `RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH` blocked, three deferred) · was 8 subtasks open on 2026-11-19 after w1118a-realm2 (`RT-REALM-PULL-REFUSES-FIRST-CHARACTER-AGENT` closed DONE afb168e807, read live on two Eternia QA copies; `RT-FIRST-PULL-INSTALLS-SKILLS-THAT-READ-AS-YOURS-TO-PUSH` also read right in Eternia's realm sheet: two new namespaces' first pulls read In sync with nothing to publish) · was review w1118a.16 (Eternia review batch): passed `RT-PHONE-E2E-TURN-RUNS-WITH-THE-HOSTS-PSUTIL` and `RT-TWO-COMPUTER-REALM-TESTS-SHARE-ONE-SKILLS-FOLDER` (both ready), closed `RT-REALM-REKEY-CENSUS-TEST-RED-ON-MAIN` (a red on main is not a row — owner 2026-11-15) · 9 subtasks open on 2026-11-19 after w1118a-rtfu (closed DONE: `RT-READ-ONLY-TREE-REMOVAL-COPIED-THREE-TIMES` 2967e07ab1, `RT-PHONE-BUILD-STALE-SEED-BLAMES-AN-EXTRA` d197d1c389, `RT-FIRST-PULL-INSTALLS-SKILLS-THAT-READ-AS-YOURS-TO-PUSH` 34e21dbfe8; filed `RT-TWO-COMPUTER-REALM-TESTS-SHARE-ONE-SKILLS-FOLDER`, waits for a review batch; `RT-MAKE-ME-A-CHARACTER-GETS-NO-CHARACTER` waits on a real-model sitting and `RT-REALM-PULL-REFUSES-FIRST-CHARACTER-AGENT` on an Eternia QA read, each with a handoff; `RT-PHONE-E2E-TURN-RUNS-WITH-THE-HOSTS-PSUTIL` and `RT-REALM-REKEY-CENSUS-TEST-RED-ON-MAIN` filed by w1118a-hphone wait for review) · was 9 subtasks open on 2026-11-19 after w1118a-hbundle3 (`RT-PHONE-ENGINE-BUNDLE-FITS-THE-DOWNLOAD-LIMIT` closed DONE d5012e054b: 18.86 -> 15.66 MiB arm64, the limit re-based by ruling, Eternia's edit) · was 11 subtasks open on 2026-11-19 after w1118a-hbundle (`RT-BUNDLED-LINUX-INTERPRETER-STRIPPED-AND-PRUNED` closed DONE 75c5913569; `RT-PHONE-ENGINE-BUNDLE-FITS-THE-DOWNLOAD-LIMIT` stays READY with a handoff — 28.80 -> 23.30 MiB landed 5febe61183, gap per part on the row; `RT-DESKTOP-BUNDLE-VERIFY-REFUSES-THE-DULWICH-REALM-SYNC` closed DONE 9962731e85 (w1118a-hbundle)) · was 11 subtasks open on 2026-11-19 after review w1118a.10 (6 ready, 1 live check, 1 blocked, 3 deferred; the review passed `RT-PHONE-ENGINE-BUNDLE-FITS-THE-DOWNLOAD-LIMIT` and filed `RT-BUNDLED-LINUX-INTERPRETER-STRIPPED-AND-PRUNED`, from Eternia `TASK-DISTRIBUTION-FOLLOWUPS`) · was 9 subtasks open on 2026-11-19 after review w1118a.8 (4 ready, 1 live check, 1 blocked, 3 deferred; `RT-PHONE-ANDROID-TLS-IGNORES-DEVICE-CERTIFICATES` closed as a documented edge case on the owner's standing call) · was, on 2026-11-17 after w1116b-rtfu: `RT-DUPLICATE-LITERAL-TABLES-BURN-DOWN`, `RT-CLOSE-NAMES-SIBLING-TASK-LINES-THAT-STILL-MENTION-THE-ROW` and `RT-REALM-OWNER-RECORD-LISTS-A-WORKSPACE-IT-DELETED` closed DONE; `RT-MAKE-ME-A-CHARACTER-GETS-NO-CHARACTER` stays READY for its real-model live re-run only; `RT-SKILL-NAME-READ-TWO-WAYS` filed, waits for a review batch; was 5 subtasks open on 2026-11-16 after w1115e-q4 (2 ready: `RT-MAKE-ME-A-CHARACTER-GETS-NO-CHARACTER`, `RT-DUPLICATE-LITERAL-TABLES-BURN-DOWN`; 1 blocked on an owner sitting; 2 deferred; closed since: `RT-REALM-PULL-ADMITS-ONLY-ITS-OWN-LEVELS` and `RT-LENS-RECIPE-DRIFT-ARM` DONE, `RT-LENS-RECIPE-HISTORY-AND-COUNTS-NOT-BUILT` as a documented edge, owner 2026-11-16 "sounds good" on review w1115e.19); was 7 subtasks open on 2026-11-16 after owner "Accept all" on B68 (4 ready: `RT-MAKE-ME-A-CHARACTER-GETS-NO-CHARACTER`, `RT-DUPLICATE-LITERAL-TABLES-BURN-DOWN`, and the two narrow realm-sync fixes `RT-REALM-PULL-ADMITS-ONLY-ITS-OWN-LEVELS` and `RT-LENS-RECIPE-DRIFT-ARM`; 1 blocked on an owner sitting: `RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH`; 2 deferred: `RT-MESSAGING-DISCORD-THROUGH-UPSTREAM-CONNECTOR`, `RT-SCHEDULE-SYNC-AND-KNOB-2`; closed: `RT-NAMESPACE-DELETE-LEAVES-SAVED-SIGN-INS` and `RT-WORK-READS-MIX-ROWS-AND-HISTORY-FROM-TWO-COMMITS` as edges, `RT-READY-FRAME-SHELL-KEY-DOCUMENTED-NEVER-SENT` folded; each keeps its own status; its `from:` segment names the task it came from); was "7 subtasks open on 2026-11-15" · opened 2026-11-15 by w1115e-rr3 as this queue's one standing follow-ups task (owner 2026-11-15: "yea do the cleanup"; a follow-up goes here, not under a per-task `-FOLLOWUPS` task): received `TASK-REMOTE-PARITY-AND-TWO-MACHINE-PROOF-FOLLOWUPS` (2), `TASK-SHARED-WORK-V1-FOLLOWUPS` (1), `TASK-ONE-TURN-RECORD-FOLLOWUPS` (1), and the hermes rows of Eternia `TASK-PHONE-HARNESS-FOLLOWUPS` (1) and `TASK-CONSOLE-TOP-BAR-AND-MENU-PROPOSAL-FOLLOWUPS-2` (1) and backend `TASK-WORKSPACE-ABSORBS-PROJECTS-FOLLOWUPS-2` (1); `TASK-ETERNIA-LENS-FOLLOWUPS-2`'s 5 rows are Eternia's, now under Eternia `TASK-MISSION-CONTROL-FOLLOWUPS`; `TASK-ENGINE-SUITE-GREEN-FOLLOWUPS` stays (its one row is a security row), each closed as merged · handoff 2026-11-20 (review w1118a.61): passed the idle-instance read for Eternia, the terminal-removal record (D7) and the shipped lead's budget refusal (all three closed DONE d93b842da9 by w1118a-hrt2); moved `RT-FU-A-PLACED-INSTALL-LISTS-A-SECOND-UNMARKED-BASE` to Eternia `TASK-BUNDLED-AGENTS-STAY-ONE-AGENT` (D8); one subtask fewer than the counts that follow · review w1118a.62: passed `RT-AN-AGENT-THAT-ADDS-INSTANCES-FROM-ITS-TERMINAL-SKIPS-ITS-SPAWN-BUDGET` (D1: all four CLI coordinator doors read the asker from the session and the scope from the store, the argv scope flags deleted), `RT-ANOTHER-REMOVAL-REACHES-ETERNIA-ONLY-WHEN-ITS-BATCH-FALLS-BACK` (D2: covered domain events ride the patch frame) and `RT-FU-THE-DOCTOR-STILL-CALLS-AN-UNSEATED-AGENT-A-DESIGNED-ROSTER-ONLY-ROW`; closed the create-method test row under the owner's reds rule and the probe agent's chat as an edge case; two subtasks fewer than the counts that follow · review w1118a.63: passed `RT-FU-AN-AGENTS-TERMINAL-OFFICE-REMOVE-SKIPS-THE-COORDINATOR-REVIEW` (security read, size S), `RT-FU-A-HERMES-UPDATE-MAKES-EVERY-REALM-ASK-TO-PUBLISH-ITS-BUILT-IN-SKILL` (D5: the build owns a built-in skill's text) and `RT-FU-A-TIMED-OUT-TERMINAL-COMMAND-KEEPS-RUNNING-ON-WINDOWS`; filed and passed `RT-FU-ADDING-AN-AGENT-SENDS-EVERY-OPEN-ETERNIA-A-FULL-REFRESH` (D2); one subtask more than the counts that follow · review w1118a.64: passed `RT-FU-AN-AGENTS-TERMINAL-REALM-SYNC-REVERT-ARCHIVES-AGENTS-WITH-NO-COORDINATOR-REVIEW` (security read, D8), `RT-FU-AN-AGENTS-THREAD-READ-OF-AN-AT-HANDLE-MISSES-THAT-AGENTS-THREAD` (D9) and `RT-FU-A-BUILT-IN-SKILL-THE-TEAM-CARRIES-AT-ANOTHER-HERMES-VERSION-IS-HELD-ON-PULL` (D10), all READY and size S, no shared files, since closed DONE by w1118a-hrt5; the line now says Eternia `MC-THE-ACTIVITY-LOG-SAYS-WHO-REMOVED-AN-AGENT` is closed · review w1118a.65: passed `RT-FU-ADDING-AN-AGENT-CAN-STILL-SEND-A-FULL-REFRESH-FROM-A-SCOPE-RECONCILE` (D3, reproduce first), since closed DONE d6b1f62810 by w1118a-hrt6 (reproduced 2 of 4 adds; the new persona record waited for its event through a cold readiness walk; 12 of 12 adds clean after); the line now says Eternia `MC-A-NEW-CHAT-PICKS-THE-IDLE-INSTANCE-THE-RUNTIME-NAMES` is closed · review w1118a.66: passed `RT-FU-A-QA-COPYS-QWEN-AND-COPILOT-SIGN-INS-COME-FROM-THIS-COMPUTERS-OWN-CLI-LOGINS` (D3, READY: one per-provider fence), ruled the DECISION on `RT-FU-THE-SHIPPED-MISSION-LEAD-READS-NO-REPOS-RULES` (D4: the lead works on its seated instance; now BLOCKED on Eternia `MC-OUTSIDE-NEW-CHAT-OPENS-ON-AN-UNSEATED-INSTANCE`), and filed `RT-FU-A-REPLY-HERMES-STOPPED-AT-ITS-CONTINUATION-LIMIT-IS-MARKED-CUT-OFF-ON-ITS-TURN` (D2, READY: hermes marks a reply cut off at its continuation limit, for Eternia `MC-FU-A-REPLY-CUT-OFF-AFTER-ITS-CONTINUATIONS-SAYS-NOTHING-OF-IT`) · review w1118a.67: filed and passed `RT-FU-A-PROVIDERS-OWN-REFUSAL-CODE-INSIDE-ITS-ERROR-DETAILS-IS-DROPPED` (D1, READY: the provider's nested refusal code reaches Eternia, for Eternia `MC-FU-A-PROVIDER-THAT-FORBIDS-THIS-SIGN-IN-IS-SHOWN-AS-A-SIGN-IN-TO-REDO`) and `RT-FU-AN-ETERNIA-PRESS-AFTER-A-CHAT-TURN-IS-JUDGED-AS-THAT-CHATS-AGENT` (D2, READY: an operator command in the serve is never judged as a chat's agent, for Eternia `MC-FU-A-SECOND-INDEPENDENT-COPY-IS-REFUSED-AS-AN-EXHAUSTED-SPAWN-BUDGET`); triaged out `RT-FU-A-QA-COPY-WITH-THE-COPILOT-PLUGIN-STILL-OFFERS-COPILOT-ACP-MODELS-ON-ITS-CLI-LOGIN` (D3, edge case, closed onto Eternia's edge-case list); two subtasks more and one fewer than the counts that follow · review w1118a.69: passed `RT-FU-A-SAVED-API-KEY-IS-NEVER-USED-WHILE-THE-CHOSEN-SIGN-IN-IS-EXHAUSTED` (D1: keep the chosen sign-in and say why, no silent key spend), `RT-FU-AN-API-KEY-WITH-A-HIDDEN-CONTROL-CHARACTER-IS-REFUSED-WHEN-IT-IS-SAVED`, `RT-FU-THE-FORK-PLUGINS-REACH-HERMES-CORE-ONLY-THROUGH-ITS-PUBLIC-DOORS` (now carrying the usage-table crossing) and `RT-FU-A-BARE-KEY-IN-A-STREAM-FRAME-OR-CHAT-LOG-LINE-IS-NOT-ASKED-OF-THE-ONE-SCRUBBER`; triaged out as edge cases, closed 2026-11-21 (w1118a-mop69): `RT-FU-A-HONOURED-ANTHROPIC-CREDENTIAL-SOURCE-SETTING-IS-LOGGED-AS-AN-IGNORED-KEY`, `RT-FU-A-DELETED-AGENT-COPY-LEAVES-THROUGH-THE-ONE-PROFILE-REMOVER`, `RT-FU-A-COPY-OF-AN-AGENT-ON-AN-OUTSIDE-MEMORY-SERVICE-KEEPS-THAT-MEMORY`; merged, closed 2026-11-21 (w1118a-mop69): `RT-FU-THE-USAGE-READ-FAILED-REASON-READS-A-PRIVATE-UPSTREAM-TABLE`, `RT-FU-THE-AGENT-PROFILE-SEED-BRIDGE-IS-RE-READ-AT-THE-NEXT-UPSTREAM-MERGE` · handoff 2026-11-22 (wave-start sweep w1122b-sweep): closed `RT-FU-A-SAVED-PROFILE-CONVERSATION-OUTSIDE-A-GROUP-IS-KEPT-BUT-NEVER-BECOMES-AN-AGENTS-CHAT` on the owner's 2026-11-22 word ("no need to support any previous version today its a waste of time"), moved `RT-FU-A-TIMED-OUT-TERMINAL-COMMAND-KEEPS-RUNNING-ON-WINDOWS` to Eternia `TASK-WINDOWS-HANDOFFS` (its Linux half is done; only the Windows read is left), and noted `RT-FU-CREATE-INDEPENDENT-COPY-LEAVES-AN-INSTANCE-PLACED-NOWHERE` as one change with `RT-FU-A-NEW-AGENT-MADE-WITH-NO-WORKSPACE-HAS-NO-INSTANCE-UNTIL-IT-IS-PLACED`; the earlier mentions of the first two above are history; two subtasks fewer than the counts on this line · LIVE CHECK 2026-12-04 w1127m-hmlive (archived rows owed live after the primary fast-forward; YOURS = Eternia QA Debug build of origin/main `090fcabf0be` on the hermes primary 7fda3bf000, profile `stagec-smoke-2`, account `stagec-smoke`, staging, Linux Xvfb :251; pictures in Eternia tree qa-hmgone `_lane_logs/hmlive/live/`): the serve on 7fda3bf000 (v0.23.6) attached, chats, skills and the lean list calls answered; left, filed as `RT-FU-THE-NOUS-SIGN-INS-ARE-READ-LIVE-ON-THE-OWNERS-MACHINE`: `RT-FU-ANONYMOUS-SIGN-IN-TO-STAGING-KEEPS-ITS-STAGING-ADDRESS` (Eternia has no anonymous Nous sign-in surface: no `welcome_trial`/`free_tier`/`setup.status` caller outside the local-llama setup) and `RT-FU-AN-INSTALL-THAT-ALREADY-HAS-AGENTS-GETS-NEKO-MISSION-LEAD-TOO` (Eternia runs `harness init` only inside a full install; a QA lane namespace gets Neko from `place_shipped_agents`, and with it Mission Control lists Neko Mission Lead beside Base, which does not exercise init) · READY 2026-11-19 · unblocked 2026-11-19: `RT-AN-AGENT-SETTING-IN-CONFIG-FOR-NO-AGENT-LISTS-A-PHANTOM-AGENT` closed DONE 6a913f1568 · triage 2026-11-19 (w1118a-triH): owner said "do all the deffered too actually see if it should be archived, its stale and should be archived or we should undefer it" — closed `RT-SKILL-NAME-READ-TWO-WAYS` as churn ("check for churn too"); `RT-SCHEDULE-SYNC-AND-KNOB-2` (owner: schedules stay local until a delete-propagation design) and `RT-MESSAGING-DISCORD-THROUGH-UPSTREAM-CONNECTOR` (waits on the deferred Eternia `TASK-REMOTE-PARITY-AND-TWO-MACHINE-PROOF` and a real Discord sitting) kept deferred · review w1118a.52: filed `RT-A-COPYS-OWN-PROFILE-IS-LISTED-AS-A-PROFILE-TEMPLATE` (from Eternia `MC-A-COPY-IS-COUNTED-UNDER-PRESETS`, READY) · handoff 2026-11-20 (w1118a-hreq): w1118a-hreq closed DONE RT-FU-A-DELETED-INSTANCES-OLD-CHAT-OPENS-ON-ANOTHER-INSTANCE 4fc62055ba (D13: a retired holder's agent read from its archive; read live in a sandbox, a retired instance's chat moved onto a second instance with its history), RT-AGENT-REQUEST-STILL-RUNNING-WHEN-ITS-SERVE-RESTARTS-IS-PICKED-UP-AGAIN and RT-WINDOWS-STOP-AFTER-ITS-SUPERVISOR-ENDED-REACHES-WHAT-A-REQUEST-LEFT 0ca1c535e9 (D12: result file, re-adoption, named kill-on-close job; read live on Linux, the Windows read is on Eternia QA-WINDOWS-LIVE-READS-OWED-1); filed RT-FU-WINDOWS-REQUEST-CHILD-ENDS-WITH-ITS-SERVES-OWN-JOB, RT-FU-A-RE-ADOPTED-REQUEST-HAS-NO-TIME-BUDGET-BACKSTOP, RT-FU-A-MESSAGE-QUEUED-BEHIND-A-BUSY-CHAT-RUNS-AFTER-A-SERVE-RESTART (review w1118a.57: closed RT-FU-A-RE-ADOPTED-REQUEST-HAS-NO-TIME-BUDGET-BACKSTOP as an edge case, D12; the other two and RT-FU-ADD-INSTANCE-CLI-REFUSALS-CONTRADICT-EACH-OTHER reviewed READY) · review w1118a.58 2026-11-20: filed and passed `RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE` (D2) and `RT-FU-AN-AGENT-REQUESTS-OWN-TURN-NAMES-ITS-REQUEST` (D3) from Eternia's Running now rows, which wait on them, and moved Eternia `MC-DELIVERED-RESULT-FOR-A-STOPPED-REQUEST-NAMES-NO-AGENT` here as `RT-FU-A-STOPPED-REQUESTS-RESULT-NAMES-NO-AGENT` (D5), all READY; passed hwin's `RT-FU-A-QUEUED-MESSAGE-RUN-AFTER-A-RESTART-IS-ANSWERED-AS-ITSELF` (D9, READY) and closed hwin's `RT-FU-DASHBOARD-GATEWAY-BUTTONS-SPAWN-THROUGH-THE-ONE-WINDOWS-BREAKAWAY-RULE` as churn (D10); two subtasks more than the counts above · handoff 2026-11-20 (w1118a-hagent): w1118a-hagent closed RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE and RT-RETIRED-AGENT-RECORD-SAYS-WHO-REMOVED-IT (2ae02cbf29, landed b92baed712), filed the idle-instance read, the terminal-removal record and the shipped lead's budget refusal (closed DONE d93b842da9, w1118a-hrt2) · handoff 2026-11-20 (w1118a-hrtfu): closed DONE RT-FU-A-STOPPED-REQUESTS-TURN-STAYS-RUNNING-AFTER-STOP 9e2aeb4231 (the supervisor ends a killed child's turn: stopped for a Stop, interrupted past its budget), RT-FU-AN-AGENTS-FIRST-CHAT-IS-WRITTEN-TO-THE-SHARED-STORE-NOT-ITS-OWN 51e092bc1f (a never-bound instance's first turn writes where its first bind records) and RT-A-TEAM-PULL-PUTS-BACK-A-WORKSPACE-OR-REALM-CHANGED-HERE 8da915b449 (workspace and realm records merge field-wise against their baseline: kept, taken or held, resolve record::<family>:<id>), all read live on Linux, account C; freed Eternia's in-app read of a rename kept through a Sync (since closed DONE 7d5ba827252); three subtasks fewer than the counts that follow · handoff 2026-11-20 (w1118a-codex-win-rt): Provider detail codes landed at 9ef9e164fa. The existing provider-refusal row carries the Linux account C live read. The operator identity row still needs its fixture-serve reproduction. · handoff 2026-11-21 (w1118a-sw69-sec): after w1118a-sw69-sec 2026-11-21: closed DONE `RT-FU-A-BARE-KEY-IN-A-STREAM-FRAME-OR-CHAT-LOG-LINE-IS-NOT-ASKED-OF-THE-ONE-SCRUBBER` 46cf1e023f (landed 8f3bb90d0e: the live chat log, the chat history and board cards in the snapshot now ask the one scrubber for a bare key; the stream frame path was already masked; read live on Linux through the CLI); no new rows; one subtask fewer than the counts that follow · handoff 2026-11-21 (w1118a-sw69-keys): after w1118a-sw69-keys 2026-11-21: closed DONE RT-FU-AN-API-KEY-WITH-A-HIDDEN-CONTROL-CHARACTER-IS-REFUSED-WHEN-IT-IS-SAVED e29b85d1e6 (one key check at set_key and at lease; the run names api_key_control_character) and RT-FU-A-SAVED-API-KEY-IS-NEVER-USED-WHILE-THE-CHOSEN-SIGN-IN-IS-EXHAUSTED ec723f1aa7 (D1 (a): pick and run refuse chosen_credential_unusable, nothing spent from the other kind), both read live on account C's lane namespace with fake keys; Eternia's halves are MC-FU-AN-API-KEY-SAVED-WITH-A-HIDDEN-CHARACTER-FAILS-EVERY-TURN-AS-A-CONNECTION-ERROR (woken) and MC-FU-AN-APPROVED-MODEL-SWITCH-THE-RUNTIME-REFUSES-LEAVES-THE-CHAT-ON-THE-OLD-MODEL-SILENTLY; two subtasks fewer than the counts that follow · handoff 2026-11-21 (w1118a-helperlive): after w1118a-helperlive 2026-11-21: closed DONE `RT-FU-A-HELPER-GIVES-UP-ITS-ROW-AFTER-ONE-UNANSWERED-STEP` c5390d35622a (read live on a real model, Linux, account C, fresh lane namespace: a helper Base dispatched by Neko with a 'name it and stop' brief kept its TAKEN scratch row after its python3 -c read went unanswered for 5 min (block_class unanswered), read the files with read_file and uname -r instead, finished and named the blocked command; no code change) · handoff 2026-11-21 (w1118a-sw71-hm): closed DONE RT-FU-A-NEW-CHAT-WITH-AN-AGENT-ON-ITS-OWN-PROFILE-CANNOT-TAKE-ITS-FIRST-MESSAGE 1e49345594 (read live: a new chat with Neko on a fresh lane namespace took its first message, model chip qa-fixture) and RT-FU-A-DISCUSSION-ROOM-VIEW-WRITES-RECEIPTS-AND-TIMES-OUT-UNDER-LOAD d9f9737793 (landed 8bb0181168); filed RT-FU-A-GROUP-DISCUSSION-ROOM-VIEW-STILL-WRITES-ITS-TURNS-RECEIPTS (the group lane's view still writes; awaits review) · handoff 2026-11-21 (w1118a-sw71-el): filed RT-FU-A-REALM-STATUS-SAYS-WHAT-A-PULL-WOULD-CHANGE (half 2 of Eternia MC-FU-A-REALMS-UPDATE-BANNER-COUNTS-THE-WHOLE-REALM-AS-INCOMING, seen live) and RT-FU-A-TURN-SETTLE-CARRIES-THE-PROVIDERS-REFUSAL (read in code, from Eternia MC-FU-A-TURN-HERMES-REFUSED-BEFORE-SENDING-STILL-SAYS-RETRY-IN-THE-COMPOSER); both await a review batch; net two subtasks more than the counts that follow · handoff 2026-11-21 (w1118a-sw72-hm): w1118a-sw72-hm: closed DONE RT-FU-A-GROUP-DISCUSSION-ROOM-VIEW-STILL-WRITES-ITS-TURNS-RECEIPTS c622e55759 (record is the adapter contract; group room read live), RT-FU-A-REALM-STATUS-SAYS-WHAT-A-PULL-WOULD-CHANGE 41149a05a7 (incoming_artifact_counts; {} read live on QA Realm; Eternia banner half filed MC-FU-A-REALM-UPDATE-BANNER-NAMES-WHAT-A-PULL-WOULD-CHANGE) and RT-FU-A-TURN-SETTLE-CARRIES-THE-PROVIDERS-REFUSAL a9bd0ae04e (settle carries the redacted provider_refusal; Eternia half landed 5bdf8ea7421); three subtasks fewer than the counts that follow · handoff 2026-11-21 (w1118a-sw74-hm): filed FH-PREPUSH-TOUCHED-OVER-BUDGET-ON-THE-ROSTER-BYPASS-CONTRACT-FILE (fork-hygiene, prepush overrun at this lane's landing acda3c4325); RT-FU-A-REALM-PULL-PREVIEW-COUNTS-THE-REALM-MANIFEST-AS-AN-ARTIFACT closed DONE ef51796310, read live on account B / QA Realm · handoff 2026-11-21 (w1118a-hdoorseam): after w1118a-hdoorseam 2026-11-21: the owner asked for the fork-plugin doors to be published through a fork-only seam so hermes_cli/plugin_validate_private_imports.py returns to upstream bytes; NOT POSSIBLE, nothing changed in code (69d9ebbb87). Tried, in order: (1) a hook or config upstream reads: none, its verdict reads only plugin_api.json, pyproject's package list and the baseline (upstream/main's rewrite too); moving the plugins out of plugins/ is the rejected Stage 7 move; (2) an allowlist upstream loads: plugin_api.json is upstream's file and renders its docs page, the baseline is off limits; (3) a fork wrapper: upstream's test_boundary_lint still reds on the 3 door keys, and a runtime rebind of _public_api is a private upstream import and a core override; (4) the fork's own census: needs (1) or a skip of (3). Loopholes (a door inside upstream's published providers/pm package, a shadow path, TYPE_CHECKING) hide the coupling and were rejected. [up-fp] stays files=228 deleted_lines=878 heavy=1; the plan's section 'A fork-only seam for the publication' and the ledger row record it · handoff 2026-11-21 (w1118a-sw75-hm): w1118a-sw75-hm: closed DONE RT-FU-A-QA-COPY-REWRITES-THE-OWNERS-CHECKOUT-LAUNCHERS (de75e241e7) and RT-FU-A-PHONE-SIGNED-IN-TO-ONE-PROVIDER-GIVES-ITS-AGENTS-NO-MODEL (6508ff7b1a); RT-FU-A-HELPERS-FIXTURE-TURN-AND-A-QUEUED-FOLLOW-UP-ARE-REFUSED-AS-PROVIDER-UNAVAILABLE closed DONE f7b79bea5e under TASK-ONE-HERMES-ONE-PATH. Any mention of them on this line is stale. · handoff 2026-11-21 (review w1118a.77): `RT-A-CHATS-STANDING-GOAL-IS-ITS-OWN-THING-AND-UNTIL-DONE-IS-ONE-USER-OF-IT` passed with a rewrite (upstream's goal engine is the one engine) and waits BLOCKED on the TAKEN `RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT` · handoff 2026-11-21 (w1118a-prepush): FH-PREPUSH-TOUCHED-OVER-BUDGET-ON-THE-ROSTER-BYPASS-CONTRACT-FILE (filed by w1118a-sw74-hm above) is closed REFUTED, merged into FH-PREPUSH-TOUCHED-NATIVE-LARGE-RECOVERY-OVER-BUDGET (review w1118a.75), which closed DONE 1f174ff9ff: from the shared timing record the roster file (one ~34 s test) runs whole instead of sharding · handoff 2026-11-21 (w1118a-retireconv): w1118a-retireconv: RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT closed DONE e0b7134111, which woke RT-A-CHATS-STANDING-GOAL-IS-ITS-OWN-THING-AND-UNTIL-DONE-IS-ONE-USER-OF-IT to READY · handoff 2026-11-21 (w1118a-e1): after w1118a-e1 2026-11-21: filed `RT-FU-A-SWITCHED-OFF-PROVIDER-STAYS-OUT-OF-THE-PROVIDER-LISTS-SIGN-INS` (from Eternia's Qwen sign-in name row, which waited on it and is since closed DONE c675c5d0cd0; read in code and live, awaits a review batch); one subtask more than the counts that follow · handoff 2026-11-21 (w1118a-goal): after w1118a-goal 2026-11-21: closed DONE `RT-A-CHATS-STANDING-GOAL-IS-ITS-OWN-THING-AND-UNTIL-DONE-IS-ONE-USER-OF-IT` ed85d1c827 (one chat-goal loop, agent_runtime/chat_goal_loop.py; Until done is one user of it), so its mention here is history; woke Eternia `MC-A-SLASH-GOAL-SETS-A-STANDING-GOAL-IN-ANY-CHAT`; no new rows; one subtask fewer than the counts that follow · handoff 2026-11-21 (w1118a-rooms): closed DONE `RT-FU-AN-AGENT-ROOMS-LAUNCHER-REQUESTS-HAVE-NO-TEST` 963c03e620 (test-only: an agent room's queued app-function request rides the admitting Eternia connection with the room/task identity, red under the most-recent-declarer mutation), so its mentions here and on `TASK-ONE-HERMES-ONE-PATH` are history; `RT-FU-A-SAVED-PROFILE-CONVERSATION-OUTSIDE-A-GROUP-IS-KEPT-BUT-NEVER-BECOMES-AN-AGENTS-CHAT` set BLOCKED on the Windows census (`scripts/legacy_route_census.py` 23696e608e; this box pending=0) with its premise corrected: a route keeps no account scope on disk, so the reviewed start-up pass cannot be built and the recommended design adopts on the owner's connection; no new rows; one subtask fewer than the counts that follow · handoff 2026-11-21 (w1118a-connxs): after w1118a-connxs 2026-11-21: closed DONE `RT-FU-A-SWITCHED-OFF-PROVIDER-STAYS-OUT-OF-THE-PROVIDER-LISTS-SIGN-INS` f2113c1410 (a switched-off provider's login is skipped before its probe; read live on a Linux QA copy with the switch in the probed profile's config), so its mentions below are history; the switch in the serve root's config alone did not take on a QA copy (the seam `RT-FU-A-BUNDLED-INSTALLS-SWITCHES-HOLD-ON-EVERY-PROFILE` names); Eternia's Qwen sign-in name row owed the phone read (since closed DONE c675c5d0cd0); no new rows; one subtask fewer than the counts that follow · handoff 2026-11-21 (w1118a-lead): closed DONE `RT-FU-THE-SHIPPED-MISSION-LEAD-READS-NO-REPOS-RULES` f3b16d9e9f (read live on account C's lane namespace: the shipped lead placed in ws_default by a Home chat, the eternialauncher folder checked on it through Folder slots, its new chat's prompt carried '## eternialauncher — CLAUDE.md'; no code), so its mention on this line is history; filed `RT-FU-A-CHAT-WITH-AN-AGENT-ON-ITS-OWN-PROFILE-RUNS-WHEN-IT-IS-THE-FIRST-TURN-AFTER-HERMES-STARTS` and `RT-FU-A-CHAT-WHOSE-FIRST-TURNS-FAILED-SENDS-THE-AGENTS-FULL-PROMPT-AFTERWARDS` (both seen live, await a review batch); one subtask fewer and two more than the counts that follow · handoff 2026-11-21 (w1118a-switch): after w1118a-switch 2026-11-21: closed DONE `RT-FU-A-BUNDLED-INSTALLS-SWITCHES-HOLD-ON-EVERY-PROFILE` 54e22e8441 (landed 61c2456786; its mention above is history; the phone read of a second-profile turn is owed), filed `RT-FU-A-BUNDLED-DESKTOP-WRITES-ITS-PROFILE-SWITCHES-TO-ITS-CONFIG` and `RT-FU-A-BUNDLED-AGENT-PROFILE-TURNS-ON-LOCAL-MCP-SERVERS-ONLY-WITH-AN-APPROVAL` (both DECISION, passed by review w1118a.82); one subtask fewer and two more than the counts that follow · handoff 2026-11-21 (w1118a-goal): after w1118a-goal 2026-11-21 (2): Eternia `MC-A-SLASH-GOAL-SETS-A-STANDING-GOAL-IN-ANY-CHAT` closed DONE 664ed0107d5, read live with this queue's chat-goal loop (a plain chat continued once per judge; an Until done run stopped on /goal pause and clear), so its mention here is history; no new rows; counts unchanged · handoff 2026-11-21 (w1118a-stub): after w1118a-stub 2026-11-21: closed DONE RT-FU-A-CHAT-WHOSE-FIRST-TURNS-FAILED-SENDS-THE-AGENTS-FULL-PROMPT-AFTERWARDS 015c0a2a20 (so its mentions here are history; its Linux live read is owed and recorded on the closed row); no new rows; counts: one fewer open subtask · handoff 2026-11-21 (w1118a-reach): closed DONE `RT-FU-A-CHAT-WITH-AN-AGENT-ON-ITS-OWN-PROFILE-RUNS-WHEN-IT-IS-THE-FIRST-TURN-AFTER-HERMES-STARTS` on 901df41f03 with its Linux live read (first turn after serve start a Neko turn on a just-placed instance, fixture reply, second Neko turn too, no 4007); live read owed by `RT-FU-A-CHAT-WHOSE-FIRST-TURNS-FAILED-SENDS-THE-AGENTS-FULL-PROMPT-AFTERWARDS` (closed DONE 015c0a2a20) done 2026-11-21 on hermes 171d81f0ba, account C, model_fixture, fresh namespace e9a1b14b42: a fresh Neko chat's first turn was stopped (interrupted_during_api_call), the next send replied, its context record ctx_2aad608572f1c4b4 carries system_chars 22140 (not 48), and the chat's stored system_prompt in profiles/neko/state.db is NULL, not the mint stub; nothing filed; the mentions of both rows before this segment are history · handoff 2026-11-21 (w1118a-bundle): RT-FU-A-BUNDLED-AGENT-PROFILE-TURNS-ON-LOCAL-MCP-SERVERS-ONLY-WITH-AN-APPROVAL closed DONE da76b6b947 (follow upstream, no approval record); RT-FU-A-BUNDLED-DESKTOP-WRITES-ITS-PROFILE-SWITCHES-TO-ITS-CONFIG back to DECISION for the owner (option 1 writes the bundled switches into the namespace config.yaml the Developer Edition shares; recommends a narrowed option 2); new subtask RT-FU-A-BUNDLED-AGENT-CANNOT-START-A-LOCAL-MCP-SERVER-BY-WRITING-ANOTHER-PROFILES-CONFIG (READY, needs review); net counts: one subtask closed, one added · handoff 2026-11-21 (w1118a-cfgguard): after w1118a-cfgguard 2026-11-21: closed RT-FU-A-BUNDLED-AGENT-CANNOT-START-A-LOCAL-MCP-SERVER-BY-WRITING-ANOTHER-PROFILES-CONFIG DONE 1884f38db9 (bundled installs refuse write_file/patch to the root's and every profile's config.yaml, and to plugins/eternia-* copies under a home, via the eternia-harness pre_tool_call veto), so its mention here is history; no new rows; counts unchanged · handoff 2026-11-21 (w1118a-overlay): closed DONE `RT-FU-A-BUNDLED-DESKTOP-WRITES-ITS-PROFILE-SWITCHES-TO-ITS-CONFIG` ec37f4bbbd (owner ruling: the bundled edition holds the shipped profile's install-only switches in memory on every read, nothing written, local_runtime.enabled, delegation.worktree_isolation and auth.os_secure_store held out; read live on a bundled-stamped serve on a temp home), so its mentions in this line are history; filed `RT-FU-A-BUNDLED-INSTALLS-SWITCHES-READ-OUTSIDE-THE-READ-SEAM-HOLD-TOO` (read in code, awaits a review batch); one subtask fewer and one more than the counts that follow · handoff 2026-11-21 (w1118a-hsmall): w1118a-hsmall closed two subtasks: RT-FU-A-VIEW-ONLY-DEVICE-CANNOT-READ-AN-AGENTS-PROJECT-FILES DONE 78e8ee104c (the three agent-files verbs are console tier; Eternia mirror f072ae9d460), and RT-FU-A-BUNDLED-INSTALLS-SWITCHES-READ-OUTSIDE-THE-READ-SEAM-HOLD-TOO REFUTED 8f867fcfe7 (agent.environment_probe already goes through the seam; pinned by a test). The project-folder search row that was waiting on the tier row can start; two subtasks fewer than the counts on this line · handoff 2026-11-21 (w1118a-liveuse): after w1118a-liveuse 2026-11-21: closed DONE `RT-FU-A-HIDDEN-COPY-IS-IN-LIVE-USE-WHEN-IT-HOLDS-A-LIVE-CHAT-NOT-BY-A-14-DAY-WINDOW` 271ec6216a (the review w1118a.85 mention of it is history; the cleanup keeps a copy whose chat pointer names a live chat as live_chat and retires a pointerless copy holding only ledger chats; no date window); no new rows; counts unchanged · handoff 2026-11-21 (w1118a-args): w1118a-args 2026-11-21: closed RT-PHONE-FILE-TOOLS-ACCEPT-EVERY-DESKTOP-ARGUMENT DONE e001fab6da (phone file tools take every desktop argument; read through handle_function_call with a phone-shaped registry); the regex parent RT-PHONE-FILE-TOOLS-TAKE-THE-SAME-ARGUMENTS-AS-ON-DESKTOP-WITH-RIPGREPS-ENGINE-IN-PROCESS can now build on the search_files handler · after w1118a-emu3 2026-11-22: closed `RT-FU-A-REGEX-SEARCH-ON-THE-ANDROID-EMULATOR-RUNS-THE-SHIPPED-MATCHER` DONE 3bfe7ac796 (read live on the x86_64 emulator) and filed `RT-FU-RIPGREPS-MATCHER-LOADS-ON-A-PHYSICAL-ANDROID-PHONE` (BLOCKED on an owner phone sitting); counts unchanged · after review w1118a.91 2026-11-22: passed `RT-FU-A-DISPATCHED-HELPERS-APPROVAL-EXPIRES-UNSEEN-IN-60-SECONDS` (since closed DONE 626b56a694 by w1118a-helperappr, archived, so its mention here is history; its architecture, file map and security read on the row, the owner's two rulings built as the lead's policy answering for its helper) and re-read `RT-FU-A-PLACED-INSTALL-LISTS-A-SECOND-UNMARKED-BASE` (Eternia `TASK-BUNDLED-AGENTS-STAY-ONE-AGENT`'s, READY: its premise is decided by an Eternia live read); no rows filed or closed; counts unchanged · handoff 2026-11-22 (w1118a-pick): closed RT-FU-A-CHAT-OPENED-ON-AN-AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW DONE 69703fdb0a (option b: a bare-name open is placed, an idle instance takes the selected chat, a new placement announces persona_instance.created; landed f0bf07d7f4); filed RT-FU-A-PLACED-AGENTS-LENS-TRIGGER-AND-HARNESS-QUERY-ARE-READ-LIVE-IN-ETERNIA (LIVE CHECK, the QA read carried from the readers row, not yet reviewed); Eternia golden copy owed as launcher MC-FU-ETERNIAS-STREAM-GOLDENS-CARRY-THE-PLACEMENTS-NEW-ANNOUNCE · handoff 2026-11-22 (w1118a-coord): RT-FU-A-PLACED-INSTALL-LISTS-A-SECOND-UNMARKED-BASE closed REFUTED 09f364a46c (one Base seen live by w1118a-agentsA); mentions of it above are history; one subtask fewer · handoff 2026-11-22 (w1122b-hmcreate): main lane w1122b-hmcreate closed RT-FU-A-NEW-AGENT-MADE-WITH-NO-WORKSPACE-HAS-NO-INSTANCE-UNTIL-IT-IS-PLACED and RT-FU-CREATE-INDEPENDENT-COPY-LEAVES-AN-INSTANCE-PLACED-NOWHERE DONE eb70a3779c as one change (an unseated runtime.agent.create makes the template only; read live through hermes' CLI in an isolated namespace); their mentions above are history; Eternia reader owed as launcher MC-FU-A-COPY-MADE-WITH-NO-WORKSPACE-IS-SHOWN-AS-THE-NEW-AGENT-IT-IS (6d27d2fbe7e, awaits review; land it before the hermes primary is fast-forwarded past eb70a3779c). Open subtasks now 9: RT-FU-AN-ETERNIA-PRESS-AFTER-A-CHAT-TURN-IS-JUDGED-AS-THAT-CHATS-AGENT (TAKEN w1122b-hmpress, then its read of RT-FU-A-PROVIDERS-OWN-REFUSAL-CODE-INSIDE-ITS-ERROR-DETAILS-IS-DROPPED, LIVE CHECK); RT-FU-A-PLACED-AGENTS-LENS-TRIGGER-AND-HARNESS-QUERY-ARE-READ-LIVE-IN-ETERNIA (LIVE CHECK, Eternia lane w1122b-agentsD); RT-FU-A-PHONE-SERVE-STARTS-NO-WORK-GIT-OR-MESSAGING-STEP-ITS-PROFILE-SWITCHES-OFF (LIVE CHECK, emulator lane); RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH (owner GitHub step); RT-FU-RIPGREPS-MATCHER-LOADS-ON-A-PHYSICAL-ANDROID-PHONE and its Android fallback waiter (owner phone); RT-SCHEDULE-SYNC-AND-KNOB-2 and RT-MESSAGING-DISCORD-THROUGH-UPSTREAM-CONNECTOR (DEFERRED, owner) · handoff 2026-11-22 (w1122b-coord): w1122b-hmpress closed RT-FU-AN-ETERNIA-PRESS-AFTER-A-CHAT-TURN-IS-JUDGED-AS-THAT-CHATS-AGENT DONE 220ed9afac and RT-FU-A-PROVIDERS-OWN-REFUSAL-CODE-INSIDE-ITS-ERROR-DETAILS-IS-DROPPED DONE 9ef9e164fa; mentions of both above are history; two subtasks fewer · handoff 2026-11-22 (w1122b-emu4): 2026-11-22 w1122b-emu4 (emulator sitting): closed DONE RT-FU-A-COMPUTER-USING-A-PHONES-AGENTS-IS-HANDED-THE-PICTURES-IN-THE-CHATS-IT-MAY-READ (79c56e829e), RT-FU-A-COMPUTER-GIVEN-RUN-CHATS-OPENS-THE-CHAT-IT-STARTED-AND-STARTS-ONE-BY-AGENT (9beb9d50c5), RT-FU-A-PHONE-CHANGING-A-COMPUTERS-LEVEL-KEEPS-ITS-CREDENTIAL-AND-ITS-ACCEPT (f3c838e433), read live through Eternia; mentions of them above are history

## Design-fix tasks — 2026-11-15 (review batch w1115e.9, B59; filed by lane w1115e-dfile)


## Design-fix tasks — 2026-11-15 (review batch w1115e.8, B58; filed by lane w1115e-dfile)


## Ownership refresh — 2026-10-08

The 2026-10-07 sol-runtime worker is idle after its completed batch; the coordinator finished reviewing the waves. Its eight unfinished claims below are released before reassignment. Release does not mark work done or discard prior branch changes, PENDING verdicts, prerequisites or capture evidence. New work must take a fresh claim. The later daily-upstream lane is a separate assignment.

Mission Control is one surface across two repos. **This file holds the rows whose fix lives in this repository**; the launcher's half is `EterniaLauncher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md`, and a finding that needs both sides is filed on the side that must move first, with the other side named in the row. Ruling: [[0012 — The hermes half of Mission Control is queued here, split by ownership]] (amends [[0011 — One brain per repo, one Mission Control queue in the launcher]]).

Rows are one line and a pointer; claim with `**TAKEN <date> <who>**` before starting; the landing commit deletes the row; a ` · VERDICT <date>:` suffix is an owner decision, not lane work. Repo-relative paths are this repo's; another repo's file is cited with its prefix in backticks (`EterniaLauncher/…`).

**The three headings are the [[Fork Boundary Map]]'s three kinds of file**, and they decide what a lane may do:

| heading | what it means | what a lane does |
|---|---|---|
| Fork-owned | the file is absent from `upstream/main` (`agent_runtime/`, `hermes_cli/harness*`, fork-only modules and tests) | refactor freely; never conflicts on merge |
| Seams | an upstream file the fork already edits (`gateway/hosted_rooms.py`, `agent/credential_pool.py`, `hermes_cli/auth.py`, `hermes_cli/codex_models.py`, …) | ADDITIVE edits only, one import and one call at a stable point; every sync conflicts here |
| Upstream-owned | an upstream file the fork does not touch | never edited here: a caller-side memo or seam on our side, a marker, or an upstream issue/PR |

Rows below were moved verbatim from the launcher queue on 2026-09-22 (their provenance headings are kept as sub-headings). Fork-hygiene findings the launcher queue carried (CI, the suite, the mutation gate, upstream reds) went to [[fork-hygiene-queue]] in the same commit.

## Fork-owned

### Owner request — 2026-11-25 (saved chat title)


- **`RT-FU-THE-CHAT-LIST-AND-HISTORY-RECOVERY-LOAD-WHILE-ANOTHER-CHAT-IS-BUSY` — The chat list, Chat history and a chat's recovery information load while another chat is busy, instead of "Conversations could not be loaded" and "Recovery information could not be loaded"** · group: runtime-followups · task in Eternia: `TASK-MISSION-CONTROL-FOLLOWUPS-7` · reported by the owner 2026-11-23 15:53 (Eternia b796063b76, serve e5c81cd4a130), not seen by the filer: after a serve restart with a chat's notice turns still looping, the Chat panel said "Conversations could not be loaded. Try again.", Chat history was empty and Active agents listed only "New chat" rows; the recovery banner ("Recovery information could not be loaded") showed on every launch since 2026-11-22 with Eternia logging `[ConsoleHistory] history_unavailable stage=runtime reason=rpc_timeout` · seen in a QA copy 2026-11-23 (same serve code, no loop, stagec-smoke): the list loaded, no error — not reproduced without the load · read in code: `runtime.operator.conversation.list`, `...history.pending` and every console inspection are deferred replies run on the serve's SHARED lane (`hermes_cli/harness_parts/serve/request_pool.py`, 4 workers), the same lane as every non-turn argv request; the serve logged nothing for a deferred reply, so the owner's agent.log had no line for either read · guess: argv work waiting on the looping chat held the shared workers · fix: the reads run on a read lane of their own (`serve_rpc.protocol.defer_read`, `RequestPool.submit_read`), and a wait or run past 1 s on either lane logs `shared_lane_slow lane= label= queue_ms= run_ms= busy_at_submit=` · READY 2026-11-23 · done when: with every shared worker held, the chat list still answers (test `tests/agent_runtime/test_shared_lane_slow_receipt.py`), and the owner's Chat panel lists their chats after a restart · handoff 2026-11-23 (w1123k-chatissues): landed 7eb9bf3f7283 (read lane + shared_lane_slow receipt) and 52066bfcad16 (read lane narrowed to the list, conversation.read, history.pending and history.origin after the live receipt showed conversation.models at 15954 ms); tests red under their mutations; live on a Windows QA copy at 7eb9bf3f7283: the Chat panel lists a new chat, no error; owed: the owner's Chat panel after their serve restarts on 52066bfcad16 or later · **TAKEN 2026-11-23 w1123k-chatissues on DESKTOP-QJ7DDV2 as nekwo in w1123k-chatissues**


### Filed on arrival — 2026-11-23 (owner request: the operator can dismiss an agent's question card)

### Filed on arrival — 2026-11-23 (review w1122d.14: the owner's QR and pasted-code re-pair parity ruling)


### Filed on arrival — 2026-11-22 (Eternia lane w1122d-phonechat: the agent chat doors on a computer using a phone's agents)


### Filed on arrival — 2026-11-22 (Eternia lane w1122g-serveboot: `MC-AGENT-RUNTIME-IS-READY-SOONER-AFTER-LAUNCH`, the serve's own share of a cold start)


### Filed on arrival — 2026-11-18 (lane w1118-slotgitinit: Eternia's slot menu "Create repository…" on a folder with no git)


### Filed on arrival — 2026-11-16 (Eternia lane w1116b-prov: the hermes half of `MC-PROVIDER-SIGNIN-FIRST-TRY-FAILS`)


### Filed on arrival — 2026-11-17 (Eternia lane w1115e-pv: the live read of `RT-FAILED-TURN-ROW-DROPS-ITS-ERROR-SURFACE`)


### Filed on arrival — 2026-11-16 (Eternia lane w1115e-pv: the hermes halves of `MC-PROVIDER-USAGE-REPORT-LEAVES-OUT-A-CONNECTED-ACCOUNT` and `MC-PROVIDER-OUT-OF-USAGE-REPLY-SAYS-NOT-PROCESSED`)



### Filed on arrival — 2026-11-16 (plan lane w1115e-dw: the slices of `docs/agent-runtime-harness/planned/phone-realm-sync-dulwich-2026-11-16.md`)


### Filed on arrival — 2026-11-16 (lane w1115e-fh3: the build slices of the accepted slot setup recipe design)


### Filed on arrival — 2026-11-15 (review batch w1115e.10, REVIEW_W1115E_B60: the hermes half of Eternia `MC-LENS-OPEN-PANEL-MISSES-A-LATER-POLL`)

### Filed on arrival — 2026-11-15 (review batch w1115e.4, REVIEW_W1115E_B54 lane H2: the hermes halves of two Eternia surface rows)


### Filed on arrival — 2026-11-15 (lane w1115c-h2: tracing `FH-CHAT-REPLY-LANES-START-FRAME-WAIT-RED-UNDER-LOAD`)

### Filed on arrival — 2026-11-15 (review batch w1114a.43, REVIEW_W1114A_B42)


### Filed on arrival — 2026-11-15 (review batch w1114a.42, REVIEW_W1114A_B41: the gap w1114a-h2 noted after 3025cd1128)


### Filed on arrival — 2026-11-14 (lane w1114a-hplan: the live reads of `RT-RUNNING-CHAT-TURN-CARRIES-PLAN-PROGRESS` and `RT-TODO-STATE-KEEPS-STEP-PARENT`)


### Filed on arrival — 2026-11-14 (owner in chat, an Eternia session auditing Intelligence → Connected messaging)


### Filed on arrival — 2026-11-13 (lane w1113-slotclonehome: Eternia `MC-SLOT-JOIN-ONE-PROMPT-SETUP`, the Harness half)


### Filed on arrival — 2026-11-12 (lane w1112b-hm4: review batch w1112b-5 §2, §9, §10)


### Filed on arrival — 2026-11-12 (lane w1112b-hm3: review batch w1112b-4 §3, §6)


### Filed on arrival — 2026-11-12 (lane w1112b-hm2: review batch w1112b-3 §2, §4, §5)


### Filed on arrival — 2026-11-12 (lane w1112b-hm: Eternia `COMP-D2-EXIT-PROOF`'s menu pick, relayed by w1112b-engine)

### Filed on arrival — 2026-11-12 (lane w1112b-hmremote: review batch w1112b §2, Eternia `TASK-WORKSPACE-ABSORBS-PROJECTS`)

### Filed on arrival — 2026-11-12 (Eternia lane w1112b-models: `MC-REGENERATE-MODEL`)

### Filed on arrival — 2026-11-12 (lane w1112b-swfu-hm: Eternia `COMP-WORK-START-FROM-A-CHAT-FOR-ANYONE`, the Harness half)


### Filed on arrival — 2026-11-12 (lane w1112b-ctt-hm2: Eternia `MC-NATIVE-ACCEPT-REPAIRS` step 4)


### Filed on arrival — 2026-11-12 (lane w1112b-hm-turn5: what Eternia lane w1112b-turn6 read live of a steered Work turn)


### Filed on arrival — 2026-11-12 (lane w1112b-hm-realm2: closing the realm move rows)


### Filed on arrival — 2026-11-12 (lane w1112b-hm-leftrealm: closing `RT-LEFT-SERVER-REALM-STAYS-LISTED`)


### Filed on arrival — 2026-11-12 (lane w1112b-hm-realm: the owner's ruling on `MC-MANAGE-WS-REALM-ARCHIVE`)


### Filed on arrival — 2026-11-12 (wave w1112a: the owner's own read of Details' Tasks card)


### Filed on arrival — 2026-11-12 (Eternia lane w1112b-worklive2, live on hermes 7bb8dbd9f6: `MC-SUBAGENT-SMOKE`)


### Filed on arrival — 2026-11-12 (Eternia lane w1112b-work3, live on hermes 7bb8dbd9f6: the two shared-work live checks)


### Filed on arrival — 2026-11-12 (Eternia lane w1112b-work2: `COMP-WORK-V1-DECIDE-SCHEDULES`, `COMP-WORK-V1-DECIDE-GOAL-MODE`)



### Filed on arrival — 2026-11-10 (lane w1110c-hmboot: `RT-HARNESS-SERVE-COLD-BOOT`)


### Filed on arrival — 2026-11-09 (Eternia lane w1109a-workpill: `COMP-WORK-WAVE-STARTED-AFTER-LANES-ENDED`)


### Filed on arrival — 2026-11-09 (Eternia lane w1109a-console3: the Harness card places notices by their title)

### Filed on arrival — 2026-11-09 (lane w1109a-hm-2: live check of `RT-WORK-DEFAULT-BRAIN-HEAL-STALE-CHECKOUT`)


### Filed on arrival — 2026-11-08 (lane w1108c-hm-reds-fork: daily full-run load flakes, `FH-W1108C-WAVE-END-REDS`)


### Filed on arrival — 2026-11-10 (launcher lane w1110a-office: `MC-PROFILE-NAME-REVERTED-ON-RELAUNCH`)


### Filed on arrival — 2026-11-08 (launcher lane w1108c-work: `COMP-WORK-ADD-TASK-HARNESS-NOT-CONFIRMED`)


### Filed on arrival — 2026-11-08 (launcher lane w1108c-mc-console: `MC-USAGE-PROBE-PROCESS-PROFILE-NOT-AGENT`)


### Filed on arrival — 2026-11-06 (lane w1106a-hm: RT-NO-MODEL-CHAT-SENDS-AND-404S)


### Filed on arrival — 2026-11-04 (launcher lane w1104a-mc-board: `MC-BOARD-DRAG-USE-WORK-MOVE`)


### Filed on arrival — 2026-11-04 (launcher lane w1104a-mc-runtime: `MC-REALMLESS-WORKSPACE-UNREACHABLE`)






### Filed on arrival — 2026-11-03 (launcher planning lane w1103a-p-work-v1: the Work board — truth, waves, the Intelligence mount, metrics)

### Filed on arrival — 2026-11-03 (lane w1103a-h1: RT-WORK-WORKSPACE-BRAIN-KEPT)


### Filed on arrival — 2026-11-02 (launcher planning lane w1101h-p-archive: closed rows archived, not deleted)


### Filed on arrival — 2026-11-02 (lane w1101g-h: work.list reads every board)


### Filed on arrival — 2026-11-02 (launcher lane w1101f-mcq: Board › Queues after Create brain, w1101d-live)


### Filed on arrival — 2026-11-01 (launcher planning lane w1101d-p-groups: queue row groups)


### Filed on arrival — 2026-11-01 (lane chat-rows: Neko calculator chat, `persona chat history` transcript audit)


### Filed on arrival — 2026-11-01 (owner: folder-slot context file toggles)


### Profile artwork — 2026-11-01 (owner approved)



### Filed on arrival — 2026-10-31 (launcher plan MC-WORKSPACE-TODO-ALL-PROJECTS, owner-approved)


### Filed on arrival — 2026-10-31 (owner sitting: the launcher's Board › Queues refused `branch_missing`)


### Filed on arrival — 2026-10-31 (lane w1031d-h)


### Filed on arrival — 2026-10-31 (launcher planning lane w1031c-plan)


### Filed on arrival — 2026-10-30 (owner: generated-tree parity with coding-harness file tools)


### Independent agent creation — 2026-11-18


### Shared character assignment — 2026-10-30



### Filed on arrival — 2026-10-30 (launcher planning lane w1030p-mcaddr: `MC-ADDRESS-VALUE-LAUNCHER`)


### Filed on arrival — 2026-10-29 (lane w1029c-h-a)


### Filed on arrival — 2026-10-29 (landing w1029c-h-land)


### Filed on arrival — 2026-10-29 (landing w1029b-h-land)


### Filed on arrival — 2026-10-29 (lane w1029b-h-proj)


### Filed on arrival — 2026-10-29 (lane w1029a-h-fork)


### Filed on arrival — 2026-10-29 (lane w1029a-h-proj, the Project slot slices)


### Filed on arrival — 2026-10-29 (launcher planning lane w1029p-genui)


### Filed on arrival — 2026-10-28 (planning lane w1028p-taskbound)

### Filed on arrival — 2026-10-28 (lane w1028p-officestorm, the page-open storm plan)


### Filed on arrival — 2026-10-27 (orchestrator, from lane w1027k-h-rt)


### Filed on arrival — 2026-10-29 (lane w1029a-h-rt-b)


### Filed on arrival — 2026-10-27 (launcher lane w1027k-plan-host)


### Filed on arrival — 2026-10-27 (lane w1027k-h-local)


### Filed on arrival — 2026-10-27 (lane w1027j-h-tri-b, planned/ triage)


### Filed on arrival — 2026-10-27 (lane w1027j-h-tri-a, planned/ triage)


### Filed on arrival — 2026-10-27 (lane w1027f-h-rt, w1027g-h-fix)


### Filed on arrival — 2026-10-27 (lane w1027b-h-fix)


### Lens plan reconciliation — 2026-10-26 (codex-lens-status)

Reconciled against the built code and the plan, not inferred from an absent old row. Optional branches retain their decision/deferral gates. Evidence and coverage: `docs/agent-runtime-harness/planned/eternia-lens-in-hermes.md` § Current implementation and queue coverage.


### Filed by plan — 2026-11-14 (lane w1114a-lensrows: the owner-approved Lens act/investigate design)


### Filed on arrival — 2026-10-26 (next-prompt implementation: remaining qualification)


### Filed on arrival — 2026-10-26 (launcher lane w1025b-mc)


### Filed on arrival — 2026-10-26 (lane w1025b-hlive, live sitting)


### Filed on arrival — 2026-10-25 (lane w1025a-hermes)


### Filed on arrival — 2026-10-25 (naming map verified against the owner's account namespace)


### Filed on arrival — 2026-10-25 (owner's Neko trial audit, turn `agent-chat-send-4743c92d-af53-4bbb-ab40-5438eaa74895`)


### Filed on arrival — 2026-10-24 (Projects repository TODO audit)


### Filed on arrival — 2026-10-24 (launcher lane w1024q-mc)


### Filed on arrival — 2026-10-23 (TODO / Work connection audit)


### Filed on arrival — 2026-10-22 (land w1022b)


### Filed on arrival — 2026-10-22 (land w1022a)


### Filed on arrival — 2026-10-21 (lane w1021j-bundle, branch `w1021j/bundle`)

- **`RT-PHONE-TLS-TRUST-UNPROVEN` — Nobody has shown that the agent engine on a phone can verify the websites and providers it connects to** · group: mission-control-on-mac · fork / `agent/ssl_verify.py::install_truststore` · read in code, not reproduced: TLS trust is pointed at the OS store through the `truststore` library, which sends every OS that is not Windows or macOS to its OpenSSL arm (read in pip's vendored copy, not the locked version), and that arm looks for OpenSSL's default paths or a short list of Linux certificate files; `certifi` is in the phone closure but nothing selects it · guess: none of those files exists on a phone, so the trust store is empty and every HTTPS call is refused · guess: the fix is to point `SSL_CERT_FILE` at certifi's bundle under the phone profile · done when: an HTTPS request to a provider succeeds and one to a host with an untrusted certificate is refused, on an Android emulator and an iOS simulator, with the phone profile · was LIVE CHECK 2026-11-19: on the Android x86_64 emulator with the phone bundle, an HTTPS request to a provider succeeds and one to self-signed.badssl.com is refused (the iOS simulator half needs a Mac) · reviewed 2026-11-15 w1115p.1 · unblocked 2026-11-17: `RT-PHONE-EMULATOR-TARGETS` closed DONE c6da3eebc358 (the x86_64 bundle and a recipe to run it on the emulator are on `RT-PHONE-PILLOW-ANDROID`; the iOS simulator half needs a Mac) · was BLOCKED 2026-11-15 on `RT-PHONE-EMULATOR-TARGETS` · handoff 2026-11-19 (w1118a-hphone): built 5374a58860: `agent_runtime/phone_tls_trust.py::ensure_phone_tls_trust` exports certifi's bundle as SSL_CERT_FILE on sys.platform android/ios (unless the host set SSL_CERT_FILE/SSL_CERT_DIR), called in `EmbeddedServe.start`; read on Linux with a simulated phone (OpenSSL defaults and truststore's file sweep emptied): before, urllib to openrouter.ai refused SSLCertVerificationError; after, urllib and resolve_httpx_verify's httpx 200, self-signed.badssl.com refused by both. left: the emulator read (lane w1118a-phoneqa holds the emulator this wave) and the iOS simulator read (needs a Mac, REQUIRES macos for that half) · handoff 2026-11-19 (w1118a-phoneE): re-read on the Android x86_64 emulator 2026-11-19 (Eternia debug APK ad11dbe861 with the embedded engine, bundled-phone 73b1c13115, which holds 5374a58860): the trust half holds — the phone engine cloned https://github.com/ArcadiaLabsLLC/eternia-qa-realm.git (dulwich over urllib3) and fetched it again on Check now, both verified connections from inside the app (realm record, clone at 65900af713, checked_at moving); the refusal half (self-signed.badssl.com refused) was not read: no route from Eternia sends the phone engine to an arbitrary host, and the iOS half still needs a Mac; stays LIVE CHECK for the refusal read; evidence EterniaLauncher/docs/stages/qa-reboot/live/2026-11-19/RT-PHONE-REALM-SYNC-LIVE-ON-EMULATOR/w1118a-phoneE/README.md · review w1118a.34: re-read after w1118a-phoneE — the trust half is seen live (two verified HTTPS connections from the phone engine: the realm clone and its re-fetch); what is left on Android is the refusal half, and no Eternia route sends the phone engine to an arbitrary host (seen by phoneE); the iOS half still needs a Mac (REQUIRES macos for that half, unchanged) · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.34 D9: read the refusal through a product route, no new code: first a custom provider in Eternia's Settings (`custom_provider_dialog.dart`) whose base URL is `https://self-signed.badssl.com/v1`, whose model read on the phone runs in the in-app engine (Eternia 0b9b1ec676, phoneG: Connections reads a provider's models from the in-app engine — read in its commit title, not traced; the lane confirms the request leaves the engine, not Eternia's Dart client, before it counts) and must fail with a certificate error; if that read is served by Dart, the fallback is the realm route — a private staging test repository's realm whose remote points at `https://self-signed.badssl.com/` (staging test repos and staging realms are allowed to lanes, owner 2026-11-14), whose Check now must fail with a certificate verification error, not a 404; either way the read names the exception text the engine logged; rejected: a QA hook that makes the phone engine fetch any URL (a shipped fetch-anything surface in the engine for one read, and it would prove the hook's HTTP client, not the paths users take) · architecture: no code; a live read on the Android x86_64 emulator with the phone bundle that holds 5374a58860; evidence beside phoneE's under `EterniaLauncher/docs/stages/qa-reboot/live/2026-11-19/` · same-file sweep (runtime queue): `RT-PHONE-REALM-SYNC-LIVE-ON-EMULATOR` and `RT-PHONE-BUNDLE-LEAVES-OUT-THE-HARNESS-SKILLS-A-REALM-PULL-INSTALLS` share the emulator sitting — lane w1118a-hbundle takes this read after its realm reads, in the same sitting · reviewed 2026-11-19 w1118a.34 · handoff 2026-11-19 (w1118a-hbundle): w1118a-hbundle checked both of review w1118a.34 D9's routes before the read and neither sends the phone engine to an arbitrary host (read in code, Eternia 13ecf8dd42, hermes f38b8c32f5, eternia-backend main): (1) Settings' custom provider (`lib/features/account/tabs/settings/custom_provider/custom_provider_dialog.dart`) is a MEDIA search provider (`CustomMediaProviderConfig`, a URL template; its Test runs `CustomProviderTestSearch` -> `MediaSearchPage` in Dart), not a model provider, so its request never leaves the engine; and phoneG's Connections model read (Eternia 0b9b1ec676, hermes 8b53197eb0 `runtime.provider.models`) answers models.dev catalog entries by id from `agent/models_dev.py::fetch_models_dev()`, never a provider's own base URL; no Eternia screen sets a model provider base_url on the phone; (2) a server realm's remote is the backend's `clone_url_for` (`eternia-backend/realms/github.py`: always `https://github.com/<repo>.git`), which hermes adopts as `sync_manifest_ref` (`agent_runtime/realm_sync/git.py::_take_server_credential_url`), so no staging realm can point at self-signed.badssl.com without new backend code. The trust half stands, re-read this sitting: the phone engine cloned, fetched, pushed (publish `eae3ffd`, `c14a734`) and pulled github.com over HTTPS many times (RT-PHONE-REALM-SYNC-LIVE-ON-EMULATOR). Left: a route for the refusal half needs a new ruling — e.g. a model-provider custom endpoint the phone engine itself calls, or a QA-only fixture; the rejected fetch-anything hook stays rejected; iOS half still needs a Mac · review w1118a.36: hbundle's reading of both D9 routes is confirmed — the Settings custom provider is a media-search provider tested in Dart, `runtime.provider.models` reads only models.dev, and a server realm's remote is always `https://github.com/<repo>.git` (backend `clone_url_for`); no product path sends the phone engine to a host Eternia names · RULED 2026-11-19: owner said "when there is a decision for this session, do an analysis on it and go with reccomended" — review w1118a.36 D5: the Android half closes on the trust read already seen (the phone engine's verified clone, fetch, push and pull of github.com) plus a hermes test of the refusal: the refusal does not depend on the device — every client the engine uses verifies with CERT_REQUIRED against the anchors it is given, and which anchors a phone has (the device-dependent part) is what the trust read proved; so `tests/agent_runtime/test_phone_tls_trust.py`'s simulated-phone child (which already refuses an untrusted private CA through urllib and httpx, no network) adds the realm sync client, `git_dulwich._BrokeredHttpClient` (dulwich over urllib3, the client the trust read used): it completes the handshake with the trusted local server (any error is git's, not the certificate's) and is refused the untrusted one with a certificate verification error, through `_wire`'s typed refusal; killing mutation: the brokered client built with `http.sslVerify` false reds the refusal assertion; rejected: a QA hook that fetches any URL (still rejected — a shipped fetch-anything surface), a new model-provider base URL screen on the phone or a backend realm remote override just for this read (new product scope for one read), self-signed.badssl.com in a test (network in a unit test; a local server proves the same), and running the test on the emulator (the device adds nothing the trust read did not) · done when (Android half, replaces the emulator refusal read): that test passes and its red is recorded; then this row goes LIVE CHECK for the iOS simulator half only, with `REQUIRES macos` · architecture: test only, `tests/agent_runtime/test_phone_tls_trust.py`; no product code · same-file sweep (runtime queue): no other open row names that test or `phone_tls_trust.py` · reviewed 2026-11-19 w1118a.36 · LIVE CHECK 2026-11-19: on an iOS simulator with the phone profile and the phone bundle that holds 5374a58860, read that the phone engine reaches a provider (or clones the QA realm) over HTTPS with a verified certificate, and that a host with an untrusted certificate is refused; the Android half is closed (see the w1118a-htls handoff) · handoff 2026-11-19 (w1118a-htls): the Android half is closed (review w1118a.36 D5): the trust half was seen live on the Android x86_64 emulator (w1118a-phoneE and w1118a-hbundle: the phone engine cloned, fetched, pushed and pulled https://github.com/ArcadiaLabsLLC/eternia-qa-realm.git through dulwich over urllib3, verified); the refusal half is a test, 8ae3448ca6: tests/agent_runtime/test_phone_tls_trust.py's simulated-phone child (no OS store, certifi = a private CA) now also clones through DulwichSyncGit (git_dulwich._BrokeredHttpClient via _wire), reaches the trusted local server (fails on git's answer, not the certificate) and is refused the untrusted one with CERTIFICATE_VERIFY_FAILED, beside urllib and httpx; no network; killing mutation _BrokeredHttpClient built with http.sslVerify false reds 'the realm client trusted a CA nothing names' (1 failed, 8 passed), restored 9 passed; left: the iOS simulator half, which needs a Mac · REQUIRES macos · RULED 2026-11-22: owner said "yes go as reccomended" — w1122b owner list item 5, option (a): the iPhone and Mac rows of the phone work move to Eternia `TASK-MISSION-CONTROL-ON-MAC` so the Android phone task can close (a host never holds a feature task open); not taken: (b) keep them where they were until a Mac sitting · handoff 2026-11-22 (w1122b-rulings): moved from Eternia `TASK-PHONE-HARNESS` to Eternia `TASK-MISSION-CONTROL-ON-MAC` (`group: mission-control-on-mac`; hermes has no Mac task of its own, and a task may hold subtasks in any brain) — its Android half is closed (w1118a-htls), so only the iOS simulator read is left; its status is kept · reviewed 2026-12-21 w1224.1 (only the iPhone read on a Mac is left)

### Filed on arrival — 2026-10-21 (land w1021i)


### Filed on arrival — 2026-10-21 (lane w1021h-rpc, branch `w1021h/rpc`)


### Filed on arrival — 2026-10-21 (lane w1021h-cli, branch `w1021h/cli`)


### Filed on arrival — 2026-10-21 (launcher lane w1021f-qa-isolation)


### Filed on arrival — 2026-10-21 (launcher lane w1021e-mc-windows)


### Filed on arrival — 2026-10-21 (launcher landing land-w1021c)


### Filed on arrival — 2026-10-21 (launcher plan lane w1021c-plan-mc)


### Filed on arrival — 2026-10-20 (launcher landing land-w1020u review)


### Filed on arrival — 2026-10-20 (launcher lane w1020t-mc-slots)


### Filed on arrival — 2026-10-20 (launcher lane w1020r-mc-office)


### Filed on arrival — 2026-10-20 (launcher lane w1020r-mc)


### Filed on arrival — 2026-10-20 (launcher lane w1020r-dist)


### Filed on arrival — 2026-10-18 (land w6)

### Filed on arrival — 2026-10-18 (lane w6-misc, branch `w6/misc`)

### Filed on arrival — 2026-10-18 (land w5)


### Filed on arrival — 2026-10-18 (land w4)


### Filed on arrival — 2026-10-18 (lane w4-fold, branch `w4/fold`)


### Filed on arrival — 2026-10-18 (landing land-w2)

### Filed on arrival — 2026-10-16 (lane r-realm-lens, branch `q/r-realm-lens`)


### Filed on arrival — 2026-10-16 (build lane h-bundle-speed, branch `build/h-bundle-speed`)


### Filed on arrival — 2026-10-16 (build lane h3-runser, branch `build/h3-runser`)


### Filed on arrival — 2026-10-16 (build lane h1-lineage)


### Filed on arrival — 2026-10-16 (build lane h4-seeds)

### Filed on arrival — 2026-10-16 (release merge v0.22.2, daily branch at upstream acc3cada0da)




### Filed on arrival — 2026-10-15 (launcher lane w1015i-mc)


### Filed on arrival — 2026-10-15 (orchestrator: QA bundle build under load)


### Filed on arrival — 2026-10-15 (owner sitting: first real QA bundle build)


### Filed on arrival — 2026-10-15 (owner sitting: send-prep live proof)





### Filed on arrival — 2026-10-15 (lane w1015h-prov)


### Filed on arrival — 2026-10-15 (launcher lane w1015h-misc-l)


### Filed on arrival — 2026-10-15 (launcher lane w1015h-mc-l)


### Filed on arrival — 2026-10-15 (lane w1015h-comp-l)


### Filed on arrival — 2026-10-15 (lane live-qa)


### Filed on arrival — 2026-10-15 (lane w1015h-rt-h)

### Filed on arrival — 2026-10-15 (audit lane a1015-hrt)


### Filed on arrival — 2026-10-15 (lane w1015b-rt-h)


### Filed on arrival — 2026-10-14 (Console execution controls)





### Filed on arrival — 2026-10-12 (composer thinking meter)


### Filed on arrival — 2026-10-11 (lane h-s17, one-action-layer S17)


### Verified Console history PR #7 follow-up — 2026-10-11





### Filed on arrival — 2026-10-10 (D2.07 redesign, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (guard fix, build batch 2 C1–C4, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (build batch 1, build-1011-B1..B5, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (Fable design sweep D1–D3, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (fork-fixable sweep lane-1011, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (queue sweep lane-1010, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (release merge v0.21.6 reds)


### Filed on arrival — 2026-10-09 (owner report: "this chat I cannot delete")

### Filed on arrival — 2026-10-09 (owner report: Agent Console silent after the toolvis 1b landing)

### Filed on arrival — 2026-10-08 (launcher lane opus-qa-hygiene)

### Filed on arrival — 2026-10-08 (gateway restart after a live-checkout fast-forward)

### Filed on arrival — 2026-10-08 (owner ask: capability vs. cost-trim quietness, Neko QA-build turn)

### Filed on arrival — 2026-10-08 (warm send-prep integration review, `196ec6159d`)

### Filed on arrival — 2026-10-08 (GenUI comparison turn audit, Amelia turn `agent-chat-send-db7a2d34-731b-4cc8-bc0b-d00b7394f753`)

- 2026-10-08 evidence for the GenUI selection row below: with the eager pair delivered (runtime `94043a1a42`, listing `26 core/visible tools kept, 18 deferred` at 13:23:09), the first-response path still did not call `launcher_generated_list` directly — the turn loaded five skills (`launcher-generated-ui`, `harness-dev-delivery`, `harness-continuity`, `harness-runtime-model`, one not found; ~44 KB of skill text), searched, described, queried the roster, took the wrong door, then relayed to a peer and burned the rest of the 240 s on the deadlock row above. The profile-local skill is a second copy of the tool contract (it says "discover with `launcher_generated_list`" without saying it is direct); F2 of the launcher audit stands.


### Filed on arrival — 2026-10-07 (GenUI selection audit)





### Filed on arrival — 2026-10-07 (native turn anchor carrier)


### Filed on arrival — 2026-10-07 (latency source recheck)



### Filed on arrival — 2026-10-06 (lane h-slim-prompt)


### Filed on arrival — 2026-10-06 (lane h-pool-starve)


### Filed on arrival — 2026-10-06 (lane h-send-window)


### Filed on arrival — 2026-10-06 (lane h-turn1-conn)


### Filed on arrival — 2026-10-06 (lane h-turn1-again)


### Filed on arrival — 2026-10-06 (lane h-model-pick)


### Filed on arrival — 2026-10-06 (lane h-newchat-t1)


### Filed on arrival — 2026-10-06 (lane h-cache-hit)


### Filed on arrival — 2026-10-06 (lane h-conn-pool)


### Filed on arrival — 2026-10-06 (lane h-readiness)


### Filed on arrival — 2026-10-06 (lane h-snapshot-offproc)


### Filed on arrival — 2026-10-05 (lane h-prompt-design; h-turn1-c)


### Filed on arrival — 2026-10-05 (launcher lane docs-dev, filed by the orchestrator)


### Filed on arrival — 2026-10-05 (lane h-turn1-c1-design)


### Filed on arrival — 2026-10-05 (launcher lane console-1a, filed by the orchestrator)


### Filed on arrival — 2026-10-05 (owner live turns, "turns still feel slow")












### Filed on arrival — 2026-10-05 (owner screenshot, "screenshot posts" 13:05)


### Filed on arrival — 2026-10-05 (lane hb-c)


### Filed on arrival — 2026-10-04 (launcher lane console-boundaries, filed by the orchestrator)


### Filed on arrival — 2026-10-04 (owner design: builds as first-class background work)



### Filed on arrival — 2026-10-03 (lane h-wakecap)


### Filed on arrival — 2026-10-03 (resident identity audit)


### Filed on arrival — 2026-10-03 (lane h-fence)


### Filed on arrival — 2026-10-03 (launcher lane fx-mc2, filed by the orchestrator)


### Filed on arrival — 2026-10-02 (launcher lane mc-a, filed by the orchestrator)


### Filed on arrival — 2026-10-02 (launcher lane mc-pidx, filed by the orchestrator)


### Filed on arrival — 2026-10-02 (launcher lane w12-qa, filed by the orchestrator)


### Owner asks — 2026-10-02 (long tool calls)


### Filed on arrival — 2026-10-02 (lane w10-hr, filed by the orchestrator)


### Filed on arrival — 2026-10-02 (owner screenshot: QA turn ended silent; filed by the orchestrator)


### Filed on arrival — 2026-10-02 (launcher lane w10-pkg, bundled Hermes on macOS/Linux; moved here by the orchestrator)


### Filed on arrival — 2026-10-02 (lane w10-s7h, Stage 7 hermes half)


### Owner asks — 2026-10-02 (agent chat is ONE surface; filed by the launcher orchestrator)

- The launcher half of the same ruling (the Agent Console becomes the one chat widget, rendered with Intelligence's materials; `EterniaLauncher/docs/archive/companion/AGENT_CHAT_UNIFICATION_AUDIT_2026-10-02.md`) changes NO hermes method: `runtime.chat.*` and `perform_chat_turn` are the surviving chat lane; the `tui_gateway` worker is the lane that goes. Work on the worker's lifecycle beyond keeping it alive until the cutover is upstream work (the cold-start hello carry under Upstream-owned), not cutover work.

### Filed on arrival — 2026-10-02 (orchestrator, live MCP check)


### Filed on arrival — 2026-10-02 (launcher lane w5-mc, filed by the orchestrator)


### Owner asks — 2026-10-01 (instance conversations)


### Owner asks — 2026-10-01 (Eternia Lens in hermes)



### Filed on arrival — 2026-10-01 (lane w3-turn)


### Filed on arrival — 2026-10-01 (launcher lane mc-a, filed by the orchestrator)


### Filed on arrival — 2026-10-01 (lane hq-b)




### Filed on arrival — 2026-09-30 (moved from the launcher spatial queue, owner rulings)


### Filed on arrival — 2026-09-29 (lane h10b-triage)


### Embedded (bundled) Hermes — 2026-09-28 (filed by the launcher orchestrator)

Plan and rulings: `EterniaLauncher/docs/embedded_hermes/planned/IMPLEMENTATION_2026-09-28.md` (stages named per row) and `ARCHITECTURE_2026-09-28.md` §4. Rule: one Python implementation, universal — enable existing Hermes code, never reimplement; bundle only what is needed.

- **`RT-MACOS-LINUX-BUNDLED-DESKTOP` — macOS / Linux bundled desktop ships no OS secure store: `keyring` (Keychain / Secret Service) is not in the bundled-desktop packaging, so `auth.os_secure_store: true` refuses to start there — add it to those targets' packaging when they exist** · group: signed-installs · see: Eternia `TASK-MISSION-CONTROL-ON-MAC` · `fork` · evidence: `agent_runtime/host_store/desktop.py::admitted_keyring_backend` · filed 2026-09-28 (lane w5-hdpapi) · `keyring` is in neither pyproject.toml nor uv.lock; add it as an optional extra + networked `uv lock` + bundled-desktop.yaml darwin/linux extras in the change that first builds those targets · RULED 2026-10-16: owner — "add keyring when mac/linux builds exist, not now"; prove it at the Mac sitting · RULED 2026-11-10: owner — split: the Mac half (Keychain `keyring` extra + proving `admitted_keyring_backend` on a Mac) moves to the Mac sitting task `TASK-MISSION-CONTROL-ON-MAC` (Eternia, "…move the mac to a mac sitting task"); the Linux half (Secret Service in a Linux bundled target) stays in this task · waits: launcher `TASK-SIGNED-INSTALLS` · reviewed 2026-12-21 w1224.1 (waits for Mac and Linux builds, as ruled) · DEFERRED 2026-10-18: `bundled-desktop.yaml` declares no darwin/linux target yet, so there is no packaging to add it to; the change that adds the first such target adds `keyring` (optional extra + networked `uv lock` + that target's extras) and proves `admitted_keyring_backend` at the Mac sitting — owner 2026-10-16 · moved 2026-11-12 (triage w1112b): from `TASK-EMBEDDED-HERMES` to `TASK-SIGNED-INSTALLS` — both halves wait on a macOS or Linux bundled-desktop target, which that task builds (Eternia `COMP-HERMES-POSIX-BUNDLE`); owner 2026-11-12 kept it deferred (deferred-task review, batch 3: "the other nine stay deferred (phones, release, Linux packaging)") and then "undefer everything in the open ready tasks being worked on so they can complete"; the 2026-11-10 split named a Mac row that was never filed, so the row keeps both halves · folded 2026-11-16 (review w1115e.18, B68; owner "Accept all"): hermes `RT-NAMESPACE-DELETE-LEAVES-SAVED-SIGN-INS` — done when also: deleting a namespace removes its `hermes-agent/<ns>` keyring entries (`namespace_admin.py` touches no host store today, and no shipped build binds the keyring yet) · RULED 2026-11-19: owner said "the launch v1 tasks should remain deffered imho" — kept deferred as launch-v1 work (packaging for the macOS / Linux bundled-desktop targets, under the deferred Eternia `TASK-SIGNED-INSTALLS`)

### Filed on arrival — 2026-09-29 (lane h11-mcp)


### Filed on arrival — 2026-09-29 (lane h9-bundle)


### Filed on arrival — 2026-09-30 (lane s2-plan — phone gate → zero, one row per lane; work them in the plan's order)

### Filed on arrival — 2026-09-28 (lane p2-hphone)

### Filed on arrival — 2026-09-28 (lane p1-hsplit)

### Filed on arrival — 2026-09-28 (lane w4-hd4)

### Filed on arrival — 2026-09-29 (upstream merge `merge/upstream-2026-09-29`, filed by the orchestrator)

### Filed on arrival — 2026-09-29 (lane h7-phone)

### Filed on arrival — 2026-09-29 (lane w6-hwort)
- **`RT-PIPER-FIRST-AUDIO-LATENCY` — Piper first audio is ~2 s on a sentence with a name the phonemizer dictionary lacks ("…Mira hasn't joined yet") vs 0.2–0.5 s otherwise — profile the out-of-dictionary path (the model runs per word) and cache or batch it.** · group: bundled-voice · `agent_runtime/speech_phonemize.py`; listening manifest (lane h8-voice, 2026-09-29) · code read: `OpenPhonemizer._predict` is one ORT forward per OOD word, so the likely cost is the first forward on a fresh input shape; owner 2026-09-29: profile once the voice pack is on the box, a warm-up forward at load is the likely cheap fix · RULED 2026-10-25: owner — an agent runs this sitting on this PC · LIVE 2026-10-25: no Piper pack or openphonemizer model anywhere under the hermes roots (`docs/agent-runtime-harness/planned/live-sitting-results-2026-10-25.md`) · reviewed 2026-12-21 w1224.1 (still one model run per unknown word; parked by the owner) · DEFERRED 2026-11-09: owner triage — Noticeable but niche; needs voice pack installed; until the owner reopens it · waits: owner-ruling · moved 2026-11-10 (owner yes on w1110a-org's finding): from eternia-lens — voice speed belongs to TASK-BUNDLED-VOICE

### Filed on arrival — 2026-09-28 (lane w4-hfix2)

### Filed on arrival — 2026-09-28 (lane w1-hclean, filed by the launcher orchestrator)


### Native conversation lifecycle audit — 2026-09-26



### Filed on arrival — 2026-09-26 (lane PF-1, filed by the orchestrator)


### Filed on arrival — 2026-09-26 (lane PF-3, filed by the orchestrator)


### Filed on arrival — 2026-09-26 (the wedged live serve, owner screenshot 15:05; filed by the orchestrator)


### Filed on arrival — 2026-09-26 (lane CI-RESTORE, filed by the orchestrator)

### Filed on arrival — 2026-09-26 (post-landing gate, filed by the orchestrator)


### Filed on arrival — 2026-09-26 (owner ruling: ACP is not used)

### Filed on arrival — 2026-09-26 (lane L5, filed by the orchestrator)


### Filed on arrival — 2026-09-26 (lane L4, filed by the orchestrator)


### Filed on arrival — 2026-09-26 (launcher lane LLAMA-SWITCH, filed by the orchestrator)


### Filed on arrival — 2026-09-25 (launcher lane REALM-HISTORY, filed by the orchestrator)

The launcher's realm History sheet landed at `EterniaLauncher` `4f77ddfc8`; its Remote tab renders UNSUPPORTED and restore-to-version records a refused row until H1 and H3 exist. Evidence for all four: `EterniaLauncher/docs/mission_control/subsystems/realm-history-and-publish-policy-design-sheet.md` §3.


### Filed on arrival — 2026-09-25 (program-end suite, filed by the orchestrator)


### Filed on arrival — 2026-09-25 (lane LAYERS-DESIGN, filed by the orchestrator)


### Filed on arrival — 2026-09-25 (lane LLAMA-ALIAS)


### Filed on arrival — 2026-09-25 (lane W3-D)



### Filed on arrival — 2026-09-25 (lane W3-C)

### Filed on arrival — 2026-09-25 (lane B4)

### Filed on arrival — 2026-09-25 (lane 2B-A)

### Filed on arrival — 2026-09-24 (lane LLAMA-H)


### Filed on arrival — 2026-09-24 (lane MOVE-A)


### Filed on arrival — 2026-09-24 (seam lane S2)

### Filed on arrival — 2026-09-24 (lanes UPREV, DISP-M)

### Filed on arrival — 2026-09-24 (seam lane S5)

### Filed on arrival — 2026-09-24 (seam lane S4)

### Owner asks — 2026-09-22, filed on arrival


### Contract questions the launcher is waiting on (filed 2026-09-20/21, routed by the 2026-09-22 verdict sheet)



### Owner design changes — 2026-09-18 (the generic-desk landing, hermes `f1268bd017`)


### Discussion Tables (hermes half) — from the 2026-09-17 reviews of `codex/discussion-tables-*`


### The ghost agent — filed 2026-09-11 from the office removal-lane fix


### Runtime observability — filed 2026-09-06 from the post-rebuild field run


### Snapshot build latency on Windows — filed 2026-09-08



### Harness CLI and the doctor — 2026-08-30 / 2026-09-02 hand-backs, 2026-09-12 skill sync




### Filed on arrival — 2026-09-25 (lane R4)



### Filed on arrival — 2026-09-25 (lane S2B)

### Filed on arrival — 2026-09-25 (lane S2A)

### Filed on arrival — 2026-09-25 (lane 2B-C)


### Filed on arrival — 2026-09-25 (lane B2)


### Filed on arrival — 2026-09-25 (lane B3)


### Filed on arrival — 2026-09-25 (lane B4, filed by the orchestrator)


### Filed on arrival — 2026-10-17 (lane r-perf)


### Filed on arrival — 2026-10-17 (q-version)


### Filed on arrival — 2026-10-17 (harvest of rows committed on branches, never landed)


## Seams
- **`RT-FU-FAILED-STAGING-REPORTS-AN-EMPTY-CHECKPOINT-DIFF-AND-SAFE-RESTORE-PLAN` — A failed staging operation reports an empty checkpoint diff and safe-restore plan** · group: runtime-followups · from: `RT-FU-COLD-CHECKPOINT-STAGING-EXPIRES-BEFORE-A-TURN-HAS-A-BASELINE` · observed 2026-11-25 on Windows: checkpoint one file, hold the project index lock, change the file and record the write. The legacy diff returned success with an empty patch and safe restore planned zero files. The recorded turn diff contained the edit, reviewed restore returned checkpoint_read_failed and the existing lock stayed intact · confirmed cause: `tools/checkpoint_manager.py::CheckpointManager._diff` and `_safe_restore_plan` ignore the staging result and compare the previous index · done when: validate the existing upstream fix against the current manager, surface a failed staging result through both legacy callers, preserve the workspace and lock, and verify the real edit appears after the lock is released · Upstream tracking: [issue #109992](https://github.com/NousResearch/hermes-agent/issues/109992) and [Liuzikaii's open PR #109993](https://github.com/NousResearch/hermes-agent/pull/109993), which needs a rebase · reviewed 2026-12-21 w1224.1 (agent/checkpoints/manager.py:1028 and :1216 still drop the staging result; the reviewed restore refuses correctly) · waits: owner-ruling · DEFERRED 2026-12-21: waits on upstream PR #109993; upstream file, no fork edit; the code is agent/checkpoints/manager.py now (tools/checkpoint_manager.py only forwards)

### Filed on arrival — 2026-11-15 (lane codex-win-hermes)


### Filed on arrival — 2026-11-01 (release merge lane, branch `merge/upstream-v0.22.5`)


### Filed on arrival — 2026-11-10 (lane w1110c-hmboot: `RT-HARNESS-SERVE-COLD-BOOT`)


### Filed on arrival — 2026-10-29 (lane w1029b-h-rt)


### Filed on arrival — 2026-10-21 (lane w1021h-daily, `integration/upstream-daily` `4ce03587da`)


### Filed on arrival — 2026-10-21 (lane w1021h-rpc, branch `w1021h/rpc`)


### Filed on arrival — 2026-10-16 (lane r-realm-lens, branch `q/r-realm-lens`)

### Filed on arrival — 2026-10-16 (lane r-turnrec)




### Filed on arrival — 2026-10-15 (door PR lanes doors-a, doors-b)







### Filed on arrival — 2026-10-10 (guard fix, build batch 2 C1–C4, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (fork-fixable sweep lane-1011, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (queue sweep lane-1010, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (release merge v0.21.6 reds)



### Filed on arrival — 2026-10-08 (warm send-prep integration review, `196ec6159d`)

### Filed on arrival — 2026-10-08 (native connection ownership cleanup)

### Filed on arrival — 2026-10-06 (upstream sync planning; AFTER the next release merge)



### Filed on arrival — 2026-10-06 (lane h-prereq-window)


### Filed on arrival — 2026-10-06 (lane h-model-pick)


### Filed on arrival — 2026-10-06 (lane h-conn-pool)


### Filed on arrival — 2026-10-06 (lane h-readiness)


### Filed on arrival — 2026-10-05 (lane h-prompt-tools)


### Filed on arrival — 2026-10-04 (lane hb-a)


### Filed on arrival — 2026-10-03 (lane h-mcpwake)


### Filed on arrival — 2026-10-02 (instance-conversations)


### Filed on arrival — 2026-10-01 (lane w3-turn)


### Filed on arrival — 2026-09-29 (lane fix-cron-openai)


### Embedded (bundled) Hermes — 2026-09-28 (filed by the launcher orchestrator)


### Filed on arrival — 2026-09-29 (lane h9-bundle)


### Filed on arrival — 2026-09-26 (lane FIX-TRIAGE, filed by the orchestrator)

### Filed on arrival — 2026-09-26 (lane PF-1, seams; filed by the orchestrator)


### Filed on arrival — 2026-09-26 (lane AUTH-PR, filed by the orchestrator)


### Filed on arrival — 2026-09-26 (owner ask: the fix-shaped footprint)


### Filed on arrival — 2026-09-26 (owner ask: what else moves to the plugin side without a PR)

### Filed on arrival — 2026-09-26 (orchestrator, the sync-friction read)


### Filed on arrival — 2026-09-26 (orchestrator, the footprint read)


### Filed on arrival — 2026-09-25 (lane MERGE, filed by the orchestrator)


### Filed on arrival — 2026-09-25 (orchestrator, the `[up-fp]` raise)


### Filed on arrival — 2026-09-25 (lane 2B-B)


### Filed on arrival — 2026-09-24 (seam lane S2)


### Filed on arrival — 2026-09-24 (disposition wave, lane DISP-C)

### Filed on arrival — 2026-09-23 (seam lane S45, Stage 4/5/6 inventories)


### Standing




## Upstream-owned

### Filed on arrival — 2026-11-15 (lane w1115e-rr2: the deep sweep's row-reduction pass)


### Filed on arrival — 2026-10-26 (lane w1026c-h-fork)


### Filed on arrival — 2026-10-25 (lane w1025b-h-audit)


### Filed on arrival — 2026-10-21 (lane w1021j-tooling, branch `w1021j/tooling`)


### Filed on arrival — 2026-10-18 (land w8)


### Filed on arrival — 2026-10-18 (lane r-state, branch `q/r-state`)


### Filed on arrival — 2026-10-17 (harvest)


### Filed on arrival — 2026-10-17 (lane r-perf)



### Filed on arrival — 2026-10-10 (fast gate FG1, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (guard fix, build batch 2 C1–C4, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (build batch 1, build-1011-B1..B5, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (Fable design sweep D1–D3, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (fork-fixable sweep lane-1011, filed by the orchestrator)


### Filed on arrival — 2026-10-10 (queue sweep lane-1010, filed by the orchestrator)


### Filed on arrival — 2026-10-08 (lane opus-w1-hermes, moved from fork-hygiene)


### Filed on arrival — 2026-10-06 (lane h-suite-tail-b)


### Filed on arrival — 2026-10-05 (lane h-defer, name-set sweep)


### Filed on arrival — 2026-10-02 (lane w5-fh, filed by the orchestrator)


### Filed on arrival — 2026-10-01 (instance conversations)


### Filed on arrival — 2026-10-01 (lane rw-h)


### Filed on arrival — 2026-09-29 (lane h11-code)


### Filed on arrival — 2026-09-29 (lane h10-rtseam, filed by the orchestrator)


### Embedded (bundled) Hermes — 2026-09-28 (filed by the launcher orchestrator)


### Filed on arrival — 2026-09-29 (lane fix-node-deps, filed by the orchestrator)


### Filed on arrival — 2026-09-29 (PR #125262 review follow-up, filed by the orchestrator)


### Filed on arrival — 2026-09-27 (lane PR-REPLIES, filed by the orchestrator)


### Filed on arrival — 2026-09-26 (lane HELD-TESTS, filed by the orchestrator)



### Filed on arrival — 2026-09-26 (lane FIX-TRIAGE, filed by the orchestrator)




### Filed on arrival — 2026-10-03 (lane h-twins)

### Filed on arrival — 2026-10-03 (launcher lane rpc-census, filed by the orchestrator)

### Filed on arrival — 2026-10-03 (cold first-chat diagnosis, filed by the launcher orchestrator)

### Filed on arrival — 2026-10-03 (lane h-chatperf)

## Filed on arrival — 2026-10-09 (owner: a built-in way to message a persona through the running serve)

## Filed on arrival — 2026-10-09 (perf programme close-out sweep)


## Filed on arrival — 2026-10-09 (GenUI wire receipts)



## Filed on arrival — 2026-10-09 (Console history authority audit)

## Filed on arrival — 2026-10-09 (launcher transcript capability audit; the launcher halves are in `eternia_launcher/Launcher_Brain/20 — Active Initiatives/mission-control-queue.md` under the same-dated heading)

## Filed on arrival — 2026-10-09 (lane h-hud-receipt)


## Filed on arrival — 2026-10-10 (lane h-settle-push)


## Filed on arrival — 2026-10-10 (lane h-busy-queue)



## Filed on arrival — 2026-10-10 (launcher lane q-turn)


## Filed on arrival — 2026-10-12 (launcher lane q-mc)




## Filed on arrival — 2026-10-15 (Claude sol-prov landing)


## Filed on arrival — 2026-10-15 (launcher QA provider check)


## Filed on arrival — 2026-10-15 (lane w1015-prov-l)


## Filed on arrival — 2026-10-15 (launcher lane console-scroll-2)


## Filed on arrival — 2026-10-15 (launcher lane w1015-misc-l)


## Filed on arrival — 2026-10-15 (owner rulings: hermes builds first for the Agent Console)


## Filed on arrival — 2026-10-15 (lane w1015b-con-x)


## Filed on arrival — 2026-10-15 (owner: provider SDKs on first setup)



## Filed on arrival — 2026-10-15 (lane e-triage: blockers with no row)


## Filed on arrival — 2026-10-15 (launcher lane w1015e-mc-l)

## Filed on arrival — 2026-10-15 (lane w1015i-packs)

## Filed on arrival — 2026-10-15 (lane w1015j-hermes)


## Filed on arrival — 2026-10-15 (backend build wave A, realms)




## Filed on arrival — 2026-10-16 (backend build wave B, realms)




### Filed on arrival — 2026-10-16 (launcher lane w1016c-mc)


### Filed at the launcher w1016 wrap-up — 2026-10-16


### Filed on arrival — 2026-10-18 (lane q-reds, branch `q/q-reds`)

### Filed on arrival — 2026-10-18 (lane q-stale, branch `q/q-stale`)
### Filed on arrival — 2026-10-18 (lane q-stale, branch `q/q-stale`)



### Filed on arrival — 2026-10-18 (lane r-product, branch `q/r-product`)

### Filed on arrival — 2026-10-18 (lane h2-sleep)

### Filed on arrival — 2026-10-18 (lane h3-plugins, branch `q/h3-plugins`)

### Filed on arrival — 2026-10-18 (lane h4-hotpath, branch `q/h4-hotpath`)

## Filed on arrival — 2026-10-18 (lane h5-boot)

## Filed on arrival — 2026-10-18 (land h1018)


## Filed on arrival — 2026-10-18 (owner sitting: Work on todo boards)


## Filed on arrival — 2026-10-18 (design: dispatcher and libraries)


### Filed on arrival — 2026-10-18 (lane w2-phone, branch `w2/phone`)


### Filed on arrival — 2026-10-18 (lane w2-realm, branch `w2/realm`)

## Filed on arrival — 2026-10-18 (land w2)


## Filed on arrival — 2026-10-18 (land w3)

### Filed on arrival — 2026-10-18 (lane w5-misc, branch `w5/misc`)

### Filed on arrival — 2026-10-18 (lane w5-sched, branch `w5/sched`)

## Filed on arrival — 2026-10-19 (launcher wave w1020)


## Filed on arrival — 2026-10-19 (land w10, b05ccafe29)


## Filed on arrival — 2026-10-20 (launcher plan: edition switch and the shared namespace store, `EterniaLauncher` `9185222120`)


## Filed on arrival — 2026-10-22 (launcher session, owner report from a Neko Mission Lead turn)


## Filed on arrival — 2026-10-22 (land w1022d)


## Filed on arrival — 2026-10-23 (launcher lane w1023l-mc)


## Filed on arrival — 2026-10-24 (launcher session, owner report: yellow readiness text on every agent)

## Filed on arrival — 2026-10-25 (lane w1024t-hermes2)

## Filed on arrival — 2026-10-25 (launcher lane w1025a-comp)

## Filed on arrival — 2026-10-26 (launcher session: first Linux install of the Developer Edition)


## Follow-up suggestions — planned completion and qualification


## Filed on arrival — 2026-10-27 (hermes lane w1027a-h-rt)


## Filed on arrival — 2026-10-27 (launcher lane w1027b-mc)


## Filed on arrival — 2026-10-27 (launcher lane w1027e-plan-mc)


## Filed on arrival — 2026-10-27 (launcher lane w1027e-plan-comp)


## Filed on arrival — 2026-10-27 (launcher lane w1027g-lens)


## Filed on arrival — 2026-10-27 (orchestrator, after lane w1027g-h-head)


## Filed on arrival — 2026-10-27 (launcher lane w1027i-plan-ai)


## Filed on arrival — 2026-10-27 (planned/ triage lane w1027j-h-tri-c)


## Filed on arrival — 2026-10-27 (owner: dynamic harness lifetime, mutual supervision)



## Windows baseline qualification — 2026-10-27



## Filed on arrival — 2026-10-28 (orchestrator: owner "i don't have a default realm anymore")


## Filed on arrival — 2026-10-28 (orchestrator: owner direction on slots, projects and workspaces)


## Projects integration — 2026-10-28


## Filed on arrival — 2026-10-28 (orchestrator: owner on chat sharing and the learning loop)


## Filed on arrival — 2026-10-29 (planning lane w1029p-projects: the Project record, slots re-keyed to `<project>/<slot>`, shared chats)


## Filed on arrival — 2026-10-30 (launcher lane w1029f-proj: shared chats)

## Filed on arrival — 2026-10-30 (launcher lane w1030a-dist: relaunch after a game)



## Filed on arrival — 2026-10-30 (character migration validation)



## Character completion qualification findings — 2026-10-31


## Filed on arrival — 2026-10-31 (lane w1031j-h-rt)


## Filed on arrival — 2026-11-01 (owner: one context file per folder slot)


## Filed on arrival — 2026-11-01 (owner: Anthropic usage is not measured like ChatGPT)


## Filed on arrival — 2026-11-01 (lane w1101b-perf, the first idle-box run)


## Filed on arrival — 2026-11-02 (launcher lane w1101h-teardown)





## Optional suggestion post-call work — 2026-11-03




## Filed on arrival — 2026-11-04 (owner via Eternia: the workspace absorbs Projects; plan w1104-wsmerge)

- **`RT-EXTERNAL-GATEWAY-RETIRE-UPSTREAM` — once the owner's first gateway answers: stop the alice upstream gateway, remove its logon task, delete the shared bot token from the eight profile `.env` files (no code)** · group: remote-parity-and-two-machine-proof.external-gateway-access · `docs/agent-runtime-harness/planned/external-gateway-namespace-access-2026-11-05.md` §2 D4, §5 · reviewed 2026-12-21 w1224.1 (the owner's own step) · DEFERRED 2026-11-09: owner — owner sittings parked for now ("those owner sitting rows should be deffered for now"); the sitting it waits on: after the owner's first gateway is live · waits: owner-ruling · RULED 2026-11-22: owner said "yes go as reccomended" — w1122b owner list item 3, option (a): the five remote-agents rows that wait on the owner (Eternia `MC-PROFILE-OWNER-INSTALL-SUBJECTS`, `MC-NEXT-PROMPT-PAIRED-REMOTE` and `MC-REMOTE-PORTRAIT-BINDING`, hermes `RT-PEER-CANCEL-LIVE-STOP-PROOF` and `RT-EXTERNAL-GATEWAY-RETIRE-UPSTREAM`) all wait on ONE two-machine sitting with the owner and stay deferred; not taken: (b) close the three built-only-a-proof-left rows, (c) leave as is; the `waits:` field reads `owner-ruling` for that sitting, because the three brains' wait events (`WAIT_EVENTS`) have no two-machine event



## w1108b hand-off to the Linux box — 2026-11-08


## Filed on arrival — 2026-11-08 (lane w1108b-hfh)


## Filed on arrival — 2026-11-08 (Eternia lane w1108d-mclive)


## Filed on arrival — 2026-11-09 (Eternia lane queue-grammar-at-write)


## Filed on arrival — 2026-11-09 (Eternia lane w1109a-console-live)

## Filed on arrival — 2026-11-09 (Eternia lane w1109a-console2)

## Filed on arrival — 2026-11-09 (Eternia lane w1109a-lens3)


## Filed on arrival — 2026-11-10 (Eternia lane w1110c-hmsync)

## Filed on arrival — 2026-11-10 (lane w1110c-hm3)


## Filed on arrival — 2026-11-11 (launcher plan w1111e-manage-ws)


## Filed on arrival — 2026-11-12 (safe local runtime restart)

- **`RT-WINDOWS-UPDATE-RESTART-DEFAULT-IDENTITY` — Updating Hermes restores the host gateway under its default identity** · group: windows-handoffs · seen 2026-11-13 by hermes-creation: canonical updates from 51014a80 through 1825fa6445 and 4d29a8936c pause the zero-turn default multiplexer but automatic Windows restart repeatedly selects sticky active profile amelia and refuses a separate poller; explicit hermes -p default gateway restart restores all eight original profiles and Telegram · cause: gateway_windows._launcher_settings uses gateway._profile_arg which returns an empty selector for the default root; detached boot follows active_profile; the later update fleet also labelled the root multiplexer amelia, classification cause not yet traced · done when: canonical Windows update preserves the root gateway identity and restores its original served profiles with one poller through existing lifecycle authority · reviewed 2026-12-21 w1224.1 (561ebc1289e names the default profile on relaunch, with a test; the update watcher fix the owner approved (8179f588edf on origin/wave/codex-win-hermes: gateway.py, gateway_windows_launcher.py and a test; 83869ce5d3 is only its evidence note) and the restore of every served profile are not on main; nothing run on Windows) · waits: `RT-END-CHAT-SENDS-AND-STEERS-MOVE-ONTO-THE-SESSION-AUTHORITYS-VERBS-INSTEAD-OF-A-FORK-QUEUE` · DEFERRED 2026-12-21: after the front-door switch; the fix touches two upstream files and needs a run on Windows · REQUIRES windows · handoff 2026-11-15 (codex-win-hermes): The update watcher, not the supervised launcher renderer, chose the wrong home: its Windows overlay was based on the updating CLI, and its unpinned selectorless root followed active_profile. Five Windows regressions red on 1e7d9652a5 and green on topic 8179f588ed. An isolated native Windows pause/resume restored the default and all eight profiles; the replacement default PID was the only new Telegram poller against a loopback fixture, and the fleet labelled it default. The topic waits on the footprint ruling (three base lines moved into else) and a landing; a full source/dependency swap was not exercised. · handoff 2026-11-19 (w1118a-coord): RULED 2026-11-19: owner answered the decision 'May the restart fix move three upstream watcher lines into the fallback branch, raising deleted_lines from 874 to 877?' with "yes" — build the recommended fix (candidate on wave/codex-win-hermes at 83869ce5d3); REQUIRES windows

## Filed on arrival — 2026-11-13 (lane w1112b-hm5: review batch w1112b-6 §2)


## Filed on arrival — 2026-11-13 (Eternia orchestrator: GitHub-quota read)


## Filed on arrival — 2026-11-13 (Eternia orchestrator: git-host architecture read)



## Filed by Eternia review batch w1114a.2 — 2026-11-14

- **`RT-REALM-SYNC-REPORTS-A-REJECTED-PUSH` — When GitHub refuses a realm's push because the owner disconnected the repository, the member is told to ask for a reconnect within a minute, instead of retrying a dead token for up to 44 minutes** · group: runtime-followups · from: `TASK-WORKSPACE-ABSORBS-PROJECTS` · `agent_runtime/realm_sync/` · read in code 2026-11-14 (`eternia-backend` `603184bc`, `REALM-GIT-BINDING-DEATH-UNSEEN-WHILE-TOKEN-CACHED`): the backend now takes `POST /api/realms/{id}/sync/auth-rejected` (local `/api/me/realms/{ref}/sync/auth-rejected`) with the credential's `api_token`, answering 204 (re-broker) or 409 `realms.git_host_binding_lost`; hermes calls it nowhere · the Eternia half is already mapped (read in code: Eternia `realm_sync_credential_failure.dart` maps `realms.git_host_binding_lost` to reconnect), so it is this row's own live read, not a separate row · done when: a push or fetch refused 401/403 by github.com reports once, a 204 re-brokers, a 409 reaches the snapshot as `git_host_binding_lost`, pinned by tests; and the builder reads Mission Control showing reconnect, not retry, in a QA copy · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · NEW 2026-11-14 · reviewed 2026-11-14 w1114a.2 · the read, once unblocked: built ef70922059 (report on 401/403/404 from publish, pull, status; 204 re-broker, 409 host-state mark; 13 tests on a local refusing HTTP host) — read Mission Control showing reconnect after GitHub refuses a server realm's push · handoff 2026-11-14: not read live — making github.com refuse a staging realm's token means uninstalling the staging GitHub App or dropping a repo from its installation, a GitHub account settings change no lane may make unasked; the hermes→snapshot half is pinned by test (sync.revoked reason git_host_binding_lost, host_state true), the Eternia render of that mark is existing code (mission_snapshot_realms.dart) · handoff 2026-11-14 (w1114a-realmlive): probe approved by the owner and staging rolled to backend 4c38b903, but no tool on the Linux box can take a repo out of the staging App's installation (gh's OAuth token is refused 403 on installation repositories, the built-in browser is signed out of GitHub, the Chrome extension is not connected), so GitHub's refusal was never provoked; what is left: the owner unticks ArcadiaLabsLLC/eternia-probe-org-create-2026-11 in the eternia-server-realms-staging installation, a lane binds QA Realm to the probe (staging manage.py shell: realms.subject_git_host _upsert of the realm subject with installation 181291722, then connect_realm_github as the server owner), Pulls as account B and reads the sheet, then the owner re-ticks it and the lane unbinds (disconnect_realm_github) · reviewed 2026-12-23 w1258.1 (kept, nothing left to build here: the report is in realm_membership/host_refusal.py with tests; only the owner's step and the live read are left) · READY 2026-11-21 · waits: owner-ruling · reviewed 2026-11-16 w1115e.18 · handoff 2026-11-21 (orchestrator): 2026-11-21 orchestrator, the owner asked for a read that needs no GitHub settings change ("can't you test that another way it can on its own"): a GitHub App installation token can revoke itself (DELETE https://api.github.com/installation/token with that token), so the lane makes github.com refuse the realm's cached token for real with no installation edit — bind QA Realm to the probe as the row says, Pull once so hermes holds a token, revoke that token, Pull again: GitHub answers 401, hermes reports auth-rejected, and with the binding intact the backend answers 204 and re-brokers (the 204 leg read live); for the 409 leg the lane first reads in eternia-backend how auth-rejected decides git_host_binding_lost, and if that decision reads the staging binding row (not a live GitHub installation call), breaks the binding on staging only (manage.py shell, the probe realm's subject binding) before the revoked Pull, reads Mission Control showing reconnect, then restores it; if the backend asks GitHub live, only the installation untick reaches 409 and the row says so; never print a token · RULED 2026-11-22: owner said "yes go as reccomended" — w1122b owner list item 6, option (a): the owner unticks `ArcadiaLabsLLC/eternia-probe-org-create-2026-11` in the `eternia-server-realms-staging` GitHub App installation (no lane may change it), then a lane reads the refusal live as the w1114a-realmlive handoff says; not taken: (b) close it on its tests; the owner's step is pending, so the row's status and its `owner-ruling` wait stay as they are until he has done it
- **`RT-SCHEDULE-SYNC-AND-KNOB-2` — Agent schedules stay in step between your two machines, like the rest of your agent setup** · group: runtime-followups · from: `TASK-REALM-SYNC-FAMILY-DESCRIPTOR` · reopened 2026-11-16 (review w1115e.18, B68): `RT-SCHEDULE-SYNC-AND-KNOB` was DEFERRED by the owner and folded into the READY `RT-SYNC-FAMILY-DESCRIPTOR`, which undeferred it silently; it returns to DEFERRED here under a new ID (the old one is archived) · architecture: `agent_runtime/work_store/schedule_store.py`, `agent_runtime/realm_sync/document_family.py`; plan `docs/agent-runtime-harness/archive/dispatcher-and-libraries-2026-10-18.md` §2.3; the knob half landed (root config `agent_runtime.scheduler.max_parallel`) · RULED 2026-10-18: owner — schedules stay local to the machine that armed them for now; the realm-sync family waits for a design of delete propagation and per-fire publish · RULED 2026-11-16: owner — "Accept all" (on review w1115e.18, B68) · reviewed 2026-12-21 w1224.1 (parked by the owner) · DEFERRED 2026-11-16: owner — schedules stay local for now (ruled 2026-10-18); waits for a design of delete propagation and per-fire publish · waits: owner-ruling · reviewed 2026-11-16 w1115e.18

## Filed by Eternia review batch w1114a.3 — 2026-11-14

## Filed on arrival — 2026-11-14 (lane w1114a-hanthropic)

## Filed on arrival — 2026-11-14 (lane w1114a-hlens-rules)


## Filed on arrival — 2026-11-14 (lane w1114a-hlens-budget)

- **`RT-MESSAGING-DISCORD-THROUGH-UPSTREAM-CONNECTOR` — Message your agents from Discord, through upstream's ready-made connector** · group: runtime-followups · from: `TASK-REMOTE-PARITY-AND-TWO-MACHINE-PROOF` · fork / messaging · the build the owner's ruling on `RT-MESSAGING-NEXT-APPS-REUSE-UPSTREAM-CONNECTORS` opened: a `Platform` member in `agent_runtime/messaging/models.py`, the token in `credentials.py`, a factory in `serve_lane.py` over the shim, Discord's own answer to each SWITCH_AUDIT finding (the sender gate: `RT-MESSAGING-SHIM-STRANGER-GATE-HOLDS-ONLY-ON-TELEGRAM`; read in code, not run: after connect the adapter bulk-syncs upstream's slash commands with `tree.sync`, which its `sync_policy` `off` skips; whether discord.py logs the token or message text was not checked), approval cards as Discord components, and its Eternia page · bundle fit measured 2026-11-14 (w1114a-hmsgadapt): no adapter library enters the bundled-desktop or bundled-phone closure (both ship only the anthropic, mcp and fal extras, and switch off `agent_runtime.messaging`); on a full Harness the locked `discord.py[voice]` adds 14.7 MB installed over the base install, aiohttp's stack included · not shown: a real Discord message, which is the owner's sitting · RULED 2026-11-14: owner — "go with your recommendation after an architecture investigation for this session" (orchestrator, REVIEW_W1114A_B27: the NEXT-APPS ruling chose how, not when; Discord waits with its DEFERRED parent) · reviewed 2026-12-21 w1224.1 (parked by the owner) · NEW 2026-11-14 · DEFERRED 2026-11-14: waits with the DEFERRED parent Eternia `TASK-REMOTE-PARITY-AND-TWO-MACHINE-PROOF`; the gate it needed, `RT-MESSAGING-SHIM-STRANGER-GATE-HOLDS-ONLY-ON-TELEGRAM`, is being built by w1114a-hmsggate · waits: launcher `TASK-REMOTE-PARITY-AND-TWO-MACHINE-PROOF`

## Filed on arrival — 2026-11-14 (lane w1114a-hcensus)

## Filed on arrival — 2026-11-15 (lane w1115e-h3)

## Filed on arrival — 2026-11-16 (lane w1115e-fh5)

## Filed on arrival — 2026-11-16 (lane w1115e-rs: the owner's report of a realm member's sync)

## Filed on arrival — 2026-11-17 (lane w1116b-rtfu)


## Filed on arrival — 2026-11-18 (side session from Eternia's realm push alert, `EterniaLauncher` `360d3de929`)


## Filed on arrival — 2026-11-19 (review w1118a.29, from Eternia `HOME-AGENT-REQUEST-AFTER-A-REJECTED-UPDATE-SAYS-DOCUMENT-UNAVAILABLE`)

## Filed on arrival — 2026-11-19 (lane w1118a-hsurf)

## Filed on arrival — 2026-11-19 (lane bundled-runtime)


## Filed on arrival — 2026-11-19 (lane bundled-pushlist)


## Filed on arrival — 2026-11-19 (lane bundled-menus)


## Filed on arrival — 2026-11-19 (lane bundled-facts)

## Filed on arrival — 2026-11-19 (review w1118a.52, from Eternia `MC-A-COPY-IS-COUNTED-UNDER-PRESETS`)


## Filed on arrival — 2026-11-19 (review w1118a.46, from Eternia `MC-NEW-COPY-CANNOT-ANSWER-ITS-FIRST-MESSAGE`)


## Filed on arrival — 2026-11-19 (review w1118a.47, from Eternia `MC-RETIRED-COPY-STAYS-IN-THE-AGENT-LIST`)


## Filed on arrival — 2026-11-19 (review w1118a.48, from Eternia `MC-SUBTASK-HOLD-TO-ARCHIVE`)


## Filed on arrival — 2026-11-19 (review w1118a.50, from Eternia `MC-SYNC-PULL-UNDOES-A-LOCAL-RENAME-MADE-SINCE-THE-LAST-PUBLISH`)


## Filed on arrival — 2026-11-20 (lane w1119-busystop: the owner's stop order that bounced off a busy lane)


## Filed on arrival — 2026-11-20 (lane w1118a-hagent: the runtime's idle-instance rule, which Eternia still copies)


## Filed on arrival — 2026-11-20 (lane w1120a-helperclaim)


## Filed on arrival — 2026-11-20 (Eternia lane mc-running-now: the hermes halves of `MC-RUNNING-NOW-LISTS-LANE-WORK-WHOSE-PROCESS-HAS-ENDED-AND-CANNOT-STOP-IT`)


## Filed on arrival — 2026-11-20 (review w1118a.58: the hermes halves of Eternia's Running now and stopped-request rows)


## Filed on arrival — 2026-11-20 (Eternia lane w1120a-unseated: agents a lead added that stood on no office level)


## Filed on arrival — 2026-11-20 (review w1118a.63: what hermes lane w1118a-hrt3 reported)


## Filed on arrival — 2026-11-20 (lane w1118a-hrt4: the live read of the built-in skill rule)


## Filed on arrival — 2026-11-20 (lane w1120a-slotrules: the shipped lead's prompt)


## Filed on arrival — 2026-11-21 (lane w1118a-sw71-hm: what the discussion-view fix left)


## Filed on arrival — 2026-11-21 (Eternia lane w1118a-sw71-el: the realm banner and the composer refusal line)


## Filed on arrival — 2026-11-21 (lane w1118a-onepath-el2: the hermes half of Eternia MC-ONE-DOOR-PLACES-AN-AGENT-FROM-EVERY-SURFACE)

## Filed on arrival — 2026-11-21 (Eternia lane w1118a-sw73-mc: the realm banner's kinds, read live)



## Filed on arrival — 2026-11-21 (coordinator, from Eternia lane w1118a-sw74-a: a send to an unplaced agent)

## Filed on arrival — 2026-11-21 (review w1118a.76: the hermes half of Eternia's last argv callers)

## Filed on arrival — 2026-11-21 (review w1118a.78: the template plan's history and cleanup rows)

## Filed on arrival — 2026-11-21 (review w1118a.80: the root flaw under the phone's second-profile pydantic stop)

## Filed on arrival — 2026-11-21 (review w1118a.84: who may read an agent's project files)

## Filed on arrival — 2026-11-21 (review w1118a.81: the phone git port's status and history, moved from Eternia)


## Filed on arrival — 2026-11-21 (owner: "live" means an alive instance with its live chat)

## Filed on arrival — 2026-11-21 (owner: one file-tool interface on every platform, ripgrep in process)

- **`RT-PHONE-REGEX-SEARCH-SHIPS-ON-IPHONE` — An agent on an iPhone can search its project files with a regular expression** · from: `RT-PHONE-FILE-TOOLS-TAKE-THE-SAME-ARGUMENTS-AS-ON-DESKTOP-WITH-RIPGREPS-ENGINE-IN-PROCESS` (plan `docs/agent-runtime-harness/planned/phone-regex-engine-in-process-2026-11-21.md` §6, §8, §9 C) · RULED 2026-11-21: owner (on the parent) — asked whether to file it with ripgrep's engine through FFI first and the `regex` package as the fallback, "yea sounds good" · ran 2026-11-21 (w1118a-rgplan spike): `aarch64-apple-ios` compiles here as a staticlib (8.6 MB .a) but a cdylib fails at link without Xcode · guess: CPython's iOS layout (binaries in .framework bundles) also serves a plain library loaded by ctypes — this row reads it first · order: after `RT-PHONE-REGEX-SEARCH-RUNS-RIPGREPS-MATCHER-FROM-A-NATIVE-LIBRARY` · done when: on the Mac the matcher links for `aarch64-apple-ios` and `aarch64-apple-ios-sim`, each is wrapped as a framework, loads through `ctypes.CDLL` in CPython 3.14's iOS testbed on the simulator and answers a regex search, and is pinned for `ios_arm64` and `ios_arm64_simulator`; if a plain library cannot ship on iOS, iOS takes the plan's step 2 (Flet's cp314 iOS `regex` wheels, with `uv.lock`'s regex bumped 2026.9.29 → 2026.11.9 — only a refused bump goes to the owner) and Android keeps the native engine · architecture: fork-owned — the build script, `phone_wheels.lock.json`, `bundled-phone.yaml`; Eternia embeds no Python on iPhone yet, so this row proves the library in CPython's testbed, not in Eternia · group: mission-control-on-mac · size M · REQUIRES macos · filed 2026-11-21 w1118a-rgplan · review w1118a.87: passed; REQUIRES macos stands (the iOS cdylib links only with Xcode; this box has no Mac) · the fallback bump, read in uv.lock at 4355243f0f: `regex` 2026.9.29 is pulled only by transformers, misaki, segments and curated-tokenizers, all reached through the opt-in `kittentts` extra (misaki[en] → transformers, phonemizer-fork → segments; spacy-curated-transformers is removed by a never-true marker), and the KittenTTS closure ships in no bundle (pyproject.toml's note at l.619) — so on a desktop the bump moves only the `regex` a user gets when they install KittenTTS; unread: that 2026.11.9 has PyPI wheels for every desktop target uv.lock resolves; once a phone pins `regex`, any later desktop move of it must move the phone pin too (`phone_wheels.version_problems`) · if the fallback is taken: `regex` joins `admitted_native` for iOS only and Eternia's §6 amendment (row B) names it · architecture: confirmed; the read is in CPython's iOS testbed, not in Eternia · security: confirmed; signing the framework belongs to the day Eternia ships Python on iPhone, not this row · reviewed 2026-11-21 w1118a.87 · reviewed 2026-12-21 w1224.1 (needs a Mac) · folded here 2026-12-21 (row sweep w1224e): its last open part is the iPhone search (`RT-PHONE-FILE-TOOLS-TAKE-THE-SAME-ARGUMENTS-AS-ON-DESKTOP-WITH-RIPGREPS-ENGINE-IN-PROCESS`) · READY 2026-11-21 · review w1118a.90: its "if the fallback is taken" clause meets the owner's 2026-11-22 ruling on the Android twin (`RT-FU-AN-ANDROID-PHONE-WHOSE-MATCHER-DOES-NOT-LOAD-STILL-SEARCHES-WITH-THE-REGEX-PACKAGE`: "a ideally you should get ripgrep working even if it fails"); that ruling names Android only, so whether it binds iPhone too is put to the owner (recommend: yes, make the matcher load on iPhone, no `regex` fallback); nothing else changes and the row stays READY, REQUIRES macos · RULED 2026-11-22: owner said "yes go as reccomended" — w1122b owner list item 5, option (a): the iPhone and Mac rows of the phone work move to Eternia `TASK-MISSION-CONTROL-ON-MAC` so the Android phone task can close (a host never holds a feature task open); not taken: (b) keep them where they were until a Mac sitting · handoff 2026-11-22 (w1122b-rulings): moved from `TASK-RUNTIME-FOLLOWUPS` to Eternia `TASK-MISSION-CONTROL-ON-MAC` (`group: mission-control-on-mac`; hermes has no Mac task of its own, and a task may hold subtasks in any brain) — iPhone only (REQUIRES macos: the iOS library links only with Xcode); its status is kept
- **`RT-FU-RIPGREPS-MATCHER-LOADS-ON-A-PHYSICAL-ANDROID-PHONE` — On a real Android phone, an agent's regex file search loads ripgrep's matcher from the library the app ships, so its size figure can be accepted** · group: runtime-followups · from: `RT-FU-A-REGEX-SEARCH-ON-THE-ANDROID-EMULATOR-RUNS-THE-SHIPPED-MATCHER` · carried from that row's close (w1118a-emu3, 2026-11-22): read live on the x86_64 emulator only; the physical-device load its done-when also named (Eternia architecture §6 as amended 10ebfee6102: the size figure is accepted after the same load on a physical Android device) cannot be read without one · done when: on the owner's arm64 phone, with an engine-bundled APK packaged at or after 3bfe7ac796, a regex `search_files` turn answers with matches, `libproject_files_match.so` is mapped in the app's process and the agent log has no "regex search falls back" line, read through `launcher_qa` · architecture: fork-owned, read only · size XS · filed 2026-11-22 w1118a-emu3 · waits: phone-sitting · read 2026-11-23 in the owner sitting (Eternia lane w1123a-sitting; APK packaged from hermes 6c0f433bbb, after 3bfe7ac796): `libproject_files_match.so` is mapped in the app's process (4 lines in `/proc/<pid>/maps`) and no agent log holds "regex search falls back"; a Base turn on Claude ran `search_files` in regex mode, but it answered "Path not found … this device has no project folder yet" (`outside_root`) and 0 matches with no path — the owner cleared Eternia's storage on 2026-11-22, so the phone holds no project folder; the matches half waits for a project folder with files on the phone; not read through `launcher_qa` (adb from this PC) · reviewed 2026-12-21 w1224.1 (needs the owner phone) · BLOCKED 2026-11-22: owner sitting — the owner's physical Android phone · review w1118a.90: passed as an owner sitting (the owner's physical arm64 phone is the only way to read it); its `waits: phone-sitting` and status agree; the DEFERRED Android fallback row waits on it, which is right under the owner's 2026-11-22 ruling there · reviewed 2026-11-22 w1118a.90 · RULED 2026-11-22: owner said "yes go as reccomended" — w1122b owner list item 4, option (a): one Android phone sitting with the owner (about 15 minutes) covers this row and Eternia `MC-PHONE-DICTATION-HEARD-ON-THE-OWNERS-PHONE` (dictation heard on his phone) together; not taken: (b) defer both; stays BLOCKED owner sitting until that shared sitting

## Filed on arrival — 2026-11-21 (review w1118a.88: what the phone engine left out, and the phone's recipe platform, moved from Eternia)

## Filed on arrival — 2026-11-22 (review w1118a.90: the owner's same-account sharing ruling, from Eternia)


## Filed on arrival — 2026-11-22 (Eternia lane w1122b-vtree: the engine reads a virtual tree with no turn)

## Filed on arrival — 2026-11-22 (lane w1122c-sweep: rows the owner's w1122b answers asked for)

## Filed on arrival — 2026-11-22 (Eternia lane w1122a-bgquestion: the hermes half of a question asked in a background turn)


## Filed on arrival — 2026-11-22 (Eternia lane w1122d-emu, the emulator sitting; filed and reviewed by review w1122d.4)


## Filed on arrival — 2026-11-22 (lane w1122e-sessioninfo: the crash after every finished turn on the owner's serve)


## Filed on arrival — 2026-11-22 (lane w1122e-homeslow-rt: the two waits on a send from Eternia's home)

- **`RT-FU-EVERY-AGENT-LIST-BUILD-WAITS-FOR-ITS-CACHE-COPY-TO-REACH-THE-DISK` — Eternia's agent list arrives as soon as it is built, not after the copy kept for the next start is written** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1122f-agentlist audit) · seen live 2026-11-22 (owner's `agent.log`): every led build's waiters are released only after `core_cache.persist.write_back` returns (`snapshot/build.py` calls it before `_release_coalescer`): `snapshot_build_core` to `snapshot_core_cache_write` 213-293 ms on gens 1, 2, 4 and 2,272 ms on gen 3 (18:48:29.393 -> 31.665, `restat=refreshed`), the cli hydrate answering 37 ms after the write · read in code, not reproduced: the write's only reader is the NEXT process's boot consult · guess: release the waiters first and land the write-back on one serialized background thread, keeping the pre-build key and the IC-2 restat window as narrow as now (the restat runs right after the build; a thread hop must not let a concurrent turn's WAL write be adopted) · not in done-when · done when: `snapshot_build` lines on the owner's box answer within 50 ms of their `snapshot_build_core` line while `snapshot_core_cache_write ok=true` still follows every led build · LIVE CHECK 2026-11-23: on the owner's serve read a led build's snapshot_build_core line against its snapshot_build answer line (target under 50 ms) and that snapshot_core_cache_write ok=true still follows with its foreign_moved= count · handoff 2026-11-22 (w1122f-agentlist): absorbed as step 6 of RT-FU-THE-AGENT-LIST-FRAME-IS-REBUILT-WHOLE-FOR-CHANGES-IT-COULD-APPLY-IN-PLACE (persist the resident core off the response path); not started by w1122f-agentlist · handoff 2026-11-23 (w1122i-residentframe): landed 9646edfc6784 (+7b849dea47e6, cb43ae1d52b9): restat/key on the build thread, the landing on one writer thread. Live: snapshot_build_core -> hub answer 148-184 ms, cli 209 ms, cache_write ok=true AFTER both (before: 879 ms, write first). Not yet the 50 ms of done-when: what is left is the coalescer handing riders a deepcopy (_release_coalescer, then _join_or_lead copies again) of a ~1 MB core; likely fix: one copy, or riders share an immutable core · handoff 2026-11-23 (w1123g-frame2): built 62443ad22007: seen live 13:13 and 13:28 that a led demote still answered 263-266 ms after its build line; read in code: the IC-2 restat walked the WHOLE closure (4,080 inputs) on the build thread to adopt a handful of audited files, and a rider deep-copied a ~1 MB core a second time (18-28 ms each on the owner's core.json); now the build thread re-stats only the audited classes (same key), foreign_moved= is counted by one whole walk at the landing on the writer thread, and the last rider takes the release copy; not yet read live · **TAKEN 2026-11-23 w1123g-frame2 on DESKTOP-QJ7DDV2 as nekwo in w1123g-frame2**
- **`RT-FU-THE-AGENT-LIST-FRAME-IS-REBUILT-WHOLE-FOR-CHANGES-IT-COULD-APPLY-IN-PLACE` — Eternia's agent list follows each change in place, and a one-shot read answers at once instead of waiting seconds for a rebuild** · group: runtime-followups · from: `RT-FU-ONE-EVENT-AFTER-BOOT-REBUILDS-THE-WHOLE-AGENT-LIST` (lane w1122f-agentlist; owner 2026-11-22: "we need to make it so what builds the frame doesn't have to be rebuilt / that way everything can be rpcs", design note go 2026-11-22) · seen live 2026-11-22 (owner's `agent.log` and `events.jsonl` types): the serve holds no frame it updates; every batch the patch, turn-overlay and running-work lanes cannot express demotes to a FULL core in the worker (3-10 s), and a one-shot hydrate rides it (9.2 s once); demoting kinds that day: `workspace.updated` change=task_activity, and two watchdog `state.reconciled` (chat_db+running_work, no chat named) after every boot · read in code: Eternia already folds the patch, overlay and section frames the stream sends, so the deltas exist and only the serve throws them away · proposal (weakness escalation): 1) a chat_db file move that changed no session row or message digest is not a chat move (landed with this row); 2) the demote line names its event kinds (`kinds=`, landed with this row); 3) ONE resident core in the serve, with the offset it is applied through, to which every patch / overlay / running_work-section frame is applied by the same rules Eternia folds, behind a switch, pinned by a resident == fresh-build equality test; 4) one-shot and hydrate readers answered from the resident core when it is applied through the log end (else they wait for the pending apply, never a build); 5) per-section rebuild for the remaining demote kinds (`workspace.updated` -> boards/goals; an unnamed chat_db move -> the recent-10 chat slice); full rebuild only for a resync or a cold start; 6) persist the resident core off the response path (absorbs `RT-FU-EVERY-AGENT-LIST-BUILD-WAITS-FOR-ITS-CACHE-COPY-TO-REACH-THE-DISK`) · done when: on the owner's box a demote-kind batch costs no full core (`snapshot_build reason=demote` lines gone or section-only) and a one-shot hydrate after boot answers in under 500 ms, the switch read live before it defaults on · LIVE CHECK 2026-11-23: with snapshot.resident_core on, wait for (or cause) a workspace.updated task_activity or an unnamed chat_db reconcile and read agent.log for snapshot_build reason=demote role=sections and its resident_core sections= line, then flip the switch's default on · handoff 2026-11-22 (w1122f-agentlist): (w1122f-agentlist) steps 1 and 2 landed bc46eec6be32; seen live on 7c0f1704485f: no demote build in the 6 minutes after the 23:02 boot, while on bc46 one demote still came 40 s after boot (kinds=state.reconciled:chat_db+running_work, a boot write that changed a chat row); steps 3 to 6 NOT started (lane context spent; owner go for 3 to 6 stands); step 3 design read in code: seed one resident core in the serve hub from every full-core frame it fans out (hermes_cli/harness_parts/serve/subscriptions.py _broadcast_lanes), apply patch frames by a Python port of Eternia's fold (lib/core/services/hermes/runtime/data/mission_read_model_patch.dart: persona_instance and incident keyed upserts with the created stamp, office_actor nested, office_surface, office_conflict, scope with its re-projected active flags, persona in the agents list), the persona_chat_turn overlay (mission_read_model_turn_fold.dart) and running_work section replace; the resident equals fresh-build test can use core_cache.shadow.compare_cores, which already ignores the volatile envelope keys; a hazard the fold resyncs on in Eternia drops the resident core to the next full build · handoff 2026-11-23 (w1122i-residentframe): steps 3-6 landed: step 3 b9340d896402+46d79dd59cae (resident core folded by Eternia's rules, == fresh build test), step 4 55aca25b0f64 (one-shot hydrate from the resident core), step 6 9646edfc6784+7b849dea47e6+cb43ae1d52b9 (cache write off the response path), step 5 c7033ce0aa6a+c6e56920037a (task_activity and unnamed chat_db demotes re-read only their sections); all behind snapshot.resident_core except step 6. Live on the owner's box 2026-11-23 (hermes c4c6137069ff, switch ON in profiles/base config.yaml): an Eternia restart against the warm serve answered the hub hydrate AND the cli --max-frames 1 one-shot from the resident core, waited_ms=1 role=resident each (before: 10.9-14.6 s riding a boot build, 27 s once), at an offset two chat turns past boot, no drop/resync/demote. NOT yet seen live: a demote-kind batch taking role=sections (none arrived in ~15 min). Owed: that read, then flip snapshot.resident_core default on · handoff 2026-11-23 (w1123g-frame2): beside the live read still owed (a demote answered role=sections, hydrates role=resident, no resync/drop, then flip snapshot.resident_core's code default), the resident core now also takes a saved seed at launch (fa97b9512e71) and folds a steer with its channel threads (865e8c3af01a); the owner's base config.yaml keeps snapshot: resident_core: true (owner 2026-11-23) · **TAKEN 2026-11-23 w1123g-frame2 on DESKTOP-QJ7DDV2 as nekwo in w1123g-frame2**

## Filed on arrival — 2026-11-22 (review w1122d.8: the hermes halves of two Eternia rows)



## Filed on arrival — 2026-11-22 (lane w1122g-promptobs: an agent's prompt details leave the agent list, owner ruling 2026-11-22)


## Filed on arrival — 2026-11-22 (lane w1122h-upstreamchat: chat reads and upstream hermes' session reads, owner approved)

- **`RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT` — A reply in a long chat reaches Eternia in well under a second instead of after re-reading the whole chat** · group: runtime-followups · from: `RT-FU-THE-AGENT-LIST-FRAME-IS-REBUILT-WHOLE-FOR-CHANGES-IT-COULD-APPLY-IN-PLACE` (lane w1122i-residentframe live read) · seen live 2026-11-23 (owner's `agent.log`): `turn_section history_ms` for root `persona_chat_personainst_neko_supervisor_agent_346352af_763d89aa30b4` 180 ms at 21:03 (frame 15 KB) -> ~1.5 s at 23:02 (145 KB) -> 3.6-5.2 s on every start/trace/end since midnight; the boot build's `snapshot_persona_chat history_ms` 1,868 ms at 21:39 -> 4,193-5,549 ms since 22:23; trace/channels/pins flat · read in code: not yet · guess: the history read curates every row of the live chat on each read; it should take only rows past the last read plus the kept 40-row tail · done when: on the owner's box `turn_section history_ms` for that chat is under 500 ms and the boot `history_ms` under 1 s · READY 2026-11-23 · handoff 2026-11-23 (w1123g-frame2, readings by w1122i-residentframe on the owner's serve, hermes 66ff90af1a69 + Eternia bd43221c21, 12:49-12:51): snapshot_persona_chat history_ms 4.2-5.5 s -> 1,094 / 784 ms; turn_section history_ms 3.9-4.8 s -> 395 / 242 / 422 / 403 ms; not on the big Neko chat, so the close waits on a turn read on that chat (coordinator's end-of-wave pass); one overlay was still 142 KB: measured on the owner's saved core, a channel's trace (its recent tool trace, 83 entries, 127 KB on neko_mission_lead_beta) rides every frame and overlay though the transcript does not, filed RT-FU-A-REPLY-UPDATE-STILL-CARRIES-THE-AGENTS-WHOLE-RECENT-TOOL-TRACE · **TAKEN 2026-11-23 w1123g-frame2 on DESKTOP-QJ7DDV2 as nekwo in w1123g-frame2**
- **`RT-FU-ETERNIA-SHOWS-THE-SAVED-AGENT-LIST-AT-LAUNCH-EVEN-AFTER-AN-UPDATE` — After hermes updates, Eternia's agent list appears at launch from the saved copy and refreshes in the background, instead of waiting 9-13 s for a full build** · group: runtime-followups · from: `RT-FU-THE-AGENT-LIST-FRAME-IS-REBUILT-WHOLE-FOR-CHANGES-IT-COULD-APPLY-IN-PLACE` · seen live 2026-11-22/23 (owner's `agent.log`): every first boot after a hermes update logs `snapshot_core_cache ... reason=build_stamp_mismatch` and a full `snapshot_build_core reason=boot` of 9,202-16,121 ms that Eternia's hydrate waits on (waited 11-15 s) · read in code: not yet · guess: the saved core is refused whenever its build stamp differs; a stamp mismatch could still serve the saved core (marked stale) at once and rebuild behind it, refusing only on a schema change · owner ruling 2026-11-22: what builds the frame should not have to be rebuilt; readers never wait on a build · done when: on the owner's box, the first launch after a hermes update shows the agent list from the saved copy within 1 s of attach and the rebuilt frame replaces it without a resync, read live · LIVE CHECK 2026-11-23: with snapshot.resident_core on, after a hermes update restart the owner's serve and Eternia; read agent.log for snapshot_core_cache core_source=cache stale=true caller=cli and snapshot_build reason=hydrate role=saved within 1 s of attach, then the hub's authoritative hydrate replacing it with no resync · handoff 2026-11-23 (w1123g-frame2): built fa97b9512e71: a --max-frames 1 hydrate in the boot window (cache lane armed and a build in flight) is answered from the saved core labeled stale and seeds the resident slot (never folded, never a wait answer, replaced by the hub's first full core); refused only for a contract, root or home change (STALE_PAINTABLE_REASONS, which now also bounds the hub's stale-first paint); seen before the change 2026-11-23 12:49: the hub got its stale paint but the cli one-shot rode the boot build 17,860 ms; not yet read live (needs a hermes update + restart, the coordinator's end-of-wave pass) · **TAKEN 2026-11-23 w1123g-frame2 on DESKTOP-QJ7DDV2 as nekwo in w1123g-frame2**
- **`RT-FU-NEKO-HAS-HAD-NO-LAUNCHER-QA-TOOLS-ON-ANY-TURN-SINCE-2026-11-20` — Neko and the other agents that declare the Eternia QA tools get them on their turns again** · group: runtime-followups · from: `RT-FU-A-TOOL-AVAILABILITY-NOTICE-RE-SENDS-ITSELF-AS-A-NEW-CHAT-TURN-EVERY-FEW-SECONDS` (lane w1123j-noticeloop) · seen live (owner's `agent.log` files, every profile): every `chat_lane_tool_form tool_form_receipt` since 2026-11-20 17:26 reads `admitted=0` (567 turns through 2026-11-23 15:58); the last turns with QA tools read `admitted=46` at 15:46 that day; the 2026-11-23 turns steered `launcher_qa (mcp_not_registered_on_lane)`, an execution-time denial (`mcp_admission/registration.py::Admission.outcome`: the registrar returned and `registered_mcp_server_names()` found no `mcp-launcher_qa` toolset); each serve boot shows the same churn: a prewarm registers 47 tools (`MCP: registered 47 tool(s)`), the next admission logs `re-registers 'launcher_qa': transport session replaced or gone` (a second `starting MCP server 'launcher_qa'` in `mcp-stderr.log`), the server's `tools/list_changed` re-registers the tools outside the scope, the next admission logs `a tool was re-registered outside the scope`, and no registration line follows it; not reproduced and not bisected; suspects: the warm re-registration (`mcp_admission/transport.py::_reregister_warm_server`) publishing into a connection-owner registry scope the outcome read does not see (upstream `_register_server_tools` registers under `_server_registry_scope(key)`), or a resident scope recorded with no tools that then reads as still standing (`resident._invalid_reason`: an empty tool set compares equal and `_metered_by` holds over nothing); the plugin holding of lane w1123a-plugins (bc9f28e4f2be, 3c99b1ad8fee) landed 2026-11-23 and cannot explain an outage that began 2026-11-20 · first read: bisect the owner checkout's 2026-11-20 15:46-17:26 window with one Neko turn per step on a QA copy, reading `tool_form_receipt admitted=` · done when: a Neko turn on a fresh serve lists the launcher_qa tools, and a second turn after the `tools/list_changed` churn still does, pinned by a test with its red recorded · reviewed 2026-12-21 w1224.1 (seen live by its lane; needs one live turn to say whether it still happens) · READY 2026-11-23
- **`RT-FU-A-PHONE-AGENT-IS-NOT-OFFERED-A-TERMINAL-IT-CANNOT-RUN` — On a phone, an agent is not offered the terminal tool, instead of spending a turn on a command the phone cannot start** · group: runtime-followups · from: Eternia `MC-PHONE-AGENT-CALL-CONTROLS-SIT-ABOVE-THE-CHAT-NOT-ON-IT` · seen 2026-11-23 on the owner's Android phone (engine at 6c0f433bbb), a Base voice turn on Claude Opus 5.5 asked for the weather: the model called `terminal` with `curl -s "wttr.in/Brooklyn,NY?format=j1"` and got `{"exit_code": -1, "error": "Command execution failed: ModuleNotFoundError: No module named 'tools.terminal_tool_macos_open'"}` (profile `base` state.db), then recovered through `web_extract`; the turn took 41 s with two failed tools · read: a phone cannot start a process (`agent_runtime/spawn_stand_ins.py`), yet the terminal tool is in the phone agent's toolset, and its import reaches a module the phone bundle does not ship · guess, not traced: whether the fix is the phone profile dropping `terminal` from every phone toolset (with the platform hint saying so) or a typed "no terminal on this device" answer before any import · done when: a phone agent's tool list has no terminal it cannot run (or one call answers a typed refusal with no import error), read on a phone or in the phone-bundle closure test · reviewed 2026-12-21 w1224.1 (the phone still offers a terminal that cannot start) · READY 2026-11-23
- **`RT-FU-A-PHONE-AGENT-SEARCHES-THE-WEB-PAGE-IT-JUST-SAVED` — On a phone, an agent can search a web page it just saved to its own cache, instead of being refused as outside a project folder** · group: runtime-followups · from: Eternia `MC-PHONE-AGENT-CALL-CONTROLS-SIT-ABOVE-THE-CHAT-NOT-ON-IT` · seen 2026-11-23 on the owner's Android phone (engine at 6c0f433bbb), same weather turn: `web_extract` saved `profiles/base/cache/web/wttr.in-b6a2b68490.md`; the model's `search_files` over that path answered `{"error": "Path not found: …/profiles/base/cache/web/wttr.in-b6a2b68490.md. this device has no project folder yet", "code": "outside_root"}` · read: on a phone `search_files` is rooted at the device's project folders, so a file the agent's own tool wrote under its profile cache is outside every root and named "not found" · guess, not traced: whether the agent's own cache joins the readable roots, or `web_extract` returns the content without asking the model to search a file it cannot reach · done when: a phone agent reads back what its own web tool saved, read on a phone or pinned by a test · reviewed 2026-12-21 w1224.1 (the saved page is outside the project folders the phone allows (phone/file_tools.py:100)) · READY 2026-11-23
- **`RT-ACCOUNT-ONLY-YOUR-DEVICES-HOLD-ONLY-THE-CALL-ONCE-ETERNIA-USES-IT` — Once Eternia uses the one call, your phone and computers hold only that call, with no second connection beside it and no one-shot sockets for offers** · group: cap-device-pairing · task in Eternia: `TASK-PAIRING-THROUGH-YOUR-ACCOUNT-ONLY` · from: `RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST` (lane w1122d-hmonecall): what that row's design folds into the call and its lane could not retire while Eternia still drives the old lane · built there (read in code and real-socket tests): the call (`agent_runtime/pair_call/`), `runtime.gateway.call.dial|hangup|calls`, Eternia's `call_attach` lane, and the grant arm on a lane, so a computer's Eternia already drives a phone's engine on a lane of the call the phone opened · left: retire the reverse lane's own socket (`reverse_lane/dialer.py`, the park and splice in `reverse_lane/lanes.py`, the `reverse_lane` / `reverse_attach` hello arms, `runtime.gateway.reverse.dial|hangup|lanes`); send the offer and withdraw (`reverse_lane/offer.py`) and the peer methods (`gateway_peers/dial.py`) on the call when one is up; a peer-secret arm for a lane between two computers (only device and grant credentials prove a lane today) · edge case, documented not worked: lanes on a call closed `duplicate_call` close and their caller attaches again, rather than moving to the kept call · reviewed 2026-12-21 w1224.1 (its wait on Eternia is over; keep runtime.gateway.reverse.lanes, Eternia reads it) · BLOCKED 2026-11-24: launcher — `MC-ACCOUNT-ONLY-YOUR-PHONE-AND-COMPUTERS-EACH-TRY-TO-REACH-THE-OTHER-AND-SHARE-ONE-CONNECTION`: Eternia dials and attaches through the call first; then the old lane goes with no legacy path kept · mandate: owner 2026-11-23 "and in regards to using ones connection i meant the call" · rewritten 2026-11-26 w1122d.35: was "send the offer and withdraw (`reverse_lane/offer.py`, with `RT-ACCOUNT-ONLY-THE-COMPUTERS-ETERNIA-HEARS-AT-ONCE-WHEN-YOUR-PHONE-OFFERS-ITS-AGENTS`'s frame)"; that row was closed by the owner as churn (owner 2026-11-26 "Drop all four", 528cfc8347), so no new offer frame rides the call, only the existing offer and withdraw · premise checked 2026-11-26 w1122d.35 (hermes b21f226548, Eternia a15116205f0): holds; the old reverse lane is still served beside the call (`agent_runtime/reverse_lane/dialer.py`, `lanes.py`, `offer.py`, `agent_runtime/serve_rpc/reverse_lane.py`; nothing in them changed since 8f7285815d) and Eternia still dials and attaches through it (its one-call row `MC-ACCOUNT-ONLY-YOUR-PHONE-AND-COMPUTERS-EACH-TRY-TO-REACH-THE-OTHER-AND-SHARE-ONE-CONNECTION` was woken READY by this review, unbuilt), so the block stands; owner 2026-11-24 (relayed by coordinator-w1122d) kept the reverse socket until Eternia moves · architecture: deletion in fork-owned seams only, no upstream file; ONE owner of a connection between two of your devices = the call registry (`agent_runtime/pair_call/registry.py`); the offer and withdraw and the peer methods become frames on a lane of the call, never a second socket; a peer-secret proof for a lane between two computers reuses the existing peer secret check in `agent_runtime/serve_gateway_auth/` (guess: the first step names the file), no new credential kind; the serve-frame and serve-manifest mirrors Eternia reads are re-synced, never hand-copied · files: `agent_runtime/reverse_lane/dialer.py`, `agent_runtime/reverse_lane/lanes.py`, `agent_runtime/reverse_lane/offer.py`, `agent_runtime/serve_rpc/reverse_lane.py`, `agent_runtime/gateway_peers/dial.py`, `agent_runtime/pair_call/` (lanes for offer, withdraw and peer methods), the `reverse_lane` / `reverse_attach` hello arms (guess: `agent_runtime/serve_socket/handshake.py`), `hermes_cli/harness_parts/serve/reverse_lanes.py`; tests `tests/agent_runtime/test_reverse_lane.py` (retired cases go), `tests/agent_runtime/test_pair_call.py` · tests, each red under its named mutation: a hello naming `reverse_lane` or `reverse_attach` is refused with the one refusal (mutation: keep the arm); an offer and a withdraw reach the far engine on the call with no new socket opened (mutation: send them on the one-shot socket); a peer method between two computers rides a lane of their call (mutation: dial `gateway_peers/dial.py` directly); `runtime.gateway.reverse.dial|hangup|lanes` answer unknown method (mutation: keep the verbs) · mandate: owner 2026-11-23 "and in regards to using ones connection i meant the call", under Eternia `TASK-PAIRING-THROUGH-YOUR-ACCOUNT-ONLY`; it narrows (one socket per pair) and adds no account, level or trust path · churn (strict pass): not churn: two sockets per pair are what the owner asked to end, and the retired lane is a second path every later fix would have to patch · no legacy (owner 2026-11-22 "no old-Hermes support", 2026-11-23 "don't develop for legacy stuff"): no version floor or fallback for an Eternia that still dials the reverse lane · done when: the tests above pass on real sockets; the reverse lane verbs and hello arms are gone; read live by this lane with Eternia at or after the landing of `MC-ACCOUNT-ONLY-YOUR-PHONE-AND-COMPUTERS-EACH-TRY-TO-REACH-THE-OTHER-AND-SHARE-ONE-CONNECTION` on two Linux QA copies served from its own worktree: each lists the other's agents both ways and each serve's connection list shows one call and no reverse lane; the phone half on the emulator once the phone pin in Eternia's `installer/hermes/bundled-hermes.lock.json` moves to this row's commit · size M (guess) · filed by lane w1122d-hmonecall · reviewed 2026-11-26 w1122d.35 · ordered 2026-11-26 w1122d.37: the phone-to-computer direction of "only that call" is delivered by `RT-ACCOUNT-ONLY-YOUR-PHONES-ENGINE-OPENS-A-PRIVATE-DOOR-IN-THE-APP-SO-ETERNIA-JOINS-ITS-CALLS` and Eternia `MC-FU-YOUR-PHONE-REACHES-YOUR-COMPUTER-ON-THE-ONE-CALL-TOO-NOT-ON-A-SECOND-CONNECTION-BESIDE-IT` (owner 2026-11-26 "Option 2, private door"); until that Eternia row lands a phone still dials its computers on their gateway, so this row's phone half ("each serve's connection list shows one call") is read after it, while its two-computer half is not held; not folded (different files), both edit `agent_runtime/reverse_lane/lanes.py` only around `_call_handoff`, so the second to land rebases · swept 2026-11-26 w1122d.44: `RT-FU-YOUR-PHONE-OFFERS-AGAIN-TO-A-COMPUTER-THAT-NO-LONGER-HOLDS-ITS-GRANT` (READY, lands first) adds `runtime.gateway.reverse.held` on the same one-shot as `offer` and `withdraw` (`reverse_lane/offer.py`) and makes `withdraw` name its grant ids; this row moves `held` onto the call with them
- **`RT-FU-A-PHONE-USES-ANOTHER-PHONES-AGENTS` — Your phone uses the agents on your other phone, as it uses a computer's** · group: cap-device-pairing · task in Eternia: `TASK-PAIRING-THROUGH-YOUR-ACCOUNT-ONLY` · from: `RT-PKG-A-PAIRED-DEVICE-CHATS-WITH-THIS-COMPUTERS-AGENTS-THROUGH-THE-SERVES-RELAY` (owner 2026-12-21: every one of his devices reaches the others) · read in code 2026-12-21, not run: no credential is ever made between two phones; `eternia_device_pairing/lib/src/pairing/pair_request.dart` gives a `mobile` device no install id, so it is never asked to pair, and `agent_runtime/peer_calls/pair_call/listener.py` admits only a grant the phone itself minted, offered to computers alone; the call, its lanes and the namespace check would carry it · do: a phone answers another phone's account request with a one-shot code, exchanged on the phone's listener for a grant, so no long-lived token passes through the account · done when: two phones of one account pair and one chats with the other's agent · size: M · filed 2026-12-21 by w1222u-hmrelay (unreviewed) · waits: `RT-PKG-A-PAIRED-DEVICE-CHATS-WITH-THIS-COMPUTERS-AGENTS-THROUGH-THE-SERVES-RELAY` · DEFERRED 2026-12-21: coordinator: after the switch, no gate
- **`RT-FU-BEFORE-RELEASE-PHONES-SHIP-A-CRYPTOGRAPHY-AT-OR-ABOVE-THE-SECURITY-FLOOR` — Before release, phones move to a `cryptography` at or above the 50.0.0 security floor, so a phone carries no library the desktop refuses** · group: runtime-followups · from: `RT-ACCOUNT-ONLY-YOUR-COMPUTER-CAN-OPEN-THE-CALL-TO-YOUR-PHONE-WHILE-ETERNIA-IS-IN-FRONT` (lane w1122d-hmphonelisten, filed on the owner ruling below) · RULED 2026-11-24: owner (relayed by coordinator-w1122d) "for now use 48 but before release we need to update it file it as a deffered release row" · seen (read 2026-11-24, w1122d-hmonecall measure): `pypi.flet.dev` has `cryptography` for cp314 only up to 48.0.0 build 10 (android_24_arm64_v8a, android_24_x86_64, ios_13_0_arm64_iphoneos); PyPI has no Android or iOS wheel of 50.x; the desktop pins 50.0.2 with a 50.0.0 floor (`pyproject.toml`) for CVE-2026-69247 (Bleichenbacher oracle in PKCS#7 EnvelopedData, fixed 50.0.0), GHSA-m2h6-j472-rp4c (a wildcard DNS name escapes permittedSubtrees, fixed 49.0.0) and GHSA-jwv3-5hgf-82ww (exponential path-building on duplicate self-signed intermediates, fixed 49.0.0) · the exception meanwhile: phones only ship 48.0.0, pinned in `agent_runtime/bundle_profiles/phone_wheels.lock.json` and admitted by ONE named phone-only exception in `scripts/bundles/phone_wheels.py::version_problems` (`PHONE_ONLY_VERSION_EXCEPTIONS`), used for the phone listener certificate only (`agent_runtime/gateway_tls.py`); the phone mints and verifies its own self-signed certificate and does no PKCS#7 or chain building, so none of the three is reached on the listener path (read, not proven by a test) · ways out: build cryptography 50.x ourselves (Android here with the NDK and `cargo-ndk`, iOS on the Mac: this box compiles iOS targets but cannot link them), commit the wheels and pin them by repo path as `eternia-project-files-match` is; or request 50.x in Flet's GitHub discussions (Packages) and pin their build · done when: every phone target's `cryptography` wheel in `phone_wheels.lock.json` is at or above 50.0.0 and the 48.0.0 entry of `PHONE_ONLY_VERSION_EXCEPTIONS` is removed, so `version_problems` holds phones to `uv.lock` again · waits: v0.1 · reviewed 2026-12-21 w1224.1 (the phone still pins cryptography 48.0.0; owner: before release) · DEFERRED 2026-11-24: owner ruling — a release row; 48.0.0 ships on phones until then · see 2026-11-24 (review w1122d.33): owner 2026-11-24 "Every phone ships engine"; Eternia `MC-ACCOUNT-ONLY-EVERY-ANDROID-BUILD-CARRIES-THE-AGENT-ENGINE` puts this closure in every Android build, so 48.0.0 rides every Android build until this row lands, and the iPhone build after it

## Filed on arrival — 2026-11-25 (Neko Mission Lead Beta, operator chat: a refused send after the owner's hard refresh)

## Filed on arrival — 2026-11-26 (review w1122d.37: the phone's private call door, owner ruling "Option 2, private door")

## Filed on arrival — 2026-11-26 (review w1122d.39: Allow access changes reach devices on the call)


## Filed on arrival — 2026-11-26 (review w1122d.40: refused hellos from your own devices and the pairing lockout, owner ruling "sounds good")

## Filed on arrival — 2026-11-26 (lane w1126b-micdiag: the hermes half of Eternia's full-duplex agent call, owner "if it needs a first class plan that should be filed")

## Filed on arrival — 2026-12-04 (lane w1127m-hmlive: owed live reads after the hermes primary fast-forward)

- **`RT-FU-A-BOARD-CLOSE-KEEPS-A-ROW-BLOCKED-WHILE-A-LISTED-WAIT-IS-LIVE` — A board close keeps a dependent blocked until its last live prerequisite closes** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS`; Hermes twin of Eternia `QA-FU-A-CLOSE-WAKES-A-ROW-ITS-WAITS-FIELD-STILL-HOLDS` · observed 2026-12-09 at 384622414d: `row_defects` accepted a BLOCKED status naming RT-FIRST with RT-FIRST and RT-SECOND in its waits field; `wake_dependents` woke the dependent on closing RT-FIRST with RT-SECOND still live · done when: the queue grammar and the close path reject an omitted live, brain-qualified row wait before changing the board; keep the status blocker list authoritative, preserve historical and event waits, and prove valid two-close progression · reviewed 2026-12-21 w1224.1 (wake.py reads the status list only, never the waits field) · reviewed 2026-12-23 w1258.1 (kept, smaller: a row named in the status prose already holds it since 2026-11-14; what is left is a row named only in the waits field, held by the same arm instead of a refused close) · READY 2026-12-23 · **TAKEN 2026-12-23 w1258-hmrealm on nekwo-ubuntu24 as nekwo in w1258-hmrealm**
- **`RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM` — One drawing shows which Hermes fork feature leans on which and in what order to extract them, and the downward-only import gate reads the same layers** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (owner 2026-12-11 to the coordinator: "are the hermes features broken up well enough? to tell we should also make a package dependency map for hermes too and make sure it only reaches downwards like launcher", then "Yes, start it" and "have it do a feature dependency map too we need it for the extraction"; brief hmdeps1) · what: `scripts/fork_feature_map.py` draws feature-to-feature import edges (function-body imports counted, `TYPE_CHECKING` left out, as W0-G6 does) with counts, each end's layer, upward edges and cycles, an extraction order in waves with each feature's waits and extraction state, and each feature's page lists what it uses, what uses it and the upward edges it owns; W0-G6's domain arm reads each module's layer from its feature in `fork-features.yaml` instead of the plan's §5.1 table, its shrink-only baseline re-keyed to feature pairs; badly cut features get one DEFERRED split or move row each for the owner · extends the archived `RT-PKG-THE-RUNTIMES-PACKAGES-ONLY-IMPORT-DOWNWARD-COUNTING-LATE-IMPORTS` (DONE) rather than reopening it · architecture: map tool, W0-G6 gate and fixture, docs and rows only; no feature code moves; no ceiling rises · done when: the map draws the dependencies and the order, `--check` is green, the gate reds a new upward import and its baseline is the feature-keyed count · size: M · READY 2026-12-11 · **TAKEN 2026-12-11 w1127m-hmdeps1 on nekwo-ubuntu24 as nekwo in walk2-hm**
- **`RT-PKG-AN-AGENTS-ACCESSIBLE-SKILLS-ROWS-SAY-WHICH-POINTER-EACH-SKILL-CAME-FROM` — An agent's accessible-skills rows say which pointer each skill came from, so Eternia's Skills sheet can show them when the live agent read is missing** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (filed 2026-12-11 by Eternia lane w1127m-skillsptrE2 through filing lane w1127m-skillptrrow, for Eternia rows `CORE-FU-THE-SKILLS-SHEET-SAYS-WHERE-EACH-SKILL-COMES-FROM-AND-A-DROP-ADDS-A-POINTER` and `CORE-FU-A-REALMS-SKILLS-ARE-THE-SKILLS-IN-ITS-FOLDER-AND-ITS-GRANT-SECTION-GOES`) · read in code, not reproduced, 2026-12-11 at `704194e8c7`: `agent_runtime/prompt_observability/skills_resolver.py` reads the persona's pointers (`skill_pointers(...)`, lines 187-191, kept as `pointer_texts`) and resolves each with `resolve_skill_pointer`, but each `accessible_skills` row (lines 284-302) carries name, kind, status, `source` (persona_instance|persona_definition|profile_skills_snapshot), assignment_source/policy, load_state, resolution_status, `source_kind`, content_hash, candidate_count, compatibility and no pointer; since the skills-pointer change (`RT-PKG-AN-AGENTS-SKILLS-POINT-AT-WHERE-EACH-SKILL-LIVES`, DONE) other skill rows carry `skill_pointer_row` {pointer, skill, source} (`agent_runtime/vocabulary/skill_pointer.py:63`; used by `skills/share.py`, `skills/inventory.py`, `persona_templates/rows.py`), so Eternia's sheet, which falls back to the last turn's assigned skills through these rows when the live agent read is missing, gets no pointer · what: each `accessible_skills` row also carries its pointer as `skill_pointer_row(pointer)` gives it, built by that one helper, no second spelling; the row's existing `source` (assignment origin) already holds that key, so the plan nests it (`skill_pointer: {pointer, skill, source}`) rather than spreading it, and says so in the manifest · architecture: fork-owned, the prompt-observability feature behind its door (`agent_runtime/prompt_observability/`), reading the pointer helper from `agent_runtime.vocabulary` as the skills door's rows do; no upstream edit (fork route first) · done when: a turn's `accessible_skills` row for a `local/<skill>` and a `realm/<realm>/<skill>` assignment each carry the matching pointer fields; a test pins both and the existing `source` value unchanged · siblings: `RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL` · mandate: owner 2026-12-11 skills-pointer ruling (skill lists hold `local/<skill>` / `realm/<realm>/<skill>` pointers; rows carry `skill_pointer_row`); no new behaviour beyond adding the field · size: S · reviewed 2026-12-21 w1224.1 (rows carry no pointer; Eternia reads a flat `pointer`) · READY 2026-12-11
- **`RT-PKG-A-PAUSED-AGENTS-REFUSED-DELEGATION-SAYS-HOW-TO-RESUME-WITHOUT-THE-TERMINAL` — A paused agent's refused delegation says how to resume it without the terminal** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (filed 2026-12-11 by Eternia filing lane w1127m-filer1211, beside launcher `CORE-FU-AN-AGENT-WHOSE-DELEGATION-IS-PAUSED-SAYS-SO-WHERE-YOU-CHAT-WITH-IT`) · read in code at `d292b712fa`, not reproduced: `agent_runtime/agents/subagents/spawning.py::PAUSED_MESSAGE`, returned by `spawn_pause_refusal` through the eternia-harness `pre_tool_call` hook for a paused profile's new `delegate_task`, says to clear the pause with the TUI's `p` in /agents or the `delegation.pause` RPC; both set upstream's process flag (`tui_gateway/methods_session.py`, `delegation.pause`), not this profile's marker file, which only `inspect_spawning`'s `spawning.set` for a `native_worker` clears (Eternia's sub-agent settings), so the words are false for this pause; the serve's and the compute host's pauses stay upstream's process flag with upstream's text (`agent/subagents/spawn.py`, `agent/subagents/continuation.py`), left alone · what: the fork's refusal says this agent's delegation is paused and is resumed from its sub-agent settings in Eternia (or by removing the profile's `delegation_spawn_paused` marker), with no Eternia button text copied into Hermes · architecture: fork feature `agents` (`docs/agent-runtime-harness/reference/fork_feature_map/agents.md`, `agent_runtime/agents/subagents/spawning.py`, part `subagents`); the pause's one owner is the profile marker; fork route only, no upstream edit · mandate: owner 2026-12-11 (R2, delegation pause), "yes it should just be clear that its paused so no one is stuck or confused"; the pause keeps surviving a serve restart · related: launcher `CORE-FU-AN-AGENT-WHOSE-DELEGATION-IS-PAUSED-SAYS-SO-WHERE-YOU-CHAT-WITH-IT` · rewritten 2026-12-12: was "names both ways to resume that are true: the TUI's `p` in /agents and Eternia's sub-agent settings"; the TUI key does not clear this pause · done when: a paused profile's refused `delegate_task` names the Eternia sub-agent settings and the marker and not the TUI key, pinned through `spawn_pause_refusal` in `tests/agent_runtime/test_subagent_spawning_native.py`, and the marker still survives a serve restart · size: XS · reviewed 2026-12-12 w1127m.60 · reviewed 2026-12-21 w1224.1 (the message still names the terminal key) · DEFERRED 2026-12-11: rows found mid-task wait at the bottom for one churn review · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`

## Filed on arrival — 2026-12-10 (workspace slots audit)

- **`RT-FU-A-SLOT-SAVE-KEEPS-FOLDERS-ADDED-BY-ANOTHER-EDITOR` — Saving workspace folders keeps another editor’s newer changes** · group: runtime-followups · from: `TASK-A-WORKSPACES-FOLDERS-ON-THIS-MACHINE-ARE-SET-UP-THROUGH-ONE-SLOTS-SERVICE` · read in code, not reproduced: `agent_runtime/serve_rpc/workspace_slots.py::_slots_declare` calls `agent_runtime/workspace_slots.py::declare`; `refuse_stale` checks the send timestamp and `apply_declared_set` tombstones omitted names. `EterniaLauncher/packages/eternia_workspace_slots/lib/src/workspace_slots.dart::WorkspaceSlots._declare` stamps its replacement at send, so an old list can remove a newer slot and drop its assignments, worktrees and category shares · do: compare the caller’s read `expected_issued_at` to the stored document atomically with replacement, including the absent-document case, and refuse `stale_revision` before any write or removal side effect when it differs. Return the read token through the typed method lane and preserve intentional removal and pending Brain promotion · done when: the later save from the stale editor is refused and a newly added slot and its related state survive, while intentional removal from a current document still works · handoff 2026-12-10: coordinate the Eternia caller transition with launcher `CORE-CAP-WORKSPACE-SLOTS-DECLARE` (w1210u-slots-declare) · reviewed 2026-12-21 w1224.1 (the save compares only send times (workspace_slots.py:291), so an old list removes a newer folder) · folded here 2026-12-21 (row sweep w1224e): an agent's folder choices saved for another workspace (`RT-FU-AN-AGENTS-OLDER-FOLDER-CHOICES-CANNOT-FOLLOW-IT-INTO-ANOTHER-WORKSPACE`); two saves with the same clock (`RT-FU-AN-EQUAL-CLOCK-WRITE-IS-REFUSED-OR-TAKEN-BY-ONE-RULE`) · READY 2026-12-10

## Filed on arrival — 2026-12-10 (Tool Access lower-layer dependency)

## Filed on arrival — 2026-12-12 (Lens web-page monitoring widening)

- **`RT-FU-LENS-MONITORS-WATCH-WEB-PAGES-WITH-TWO-TIER-EXTRACTION` — Lens monitors can watch shopping and web pages for prices, stock and listings without heavy browser polling** · group: runtime-followups · from: Eternia `TASK-LENS-MONITORS-READ-THE-AGENT-SERVICE-THROUGH-ONE-LENS-SERVICE` · read in code, not reproduced: `agent_runtime/lens/sources/__init__.py` (`SOURCE_READERS`) supports `HTTP_JSON`, `PROMETHEUS`, `SQL_READONLY`, `COMMAND_ALLOWLISTED` and `PUSH`, with no native web-page or HTML feed reader yet, though `typed_result` already provides `total_cost`, `fx_rate`, plausibility and outlier guards · do: add two-tier web-page monitoring in Hermes (`agent_runtime/lens/sources/`) after Lens extraction closes: Tier 1 `HTTP_HTML` (plain HTTP GET with conditional ETag/If-Modified-Since caching and host-pinned credentials, extracting structured JSON-LD `schema.org/Product` / `Offer` / `Event`, OpenGraph meta tags and RSS/Atom first, with CSS selector/text fallback) feeding straight into `typed_result`, `total_cost`, `fx_rate` and outlier guards; Tier 2 an opt-in, slow-cadence, budget-capped rendered source only for JS-only pages that fail Tier 1, returning clean `blocked` or `captcha` refusals without bypassing anti-bot gates; pair with agent-assisted authoring that inspects a URL once and generates the leanest Tier 1 manifest · architecture: Hermes owns every Lens feed kind, fetch, refusal and typed value (`agent_runtime/lens/sources/` and `agent_runtime/lens/feed.py`); Eternia `packages/agents/eternia_lens/` authors and renders the new feed kind from Hermes's contract with no Dart-side scraping or legacy shims · mandate: owner 2026-12-12 ("yes please file it for me and push it" on the two-tier `HTTP_HTML` + opt-in budget-capped rendered web-page monitoring design, held until Lens extraction closes) · done when: a sealed `HTTP_HTML` monitor reads a JSON-LD product page (price and availability) with conditional caching and outlier guards, an opt-in slow-cadence rendered source respects the Lens budget and refuses bot-gated pages cleanly, end-effect tests with killing mutations pass, and Eternia's Lens panel authors and displays the new feed kind live · size: L · waits: launcher `TASK-LENS-MONITORS-READ-THE-AGENT-SERVICE-THROUGH-ONE-LENS-SERVICE` · reviewed 2026-12-21 w1224.1 (owner asked for it; not built) · DEFERRED 2026-12-12: owner — widen Lens with web-page monitoring only after Eternia's Lens extraction closes (runbook "A widening needs the owner's ask")

## Filed on arrival — 2026-12-12 (Lens actions contract — unblocks Eternia `CORE-CAP-LENS-ACTIONS`)


## Filed on arrival — 2026-12-12 (Chat billed-lane attribution — unblocks Eternia `CORE-AGENT-CHAT-USAGE-SAYS-WHAT-A-CHAT-COSTS-FROM-WHAT-HERMES-REPORTS`)


## Filed on arrival — 2026-12-12 (Lens ingress auth choices — unblocks Eternia `CORE-CAP-LENS-ROUTES`)


## Filed on arrival — 2026-12-12 (lane w1127m-hmqamark1: what fixing the QA mark on an own-store copy left; waits for a review batch)

- **`RT-FU-A-PASTED-ANTHROPIC-KEY-KEEPS-ITS-STATUS-IN-A-PROFILE-WHOSE-ROOT-HOLDS-ANTHROPIC-ROWS` — A pasted Anthropic key keeps its spent or refused status in a profile that also borrows the root's Anthropic sign-in** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` · read in code and reproduced around the fix (lane w1127m-hmqamark1, 2026-12-12): `agent/credential_pool.py::persist_pool_entries` sends a single-use provider's rows from a profile with none of its own only to the root by update-only write-through (#100339); the fork's four additive lines keep them in the profile when the root holds no rows and no row carries a refresh token, but where the root holds Anthropic rows (or seeds one with a refresh grant) a key pasted into the profile's `.env` is still re-seeded on every load without its status, so a real 429 or 401 on it never holds and readiness never reads quota_exhausted / auth_failed · what: an upstream PR on the #100339 write-through that keeps a profile's own seeded rows (no refresh grant) in its own store without shadowing the root's borrowed rows, then the fork's four lines retire · architecture: upstream `agent/credential_pool.py` (hermes fork route first: the path seams cannot see the provider); ledger row `agent/credential_pool.py` · security: none new; no grant is ever copied · mandate: none of its own · done when: a profile borrowing the root's Anthropic sign-in keeps a pasted key's marked status across loads · size: S · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (upstream file; needs the owner to allow an upstream change) · DEFERRED 2026-12-12: an upstream PR, drafted and asked first
- **`RT-HERMES-TELLS-ETERNIA-WHEN-A-CALL-OR-A-LENT-PHONE-CHANGES` — A computer stops saying a phone is connected the moment the phone goes or takes its agents back, not up to half a minute later** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (Eternia lane w1217d-devpair2, device pairing's phone read) · kind: defect · seen live 2026-12-17 (emulator phone and a Linux computer, Eternia `958ba1a9d8`): with Allow access turned off on the phone, the computer's row still said Connected for 13 to 25 s, though Hermes had already dropped the accept (`accepts: []`), so no access was open; read in code: `reverse_accept_withdrawn` (`agent_runtime/serve/rpc/serve_rpc/reverse_lane.py`), `pair_call_up` (`agent_runtime/peer_calls/pair_call/registry.py`) and `pair_call_closed` (`pair_call/call.py`) go only to Hermes' own log, so Eternia finds out by asking again on a timer · do: a pushed change for calls and for lent phones, on the pattern of `runtime.gateway.peers.changed` (`agent_runtime/serve/socket/serve_peer_directory_subscriptions.py`); Eternia then drops its repeated asking · security: the push names installs and states only, never a token, and goes only to the computer's own Eternia · done when: each of the three changes reaches a subscribed Eternia within a second, with a test red when the push is removed · size: S · reviewed 2026-12-21 w1224.1 (calls are pushed now (824e0d72b23); left: a phone taking its agents back) · reviewed 2026-12-23 w1258.1 (kept, smaller: calls are pushed; left is a lent phone's offer or withdrawal, told by the same operator-only calls notice; Eternia does not listen for that notice kind yet, its own half) · READY 2026-12-23 · **TAKEN 2026-12-23 w1258-hmrealm on nekwo-ubuntu24 as nekwo in w1258-hmrealm**

## Filed on arrival — 2026-12-12 (lane w1127m-hmmaphome1: what naming the features' fixed homes left; waits for a review batch)
- **`RT-PKG-EACH-STORES-FILE-LOCATIONS-LIVE-WITH-THE-FEATURE-THAT-OWNS-THE-STORE` — Each store's file locations live with the feature that owns the store, so the install's one 1,120-line path catalogue shrinks to the install root and its safe-name helpers** · group: hermes-runtime-packages · from: `RT-PKG-WHERE-THIS-INSTALL-KEEPS-ITS-FILES-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR` (its last needs-rewrite file; filed by review batch w1127m.73 on the coordinator's brief) · seen 2026-12-12 in code at `374ce2de4c`: `agent_runtime/install_roots/paths.py` is 1,120 lines, sorted needs rewrite (`fork_feature_map/install-roots.md:73`: the path catalogue of every store in one file, imported by 221 non-test and 278 test files); its only upward imports are three lazy `from agent_runtime.office import actor_file_token` at :349, :360, :371 (the map's 3 office links); 33 of its names ride the install-roots door lazily (`install_roots/__init__.py` ~66-125) · what each part becomes (groups by line range, callers by feature from an import scan; owners marked guess where the caller list does not settle it): stays in install-roots as one small `roots` module: `store_root` and its isolation and namespace gates (:12-20) and the pure helpers `safe_path_token`, `is_windows_reserved_component`, `unlink_quietly`, `safe_mtime`, `path_exists_safe` (:970-1065); office: the office group (:326-410, office/<ws>/office.json, actors, archive, conflicts) with `actor_file_token` local, which removes install-roots' 3 office links; store: the record directories and files store and many features read (workspaces and realms dirs in :168-245, the store-level files :668-827: agents, incidents, events, supervision, locks, snapshot.json, deleted archive, derived cache, prompt observability, patch diffs; the record paths :942-968); board: the boards dirs (:168-245, boards/<id>/cards, archive, conflicts, idempotency); realms: the realm-sync and publishing clones (:248-285), the persona and office baselines (:412-449) and the record and flow baselines and conflicts in :451-664; lens: lens recipes (:451-664); the levels, maps and prefabs stores in the same range go to the feature serving `runtime.level` and `runtime.map` (guess office); agents: the persona-instance, alias and mint-receipt paths (:23-142) and `persona_instances/<id>` (:830-900); chat-turn: the agent-create and chat-turn reservations, settles, send queue and goal bindings (:23-142, :830) and chat folders (:146-165, guess chats); workspaces: workspace files, slots and slot worktrees (:830-900); chats: chat exports, `workspace_chats/<ws>/state.db` and the chat fold (:830-900); work: work brain, worktrees, runs and schedules (:902-940); courses (:288-324): sorted at its slice (callers realms, work, chats, chat-turn; guess chat-turn); devices: the gateway install record (:1068-1077, already takes the root as an argument); serve: the serve filename constants (:1088-1096); messaging: the messaging files (:1099-1120); deleted: `agent_create_reservations_dir` (:61) and `native_route_chat_folder_owner` (:164) are called only by tests, and the dirname constants with no reader outside the file are checked and dropped at their group's slice · rule for every move: a path moves to its store's owner only when every caller sits at that owner's layer or above (store is L1, so a group with a store or install-roots caller goes to store or stays in `roots`); upward callers reach the owner's door, never a re-export from install-roots; the snapshot (L3) callers leave with `RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL` or repoint · architecture: install-roots (L1) and each owner's feature (`fork_feature_map/<feature>.md`); fork-extraction-runbook.md (folder and facade, no re-export shim, lower layers first); move-only commits per group; no upstream line beyond imports · single owner: each path and dirname lives once, with its store's owner; the realm-sync tree root (`realm_sync_root`, :251) is realms' · slices, in order: (1) office group into office (S; startable now, every caller is L2 or above); (2) the store groups into store (M); (3) board, work, workspaces, chats, agents, chat-turn, lens, devices, serve and messaging groups, each moved by its own feature's door row or a move-only slice here (M); (4) the realms groups after `RT-PKG-REALMS-AND-SYNC-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR` lands (S); (5) `paths.py` deleted, the door's 33 lazy names repointed, map redrawn · done when: `agent_runtime/install_roots/paths.py` is gone, install-roots keeps only `roots` (store root, gates, safe-name helpers), install-roots has no link up to office, `scripts/fork_feature_map.py --check` is green with no new upward edge, and a door test per moved group pins one real path the consumer gets · mandate: owner 2026-12-11 "Yes, start them" (the install-roots door row); a refactor, no widening · security: path safety is unchanged (the same `safe_path_token` and isolation gates, now in `roots`) · size: L (S per slice except the store group) · filed 2026-12-12 by w1127m-review73 · reviewed 2026-12-12 w1127m.73 (meant to: every store's file locations live with the store's owner and install-roots keeps only the root; slices 1-3 startable, slice 4 waits on the realms door row) · READY 2026-12-12 · handoff 2026-12-13 (w1127m-hmstore1): slices 1-4 done: every store's locations now live in its feature's locations.py behind its door (office, store, console, devices, messaging, prompt_observability, agents, chat_turn, chats, work, workspaces, board, lens, realms; prefab and lens-recipe baselines and the level and map stores went with realms, which already serves office and lens), each reading the install root through the lazy door at call time; paths.py 1,120 -> 160 lines; install-roots|office 4 -> 1 (namespace_seed/instances, held); native_route_chat_folder_owner deleted; agent_create_reservations_dir kept (the receipt path's folder, read by tests); the rekey census now probes every locations.py and filed persona_chat_leases DERIVED. Left (slice 5): paths.py keeps store_root and its gates, safe_path_token, is_windows_reserved_component, unlink_quietly, safe_mtime, path_exists_safe, the test-only snapshot_path (delete with its 2 tests) and the 4 serve filename constants, which stay until the snapshot frame code is deleted (waits on RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL; coordinator 2026-12-13); then rename it roots.py and repoint the ~220 'from agent_runtime.install_roots import paths' importers to the door names (store_root mostly), keeping monkeypatch targets on the module the name is read from; REALM_SYNC_LEGACY_LOCAL_CLONE (realms/locations.py) is a legacy carry-over reader to file under realms · handoff 2026-12-19 (w1219ah-hmstores): w1219ah-hmstores (owner 2026-12-19: Hermes's foundation, its modules, is finished first): slice 5 done. snapshot_path deleted; the serve's file names moved to install_roots/serve_files.py (landed 081ff4ba11); paths.py renamed roots.py with every importer repointed by scripts/codemods/install_roots_paths_to_roots.py (lane/w1219ah-hmstores-4 c9ea689067). Left before close: install-roots' one office link (namespace_seed/instances' office read, held by the office door), the done-when's 'no link up to office'. · **TAKEN 2026-12-19 w1219ah-hmstores on nekwo-ubuntu24 as nekwo in w1218yk-hmrealm**

## Filed on arrival — 2026-12-13 (Eternia lane w1127m-mcchats4: a placed agent's chat turn tells no chat list)


## Filed on arrival — 2026-12-18 (Eternia AI bloat audit: Hermes facts Eternia re-derives)


## Filed on arrival — 2026-12-18 (lane w1218u-hmchat: what the first-send placement leaves; waits for a review batch)

## Filed on arrival — 2026-12-18 (Eternia lane w1218v-identity2: agent facts Eternia still works out itself)

## Filed on arrival — 2026-12-18 (Discussions local account isolation, waits for review)
- **`RT-FU-LOCAL-CONSOLE-ACCOUNT-ISOLATION` — Local console credentials and encryption protect each account’s private records** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`, owner ruling on Discussions H5 · verified in code: the local machine owner can assert an account digest and read state.db. Paired devices and computers are bound to their grant. · done when: authenticate each local account independently and encrypt owner-private rows with separate account keys. Prove impersonation fails and a database copy alone discloses no private content. · filed 2026-12-18 by w1218-disc-h17 (unreviewed) · reviewed 2026-12-21 w1224.1 (owner choices needed; see the owner list) · NEEDS PLAN 2026-12-18: Define account key custody, recovery and migration before implementation.

## Filed on arrival — 2026-12-18 (lane w1218zv-acctwrites: agent-record writers outside the one rule)

## Filed on arrival — 2026-12-18 (hermes connection audit)

## Filed on arrival — 2026-12-19 (lane w1219ao-hmlegacy: what the legacy deletion held back)

## Filed on arrival — 2026-12-19 (lane w1218yn-hmmods2: the module sort)

## Filed on arrival — 2026-12-19 (lane w1219an-hmupcmp: the upstream v1.0.7 comparison)

## Filed on arrival — 2026-12-19 (lane w1219ap-hmv1: what the upstream v1.0.7 merge left; waits for a review batch)
- **`RT-FU-A-MICROSOFT-STORE-INSTALL-CAN-INSTALL-AND-REPAIR-ITS-GATEWAY-TASK` — A Microsoft Store install of Hermes can install and repair its gateway task, instead of being refused for having no virtualenv** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1219ap-hmv1, found under `FH-UP-THE-FORK-TAKES-UPSTREAM-V1-0-7`) · read in code 2026-12-19 on the merge: v1.0.7's Store install runs the package's bundled `tools/python-3.14/python.exe` with no venv; the fork line in `hermes_cli/gateway_windows.py:392-396` asks `resolve_managed_python()` (`agent_runtime/messaging/upstream_gateway/gateway_boot.py:47`), which raises `ManagedPythonUnavailable` without a Hermes venv, so `gateway install` and the launcher repair refuse; upstream's 19 tests in `tests/hermes_cli/gateway_windows_store/` are strict-xfail in `fork_marks.py` meanwhile · do: let the managed-python resolver answer the Store package's interpreter (or drop the fork line where upstream's `get_python_path` now covers it), then remove the 19 xfail rows · architecture: messaging feature's gateway boot door; one existing fork line in an upstream file · mandate: inside `TASK-RUNTIME-FOLLOWUPS`; widens no ruled feature · size: S · reviewed 2026-12-21 w1224.1 (a Store install is still refused (gateway_windows.py:392)) · DEFERRED 2026-12-19: filed mid-task, waits for the churn review · waits: `FH-UP-THE-FORK-TAKES-UPSTREAM-V1-0-7`

## Filed on arrival — 2026-12-19 (coordinator brief for lane w1219aw-hmjobmap: every fork module's job on the map, then the duplicate sweep)
- **`RT-PKG-ONE-CHAT-TEXT-REDACTOR-MASKS-REPLIES-HISTORY-AND-DISPLAY-ROWS-ALIKE` — A secret in an agent's reply is masked the same way when it is streamed, spoken, saved and shown in a list row** · group: hermes-runtime-packages · from: `RT-PKG-ONE-REDACTION-PATH-MASKS-EVERY-TOOL-VIEW-AND-CHAT-TEXT` (lane w1219aw-hmjobmap) · mandate: fork-extraction-runbook.md "The shared rules" (two modules doing one job: widen one) · read in code 2026-12-19: chat_turn/engine/chat_text.redact_persona_chat_text (regex) misses a Bearer token and a bare sk-ant key; persona_chat_continuity/bounds.redacted_chat_text passes token: abc and my token=abc123 and also shapes what the model sees (native history, tool arguments, skill preloads); four inline TEXT_SECRET_ASSIGNMENT_RE copies (running/rows.py, builds/unknowns.py, board/summary.py, persona_templates/rows.py) mask display rows a third way, and event_summary, child_events and persona_templates/rows each keep a _safe_text that collapses and scrubs short display text (group display-text-sanitizers) · do: one chat redactor (secret-field JSON pass, mask_known_key_shapes, upstream's assignment pass, the assignment regex on non-JSON text or JSON string values only, clarify tickets spared) that every reply, history and display-row path calls, with an every-path test · architecture: in vocabulary, beside operator_view; model-visible text keeps its JSON intact · done when: chat_text.py and the inline copies are gone and the test is green · size: M · waits: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` · filed 2026-12-19 by w1219aw-hmjobmap · reviewed 2026-12-21 w1224.1 (a Bearer token or a bare key is not masked in a saved reply (chat_turn/engine/chat_text.py)) · DEFERRED 2026-12-19: found mid-task; waits for a review batch · note 2026-12-21 (w1222w-hmworking, 6a8f3f5392a): replies told to a paired device, a room and the voice reader now mask all three kinds; what is left here is the raw streamed pieces, the password in the saved row, and the finished reply on the owner's own desktop, which is not a switch blocker: that screen already got the raw stream
- **`RT-PKG-A-CHAT-DELETE-USES-UPSTREAMS-COMPRESSION-CHAIN-DELETE` — Deleting a chat also retires its media and runs upstream's cleanup hooks, because it uses upstream's own chain delete** · group: hermes-runtime-packages · from: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` (lane w1219aw-hmjobmap's module-level sweep, `docs/agent-runtime-harness/reference/fork-same-jobs.yaml`) · mandate: fork-extraction-runbook.md "The shared rules" (two modules doing one job: widen one) · read in code 2026-12-19: group compression-lineage-delete: chats/sessions/session_extensions.py walks and deletes the compression chain with raw SQL beside SessionDB.delete_session(include_compression_chain=True) · do: chat_delete calls delete_session; session_extensions.py and non_continuation_child_filter go; the retired scratch purge goes (legacy) · architecture: chats keeps its door; upstream's store is the keeper · done when: session_extensions.py is deleted · size: S · waits: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` · filed 2026-12-19 by w1219aw-hmjobmap · reviewed 2026-12-21 w1224.1 (the chat delete still skips upstream's cleanup (session_extensions.py)) · DEFERRED 2026-12-19: found mid-task; waits for a review batch
- **`RT-PKG-SKILL-FOLDERS-ARE-WALKED-BY-ONE-WALKER` — Every skill list finds categorized skills too, because one walker and one frontmatter cache read the skill folders** · group: hermes-runtime-packages · from: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` (lane w1219aw-hmjobmap's module-level sweep, `docs/agent-runtime-harness/reference/fork-same-jobs.yaml`) · mandate: fork-extraction-runbook.md "The shared rules" (two modules doing one job: widen one) · read in code 2026-12-19: group skill-package-walk-and-frontmatter: inventory, external_links, view_result and freshness walk or parse on their own · do: they call skills/scan.iter_skill_packages and frontmatter.cached_skill_frontmatter · architecture: inside the skills feature · done when: the four private walks and parses are gone · size: S · waits: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` · filed 2026-12-19 by w1219aw-hmjobmap · reviewed 2026-12-21 w1224.1 (on the owner list of this sweep) · DECISION 2026-12-20: should a skill in a category folder (skills/<category>/<skill>) be named by its bare name or as category/name in Eternia's skills list, when it shadows a shared skill, and as its link in another tool's flat skills folder? · Recommend: its bare name everywhere (the name a turn loads it by), with the category as its own field on the inventory row; a name used twice across categories is shown once and reported · handoff 2026-12-20 (w1220s-hmleftovers): the three frontmatter parses (inventory._skill_metadata, view_result, freshness.skill_version) read cached_skill_frontmatter; the walks are left: iter_skill_packages answers cat/name, which the inventory row, the shadow match against a profile's own skills and the external-harness link name (a flat folder) each need decided, and the inventory change shows in Eternia's skills list, so it takes a live read
- **`RT-PKG-LENS-SIGN-INS-USE-THE-HOST-SECURE-STORE` — Lens source sign-ins are kept in the phone's secure store like messaging tokens, not as a plain file** · group: hermes-runtime-packages · from: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` (lane w1219aw-hmjobmap's module-level sweep, `docs/agent-runtime-harness/reference/fork-same-jobs.yaml`) · mandate: fork-extraction-runbook.md "The shared rules" (two modules doing one job: widen one) · read in code 2026-12-19: group secret-json-file-seam: lens/credentials.py writes its secret file directly while messaging checks secret_files.bound() · do: Lens reads and writes through store/host_store/secret_files; messaging's own fallback joins it · architecture: through the store door · done when: no fork secret file is written past secret_files · size: S · waits: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` · filed 2026-12-19 by w1219aw-hmjobmap · reviewed 2026-12-21 w1224.1 (sign-ins are still a plain file (lens/credentials.py:223)) · DEFERRED 2026-12-19: found mid-task; waits for a review batch
- **`RT-PKG-WHERE-THE-FORKS-OWN-CONFIG-KEYS-LIVE-IS-RULED-ONCE` — The fork's own settings live in one place in config.yaml** · group: hermes-runtime-packages · from: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` (lane w1219aw-hmjobmap's module-level sweep, `docs/agent-runtime-harness/reference/fork-same-jobs.yaml`) · read in code 2026-12-19: group harness-config-homes: store/harness_settings.py rules every harness key under plugins.entries.eternia-harness.settings, while store/config still reads a top-level agent_runtime block · filed 2026-12-19 by w1219aw-hmjobmap · waits: `RT-PKG-A-PROFILE-HOLDS-ITS-AGENTS-MODEL-SKILLS-AND-PROMPT-AND-THE-PERSONA-ONLY-WHO-IT-IS` · reviewed 2026-12-21 w1224.1 (owner ruled the move; not done) · DEFERRED 2026-12-19: owner ruled move, after lane w1219ba-hmpersona part 2, in the closing wave
- **`RT-PKG-ETERNIA-WORDS-A-DISCUSSION-ROOMS-STATES` — A discussion room's member, phase and progress words come from Eternia, from codes Hermes sends** · group: hermes-runtime-packages · from: `RT-PKG-TWO-MODULES-DOING-ONE-JOB-ARE-FOUND-AND-THE-LOSER-DELETED` (lane w1219aw-hmjobmap's module-level sweep, `docs/agent-runtime-harness/reference/fork-same-jobs.yaml`) · read in code 2026-12-19: group discussion-wording: discussions/room_display.py carries label tables while Eternia already words two states itself · filed 2026-12-19 by w1219aw-hmjobmap · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (owner ruled yes; not done) · reviewed 2026-12-23 w1258.1 (kept, not started: read in code, Eternia still refuses a room answer without Hermes' label, phase_label and detail, so Eternia's half lands first and Hermes deletes the words after; a person sees no difference) · DEFERRED 2026-12-19: owner ruled yes, Hermes and Eternia halves land together in the closing wave
- **`RT-PKG-A-SKILL-SHARED-INTO-A-SECOND-REALM-IS-A-COPY-THE-SYNC-REGISTRY-KEEPS-IN-STEP` — A skill shared into a second realm becomes that realm's own copy with its origin recorded, and a sync registry in the skill settings lets you keep linked copies in step on purpose** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator; owner 2026-12-20, extending the 2026-12-11 skills-are-pointers ruling) · ruled 2026-12-20: sharing a local skill into its first realm moves its folder there (the 2026-12-11 ruling); sharing it into any further realm duplicates it, because a realm owns its folder and its members differ, so a `realm/A/<skill>` pointer cannot serve realm B; each copy records the copy it came from; owner: "make it so moving it into another realm requires duplication but then maybe we can have a sync registry in the skills settings" · do: (1) share-into-realm writes a copy plus an origin record when the skill already lives in a realm; this machine's pointers stay where they were, and pointing an agent at the new copy is an explicit pick; (2) a sync registry in the skills settings lists linked copies (origin and copies, by pointer), opt-in per link; a sync is an explicit action that publishes the chosen copy's content into another linked realm through that realm's normal publish and admission scan, never an automatic follow, so one realm's edit never lands in another unasked; drift between linked copies is shown; (3) moving a local skill into a realm switches every pointer to it on this machine (personas, placements, workspaces) in the same step · architecture: inside the skills and realms features behind their doors; Eternia shows the registry in skill settings (Eternia half filed when Eternia resumes) · mandate: owner-directed design row · size: M · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · filed 2026-12-20 by main · reviewed 2026-12-21 w1224.1 (owner asked for it; not built) · DEFERRED 2026-12-20: design ruled; goes through the row review, then the closing wave or Eternia's restart

## Filed on arrival — 2026-12-19 (coordinator brief for lane w1219au-hmsplit: the biggest fork modules split one job per module)
- **`RT-FU-THIS-MACHINES-ROOT-REGISTRY-IS-READ-SAFELY-AND-NO-ROOT-PATH-ESCAPES-ITS-ROOT` — A root path written as ${roots.<name>}/.. can never point outside its root, and one caller can never change the root registry every other caller reads** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1219au-hmsplit, found splitting `install_roots/machine_roots.py` under `RT-PKG-THE-INSTALL-ROOTS-MACHINE-ROOTS-MODULE-DOES-ONE-JOB`) · security · read in code 2026-12-19 at `255192addd`, not reproduced: (1) `install_roots/root_tokens.py::_join_tail` keeps `..` segments, so an expanded tail can resolve outside the root it names (security: a config or MCP template path escaping its root); (2) `machine_roots.load_machine_roots` hands one cached `MachineRoots` whose `roots`/`workspace_roots` dicts are mutable to every caller, so a caller writing into them changes the shared copy; (3) `machine_roots._roots_cache` is never trimmed and grows one entry per registry file stamp · do: refuse or normalise a tail that leaves its root, hand callers a read-only view, bound the cache to the current stamp; each proved with a killing mutation · architecture: install-roots feature, behind its door, no upstream edit · filed 2026-12-19 by w1219au-hmsplit (unreviewed) · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (`..` still climbs out of the root (root_tokens.py:223)) · DEFERRED 2026-12-19: owner 2026-12-19, fixes wait until everything is split, extracted and clean behind doors
- **`RT-PKG-A-WARM-TURN-WALKS-NO-SKILL-ROOT-BEFORE-ITS-REQUEST-IS-SENT` — A warm agent turn reaches the model without walking a skill folder first, so its send stays inside the turn budget** · group: hermes-runtime-packages · from: lane w1219at-hmreds (`RT-PKG-EVERY-RED-ON-HERMES-MAIN-PASSES-OR-RIDES-THE-WORK-ON-ITS-CODE`) · reproduced 2026-12-19 (`tests/agent_runtime/test_warm_turn_live_sized_downstream.py`, now strict-xfailed citing this row): since 6ca713230b (2026-12-14) `agent_runtime/chat_turn/engine/operator_turn_policy.py::prepare_persona_skill_prompt` calls `agent_runtime/skills/selection.py::bind_persona_skill_selection(agent)`, which resolves every pointer over a fresh `{}`, so warm turns 1 and 2 walk the shared skill root on the turn thread before `request_sent` (red: `warm turn 1: 1 call(s) before request_sent: ['skill_root_walk on prompt-turn-…']`) · do: the turn hands the bind its `TurnRootRegistries` (the process cache, re-walked after `request_sent`); the prewarm keeps walking inline · done when: the test passes with its xfail removed, killing mutation: the bind over a plain map reddens it · architecture: skills and chat-turn features, behind their doors, no upstream edit · filed 2026-12-19 by w1219at-hmreds · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (the skill folders are still walked before each request) · DEFERRED 2026-12-19: a production defect a red found; recorded, fixed after the split (owner 2026-12-19, "record them but save the fixes and reviews till after everything is split extracted and clean behind doors")
- **`RT-PKG-READING-AN-AGENTS-MEMORY-WRITES-NOTHING-TO-ITS-PROFILE` — Reading an agent's memory from Eternia changes nothing on disk in that agent's profile** · group: hermes-runtime-packages · from: lane w1219at-hmreds (`RT-PKG-EVERY-RED-ON-HERMES-MAIN-PASSES-OR-RIDES-THE-WORK-ON-ITS-CODE`) · reproduced 2026-12-19 (`tests/agent_runtime/test_operator_session_inspection.py::test_memory_reads_the_named_profile_store_and_pending_writes_without_mutation`, strict-xfailed citing this row): `agent_runtime/chats/console/operator_session_inspection.py::_memory_document` reads through `tools.memory_tool.load_on_disk_store`, whose writable `load_config()` runs `ensure_hermes_home()` (`hermes_cli/config.py`), laying out the whole profile skeleton (SOUL.md, cron, hooks, sessions, skills) and a `backups/config/config.yaml.good.*` in every profile read · do: the inspection reads config read-only (the fork's read-only load scope) and the memory store without creating it · done when: the test passes with its xfail removed and a read of a profile with no memory leaves its tree byte-identical, each with a killing mutation · architecture: chats console part behind its door; no upstream edit · filed 2026-12-19 by w1219at-hmreds · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (the read still creates files (operator_session_inspection.py:161)) · DEFERRED 2026-12-19: a production defect a red found; recorded, fixed after the split (owner 2026-12-19, "record them but save the fixes and reviews till after everything is split extracted and clean behind doors")
- **`RT-PKG-A-STAMPED-SKILL-VIEW-STILL-DEDUPS-ITS-REPEATS` — Viewing the same skill twice in one turn sends its text once, also when the fork stamps the result** · group: hermes-runtime-packages · from: lane w1219at-hmreds (`RT-PKG-EVERY-RED-ON-HERMES-MAIN-PASSES-OR-RIDES-THE-WORK-ON-ITS-CODE`) · reproduced 2026-12-19 (upstream `tests/agent/test_skill_view_dedup_after_spill.py`, 4 ids strict-xfailed in fork_marks citing this row; green on the pure tag v1.0.7): the fork's `transform_tool_result` hook `agent_runtime/skills/view_result.py::transform_skill_view_result` re-serialises the result (`json.dumps({**stamped, **payload})`), so `tools/skills_tool_dedup.release_replaced_skill_view` (`agent/tool_executor.py`) never sees the served result as the delivered row's prefix and drops the entry; every repeat view misses dedup and upstream's byte-identical guardrail stub replaces it · do: stamp the view before dedup records it, or have the fork record the delivered form through a fork-owned seam (no upstream edit) · done when: the 4 upstream ids pass with their marks deleted, killing mutation: the re-serialising stamp reddens them · architecture: skills feature (view_result), upstream dedup untouched · filed 2026-12-19 by w1219at-hmreds · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · reviewed 2026-12-21 w1224.1 (reproduced; the fork stamp still stops the repeat being dropped, small) · DEFERRED 2026-12-19: a production defect a red found; recorded, fixed after the split (owner 2026-12-19, "record them but save the fixes and reviews till after everything is split extracted and clean behind doors")

## Filed on arrival — 2026-12-19 (lane w1219aq-hmjobs: what the Console drafts' move onto upstream's next-prompt prediction left)
- **`RT-FU-ETERNIA-CAN-ASK-WHETHER-THIS-ENGINE-CAN-RUN-A-LOCAL-MODEL-BEFORE-DOWNLOADING-IT` — Eternia can tell whether this device's agent engine can run a local model before you download it** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` · mandate: Eternia owner rulings R.1b and S §1, 2026-12-20 (queue record only; the build is the runtime owner's) · read in code at d87baca04ee: `runtime.embed.texts` is registered on the phone, but `agent_runtime/providers/local_inference/service.py:236` refuses `engine_missing` wherever `models.py:28` `ENGINE_MODULES` (onnxruntime, numpy) are absent (`absent_engine_modules`, :101), and Eternia learns that only by embedding · do: one typed, non-destructive read on the existing local-inference service, built from `ENGINE_MODULES`, `EMBED_MODELS` and `absent_engine_modules`, under the existing contract versioning; no second inference implementation · done when: it tells apart unsupported model or engine, missing requirements (named), runtime unresolved, temporarily failed, resource-limited and supported, touching no model folder, embed, index or download; `_load` still rechecks at execution · consumer: Eternia `CORE-FU-THE-LOCAL-AI-DOOR-SAYS-WHETHER-THIS-ENGINE-CAN-RUN-A-MODEL` · never waits on `RT-PHONE-SEARCH-BY-MEANING-RUNS-ON-ANDROID-AND-IPHONE` (S §1) · filed 2026-12-20 by w1219az · reviewed 2026-12-21 w1224.1 (owner ruled it; no call answers it yet) · READY 2026-12-20
- **`RT-PHONE-SEARCH-BY-MEANING-RUNS-ON-ANDROID-AND-IPHONE` — Search by meaning works on your Android phone and iPhone as on a computer, inside the phone download limits** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` · mandate: Eternia owner rulings R.1b §8 and S §1–2, 2026-12-20 (queue and planning record only; Android runtime and iOS work stay their owners') · read in code at d87baca04ee: `agent_runtime/install_roots/bundle_profiles/bundled-phone.yaml` admits neither onnxruntime nor numpy, so the local-inference service refuses `engine_missing` on every phone; Eternia `docs/messaging/LOCAL_SEMANTIC_INDEX_2026-10-27.md` promised phones · budgets (S §2, unchanged): Eternia `docs/security/hermes_mobile/RELEASE_GATES.md` Android release AAB delta at most 28 MiB per delivered ABI, iOS archived IPA delta at most 25 MiB, start-up, latency, memory and energy budgets kept; the 29.39 MiB figure there belongs to the earlier phone pin 126a5f8931; `RT-FU-THE-PHONE-ENGINE-DOWNLOAD-STAYS-UNDER-ITS-LIMIT-WITH-THE-LISTENERS-CRYPTOGRAPHY` closed at 6655b110b1, an ancestor of the current pin b7a3a6ffac1, with arm64 later recorded at 26.895 MiB per file (about 27.5 MiB with estimated packaging) — historical engineering evidence; signed release qualification is still owed · plan first: the current shipping baseline, reconciled with Eternia `MC-PHONE-SIZE-BUDGET-NEVER-MEASURED`, before any incremental inference cost is weighed; app download size kept apart from separately downloaded model files · do: how the phone bundles carry the engine the existing local-inference service needs, on Android and on iPhone (the iPhone half through Eternia `MC-PHONE-AN-IPHONE-BUILD-CARRIES-THE-AGENT-ENGINE` and its owner) · not: a budget increase, a weakened gate, a measuring workaround, or picking an inference dependency before the plan; it never blocks `RT-FU-ETERNIA-CAN-ASK-WHETHER-THIS-ENGINE-CAN-RUN-A-LOCAL-MODEL-BEFORE-DOWNLOADING-IT`, desktop work or Eternia's Downloads extraction · done when: the shipped phone bundle runs the same inference contract within the budgets, shown by the model in use and meaningful results on a signed release build · filed 2026-12-20 by w1219az · reviewed 2026-12-21 w1224.1 (owner ruled it; needs a plan) · NEEDS PLAN 2026-12-20

## Filed on arrival — 2026-12-19 (lane w1219ba-hmpersona: what the profile-id rule slice found)
- **`RT-FU-A-REBOUND-AGENTS-DESKS-STILL-OPEN-AFTER-A-PROFILE-CHANGE` — Changing an agent's profile leaves its desks working, because a desk no longer keeps its own copy of the profile** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (lane w1219ba-hmpersona, slice RT-PKG-A-PROFILE-HOLDS-ITS-AGENTS-MODEL-SKILLS-AND-PROMPT-AND-THE-PERSONA-ONLY-WHO-IT-IS) · read in code 2026-12-19: the office actor keeps `backing_profile` (`agent_runtime/office/actor_writes.py:267`, written at seat by `agent_create/seat.py` and `finish.py`, shown by `office/rows.py:25`); `agents/identity/targets.py` `_placement` refuses `target_mismatch` when it differs from the persona's profile, and `rebind_persona_profile` never rewrites it, so after `agent set-profile` every desk of that agent is refused as a target (it was refused before this lane too, against the copied `instance.profile_id`) · do: the office actor drops its `backing_profile` copy and reads the persona's profile, as the instance now does · architecture: office feature behind its door, agents reached through its facade, no upstream edit · size: S · waits: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` · filed 2026-12-19 by w1219ba-hmpersona · reviewed 2026-12-21 w1224.1 (the desk still keeps its own profile copy (agents/identity/targets.py:175)) · DEFERRED 2026-12-19: owner 2026-12-19, fixes wait until everything is split, extracted and clean behind doors

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220a-hmcycles: same-layer feature cycles get a shrink-only check, and the small one breaks)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220b-hmpeerserve: the peer-calls <-> serve sideways cycle breaks)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220d-hmrewrite: five files sorted needs rewrite are rewritten)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220e-hmglobals: the fork's process-wide globals get owners, and the smaller shrink-only debt goes)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220f-hmpublic: after the v1.0.7 merge, the fork's reaches into upstream's private code switch to public calls where upstream now offers one)

## Filed on arrival — 2026-12-20 (lane w1220c-hmauthz: what call authorization's security review found)
- **`RT-PKG-A-REMOTE-REQUESTERS-TURN-RUNS-IN-A-SANDBOX-THAT-CANNOT-READ-THE-STORE` — An agent turn started by another device or peer runs its shell and file tools in a sandbox that cannot read the agent store or the serve's key, so it cannot act as you even by going around the harness command** · group: public-access · from: `TASK-HERMES-PUBLIC-ACCESS` (moved there 2026-12-20 by the owner's ruling that public-facing callers are their own feature; first filed under `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` from owner ruling 2026-12-20 on `RT-PKG-A-HARNESS-COMMAND-AN-AGENT-RUNS-FROM-ITS-SHELL-IS-NOT-THE-MACHINE-OWNER`, option B scoped by lane w1220c-hmauthz) · kind: hermes · read in code, not reproduced: option A's turn token holds only agents that keep the rules; the shell runs as your OS user and can read `serve_auth_token` (mode 0600, same user), the runtime store and the fork's secret files, or import the services in Python · scope: (1) the local terminal backend (`terminal_backends/local.py`) gains a remote-requester path that runs inside a sandbox mounting neither the store root nor `serve_auth_token`; (2) the docker and cloud backends already run apart but their mounts are not audited, and a mount audit must list what each backend binds; (3) `_BOUND_ENV_TYPES` (`terminal_backends/backends.py`): a task bound to `device` (or a bound `ssh` host) never falls back to the configured backend, so a sandbox chosen through `terminal.backend` would not hold it, and the bound backends need their own rule for a remote requester; (4) the in-process tools (file read/write, patch, search, code execution) run inside the serve process itself and need the same root fence, not only the shell; (5) the phone: a phone-started turn is a remote requester and would lose local file reach, which needs its own wording in Eternia · architecture: fork seams first (terminal backend selection, approval/run context), no upstream edit without asking; no RPC name, field or revision change · done when: a remote requester's turn cannot read `serve_auth_token` or the store from its shell or its in-process tools, the operator's own turns are unchanged, each proved with a killing mutation · size: L · filed 2026-12-20 by w1220c-hmauthz (unreviewed) · waits: owner-ruling · scope narrowed 2026-12-20: your paired devices and your account's computers count as you (owner), so the phone is no longer a remote requester here; the sandbox is for public turns (a peer install's agents, a channel bot) · question for the owner: sandbox every public turn (shell and in-process tools, all backends)? · recommend: yes, with the workspace mounted read-write and nothing else · reviewed 2026-12-21 w1224.1 (deferred by the owner) · DEFERRED 2026-12-20: the owner focuses on the signed-in user's experience and security for now
- **`RT-PUB-AN-ALWAYS-ANSWER-COVERS-ONE-PUBLIC-REQUESTER-NOT-EVERY-ONE` — Saying "always" to one peer install's or channel's flagged call lets only that peer or channel skip the question later, not every public requester** · group: public-access · from: `TASK-HERMES-PUBLIC-ACCESS` (owner ruling 2026-12-20, relayed by the coordinator to lane w1220c-hmauthz) · kind: hermes · read in code: `agent_runtime/public_access/turn_flags.py` gives upstream's guard one fixed rule key per kind (`remote-turn-agent-management`, `remote-turn-secret-read`), so a stored session or always grant (`approval/gate.py` `is_approved`, before any prompt) covers every peer and channel at once · do: build the rule key from the rule plus the requester's peer install id or channel device id, so a grant names one requester; whether "always" is offered at all for a public secret read is part of the owner's ruling · architecture: fork-only, in `agent_runtime/public_access/` behind its door; refusing always outright needs an additive upstream field (a directive `once_only` passed as `one_shot`), asked first · done when: an always answer for one peer's flagged call still asks a second peer, proved with a killing mutation · size: S · filed 2026-12-20 by w1220c-hmauthz · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (deferred by the owner) · DEFERRED 2026-12-20: the owner focuses on the signed-in user's experience and security for now
- **`RT-PUB-THE-REST-OF-PUBLIC-FACING-SECURITY` — Everything else a public turn is held to, from what it may call to the sandbox it runs in, is decided and built in one place** · group: public-access · from: `TASK-HERMES-PUBLIC-ACCESS` (owner ruling 2026-12-20, relayed by the coordinator to lane w1220c-hmauthz) · kind: hermes · scope: the channel and peer method tables (`agent_runtime/serve/authorization/method_tables.py`) and whether they move into this feature; what a channel bot's turn may run beyond the flags; the safety model as a first pass on flagged public calls (upstream's guard runs it only with an additive upstream edit); the sandbox for a public turn, which is `RT-PKG-A-REMOTE-REQUESTERS-TURN-RUNS-IN-A-SANDBOX-THAT-CANNOT-READ-THE-STORE` (linked, not superseded: that row keeps its scoping) · architecture: `agent_runtime/public_access/` behind its door; the signed-in user's authorization stays in `agent_runtime/serve/authorization/` · done when: the owner has ruled the scope and each ruled piece works for a peer and a channel turn, each with a killing mutation · size: L · filed 2026-12-20 by w1220c-hmauthz · waits: owner-ruling · reviewed 2026-12-21 w1224.1 (deferred by the owner) · DEFERRED 2026-12-20: the owner focuses on the signed-in user's experience and security for now

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220h-hmrealmkit: the realms side of the L2 knot untangles, realm-kit becomes its own feature below realms)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220j-hmcuts: the import graph inside each feature runs one way)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220i-hmtanglecheck: the tangle cannot grow back, between features or inside one)
- **`RT-PKG-A-NEW-IMPORT-CYCLE-BETWEEN-A-FEATURES-OWN-MODULES-IS-CAUGHT` — A new import cycle between a feature's own modules, at any package depth, is caught before it lands, and today's inner cycles only shrink** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator brief for lane w1220i-hmtanglecheck) · mandate: owner 2026-12-20: "make sure the tangle can't grow back; even within the modules there should be no tangle"; the owner approved changing the W0-G6 check for it · read in code 2026-12-20 at `c6eacc998f` (read-only scan): 32 of 93 feature scopes hold an inner import cycle (37 cycles, 176 modules), and only 7 survive once function-body imports are left out, so late imports must count; W0-G6 counts feature-to-feature edges only · do: a new W0-G6 arm `scripts/god_file_inner_cycles.py` (fixture key `inner_cycles`): every package with an `__init__.py` is a scope, its modules are its direct `.py` children and its direct sub-packages, imports are `run_imports`' (late counted, `TYPE_CHECKING` left out), an import of the scope's own door resolves to the module owning the name (static re-exports and `_LAZY_EXPORTS`), and each import site of an edge inside a strongly connected group is counted per `package|module a|module b`, exact and shrink-only · architecture: tooling only (`scripts/`, the layer fixture, `tests/tooling/`), no production code, no upstream file · done when: the arm is in `god_file_probe.py --check`, seeded at main's exact counts, a new cycle is NEW, a broken edge STALE, a synthetic cycle caught, each with its killing mutation · size: M · filed 2026-12-20 by w1220i-hmtanglecheck · READY 2026-12-20 · **TAKEN 2026-12-20 w1220i-hmtanglecheck on nekwo-ubuntu24 as nekwo in menu-hm**
- **`RT-PKG-THE-FEATURES-HAVE-ONE-WRITTEN-ORDER-AND-NO-NEW-IMPORT-RUNS-AGAINST-IT` — The fork's features have one written order, lowest first, and a new import from a feature into one ranked above it is caught; the map's cuts are exactly those imports** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator brief for lane w1220i-hmtanglecheck) · mandate: owner 2026-12-20, as above · read in code 2026-12-20 at `c6eacc998f`: the feature graph has 299 edges, none upward, and one 19-feature L2 knot; `sideways_cycles` counts edges inside today's cycles, so an edge that runs against the extraction order without closing a cycle yet is unseen, and the map's cuts are recomputed (greedily past 16 features) rather than written · do: a top-level `order:` list in `docs/agent-runtime-harness/reference/fork-features.yaml` (every feature once, never down a layer, checked by the map's source load), seeded from the knot's cheapest order; a new W0-G6 arm `scripts/god_file_feature_order.py` (fixture key `against_order`) counts each import site whose target ranks above its importer, exact and shrink-only; the map's `Deps.cuts` become those edges · architecture: tooling only, no production code, no upstream file · done when: the arm is in `god_file_probe.py --check`, seeded at main's exact counts, the order proved the minimum for the tree as it stands, a new against-order edge NEW, a broken one STALE, `sideways_cycles` kept or retired by a test, `fork_feature_map.py --check` green · size: M · filed 2026-12-20 by w1220i-hmtanglecheck · READY 2026-12-20 · **TAKEN 2026-12-20 w1220i-hmtanglecheck on nekwo-ubuntu24 as nekwo in menu-hm**

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220k-hmdevices: the devices side of the L2 knot untangles)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220l-hmreds: the known Hermes reds outside other lanes' folders, so the coming full run starts clean)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220n-hmglobals2: every fork process global gets an owner and the census is switched on)
- **`RT-PKG-EVERY-FORK-PROCESS-GLOBAL-HAS-AN-OWNER-AND-THE-CENSUS-IS-ENFORCED` — No fork module keeps loose process-wide state, so one caller's leftovers never change what the next caller or test sees, and a new loose global fails the census** · group: serve-owned-state · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator brief for lane w1220n-hmglobals2) · mandate: owner 2026-12-20 (coordinator brief for lane w1220n-hmglobals2): process-wide mutable state is cleared "to avoid unpredictable mutations", and the globals check is switched on at the end · read in code 2026-12-20 at `ff771d6ccf`: `tests/tooling/test_process_globals_declared.py` has `ENFORCE = False`; its census finds 102 globals outside `tests/fixtures/process_globals_allowlist.json` (63 in `agent_runtime/` and `hermes_cli/` fork parts, the rest in `scripts/` and `tests/_downstream/`) and 5 allowlist rows still say "reason owed" · do: per feature group, each mutable global becomes an owner object handed in by its entry, a context-scoped value or an immutable value; a truly process-wide one stays write-once with a plain-words allowlist reason; the globals registered through `register_process_state` are listed for an owner ruling, not converted wholesale · architecture: each global's own feature behind its door, no upstream edit, no RPC name, field or revision change · done when: the census lists nothing outside reasoned allowlist rows and `ENFORCE = True`, with a test proving a new unlisted global fails (killing mutation: flip it back) · size: L · filed 2026-12-20 by w1220n-hmglobals2· RULED 2026-12-20 (owner, relayed by the coordinator): reset hooks and allowlist rows only for pure content-keyed memos, start-up wiring and facts of the process; live serve state, threads, handles, switches, listener lists and injected slots move into an object the serve builds at start-up, hands to the code that needs it and tears down when it stops; order: security first (turn tokens, turn secrets, approvals), then threads and handles (the three incomplete resets fixed on the way), then the rest; listener buses go onto a serve-built bus, the store bus first and the six feature buses after w1220j-hmcuts; each owner object gets a test that two serves in one process do not share it, with its killing mutation · waits: `RT-END-THE-LOCAL-LLAMA-WRAPPER-IS-READ-AGAINST-UPSTREAMS-SUPERVISOR-BEFORE-IT-MOVES`, `RT-SM-A-DISPATCH-RUNS-ITS-TARGET-TURN-ON-THE-NORMAL-SEND-RUNNER`, `RT-END-THE-RPC-METHODS-ONLY-CHECK-CALL-ONE-DOOR-AND-SHAPE-THE-ANSWER`, `RT-END-THE-TURN-PIPELINE-AND-AGENT-RUN-LEAVE-CHAT-TURN`, `RT-END-CHATS-AND-CHARACTERS-MOVE-TO-THEIR-FINAL-FEATURES` · reviewed 2026-12-21 w1224.1 (the check is still off (test_process_globals_declared.py:49)) · folded here 2026-12-21 (row sweep w1224e): local llama binding and model-memory budget, one per serve (`RT-PKG-THE-LOCAL-LLAMA-BINDING-AND-THE-MODEL-ADMISSION-ARE-BUILT-BY-THE-SERVE`) · DEFERRED 2026-12-20: lane w1220n-hmglobals2 handed back; the owner objects wait for the serve scope (owner 2026-12-20, option B), created on first use · rewritten 2026-12-20 (lane w1220zp-hmqueuefix, plan sweep 1.7): the serve scope landed (6226a8dfa6); four serve-state rows folded into the rows that already open their files (the llama read, the dispatch delete, the RPC-methods push-down, the turn pipeline landing's handoff); this row stays last and its do shrinks to: the globals no cut or fold row took, then ENFORCE = True; every cut row carries the standing rule that a module global in a file it edits gets its owner or goes there, its allowlist entry removed in the same commit · handoff 2026-12-23 (hmtarget): takes back the method table from the RPC-methods row: _METHODS, _METHOD_TIERS and _METHODS_WITHOUT_CLIENT_SCOPE in agent_runtime/serve_methods/serve_rpc/registry.py are still module tables filled at import (main d1c095ce4ba); done when each serve builds its own table and a test with its killing mutation shows two serves do not share it; large, and no person sees a difference, so it stays in this row's place at the end · handoff 2026-12-23 (hmtarget): takes the live approval state from the turn-pipeline row: _approval_deadlines, _approval_raised_listeners and _dispatched_turns in agent_runtime/chat_settings/session_controls.py, with their reset hook; the dead approval_notifiers is deleted (0402fd69b7c); done when each serve owns them (owner 2026-12-20) and a test with its killing mutation shows two serves do not share them

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220l-hmreds, second round: four owner rulings of 2026-12-20)
- **`RT-PKG-A-FEATURE-SPLIT-KEEPS-ITS-PARTS-IN-THEIR-PARENTS-ORDER-SLOT` — When a fork feature splits, its parts keep their parent's place in the feature order, so a split never makes a tangle legal by itself** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator brief for lane w1220l-hmreds) · mandate: owner 2026-12-20 accepted the recommendation · do: a standing rule under fork-extraction-runbook.md "No tangle between features or inside one" and in the `order:` comment of fork-features.yaml: (a) a split's parts sit together in the parent's slot, in the internal order with the fewest against-order sites, and the re-keyed rows add up to no more than the parent's against_order plus inner_cycles (no fresh ruling needed); (b) a part leaving the parent's slot is approved by name in the split's plan, which lists the edges it legalises and refuses · architecture: docs only · done when: both texts carry the rule citing the ruling · size: S · filed 2026-12-20 by w1220l-hmreds · READY 2026-12-20 · **TAKEN 2026-12-20 w1220l-hmreds on nekwo-ubuntu24 as nekwo in rev58-hm**
- **`RT-PKG-A-FORK-FUNCTION-STAYS-UNDER-100-LINES-AND-TODAYS-LONGER-ONES-ONLY-SHRINK` — A fork function is at most 100 lines; the ones over it today are listed exactly and may only shrink** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator brief for lane w1220l-hmreds) · mandate: owner 2026-12-20 approved the gate change · do: the legibility arm's max_lines 150 → 100 (depth stays 4); today's functions over 100 seeded into `tests/fixtures/legibility_grandfathered.json` `functions`, exact and shrink-only: a listed function may not grow and drops off under 100 · architecture: tooling only · done when: `god_file_probe.py --check` green at the seed, a new 101-line function fails, a listed one that grows fails · size: S · filed 2026-12-20 by w1220l-hmreds · READY 2026-12-20 · **TAKEN 2026-12-20 w1220l-hmreds on nekwo-ubuntu24 as nekwo in rev58-hm**
- **`RT-PKG-THE-SERVE-CONSTANTS-DOCSTRING-DESCRIBES-TODAYS-TWO-CLI-PATHS` — The serve's constants module describes today's argv lane and per-call CLI path, not the 2026-07 promise that the fallback stays byte-identical** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator brief for lane w1220l-hmreds) · mandate: owner 2026-12-20: keep both the argv lane and the per-call CLI path · do: rewrite the stale docstring in `hermes_cli/harness_parts/serve/constants.py` · architecture: docstring only · done when: the module text names both paths as they work today · size: S · filed 2026-12-20 by w1220l-hmreds · READY 2026-12-20 · **TAKEN 2026-12-20 w1220l-hmreds on nekwo-ubuntu24 as nekwo in rev58-hm**

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220s-hmleftovers: the small clean-up items outside the tangled area)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220t-hmreds3: the phone bundle gate and the tests red on clean main after v1.0.7)

## Filed on arrival — 2026-12-20 (coordinator brief for lane w1220w-hmcutc1: round 1 agents-side cuts)

## Filed on arrival — 2026-12-20 (lane w1220za-hmcutc3: reds on clean main its full run found)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221b-hmrelaylog: the MCP progress relay and the chat live log)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221e-hmsplitstore: the store, realm-kit and workspaces splits)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221f-hmsplitrealms: realms splits in four, skills splits out skill-review)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221g-hmsplitinstall: install-and-update splits in three, install-roots splits out build-identity)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221h-hmsplitltc: long tool calls split out with one wake writer)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221j-hmlandingA: outer landing A)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221l-hmturnrec: chat_turn keeps one turn record, no busy beat, no unreached operator-turn code)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221m-hmsmall: small deletes and security fixes)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221p-hmlandingC: chat core landing C)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1221t-hmhealth: observability's health envelope)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1222a-hmphone: a phone engine from main)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1222c-hmpolicy: the front door's policy door, H2)
- **`RT-FU-A-MID-TURN-APP-TOOLS-TAKEOVER-ANSWERS-UNKNOWN-TOOL` — When another connection takes over the app tools in the middle of a turn, the rest of that turn is told the tool is unknown instead of getting the typed refusal** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222m-hmapptools, H2b) · seen 2026-12-21 in a throwaway probe on a real in-process authority (not committed): a second viewer called `app_functions.declare` after the turn had started, and that turn's next two app-tool calls answered "Unknown tool: eternia_open_page"; read in code: `agent_runtime/chat_tools/app_functions/authority_answerers.py::AuthorityAnswerers.declare` forgets the replaced answerer's catalog, which takes its tools out of the registry while the running turn still offers them · it fails closed: no request reaches either client · done when: an app-tool call after a mid-turn takeover answers a typed refusal, or reaches the new answerer · filed 2026-12-21 by w1222m-hmapptools · waits: `TASK-RUNTIME-FOLLOWUPS` · reviewed 2026-12-21 w1224.1 (seen in a probe; fails closed with other words, small) · DEFERRED 2026-12-21: found at H2b's close, not its cut
- **`RT-FU-A-NEW-PERSONAL-BOARD-READS-AS-EMPTY-NOT-UNREADABLE` — Right after you set up your personal to-do, Home shows an empty list instead of a read error** · group: runtime-followups · from: launcher `CORE-FU-HOME-READS-AN-EMPTY-PERSONAL-BOARD-AFTER-SETUP` · seen live 2026-12-17 (Stage C 973afb9901): Home offered setup, then showed a read error until the first task was written · seen in a test: a script at origin/main `bfde4a16a2b` in a throwaway home, `create_brain` for the personal board then `list` with `observe: true`, answered `stale: true`, `complete: false`, `readable: false`, no rows; `tests/agent_runtime/test_work_observation_read.py::test_an_unread_board_is_listed_unreadable_and_stale_not_silently_empty` pins the same order · read in code: `agent_runtime/work/boards/store.py::_create_default` never cuts the worktree of the board it makes, and `sync.py::observed` (the read Home uses) reads only an existing one, so the error stays until an ordinary read syncs it · do: one line in `_create_default`, `writer_for(made).sync()` after the create; with it the same script answered `stale: false`, `complete: true`, `readable: true`, no rows; `observed` stays write-free and the launcher needs no change · done when: `create_brain` then an observed list reads complete and empty, and that test makes its unread board without `create_brain` · size: S · filed 2026-12-21 by w1223e-elvisible (unreviewed) · reviewed 2026-12-21 w1224.1 (reproduced; a new board is still read as unread) · reviewed 2026-12-23 w1258.1 (kept: read in code, still so) · READY 2026-12-23 · **TAKEN 2026-12-23 w1258-hmrealm on nekwo-ubuntu24 as nekwo in w1258-hmrealm**
- **`RT-FU-THE-UNRESOLVABLE-TURN-TEST-IS-RED-ON-CLEAN-MAIN` — Asking to resolve a turn that is still running is checked by a test that passes** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222v-hmrequester) · seen 2026-12-21 on a clean checkout of origin/main 95c1ed30a1c: `tests/agent_runtime/test_chat_verbs_rpc.py::test_a_turn_in_a_non_resolvable_state_refuses_without_turn_id` fails with KeyError 'error': `runtime.chat.turn.resolve` answers a result where the test expects a refusal; the cause was not looked for · do: find whether the call or the test is wrong, and repair that one · done when: the file is green or the test is gone with the verb · size: S · filed 2026-12-21 by w1222v-hmrequester (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-21: a red on clean main outside the lane's cut
- **`RT-FU-A-REFUSED-CHANGE-AND-A-MISSING-WORKSPACE-ANSWER-THE-SAME-WORD` — A paired device cannot tell a shared workspace it may not change from one that does not exist** · group: runtime-followups · from: `RT-PKG-A-WORKSPACE-OR-REALM-CHANGE-FROM-A-PAIRED-DEVICE-ANSWERS-ONLY-WHAT-ITS-ACCOUNT-MAY-CHANGE` · read in code: `rpc_methods/account_fence.py::changes` refuses `not_found` where a verb's own missing id answers `workspace_not_found` or another word; the ids are random, so it takes one already known · done when: both answer alike for every verb in `test_paired_account_writes` · filed 2026-12-21 by w1223f-hmpaired (unreviewed) · READY 2026-12-21

## Filed on arrival — 2026-12-22 (coordinator brief for lane w1222k-hmturnfacts: the front door's turn facts, H3)

## Filed on arrival — 2026-12-21 (coordinator brief for lane w1222z-hmchatid: chat identity, K1)
- **`RT-FU-A-CHAT-THAT-BEGAN-WITH-A-PICTURE-LETS-YOU-EDIT-A-WAITING-MESSAGE-IN-PLACE` — In a chat whose first message was a picture, a waiting message can be edited where it stands, like in any other chat** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222x-hmmessage) · seen live 2026-12-21 on 660b4293578: such a chat, and one read after its owner restarted, is offered no `replace` for a waiting message; its row says source `local` and upstream's `gateway/session_queued_controls.py::_interactive` keeps the first source it reads · today the app takes the message out and sends it again, so it goes last and a held queue runs on · do: find where the source is written; if only upstream's code can fix it, report that and close the row, no upstream file is edited · done when: `controls` offers `replace` in both chats, or the row is closed with the reason · size: S · filed 2026-12-21 by w1222x-hmmessage (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-21: found beside the lane's cut
- **`RT-FU-A-MESSAGING-APP-CHAT-WITH-AN-AGENT-THAT-NAMES-NO-MODEL-RUNS-THE-INSTALLS` — A message from Telegram or another app to an agent like Base is answered with the install's model instead of refused** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222r-hmphoneauth) · seen 2026-12-21 in a real gateway with a stand-in Telegram adapter and a fake model: the shipped pin 57c19eaf556f and main 58c67d81414 both refuse Base before any model call; an agent with a model of its own is answered · not run on a real messaging account · read in code: a messaging chat's session has no stored policy (`policy_for_source` answers None), so the `gateway/session_policy.py::effective` seam never sees it · do: fill its config through `agents.agent_profile_config` in `authority_policy._policy` for that case · done when: the same stand-in is answered on the install's model and the install's key is in no agent's file · size: S · filed 2026-12-21 by w1222r-hmphoneauth (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-21: never worked in a shipped build, so not a regression
- **`RT-FU-A-PAIRED-ACCOUNT-READS-A-SHARED-WORKSPACE-ONLY-WHEN-IT-IS-A-MEMBER-ON-EVERY-READ` — A phone paired under another account sees a team workspace's tasks, batches and agents only when that account is in the team** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222r-hmphoneauth) · read in code 2026-12-21, not run: no membership is asked by `runtime.work.list`, `.inspect` and `.capabilities` (`work/boards/service.py` `scopes`; `kind: agent` widens to every board), `runtime.batch.status`, `.land` and `.approve` (`work/boards/batch/requests.py:65`), `runtime.agent.directory`, `runtime.workspace.slots.show`, `.artifacts.list`, `.recipe.show` and `.recipe.script`, `runtime.persona.instance.slots.show`, `runtime.level.get`; `realm.sync.status`, `.history` and `.agents.show` were not traced to the end · do: the `AccessCheck` the paired-account reads already ask, for workspaces of a server realm only: a local workspace is open to a paired device by the owner's ruling of 2026-12-21 · for the owner, asked after the switch, not decided here: every schedule with its prompt (`runtime.schedule.list`, and pause, resume and disarm by key), a scheduled prompt that lands in the agent's current chat whoever owns it (the phone that armed it is told only when it ran and how it ended, never the reply: read in code, the record holds no text of the answer; the chat's owner sees the prompt and the reply), and the Personal board, each seen or changed by a device of another account; their records name no account · done when: `test_read_accounts`' stranger is told of the team workspace by none of them · size: M · filed 2026-12-21 by w1222r-hmphoneauth (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-21: after the switch
- **`RT-FU-A-SHARED-WORKSPACES-SKILL-RUNS-NO-COMMAND-WHEN-AN-AGENT-READS-IT` — with `skills.inline_shell` on, a skill another member wrote runs its commands here** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1223f-hmpaired, read in the code, not run) · `agent/skill_preprocessing.py` runs each `!`cmd`` of a SKILL.md when the setting is on (off by default) and leaves out only community hub skills; a skill that came with a shared workspace has no hub entry, so it runs · do: count a skill a shared workspace brought as a community one, through the fork's door · done when: with the setting on, reading another member's skill runs nothing and a person's own still does · size: S · filed 2026-12-22 by w1223f-hmpaired (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: the setting is off by default
- **`RT-FU-A-HELPER-KEEPS-NO-COURSE-GRANT-OF-THE-TURN-THAT-STARTED-IT` — a helper holds the course grant of the message that started it, and a paired device may steer it** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1223f-hmpaired, run on the session owner) · a helper started in a turn with a course grant ran `course_checkout` with it, and `subagent.steer` asks only whose chat the helper is of; a helper's record names no turn, so the device gate cannot tell who started it · do: give helpers no course grant, or record the starting turn and refuse a device's steer into another sender's · done when: a device's words never act with a grant it did not bring · size: S · filed 2026-12-22 by w1223f-hmpaired (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: coordinator picks
- **`RT-FU-A-DEVICE-ANSWERS-NO-QUESTION-OF-A-TURN-THAT-HOLDS-A-COURSE-GRANT` — a paired device's free-text answer to a question reaches a turn that holds the computer's course grant** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1223f-hmpaired, run on the session owner) · `clarify.respond` from a phone was resolved in the computer's turn, which then used its grant; answering from the phone is also a wanted feature · do: decide whether such a question is the computer's alone, or takes only an offered choice from a device · done when: the decision is a rule in the device gate with a test · size: S · filed 2026-12-22 by w1223f-hmpaired (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: coordinator picks
- **`RT-FU-A-DEVICES-STEER-ON-THE-OLD-ENGINE-JOINS-NO-TURN-OF-ANOTHER-SENDER` — the old engine's steer does not compare senders either** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1223f-hmpaired, read in the code, not run) · `mission_chat_steer.py` hands any accepted steer to the running turn, which may hold a course grant; the default engine until the switch · do: refuse a device's steer into a turn it did not start, as `gateway_gate` does, or let the engine go first · done when: a test steers from a device into the computer's turn and is refused · size: S · filed 2026-12-22 by w1223f-hmpaired (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: the old engine is being replaced
- **`RT-FU-A-MOVED-CHAT-KEEPS-ITS-PERSISTENT-EFFORT` — a chat set to the effort "persistent" takes its agent's effort once it runs on the session owner** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222r-hmphoneauth, read in the code, not run) · `settled_effort` in `legacy_adoption.py` leaves `persistent` out on purpose: it is one model's alone, and upstream opens no chat that asks for it on another; the person is not told · do: carry it over when the chat's agent runs the model that has it, or say it was dropped · done when: such a chat keeps the effort or says why not · size: S · filed 2026-12-22 by w1222r-hmphoneauth (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner
- **`RT-FU-CHATS-OF-AN-UNREADABLE-AGENT-WAIT-IN-ONE-PROFILE-ONLY` — chats of an agent whose record does not read are reported as still to move for every profile** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222r-hmphoneauth, read in the code, not run) · `_legacy_chats` in `legacy_adoption.py` cannot tell such an agent's profile, so each profile's move counts its chats in `left` and `waiting` (`agent_unreadable`), and no profile's count reaches zero · do: report them once for the computer, not per profile · done when: a profile with nothing of its own to move answers `left: 0` beside such an agent · size: S · filed 2026-12-22 by w1222r-hmphoneauth (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner
- **`RT-FU-A-SHARED-REALM-AGENTS-FIRST-CHAT-IS-IN-THE-LIST-OF-THE-ACCOUNT-THAT-USES-IT` — the first chat of an agent that came with a shared realm shows in the chat list of the person who uses it** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222r-hmphoneauth, run on 5caffb478c6 with the session owner and on the pin 57c19eaf556 with the old engine) · `_replica_row` (`persona_instance_sync/replicate.py`) makes that chat with no account, and using an untagged chat never tags it (`require_session_owner`, owner 2026-12-12), so `runtime.operator.conversation.list` shows it to an account only with `all_accounts`, before and after a restart; both engines alike, so not a switch gate · do: decide whether the first account that writes in such a still empty chat owns it, which bends the 2026-12-12 rule for these chats alone; never list unowned chats to every account · done when: the chat is in that account's own list and in no other account's, with a two-account test · size: S · filed 2026-12-22 by w1222r-hmphoneauth (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner
- **`RT-FU-THE-LEFT-OUT-COUNT-OF-A-CHAT-LIST-COUNTS-CHATS-IT-READ` — the number of chats a bounded chat list left out also counts chats it did read** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1226-hmtests, run: 90 instead of 49 for 60 chats and a limit of 10) · `_recent_pool` in `chats/sessions/persona_chat_history/summary.py` counts as read only rows without `mission_chat_root_id`, but the session owner stamps each new chat with its own id there; nothing shows the number today, as no caller passes an accountant · do: count a row that names itself as a root, or drop the count if nothing asks for it · done when: 60 chats stamped by the owner and a limit of 10 count 50 or fewer left out, or the count is gone · size: S · filed 2026-12-22 by w1226-hmtests (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner
- **`RT-FU-CREATING-AN-AGENT-WITH-A-NAME-LEAVES-A-SECOND-EMPTY-CHAT` — `persona instance create --display-name` leaves an empty chat beside the one it opens** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1226-hmtests, run with the old engine) · placing the agent makes its first chat, and the command then opens a second one named after the agent (`hermes_cli/harness_parts/persona/lifecycle_commands.py`), so the first stays empty in the list · do: name and use the chat the placement made · done when: the command leaves one chat for an agent it placed · size: S · filed 2026-12-22 by w1226-hmtests (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner
- **`RT-FU-AN-AGENT-WRITTEN-ONLY-IN-THE-CONFIG-IS-ONLY-HALF-READ` — an agent written only in config.yaml is offered but cannot be asked on the session owner** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1226-hmtests, run on the session owner: a send to it answers `could not send the request (NotFound)`) · the roster (`ensure_persisted_personas`) merges `agent_runtime.personas` of the config into the stored agents, but `_target_home` (`agent_requests/on_owner.py`), `persona_turn.py`, `lens_session_turn.py`, `session_controls.py` and `persona_runtime.py` ask `AgentStore` alone; no shipped profile defines an agent that way and the owner's install has none · do: read one roster in both places, or stop offering such an agent · done when: an agent of the config alone is either answered or not offered · size: S · filed 2026-12-22 by w1226-hmtests (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner
- **`RT-FU-THE-FIRST-MESSAGE-IN-AN-OLD-CHAT-WITHOUT-A-COPY-STARTS-IN-THE-HOME-FOLDER` — the first message in an old chat that names only an agent, not a copy of it, runs in the home folder** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222v-hmrequester, run on the session owner: the first message starts in the home folder, the second in the copy's folder) · the turn is composed (`_policy_from_persona`, `chat_turn/engine/persona_runtime.py`) before `make_current` (`chats/sessions/current_chat.py`) puts the chat on a copy; one turn, only in old chats without a copy · do: put the chat on its copy before the turn is composed · done when: the first message in such a chat runs in the copy's folder · size: S · filed 2026-12-22 by w1222v-hmrequester (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner ·
- **`RT-FU-A-LEAD-IS-TOLD-THE-WRONG-MODEL-FOR-ITS-HELPERS-NEXT-CHAT` — a lead that asks which model its helper's next chat will use can be told the wrong one** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222v-hmrequester, read in the code, not run) · `_next_models` (`agents/identity/harness_query/core.py`) names the copy's model, but a new chat between agents on the session owner (`send_request` in `agent_requests/on_owner.py`, through `create_chat`) follows the profile · do: answer from the choice the new chat really makes · done when: the model told and the model of the next new chat are the same for a copy whose model differs from its profile's · size: S · filed 2026-12-22 by w1222v-hmrequester (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner ·
- **`RT-FU-AN-AUTOMATIC-TURN-ENDS-ON-A-LONG-FREE-TIER-WAIT` — a turn nobody watches ends when a free model asks for a long wait, instead of waiting** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1222v-hmrequester, read in the code, not run) · `is_attended` (`agent/session_source.py`) reads the source of the chat, and nothing on the session owner binds `attended_override` for an automatic turn in a person's chat, so it counts as watched · do: bind it for turns no person sent · done when: an automatic turn in a person's chat waits out a long free-tier limit and a person's own turn still ends at once · size: S · filed 2026-12-22 by w1222v-hmrequester (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner ·
- **`RT-PKG-A-PHONE-RUNS-ITS-CHATS-SESSION-OWNER-INSIDE-THE-APP` — A phone's chats can run on upstream's session authority inside the app, started when the first chat line arrives, under the same persona policy as a desktop, and a test goes red when upstream renames a part the phone stands in for** · group: hermes-runtime-packages · from: `TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES` (coordinator brief for lane w1222r-hmphoneauth; `FRONT_DOOR_DESIGN.md` section 2 and lane P1 of section 12, `FRONT_DOOR_RULINGS.md` Q0-Q2 and Q8) · seen: the phone has no session authority, and its bundle ships no `eternia-harness` plugin, so the policy door (`agent_runtime/chat_turn/engine/authority_policy.py`) would refuse every authority turn there · cut list: the embedded serve routes a `{"gw": <frame>}` line to an in-process sessions-only owner it starts on the first one (`embedded_authority.py`); stand-ins for the listener, the cron verbs, the setup verbs and the contract catalog's canonical half, with one gate test over the upstream names they replace; the plugin ships in the phone bundle and the phone-only registration of the file tools goes; `unknown` rows of automation submissions settle `interrupted` at start, never resent · architecture: fork files only, no upstream edit, no RPC change; built but unused by Eternia until the cut-over · done when: the cut list is landed, and on the emulator the verbs, a kill and a background pass as in the trial at most 30 MB more memory than the old engine after the same turn, and nothing extra before the first chat line (coordinator 2026-12-21) · size: M · filed 2026-12-21 by w1222r-hmphoneauth · READY 2026-12-21 · **TAKEN 2026-12-21 w1222u-hmrelay on nekwo-ubuntu24 as nekwo in w1218yh-hmconn**
- **`RT-FU-THE-RUNTIME-MANUALS-NAME-ONLY-CODE-THAT-EXISTS` — The runtime manuals describe the code that is there: no file, verb or answer that was deleted or moved away** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (the deletion of the old chat turn, lane w1222z-hmchatid, 2026-12-22) · seen: manuals 01 to 09 in `docs/agent-runtime-harness/` name about 90 Python files that no longer exist, among them `persona_instance_identity.py`, `serve_rpc.py`, `patch_coverage.py`, `core_cache.py` and `turn_runner.py`; 03 still describes the retry decisions on saved chat pages (`retry_offer`), and 08 lists debts of deleted files · do: for each dead name, name today's owner or delete the passage; no new manual and no history of what was there · done when: every `.py` name in manuals 01 to 09 is a tracked file or is said to belong to another repo, and every verb and answer field they describe is in the served manifest · size: M · filed 2026-12-22 by w1222z-hmchatid (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-22: after the switch to the session owner
- **`RT-FU-A-HOMES-FIRST-START-LEAVES-NO-INSTALLER-BEHIND` — Deleting or moving an account's agent data right after its first start goes through, and nothing writes into the folder afterwards** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1225-hmsearch, seen 2026-12-23 with a real gateway in a scratch home) · seen: the first start of a gateway in a new home leaves a detached installer (`hermes_cli/default_plugins.py`) that writes under the home for about half a minute after the gateway has ended; the namespace verbs end the session owner and know nothing of it, so removing the folder failed with "Directory not empty" · a broken-off delete keeps `namespace.json` and can be repeated · do: the namespace verbs wait for that installer or refuse `namespace_busy` while it runs, asking the lock it already holds · done when: a delete, reset or move beside a running installer either touches nothing or completes · size: S · filed 2026-12-23 by w1225-hmsearch (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-23: after the switch to the session owner ·
- **`RT-FU-A-FINISHED-MOVE-SAYS-SO-WHEN-THE-OLD-FOLDER-STAYS` — Moving agent data from the command line says it worked when it worked, also when the old folder could not be removed** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1225-hmsearch, read in the code, not run) · seen: `move` in `agent_runtime/namespace_admin/namespace_admin.py` copies and checks every file, then empties the old folder; when that breaks off (a held file on Windows) the command ends with an error although the new folder is complete, and the old one is half empty · Eternia is not touched: it moves with `--keep` · do: once the copy is checked, a failed removal is an answer with the old folder named as `kept`, not an error · done when: a move whose old folder cannot be removed answers ok, with the new root and what stayed · size: S · filed 2026-12-23 by w1225-hmsearch (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-23: after the switch to the session owner ·
- **`RT-FU-THE-LAST-THINGS-THAT-STILL-NAME-A-MOVED-ACCOUNTS-OLD-FOLDER` — After you move your agent data, undoing file changes and the pictures an agent looks back at work as before too** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1225-hmsearch, read in the code, not run) · seen: since the folder move got `former_roots` and `path_here` (`agent_runtime/install_roots/former_roots.py`), what is left is read by upstream code, by a hash of the path, or by a link; a person loses: the list of what an agent changed and the rollback to before it, for folders inside the account (`checkpoints/store/projects`, `operator_turns/*.json`); the rollback of a skill edit (`tools/skill_ledger.py`); the agent no longer sees pictures of earlier messages, though the chat still shows them (`agent/image_replay.py`); a message with a picture that waited when its chat owner died is refused (`gateway/session_ingress_media.py`); a chat somebody opened in a folder inside the account folder says that folder is gone; a local model's own chat template file; links to shared skills in `~/.claude/skills` and `~/.codex/skills` until they are made again; what somebody wrote by hand into a profile's `config.yaml` or `.env` with a place inside the account folder (read by upstream, nothing in Hermes or Eternia writes one there by itself): `terminal.cwd` in the folder refuses every chat of that profile that was made with it once the old folder is gone, a tool server's `command`, `args` or `cwd` there leaves the agent without that server's tools, `skills.external_dirs` there leaves out those skills without a word, and an agent's `repo_scope` there falls back to the chat's own folder; while the old folder is kept all four go on using it · kanban is not in Eternia's bundles · an account moved by a Hermes before this one has no list of former folders · do: only what a person misses, each by `path_here` where the fork reads it or by one step of the move (`upstream_doors/moved_home.py`), no upstream line · done when: each of these works after a move or is ruled away · size: M · filed 2026-12-23 by w1225-hmsearch (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-23: after the switch to the session owner
- **`RT-FU-A-NEW-CHAT-STARTS-IN-YOUR-HOME-FOLDER-WHILE-ANOTHER-AGENT-WORKS` — A new chat for which nobody chose a folder starts in your home folder, also when another agent is just answering** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1225-hmsearch; read in the code, the folder itself measured) · seen: Linux and macOS only, and only while an agent runs whose profile's `home/` holds a file: `agent_runtime/turn_run/profile_runner/workdir.py::_posix_process_home` points the process's `HOME` there, `terminal_backends/terminal_scope.py::_resolve_scope_cwd_placeholder` takes `Path.home()` for a profile without `terminal.cwd`, and `gateway/session_policy.py::build_policy` keeps that as the new chat's folder for good · a person sees: `@file`, `!` commands and path completion of that chat look in the other agent's `home/`, a chat without an agent works there, and once that agent is deleted the chat says its folder is gone; an agent's own work is not touched, it has its chat's own folder · not mended from our side: naming the folder in `session.create` is no way, because a named folder also beats the default profile's own `terminal.cwd` and may choose the coding tools; it takes one line in `_resolve_scope_cwd_placeholder` (`get_real_home()` in place of `Path.home()`), or goes away with `RT-FU-DECISION-WHICH-SIGN-INS-AN-AGENT-WITH-ITS-OWN-HOME-USES` · done when: a chat made while such an agent runs starts in the person's home folder · size: XS · urgency: low · filed 2026-12-23 by w1225-hmsearch (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-23: after the switch to the session owner
- **`RT-FU-DECISION-WHICH-SIGN-INS-AN-AGENT-WITH-ITS-OWN-HOME-USES` — DECISION for the owner: may an agent that has its own home folder use your sign-ins of other tools, so that no agent waits for another any more** · group: runtime-followups · from: `TASK-RUNTIME-FOLLOWUPS` (lane w1225-hmsearch, read in the code) · today, on Linux and macOS: while an agent runs whose profile's `home/` holds a file, the whole process has that folder as `HOME` (`agent_runtime/turn_run/profile_runner/workdir.py::_ProcessHomeGate`), and every agent with another home waits until its turn is over; Windows never did this · proposed: stop changing the process's `HOME` and delete the gate, about 130 lines of ours and no upstream line; programs an agent starts keep the home they get today · what is lost: an agent that has its own `~/.codex`, `~/.qwen` or `~/.claude` sign-in in its `home/` would use the person's instead without a word, as on Windows today · choices: keep it as it is; delete the gate and have those three sign-ins read from the profile's `home/` first; delete it and say so in the agent's settings · done when: the owner has chosen and the choice is built · size: S · urgency: low · filed 2026-12-23 by w1225-hmsearch (unreviewed) · waits: `TASK-RUNTIME-FOLLOWUPS` · DEFERRED 2026-12-23: after the switch to the session owner
