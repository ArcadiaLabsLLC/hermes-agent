# Call authorization moves into the serve, and features take the serve's authority (option A)

Rows `RT-PKG-CALL-AUTHORIZATION-MOVES-TO-THE-SERVE` and
`RT-PKG-DOMAIN-BACKSTOPS-TAKE-THE-SERVES-VERDICT-INSTEAD-OF-IMPORTING-THE-POLICY`, task
`TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES`, lane w1220c-hmauthz. Owner ruling 2026-12-19, option A: "a sounds like
a cleaner interface call in general". Runbook: [fork extraction runbook](../reference/fork-extraction-runbook.md),
"What differs in Hermes" (a feature is a folder and a facade; other features reach only facades; order and upward
edges from the map).

## What is wrong today

`agent_runtime/chat_tools/call_authorization.py` (chat-tools, L2) is the serve's call policy: caller
identification (`caller_for_connection`, `is_machine_owner`), the method tables (`PEER_METHOD_ALLOWLIST`,
`LOCAL_CONSOLE_METHODS`, `ACCESS_OFF_ANSWERS`, `CHANNEL_METHOD_ALLOWLIST`), the decision (`authorize_call`, its arms,
`paired_device_answers`, `CallAuthorization`) and the Stage A6 service backstop (`service_backstop`,
`SERVICE_DEFAULT_CALLER`). 60 of its import links are with the serve and none with chat-tools, so it belongs in the
serve (L4). It cannot move today because ten sites below the serve import it to re-run the policy themselves:

