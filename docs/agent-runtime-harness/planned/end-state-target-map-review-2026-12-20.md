# Independent review of `docs/agent-runtime-harness/planned/end-state-target-map-2026-12-20.md` (hermes-agent, read-only)

> Superseded where they differ by the queue rows of `TASK-HERMES-EVERY-FEATURE-DOES-ONE-JOB-BEHIND-ONE-DOOR` and the feature map (`docs/agent-runtime-harness/reference/fork-features.yaml`): work-runs, chat-actions and local-models are no longer features, tests are trimmed inside the landing that touches them, the 15k ceiling is dropped, and the whole deletes of `plan-sweep-2026-12-20.md` remove features before they move (note added 2026-12-20 by lane w1220zp-hmqueuefix).

Lane w1220u-hmmapreview, 2026-12-20. Checked against `origin/main` `5d7153ef10` (five commits after the map's
`f90a9e5885`; the only production change is `hermes_cli/harness_parts/serve_verbs.py`, +55 lines, which does not
touch the map's numbers). Nothing committed. The map's own pickles and simulator were reused; new scripts are
`mr_*.py` beside them in `(a scratch simulator, not kept)`.

Not checked: the map's 95 cuts one by one, the test repoint counts, and the per-file inner-folder layout. The
turn-engine read (item 2) rests on two helper audits of 34.9k lines; their classes for the "Eternia-only" groups
come from imports and docstrings, not a line-by-line read.

## Summary

| item | verdict | biggest change |
|---|---|---|
| 1 order, ids, features | agree, three changes | `chat-turn` is still two jobs (records / live turn state); decide now |
| 2 turn engine | agree with the cut, change the names and one slot | there is no second engine; `operator-turn` is the seam onto upstream's engine and belongs below the pipeline |
| 3 serve-process, serve + rpc-methods, ServeScope | agree | create owners on first use; batch the owner slices |
| 4 extraction plan | change | 5 move landings instead of 14, 9 lanes instead of 14, same monotone property |

## 1. Order, ids and features

**Right.** The final order has 0 edges against it on the map's own graph (re-run: `mr_alt.py`, base 0). The id rule
is applied correctly for `chats` (196 of 489 outside sites on the store half) and `chat-turn` (259 of 435 on the
records half). The `running-work` deviation is right, and for a stronger reason than the map gives: the rule as
written would save 3 import sites but move 32 files instead of 11 (the running half sits untouched in
`running_work/running/`; the dispatch rows must leave `running_work/dispatch/` either way). The rule should read
"most outside importers, and fewer file moves on a near tie".

**Merges that are possible** (no feature cycle; `mr_merge.py`): `chat-warmup`+`chat-open`, `chat-warmup`+
`operator-turn`, `course`+`work` or `work-runs`, `chat-history`+`chat-actions`, `turn-context`+`turn-engine`,
`dispatch-records`+`chat-turn`, `characters`+`agent-lifecycle`. Only the first is worth doing:

- **Change: merge `chat-warmup` (7 files / 1.7k, 4 door names) and `chat-open` (5 / 1.9k) into one feature**,
  "starting a chat: open it, warm it, first send" (12 files / 3.7k). chat-open already imports chat-warmup at 5
  sites and nothing else needs them apart. One feature, one door, one owner row fewer.
- Keep `course` (4 files / 713 lines): small, but a job of its own, and both possible hosts would become two jobs.
- The other merges cross the 15k ceiling (turn-context+turn-engine 17.4k, dispatch-records+chat-turn 16.6k) or join
  two jobs.

**Still two jobs: `chat-turn`** (55 files / 13.4k, a 300-name door, read from 27 features). Its job line is a list
of seven things. It splits cleanly (`mr_ct.py`):

| half | files / lines | outside import sites | what |
|---|---:|---:|---|
| turn records | 37 / 7.7k | 446 | journal, states, outcome words, timing, usage, visibility, transcript words |
| live turn state | 18 / 5.7k | 268 | root lease, send queue, reservations, settle outbox, live-turn registry, runtime registry, budgets, idle keeper, workdir, operator files and images |

Live reads records at 27 sites; records reads live at 3 (`journal_metadata` -> `run_budget` x2, `usage_ledger` ->
`turn_token_budget`), which go away if those two accounting files count as records. **Change: decide this now.**
Most of the live half moves out of `chat_turn/engine/` in L7 anyway, so naming a second home costs no extra move;
deciding later is the split-then-split-again the owner ruled out. Records keep the id (446 > 268).

**Words pushed into `vocabulary`.** Of the 11 files, 5 are running-work's own words (`running_words`,
`running_rows`, `build_words`, `build_unknowns`, `flutter_argv`; 1.1k lines). 385 of their 397 import sites are
running-work itself; 12 sites in chat-turn, turn-engine, chat-tools, workspaces and realms are why they move
(`mr_voc.py`). It is legal and cheap, but it makes L0 the home of one feature's vocabulary. Cutting the 12 foreign
sites instead keeps them home; the map lane should say which it weighed.

