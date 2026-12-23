# The target modules of Hermes, after the old chat engine is gone

Lane hmtarget, 2026-12-22. Replaces `end-state-target-map-2026-12-20.md` and `big-features-one-job-read-2026-12-20.md`; the part names in
`fork-features.yaml` follow this file as each landing moves its files. Measured on `104f7724e47` without the whole files that the
delete of the old chat engine ("H6") removes. **Recounted on `4023c1c7beb` with H6 slices 1 and 2 on main** (counts, cuts, steps and file
lists; the table's line and reader numbers are still the first measurement).

**Is the target broken up enough? The old one was not.** agents, agent-lifecycle, chat-turn, chats, chat-tools, providers, devices, serve and
install-roots each held two or more jobs. The new target has 85 features with code. In the simulation no import runs against
the order and no feature loop is left (main today: 147 and 398, down from 196 and 707). It assumes the cuts inside files listed below. The import
loops inside one feature stand at 183 sites, all of them in agents; the moves leave about 20, which need cuts of their own ("The loops inside agents").

How a feature was tested: one job without an "and"; its own readers; parts that share no imports and have different readers are two jobs. Two
parts always read by the same callers are one. Import facts are measured; jobs come from docstrings and imports, not a line-by-line read.

## The list, lowest first
A feature may import every feature above it in this table and none below. Its door is `<home>/__init__.py`. Bold: new. Lines in thousands of
raw .py. "Read by" counts import sites of other features (four largest, then the rest). Pieces are listed under "The order of landings".

| # | Feature | Its one job | Lines | Read by | When |
|---|---|---|---:|---|---|
| 1 | upstream-doors | Reaches the private names inside upstream Hermes | 2.5 | providers 42, chats 22, chat-history 20, harness-cli 19 +37 | as it is |
| 2 | vocabulary | Holds the words every feature shares | 7.9 | rpc-methods 137, agents 106, harness-cli 87, turn-run 72 +76 | as it is |
| 3 | install-roots | Knows where this install keeps its files | 5.8 | harness-cli 58, namespace-admin 49, serve-process 37, agents 28 +67 | as it is |
| 4 | **namespace-admin** | Makes or removes a namespace | 1.2 | serve-process 4, harness-cli 4, project-files 2, command-start 2 +1 | landed |
| 5 | build-identity | Says which build is running | 1.4 | harness-cli 5, serve-process 4, serve 3, chat-tools 1 +4 | as it is |
| 6 | runtime-config | Reads the harness's settings | 2.0 | harness-cli 12, agents 11, chat-tools 8, agent-requests 8 +27 | as it is |
| 7 | store | Keeps the runtime's record files | 4.0 | realm-sync 44, agent-lifecycle 25, workspace-admin 23, agents 20 +43 | as it is |
| 8 | secret-files | Keeps a secret file private on this machine | 1.2 | devices 10, peer-calls 6, command-start 5, serve-process 3 +5 | as it is |
| 9 | observability | Measures where a turn's time goes | 3.0 | harness-cli 15, work 8, turn-run 6, messaging 5 +7 | as it is |
| 10 | chat-media | Names the files a chat carries | 1.2 | device-media 33, rpc-methods 25, chat-history 6, shared-chats 6 +13 | pieces 8, 17 |
| 11 | realm-kit | Holds the realm words | 2.8 | realm-families 108, realm-sync 100, realms 27, realm-rekey 20 +17 | as it is |
| 12 | realm-git | Runs git for a realm | 2.8 | realm-sync 63, realms 26, work 9, realm-revert 8 +7 | as it is |
| 13 | realm-membership | Holds the membership credential of a realm | 0.7 | realm-sync 9, rpc-methods 6, realms 5, realm-publishing 3 +7 | as it is |
| 14 | office | Keeps where agents sit | 4.1 | rpc-methods 16, realm-sync 13, agent-lifecycle 11, realm-families 6 +8 | as it is |
| 15 | project-files | Reads or writes a project folder under the file rule | 1.5 | phone 21, agent-views 14, rpc-methods 5 | as it is |
| 16 | workspace-access | Decides who may read or change a workspace | 0.5 | rpc-methods 19, discussions 10, flow-charts 7, agent-views 5 +2 | as it is |
| 17 | workspaces | Keeps a workspace's repositories ready | 4.3 | realm-families 31, work 31, workspace-admin 20, shared-chats 18 +10 | as it is |
| 18 | flow-charts | Keeps the agent flow charts | 0.8 | realm-revert 6, rpc-methods 5, realm-families 4, harness-cli 4 +2 | as it is |
| 19 | mcp | Decides which MCP servers an agent's run may use | 3.4 | chat-tools 26, turn-run 6, agent-readiness 4, chat-history 3 +2 | as it is |
| 20 | skills | Finds the skills an agent has | 4.1 | prompt-observability 25, turn-run 9, rpc-methods 9, agent-readiness 8 +15 | as it is |
| 21 | skill-review | Keeps who may edit a skill | 0.3 | rpc-methods 1 | as it is |
| 22 | chat-turn | Keeps the facts of one chat turn | 5.5 | turn-run 68, chat-history 32, running-work 26, agent-requests 20 +15 | piece 15 |
| 23 | local-llm | Runs a chat model on this device | 2.1 | turn-run 15, chat-verbs 12, speech 4, local-inference 3 +8 | as it is |
| 24 | local-inference | Runs small ONNX models on this device | 0.5 | rpc-methods 1 | as it is |
| 25 | **provider-connections** | Keeps the connection to a model provider | 2.9 | phone 5, turn-run 2, providers 2 | landed |
| 26 | providers | Decides which sign-in and model a turn runs on | 8.2 | rpc-methods 19, harness-cli 13, turn-run 9, agents 5 +10 | as it is |
| 27 | chats | Keeps saved chats: which store, whose, masked on the way in | 4.3 | chat-history 69, chat-binding 46, rpc-methods 31, chat-verbs 20 +29 | piece 16 |
| 28 | **subagents** | Shows, steers or stops the child runs an agent starts | 1.4 | chat-verbs 19, rpc-methods 3, console 1, serve-methods 1 | landed |
| 29 | **characters** | Draws a character sheet | 9.5 | rpc-methods 9, harness-cli 1 | landed |
| 30 | agents | Knows who each agent is | 8.0 | agent-lifecycle 153, agent-views 61, agent-edits 61, harness-cli 50 +31 | pieces 1, 2, 8, 12, 13 |
| 31 | **agent-readiness** | Says whether an agent can run here | 0.9 | agent-views 3, chat-tools 1, harness-cli 1 | piece 17 |
| 32 | **tool-guards** | Stops a terminal or file call that must not run | 3.0 | chat-tools 8, turn-run 2, turn-context 1 | piece 17 |
| 33 | **app-functions** | Offers Eternia's app functions to agents as tools | 0.9 | serve-process 12, chat-tools 8, discussions 6, rpc-methods 6 +2 | landed |
| 34 | chat-tools | Decides which tools a chat has | 8.4 | agent-views 17, turn-run 14, turn-context 11, harness-cli 9 +8 | toolset files |
| 35 | long-tool-calls | Carries a tool call that outlives its turn | 1.0 | turn-requests 5, running-work 1, serve-process 1 | as it is |
| 36 | **turn-requests** | Asks the session owner for a turn | 1.5 | agent-requests 33, work 14, messaging 7, rpc-methods 7 +15 | piece 14 |
| 37 | **chat-binding** | Puts a chat on an agent | 1.4 | chat-history 3, old-chats 3, serve 3, agent-lifecycle 2 +10 | piece 16 |
| 38 | **chat-settings** | Keeps what a person set on one chat | 1.4 | chat-verbs 17, work 8, turn-run 6, rpc-methods 5 +11 | piece 16 |
| 39 | **chat-history** | Reads saved chats back | 3.7 | chat-undo 24, chat-verbs 16, chat-views 12, agent-requests 11 +14 | piece 15 |
| 40 | **old-chats** | Moves a chat from before the switch onto the session owner | 1.0 | serve-process 2, work 2, chat-undo 1, discussions 1 +1 | piece 3 |
| 41 | **workspace-checkpoints** | Takes a workspace's file checkpoint | 0.7 | chat-undo 5, turn-run 2 | piece 3 |
| 42 | **agent-actions** | Says what a caller may do with an agent | 0.7 | agent-edits 8, agent-views 5, agent-lifecycle 3, rpc-methods 3 +1 | piece 13 |
| 43 | **agent-views** | Builds an agent's rows as Eternia reads them | 1.9 | rpc-methods 13, harness-cli 6, device-media 2, agent-edits 1 +5 | pieces 8, 12 |
| 44 | **agent-lifecycle** | Changes which agents exist | 5.8 | agent-edits 9, harness-cli 9, rpc-methods 5, agent-requests 3 +3 | piece 13 |
| 45 | **agent-edits** | Applies a reviewed change to an agent | 1.7 | rpc-methods 4, harness-cli 4 | piece 1 |
| 46 | **chat-start** | Seats the agents a chat needs, idle ones first | 0.4 | rpc-methods 3, agent-requests 2, harness-cli 2, serve-process 1 | landed |
| 47 | devices | Pairs your devices with this one | 9.0 | peer-calls 65, harness-cli 39, rpc-methods 29, agent-requests 23 +6 | as it is |
| 48 | **device-media** | Fetches chat media from a paired device | 1.0 | rpc-methods 7 | landed |
| 49 | console | Drafts a short text with your own model | 1.0 | rpc-methods 4, serve-process 1 | as it is |
| 50 | speech | Turns speech into text and back | 2.5 | rpc-methods 2, serve-process 1 | piece 17 |
| 51 | **turn-context** | Builds what the model is told for one turn | 3.0 | turn-run 14, prompt-observability 9, harness-cli 4, running-work 1 | piece 14 |
| 52 | **turn-run** | Runs one agent turn on upstream's engine | 8.5 | rpc-methods 6, serve-process 5, agent-requests 4, chat-views 3 +6 | piece 14 |
| 53 | agent-requests | Sends an agent's request to another agent's chat | 4.9 | running-work 8, rpc-methods 5, harness-cli 3 | piece 10 |
| 54 | running-work | Shows what is running now | 4.5 | rpc-methods 9, harness-cli 6, serve 4, chat-views 2 +3 | as it is |
| 55 | chat-views | Builds what Eternia shows of a chat | 2.7 | rpc-methods 4, serve-methods 1, serve 1, serve-process 1 +2 | slice 3 |
| 56 | chat-verbs | Applies a change to one open chat | 1.0 | rpc-methods 12, discussions 4, chat-undo 2, messaging 1 +1 | piece 9 |
| 57 | chat-undo | Undoes turns of a chat | 1.5 | rpc-methods 19 | piece 15 |
| 58 | discussions | Lets several agents talk a topic through | 4.8 | rpc-methods 9, serve-methods 4, serve 1, serve-process 1 | as it is |
| 59 | launcher-supervision | Keeps Eternia running | 1.4 | serve-process 6 | as it is |
| 60 | lens | Watches what you point it at | 11.2 | rpc-methods 81, realm-sync 13, serve-process 9, plugin-doors 7 +3 | as it is |
| 61 | work | Keeps the Work board | 11.0 | work-schedules 24, rpc-methods 12, messaging 10, serve-process 8 +8 | as it is |
| 62 | shared-chats | Commits a chat's turns to its workspace | 1.1 | rpc-methods 3, serve-process 2, workspace-admin 2, realm-sync 1 +1 | as it is |
| 63 | course | Lets an agent write a git course | 0.7 | rpc-methods 9 | as it is |
| 64 | work-schedules | Fires scheduled board work | 0.7 | rpc-methods 3, serve-process 2 | as it is |
| 65 | workspace-admin | Manages your list of realms and workspaces | 2.1 | rpc-methods 21, harness-cli 15, realm-sync 2, realms 1 | as it is |
| 66 | messaging | Lets agents talk on chat platforms | 3.4 | rpc-methods 8, hermes-install 3, harness-cli 2, peer-calls 1 +2 | as it is |
| 67 | phone | Lets Hermes run inside the phone app | 1.9 | serve-process 9, serve-methods 1 | as it is |
| 68 | realm-families | Translates each synced family to its realm form | 6.1 | realm-sync 78, realm-revert 40, rpc-methods 12, realm-rekey 4 +1 | as it is |
| 69 | realm-sync | Keeps a realm's clone in step with your stores | 7.0 | realms 28, realm-revert 24, harness-cli 7, prompt-observability 2 +2 | as it is |
| 70 | realm-rekey | Gives a realm turned local its own keys | 1.5 | realms 12, serve-process 4, rpc-methods 2, harness-cli 1 | as it is |
| 71 | realm-revert | Puts changes back to the realm's version | 1.6 | realms 2, harness-cli 1 | as it is |
| 72 | realm-publishing | Puts a folder on the web | 0.5 | realms 2 | as it is |
| 73 | realms | Keeps your membership of a realm | 1.4 | harness-cli 5, serve-methods 3, rpc-methods 2 | as it is |
| 74 | prompt-observability | Shows what a turn sent the model | 5.0 | rpc-methods 15, harness-cli 6, serve-process 2 | as it is |
| 75 | **serve-methods** | Decides which call runs, for whom | 3.7 | rpc-methods 410, serve-process 28, harness-cli 4, peer-calls 1 +1 | piece 11 |
| 76 | serve | Carries Eternia's calls over its socket | 8.1 | serve-process 43, peer-calls 40, harness-cli 23, rpc-methods 21 +1 | piece 4 |
| 77 | rpc-methods | Answers each Eternia call | 11.7 | serve-process 1 | as it is |
| 78 | public-access | Holds a turn started by someone else to its limits | 0.2 | upstream or the command line | as it is |
| 79 | peer-calls | Keeps the call between two devices' engines | 3.8 | serve-process 5, harness-cli 1 | as it is |
| 80 | command-start | Prepares the hermes command before it runs | 2.5 | serve-process 1, harness-cli 1 | as it is |
| 81 | hermes-install | Installs Hermes on this machine | 1.3 | upstream or the command line | as it is |
| 82 | hermes-update | Checks an update | 0.4 | upstream or the command line | as it is |
| 83 | serve-process | Runs one serve process from boot to exit | 8.7 | harness-cli 8 | as it is |
| 84 | plugin-doors | Publishes the fork plugins' API | 0.3 | harness-cli 127 | as it is |
| 85 | harness-cli | Runs the hermes harness commands | 10.6 | upstream or the command line | as it is |
| 86 | test-quality | Holds the test gate's exemptions | 0.0 | upstream or the command line | as it is |

`test-quality` keeps its slot last and holds no Python.

## Kept large, and why it is one job
- **rpc-methods, harness-cli:** one handler per call or command; the domain logic in them goes back to its feature under its own row.
- **lens:** its store and its rules import each other in both directions (50 and 58 sites).
- **work:** one connected group. Boards and the default brain import the store (131 and 35 sites) and the store imports both back (7 and 14).
- **characters:** one drawing pipeline, called only by the RPC methods and one command file. `fake_draftsman.py` stays: Eternia's QA launches arm it (`HERMES_CHARSHEET_DRAFTSMAN=fake`) in a spawned Hermes. The pipeline no longer imports it.
- **serve:** the socket, the serves' records and their start and end. The method lane shares no import with it, so that part leaves.
- **devices:** pairing, trust and addresses import each other in a ring; only the media part stands alone.
- **chat-tools:** the toolset files and the permission files import each other (13 and 11 sites).
- **turn-run:** one connected group: `authority_policy.py` drives the operator and runner files, and those import each other both ways (18 and 2 sites).
- **providers:** sign-in, model choice and package health import each other. **serve-process:** one connected group read by the CLI alone.
- **agents:** 6k of it is records, roster and seats; the catalog, the look and the edit receipts are bound to those both ways.
- **vocabulary:** shared words by design. A word with one reader goes home; the toolset words go to chat-tools with the toolset files.

## Small, and why it stands alone
- **agent-readiness:** chat-tools reads it, so it must lie below chat-tools; the rest of what it was mixed with lies above.
- **agent-actions:** five features ask it (edits, views, lifecycle, rpc-methods, realms). It is the check, not the view.
- **chat-binding, chat-settings, chat-history:** different main callers (lifecycle and serve; chat-verbs, Work and the turn; undo and views).
- **chat-verbs, chat-undo:** one is read by the inspection calls, discussions and messaging, the other only by the history calls.
- **workspace-checkpoints:** the turn takes one, undo restores it. In either home it would make a loop.
- **turn-context:** prompt-observability reads the prompts without running a turn.
- **chat-start:** agent-requests, the serve and the RPC methods seat an agent for a chat; it needs chats, agents and agent-lifecycle, so it lies above
  them. It also holds the wire codes of a refused chat verb (37 lines).
- **old-chats** has an end. It goes whole when (1) a new agent's first chat is made ready for the session owner, since today that chat is still an
  old-style root; (2) a full adoption pass finds nothing left on every install in use; (3) no install still holds unshown waited messages. The
  backup folder is the owner's to delete.
- **public-access:** kept apart by the owner's ruling of 2026-12-20. **realm-publishing, skill-review, hermes-update:** already moved, one job each;
  folding them would be a move for its own sake.
- **Folded, not created:** chat-wire (into chats: same callers), chat-lists (into chat-history), chat-goals (into chat-settings and chat-history),
  chat-heads and chat-mint (into chat-binding), live-turn (into chat-turn), turn-engine (H6 deletes most of it), dispatch
  (into agent-requests: the same job), the HUD (from console into turn-context).

## The cuts
| # | Cut | Piece |
|---|---|---|
| 1 | `personas.py`: the role words (`AgentRole`, `coerce_agent_role`, `role_from_persona`, `role_or_attr`) deleted; vocabulary has one reader, `persona_role` | landed |
| 2 | `hud/capability.py`: `resolve_capability_block` with its helpers to `chat_tools/capability_block.py` (pure), `capability_account.py` (reads stores) to chat-tools; the two render functions stay with the HUD | landed |
| 3 | `chat_tools/turn_grant.py` whole to tool-guards: `hold_turn_grant` sets the one context variable `ended_grant` reads | 17 |
| 4 | `devices/gateway_endpoints/candidates.py`: the socket owner is handed in; then the four `install_roots/serve_*` files go to serve | landed |
| 5 | `persona_runtime.py`: `agent_home`, `profile_agent`, `profile_seats` to agents | 19 |
| 6 | `running/rows.py`: `bounded_operator_text` to vocabulary (`redaction.py`): it only masks and shortens text | landed |
| 7 | not needed: H6 slice 3 deletes `operator_channels/` | gone |
| 8 | `agent_requests/ending.py`: the list of running work is handed in | 5 |
| 9 | `persona_assignments/summary.py`: the lean row stays in agents, the tool half goes to agent-views | 12 |
| 10 | `identity/targets.py`: the reply builder (`identity/target_replies.py`) goes to agent-views, the resolver stays | split in place; the file moves in 8 |
| 11 | `agent_copy_delete.py`: the delete plan (`create/agent_delete_plan.py`) to agent-actions | split in place; the file moves in 13 |
| 12 | `edits/admission.py`: `authorize_placement` with its review check (`identity/edits/placement_check.py`) to agent-actions, whole, still called directly | split in place; the file moves in 13 |
| 13 | `bundled_agents/realm.py`: the reads stay in agents, `place_if_missing` is in `sort_existing.py`, which goes to agent-lifecycle | split in place; the file moves in 13 |
| 14 | `persona_chat_session.py`: who holds a chat and its stored model config, to chats | 5 |
| 15 | `persona_chat_history/messages.py`: `chat_owner_refusal` to chats, whole, with its tests | 15 |
| 16 | `chat_moves.py`: its folder name moves with it to chats | 16 |
| 17 | `current_chat.py`: the placing of a copy is handed in by its callers, as a required argument | 5 |
| 18 | `mission_chat_turns/journal_metadata.py` reads its field words from providers, turn-run, chats and chat-binding (9 sites): the words and their readers go to chat-turn, or are handed in | 19 |
| 19 | `mission_chat_turns/storage.py`: whether the chat is busy (`chat_root_is_busy`) is handed in | 19 |
| 20 | `agents/locations.py`: `persona_chat_moves_path` goes to chats with `chat_moves.py` | 16 |
| 21 | `agent_store.py` and `persona_assignments/store.py` ask `edits/receipts.py` for `check_preimage` (2 sites, holding 22): the check gets a file of its own that imports nothing of agents | landed |

Two doors also stop naming files that leave: `persona_assignments/__init__.py` (the tool half) and `persona_chat_continuity/__init__.py` (the lease).

## The loops inside agents
141 sites once slice 3, the toolset files and pieces 2 to 5 are in, every one of them in agents. After all moves about 20 are left, on these edges:
- `agent_store.py` saves a shipped agent through `create/bundled_agents/update.py`, which resets that agent's seats through the instance store (one import
  holds 7). It moves beside the instance store, once `persona_assignments/store.py` no longer reads the roster.
