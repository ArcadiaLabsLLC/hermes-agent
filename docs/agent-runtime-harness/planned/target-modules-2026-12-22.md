# The modules of Hermes, as built

Lane hmtarget, 2026-12-22, **done on 2026-12-23** (counted on `b98a32081a5`). Every feature below stands behind its own door, the whole fork imports one way,
and no import loop is left between features or inside one:

| | Sideways | Against the order | Inside features |
|---|---:|---:|---:|
| before the end state work | 707 | 196 | 272 |
| now | 0 | 0 | 0 |

The gate (`scripts/god_file_probe.py --check`, `tests/fixtures/import_layers_grandfathered.json`) holds no exemption for an import any more: a new import that runs
sideways, upward or in a loop is refused outright. The plan it was built from, with every cut, every landing and the home of each moved file, is this document at `bc3510eaab9`;
the landings after it are `1e2e268ba0d`, `79c5424d1bc`, `0aed2b48e2b` to `098721c8bb3`, `04688023ba7`, `e6eb9a322b2` and `b98a32081a5`. It replaces
`end-state-target-map-2026-12-20.md` and `big-features-one-job-read-2026-12-20.md`.

**How a feature was tested:** one job without an "and"; its own readers; parts that share no imports and have different readers are two jobs. Two
parts always read by the same callers are one.

## The list, lowest first
A feature may import every feature above it in this table and none below; this is `order:` in `fork-features.yaml`. Its door is `<home>/__init__.py`. Lines in
thousands of raw .py. "Read by" counts import sites of other features (four largest, then the rest).