**Lower features reaching up (35 sites, now ruled in as C3).** Handled correctly: listed as cuts, not as moves.

## 2. The turn engine

**Upstream's engine runs every turn. The fork has no model or tool loop.** One turn, traced:

1. `chat_turn/engine/chat_turn.py` and `turn_pipeline/` accept the send, reserve, journal, queue.
2. `turn_pipeline/chat_turn_commit/run.py:167` -> `agents/identity/persona_runtime.py:167` `self._runner.run(...)`.
3. `profile_runner/runner.py:201` -> `operator_gateway_turn.py:78` sends `prompt.submit` to upstream's
   `tui_gateway.server`, imported into the serve process (`chats/sessions/conversations/in_process_peer.py:149`).
4. Upstream `tui_gateway/prompt_turn.py:911` calls `agent.run_conversation`; the fork has wrapped that one call
   (`operator_gateway_door.py:137`) to apply per-turn policy, then calls the real upstream loop
   (`operator_turn_runtime.py:362`).

`AIAgent(` is constructed once in fork production code (`operator_agent_build.py:50`). Persona chats and the
operator chat share this path; there is no second path.

**What the 34.9k lines are** (helper audits; E = no upstream equivalent, W = adapter that calls upstream, P = partly
parallel to an upstream mechanism, D = duplicate):

| class | lines | what |
|---|---:|---|
| E | 20.1k | Eternia's send protocol (accept once per sender id, journal for a remote client, settle push with ack, presence), frames to Eternia, wall-clock and tool budgets, persona scopes, context text, prewarm before first message, phase timing |
| W | 7.3k | stop (upstream `InterruptScope`, `agent.interrupt()`), steer delivery (`agent.steer`), goals state and judge (`GoalManager`), progress callbacks, prompt build (`agent._build_system_prompt`), approvals |
| P | 6.5k | see below |
| D | 0.9k | the per-chat durable send queue |

**Where the fork runs beside an upstream mechanism, and whether upstream's can be used without editing upstream:**

