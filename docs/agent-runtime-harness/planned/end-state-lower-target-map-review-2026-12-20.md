# Independent review of `docs/agent-runtime-harness/planned/end-state-lower-target-map-2026-12-20.md` (hermes-agent, read-only)

Lane w1220z-hmmapreview2, 2026-12-20. Measured on `origin/main` `215919f286` (three commits after the map's
`5d7153ef10`; five production files changed, 55 lines, none of them a cut: C1, C2 and C4 had not landed code on
that sha). Nothing committed. The map's simulator was copied to
`(a scratch simulator, not kept)` and the import graph rebuilt on that sha (`tl_edges.py`: 1,779
files, 16,659 sites); new scripts there are `tl_review.py` (the map plus the accepted review changes),
`tl_wave_r.py`, `tl_seq_r.py` and the `v_*.py` variants.

Not checked: the 376 test repoints and 20 dotted strings, the per-file appendix row by row, the ServeScope table,
the Eternia map follow-up list, and the claim that one file cycle is left in the whole fork. Code facts below come
from two read-only helper passes (file:line), not from running anything.

## Summary

| item | verdict | biggest change |
|---|---|---|
| 1 the five owner questions | agree with all five, small changes to 1, 3 and 5 | LL must land before landing A, not after: A alone raises sideways 1,465 -> 1,543 |
| 2 one job each | agree for the four new features; change for `workspaces` | `workspaces/project_files/` is a second job with no import to or from the rest of workspaces |
| 3 fit with the review's changes | fits; 0 / 0 / 0 / 0, no landing rises | the review's "12 foreign word sites" shrink to 2 once `show` is in scopes |
| 4 ceremony | change | C3's cuts and LL as one landing by lane C3; the category listener on the store announce that already exists, no new bus |

## 3. The simulation, re-run (first, because the rest leans on it)

On `215919f286` the map's own designs reproduce exactly:

| design | against | sideways | inner | upward |
|---|---:|---:|---:|---:|
| today (`tl_today`) | 30 / 384 | 102 / 1,605 | 92 / 359 | 0 |
| end-state-target-map-2026-12-20 alone (`tl_base`) | 0 / 0 | 0 / 0 | 0 / 0 | 0 |
| end-state-target-map-2026-12-20 without the lower cuts (`tl_nolow`) | 10 / 35 | 172 / 2,554 | 0 / 0 | 0 |
| end-state-target-map-2026-12-20 + lower (`tl_lower`) | 0 / 0 | 0 / 0 | 0 / 0 | 0 |
| **+ the accepted review changes (`tl_review`)** | **0 / 0** | **0 / 0** | **0 / 0** | **0** |

`tl_review` applies: `chat-warmup` + `chat-open` as one feature (12 files / 3.7k, placed after `agent-lifecycle`);
`chat-turn` split into records (39 / 8.4k, keeps the id) and live turn state (16 / 5.0k, the review's list with
`run_budget` and `turn_token_budget` counted as records); running-work's five word files left in running-work;
`operator-turn` (agent-run) below `turn-engine` (turn-pipeline) with the review's three cuts. Biggest features at
the end: providers 14.5k, agents 14.0k, realm-sync 7.3k; nothing over 15k.

Two things the lower map changes in the review's favour:

- The review said running-work's words staying home needs 12 foreign sites cut. With the lower map in, only **2**
  are left against the order (`chat_tools/flutter_build_guard.py` -> `running/builds/flutter_argv.py`): the
  workspaces site is `workspace_slot_here.show`, which moves to `scopes` above running-work, and the others end
  in features that already sit above it.
- No lower site touches the chat-turn split, the merged starting-a-chat feature or the agent-run slot.

Landings (`tl_seq_r.py`, sites; pairs in the script output fall the same way):

| landing | against | sideways | inner |
|---|---:|---:|---:|
| W0 (all cuts, the lower down-moves) | 332 | 1,465 | 308 |
| LL | 311 | 1,179 | 305 |
| A periphery | 210 | 831 | 253 |
| B serve | 210 | 831 | 253 |
| C chat core | 202 | 640 | 34 |
| D turn engine | 45 | 307 | 3 |
| E chats and characters | 0 | 0 | 0 |