| Site | Name imported | What it asks |
|---|---|---|
| `agents/create/agent_create/gates.py` | `service_backstop` | create / place / copy (the class's `METHOD`), console |
| `agents/create/agent_retire.py` | `service_backstop` | `runtime.agent.retire`, console |
| `agents/identity/edits/admission.py` | `service_backstop` | each edit method, console |
| `agents/identity/targets.py` | `service_backstop` | `runtime.persona.instance.resolve`, read |
| `agents/identity/actions.py` | `authorize_call`, `SERVICE_DEFAULT_CALLER` | five OTHER methods, to offer actions on a read |
| `console/drafts/service.py` | `authorize_call` | `<prefix>.subscribe`, again at each delivery |
| `work/boards/service.py` | `authorize_call` | `runtime.work.<op>`, `runtime.operator.conversation.targets` |
| `work/boards/batch/requests.py` | `authorize_call` | `runtime.batch.<op>` |
| `devices/gateway_access.py` | `caller_for_connection` | identification only: is this connection a remote user |
| `messaging/upstream_gateway/gateway_channel.py` | `CallAuthorization` | builds its refusal shape |

A backstop that re-runs the policy is the right property (Stage A6: the check belongs to the FUNCTION, not only to
the dispatcher), done the wrong way: the policy is imported downward-in-reverse, and the `caller=None` grandfather
(`SERVICE_DEFAULT_CALLER` = `CLI_CONSOLE`) means a lane that forgot to pass a caller runs as the machine owner.

## The design

### The token: `AuthorizedCaller`

One type, declared in `agent_runtime/vocabulary/callers.py` (L0, beside `RpcCaller`) so every feature can name and
check it without importing the serve, and **minted only by the serve's mint module**:

- `AuthorizedCaller` is an abstract base. `AuthorizedCaller(...)` raises `TypeError`.
- Its `__init_subclass__` admits exactly one subclass, and only one whose `__module__` is
  `agent_runtime.serve.authorization.authority`; any other subclass raises `TypeError` at class creation.
- The concrete subclass `_ServeAuthority` lives in `authority.py`. Its constructor takes a module-private sentinel
  (`_MINT = object()`), so even serve code outside `authority.py` cannot construct one; the only factory is
  `authorize` (below).
- It is immutable (`__slots__`, `__setattr__`/`__delattr__` raise) and refuses copy and pickle (`__reduce__`
  raises), so its caller cannot be swapped by copy-and-setstate.
- It carries `caller: RpcCaller` (the transport's caller, for features that read the caller's kind, device id,
  computer id or account binding), `method` and `tier` (the call it was minted for, informational), and one method:
  `permits(method, tier) -> CallAuthorization`, which **re-asks the same policy, live, for this same caller**. That
  is the backstop, unchanged in meaning: each site still asks the policy about its own method and tier, the live
  answer included (Allow access flipped off is read live; a revoked device or a withdrawn computer grant takes
  effect when the serve drops its connection, as today, which releases its subscriptions); it just no longer imports the policy to do it.

The site-side check is one function next to the type, `authority_refusal(authority, *, method, tier) ->
CallAuthorization | None`: `None` only when `type(authority) is` the one admitted subclass (recorded by
`__init_subclass__`; `isinstance` is not enough, a `Mock(spec=...)` passes it) and its `permits(method, tier)`
answer is exactly a `CallAuthorization` with `ok is True`; otherwise the refusal. The admitted subclass is recorded
by module name and replaced when that module is re-imported (a test that purges `sys.modules` re-imports it), never
a second module. `permits` re-asks `authorize_call`, the pure decision, never the mint, so asking mints nothing. A missing or wrong-typed authority (None, a raw `RpcCaller`, a dict, a forged object) is
refused `scope_denied` with caller kind `unknown`: no RPC reason, field or code is new.

`CallAuthorization` (the answer's shape, a frozen dataclass with `refusal_data()`) and the two reason words
`REASON_SCOPE_DENIED` and `REASON_UNKNOWN_TIER` move to vocabulary with it (`authority_refusal` answers
`scope_denied` without importing the serve): an
`ok=True` `CallAuthorization` grants nothing (nothing accepts one in place of an `AuthorizedCaller`), so
`gateway_channel` may keep building its refusal from it without importing the policy.

**Threat model, stated so the review can check it.** In-process Python can do anything; the type does not defend
against malicious code inside the process. It defends against the failures Stage A6 named: a lane that forgot to
ask, a handler reached by a path that skipped the dispatcher, a method registered at the wrong tier, a request
field that tries to name its own authority, and a `None` defaulting to the machine owner. Forging one takes a
deliberate act (a subclass with a forged `__module__`, reading `authority._MINT`, `object.__new__` on the subclass
followed by `object.__setattr__`) that the gate test below reds.

### Who mints, and where the token travels

`authorize(tier, caller, *, method)` (in `authority.py`) answers exactly what `authorize_call` answers; when that is
`ok`, its `CallAuthorization.authority` holds a fresh `_ServeAuthority(caller, method, tier)`, and a refusal holds
`None`. The decision and the mint are one call, so they cannot drift. `authorize_call` stays the pure decision, the
one `permits` re-asks.

1. **The serve's method lane.** `dispatch.handle_request` already decides with `authorize_call(method_tier(name),
   context.caller, method=name)` before any handler; it calls `authorize` instead, and on allow (and after `channel_target_refusal`) it sets
   `context = replace(context, authority=decision.authority)`. `RpcContext` gains the field `authority:
   AuthorizedCaller | None = None`. Handlers pass `context.authority` to the feature where they passed
   `context.caller`.
2. **The CLI.** `hermes_cli` is L5 and imports the serve door. Each CLI verb that reaches a guarded service mints at
   its own entry: `decision = authorize(TIER_CONSOLE, CLI_CONSOLE, method=...)`; a refusal is the verb's
   refusal (Ruling A's mirror, unchanged), an allow passes `decision.authority`. Sites today: `persona instance
   retire` (`lifecycle_commands.persona_instance_retire`, already mirrored by `_console_denial`) and `persona
   instance create --independent-agent` / `--add-instance` (`perform_agent_create` / `perform_agent_place`, which
   pass no caller today and rode the grandfather). A remote frame cannot reach this mint: `request_dispatch._dispatch_argv_request` refuses every gateway connection
   before it runs argv, and every remote listener is the gateway transport. One path reaches it that is not the
   operator typing: an agent in a chat turn (a remote-started turn included) can run `harness persona instance
   create/retire` from its shell. That exists today and this plan neither adds nor closes it; it is filed as its own
   row (`RT-PKG-A-HARNESS-COMMAND-AN-AGENT-RUNS-FROM-ITS-SHELL-IS-NOT-THE-MACHINE-OWNER`, DEFERRED).
3. **Tests.** Test code is not layered; a test that calls a guarded service mints through the serve door exactly as
   the CLI does (`authorize(TIER_CONSOLE, CLI_CONSOLE, method=...).authority`), or goes through
   `handle_request`. Tests that call a handler directly with `RpcContext(...)` (about 33) take one test helper under
   `tests/` that returns the context with the authority `authorize` minted for that method; no production helper.

There is no other mint. `SERVICE_DEFAULT_CALLER` and the `caller=None` grandfather are deleted.

### The serve side: `agent_runtime/serve/authorization/`

A new part `serve.authorization` on the fork map (the serve's `does` line already says "who may call what"), its
own facade `__init__.py`, five modules, the content of `call_authorization.py` split by job:

- `callers.py`: caller identification, `caller_for_connection`, `is_machine_owner`.
- `method_tables.py`: `PEER_METHOD_ALLOWLIST`, `LOCAL_CONSOLE_METHODS`, `ACCESS_OFF_ANSWERS`,
  `CHANNEL_METHOD_ALLOWLIST`, with their reasons.
- `decision.py`: `authorize_call`, its arms, `paired_device_answers`, `REASON_SCOPE_DENIED`, `REASON_UNKNOWN_TIER`.
- `authority.py`: `authorize` and `_ServeAuthority`, the mint.
- `connections.py`: `remote_connection(connection)`, the one predicate "is this live connection one of your devices
  or installs", which `devices` receives instead of importing identification (below).

The serve door (`agent_runtime/serve/__init__.py`) exports what `hermes_cli` and tests use; serve modules import the
part's modules directly. `agent_runtime/chat_tools/call_authorization.py` is deleted with its chat-tools door names;
no re-export, every importer repointed in the same slice (the move is a rewrite, not a `git mv`: it splits).

### Each site

| Site | Becomes |
|---|---|
| `agents/create/agent_create/gates.py` `refuse_unauthorized` | takes `authority`; `authority_refusal(authority, method=METHOD, tier=console)` |
| `agents/create/agent_create/perform.py` | `caller=` parameter becomes required `authority=`; `AgentCreate`/`AgentPlace` hold it |
| `agents/create/agent_retire.py` `perform_agent_retire` | `authority=` required; same check, first, before the id is read |
| `agents/identity/edits/admission.py` `require_access` (+ `apply.py` callers) | `authority`; `principal(authority.caller, scope)` |
| `agents/identity/targets.py` `resolve_agent_targets` | `authority`; check at read tier |
| `agents/identity/actions.py` offers / `authorize_agent_action` | `authority.permits(_METHOD[action], console)` per offer; a missing authority offers nothing (every action `scope_denied`), never the machine owner's offers |
| `agents/identity/persona_templates/listing.py`, `persona_assignments/detail.py` | pass `authority` through to `action_inventory` |
| `console/drafts/service.py` `_deliver` | the subscription keeps the `authority` its subscribe call carried; each delivery asks `authority_refusal(sub.context.authority, method=<prefix>.subscribe, tier=console)` (live, as today) |
| `work/boards/service.py` `work_request`, `conversation_targets` | `authority`; check; `authority.caller` where the caller's fields are read |
| `work/boards/batch/requests.py` `batch_request` | `authority`; check; principal fingerprint from `authority.caller` |
| `devices/gateway_access.py` `drop_remote_callers`, `drop_session_remote_callers` | take the predicate `remote_connection` as a required argument; the serve wiring (`hermes_cli/harness_parts/serve/request_dispatch.py`) passes `serve.remote_connection` |
| `messaging/upstream_gateway/gateway_channel.py` | imports `CallAuthorization` from vocabulary; no policy import |

**Runtime steps that are not calls.** Some in-process code places a seat or checks an action with no caller today
and runs as the machine owner through the grandfather: the first send's place and its action check
(`chat_turn/engine/first_send_start.py`), staffing (`agents/create/agent_create/staff.py`, reached from
`runtime.persona.instance.open_chat` and from the `agent_add_instance` agent tool in
`running_work/dispatch/agent_chat/instances.py`), and an edit's copy that places its new seat
(`agents/identity/edits/copy.py`). These are not calls: each is a step of a call the serve already decided
(`runtime.chat.message`, `open_chat`, an edit) or the runtime's own agents' work, which the coordinator's
permissions govern, not the call policy. Passing them a call authority and asking `runtime.agent.place` would
refuse steps that run today (a channel's open_chat moving off a busy seat, a peer's first send), which is a
behaviour change this row may not make. So each guarded service is split into its **call door** (requires the
authority, checks its own method first) and its **body**, and the steps call the body under a name that says so
(`place_agent_seat`, and `action_target_refusal` for the target and scope checks of `authorize_action_ids` without
the call permission). A test pins the modules that call the bodies; one added is a visible line in that test with its
reason. `persona_open_chat.py`, which hands its caller to `authorize_action_ids` from the RPC, passes the authority.

**Other "missing means the machine owner" defaults go too**: `edits/profile.py` (`caller or STDIO_OWNER`),
`edits/receipts.py`, `create/agent_create/recovery.py` read `authority.caller`. `RpcContext.caller` keeps its
`STDIO_OWNER` default on purpose: a context built with no caller is the serve's own stdio pipe, the machine owner by
transport, and `handle_request` with no context is that pipe.

The serve-side and L5 users (`serve_rpc/*`, `serve_socket/*`, `hermes_cli/harness_parts/serve/*`,
`hermes_cli/harness_parts/persona/lifecycle_commands.py`, `peer_calls` docs) repoint to the new home. Docstrings in
lower features that name `call_authorization` by module repoint to `serve.authorization`. No RPC name, field,
reason or revision changes.

### Ruling A's CLI mirror (`archive/authorization-chokepoint.md`)

Ruling A chose (b): the gate at the RPC front door, mirrored at the CLI entry, and A6 added a service backstop with
a `None` grandfather. After this change:

- The front door is unchanged: `handle_request` decides before any handler.
- The CLI mirror is unchanged in what it decides (`CLI_CONSOLE`, a constant nothing on argv steers) and becomes the
  CLI's mint: one call both decides and yields the authority the service needs.
- The A6 backstop keeps its property (each service asks the policy about its own method and tier, whoever called
  it) and loses its grandfather: a service called without authority refuses. That is stricter than A6, which let
  `None` through as the machine owner.

The archive is history and is not edited; this doc records the change, and `serve/authorization/__init__.py`'s
docstring names Ruling A and this plan.

## Breaking-case matrix (the tests)

Consumer-facing, few lines, at the doors. Each names the killing mutation it is watched red under.

| # | Case | Expected | Killing mutation |
|---|---|---|---|
| 1 | Forged token: a subclass of `AuthorizedCaller` outside `serve.authorization.authority`, and `AuthorizedCaller()` directly | `TypeError` at class creation / construction | drop the `__module__` check in `__init_subclass__` |
| 2 | Missing token: each guarded service called with `authority=None`, and with a raw `RpcCaller` (`CLI_CONSOLE`) in its place | refused `scope_denied`, nothing read or written | `authority_refusal` answers `None` for a non-`AuthorizedCaller` |
| 3 | CLI path: `harness persona instance retire` and `create --independent-agent` run in-process | run as today (the CLI mints) | CLI entry passes `None` instead of the minted authority |
| 4 | Peer path: a peer caller's dispatched `peer.ping` carries an authority; the same authority asked about `runtime.agent.retire` | `permits` refuses `scope_denied` | `permits` returns the mint-time verdict instead of re-asking |
| 5 | Gateway channel: a channel caller aiming at an unbound instance | refused `channel_instance_not_bound`, no authority reaches the handler | dispatch sets `authority` before `channel_target_refusal` |
| 6 | A feature called from a test with a test-minted authority for a read-tier device | console verbs refused, read verbs run | `authority_refusal` skips `permits` |
| 7 | Live recheck: drafts subscriber's Allow access turned off after subscribe | next delivery releases the subscriber | delivery checks only that an authority exists |
| 8 | Gate: no file outside `agent_runtime/serve/authorization/authority.py` subclasses `AuthorizedCaller`, names `_MINT` or calls `object.__new__` on it; no lower layer imports the serve (W0-G6) | green | add a subclass in a feature |
| 9 | Mock: a `Mock(spec=AuthorizedCaller)` handed to a guarded service | refused | `authority_refusal` uses `isinstance` |

## Order and slices

No slice holds two copies of the policy, and no slice adds an upward edge.

1. This plan and its security review (docs only).
2. Serve side and the non-agents sites. The token and `CallAuthorization` go to vocabulary; `serve/authorization/`
   is created with `authority.py` (the mint: `authorize(tier, caller, *, method)`, the decision plus a fresh
   `_ServeAuthority` on allow) and `connections.py`; while the agents sites still import the policy, `authority.py`
   asks it through the chat-tools door (serve to chat-tools is downward). Dispatch and the CLI mint through
   `authorize`; work, batch, console drafts, devices and messaging take authority and stop importing the policy.
3. Agents sites, after a rebase on main (lane w1219ba-hmpersona works in `agents/identity` and `agents/create`;
   main is told before this slice touches `agents/`): every agents site takes authority, the CLI create/place
   verbs mint, then the policy moves into `serve/authorization/` (`callers.py`, `method_tables.py`,
   `decision.py`), `chat_tools/call_authorization.py` and its door names are deleted, `SERVICE_DEFAULT_CALLER`
   goes, every importer is repointed and the map is redrawn.

So the token's one permitted subclass lives in `agent_runtime.serve.authorization.authority` (not `decision`): the
decision answers, the mint wraps it, and `permits` re-asks the decision.

## Security review

Fresh review agent (general-purpose, opus), given only this doc and the code paths, 2026-12-20. Its findings
and the answers, all folded into the sections above:

1. *Wrong refusal: in-process callers not listed* (first send place, staffing, the agent tool, edit copy, open_chat's
   raw `RpcCaller`, the CLI edit verb). Real. Answer: "Runtime steps that are not calls" (call door and body split);
   the CLI edit verb (`model_and_skills_commands.py`) mints like the other CLI verbs; open_chat passes authority.
2. *Other owner defaults survive.* Real. Answer: deleted in slice 3; `RpcContext.caller`'s stdio default kept and
   stated.
3. *Token check: `isinstance` passes a Mock; `object.__new__` skips the sentinel.* Real. Answer: exact-type check on
   the admitted subclass and on the answer, gate test widened, matrix case 9.
4. *"Minted only for the operator's shell" overstated.* Real (an agent's shell). Answer: sentence corrected, existing
   behaviour filed as a DEFERRED row, not worked here.
5. *Device revocation is not live in `permits`.* Real wording slip; behaviour is as today (the connection drops).
   Answer: wording corrected; no token liveness added (no behaviour change in this row).
6. *Tests calling handlers directly.* Real. Answer: one test helper under `tests/`.
7. *Reason words would be duplicated or imported upward.* Real. Answer: the reason words move to vocabulary.
8. *"Exactly one subclass" breaks a `sys.modules` purge.* Real. Answer: admitted by module name, replaced on re-import.
9. *Say `permits` re-asks `authorize_call`, not `authorize`.* Stated.

Checked and not real (the agent's own read): no new upward edge, channel ordering holds, a token cannot be reused for
another caller, no duplicated policy in the serve's own re-checks.