| # | Feature | Its one job | Lines | Read by |
|---|---|---|---:|---|
| 1 | upstream-doors | Reaches the private names inside upstream Hermes | 2.3 | providers 42, harness-cli 19, chats 18, chat-history 15 +133 |
| 2 | vocabulary | Holds the words every feature shares | 7.6 | rpc-methods 134, agents 115, harness-cli 82, office 61 +1211 |
| 3 | install-roots | Knows where this install keeps its files | 5.0 | namespace-admin 49, harness-cli 49, serve-process 32, command-start 26 +383 |
| 4 | namespace-admin | Makes or removes a namespace | 1.3 | harness-cli 4, project-files 2, serve-process 1 |
| 5 | build-identity | Says which build is running | 1.4 | harness-cli 5, serve-process 4, serve 3, chat-tools 1 +3 |
| 6 | runtime-config | Reads the harness's settings | 1.9 | harness-cli 12, agents 9, agent-requests 7, chat-tools 7 +61 |
| 7 | store | Keeps the runtime's record files | 3.1 | realm-sync 44, workspace-admin 23, workspaces 19, agents 18 +243 |
| 8 | secret-files | Keeps a secret file private on this machine | 1.2 | devices 10, peer-calls 6, command-start 5, serve-process 3 +6 |
| 9 | observability | Measures where a turn's time goes | 1.3 | work 7, messaging 5, shared-chats 5, course 3 +5 |
| 10 | workspace-checkpoints | Takes a workspace's file checkpoint | 0.7 | chat-undo 5, turn-run 2 |
| 11 | tool-guards | Stops a terminal or file call that must not run | 3.1 | chat-tools 12, turn-run 4, turn-context 1 |
| 12 | chat-media | Names the files a chat carries | 1.2 | device-media 33, rpc-methods 20, shared-chats 6, serve-process 5 +19 |
| 13 | realm-kit | Holds the realm words | 2.8 | realm-families 104, realm-sync 100, realms 27, realm-rekey 20 +91 |
| 14 | realm-git | Runs git for a realm | 2.8 | realm-sync 63, realms 24, work 9, realm-revert 8 +21 |
| 15 | realm-membership | Holds the membership credential of a realm | 0.7 | realm-sync 9, rpc-methods 6, realms 5, realm-publishing 3 +11 |
| 16 | office | Keeps where agents sit | 4.0 | rpc-methods 16, realm-sync 13, agent-lifecycle 10, realm-families 6 +18 |
| 17 | project-files | Reads or writes a project folder under the file rule | 1.5 | phone 21, agent-views 14, rpc-methods 5 |
| 18 | workspace-access | Decides who may read or change a workspace | 0.5 | rpc-methods 19, discussions 7, flow-charts 7, agent-views 5 +4 |
| 19 | workspaces | Keeps a workspace's repositories ready | 4.2 | realm-families 31, work 31, workspace-admin 20, shared-chats 18 +50 |
| 20 | flow-charts | Keeps the agent flow charts | 0.8 | realm-revert 6, rpc-methods 5, realm-families 4, harness-cli 4 +5 |
| 21 | mcp | Decides which MCP servers an agent's run may use | 3.3 | chat-tools 26, turn-run 5, agent-readiness 4, chat-history 3 +2 |
| 22 | skills | Finds the skills an agent has | 3.6 | prompt-observability 21, rpc-methods 9, agent-readiness 8, turn-run 8 +41 |
| 23 | skill-review | Keeps who may edit a skill | 0.3 | rpc-methods 1 |
| 24 | app-functions | Offers Eternia's app functions to agents as tools | 0.9 | serve-process 9, chat-tools 8, rpc-methods 4, discussions 1 +2 |
| 25 | long-tool-calls | Carries a tool call that outlives its turn | 1.0 | turn-requests 5, running-work 1 |
| 26 | local-llm | Runs a chat model on this device | 2.1 | chat-verbs 12, turn-run 12, speech 4, local-inference 3 +15 |
| 27 | local-inference | Runs small ONNX models on this device | 0.5 | rpc-methods 1 |
| 28 | provider-connections | Keeps the connection to a model provider | 2.3 | phone 6, providers 2, turn-run 1 |
| 29 | providers | Decides which sign-in and model a turn runs on | 7.7 | rpc-methods 19, harness-cli 13, agent-readiness 8, turn-run 7 +13 |
| 30 | agent-readiness | Says whether an agent can run here | 1.3 | agent-views 10, chat-verbs 5, agent-edits 4, harness-cli 4 +11 |
| 31 | subagents | Shows, steers or stops the child runs an agent starts | 0.3 | chat-verbs 4, rpc-methods 3, serve-methods 1 |
| 32 | characters | Draws a character sheet | 9.6 | rpc-methods 9, harness-cli 1 |
| 33 | chats | Keeps saved chats: which store, whose, masked on the way in | 4.3 | chat-history 64, chat-binding 57, old-chats 21, rpc-methods 19 +140 |
| 34 | agents | Knows who each agent is | 7.7 | agent-lifecycle 95, agent-edits 57, agent-views 52, harness-cli 47 +317 |
| 35 | chat-turn | Keeps the facts of one chat turn | 3.5 | turn-run 44, agent-requests 19, turn-context 9, lens 6 +28 |
| 36 | turn-requests | Asks the session owner for a turn | 1.2 | agent-requests 28, work 14, messaging 7, running-work 5 +20 |
| 37 | chat-binding | Puts a chat on an agent | 2.0 | agent-lifecycle 4, harness-cli 4, serve 3, chat-history 2 +10 |
| 38 | chat-tools | Decides which tools a chat has | 8.3 | agent-views 18, harness-cli 9, chat-settings 8, turn-run 8 +25 |
| 39 | chat-settings | Keeps what a person set on one chat | 1.5 | chat-verbs 18, work 6, turn-run 5, chat-history 4 +17 |
| 40 | chat-history | Reads saved chats back | 2.8 | chat-undo 27, chat-verbs 17, rpc-methods 13, agent-requests 11 +32 |
| 41 | old-chats | Moves a chat from before the switch onto the session owner | 1.1 | serve-process 2, work 2, chat-undo 1, discussions 1 |
| 42 | agent-actions | Says what a caller may do with an agent | 1.0 | agent-edits 14, agent-lifecycle 6, agent-views 5, rpc-methods 3 +1 |
| 43 | agent-views | Builds an agent's rows as Eternia reads them | 2.0 | rpc-methods 13, harness-cli 6, device-media 2, agent-edits 1 +4 |
| 44 | agent-lifecycle | Changes which agents exist | 3.3 | harness-cli 6, agent-edits 5, rpc-methods 3, chat-start 1 +3 |
| 45 | agent-edits | Applies a reviewed change to an agent | 1.6 | rpc-methods 4, harness-cli 4 |
| 46 | chat-start | Seats the agents a chat needs, idle ones first | 0.4 | agent-requests 3, rpc-methods 3, harness-cli 3, serve-process 1 +1 |
| 47 | devices | Pairs your devices with this one | 9.3 | peer-calls 68, harness-cli 40, rpc-methods 31, agent-requests 23 +52 |
| 48 | device-media | Fetches chat media from a paired device | 1.1 | rpc-methods 7 |
| 49 | console | Drafts a short text with your own model | 0.7 | rpc-methods 3, serve-process 1 |
| 50 | speech | Turns speech into text and back | 2.5 | rpc-methods 2, serve-process 1 |
| 51 | turn-context | Builds what the model is told for one turn | 2.4 | turn-run 12, prompt-observability 8, harness-cli 3, running-work 1 |
| 52 | turn-run | Runs one agent turn on upstream's engine | 5.8 | agent-requests 4, rpc-methods 3, serve-process 3, serve-methods 2 +2 |
| 53 | agent-requests | Sends an agent's request to another agent's chat | 4.8 | running-work 6, rpc-methods 5, harness-cli 3, serve-process 1 |
| 54 | running-work | Shows what is running now | 4.3 | rpc-methods 10, harness-cli 6, serve 4, work 2 +2 |
| 55 | chat-views | Builds what Eternia shows of a chat | 0.2 | rpc-methods 1, serve 1, serve-methods 1, work 1 |
| 56 | chat-verbs | Applies a change to one open chat | 1.2 | rpc-methods 12, chat-undo 2, discussions 2, harness-cli 1 |
| 57 | chat-undo | Undoes turns of a chat | 1.5 | rpc-methods 19 |
| 58 | discussions | Lets several agents talk a topic through | 4.6 | rpc-methods 9, serve-methods 4, serve 1, serve-process 1 |
| 59 | launcher-supervision | Keeps Eternia running | 1.4 | serve-process 6 |
| 60 | lens | Watches what you point it at | 11.1 | rpc-methods 81, realm-sync 13, serve-process 9, plugin-doors 7 +8 |
| 61 | work | Keeps the Work board | 11.0 | work-schedules 24, rpc-methods 12, serve-process 10, messaging 8 +26 |
| 62 | shared-chats | Commits a chat's turns to its workspace | 1.1 | rpc-methods 3, serve-process 2, workspace-admin 2, realm-sync 1 +1 |
| 63 | course | Lets an agent write a git course | 0.7 | rpc-methods 7 |
| 64 | work-schedules | Fires scheduled board work | 0.7 | rpc-methods 3, serve-process 2 |
| 65 | workspace-admin | Manages your list of realms and workspaces | 2.1 | rpc-methods 21, harness-cli 15, realm-sync 2, realms 1 |
| 66 | messaging | Lets agents talk on chat platforms | 3.3 | rpc-methods 7, hermes-install 3, harness-cli 2, peer-calls 1 +2 |
| 67 | phone | Lets Hermes run inside the phone app | 1.8 | serve-process 9, serve-methods 1 |
| 68 | realm-families | Translates each synced family to its realm form | 6.0 | realm-sync 78, realm-revert 40, rpc-methods 12, realm-rekey 4 +4 |
| 69 | realm-sync | Keeps a realm's clone in step with your stores | 7.0 | realms 28, realm-revert 24, harness-cli 7, prompt-observability 2 +3 |
| 70 | realm-rekey | Gives a realm turned local its own keys | 1.5 | realms 12, serve-process 4, rpc-methods 2, harness-cli 1 |
| 71 | realm-revert | Puts changes back to the realm's version | 1.6 | realms 2, harness-cli 1 |
| 72 | realm-publishing | Puts a folder on the web | 0.5 | realms 2 |
| 73 | realms | Keeps your membership of a realm | 1.4 | harness-cli 5, serve-methods 3, rpc-methods 2 |
| 74 | prompt-observability | Shows what a turn sent the model | 2.6 | rpc-methods 12, harness-cli 6 |
| 75 | serve-methods | Decides which call runs, for whom | 3.7 | rpc-methods 399, serve-process 27, harness-cli 4, peer-calls 1 +1 |
| 76 | serve | Carries Eternia's calls over its socket | 8.1 | serve-process 43, peer-calls 41, harness-cli 27, rpc-methods 24 +2 |
| 77 | rpc-methods | Answers each Eternia call | 11.5 | serve-process 1 |
| 78 | public-access | Holds a turn started by someone else to its limits | 0.2 | upstream or the command line |
| 79 | peer-calls | Keeps the call between two devices' engines | 3.9 | serve-process 5, harness-cli 1 |
| 80 | command-start | Prepares the hermes command before it runs | 2.6 | serve-process 1, harness-cli 1 |
| 81 | hermes-install | Installs Hermes on this machine | 1.3 | upstream or the command line |
| 82 | hermes-update | Checks an update | 0.4 | upstream or the command line |
| 83 | serve-process | Runs one serve process from boot to exit | 8.6 | harness-cli 6 |
| 84 | plugin-doors | Publishes the fork plugins' API | 0.3 | harness-cli 126 |
| 85 | harness-cli | Runs the hermes harness commands | 10.3 | upstream or the command line |
| 86 | test-quality | Holds the test gate's exemptions | 0.0 | upstream or the command line |