| fork | lines | upstream mechanism | usable as is? |
|---|---:|---|---|
| busy-chat send queue (`chat_root_send_queue`, `chat_root_send_runner`, `turn_pipeline/chat_send_queue`) | 939 | `tui_gateway/session_auto_continue.py:458` `_handle_busy_submit`, `:523` `_drain_queued_prompt`; `gateway/session_authority.py:186` `SessionAuthority.submit` | No. The tui_gateway queue is in memory per session (lost on restart) and cannot hold dispatch deliveries; `SessionAuthority` is durable but needs the messaging gateway runner, which the serve does not run |
| accept receipt and may-have-run state (`chat_turn_reservations`, part of the journal) | ~1.0k of 3.0k | `gateway/session_contract.py:56` `AdmissionReceipt`, `SessionAuthority.resolve_unknown` | No, same runner dependency |
| goal continuation (`chat_goal_loop`) | 204 | `tui_gateway/prompt_turn.py:517` dispatches its own continuation turn; the fork answers that with an empty turn and re-sends through its own queue | Only if continuations may bypass the fork queue; they cannot while the queue stays |
| frames (`chat_frame_*`) | 1.1k | `tui_gateway/agent_callbacks.py:62-168` emits `message.start`, `tool.start`, ...; the fork drops those and writes its own `turn.start`, `segment.*`, `tool.started` | Possible in principle, but it is a wire change on the Eternia side, not a Hermes cleanup |
| agent build (`operator_turn_agent`, `operator_agent_build`) | 259 | `tui_gateway/agent_factory.py:660` `_make_agent` | No: it takes no toolset, blocked-tool or callback parameters |
| clarify wait (`mission_chat_clarify`) | 145 | `tui_gateway/server.py:989` `_clarify_block` | No: upstream blocks the turn; Eternia ends the turn with the question |
| pasted files and images | 442 | `image.attach` RPC (`tui_gateway/methods_prompt.py:1072`) | unverified |
| agent reuse (`runtime_registry`, `resident_chat_agent`) | ~0.7k | the tui_gateway session keeps its agent | Partly: the fork registry decides eviction (max 8, 900 s); not compared in detail |

So a thinner layer over upstream is **not** a different end state: at most ~3k of 34.9k lines runs beside something
upstream has, and none of it can be swapped today without editing upstream or changing Eternia's wire. Each row
above is a follow-up row of its own; none blocks the moves. The honest answer to the owner: "we don't have a
separate turn engine; we have Eternia's send protocol around upstream's engine, and the folder name
`chat_turn/engine/` overstates it."

**The map's cut is right in substance, with two changes.**

- **Rename.** `turn-engine` is the send pipeline (accept, queue, journal, frames, settle); the name invites the
  owner's question. `operator-turn` is not about the operator chat: it is the seam onto upstream's engine that every
  chat turn uses, plus the hooks upstream's `tui_gateway` files import (36 of the 59 woven names below point at
  it). Suggested: `turn-pipeline` and `agent-run` (or `engine-seam`).
- **Slot.** The map puts `operator-turn` (28) above `turn-engine` (26) and cuts the pipeline's one call into the
  runner (`persona_runtime.py` -> `ProfileAgentRunner`) as a hand-in. That turns the main call path into a port,
  and the callee sits above its caller. Putting the runner below the pipeline costs 3 small cuts instead of 1
  (`mr_alt.py`: `operator_execution` -> `turn_stop` (2 sites; that file is stop control and can live in the
  pipeline), `operator_gateway_session` -> one constant (moves down), `operator_gateway_door` ->
  `forge_delivery_turn` (hand-in)). Recommended: runner below, pipeline imports it directly. Follows "No ports by
  default"; deviation from the map's fewest-cuts rule by 2 cuts.

**Missing from the map's count:** 59 imported names in 27 files outside the fork's folders (tui_gateway 35,
agent 12, scripts 9, others 3; `mr_up.py`) name modules that change door. They are fork lines inside upstream
files; repointing them is allowed (12-19 ruling), but each move lane must do it and the fork-footprint fixtures
will move.

## 3. serve-process, serve, rpc-methods, ServeScope

**serve-process as its own feature: agree.** 37 files / 8.9k that only harness-cli imports (12 sites), moved as one
block; its landing changes no arm (228 / 839 / 290 before and after), so it depends on nothing in the knot.

**rpc-methods as one feature: agree; methods should not live beside feature doors.** Of the 73 files, 44 (10.1k of
14.4k lines) call two or more features, 25 (4.0k) call exactly one, 4 call none (`mr_rpc.py`). Shared helpers are
used across families (`read_frames` 37 sites, `account_fence` 22, `office_errors` 15). Beside the doors, most
methods would have no single owner and every feature would import serve (545 sites). It is the fork's equivalent of
Eternia's capability wiring, and its door has 0 production names.