A + LL as one landing gives the same row as A. The map's 14-landing table with LL also reproduces to the digit.

**One order constraint the map does not state.** Because most of the 35 sites are now moves in LL rather than
cuts in wave 0, landing A can no longer go first:

| order tried | result |
|---|---|
| LL, then A | no rise |
| A + LL together | no rise |
| A, then LL | **A rises**: sideways 84 / 1,465 -> 82 / 1,543 |
| LL last (after E) | rises at A, C, D and E (sideways peaks at 2,486) |

So LL lands before or with A. That is what the map proposes; the brief for the periphery lane should say it as a
hard rule.

## 1. The five owner questions

**(1) `scopes` after `work-runs`; `board` after `agents`, `flow-charts` in board's old slot: agree.**

- scopes is imported only from the top: rpc-methods 27 sites, harness-cli 26, realms 1, realm-sync 2. No file
  that stays in workspaces or realms imports any of the ten. It imports workspaces 22, store 24, agents 3,
  office 3, work 4, board 4, realm-kit 4: a composing feature, which is what its slot says.
- The other possible slot fails. scopes above realms, with `default_realm.py` and `realm_manage.py` left in
  realms (two moves fewer), leaves a realm-sync / realms / scopes cycle, 5 sites against (`v_scopes_top`).
- board: `tools/board_tool.py:70-75` reads the instance store only to label a card with the chat's persona, and
  nothing between the two slots imports the cards (0 against after the move). A slot move is one line in the
  order list; the alternative is a resolver hand-in for a label. Agree.
- Small changes: (a) the flow-chart hand-in is bigger than "the functions already take `store=`":
  `chart_access` (`flow_graph.py:526`) builds its own store and has three callers, and neither `ingest_flow_graph`
  caller passes one, so it is about 7 call sites, not 2; still the right fix. (b) the name `scopes` sits beside
  `ServeScope`, `realm_scope.py`, `workspace_scope.py` (which stays in workspaces) and `default_scope.py` (which
  moves into workspaces). A plainer id would save confusion; the code's own word for the pair is "scope", so this
  is a naming call for the owner, not a design change.

**(2) realms in three, the action half keeps the id: agree.**

- The line is in the code and one-way: no family file imports the engine (0 sites); the engine imports the
  families at 83 sites; realms imports both (55 and 42).
- Two parts is also clean (0 / 0 / 0 / 0, `v_twopart`) but leaves realm-sync at 14,054 lines, and it saves no
  repoints (the same files move either way).
- The id: lines 19 / 16 / 15 against sites 20 / 23 / 19 is a near tie, and the review's rule for a near tie
  (fewer file moves) settles it the same way: the action half is the only part whose files already sit at
  `realms/<part>/`, so it stays put (48 files move; any other choice moves more).
- One honesty fix to the job line. realm-families is "each family's projection, pull and baseline", not all of
  how a family travels: the drift walk of six families lives in the engine (`realm_sync/drift.py`), and
  `lens_recipe_drift.py`, `record_merge.py`, `workspace_changes.py`, `level_drift.py`, `publish_keep.py` and
  `persona_artifacts.py` (about 1.3k lines) are per-family code that stays in realm-sync because each registers
  into the engine's tables. A new family will touch both features, as it does today.

**(3) realm nouns into realm-kit, not a new feature: agree.**

- `sync_admission.py` is pure rules (imports only vocabulary, realm-kit and install-roots; no store, no sync
  verb). `realms/locations.py` is path helpers and directory names (imports install-roots and realm-kit only);
  no name clashes with `realm_kit/locations.py`. The four split reads are plain file reads.
- `git_remote_adopt.py`: runs through realm-kit's git port, four of its five importers are in work. Its move is
  by job, not needed for the counts (the map says so). Fine.
- Two small notes: `realm_kit/locations.py`'s docstring says each feature names its own baseline paths beneath
  the root, which stops being true when 26 path names arrive; and the persona-slots split needs
  `_parse_context_files` and `_bound` made public in workspaces (the moving half calls them), and takes
  `_store`, `_slot_instance` and `_drop_where` with it (about 135 lines, not 116). The half that stays does not
  touch the instance store, so the split is real.

