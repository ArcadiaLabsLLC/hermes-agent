# Planned — an agent request runs on its target's own serve, found by the address its instance carries — 2026-12-04

**Owner domain:** agent chat (`tools/agent_chat/`, `tools/agent_chat_dispatch/`), the gateway peer tier
(`agent_runtime/gateway_targets.py`, `agent_runtime/gateway_peers/`, `agent_runtime/peer_directory.py`), the typed
address (`agent_runtime/address.py`), the roster reads (`agent_runtime/persona_assignments/roster.py`,
`summary.py`), running work (`agent_runtime/running_work/lanes_chat.py`). Parent plan for the address:
[naming-and-address-map-2026-10-25.md](naming-and-address-map-2026-10-25.md) § The address.
**Row:** `RT-FU-AN-AGENT-REQUEST-RUNS-ON-ITS-TARGETS-OWN-SERVE-FOUND-BY-THE-FULL-ADDRESS-ITS-INSTANCE-CARRIES`
(group `runtime-followups`), planned here into the slice rows of §5. **Status:** PLANNED (plan lane
w1127m-agentreqplan); no slice is built.
**Read:** 2026-12-04 against hermes `origin/main` `eb77d0a0d8`, in code; nothing was run.

## Owner's words, 2026-12-04

> "1 should run as a normal serve yes but can you make sure its the native server of the persona instance its
> messageing"
>
> "a target on a pared install should use the full address which is something like install, namespace, machine
> etc, when an agent is trying to see what agent to message, it should look up the instance, the instnace should
> have that whole address"
>
> "we should split the term helper to just be 2"

From the coordinator's brief, the same day: one agent is one instance, with one chat per instance at a time; the
sender never types `name@install`. The two words: a **sub-agent** is a `delegate_task` child (running-work kind
`delegation`); an **agent request** is an `agent_chat_send` message (kind `dispatch`, shown in Eternia as "Agent
request"). Never "helper" or "worker" for either.

## 1. What is true today

- **Two lanes.** `agent_chat_send` (`tools/agent_chat/send.py`, class `Send`) either relays inline
  (`Send.relay` → `agent_runtime.mission_chat_door.run_mission_chat_turn`, on the sender's own thread, inside the
  sender's tool call) or dispatches (`Send.dispatch` → `tools/agent_chat/detached.py::_dispatch_detached` →
  `tools/agent_chat_dispatch/local.py::dispatch_detached_turn` → `native.run_turn`, the target's turn on its own
  thread of the serve, supervised, with a durable `dispatch_store` row and a later delivery forge).
- **The row's premise, corrected.** In a serve, `wait=true` does NOT run inline today: `Send.envelope` switches any
  send made while `agent_runtime.profile_runner.workdir.agent_runs_in_flight() > 0` to the detached lane
  (`auto_detached`), and every agent turn in a serve is such a run. So a serve-hosted `wait=true` returns a handle
  and the answer arrives later as its own message: the sender does not wait. The inline relay runs only where no
  run is in flight (a CLI one-shot, tests). Either way `wait=true` never means "the sender waits for the target
  serve's own turn": in a serve it does not wait, elsewhere it hosts the turn.
- **Where a turn runs.** Locally the dispatched turn is the serve's own turn (owner ruling 2026-11-21,
  `RT-AGENT-DISPATCH-RUNS-AS-A-NATIVE-TURN-IN-THE-SAME-HERMES`). Across installs
  `tools/agent_chat_dispatch/remote.py::_run_remote_dispatch` sends `peer.agent_chat.execute`; the far serve runs it
  on its own chat-turn worker lane (`agent_runtime/chat_turn.py::normalize_peer_chat_execute`, the reserve → record
  → spawn path), so a remote target already runs on its own serve. `Send.remote` refuses a cross-install
  `wait=true` (`remote_requires_detached`) and any clarify token (`clarify_token_not_portable`).
- **How a target is named.** `agent_runtime/gateway_targets.py::parse_install_target` reads `@install/target` out
  of the `persona_id` string the model typed; `None` means local. `resolve_install_target` /
  `resolve_install_ref` match the install ref against `gateway_peers.cache.usable_peers` (id, then display name).
  The same text parse opens `agent_chat_threads(persona_id="@x/…")`, `agent_chat_open` and
  `agent_chat_installs(install=…)` (`tools/agent_chat/remote.py`). Nothing looks up where an instance lives.