- `agent_duplicate.py` and `independent.py` import each other (3). The name check and the carried model config get a file of their own.
- The rest is folder against folder (`create/` with `identity/`, `persona_templates/` with `persona_assignments/`) and goes when the moved files stand in one
  folder in their new feature.

## The order of landings
Measured 2026-12-22 on `4d06311b7c8`, the branch that stacks H6 slice 3 (with piece 7), the toolset files and pieces 2, 3, 4 and 5; the gate there reads
306 sideways, 84 against the order, 141 inside agents. Everything below is **simulated** from that branch, not built: files are given their new feature in
the gate's own edge table. The simulation repeats the gate's first two numbers exactly; its inside number reads 6 lower (135 for 141). "Against" is
with `order:` rewritten in each landing toward the slots above. **Run again on main `d60a7d98553` with slice 3 in (the gate there reads 314 / 84 / 141): with
pieces 1, 3 and 5 on it, every row from 10 on is the same; 8 and 9 read 2 higher in the first column until 10 lands.** With `patch_diff_artifacts` in piece 8 the order count of 8, 9 and 10 is 1 lower than on that run.
Piece 10 needs piece 5 first (cut 8): without it 10 ends at 211 / 64, and 13 and 15 raise the sideways count.

| State | Sideways | Against the order | Inside agents |
|---|---:|---:|---:|
| before the end state work | 707 | 196 | 272 |
| main, `4023c1c7beb` (counted) | 398 | 147 | 183 |
| main, `d60a7d98553`: slice 3, the toolset files, pieces 2 and 4 (counted) | 314 | 84 | 141 |
| the same with pieces 3 and 5 (counted on `4d06311b7c8`) | 306 | 84 | 141 |