**(4) the changes to end-state-target-map-2026-12-20: agree with all.**

- `receipts.py` to observability: 27 lines, one lazy import (install-roots), 18 importing files. Removes a
  hand-in. C2 is already holding that hand-in.
- `replicate.py` straight to realm-families: its five functions are called only from realms files.
- `skill_repoint.py` to realms: it has to go once `skills/share.py` goes, because it imports
  `repointed_skill_list` from that file (leaving it in agents leaves 1 site against, `v_norepoint`).
- `agent_tree.py` and the slot assignment into agents: needed (agent_tree calls `show_instance_slots`). agents
  ends at 14,007 of 15,000 lines; it is the feature to watch.
- C1's lower sites into C3: already how C1 was briefed.
- `git_host_account._connected` to work's owner: follows the file; all five importers are in work.

**(5) LL as one 61-file landing by lane C3: agree, with the order rule above and one fold (item 4).**

## 2. One job each?

| feature | verdict |
|---|---|
| scopes (10 / 2.1k) | one job: making and managing realms and workspaces. `workspace_slot_declare` and the slot `show` are in it for what they reach (worktrees, shared chats), which is the same reason as the other eight |
| flow-charts (2 / 0.8k) | one job, small like `course`; the board door's own docstring names it as a second thing |
| realm-families (18 / 6.8k) | one job, with the narrower job line above |
| realm-sync (30 / 7.3k) | one job (the engine); `realm_scope.py` belongs here because the engine reads it |
| realms (29 / 5.5k) | one job, but its line should not claim create and archive, which are in scopes: "sharing a realm: adopt, leave, share, requests, re-key, revert, publishing" |
| realm-kit (32 / 5.7k) | a kit by design (owner ruled it a feature 12-20); the additions are nouns and rules, no verb |
| board (12 / 2.3k) | one job |
| **workspaces (36 / 6.6k)** | **still two jobs** |

**Change: `workspaces/project_files/` is its own job.** After `agent_tree.py` leaves, its 11 files (1.5k lines,
"hermes' direct reader of a project folder") import nothing from the rest of workspaces and nothing in
workspaces imports them. Their importers are phone (22 sites), rpc-methods (11) and agents (1). As a feature of
its own just below workspaces the end state is still 0 / 0 / 0 / 0 (`v_projfiles`), for 11 more file moves and
about 28 more production repoint sites. Same argument the first review made for chat-turn: name it now and it
moves once, in LL. If the owner prefers fewer features, keep it and say in the workspaces door that it holds two
things.

No feature looks made up to satisfy a count: every new line follows a one-way import direction that is already
in the code.

## 4. Ceremony

- **C3's cuts and LL as one landing.** They are the same lane, the same folders and back to back; C3's five
  down-moves repoint import lines in the realm files that LL then moves. One landing means one map and fixture
  regeneration and one Eternia map follow-up instead of two. Commits stay separate (code cuts, then move-only).
  Landings before owner slices: 3 cut lanes + (C3 + LL) + A + B + C + D + E = 9, the review's number, with no
  147-file landing A.
- **Do not fold LL into A.** It is monotone, but it joins two lanes' work into one 147-file landing for no
  saving over the line above.
- **The category listener needs no new bus.** `workspaces/announcements.py` exists for exactly this (workspace
  writes announced through `store.announce_store_change`), and work already subscribes
  (`work/boards/work_store/brain_paths.py:235`). One event name, one announce in `workspace_categories.py:127`,
  one subscriber in work's shared chats. The map's ServeScope row for a "new category-change bus" can go.
- **Nothing else is cheaper.** Two-part realms saves no repoints. The 430 production repoints are mostly the 48
  realm files' own absolute imports and cannot be avoided short of nesting features inside `realms/`, which is a
  different end state (a feature living in another feature's folder; not checked against the runbook).
- The hand-ins are small: office 1 line and 2 to 5 call sites, console 1 construction site
  (`serve/session.py:364`), skills 3 callers, flow charts about 7.
