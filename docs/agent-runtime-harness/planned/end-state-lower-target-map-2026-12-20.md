# Target map, lower features: their end state by job, and how they join end-state-target-map-2026-12-20's extraction (hermes-agent, read-only)

> Superseded where they differ by the queue rows of `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` and the feature map (`docs/agent-runtime-harness/reference/fork-features.yaml`): work-runs, chat-actions and local-models are no longer features, tests are trimmed inside the landing that touches them, the 15k ceiling is dropped, and the whole deletes of `plan-sweep-2026-12-20.md` remove features before they move (note added 2026-12-20 by lane w1220zp-hmqueuefix).

Lane w1220v-hmtargetmap2, 2026-12-20. Measured on `origin/main` `5d7153ef10`. Nothing committed. Built on
`docs/agent-runtime-harness/planned/end-state-target-map-2026-12-20.md` (its final features, order, cuts and appendix are the base) and checked beside
`docs/agent-runtime-harness/planned/end-state-target-map-review-2026-12-20.md`. Rule references: `docs/agent-runtime-harness/reference/fork-extraction-runbook.md`
("No tangle between features or inside one", "A split's parts keep their parent's slot", "Move-only commits",
"No re-export shims", "Other features reach only facades too", "Order and upward edges from the map").

Scope: `workspaces`, `skills`, `board`, `office`, `console`, `mcp`, `realm-kit`, `realms` (243 production .py files
today, every one in the appendix), plus the few files that enter or leave them.

## Headline

| fork-wide, door imports resolved, lazy imports in | today (`5d7153ef10`) | end-state-target-map-2026-12-20 alone | end-state-target-map-2026-12-20 + this map |
|---|---:|---:|---:|
| against_order (pairs / sites) | 30 / 384 | 0 / 0 (35 sites left to C3 as cuts) | **0 / 0** |
| sideways_cycles | 102 / 1,605 | 0 / 0 | **0 / 0** |
| inner_cycles (every folder a scope, final folders) | 92 / 359 | 0 / 0 | **0 / 0** |
| domain_upward | 0 | 0 | **0** |
| biggest feature | chat-turn 38.9k | providers 14.6k, realms **20.2k (over)** | providers 14.5k; agents 14.0k; biggest here realm-sync 7.3k |

The simulator reproduces the gate on today's tree exactly (30 / 102 / 92 pairs, the fixture's numbers) and
reproduces end-state-target-map-2026-12-20's end state (0 / 0 / 0 / 0, its production repoints 2,457 and test repoints 2,093 on today's
tree against its 2,463 / 2,096 on `f90a9e5885`).

What the 35 sites are, read from the code (the design follows from these, not from counts):

1. **Only one of the 35 is a real cycle.** With end-state-target-map-2026-12-20's cuts in, the whole fork's file graph has exactly one
   cycle left: `workspaces/manage/workspace_categories.py` imports the shared-chat drop while `work`'s board files
   import its `default_board_slot`. Every other site is a file sitting in the wrong feature, so most of the 35 are
   fixed by moving files to the feature of their job, not by code cuts.
2. **`workspaces` and `realms` each hold records below and actions above, like end-state-target-map-2026-12-20's knot features.**
   `workspaces/manage/` (create, list, rows, activate, rename, archive, move, template) composes boards, offices,
   agents, work activity and realm state; `realms/membership/default_realm.py` and `realm_manage.py` are the same
   job for realms. Those ten files are one job, "your realms and workspaces as a list you manage", and that job sits
   above `work`. The slot, access, scope, category and project-file records stay low.
3. **The lower features read a handful of realm nouns, and realm-kit is already the home of realm nouns** (its door:
   "the nouns other features read, never a sync verb"). Where the clone is, the sync-state sidecar, a board's last
   synced baseline, the re-key journal, what may travel (admission) and the realm-sync tree's paths move down into
   `realm-kit` (whole files or a few small functions), and the sync verbs stay up.

Result: **5 hand-ins, 1 listener (2 sites), 6 small splits, 67 file moves, 4 new features** (`scopes`,
`flow-charts`, `realm-families`, `realm-sync`), `realms` split by job into three parts, and one move landing
(`LL`) that fits end-state-target-map-2026-12-20's plan with no count rising at any landing.

## The written order (end-state-target-map-2026-12-20's, with this map's changes in bold)

`upstream-doors vocabulary install-roots store observability chat-media realm-kit office workspaces`
**`flow-charts`** `mcp skills chats providers chat-turn dispatch-records agents` **`board`** `chat-tools characters
chat-history chat-actions devices console speech turn-context turn-engine dispatch operator-turn running-work
chat-warmup agent-lifecycle chat-open chat-views discussions launcher-supervision lens work course work-runs`
**`scopes`** `messaging phone` **`realm-families realm-sync`** `realms doctor prompt-observability serve rpc-methods
public-access peer-calls install-and-update serve-process plugin-doors harness-cli test-quality`

- `realm-families`, `realm-sync`, `realms`: the realms split's three parts sit together in `realms`' slot, lowest
  first (runbook "A split's parts keep their parent's slot" (a); no fresh ruling).
- **`flow-charts`** keeps `board`'s slot; **`board`** (the cards and the board tool, which keeps the id: 31 outside
  import lines of the old door against 21) leaves it for the place right after `agents`. Legalises 1 site
  (`tools/board_tool.py` -> the instance store), refuses none (nothing between the two slots imports the cards).
  Approval by name asked (question 1).
- **`scopes`** leaves `workspaces`' slot (the records keep the id: 165 outside import lines against 28) for the
  place after `work-runs`. Legalises 11 sites (-> agents 3, -> work 4, -> board 4), refuses none (nothing below
  imports it). Approval by name asked (question 1).

Merging into end-state-target-map-2026-12-20: the simulator re-derived the order from the edges with this list as the hint and finds no
edge against it; end-state-target-map-2026-12-20's own slots are unchanged.

## The features (final)

Door = names other features import in production (owner 2026-12-20: no test-only names on doors; tests import
inner modules or test through the consumer door). Lines are raw lines of production .py, after the splits.

| slot | feature | its one job | home | files / lines | door names |
|---:|---|---|---|---:|---:|
| 7 | realm-kit | The realm nouns every feature reads: git plumbing, families, layout and paths, models, membership words, admission rules, the sync state a realm leaves on this machine (sidecar, board baseline, re-key journal) and where its clone is | `realm_kit/` | 32 / 5,654 | 146 |
| 8 | office | Offices: desks, actors, surfaces, layout, archive | `office/` (unchanged) | 18 / 4,134 | 30 |
| 9 | workspaces (keeps id) | A workspace's records: its slots and their fills, access, scope, categories, project files, the context an agent's turns load from its slots | `workspaces/` | 36 / 6,620 | 135 |
| 10 | **flow-charts** | The agent flow charts you draw: the stored documents and their reads | `flow_charts/` | 2 / 799 | 14 |
| 11 | mcp | MCP servers an agent may use: declarations, admission, the lane | `mcp/` (unchanged) | 15 / 3,891 | 29 |
| 12 | skills | Skills for every agent: where each lives, may it load, install, review | `skills/` | 28 / 5,005 | 64 |
| 18 | board (keeps id) | The Mission Board's cards, their order, and the board tool agents use | `board/` + `tools/board_tool.py` (fixed home) | 12 / 2,326 | 17 |
| 24 | console | The Mission Control runtime strip, draft suggestions and one-shot text summaries | `console/` (unchanged) | 15 / 2,605 | 18 |
| 41 | **scopes** | Your realms and workspaces as a list you manage: the lists and rows, create, activate, rename, archive, move, delete, template, slot declare, a workspace's slot view | `scopes/` | 10 / 2,075 | 35 |
| 44 | **realm-families** | How each synced family travels through a realm: board, office, flow chart, level, map, persona config and instance, profile artifact, workspace slots | `realm_families/` | 18 / 6,751 | 84 |
| 45 | **realm-sync** | Keeps a realm's clone and your stores in step: the repository, publish, pull, drift, status, history, settle, the scope resolver | `realm_sync/` | 30 / 7,303 | 46 |
| 46 | realms (keeps id) | Your realms as things you act on: adopt, leave, share (skills included), requests, verbs, re-key, revert, publishing | `realms/` | 29 / 5,466 | 13 |