Landed: slice 3 with piece 7, pieces 1, 2 and 4, and the first half of 6. Built and next: 3, 5, then the second half of 6.

### After pieces 1, 3 and 5: four lanes side by side
| Lane | Pieces, one after the other | Files |
|---|---|---:|
| A | 8, then 9, then 12 | 8, 3, 6 |
| B | 10 | 23 |
| C | 19, then 14a to 14f; 14b waits until 10 is on main | 13, 14, 11, 4, 13, 13 |
| D | 11 | 25 |

No lane moves a file that another lane edits, with two exceptions: 14b moves files whose importers piece 10 moves, so it follows 10; and 9 moves
`operator_session_inspection.py`, one import line of which 14b changes. What they share is import and door lines: `agents/__init__` (8, 9, 12, 14a), `chat_turn/__init__` (10 and 14), some
`rpc_methods` imports (11 with 8, 9, 10, 12 and 14), `serve_process/gateway_gate` (11 and 14), `persona/lifecycle_commands` (10, 11, 14b). The second to land
redoes those lines, the fixture and the map. Land 11 either first or last of the four: it touches the most importers.

### Every landing, with the totals after it
Each row is one landing of two hours or less and stands on the rows above it. No total rises between two rows.

| Landing | What moves | Files | Sideways | Against | Inside |
|---|---|---:|---:|---:|---:|
| 1 | agent-edits | 6 | 301 | 79 | 110 |
| 8 | agent-views, first half: `agents/files/` (whole), `identity/{instance_catalog, instance_working, target_replies}`, `PA/detail`; and `chat_turn/record/patch_diff_artifacts` to chat-media **in the same landing**, with `patch_diffs_dir` and `patch_diffs_archive_dir` out of `chat_turn/locations` (else the gate refuses the new pair agent-views, chat-turn) | 8 | 292 | 73 | 82 |
| 9 | chat-verbs: `agents/subagents/{operator, return_summary}`, `chat_views/operator_session_inspection` | 3 | 286 | 68 | 82 |
| 10 | agent-requests: `running_work/dispatch/` (whole, with both folders under it), `E/chat_turn_target`, `tools/agent_chat_tool`; and `dispatch/relay_policy` to chat-turn **in the same landing** (it imports nothing; left behind, the order count rises by 3) | 23 | 204 | 63 | 82 |
| 11 | serve-methods, its list below | 25 | 204 | 63 | 82 |
| 19 | cuts 5, 18 and 19, no file moves | 0 | 201 | 63 | 82 |
| 14a | turn-run: `identity/{mission_chat_turn_inputs, persona_runtime}`, `E/{agent_commit_attribution, authority_policy, authority_text, authority_turn_facts, background_completion, chat_sends, local_compression, mission_chat_clarify}`, `E/profile_runner/runner`; turn-context: `E/{authority_given, mission_chat_prompts}` | 13 | 180 | 55 | 82 |
| 14b | turn-requests: `E/{authority_client, chat_busy, clarify_waiting, mission_chat_outcome, owner_calls}`; turn-run: `E/gateway/` (whole), `E/{lost_automation, operator_agent_build, operator_turn_conversation, operator_turn_scopes}` | 14 | 177 | 55 | 82 |
| 14c | turn-requests: `E/{chat_verb_names, run_record}`; turn-context: `E/{mission_chat_skill_preload, mission_chat_slots, mission_chat_tail_roster, mission_chat_turn_context, mission_chat_workspace_context, prompt_guidance, repo_context}`, `console/hud/{__init__, capability}` | 11 | 171 | 55 | 82 |
| 14d | turn-requests: `E/left_in_background`; turn-context: `E/mission_chat_turn_resolvers`, `console/hud/{ambient, hud}` | 4 | 144 | 51 | 82 |
| 14e | turn-run: `E/{operator_turn_agent, operator_turn_bounds, operator_turn_policy, operator_turn_runtime, owner_suggestions, persona_turn_binding, reply_cut_off, side_runs}`, `E/profile_runner/{mcp_lane, progress, status, tool_payloads, workdir}`. **Needs cut 18 first**, else it closes a loop of 170 sites | 13 | 136 | 43 | 82 |
| 14f | turn-run, the rest, with the doors of `engine/` and `profile_runner/`; turn-context: `E/surface_prompt_note`, `console/hud/fields` | 13 | 134 | 41 | 82 |
| 12 | agent-views, second half, with cut 9 | 6 | 117 | 31 | 70 |
| 13a | agent-lifecycle, with its two doors: `create/{__init__, agent_copy_delete, agent_retire, fresh_install_seed}`, `create/agent_create/{__init__, gates, mint, perform, resume}` | 9 | 105 | 28 | 49 |
| 13b | agent-actions, whole | 5 | 100 | 23 | 32 |
| 13c | agent-lifecycle, the rest | 13 | 91 | 14 | 21 |
| 15a | chat-history: `harness_query/` (whole), `CS/{agent_chat_list, agent_recall, compaction_marks, conversation_access, instance_history, mission_goals}`, `CS/persona_chat_history/{history_rows, media_messages, summary, thread_reader}`; `CS/persona_chat_history/vocabulary` to chat-turn, in the same landing | 13 | 73 | 8 | 21 |
| 15b | chat-history, the rest with its door, and chat-undo, with cut 15 | 8 | 66 | 8 | 21 |
| 16a | chat-settings: `E/chat_goal`, `CS/{chat_standing_rule, queue_skill, session_control_store, session_controls, session_model_catalog}` | 6 | 27 | 4 | 21 |
| 16b | chat-binding: all but `chat_heads` and `chat_list_moves` | 8 | 14 | 4 | 21 |
| 16c | the rest of chat-settings, chat-binding and chats, with cuts 16 and 20 | 6 | 0 | 0 | 21 |
| 17 | chat-media, speech, the subagents door, tool-guards (cut 3), agent-readiness | 27 | 0 | 0 | 21 |
| 18 | the last loops inside agents | | 0 | 0 | 0 |