`test-quality` keeps its slot last and holds no Python.

## Kept large, and why it is one job
The site counts in this section were measured on 2026-12-22, before the last landings; they are why each feature was not split, not a count of today.

- **rpc-methods, harness-cli:** one handler per call or command; the domain logic in them goes back to its feature under its own row.
- **lens:** its store and its rules import each other in both directions (50 and 58 sites).
- **work:** one connected group. Boards and the default brain import the store (131 and 35 sites) and the store imports both back (7 and 14).
- **characters:** one drawing pipeline, called only by the RPC methods and one command file. `fake_draftsman.py` stays: Eternia's QA launches arm it (`HERMES_CHARSHEET_DRAFTSMAN=fake`) in a spawned Hermes. The pipeline no longer imports it.
- **serve:** the socket, the serves' records and their start and end. The method lane shared no import with it and is now serve-methods.
- **devices:** pairing, trust and addresses import each other in a ring; only the media part stands alone.
- **chat-tools:** the toolset files and the permission files import each other (13 and 11 sites).
- **turn-run:** one connected group: `authority_policy.py` drives the operator and runner files, and those import each other both ways (18 and 2 sites).
- **providers:** sign-in, model choice and package health import each other. **serve-process:** one connected group read by the CLI alone.
- **agents:** 6k of it is records, roster and seats; the catalog, the look and the edit receipts are bound to those both ways.
- **vocabulary:** shared words by design. A word with one reader goes home; the toolset words went to chat-tools with the toolset files.