Also receiving files: `observability` (`receipts.py`, the one JSON receipt line per write), `work`
(`git_host_account.py`, the GitHub door the default brain's promotion uses), `agents`
(`project_files/agent_tree.py` as `agents/profiles/agent_tree.py`, and the slot-assignment half of
`persona_slots` as `agents/identity/persona_assignments/slot_assignment.py`; agents ends at 14,007 lines).
No file is over the 800-code-line ceiling (largest in scope: `realm_sync/publish.py`, 734 raw lines). No file in
scope is dead: the five files nothing imports directly (`skills/review_gate`, `review_prompts`, `search`,
`view_result`, `workspaces/slots/git_line_endings`) are reached through their door's lazy names by upstream hooks.

Ids, by outside import lines of the old door (rule: the side keeping most importers keeps the id): `realms` 19 /
`realm-sync` 16 / `realm-families` 15 / `scopes` 9 / `realm-kit` 2, so the action half keeps `realms` and its
folder (by sites, not lines, the families lead 23 to 20: question 2); `workspaces` 165 / `scopes` 28; `board` 31 /
`flow-charts` 21.

## realms (20.2k with `replicate`) split by job

| part | what it holds | lines |
|---|---|---:|
| moved down into realm-kit | `realms/locations.py` (whole, as `realm_kit/realm_locations.py`), `realms/sync/sync_admission.py` (whole), and four reads split off: clone paths from `sync_repo.py` (`realm_clone.py`), the sidecar read and the board baseline read (`sync_state.py`), the re-key journal read (`rekey_journal.py`) | ~720 |
| moved into scopes | `membership/default_realm.py`, `membership/realm_manage.py` | 223 |
| **realm-families** | `sync/` family files and `sync/persona_instance_sync/` (with end-state-target-map-2026-12-20's `replicate.py`, which goes straight here) | 6,751 |
| **realm-sync** | `sync/realm_sync/` and `realm_scope.py` | 7,303 |
| **realms** | `membership/` (rest), `rekey/`, `revert/`, `publishing/`, the door; gains `skills/share.py` and `agents/identity/skill_repoint.py` (both only serve realm sharing) | 5,466 |

The layering is already in the code: the family files import only the layout, admission and baseline-hold rule;
the engine imports the families (21 office sites, 18 persona-instance, 11 flow-chart ...) and never the reverse;
membership, revert and re-key sit on both. A two-part split (families inside realm-sync) is also clean but leaves a
14.1k part at the ceiling, which would need a second extraction at its next growth (question 2).

## The 35 sites: why each import exists and its fix

Kinds: **move** (the file belongs in another feature), **down** (a helper or a small read moves down),
**split** (named pieces of a file go to two homes), **hand-in** (the caller passes the value), **listener**,
**slot** (the order list changes, approval by name).

| site (today) | why it imports up | fix |
|---|---|---|
| `office/archive.py` -> agents `request_actor` | records who asked for an archive | **hand-in**: the caller (RPC method / CLI, both above agents) passes the resolved actor |
| `board/flow_graph.py` -> agents `PersonaInstanceStore` (module level) | ingest toggles steering owners on instances; the functions already take `store=` | **hand-in**: callers pass the store; the type hint goes under `TYPE_CHECKING` |
| `tools/board_tool.py` -> agents `PersonaInstanceStore` | labels a card with the persona bound to the chat session | **slot**: flow charts leave board, board moves above agents |
| `board/summary.py` -> realms `read_board_baseline` | shows each card's sync state against the realm baseline | **split/down**: `read_board_baseline` (2 lines over a realm path and a store read) to `realm_kit/sync_state.py` |
| `console/drafts/service.py` -> chat-views `validate_operator_conversation` | refuses suggestions for a chat that is not an operator conversation | **hand-in**: serve-process builds `ConsoleSuggestions` and already hands in `context_reader`; it hands in the validator beside it |
| `skills/install.py`, `skills/inventory.py` -> agents `ensure_persisted_personas` (2) | which skills the configured personas require | **hand-in**: the callers pass the personas (inventory already takes the realm rows from its caller "so skills never reads a realm's sync state itself") |
| `skills/pointers.py` -> realms `realm_skills_dir` | resolves a `realm/<realm>/<skill>` pointer to the clone's skills folder | **split/down**: clone paths from `sync_repo.py` to `realm_kit/realm_clone.py` |
| `skills/pointers.py` -> realms `refuse_package` | the travel admission check for a package | **down**: `sync_admission.py` moves whole to realm-kit |
| `skills/share.py` -> realms (5 sites: drift items, junk filter, has-clone, skills dir) | plans sharing a skill into a realm; only realm sharing and `agents/identity/skill_repoint.py` use it, and only `realms/membership/realm_sharing.py` uses that | **move**: both files to `realms/membership/` |
| `workspaces/manage/scope_activation.py`, `workspace_lists.py` -> agents (2) | a workspace row counts its agents | **move** to scopes |
| `workspaces/slots/persona_slots.py` -> agents `PersonaInstanceStore` | the slot assignment is written on the instance record | **split**: the assignment half (`set_instance_slots`, `set_instance_recall`, `show_instance_slots`, `drop_removed_slots`, `SlotAssignmentRefused`, ~120 lines) to `agents/identity/persona_assignments/slot_assignment.py`; the turn-context half stays; `project_files/agent_tree.py` ("an agent's files as one tree", read by agents and phone) moves to `agents/profiles/` with it |
| `workspaces/manage/workspace_categories.py` -> work `drop_chats`, `ChatHome` (2) | unsharing a workspace's chats category drops its shared chats; the fork's one remaining file cycle | **listener**: workspaces announce the category change, work's shared chats subscribe at start-up |
| `workspaces/slots/workspace_slot_here.py` -> work `ChatHome`, `shared_sessions_of` (2) | `show` puts the shared chats beside the slot rows | **split**: `show` (41 lines) to `scopes/workspace_slot_show.py`; bind, unbind, env stay |
| `workspaces/manage/workspace_lists.py`, `workspace_rows.py` -> work (2) | a row shows the workspace's last activity | **move** to scopes |
| `workspaces/slots/git_host_account.py` -> work `Reason` | the GitHub door the default brain's promotion uses; only work and course read it | **move** to `work/boards/work_store/` |
| `workspaces/slots/git_remote_adopt.py` -> work `emit` | logs a `git.remote_adopted` receipt | **down**: `receipts.py` (no imports but install-roots) to `observability`; the file itself is git plumbing read by realm sync, work and course, never by workspaces, so it moves to realm-kit |
| `workspaces/slots/workspace_slot_declare.py` -> work `drop_worktrees` | a repointed slot drops its board worktrees | **move** to scopes |
| `workspaces/manage/workspace_create.py`, `workspace_lists.py` -> realms `default_realm_id`, `realm_actions` (3) | a new workspace lands in the default realm; the realm list carries its actions | **move**: these files and `default_realm.py`, `realm_manage.py` to scopes |
| `workspaces/manage/workspace_rows.py` -> realms `rekeyed_from`, `read_realm_sync_sidecar` (2) | the realm row shows its sync state and re-key history | **split/down**: the journal read and the sidecar read (pure file reads) to realm-kit; the file moves to scopes |
| `workspaces/manage/workspace_manage.py`, `workspace_template.py` -> board (4) | removing or templating a workspace removes or copies its board | **move** to scopes |

Counts: move 18 sites, split 7, down 2, hand-in 5, listener 2, slot 1. No upward edge outside the 35 was found
(end-state-target-map-2026-12-20's end state without them shows exactly these 35), and the design adds none.

## Where this map changes end-state-target-map-2026-12-20

1. **Order**: the four new features and `board`'s slot above. end-state-target-map-2026-12-20's slots are unchanged.
2. **`receipts.py` moves to `observability` in C2.** That makes end-state-target-map-2026-12-20's hand-in `chat_turn/engine/chat_goal_loop.py`
   -> `receipts` unnecessary (95 cuts become 94; the simulator stays at 0 without it). The logger name
   `"agent_runtime.work.boards.work_store.receipts"` stays as written: six test files key on it and the serve log is
   the receipt log ("Move-only commits").
3. **`replicate.py` leaves L1** and moves once, in LL, to `realm_families/persona_instance_sync/` (end-state-target-map-2026-12-20 sent it
   to `realms/sync/persona_instance_sync/`, which LL empties).
4. **`agents/identity/skill_repoint.py` moves to realms** (end-state-target-map-2026-12-20 kept it in agents; its only importer is realm
   sharing).
5. **agents gains** `agent_tree.py` and `slot_assignment.py` (+324 lines, 14,007 total). `git_host_account.py` joins
   `work` in L1.
6. **C1 sheds the lower sites** (office, board, board tool, skills, workspaces into agents); C3 holds every lower
   item and most of the 35 become moves in LL instead of wave-0 cuts. W0 therefore lands at 336 / 1,470 / 308 sites
   (end-state-target-map-2026-12-20: 323 / 1,394 / 306 on its older base), and every later landing still falls.
7. **One move landing more (LL)** under end-state-target-map-2026-12-20's 14-landing plan; **none more** under the review's 5-landing plan,
   where LL joins landing A (periphery).
8. ServeScope: `git_host_account._connected` goes to work's owner (end-state-target-map-2026-12-20 listed it under workspaces).

## ServeScope: where this scope's process globals go

Each owner lands in its feature's final home after that feature's move landing (end-state-target-map-2026-12-20's rule), or is made on
first read if the review's "create owners on first use" is adopted.

| owner | globals |
|---|---|
| `workspaces` | `slots/workspace_slot_setup._IN_PROCESS_RUNS`; the new category-change bus joins the serve-built bus with the other feature buses (end-state-target-map-2026-12-20's realms/workspaces follower); allowlist: `project_files/native_match._loaded` (process fact), `slots/git_line_endings._cache` (memo) |
| `work` | `git_host_account._connected` (moves with its file) |
| `office` | `changes._LISTENERS` (feature bus, onto the serve-built bus; end-state-target-map-2026-12-20) |
| `realms` | `rekey/realm_rekey_triggers._SERVE_HOME`, `_serve_liveness` (re-key stays in realms) |
| `console` | `drafts/turn_captures._captures`, `_watched`, `drafts/plugin_llm._contexts`: not in end-state-target-map-2026-12-20's table of 42; the console slice confirms an allowlist row or gives them a `ConsoleOwner` |
| `skills` | none; allowlist memos keyed by content: `content_hash._CONTENT_HASH_CACHE`, `pointers._ADMISSION_CACHE`, `publishability._MANIFEST_CACHE`, `_DIR_HASH_CACHE` |
| `realm-kit`, `mcp` | none (the ContextVars `sync_repo._review_checkout` -> `realm_kit/realm_clone.py`, `git_port._history_deadline`, `review_pin._reviewed`, `mcp/admission/resident._RUN_CALL_BUDGET` are per-context, not process globals; `registration._ADMISSION_LOCK` is a lock) |
| `scopes`, `flow-charts`, `board`, `realm-families`, `realm-sync` | none |

## Extraction plan

Every file moves once, straight to its final home (`git mv`, imports only); each split writes its new file at its
final home; no shims.

**Wave 0, lane C3** (the lower features; lands last in round 1, after C1, C2 and C4, because it adds one file in
`agents/identity/persona_assignments/`, wires a subscriber in the shared-chat folder C2 edits, and hands the
validator in at `serve_process`'s `session.py`, which C4 edits; it prepares its own folders in parallel):
- down into realm-kit: `realms/locations.py`, `realms/sync/sync_admission.py`, `workspaces/slots/git_remote_adopt.py`
  (needs C2's `receipts` move); the four reads split off (`realm_clone.py`, `sync_state.py` x2, `rekey_journal.py`);
- into agents: the `persona_slots` assignment half and `agent_tree.py`;
- hand-ins: office archive, flow-chart store, the console validator, skills install and inventory personas;
- listener: the category change.
C2 adds `receipts.py` -> `observability/` and drops its `chat_goal_loop` hand-in.

**Move landing LL** (same lane, right after C3, before end-state-target-map-2026-12-20's L1): `scopes` (9 files + the `show` split),
`realm-families` (18), `realm-sync` (30), `realms` (gains `skill_share.py`, `skill_repoint.py`), `flow-charts` (2),
`board`'s slot; 61 files / 17.2k lines, one order edit. `git_host_account.py` rides end-state-target-map-2026-12-20's L1 (work).

Arms after each landing (sites; pairs fall too), end-state-target-map-2026-12-20's plan with LL inserted (`tl_seq.py`):

| landing | against | sideways | inner |
|---|---:|---:|---:|
| today | 384 | 1,605 | 359 |
| W0 (C1-C4) | 336 | 1,470 | 308 |
| **LL** | 315 | 1,184 | 305 |
| L1 | 307 | 1,067 | 305 |
| L2 | 247 | 973 | 305 |
| L3 / L4 | 228 | 842 | 292 |
| L5 | 220 | 836 | 253 |
| L6 | 212 | 834 | 253 |
| L7 | 196 | 754 | 34 |
| L8 | 195 | 713 | 34 |
| L9 | 178 | 484 | 3 |
| L10 | 66 | 340 | 3 |
| L11 | 43 | 280 | 3 |
| L12 | 33 | 155 | 3 |
| L13 | 0 | 0 | 3 |
| L14 | 0 | 0 | 0 |

Under the review's five landings: W0 336 / 1,470 / 308, **A + LL** 212 / 834 / 253, B unchanged, C 195 / 713 / 34,
D 43 / 280 / 3, E 0 / 0 / 0; no pair count rises either. Smaller cuts of LL were tried: `scopes` alone first raises
sideways pairs (85 -> 88), the realms split alone first or `flow-charts` alone first raise too; `scopes` with the
realms split, then `flow-charts`, is also monotone (two landings) if one is too big to read.

Lanes and rounds: no new lane. C3 carries LL (it already knows these folders), so round 1 is C1, C2, C4 then C3
landing C3 and LL; round 2 (M1-M4, or the review's periphery lane) starts on a tree where LL has landed, so no two
lanes edit `workspaces/manage/`, `serve/rpc/serve_rpc/` import lines or the `order:` list at once.

What each landing owes Eternia's map (no RPC name or field changes; the `hermes:` field is a list, so an entry names
the kept door and the new one), each time with a fresh copy of `docs/architecture/capability_map/hermes_links.json`:
- **C3**: the `agent_runtime.workspaces` entry with `runtime.persona.instance.slots.set` / `.show` adds
  `agent_runtime.agents`.
- **LL**: the four `agent_runtime.realms` entries (`runtime.realm.list`, `get`, `archive`, `create`, `set_default`,
  `unarchive`, `use` add `agent_runtime.scopes`; `sync.*`, `agents.show`, `agents.set`, `adopt`, `revoked`,
  `agent_rekeys.resolve` stay `agent_runtime.realms`, whose `realm_request` hands them to realm-sync), the four `agent_runtime.workspaces`
  entries (`runtime.workspace.get`, `list`, `create`, `archive`, `delete`, `move_realm`, `rename`, `slots.show` ->
  `scopes`), and the `agent_runtime.board` entry (`runtime.flow.*` -> `flow-charts`). The fork map's `calls:` and
  `commands:` owners move the same way in the landing.
- **L1**: nothing for this scope (`git_host_account` serves no call of its own).

## Repointing (combined with end-state-target-map-2026-12-20; the ruled test rule: tests may import inner modules)

| what | end-state-target-map-2026-12-20 alone | end-state-target-map-2026-12-20 + this map | this map adds |
|---|---:|---:|---:|
| production import lines | 2,457 (2,158 in moving files) | 2,887 (2,462 in moving files) | **430** (304 in moving files, 126 in files that stay) |
| test import lines | 2,093 in 686 files | 2,469 in 787 files | **376** |
| dotted-path strings in tests naming a moved module | 210 | 230 | 20 |

Most of the 430 are the 48 realm-sync and realm-families files' own absolute imports of one another, which name the
old `realms.sync...` path.

Risks the lanes carry: the receipts logger name (kept as a string, above); the `sync_repo._review_checkout`
ContextVar moves whole into `realm_clone.py` and `realm_sync/preview.py` imports it from there (one object);
`board/__init__.py`, `realms/__init__.py`, `workspaces/__init__.py` and `agents/__init__.py` lazy tables name the
moved modules by dotted string (each door's table is rewritten in the landing that moves its names);
`realms/sync/__init__.py` and `realms/sync/realm_sync/__init__.py` become the realm-families and realm-sync doors;
`scopes/__init__.py` and `flow_charts/__init__.py` are new doors.

## Owner questions

1. **Approve by name the two parts that leave their slot: `scopes` (after `work-runs`) and `board` (after `agents`,
   with `flow-charts` keeping board's slot).** scopes legalises 11 sites, board 1; neither refuses any. The
   alternative for board is to keep it whole in its slot and have serve-process register a session-to-persona
   resolver at start-up: a code cut and a ServeScope slot for a best-effort card label. Recommendation: approve
   both. Follows "A split's parts keep their parent's slot" (b).
2. **Split realms in three (realm-families 6.8k, realm-sync 7.3k, realms 5.5k), with the action half keeping the
   id `realms` and its folder.** By outside import lines the action half leads (19 / 16 / 15); by import sites the
   families do (23 / 20 / 19). Two parts would leave a 14.1k realm-sync at the ceiling. Recommendation: three parts,
   ids by import lines. Follows "A split's parts keep their parent's slot" (a) (all three sit in realms' slot).
3. **Put the realm nouns the lower features read into realm-kit** (realm-sync paths, admission, the clone paths,
   the sync-state and baseline reads, the re-key journal read, `git_remote_adopt`) rather than a new
   `realm-records` feature. Recommendation: realm-kit, whose door already promises "the nouns other features read,
   never a sync verb"; it ends at 5.7k. Follows "No tangle between features or inside one" (a helper moves down
   instead of the order changing).
4. **Accept the changes to end-state-target-map-2026-12-20** listed above: `receipts` to observability in C2 (one hand-in fewer),
   `replicate` straight to realm-families, `skill_repoint` to realms, agent_tree and the slot assignment into agents
   (agents at 14.0k), C1's lower sites moved into C3. Recommendation: accept. Follows "Move-only commits" and "No
   re-export shims".
5. **Accept LL as one landing of 61 files that adds four features and moves board's slot, carried by lane C3 right
   after wave 0** (or folded into the review's landing A). Recommendation: accept; the landing sequence stays
   monotone either way. Follows "Order and upward edges from the map"; the one deviation is a combined landing
   (smaller cuts raise sideways pairs).

## How it was checked (scripts in `(a scratch simulator, not kept)`)

`tl_edges.py` (door-resolved edges, lines, docstrings and relative imports on `5d7153ef10`), `tl_sim.py`
(end-state-target-map-2026-12-20's `tm_sim.py` with end-state-target-map-2026-12-20's end state as the base and split support), `tl_base.py` (end-state-target-map-2026-12-20's
end state: 0 / 0 / 0 / 0), `tl_nolow.py` (without the 35 cuts: exactly 35 sites against), `tl_lower.py` (this
design), `tl_ablate.py` (each move, split and cut removed alone: all needed for 0 except `git_remote_adopt`, a by-job
move, and `replicate`'s path), `tl_counts.py` (repoints, doors, old-door importer split), `tl_wave.py` + `tl_seq.py`
(intermediate states with the cheapest order per state; the landing tables), `tl_today.py` (the gate's baseline),
`tl_appendix.py` (the table below).

## Appendix: every production .py file in scope

One row per file: its job in its own docstring's words, its final feature and path, and what happens to it.
243 files: 67 move, 176 stay, 6 of them split.

| file today (agent_runtime/ dropped) | lines | its one job (module docstring, first sentence) | final feature | final path (blank: stays) | action |
|---|---:|---|---|---|---|
| `agents/identity/persona_assignments/replicate.py` | 323 | The realm-sync replication door onto the roster | realm-families | `realm_families/persona_instance_sync/replicate.py` | moves (end-state-target-map-2026-12-20 sent it to realms/sync/persona_instance_sync/) |
| `agents/identity/skill_repoint.py` | 39 | When a skill moves, every agent that pointed at it follows | realms | `realms/membership/skill_repoint.py` | moves |
| `board/__init__.py` | 136 | The Mission Board's cards, their order and the board tool agents use, and the agent flow charts you draw, read back whole | board |  | stays |
| `board/adopt.py` | 240 | The realm-pull arms on the board store | board |  | stays |
| `board/card_mechanics.py` | 241 | The two mechanisms every card write consults under the board lock | board |  | stays |
| `board/defaults.py` | 114 | Pure helpers for the Mission Board domain | board |  | stays |
| `board/files.py` | 179 | The board on disk: the two writers (`_write_board`, `_write_card`), where a card is (active / archived / conflict), the per-directory scans, the conflict guard, and the locked archive step (`arch | board |  | stays |
| `board/flow_graph.py` | 695 | Operator flow-graph documents — the authored agent map, ingested WHOLE | flow-charts | `flow_charts/flow_graph.py` | moves; cut (hand-in): PersonaInstanceStore -> `agents/identity/persona_assignments/store.py` |
| `board/flow_graph_reads.py` | 104 | The saved flow charts as Eternia reads them back | flow-charts | `flow_charts/flow_graph_reads.py` | moves |
| `board/locations.py` | 79 | Where the board store keeps its files under the store root | board |  | stays |
| `board/models.py` | 121 | The board's vocabulary and bounds (a vocabulary/bounds module — floor-exempt) | board |  | stays |
| `board/order.py` | 98 | Fractional order-key math for board cards — a pure, unit-tested seam | board |  | stays |
| `board/rows.py` | 131 | The board's CLI row projections — re-keys of the frame's own builders (`summary`) | board |  | stays |
| `board/store.py` | 490 | `BoardStore` — the single write chokepoint for the Mission Board domain | board |  | stays |
| `board/summary.py` | 309 | The boards as Eternia reads them | board |  | stays |
| `chat_turn/engine/default_scope.py` | 193 | The install's default scope | workspaces | `workspaces/manage/default_scope.py` | moves |
| `console/__init__.py` | 68 | The Mission Control runtime strip, draft suggestions and one-shot text summaries | console |  | stays |
| `console/drafts/__init__.py` | 18 | Optional Console draft suggestions; no persona execution or send authority | console |  | stays |
| `console/drafts/notifications.py` | 44 | Bounded, coalesced delivery off the foreground turn and settings writers. | console |  | stays |
| `console/drafts/plugin_llm.py` | 56 | The harness plugin's context per Hermes home | console |  | stays |
| `console/drafts/service.py` | 483 | Serve-owned suggestion lifecycle | console |  | stays; cut (hand-in): validate_operator_conversation -> `chats/console/operator_conversation.py` |
| `console/drafts/settings.py` | 131 | Head-scoped suggestion policy; config.yaml remains the only preference store. | console |  | stays |
| `console/drafts/store.py` | 159 | Bounded derived payloads and durable attempt receipts, never chat history. | console |  | stays |
| `console/drafts/text_summary.py` | 226 | One-shot text summaries through the user's own model (`runtime.text.summarize`) | console |  | stays |
| `console/drafts/turn_captures.py` | 84 | The finished persona-chat turn a Console draft is predicted from, on upstream's next-prompt request | console |  | stays |
| `console/hud/__init__.py` | 93 | Runtime situational HUD — the single projection the operator's Mission Control runtime HUD strip and the agent's chat turn both render, so operator and agent reason from the identical picture ("parity | console |  | stays |
| `console/hud/ambient.py` | 163 | The chat-side wrappers that do the I/O, then call the pure resolvers | console |  | stays |
| `console/hud/capability.py` | 345 | This lane's capability account — what the cost policy DROPPED, what the envelope REFUSES | console |  | stays |
| `console/hud/capability_account.py` | 101 | The chat-side capability account | console |  | stays |
| `console/hud/fields.py` | 155 | Which lane a HUD key rides — the ONE declaration, and what derives from it | console |  | stays |
| `console/hud/hud.py` | 479 | The situational HUD itself | console |  | stays |
| `mcp/__init__.py` | 75 | Which MCP servers an agent's run may use, their templates and environment | mcp |  | stays |
| `mcp/admission/__init__.py` | 175 | Selective, declared, per-run MCP admission for harness-lane persona runs | mcp |  | stays |
| `mcp/admission/call_budget.py` | 224 | Meters every registered tool of an admitted server against the run's call budget, read from the resident scope's slot at dispatch; a tool that cannot be metered is removed. | mcp |  | stays |
| `mcp/admission/outcomes.py` | 427 | The typed outcomes and the one line that renders them | mcp |  | stays |
| `mcp/admission/registration.py` | 385 | Admits a run's servers (invariants 4 and 6) | mcp |  | stays |
| `mcp/admission/release.py` | 207 | Ends an admitted scope | mcp |  | stays |
| `mcp/admission/resident.py` | 307 | The resident registry scope | mcp |  | stays |
| `mcp/admission/resolve.py` | 555 | Resolution, pure — zero spawns (invariants 2-3) | mcp |  | stays |
| `mcp/admission/transport.py` | 285 | The process's warm transports, behind the door | mcp |  | stays |
| `mcp/declarations.py` | 103 | The MCP servers a persona declares | mcp |  | stays |
| `mcp/environment.py` | 112 | Downstream MCP machine-root and transient environment overlays, and the distribution switches that say whether this Hermes runs the MCP client at all and may start stdio servers. | mcp |  | stays |
| `mcp/guardrail_names.py` | 40 | The filesystem MCP read tools, spelled as the registry spells them, in the guardrail's idempotent set | mcp |  | stays |
| `mcp/lane.py` | 320 | Entry-point lane identity + typed accounting for MCP a lane never registers | mcp |  | stays |
| `mcp/server_templates.py` | 336 | Canonical MCP server templates, and the readiness scope that validates configured blocks | mcp |  | stays |
| `mcp/vocabulary.py` | 340 | The admission vocabulary | mcp |  | stays |
| `office/__init__.py` | 155 | Where each agent sits on the office floor and its surfaces, workspace levels and maps, and the prefabs you save | office |  | stays |
| `office/actor_writes.py` | 579 | The actor write lane: upsert (`ActorUpsert`: refuse, fence, decide, write, emit), remove (archive-never-delete), and restore | office |  | stays |
| `office/adoption.py` | 189 | Realm-sync adoption: take a peer's surface (the archived ledger is a union, never the peer's wholesale) and a peer's actor, the tombstone fence excepted (see `adopt_remote_actor`) | office |  | stays |
| `office/archive.py` | 387 | Archival: orphaned surfaces, the actors of a retired instance, the replay read of which keys a retire archived, and the one lock-held actor archive | office |  | stays; cut (hand-in): request_actor -> `agents/identity/request_actor.py` |
| `office/changes.py` | 50 | Who hears that a workspace's office moved | office |  | stays |
| `office/conflicts.py` | 324 | Sync conflicts on office actors | office |  | stays |
| `office/defaults.py` | 255 | Pure helpers for the Mission Office domain | office |  | stays |
| `office/files.py` | 162 | The office store's file helpers — the ONE place a surface, a live actor or an archived actor is written to disk (conflict sidecars go through `agent_runtime.store.conflicts`) — and `read_actor_dir` | office |  | stays |
| `office/guards.py` | 70 | The tombstone (archived-actor) fence for a local write | office |  | stays |
| `office/layout_policy.py` | 320 | Where a placement goes when nobody pointed at the floor | office |  | stays |
| `office/locations.py` | 148 | Where the office store keeps its files under the store root | office |  | stays |
| `office/models.py` | 406 | The office store's value types and caps | office |  | stays |
| `office/noop.py` | 57 | The office no-op rule | office |  | stays |
| `office/normalize.py` | 183 | Write-time normalization of office payloads | office |  | stays |
| `office/prefabs.py` | 289 | USER PREFABS -- a profile's shelf of saved group fragments, stored verbatim | office |  | stays |
| `office/projection.py` | 106 | The office surface's one projection | office |  | stays |
| `office/store.py` | 221 | OfficeStore — the single write chokepoint for the Mission Office domain | office |  | stays |
| `office/surface_writes.py` | 233 | Surface writes: ensure (create-if-missing, refusing an unresolvable workspace), the lock-held creation half, and the surface update | office |  | stays |
| `realm_kit/__init__.py` | 201 | The pieces realm sync is built from | realm-kit |  | stays |
| `realm_kit/document_family.py` | 594 | The WHOLE-DOCUMENT realm-sync family — one class, a descriptor per family | realm-kit |  | stays |
| `realm_kit/families.py` | 392 | Which sync family a published path belongs to, and where the generic pull may write it | realm-kit |  | stays |
| `realm_kit/git_authorization.py` | 67 | Who may sync a realm: `_authorize` decides a realm + action, `may_publish` names its publish question. | realm-kit |  | stays |
| `realm_kit/git_binary.py` | 341 | The git program's answers to the realm-sync port (`git_port.SyncGit`) | realm-kit |  | stays |
| `realm_kit/git_dulwich.py` | 30 | The pure-Python git's answers to the realm-sync port (`git_port.SyncGit`), for a device with no git program | realm-kit |  | stays |
| `realm_kit/git_dulwich_history.py` | 120 | The phone git's history | realm-kit |  | stays |
| `realm_kit/git_dulwich_local.py` | 382 | The phone git's local steps | realm-kit |  | stays |
| `realm_kit/git_dulwich_merge.py` | 100 | The phone git's merges and checkouts | realm-kit |  | stays |
| `realm_kit/git_dulwich_remote.py` | 258 | The phone git's network steps | realm-kit |  | stays |
| `realm_kit/git_dulwich_words.py` | 42 | The phone git's shared words | realm-kit |  | stays |
| `realm_kit/git_dulwich_worktree.py` | 97 | The phone git's working-tree helpers | realm-kit |  | stays |
| `realm_kit/git_plumbing.py` | 220 | Realm sync's git plumbing | realm-kit |  | stays |
| `realm_kit/git_port.py` | 205 | The named git steps realm sync asks for | realm-kit |  | stays |
| `realm_kit/git_program.py` | 150 | The git program under realm sync, and the step words both backends share | realm-kit |  | stays |
| `realm_kit/git_redaction.py` | 34 | What realm sync's git output may say | realm-kit |  | stays |
| `realm_kit/guards.py` | 90 | Install-local comparison keys and reviewed sync inputs | realm-kit |  | stays |
| `realm_kit/host_refusal.py` | 144 | A push, fetch or clone the git HOST refused for its authorization | realm-kit |  | stays |
| `realm_kit/locations.py` | 42 | Where realm sync's tree sits under the store root | realm-kit |  | stays |
| `realm_kit/merge_theirs.py` | 173 | Two members published at once | realm-kit |  | stays |
| `realm_kit/models.py` | 197 | Realm sync's value types and the constants every other module reads | realm-kit |  | stays |
| `realm_kit/path_diff.py` | 95 | One changed path's diff, as both git backends answer it | realm-kit |  | stays |
| `realm_kit/realm_held.py` | 87 | Who archived each key of a resurrection-guard ledger | realm-kit |  | stays |
| `realm_kit/realm_membership.py` | 410 | Stage 43 — backend-authoritative realm sync membership + credential intake | realm-kit |  | stays |
| `realm_kit/review_pin.py` | 42 | The reviewed tips a realm operation runs against, and the fetch check every git backend makes against them | realm-kit |  | stays |
| `realm_kit/revocation.py` | 236 | A realm this install lost access to — the durable local mark | realm-kit |  | stays |
| `realms/__init__.py` | 243 | Keeps a realm's shared copy in step across your machines | realms |  | stays |
| `realms/locations.py` | 274 | Where realm sync keeps its files under the store root | realm-kit | `realm_kit/realm_locations.py` | moves |
| `realms/membership/__init__.py` | 21 | The membership part of the realms feature | realms |  | stays |
| `realms/membership/default_realm.py` | 75 | The account's default realm | scopes | `scopes/default_realm.py` | moves |
| `realms/membership/realm_adopt.py` | 221 | Adopting the realms the backend grants you | realms |  | stays |
| `realms/membership/realm_leave.py` | 148 | A realm whose server you left, or were removed from, becomes a local realm (RT-LEFT-SERVER-REALM-STAYS-LISTED) | realms |  | stays |
| `realms/membership/realm_manage.py` | 148 | Putting a realm away and bringing it back — ONE implementation per verb, two doors each (RT-REALM-ARCHIVE-RESTORE) | scopes | `scopes/realm_manage.py` | moves |
| `realms/membership/realm_params.py` | 30 | The keys each reviewed realm request honours | realms |  | stays |
| `realms/membership/realm_selection.py` | 108 | Selection uses Identity's definition targets | realms |  | stays |
| `realms/membership/realm_sharing.py` | 69 | Authorize and review the full install-wide consequences of sharing a skill. | realms |  | stays |
| `realms/membership/realm_verbs.py` | 340 | Realm domain operations and native envelopes | realms |  | stays |
| `realms/membership/requests.py` | 185 | The reviewed realm operations, shared by local and served requests. | realms |  | stays |
| `realms/publishing/__init__.py` | 8 | The publishing part of the realms feature | realms |  | stays |
| `realms/publishing/realm_publishing/__init__.py` | 26 | Realm publishing — a realm puts a ready-made folder on the web (RT-REALM-PUBLISHING-PUSHES-A-FOLDER) | realms |  | stays |
| `realms/publishing/realm_publishing/push.py` | 435 | `publish_folder` — push a ready-made folder, as it is, to a realm's publishing repository | realms |  | stays |
| `realms/realm_scope.py` | 121 | Authenticated route assertions shared by Realms operations | realm-sync | `realm_sync/realm_scope.py` | moves |
| `realms/rekey/__init__.py` | 14 | The rekey part of the realms feature | realms |  | stays |
| `realms/rekey/realm_rekey.py` | 485 | The one owned re-key of a realm that turned local (RT-REKEY-ONE-OWNED-OPERATION) | realms |  | stays |
| `realms/rekey/realm_rekey_agents.py` | 125 | The agents' half of a realm re-key (RT-REKEY-LOCAL-COPY-GETS-NEW-AGENTS) | realms |  | stays |
| `realms/rekey/realm_rekey_git.py` | 129 | The git half of a realm re-key | realms |  | stays |
| `realms/rekey/realm_rekey_journal.py` | 327 | The realm re-key's journal, read side (`realm_rekey/<old realm id>.json`) | realms |  | stays; split: RekeyState, rekey_journal_path, read_rekey_journal, rekeyed_from go to realm-kit (`realm_kit/rekey_journal.py`, new file, ~30 lines) |
| `realms/rekey/realm_rekey_outside.py` | 143 | The places a realm re-key reaches that are not JSON under the store root (RT-REKEY-PLACES-OUTSIDE-THE-JSON-STORE) | realms |  | stays |
| `realms/rekey/realm_rekey_text.py` | 41 | How a realm re-key rewrites text | realms |  | stays |
| `realms/rekey/realm_rekey_triggers.py` | 306 | When an owed realm re-key runs, and what makes it wait (RT-REKEY-RUNS-WHEN-IDLE-AND-AT-START) | realms |  | stays |
| `realms/revert/__init__.py` | 13 | The revert part of the realms feature | realms |  | stays |
| `realms/revert/realm_revert.py` | 452 | Per-item revert-to-upstream for realm store drift — the second exit from "unpublished changes" (`hermes harness realm sync revert`) | realms |  | stays |
| `realms/revert/realm_revert_decision.py` | 135 | The revert's words and its per-row record | realms |  | stays |
| `realms/revert/realm_revert_families.py` | 424 | The revert's per-family arms | realms |  | stays |
| `realms/revert/realm_revert_level.py` | 88 | The workspace LEVEL family's revert arm — its row in `realm_revert_families.FAMILY_ARMS` | realms |  | stays |
| `realms/revert/realm_revert_version.py` | 333 | `hermes harness realm sync revert <realm> --to <sha>` — restore the local store to one PUBLISHED VERSION of the realm (H3) | realms |  | stays |
| `realms/revert/realm_revert_writes.py` | 416 | The store writes one decided realm revert makes, and the hash it realigns to | realms |  | stays |
| `realms/sync/__init__.py` | 21 | The sync part of the realms feature | realm-families | `realm_families/__init__.py` | moves; becomes the realm-families door |
| `realms/sync/baseline_holds.py` | 33 | The HELD rule of a sync baseline | realm-families | `realm_families/baseline_holds.py` | moves |
| `realms/sync/board_sync.py` | 375 | Realm-sync for the Mission Board | realm-families | `realm_families/board_sync.py` | moves; split: read_board_baseline go to realm-kit (`realm_kit/sync_state.py`, new file, ~2 lines) |
| `realms/sync/flow_graph_sync.py` | 702 | The operator's CANVAS as a realm-syncable projection — the fourth family | realm-families | `realm_families/flow_graph_sync.py` | moves |
| `realms/sync/level_sync.py` | 314 | A workspace's LEVEL as a realm-syncable family — the fifth one | realm-families | `realm_families/level_sync.py` | moves |
| `realms/sync/map_sync.py` | 404 | The MAP CATALOGUE as a realm-syncable family — the level family's sibling | realm-families | `realm_families/map_sync.py` | moves |
| `realms/sync/office_sync.py` | 718 | Realm-sync for the Mission Office | realm-families | `realm_families/office_sync.py` | moves |
| `realms/sync/persona_config_local.py` | 49 | This machine's persona config reads for realm sync | realm-families | `realm_families/persona_config_local.py` | moves |
| `realms/sync/persona_config_projection.py` | 484 | Portable persona-definition projection for realm sync | realm-families | `realm_families/persona_config_projection.py` | moves |
| `realms/sync/persona_config_pull.py` | 503 | The persona-definition pull for realm sync | realm-families | `realm_families/persona_config_pull.py` | moves |
| `realms/sync/persona_instance_sync/__init__.py` | 116 | Portable persona-INSTANCE projection for realm sync — the record split | realm-families | `realm_families/persona_instance_sync/__init__.py` | moves |
| `realms/sync/persona_instance_sync/contract.py` | 344 | The persona-instance sync contract | realm-families | `realm_families/persona_instance_sync/contract.py` | moves |
| `realms/sync/persona_instance_sync/projection.py` | 450 | The two pure halves: the publish projection (+ its hash) and the pull admission door | realm-families | `realm_families/persona_instance_sync/projection.py` | moves |
| `realms/sync/persona_instance_sync/pull.py` | 632 | `apply_persona_instance_pull` — the mint door — and its per-row helpers | realm-families | `realm_families/persona_instance_sync/pull.py` | moves |
| `realms/sync/persona_instance_sync/sidecars.py` | 194 | The never-synced files | realm-families | `realm_families/persona_instance_sync/sidecars.py` | moves |
| `realms/sync/profile_artifact_sync.py` | 551 | Merge-on-pull for the per-profile FILE artifacts a persona carries | realm-families | `realm_families/profile_artifact_sync.py` | moves |
| `realms/sync/realm_sync/__init__.py` | 205 | Realm sync — the package map (program rule 16) | realm-sync | `realm_sync/__init__.py` | moves; becomes the realm-sync door |
| `realms/sync/realm_sync/adoption.py` | 72 | Whether this machine's STORE has adopted what its realm sync clone holds | realm-sync | `realm_sync/adoption.py` | moves |
| `realms/sync/realm_sync/artifacts.py` | 600 | What a realm publishes | realm-sync | `realm_sync/artifacts.py` | moves |
| `realms/sync/realm_sync/drift.py` | 509 | Local store drift against the never-synced baselines, itemized per row | realm-sync | `realm_sync/drift.py` | moves |
| `realms/sync/realm_sync/drift_counts.py` | 241 | The per-family drift counts the status envelope carries, each DERIVED from the drift rows. | realm-sync | `realm_sync/drift_counts.py` | moves |
| `realms/sync/realm_sync/drift_items.py` | 159 | The drift vocabulary and the drifted-row shape | realm-sync | `realm_sync/drift_items.py` | moves |
| `realms/sync/realm_sync/history.py` | 221 | `realm sync history` — the realm's published versions, read from the local clone (H1) | realm-sync | `realm_sync/history.py` | moves |
| `realms/sync/realm_sync/holds.py` | 169 | Compare the actual parked, local, team and baseline values before settling one live conflict. | realm-sync | `realm_sync/holds.py` | moves |
| `realms/sync/realm_sync/journal.py` | 43 | Private preimages for a locked multi-file change | realm-sync | `realm_sync/journal.py` | moves |
| `realms/sync/realm_sync/ledgers.py` | 282 | The resurrection-guard ledgers | realm-sync | `realm_sync/ledgers.py` | moves |
| `realms/sync/realm_sync/lens_recipe_drift.py` | 110 | The shared LENS RECIPE family's drift rows and its revert arm (row `RT-LENS-RECIPE-DRIFT-ARM`) | realm-sync | `realm_sync/lens_recipe_drift.py` | moves |
| `realms/sync/realm_sync/level_drift.py` | 75 | The workspace LEVEL family's half of the store-drift walk, and its counts | realm-sync | `realm_sync/level_drift.py` | moves |
| `realms/sync/realm_sync/persona_artifacts.py` | 465 | The persona-shaped artifacts | realm-sync | `realm_sync/persona_artifacts.py` | moves |
| `realms/sync/realm_sync/preview.py` | 69 | Run Git previews in a private copy | realm-sync | `realm_sync/preview.py` | moves |
| `realms/sync/realm_sync/publish.py` | 734 | `publish_realm_sync` | realm-sync | `realm_sync/publish.py` | moves |
| `realms/sync/realm_sync/publish_keep.py` | 152 | Which board and office documents a publish writes from the store, and which keep the team copy's bytes | realm-sync | `realm_sync/publish_keep.py` | moves |
| `realms/sync/realm_sync/publish_scans.py` | 329 | One pass per store family over what this realm publishes | realm-sync | `realm_sync/publish_scans.py` | moves |
| `realms/sync/realm_sync/pull.py` | 416 | `pull_realm_sync`: overwrite the generic families, then run every applier in order | realm-sync | `realm_sync/pull.py` | moves |
| `realms/sync/realm_sync/pull_accounting.py` | 138 | What a pull reports and the ledger it settles last | realm-sync | `realm_sync/pull_accounting.py` | moves |
| `realms/sync/realm_sync/pull_overwrite.py` | 218 | A pull's generic overwrite | realm-sync | `realm_sync/pull_overwrite.py` | moves |
| `realms/sync/realm_sync/pull_receipt.py` | 114 | One install-private last-taken pull, independent of status cache and clone lifecycle. | realm-sync | `realm_sync/pull_receipt.py` | moves |
| `realms/sync/realm_sync/record_merge.py` | 388 | The WORKSPACE and REALM records' pull | realm-sync | `realm_sync/record_merge.py` | moves |
| `realms/sync/realm_sync/remote.py` | 73 | `harness realm sync remote set/clear` | realm-sync | `realm_sync/remote.py` | moves |
| `realms/sync/realm_sync/secret_scan.py` | 48 | The secret scan both sync verbs run | realm-sync | `realm_sync/secret_scan.py` | moves |
| `realms/sync/realm_sync/settle.py` | 104 | Taking the team's copy settles every baseline it touched | realm-sync | `realm_sync/settle.py` | moves |
| `realms/sync/realm_sync/sidecar.py` | 306 | The files the sync verbs leave behind | realm-sync | `realm_sync/sidecar.py` | moves; split: realm_sync_sidecar_path, read_realm_sync_sidecar go to realm-kit (`realm_kit/sync_state.py`, new file, ~43 lines) |
| `realms/sync/realm_sync/status.py` | 496 | `realm_sync_status` | realm-sync | `realm_sync/status.py` | moves |
| `realms/sync/realm_sync/sync_repo.py` | 376 | The realm's sync repository on this machine | realm-sync | `realm_sync/sync_repo.py` | moves; split: sync_repo_path, _realm_subtree, realm_skills_dir, realm_has_clone, is_skill_folder_junk, _review_checkout go to realm-kit (`realm_kit/realm_clone.py`, new file, ~34 lines) |
| `realms/sync/realm_sync/workspace_changes.py` | 147 | What this machine's next publish does to the realm's WORKSPACES, for the status read | realm-sync | `realm_sync/workspace_changes.py` | moves |
| `realms/sync/sync_admission.py` | 341 | The ONE per-entity admission guard for realm-sync pull appliers | realm-kit | `realm_kit/sync_admission.py` | moves |
| `realms/sync/workspace_slots_sync.py` | 540 | The WORKSPACE_SLOTS realm-sync family | realm-families | `realm_families/workspace_slots_sync.py` | moves |
| `skills/__init__.py` | 188 | Skills for every agent | skills |  | stays |
| `skills/activity.py` | 60 | Evidence of skill loads, never a claim about the model's ongoing reasoning. | skills |  | stays |
| `skills/content_hash.py` | 148 | The content hash of a skill package (install receipts and the resolver compare its bytes; a realm version restore compares its content, line endings aside), and the files it covers. | skills |  | stays |
| `skills/external_links.py` | 282 | Link the shared canonical skills into external agent harnesses | skills |  | stays |
| `skills/freshness.py` | 122 | Is the live copy of a skill older than the source that ships it? (RT-SKILL-FRESHNESS-CHECK) An agent running a stale manual should be told so | skills |  | stays |
| `skills/frontmatter.py` | 76 | A `SKILL.md` manifest's parsed frontmatter, memoized by the file's mtime and kept across processes, and the one coherent read per manifest a request's preparation takes (:class:`SkillPreparationEpoc | skills |  | stays |
| `skills/inspection.py` | 112 | Read-only skill facts | skills |  | stays |
| `skills/install.py` | 531 | (no docstring; from its name: install) | skills |  | stays; cut (hand-in): ensure_persisted_personas -> `agents/identity/roster.py` |
| `skills/inventory.py` | 208 | Typed, machine-readable snapshot of the shared skills substrate — the contract the Launcher's Skills console consumes instead of scraping the human `hermes skills list` table (which has no `--json` | skills |  | stays; cut (hand-in): ensure_persisted_personas -> `agents/identity/roster.py` |
| `skills/pointers.py` | 207 | Which folder a skill pointer names, and the skill it resolves to there | skills |  | stays |
| `skills/policy.py` | 164 | Where a skill comes from and whether it may load here | skills |  | stays |
| `skills/prompt_index.py` | 15 | Read the rendered skills index without resolving packages or consulting the store. | skills |  | stays |
| `skills/publishability.py` | 550 | Can a skill leave this machine for a realm? The one share check, and every resolvable package's row saying so | skills |  | stays |
| `skills/queued.py` | 153 | (no docstring; from its name: queued) | skills |  | stays |
| `skills/refusals.py` | 30 | The one refusal this feature's writes and realm-folder reads raise, with its reasons (models only). | skills |  | stays |
| `skills/resolution.py` | 215 | Which file backs a skill name | skills |  | stays |
| `skills/review_changes.py` | 344 | Which chat and turn a background-review skill change came from, and a skill's change history (RT-SKILL-CHANGE-RECORD) | skills |  | stays |
| `skills/review_gate.py` | 113 | The background review never writes a SHARED skill directly (RT-REVIEW-SHARED-SKILL-GATE) | skills |  | stays |
| `skills/review_pending.py` | 150 | The owner's door onto staged skill writes, across every profile of the namespace (RT-REVIEW-STAGED-SKILL-DOOR) | skills |  | stays |
| `skills/review_prompts.py` | 165 | The harness agents' background skill-review prompts (RT-REVIEW-WRITE-BIAS-UPSTREAM, RT-CURATOR-COST-FROM-TURN-RECORD) | skills |  | stays |
| `skills/review_words.py` | 88 | The words the skill review modules share, below all three | skills |  | stays |
| `skills/root_freshness.py` | 181 | h-warm-phases: a warm chat turn reads its skill roots from the process registry and re-walks them after `request_sent` (2026-10-06) | skills |  | stays |
| `skills/root_registry.py` | 314 | Which `SKILL.md` manifests and legacy markdown files one physical skill root holds, under which aliases, kept per root for the process and rebuilt only when the root's markdown changed. | skills |  | stays |
| `skills/scan.py` | 72 | One directory listing with its stats, a path's resolved form, and the skill packages directly under a root | skills |  | stays |
| `skills/search.py` | 207 | Downstream compact skill search over installed skills and the existing hub. | skills |  | stays |
| `skills/selection.py` | 57 | The persona prompt's chosen packages and one line for discovering the rest. | skills |  | stays |
| `skills/share.py` | 192 | A realm's folder skills | realms | `realms/membership/skill_share.py` | moves |
| `skills/view_result.py` | 136 | The harness's `skill_view` result, applied through upstream's `transform_tool_result` hook | skills |  | stays |
| `skills/workspace.py` | 117 | A workspace's own skills, each a pointer to where it lives | skills |  | stays |
| `workspaces/__init__.py` | 260 | Creates and manages workspaces | workspaces |  | stays |
| `workspaces/access.py` | 402 | Who may read or change a workspace or a realm | workspaces |  | stays |
| `workspaces/announcements.py` | 21 | The workspace writes that keep no event of their own, announced to the store listeners (`store.announce_store_change`) so a feature above this one hears them without being called | workspaces |  | stays |
| `workspaces/locations.py` | 39 | Where the workspaces feature keeps its files under the store root | workspaces |  | stays |
| `workspaces/manage/__init__.py` | 15 | Making and managing workspaces | workspaces |  | stays |
| `workspaces/manage/scope_activation.py` | 426 | Parking the two scope pointers — ONE implementation, two doors | scopes | `scopes/scope_activation.py` | moves |
| `workspaces/manage/workspace_categories.py` | 306 | The workspace's content | workspaces |  | stays; cut (listener): ChatHome -> `chats/workspace_shared/workspace_chat_export.py`; cut (listener): drop_chats -> `chats/workspace_shared/workspace_chat_fold.py` |
| `workspaces/manage/workspace_create.py` | 349 | Workspace creation — ONE implementation, two doors | scopes | `scopes/workspace_create.py` | moves |
| `workspaces/manage/workspace_lists.py` | 208 | The workspace and realm lists as Eternia reads them, with the active and default ids | scopes | `scopes/workspace_lists.py` | moves |
| `workspaces/manage/workspace_manage.py` | 461 | Managing a workspace that already exists — ONE implementation per verb, two doors each | scopes | `scopes/workspace_manage.py` | moves |
| `workspaces/manage/workspace_rows.py` | 111 | The workspace and realm wire rows | scopes | `scopes/workspace_rows.py` | moves |
| `workspaces/manage/workspace_scope.py` | 201 | Workspace-scoping authority for the addressable dispatch roster | workspaces |  | stays |
| `workspaces/manage/workspace_template.py` | 202 | Workspace template copy — the create-from-template content lane | scopes | `scopes/workspace_template.py` | moves |
| `workspaces/project_files/__init__.py` | 41 | Project files — hermes' direct reader of a project folder (path (b)) | workspaces |  | stays |
| `workspaces/project_files/agent_tree.py` | 208 | An agent's files as ONE confined tree | agents | `agents/profiles/agent_tree.py` | moves |
| `workspaces/project_files/changes.py` | 105 | `status` and `diff` on a project folder that is a git root (the spec's git verbs) | workspaces |  | stays |
| `workspaces/project_files/fallback_match.py` | 78 | The second engine for a phone's regex search | workspaces |  | stays |
| `workspaces/project_files/ignore.py` | 87 | What a walk (`tree`, `grep`) skips | workspaces |  | stays |
| `workspaces/project_files/native_match.py` | 269 | ripgrep's matcher, loaded in process | workspaces |  | stays |
| `workspaces/project_files/paths.py` | 50 | The root-relative path grammar of a project folder (the spec's `path_grammar`). | workspaces |  | stays |
| `workspaces/project_files/patterns.py` | 145 | The verbs' two pattern dialects and a search's deadline, as Eternia's `file_tree_patterns.dart` | workspaces |  | stays |
| `workspaces/project_files/reader.py` | 373 | hermes' direct reader of a project folder | workspaces |  | stays |
| `workspaces/project_files/replies.py` | 116 | The pure halves of the verbs, as Eternia's `file_tree_replies.dart` writes them. | workspaces |  | stays |
| `workspaces/project_files/rules.py` | 46 | The rule spec's values, as hermes' reader uses them | workspaces |  | stays |
| `workspaces/project_files/writer.py` | 194 | The ONE checked write into a project folder | workspaces |  | stays |
| `workspaces/slots/__init__.py` | 26 | Repository slots: the repositories a workspace declares, how this machine fills them, and which agent works in which | workspaces |  | stays |
| `workspaces/slots/git_host_account.py` | 199 | The GitHub door the default brain's promotion uses (p10-work plan §2.4, stage A1) | work | `work/boards/work_store/git_host_account.py` | moves |
| `workspaces/slots/git_line_endings.py` | 112 | The user's line-ending config, carried into Hermes's config-isolated internal git | workspaces |  | stays |
| `workspaces/slots/git_remote_adopt.py` | 181 | The one door that gives an existing git repository its `origin` (p10-work plan §2.3, stage R0) | realm-kit | `realm_kit/git_remote_adopt.py` | moves |
| `workspaces/slots/persona_slots.py` | 587 | A persona instance's repo-slot ASSIGNMENT, and the context its turns load from it (build plan §3.3) | workspaces |  | stays; split: SlotAssignmentRefused, set_instance_slots, set_instance_recall, show_instance_slots, drop_removed_slots go to agents (`agents/identity/persona_assignments/slot_assignment.py`, new file, ~116 lines) |
| `workspaces/slots/slot_worktrees.py` | 192 | Development workspaces | workspaces |  | stays |
| `workspaces/slots/workspace_slot_clone_home.py` | 222 | The Harness's default clone folder for a slot not set up on this machine (row RT-SLOT-DEFAULT-CLONE-FOLDER) | workspaces |  | stays |
| `workspaces/slots/workspace_slot_declare.py` | 54 | Declaring a workspace's slot set | scopes | `scopes/workspace_slot_declare.py` | moves |
| `workspaces/slots/workspace_slot_env.py` | 189 | This machine's private fill for each repo slot | workspaces |  | stays |
| `workspaces/slots/workspace_slot_fills.py` | 146 | This machine's fill of each slot | workspaces |  | stays |
| `workspaces/slots/workspace_slot_here.py` | 114 | The slot verbs about THIS machine's fill | workspaces |  | stays; split: show go to scopes (`scopes/workspace_slot_show.py`, new file, ~41 lines) |
| `workspaces/slots/workspace_slot_machine.py` | 72 | Which machine a slot report belongs to | workspaces |  | stays |
| `workspaces/slots/workspace_slot_overlay.py` | 208 | The repo-slot ENVIRONMENT overlay — what a command under a bound slot runs with (build plan §3.3) | workspaces |  | stays |
| `workspaces/slots/workspace_slot_recipe.py` | 172 | A slot's READINESS on this machine — the checkout alone — and the credential checks every slot record runs | workspaces |  | stays |
| `workspaces/slots/workspace_slot_recipe_store.py` | 139 | The setup recipe's doors | workspaces |  | stays |
| `workspaces/slots/workspace_slot_repo_recipe.py` | 317 | A repository's own setup recipe | workspaces |  | stays |
| `workspaces/slots/workspace_slot_runs.py` | 106 | This machine's record of the setup runs it started | workspaces |  | stays |
| `workspaces/slots/workspace_slot_setup.py` | 456 | Clone a slot and run an owner's setup step — as VISIBLE background work (row H11) | workspaces |  | stays |
| `workspaces/slots/workspace_slots.py` | 486 | Repo slots — the workspace declares, the machine fills, the agent is assigned (OWNER 2026-10-04) | workspaces |  | stays |
| `workspaces/slots/workspace_slots_probe.py` | 292 | The slot ACCOUNTING: what this machine reports about its own fill of each slot (§3.2) | workspaces |  | stays |
| `tools/board_tool.py` | 188 | Mission Board chat tools — let an agent track follow-up work as board cards | board |  | stays |