- **What waits for hmagents2's create** (`-create-3`, not landed): only 13, and with it 15 and 16. Create deletes four files of `create/agent_create/` (`attempt`, `placement_faults`, `recovery`, `resume`),
  so 13 is 24 files then, not 28. Pieces 8, 9, 10, 11, 12, 14 and 19 do not need it. Before 13, chat-history and chat-binding raise the sideways count.
- **A door that leaves before its last file** (13a, and `console/hud/` in 14c): the files that stay keep an `__init__.py` with no names in it until the later landing.
- **13b is one landing**: `actions` and `placement_check` are permission checks. They move whole, with their tests, and are still called directly.
- 14d is the smallest with the largest gain (27). 14a to 14f may be fewer landings; not more, and not in another order without a new count.
- tool-guards and agent-readiness stay for 17: before chats and chat-turn lie below them they join the loop (tried by hmagents2 on `lane/w1226-hmagents2-tools`).

Each landing: deletes first, then moves, every importer fixed, tests cut to consumer and security ones, the security checks with their tests moved
whole. Eternia's capability map gets its map-only commit after each.

## Where each moving file goes
Files not named stay in their feature. `CS` = `chats/sessions`, `E` = `chat_turn/engine`, `PA` = `agents/identity/persona_assignments`, all under
`agent_runtime/`. Each file has one home; "whole" means every file directly in the folder that H6 leaves.