- **The address already exists.** `agent_runtime/address.py` is the one typed address
  (`machine:<id>/namespace:<id>/persona-instance:<id>/chat:<id>/turn:<id>`); `here()` gives this process's
  `machine:/namespace:` prefix; every turn record prints `turn_address`. The machine id is per PC
  (`agent_runtime/machine_identity.py`); the namespace is the data root (`hermes_cli/_namespace_bootstrap.py`);
  the gateway `install_id` is an attribute of a namespace (`agent_runtime/gateway_identity.py`, naming map §
  "The qualified names"), and it is re-minted by a reseed.
- **A peer edge already knows its far machine and namespace.** `PeerRecord.machine_id`
  (`agent_runtime/gateway_peers/models.py`) is bound at the account-checked pairing, and every hello is checked in
  address order, machine then namespace, the namespace against the dialer's own
  (`agent_runtime/hello_address.py`). So a usable peer is exactly "that machine, this same namespace".
- **Lookup.** `agent_chat_threads` lists this install's addressable instances; `agent_chat_installs` lists usable
  peers and, given one, dials `peer.roster.list` and caches the far roster (`gateway_peers.cache_peer_roster`);
  far rows are spelled `@<ref>/<handle>`. Eternia's agent reads are `runtime.persona.instance.list` (lean rows,
  `summary.persona_instance_list_row`) and `.detail` (`roster.read_persona_instance`); neither names where an
  instance lives.
- **Approvals.** A dispatched turn takes its LEAD's approval policy and its card shows in the lead's chat, locally
  (`agent_runtime/session_controls.py`, `approval_surface_policy.py`); a turn sent from another install keeps the
  target's own policy (`session_controls.py`: "a turn sent from another install keeps the … own policy").
- **Clarify tickets** are minted per install (`agent_runtime/persona_chat_continuity/clarify_tickets.py`) and record
  the asking session (`requested_by_session`).

## 2. Decisions

**D1 — The address.** An instance's address is `machine:<machine-id>/namespace:<namespace-id>/persona-instance:<id>`,
the first three segments of the existing turn-address chain, printed and parsed by `agent_runtime/address.py`
only. The owner's "install" is the namespace on that machine: a paired install is reached through its machine id
and the shared namespace, and its gateway `install_id` is shown beside the address (it names the peer edge) but is
not a segment, because a reseed re-mints it (naming map, ruling 3). Rests on: `address.Kind`/`CHAINS`,
`hello_address.hello_address_refusal`, `PeerRecord.machine_id`.

**D2 — One owner, derived where the instance is placed.** Placement writes the instance record into
`<namespace>/agent-runtime/persona_instances/<id>.json` on one machine: that location IS the address's prefix. The
one owner is a new `agent_runtime.address.persona_instance_address(instance_id)` = `here()` + `persona-instance:`;
no record stores a copy (a stored copy drifts the first time a namespace is reseeded or a record is copied).
Every row that names an instance carries it as `address`: `persona_instance_list_row`, the detail row,
`agent_chat_threads` rows, and `peer_directory.peer_roster_projection` rows (the far serve stamps its OWN
address, so A never composes B's). Realm-pulled replicas keep today's rule (identity travels, the runtime is born
here, `persona_instance_sync/contract.py`), so a replica's address is the machine it runs on; the other reading is
owner question Q1.

**D3 — Lookup lists a named paired machine's instances.** (Corrected 2026-12-04 to the owner's Q2 ruling, §6.)
`agent_chat_threads` with no machine lists this install's rows only; given a machine (a usable peer's id or name, from
`agent_chat_installs`) it lists that peer's CACHED roster rows, each with `address`, the machine's name, `here: true|false`, `roster_cached_at` and the
peer's reachability; it dials nothing. A far row whose address names a machine other than its peer record's
`machine_id`, or another namespace, is dropped (a peer can only offer its own agents). Fresh far rows come from
`agent_chat_installs(install=<install_id>)`, which dials `peer.roster.list` once and caches (as today). Eternia reads
the address through the existing `runtime.persona.instance.list` / `.detail` rows; no new frame read, no new peer
method (the peer roster row only gains a field). Trust is unchanged: only `usable_peers` are listed and dialled.