## Small, and why it stands alone
- **agent-readiness:** chat-tools reads it, so it must lie below chat-tools; the rest of what it was mixed with lies above.
- **agent-actions:** five features ask it (edits, views, lifecycle, rpc-methods, realms). It is the check, not the view.
- **chat-binding, chat-settings, chat-history:** different main callers (lifecycle and serve; chat-verbs, Work and the turn; undo and views).
- **chat-verbs, chat-undo:** one is read by the inspection calls, discussions and messaging, the other only by the history calls.
- **workspace-checkpoints:** the turn takes one, undo restores it. In either home it would make a loop.
- **turn-context:** prompt-observability reads the prompts without running a turn.
- **chat-start:** agent-requests, the serve and the RPC methods seat an agent for a chat; it needs agents and agent-lifecycle, so it lies above
  both. It also holds the wire codes of a refused chat verb (37 lines).
- **old-chats** has an end. It goes whole when (1) a new agent's first chat is made ready for the session owner, since today that chat is still an
  old-style root; (2) a full adoption pass finds nothing left on every install in use; (3) no install still holds unshown waited messages. The
  backup folder is the owner's to delete.
- **public-access:** kept apart by the owner's ruling of 2026-12-20. **realm-publishing, skill-review, hermes-update:** already moved, one job each;
  folding them would be a move for its own sake.
- **Folded, not created:** chat-wire (into chats: same callers), chat-lists (into chat-history), chat-goals (into chat-settings and chat-history),
  chat-heads and chat-mint (into chat-binding), live-turn (into chat-turn), turn-engine (most of it went with the old chat engine), dispatch
  (into agent-requests: the same job), the HUD (from console into turn-context).