- **namespace-admin** (7): install_roots/{namespace_admin, namespace_config_guard}; install_roots/namespace_seed/ (whole). `namespace_manifest.py` stays in install-roots:
  Eternia's bundle packager (`scripts/ci/bundled_hermes/store_epoch.py`) runs it by that path, and build-identity reads it too
- **chat-media** (2): E/operator_message; chat_turn/record/patch_diff_artifacts, with its two folder functions from `chat_turn/locations`
- **chat-turn** (2): CS/persona_chat_history/vocabulary; running_work/dispatch/relay_policy
- **provider-connections** (14): providers/{anthropic_keepalive, cache_routing, connection_target, idle_connection, keep_warm, pool_verify, preconnect, stream_reuse}; providers/sdk_free/ (whole)
- **chats** (2): PA/chat_moves; E/chat_text
- **subagents** (16): agents/subagents/{__init__, child_events, commands, completion, compute, history, history_projection, history_store, model, native, output, params, references, settings, skill_lends, spawning}
- **characters** (43): agents/characters/{__init__, pet_thumbnail, pets}; agents/characters/charsheet/ (whole); agents/characters/charsheet/draft/ (whole); agents/characters/charsheet/pipeline/ (whole); agents/characters/verbs/ (whole)
- **agents** (1): E/mission_chat_persona
- **agent-readiness** (5): agents/profiles/{profile_readiness, provider_readiness, readiness_words, skill_readiness}; chat_tools/profile_readiness_memo
- **tool-guards** (19): chat_tools/{turn_grant, bash_resolution_memo, file_version_clocks, flutter_argv, flutter_build_guard, foreground_watch, path_identity, self_repo_guard_vars, terminal_block_class, terminal_pinned_hermes, terminal_policy, terminal_timeout, terminal_wait_ceiling}; chat_tools/terminal_envelope/ (whole)
- **app-functions** (5): chat_tools/app_functions/ (whole)
- **chat-tools** (5): agents/identity/personas; agents/profiles/persona_profiles; vocabulary/{harness_toolset, toolset_manifest, toolset_names}
- **turn-requests** (8): E/{authority_client, chat_busy, chat_verb_names, clarify_waiting, left_in_background, mission_chat_outcome, owner_calls, run_record}
- **chat-binding** (10): CS/{acting_account, authority_chat_owner, auxiliary_chat, chat_bind, chat_heads, chat_list_moves, current_chat, owner_chat_moves, persona_chat_durability, persona_chat_move}
- **chat-settings** (8): E/chat_goal; CS/{chat_model_override, chat_standing_rule, persona_chat_session, queue_skill, session_control_store, session_controls, session_model_catalog}
- **chat-history** (17): agents/identity/harness_query/ (whole); CS/{agent_chat_list, agent_recall, compaction_marks, conversation_access, instance_history, mission_goals, operator_session_access}; CS/persona_chat_history/{__init__, history_rows, media_messages, messages, operator_envelopes, summary, text, thread_reader}
- **old-chats** (4): CS/{legacy_adoption, old_chat_parts, switch_backup, waited_messages}
- **workspace-checkpoints** (3): chats/history/{checkpoint_config, checkpoint_reviewed_restore, turn_checkpoints}
- **agent-actions** (5): agents/identity/{actions, impact}; agents/identity/edits/{placement_check, profile}; agents/create/agent_delete_plan
- **agent-views** (13): agents/files/ (whole); agents/identity/{instance_catalog, instance_working, target_replies}; PA/{detail, roster, summary}; agents/identity/persona_templates/ (whole); agents/profiles/agent_settings_summary
- **chat-start** (1): CS/staff
- **agent-lifecycle** (22): agents/agent_create_phases; agents/create/{__init__, agent_copy_delete, agent_create_reservations, agent_duplicate, agent_profile_create, agent_retire, fresh_install_seed}; agents/create/agent_create/{__init__, attempt, finish, gates, mint, perform, phases, placement_faults, recovery, resume, seat}; agents/create/bundled_agents/sort_existing; agents/identity/seat_follow; PA/independent
  The place's request parser stays in agents (`agent_create/{display_name, placement_id, request}`, beside `outcome` and `roster`): the placement check reads it
  from below agent-lifecycle. `agents/{character_choice, shipped_records}` and `identity/actor_words` stay in agents too