**ServeScope in `vocabulary`: fine.** `vocabulary` is "words and plumbing" and already holds
`process_state.py`, the same kind of thing. Two cuts in ceremony:

- 23 owner classes hold 42 globals; 9 hold exactly one, and `office` and `peer-calls` hold only a bus that the
  12-20 ruling moves to the serve-built bus. **Create an owner on first read inside the bound scope**
  (`owner_of(cls)` makes it, the scope closes them in reverse creation order) instead of a `new_owner()` on 23
  doors and a build list in `serve_process/session.py` that imports 23 doors. Owners with a thread are started by
  serve-process as today. No `owner.py` for a feature left with nothing after its bus moves.
- "Owner slices follow each feature's landing" is up to 23 small landings. One ServeScope lane after the last move
  landing, in two or three batches, does the same.

## 4. The extraction plan

**Monotone is free; the map pays for it anyway.** Merging consecutive monotone landings is monotone by construction,
so the 14 can be any coarser grouping of the same sequence. Simulated (`mr_seq.py`, same simulator):

| plan | move landings | landings where a count rises |
|---|---:|---:|
| the map | 14 | 0 |
| merged, serve last of the periphery | 9 | 0 |
| three groups (periphery + serve / whole chat core / chats + characters) | 3 | 0 |
| one feature per landing, lowest first | 22 | 13 (sideways peaks at 2,117 from 1,394) |
| L7 as five separate landings | +4 | 5 |

The rises in the last two rows are bookkeeping, not tangle: a half-split feature shows edges that were inside one
feature as edges between two. So monotone tells nothing about quality mid-way, but it keeps the shrink-only
fixtures from being raised, and it costs nothing if landings are grouped. Keep it.

**Recommended: 5 move landings.**

| landing | the map's | files / lines | lane |
|---|---|---:|---|
| A periphery | L1 + L2 + L3 + L5 + L6 | 86 / 16.5k | periphery |
| B serve | L4 | 113 / 23.9k | serve (with C4) |
| C chat core | L7 + L8 | 134 / 33.9k | chain |
| D turn engine | L9 + L10 + L11 | 122 / 25.3k | chain |
| E chats and characters | L12 + L13 + L14 | 100 / 24.1k | chain |

- **B is independent** (no arm changes when it lands). It can start in round 1 in the same lane as C4, which cuts
  the same folders; S1 then starts a round earlier.
- **C, D, E are a strict chain in overlapping folders** (`chat_turn/engine/` is edited by L7, L8, L9, L10, L11 and
  L12). The map has five lanes "prepare in parallel" for it; 288 production files are touched by two or more of
  the 14 landings (`mr_touch.py`), so work prepared on a stale tree is redone at each rebase. Run the chain from
  one table-driven codemod (the appendix is already old path -> new path), prepared against the landed tree.
- Characters must stay last or merged: landing it early raises against by 8 and sideways by 19.
- Delete the 12 dead candidates in wave 0, so the 7 that would move never do.

| count | the map | recommended |
|---|---:|---:|
| lanes (cuts + moves + ServeScope skeleton) | 4 + 9 + S1 = 14 | 3 + 1 serve + 1 periphery + 3 chain + S1 = 9 |
| landings before owner slices | 4 + 14 = 18 | 3 + 2 + 1 + 3 = 9 |
| map / fixture regenerations | 18 | 9 |
| Eternia `capabilities.yaml` + `hermes_links.json` follow-ups | 8 | 5 |
| owner-slice landings | up to 23 | 2-3 |
| rounds | 5 | 4 (cuts + serve; periphery; chain C -> D -> E; owners) |

What does not change: the import rewrites. 4,119 production import sites are rewritten either way; grouping cuts
file touches only from 1,198 to 1,092. The saving is landings, rebases and regenerations, not edits.

The biggest landing grows from 108 files (the map's L7) to 134. If that is too big to read, keep L7 and L8 apart:
6 move landings, still monotone.