**D4 — One route.** A new fork module `agent_runtime/agent_request_route.py` owns `route(target) -> HereTarget |
PeerTarget | RouteRefusal`: an `address.parse`-able address whose machine and namespace are `here()` is local; one
whose machine is a usable peer's `machine_id` (namespace equal to our own) is that peer, by its `install_id`;
anything else refuses with a typed reason (`other_namespace`, `machine_not_paired`, and the peer edge's own
`peer_revoked` / `peer_expired` / `peer_revoked_you` from `gateway_targets._refuse_unmatched`). A bare name or
`personainst_*` handle is resolved in the LOCAL directory only (today's `addressing.resolve_send_target`) and
becomes a here address: a bare name never reaches another machine (Q2). `agent_chat_send`'s `persona_id` field
becomes `target` (the address from the lookup); `agent_chat_open` and the dispatch row use the same route. The
`@install/target` grammar is deleted with `parse_install_target`, `is_install_qualified`,
`format_install_target` and `resolve_install_target`; `resolve_install_ref` moves under the route for
`agent_chat_installs`. No legacy (runbook "No legacy paths"): `@x/y` now refuses as "not an address; look the
agent up with agent_chat_threads".

**D5 — The inline relay retires; `wait=true` waits for the target serve's own turn.** Every send records a dispatch
row and runs through `dispatch_detached_turn`: a here target as `native.run_turn` on the serve's thread, a peer
target through `_run_remote_dispatch` (the far serve's own turn). `wait` only decides what the sender's tool call
does next:
- `wait=false` returns the handle at once (today's detached lane, unchanged).
- `wait=true` (the default) waits on the row for at most its wait budget. If the row turns terminal in time, the
  sender takes the delivery itself (`dispatch_store.claim_delivery` + `mark_delivered`, so the forge never
  delivers it twice) and returns today's compact reply (`reply`, `session_id`, `clarify_request`, `candidates`,
  `relay_chain`). If not, it returns the handle with `still_running: true` and the answer arrives as its own
  message, exactly as `wait=false`; where this lane cannot take a background delivery
  (`detached._async_delivery_available` false), it stops the dispatch through `local.request_cancel` and says so,
  so nothing runs unseen.
- Across machines this is the same code: the remote supervisor already settles the row from the far turn's exit
  frame, so a waited remote request needs no new wire; the `remote_requires_detached` refusal retires.
- Deadlock: the target is another instance, so another chat root (`workdir.root_run_lock` never collides; a send to
  oneself is refused by `addressing.admit_send`). A target whose profile needs a different POSIX `HOME` queues at
  `workdir._ProcessHomeGate` behind the sender; the wait budget ends that, the sender's turn ends, and the target
  runs. So `auto_detached`, `_inside_agent_run` and `inline_relay_unavailable` retire with `Send.relay`, and
  `send.py` stops importing `mission_chat_door`.
- Budget: the wait budget is `max_seconds` clamped to 10..600 s (default 240, today's inline numbers), cut to what
  is left of the relay chain deadline (`relay_policy.remaining_budget_seconds`, the fast-fail below
  `MIN_RELAY_BUDGET_SECONDS` kept). The target's turn budget is the dispatch budget
  (`config.knobs.resolve_mission_chat_dispatch_max_seconds`) minted when its turn starts, as today, so a target
  that outlives the wait keeps working. The chain still travels locally (depth and cycle at the handler's
  chokepoint) and still does not cross installs (`remote.build_peer_execute_params`, unchanged).

**D6 — Clarify tokens across installs.** A token belongs to the install that minted it. A here token is unchanged.
For a peer target the send carries the token to the target's serve: `peer.agent_chat.execute` admits
`clarify_token`, and the far serve accepts it only when its own ticket's question was asked in a thread that same
calling peer opened (the ticket's `requested_by_session` / the peer turn's requested-by, `peer:<install_id>`),
else refuses `clarify_token_foreign`. A token sent to a different target than the one whose reply carried it is
refused at the sender before any dial (the dispatch row keeps the target address its `clarify_request` came
from). `clarify_token_not_portable` retires. This widens a peer method's params, so it goes through a review batch
with security named.

**D7 — Approvals stay with the serve that runs the turn.** A here target keeps today's rule (the lead's policy, the
card in the lead's chat, a person-wait not counted against the budget). A peer target keeps its own install's
policy and its card shows on its own install; no approval crosses a machine, and a sender's wait that ends while
the far turn waits on a person returns the handle (D5). No slice changes this.

**D8 — Eternia shows the target and where it runs.** The running-work `dispatch` row gains `target_address`,
`target_machine_name` (for a peer target) and `waited` (the sender is waiting on it now); Eternia's "Agent request"
row names the target and, when it runs on another machine, that machine, and says whether the asking agent is
waiting. Eternia reads it through running work's own call, not the frame (runbook "Hermes reads are one RPC
each"), so its row waits on Eternia's running-work capability.

## 3. Vocabulary

Rows, docs, model-facing text and app text say **sub-agent** (a `delegate_task` child) and **agent request** (an
`agent_chat_send` message); never "helper" or "worker" for an agent. "Worker" stays where it names a thread, a
pool or a process lane. Hermes places that say it of an agent today (read 2026-12-04):

- model-facing: `tools/agent_chat/query.py` (`harness_query` description: "before you dispatch a helper").
- docstrings and log lines: `tools/agent_chat_dispatch/native.py`, `agent_runtime/session_controls.py` (log lines
  "the helper keeps its own policy"), `agent_runtime/clarify_waiting.py`, `agent_runtime/approval_surface_policy.py`,
  `agent_runtime/running_work/surface.py`, `agent_runtime/running_work/approval_presence.py`,
  `agent_runtime/subagents/operator.py`, `agent_runtime/subagents/history_store.py`.
- open row titles: `FH-A-HELPERS-APPROVAL-WAIT-TEST-FAILS-WHEN-THE-BOX-IS-BUSY` (fork-hygiene-queue).

Eternia places: the Activity stop copy in `lib/features/mission_control/activity/mission_running_work_cancel.dart`
("Only this helper agent stops…", "…helper agents of this chat stopped…") and the kind label "Delegation"
(`mission_running_work_vocabulary.dart`, which becomes "Sub-agent"); `lib/shared/work/chat_work_panel.dart`
("…the helpers it started."); the Agent Console's helper-chats port and approval prompt
(`lib/features/agent_console/ports/agent_console_helper_chats_port.dart`,
`lib/features/agent_console/panel/agent_console_approval_prompt.dart`,
`lib/features/agent_console/panel/agent_console_chat_approvals.dart`); `packages/agents/eternia_agent_console`
(`trace/agent_console_dispatch_thread_binding.dart`, `agent_console_relayed_message_content_renderer.dart`,
`timeline/agent_console_relayed_message_row.dart`) and `packages/agents/eternia_agent_tool_access`
(`views/agent_approval_prompt.dart`); open row title `MC-FU-A-WORKERS-DETAILS-CAN-BE-OPENED-FROM-THE-AGENT-CONSOLE`
(mission-control-queue; `MC-OPS-F-THE-HOLD-HELPERS-ARE-DELETED`'s "hold helpers" are code functions, not agents — review w1127m.47). Strings in Eternia's frozen folders change
when their page is pulled (runbook "Frozen folders change only by import lines and whole-file moves"); package
strings and row titles change now.

## 4. Done when (the parent row's)

An agent messaging an agent on this install and one on a paired install, each picked by lookup with no typed
install, gets the answer from a normal turn on the target's own serve (seen in that serve's chat store and running
work as its own turn), `wait=true` and `wait=false` both, and the sender's chat never hosts the target's turn.

## 5. Slices

| # | Row | What | Size | Waits on |
|---|---|---|---|---|
| S1 | `RT-FU-EVERY-AGENT-AN-AGENT-OR-ETERNIA-LISTS-CARRIES-ITS-FULL-ADDRESS` | D1, D2: `persona_instance_address`; `address` on the list, detail, threads and peer roster rows | S | — |
| S2 | `RT-FU-AN-AGENT-LOOKING-FOR-WHO-TO-MESSAGE-SEES-THE-AGENTS-ON-YOUR-PAIRED-MACHINES` | D3: threads lists a named paired machine's cached rows with address, machine, reachability; mismatched rows dropped | M | S1 |
| S3 | `RT-FU-AN-AGENT-REQUEST-REACHES-ITS-TARGET-BY-ONE-ROUTE-FROM-THE-ADDRESS` | D4: `agent_request_route`; `target` param; `@install/` grammar deleted | M | S1, S2 |
| S4 | `RT-FU-AN-AGENT-REQUEST-THAT-WAITS-WAITS-FOR-THE-TARGETS-OWN-TURN-ON-ITS-OWN-SERVE` | D5: inline relay deleted; waited dispatch with claim_delivery; local live read | L | S3 |
| S5 | `RT-FU-A-CLARIFY-ANSWER-REACHES-AN-AGENT-ON-A-PAIRED-MACHINE` | D6: peer execute admits a token the far serve checks | M | S4 |
| S6 | `RT-FU-RUNNING-WORK-SAYS-WHERE-AN-AGENT-REQUEST-RUNS-AND-WHETHER-ITS-SENDER-WAITS` | D8 hermes half: `target_address`, `target_machine_name`, `waited` on the dispatch row | S | S1, S4 |
| S7 | `RT-FU-AN-AGENT-REQUEST-TO-A-PAIRED-MACHINE-IS-READ-LIVE-ON-TWO-MACHINES` | the done-when's paired half, live on two paired machines | S | S4, S5 |
| V | `RT-FU-AGENTS-AND-DOCS-SAY-SUB-AGENT-AND-AGENT-REQUEST-NEVER-HELPER-OR-WORKER` | §3, Hermes half | S | — |

Eternia rows: `MC-FU-AN-AGENT-REQUEST-IN-RUNNING-WORK-NAMES-ITS-TARGET-AND-THE-MACHINE-IT-RUNS-ON` (D8, waits on S6
and on Eternia's running-work capability row
`CORE-FU-WHAT-AN-AGENTS-TURNS-DID-AND-ITS-RUNNING-WORK-SHOW-THE-SAME-WAY-IN-EVERY-SCREEN-FROM-ONE-TURN-RECORD-CAPABILITY`)
and `MC-NAMES-SCREENS-SAY-SUB-AGENT-AND-AGENT-REQUEST-NEVER-HELPER-OR-WORKER` (§3, Eternia half, group `ai-names`).

Each slice's tests drive the tool's public call (`agent_chat_send`, `agent_chat_threads`) or the RPC and assert what
the caller gets, with a breaking-case matrix (unpaired machine, revoked edge, another namespace, a late answer, a
far serve that never answers). S4 adds one negative source gate: `tools/agent_chat/send.py` imports nothing from
`agent_runtime.mission_chat_door`.

## 6. Open rulings

- **Q1 — A realm-pulled copy of a teammate's agent.** Realm sync mints a local instance with the same id on every
  member's machine (`persona_instance_sync/contract.py`, `id` travels). Is that copy addressed where it runs (today's
  rule; D2), or does it carry its home machine's address and route there? Recommend: addressed where it runs,
  because a teammate's machine is another account's namespace and no peer edge or hello can reach it
  (`hello_address.py`); routing home would widen the peer tier across accounts. runbook: "A widening needs the
  owner's ask".
  **RULED 2026-12-04 (owner):** "there is no cross account agent messaging but in theory since workspaces are recipes
  each pc has an instance of the workspace thus a different address" — addressed where it runs, never routed to a
  home machine; no agent request crosses accounts; lookup lists only this machine and your paired ones.
- **Q2 — A bare name never reaches another machine.** Recommend: a bare name or handle resolves on this install
  only, and an agent on a paired machine is reached only by the address its lookup row carries, so a private
  briefing never crosses a machine on a name match (the reason `gateway_targets` gave for "unqualified is local").
  runbook: "A widening needs the owner's ask".
  **RULED 2026-12-04 (owner):** "no it shouldn't reach it if machine is not specified / you could search on another
  machine if you specifcy and have access to the other machine address" — a bare name not found here refuses
  (`not_here`) and never falls through to a peer (S3); far agents are listed only for a machine the agent names (S2,
  D3 above).

## 7. Out of scope

A→B→A cycles across installs stay undetected (the chain does not travel, `remote.build_peer_execute_params`); a
far person-wait is not shown on the sender's machine (D7); sub-agents (`delegate_task`) are untouched apart from
their name.