- **agent-edits** (6): agents/identity/edits/{admission, apply, copy, settings}; agents/profiles/{persona_profile_binding, profile_rebind_report}
- **device-media** (6): devices/{media_cache, media_proxy}; devices/media_handles/ (whole)
- **speech** (1): E/voice_call_rules
- **turn-context** (16): E/{authority_given, mission_chat_prompts, mission_chat_skill_preload, mission_chat_slots, mission_chat_tail_roster, mission_chat_turn_context, mission_chat_turn_resolvers, mission_chat_workspace_context, prompt_guidance, repo_context, surface_prompt_note}; console/hud/{__init__, ambient, capability, fields, hud}
- **turn-run** (44): agents/identity/{mission_chat_turn_inputs, persona_runtime}; E/{__init__, agent_commit_attribution, authority_policy, authority_text, authority_turn_facts, background_completion, chat_sends, local_compression, lost_automation, mission_chat_clarify, operator_agent_build, operator_turn_agent, operator_turn_bounds, operator_turn_conversation, operator_turn_policy, operator_turn_runtime, operator_turn_scopes, owner_suggestions, persona_turn_binding, reply_cut_off, run_budget, side_runs, submission_lends, thinking_echo, title_upgrade_defer, turn_secrets, turn_stop}; E/gateway/ (whole); E/profile_runner/{__init__, budget, dispatch_payloads, mcp_lane, operator_redaction, progress, runner, status, tool_payloads, workdir}
- **agent-requests** (22): E/chat_turn_target; running_work/dispatch/{__init__, agent_request_route, delivery_turn, dispatch_session_policy, owner_route, target_policy}; running_work/dispatch/agent_chat/ (whole); running_work/dispatch/agent_chat_dispatch/ (whole); tools/agent_chat_tool
- **chat-views** (0): nothing moves; slice 3 deletes `chats/console/`
- **chat-verbs** (3): agents/subagents/{operator, return_summary}; chat_views/operator_session_inspection
- **chat-undo** (3): chats/history/{history_cancellation, history_controls, history_recovery}
- **serve-methods** (25): install_roots/{contract_catalog, contract_catalog_data, contract_seam}; serve/authorization/ (whole); serve/rpc/ (whole); serve/rpc/gateway/ (whole); serve/rpc/serve_rpc/ (whole)
