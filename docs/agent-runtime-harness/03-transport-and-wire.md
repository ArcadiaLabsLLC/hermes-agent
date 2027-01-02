# 03 — Transport and wire

What a serve speaks today, ordered by subject: how a line reaches it, how it says what it is, who may call
what, how a client opens a direct connection to the process the chats run in, and what each family of calls
means. The rules a caller cannot read off a refusal are here. The names, tiers and parameters of the calls
are not repeated: `serve_methods/serve_rpc/method_manifest.py::manifest` sends them with every greeting.
Paths without a root are under `agent_runtime/`.

Neighbours: [04 — boot and lifecycle](04-boot-and-lifecycle.md) starts and stops the serve,
[05 — the chat turn](05-chat-turn-lane.md) runs a turn, [06 — office and board](06-office-and-board.md) owns
the map writes, [09 — multi-device](09-multi-device-runtime.md) owns pairing, credentials and grants. Four
families have their own page: [providers](runtime-provider-methods.md),
[local models](runtime-local-inference-methods.md), [speech](runtime-speech-methods.md) and
[text](runtime-text-methods.md).

## The serve and its lanes

`hermes harness serve` is one warm process that reads newline-delimited JSON, one object a line, from its
starter's pipe and from every socket connection. `serve_process/handle_message.py` sorts each line, in this
order:

| The line has | Lane | Answer |
| --- | --- | --- |
| a known `op` | ops | one or more frames `{event, …}` |
| a `result` or `error` and no method | the answer to a request the serve itself made of the client | none |
| `gw`, on a device's or a granted computer's connection | the [chat link](#from-a-device-the-chat-link) | `gw` frames |
| `jsonrpc` or `method` | the [method lane](#the-method-lane) | one JSON-RPC reply |
| anything else with an `argv` | the argv lane | `line`, `stderr`, then one `exit` |

A line that is not JSON answers `error: invalid_request`. A repeated `id` still in flight answers
`duplicate_request_id`. Requests run on four shared workers, and reads that ask for it on eight more
(`serve_process/request_pool.py`), so replies can arrive in another order than the requests.

**The argv lane** runs a command-line verb inside the warm process. Each request parses with a parser of its
own. Its typed `error` frame says what went wrong: `argv_root_unsupported` (not a `harness` command),
`argv_parse_failed`, `handler_exit` (with `code`) or `dispatch_failed`. Only `argv_parse_failed` proves that
nothing ran, so only that one may be replayed elsewhere. A request that stays quiet sends `request_progress`
after 15 s. The gateway listener refuses the whole lane, because a command line has no tier: a device refused a
method could send the same verb as `argv`. A phone's own serve runs only the two chat-turn
verbs on it.

**The ops** (`OPS_CONTRACT_VERSION` 1) are `ping`, `version`, `cancel`, `connections`, `stacks`,
`launcher_beat`, `play_sessions_pending`, `play_sessions_ack`, `drain`, `drain_if_idle`, `drain_for_restart`,
`stop_session_owner`, and `shutdown` on the pipe only (`op_not_available_on_socket` elsewhere). The gateway
listener answers three of them, `ping`, `version` and `cancel`, and refuses the rest
`op_not_available_on_gateway` (`OPS_GATEWAY_DENIED`).

- `ping` carries `busy`: `{long_runs, pending, work, discussions, held_by}`. `held_by` names what a restart
  would cut: `chat_turn`, `long_run`, `discussion`, `cron_job` or `unreadable`.
- `cancel` stops only a request still in the queue (exit 130). One that runs answers `cancel_denied` with
  `running`, an unknown one with `unknown`. A turn is stopped by the chat's own Stop, never here.
- `stop_session_owner {force, every_account}` answers `session_owner_stop {state, chats,
  other_accounts_chats, reason}`.
- `drain` over a socket needs `force: true` (`drain_requires_force`) and has a floor of 30 s on its deadline.
  While draining, a new request answers a `draining` frame and exit 75. What a drain waits for, and
  `drain_deferred`, are in [04](04-boot-and-lifecycle.md).

## The socket lane

`serve/socket/serve_socket/` owns every listener. A serve has two, over one implementation: the **local**
one, and the **gateway** one for other machines.

| | Local | Gateway |
| --- | --- | --- |
| Address | `127.0.0.1`, a free port | the host and port the person set, off by default |
| Transport | plaintext | TLS only, with the install's own certificate |
| Credential | the serve token of this store root | one device's, computer's, peer's or channel's own |
| Offers | every lane | the method lane, the chat link and three ops |

The local host is not a setting and must not become one: a wider listener needs a different credential, not a
different value in `SOCKET_HOST`. No listener sets `SO_REUSEADDR`: on Windows it lets a second process take the
port. The transport gets its store root from its starter and never works one out, or it could answer for
another store.

### The handshake

The server speaks first: `server_hello {nonce, boot_id, contract, hello_contract, algorithm}`. The client
answers `hello {op, client, client_build, proof}`. On the local lane the proof is the HMAC-SHA256, under the
token, of `v3|<port>|<nonce>` (`HELLO_CONTRACT_VERSION` 3). The token never travels, the nonce makes a
captured hello useless, and the port each end reads from its own socket stops an impostor from passing the
challenge on. The gateway proofs bind the caller's id as well and start with another prefix per kind of
caller, so none verifies as another; they are in `devices/serve_gateway_auth/proof.py` and
`devices/gateway_peers/trust_store.py::peer_proof`.

A gateway hello carries exactly one credential. A frame that names two is refused rather than ranked
(`serve/socket/serve_socket/client.py::_credential_kind`). The one pair allowed is a joining install's
`peer_code` with the `peer_install_id` it asks to be known by.

A refusal is one frame with a `reason` from `serve/socket/serve_socket/vocabulary.py`, then the connection
closes: `hello_required`, `hello_malformed`, `hello_too_long`, `hello_timeout`, `bad_proof`,
`too_many_connections`, `too_many_pending`, `rate_limited`, `handshake_throttled`, `draining`,
`tls_handshake_failed`, `external_access_off`, `device_account_unbound`, `account_signed_out`,
`reverse_lane_refused`, `reverse_lane_absent`.

| Limit | Value |
| --- | --- |
| Connections, and connections before their hello | 32 and 8 |
| Failed proofs or bad hellos | 5 in 10 s, then `rate_limited` |
| Hello timeouts | 16 in 10 s, then `handshake_throttled` |
| Hello deadline, write deadline | 5 s, 10 s |
| A request line | 1 MiB; more only for a picture or file in a `gw` frame, from a caller who may send one |
| A frame the serve writes | 64 MiB |

Only a failed proof or a bad hello counts against the caller. A refusal about the serve's own state (full,
draining) never does, or a waiting client would keep itself locked out.

A hello can also give its connection another use. A device or computer that adds `pair_call` makes it
[the call](#the-call-one-connection-between-two-devices); a local program that sends `call_attach: <far
install>` gets one lane of a call that is up.

### One owner per store root

One process owns `serve_socket.lock` of a store root. Its sidecar `serve_socket.owner.json` says who:
instance, `draining_at`, the starter's spawn token, and the `install` and `gateway` blocks. A serve that
finds a draining owner waits up to 25 s for the lock; one that finds a dead owner takes over and says so in
`took_over_from`. A `--service` start that loses sends `serve_owner_exists` and exits 0. Any other loser
serves its pipe only and its `socket` block names the holder in `lock_held_by`.

A client finds the socket through the serve registry (`resolve_socket_target`), which offers only rows whose
process lives unless the caller asks for stale ones. `HERMES_HOME` and the store root are inputs of the
start; a client reads the `runtime_root` in the greeting instead of assuming one.

## The greeting

| Frame | When | Says |
| --- | --- | --- |
| `ready` | once, on the pipe | process, build, `runtime_root`, `namespace`, `boot_id`, starter, the token file's path, and the blocks below |
| `hello_ok` | once per socket connection | the same facts for that connection, `draining`, `build_mismatch`, and what only this hello earned |
| `version` | whenever asked | the same facts now, with `owner_bound` (the starter still lives) and the open `connections` (not on the gateway) |

Each carries `rpc` (the method manifest), `ops`, `install` and `gateway`; `ready` and `version` carry
`socket` as well. The builders are `serve_process/ready_frame.py`,
`serve/socket/serve_socket/handshake.py::_hello_ok_frame` and the `version` op.

- **`install`** `{install_id, display_name, state}` names the runtime you reached. It never authorises: the
  id is no secret. `state` is `loaded`, `minted` or `error:<reason>`. It is read once per boot from
  `gateway/install.json`, so a rename shows after a restart.
- **`gateway`** states the outcome of the other listener: `listening`, `disabled`, `socket_unavailable` or
  `error:<Type>`, with what that listener can do.
- **Only on `hello_ok`:** `paired {device_id, tier, device_token, …}` or `peered {peer_install_id,
  peer_secret, expires_at}`, the one frame that ever carries a new credential; `access`, on a remote
  connection; `gateway_frames: 1`, when this connection may use the chat link.

**What the greeting says of the chat owner:** nothing but that `gateway_frames`. The chats run on a
thread of the serve ([04](04-boot-and-lifecycle.md)), which can still be starting, or have failed to start, while the
serve is up; or another Hermes on this computer holds them. Ask for it with
[`runtime.gateway.attach`](#the-engine-door), read a running reply off `ping`'s `held_by: chat_turn`, and
the loaded engines off `runtime.engines.in_use`.

## Capability advertisement: the manifest and `ops`

`rpc` is `{contract, methods, params, required, limits, permission_modes}`.

| Key | Meaning |
| --- | --- |
| `contract` | an integer, 1. It moves only when an old client would misread an answer |
| `methods` | every registered name. A client asks for a feature by the name being here |
| `params` | the keys a method honours, for the methods that declare them |
| `required` | the keys a call must send, for the realm and discussion families |
| `limits.operator_text` | `{max_length, unit}`, the longest operator text any door admits, in `unicode_code_point` |
| `limits.files` | `{max_count, max_file_bytes, max_total_bytes, media_types}` for attached files |
| `permission_modes` | the modes a chat may be set to |

A client copies none of these numbers. A family that this install cannot run is absent: a phone's bundle has
no Work, batch, local-model or messaging calls (`rpc_methods/lazy_families.py`). The manifest carries no
tiers; a caller learns its reach from its own tier in the hello and from `scope_denied`.

`ops` is the same idea for the op lane. A wire change is additive: a new method, key or optional parameter
does not move `contract`, and a reader ignores what it does not know.

## The method lane

JSON-RPC 2.0. `@method(name, tier=…)` in `rpc_methods/` registers a call; a missing or unknown tier fails the
import. A notification from the serve is a frame with a `method` and no `id`.

| Code | Meaning |
| --- | --- |
| -32600 | not a request, or the call cannot run on this transport |
| -32601 | `unknown_method`, with the names that exist |
| -32602 | bad parameters |
| -32000 | `handler_failed` with the method and `error_class`, never the text of the fault |
| 4001 | not there, or not yours to know about |
| 4090 | a conflict: something moved, is busy, or is not allowed in this state |
| 4130 | `response_too_large`: a Console read over 900 KiB |

Branch on `error.data.reason`, never on the message. Whether an unknown parameter is ignored or refused is
the method's own choice, so send only what the manifest lists. `origin` is an optional correlation token for
the log. An `execution_id` naming another process than the one that answers is refused
`execution_identity_mismatch`.

**Deferred answers.** A handler that waits on a disk, git, another process or another machine hands the work
to a worker (`defer_or_inline`, `defer_or_refuse`, `defer_read`, `defer_answer`) and the reply comes later under the same
`id`. A client must not read arrival order as anything. `defer_or_refuse` answers `runtime_stopping` during a
drain.

### Who may call

The dispatcher builds the caller from the connection; no parameter names it.
`serve_methods/authorization/decision.py::authorize_call` decides in this order:

1. A name in `LOCAL_CONSOLE_METHODS` answers only this computer's own pipe or token connection. The set
   (`serve_methods/authorization/method_tables.py`) holds what moves this machine itself: the active
   workspace and realm, listeners and pairing, folder binding and recipes, stored credentials, the engine
   door, `runtime.flow.apply`, workspace archive and delete.
2. With **Allow access** off, a paired device or peer gets `access_off`, except for `peer.ping`,
   `peer.announce` and the reverse calls `offer`, `withdraw` and `held`, which let a phone keep its own
   offer straight.
3. A channel credential may call `runtime.channel.message` and nothing else.
4. A paired install may call the seven names of `PEER_METHOD_ALLOWLIST` and nothing else, reads included.
5. A `read` method answers every caller that got this far. A `console` method needs a device of the console
   tier or a computer the phone granted its account.

Steps 3 and 4 must stay before 5: a peer or a channel tested after it would hold every read there is. The tier
says what a call wants: `read` for one that changes nothing, else `console`. Handing out a file's bytes is
`console` too, though it changes nothing.

Every other refusal is `scope_denied`. An unknown kind of caller is refused every method.

### Whose facts an answer holds

A paired device is held to the account its pairing bound. The dispatcher puts that `client_scope` on the
call, refuses another one, and drops `all_accounts`. A granted computer needs its live account binding
(`device_account_unbound`). Answers and pushes stop the moment a pairing is gone.

`rpc_methods/account_fence.py` and `workspace_access/access.py` apply one set of rules:

- **The operator** is a fact about the connection: this computer's console and pipe. No parameter makes a
  caller one. The console naming no account reads everything; naming one, it reads that account's chats and
  realms.
- **A workspace with no server realm** is read by every account paired here and changed only by the operator.
- **A workspace in a server realm** needs that account's live membership to read, and its `publish` right to
  change anything or to run an agent in it. A member who may only pull runs nothing.
- **What you may not read does not exist**: each method answers its own "not found". A membership the backend
  could not check is `membership_unavailable`: retry, and do not take it for a no.
- A list built for an account is filtered before its limit applies and says `complete: false` when a
  membership was unknown.

`runtime.realm.rights.set {client_scope, rights}` is how the Launcher tells the serve which realms its
signed-in account may only read; `rights.get {realm_id}` answers `{only_read}`.

### The authority a guarded feature takes

The policy lives in `serve_methods/authorization/`, and no feature below the serve imports it. A feature that
runs a guarded call takes an `AuthorizedCaller` (`vocabulary/call_authority.py`) and asks
`authority_refusal(authority, method=, tier=)` before it reads or writes. Only
`authorization/authority.py::authorize` makes one, with its yes. It asks the policy again each time, so Allow
access switched off counts at once. Anything else in its place, or nothing, is `scope_denied`: a missing caller
never means the machine's owner.

A `harness` verb typed in the owner's own shell runs as this computer's console. From an agent's shell it is
handed to the live serve with the turn's token and runs as whoever started that turn; without a token or a
serve it is refused (`hermes_cli/harness_parts/cli_authority.py`).

A step of something already decided (the first send's placement, the copy an edit makes) calls
`agent_lifecycle/perform.py::place_agent_seat`, which asks nothing. `test_call_authority.py` lists who may.

## The gateway listener

It opens only in the serve that holds the store root's socket lock; elsewhere the `gateway` block says
`socket_unavailable`. `listening` proves the port is open here, not that another machine gets through a
firewall.

Three console-only calls switch it (`rpc_methods/gateway_peers.py`,
`serve/lifecycle/gateway_listener/reconciler.py`). None restarts the serve.

- `runtime.gateway.listen.set {listen, port?}` saves an IP address, or false, and moves the listener. `true` is
  refused: the person has to say which interface. A port left out keeps the saved one. The answer
  is the saved setting with `desired`, `effective`, `revision` and `reconciliation {status, reason}`. The new
  listener is up before the old one closes when the two can stand side by side. Reasons include
  `address_in_use`, `address_unavailable`, `certificate_unavailable`, `superseded` and `draining`; a serve
  without the root's lock answers `socket_unavailable`. A certificate that cannot be made means no listener,
  never one in the clear.
- `runtime.gateway.listen.subscribe {}` gives that snapshot and then `runtime.gateway.listen.changed`. An
  accept loop that dies is reopened after 0.1, 0.5 and 2 s, then reads `recovery_exhausted`.
- `runtime.gateway.access.set {allow}` is Allow access, answered `{access, changed, closed}`. A change closes
  every remote connection. If "off" cannot be saved, the listener is withdrawn anyway.

`runtime.gateway.turn_token {origin: local | paired_device | nobody, session_id}` lends a short secret, good while the
connection lives, with which a turn started elsewhere reaches this Launcher's app functions. The serve keeps the
turn's chat with it (`nobody`, a guest's turn or another agent's request, gets that and nothing else); a changing `harness` command in the turn's shell asks `runtime.gateway.turn_chat {token}` which
chat that is. Not a fault: with no serve running, an agent changes nothing through its terminal in the chat of your
own terminal either, and is told so; your own shell is never asked.

Pairing, introductions, device removal, peers, and the offer and grant between a phone and a computer are
calls of the same prefix; [09](09-multi-device-runtime.md) says what they mean.

### What a paired install may ask

`peer.ping`, `peer.announce`, `peer.roster.list`, `peer.thread.read`, `peer.media.get`,
`peer.agent_chat.execute` and `peer.agent_chat.cancel`. The far install is taken from the proof of its
connection; a parameter cannot name another, and a caller that is no install is refused
`peer_identity_required`.

`agent_requests/agent_request_route.py::route` decides where an agent's request goes. A bare name is an agent
here. An address `machine:…/namespace:…/persona-instance:…` goes to that machine if it is paired and shares
the namespace. Else the sender gets `not_an_address`, `malformed_address`, `other_namespace` or
`machine_not_paired`, before any dial.

`peer.agent_chat.execute` is acknowledged when the far install takes the request; the answer comes later as a
message of its own. The sender keeps a note of each request until the answer is in its chat, so a restart
loses none. A dial that fails settles it `peer_unreachable`. A repeat of the same `turn_request_id` is
answered from the far install's record and never runs twice. `cancel {dispatch_id, reason?}` ends the turn
there. The chain of who asked whom does not cross installs, so a loop A → B → A is not detected.

### The call: one connection between two devices

When only one side can dial, both directions share its connection (`peer_calls/pair_call/`). The dialer's
hello offers `pair_call {call, install}` and the listener answers `pair_call_accepted {call, install
{machine_id, namespace, install_id}}`. From then on the socket carries envelopes `{lane, to, install, …}` and
either end opens lanes on it: `ctl: lane_open` with a purpose, `line`, `ctl: lane_close`. A frame addressed
to another machine, namespace or install is dropped and logged (`pair_call_machine_mismatch` and its two
siblings).

| Method (this computer or phone only) | Does |
| --- | --- |
| `runtime.gateway.call.dial` | keeps a call up to an install: address, pinned fingerprint, token, `machine_id`, and one of `device_id` or `computer_id`. Answers `{far_install}` |
| `runtime.gateway.call.hangup {install_id?}` | stops one dialer, or all. `{stopped}` |
| `runtime.gateway.call.calls` | `{calls, dialing, listening}`: open calls, each dialer's state and last failure, the listener |
| `runtime.gateway.call.listen {host?, port?}` | a phone's own listener for a computer it granted. `{outcome, host, port, cert_fingerprint}` or `listener_unavailable` |
| `runtime.gateway.call.unlisten` | closes it |

- A dialer waits 1 s after a drop, doubling to 30 s. A wrong certificate, machine, namespace or install stops
  it for good, with that reason in `calls`.
- Two calls between the same two installs collapse to one: the call of the lower install id stays, or the
  newer of two from the same dialer. The loser closes `duplicate_call`.
- When the call ends, a program attached to it sees its socket close, and the serve's own open requests settle
  as `{ok: false, reason: link_closed, dispatched: true, confirmed: false}`: it may have run, so ask before
  repeating.
- A local program uses the call by sending `call_attach: <far install>` as its hello; it then speaks to the
  far serve as if it had dialled it. With no call up it gets `reverse_lane_absent`.
- `runtime.lists.changed {kind: calls}` tells the operator's connections when a call comes or goes.

### A phone's in-app Hermes

Hermes runs inside the phone's app process (`serve_process/in_memory.py::EmbeddedServe`). It is the same
serve loop over an in-memory pipe, so an app talks to its own agents with the same lines, and it has no
socket or gateway listener. A line that starts `{"gw"` goes to the session authority, which runs in the same
process; one that died is reopened after 0.5, 1 and 2 s and else answers `authority_unavailable`. For the
native half of the app there is one door, a socket file `call.sock` only this user can open, which takes
`call_attach` and nothing else.

- **As a caller** the phone dials a computer with `call.dial` and speaks to it as a paired device.
- **As a serve** it answers a computer it granted, over that call or its own `call.listen`. The computer is
  held to the account it was granted for, at the console tier.

## The CLI's way to a live serve

A `harness` command that has a warm path asks the running serve first
(`serve/socket/serve_socket/cli_route.py::relay_argv`). The outcome is `served`, `no_serve`, `unreached`
(nothing was sent) or `refused` (sent, and not finished). When the command may then run in its own process
depends on what it is (`FallbackPolicy`):

- a **read**, after anything but `served`;
- a **turn**, after `no_serve` or `unreached`;
- a **write**, only after `no_serve`: a serve that may have taken it must not be written beside.

## The fork boundary

`agent_runtime/` is the fork's. Upstream files are edited additively, through the doors in
`agent_runtime/upstream_doors/`, and each has a row in the
[upstream footprint ledger](planned/upstream-footprint-ledger.md). The rules are in the
[fork-extraction runbook](reference/fork-extraction-runbook.md).

## MCP

`hermes harness …` never runs MCP discovery, because every command would pay the connect time. The agent
entry points do (`mcp/lane.py::MCP_REGISTERING_LANES`). A persona turn gets its servers by admission
(`mcp/admission/`): only what the profile declares, resolved per run. Registration is one at a time, because
the tool registry belongs to the whole process; a second one that waits too long is refused
`mcp_admission_lane_busy`. A server's tools stay registered between runs while its session, tool list and
config are unchanged, and `scope_toolsets_to_admission` hides them from every run that did not admit them.
What a persona may be admitted to is in [05](05-chat-turn-lane.md).

## The engine door

The chats, their turns and their events live in the **session owner**, upstream's gateway on a thread of the serve
([04](04-boot-and-lifecycle.md)). A client that shows a chat talks to it directly, on a socket of its own. The serve's
line opens the door; it does not carry the chat.

### From this machine

`runtime.gateway.attach {}` (this computer only; `rpc_methods/gateway_actions.py`,
`serve/lifecycle/gateway_attach.py`) starts or finds the owner and answers:

```json
{"url": "ws://…", "protocol": "…", "ticket": "…", "expires_in": 30,
 "endpoint": {"control_home": "…", "profile_id": "…", "instance_id": "…", "authority_epoch": 1,
              "sessions_only": true}}
```

The client opens the WebSocket itself, with the ticket, within 30 seconds; a new connection needs a new
ticket. An owner that cannot be reached is 4090 with `{state, reason, detail}`.

With the reason `owner_not_ours` another Hermes keeps these chats and the answer also holds `owner`: `{kind: service |
terminal, pid, started_at, chats}`, `chats` being how many of them answer now. `service` is one that a manager would start again
(`owner_change.py::_a_manager_keeps`), and one of which that cannot be read. Nothing stops it by itself. Once the person
agreed, `runtime.gateway.stop_other {pid, started_at, force}` (this computer only) ends that one and no other. It answers
`{state, chats, reason}`:

| `state` | What it means |
| --- | --- |
| `gone` | it ended: attach again |
| `replying` | it answers in `chats` chats and nothing was done; `force` cuts them off |
| `changed` | another one is there now: attach again and ask the person about that one |
| `still_here` | it did not leave: `owner_did_not_leave`, or `owner_silent` (it does not say what it does) |

On that connection the client speaks upstream's session calls (`session.*`, `prompt.*`, `approval.respond`, `clarify.respond`, `subagent.*`).

The harness plugin adds these there, all under `plugin.eternia-harness.`:

| Call | For |
| --- | --- |
| `chat_owner.acting {client_scope}` | names the account this connection acts for, once (`account_already_named`) |
| `chat_owner.stamp`, `.move` | gives a new chat its account and agent, or moves it to another agent |
| `chat_owner.readable`, `.archived`, `.adopt` | which chats an account may read, its archived ones, and taking over an old one |
| `chat_owner.waited`, `.waited_shown` | messages an older chat's queue still held when it was brought over, and marking them seen |
| `chat_page` | [the end of a chat, and older parts](#reading-one-page-of-a-chat), in the shape a timeline is built from |
| `turn_facts` | who sent a turn and what it cost; `held_before: [{id, name, until}]` of a chat that moved: who held it before, each until that time (Unix seconds); `refused_calls: [{tool_call_id, code}]`, at most the newest 1,000: the calls Hermes refused, which `session.resume` does not name; never told to a paired device, whose rows say it themselves |
| `submission.lend` | what a submission needs beyond its text: skills, model text, a course credential |
| `running.turns`, `.stop_call`, `.background_call` | what a running turn is doing, and stopping one tool call of it or leaving it in the background |
| `suggestion.request` | [a follow-up suggestion](#optional-console-follow-up-suggestions) |
| `app_functions.declare {tools}`, `.answer` | tells this client's [app functions](#launcher-generated-output-invocation-identity) and lets it answer them; for a connection that named its account, `declare` on a chat nobody has written in also builds its agent ahead of the first message (`turn_run/ready_agent.py`) |

After `acting`, only a closed list of verbs and parameters is let through and every chat named is checked
against that account (`chat_binding/acting_account.py`): `method_not_allowed`, `invalid_params`,
`conversation_owner_changed`, `not_found`, `conversation_owner_unreadable`.

`runtime.loaded_code` (this computer only) lists what those same processes hold in code: `{contract, processes: [{process,
modules, bytes, owners, packages: [{name, owner, modules, bytes}], kept}]}`; `bytes` is the source's size, not memory. `kept` is
what they keep in memory (`observability/kept_memory.py`): `{private, memory, libraries, counts: {agents, built, messages, threads, store_files},
code: {ours | engine | libraries | python: estimated}, packages: [[name, owner, estimated]], copies: [{name, files, copies, extra, estimated}], lists: [{name, entries, estimated}], agents: [{agent, built, messages,
estimated: {messages, tools, prompts, rest, and by its own name any other part of 100 KB or more}}], looked_ms}`. `private` is what the process alone holds, null where the system does
not say; it and the counts are exact; a count is null where an update renamed what is looked up. `estimated` is bytes, each object counted once, so the estimates add up and what `private`
has beyond them is not named. `libraries` is about what libraries keep for themselves outside Python's objects, databases above
all (each open one 0.3 MB for its tables' description and up to 0.5 MB of pages): a part of `memory.objects`, null elsewhere than on
Linux. In `lists`, `sys.intern` is Python's table of names. `memory: {objects, threads, free, not_named, files_here, files_shared}` is bytes of all that is in
memory and adds up to it: in use by Python and libraries, stacks, given back and kept for later (at most), what none of these
explains, and of program and library files what only this process has open and what another has too; a part can go from the
second to the first because the other ended, without growth. Elsewhere than on Linux it is `{not_named, files_shared}`, or null. `copies` is code loaded more than once, `extra` the modules more than needed; `lists` the largest
lists held by a module; `agents` carries a number for each, in the order they came, never a name or a home.

`runtime.jobs.record {record: start | clock | stop, recording: <8 to 32 hex digits>}` (this computer only) is what
Hermes works on while Eternia's Insights records. Each answer is `{contract, programs: [{program: serve, life,
now_ns, since_ns}]}` on `time.monotonic_ns`; `life` is another one in each process, `since_ns` is when it began to keep this
recording, null where it does not. `recording` is the recording's identity: a start or a clock under the same one loses
nothing. The stop adds `lost`, `names` and
`jobs: [[name, rank, asked, waited, ran, parent, cpu, end, kind, thread, stood]]`, times in microseconds
(`observability/work_record.py`). Each `look_ms` a thread looks what the open steps wait for (`observability/work_looks.py`):
`stood`, there only where a look found the step open, is microseconds: `[waiting for the interpreter's lock, for something
outside, for what is not known, running]`. Each look stands for the time since the one before, so what it adds up to is how much of
`ran` was looked at; the rest nobody saw. How long a step waited is `ran - cpu`; `stood` says only for what. From the same looks come lines beside the steps: `memory.sweep.young|middle|full`, which
stops every thread of the program; `loop.held`, an event loop that answered nobody for 50 ms or more, with what ran on it as its
step; `unnamed.<module:function>`, what a thread computed outside any step; the 250 longest of the last two, the others counted
in `left_out`. `parts: [[module:function, microseconds]]` is where in our code the threads were found computing, `unseen` what
was over before the look. `look_cpu_us` is what looking cost. `grown`
is what came into memory: `{private: [then, now], memory: {part: [then, now]}, kinds: {modules | built | messages | threads | store_files: [then, now,
estimated bytes more]}, lists: [[name, then, now, estimated bytes more]], looked_ms: [at the start, at the stop]}`, null for what was not weighed within two seconds; both looks lie
outside what is recorded. Also
at the stop: `start: {created, steps: [[name, began, ran]]}`, the process's own start, kept whether or not
anybody records (`observability/start_record.py`); and `{program, life, gone: true}` for one that joined and does not
answer any more, so its jobs are lost. A recording nobody asks about for ten minutes ends by itself.

`runtime.engines.in_use` (this computer only) lists the engine processes: `{contract, processes: [{process:
serve | chats, this_install, answered, restarts_when_idle, engines, problems, ran}]}`.

### From a device: the chat link

A paired device or a granted computer reaches the same owner through the connection it already has. It sends
`{"gw": <JSON-RPC frame>}` and gets `{"gw": …}` back, when `hello_ok` said `gateway_frames: 1`. The serve
dials the owner for the account and stands between (`serve_process/gateway_relay.py`, `gateway_gate.py`):

- Only the verbs and parameters of `gateway_verbs.py::DEVICE_VERBS` pass, each with its own tier.
- The chat must be the account's, and its agent one the account may read. What a chat of another account
  answers is `conversation_owner_changed`; what a hidden agent answers is `profile_not_available`.
- A device may steer only a turn its own account started (`turn_of_another_sender`).
- `session.mutate` takes `rename`, `archive`, `delete`, `model`, `reasoning` and `rewind`.
- Answers and events lose local paths and secrets on the way out (`gateway_view.py`).
- `{"gw_end": <reason>}` ends the link: `gateway_unavailable`, `owner_gone` or `unpaired`. The connection
  itself stays, except after `unpaired`; the next `gw` frame dials again.

## Chats

### The chat list, by last use

`runtime.operator.conversation.list` (console; `chat_history/instance_history.py`) takes `install_id`, and
`client_scope` unless the operator asks for `all_accounts`. It narrows by `persona_instance_id`,
`persona_id` and `query` (200 characters), and shows archived chats with `include_archived` or
`archived_only`, not both. `limit` is 1–100, default 50.

The order is the time of the last message said in the chat, its compressed continuations included, or its
start when nothing was said. The answer is `{conversations, next_cursor}`; send the cursor back as `before`.
The first page also brings up to 50 chats that run or wait right now, wherever they would fall in the order.
Each row says `readable`. Refusals: `installation_required`, `invalid_history_query`,
`client_scope_required`, `invalid_history_cursor`, `session_db_unavailable`, `instance_roster_unreadable`.

`runtime.persona.chat.get {session_id}` answers one row by its id alone, with the agent and workspace that
hold it and the account that owns it (`client_scope`, absent when none is recorded). `session_not_found` means no such chat, or not yours.

### Reading one page of a chat

`session.transcript` is a call of the [engine connection](#the-engine-door), not of the serve
(`gateway/session_stored_reads.py`). It reads the saved chat without opening it, so a client can fill a
screen before it attaches.

| Parameter | |
| --- | --- |
| `session_id` | the chat; `profile` when it is not the connection's own |
| `order` | `oldest` (default) or `latest`, the direction the pages walk |
| `limit` | 1–500 rows, default 100. A page also stops at 2 MiB |
| `cursor` | the last answer's `next_cursor` |
| `subagent_id` | a helper's own transcript |
| `inline_images` | pictures inside the rows; not for a device |

The answer is `{session_id, rows, next_cursor, reset}`. `reset: true` means the chat changed under the cursor
and these rows start over: replace what is shown. With `oldest` the last page still gives a cursor, which
later returns what was added. To follow a running chat, attach with `session.resume {omit_messages: true}`
and catch up with `session.events.since`.

`plugin.eternia-harness.chat_page {session_id, limit?, cursor?}` (`chat_history/chat_pages.py::read_chat_page`)
reads the end of a chat, and older parts by cursor, with rows in the shape `session.resume` gives them: tool calls,
tool results and which call each belongs to, which `session.transcript` leaves out. A timeline is built from this one.
`limit` is 1–500, default 200. A page is read on until it begins with the message its first turn answers, to at most
2000 rows. `next_cursor` is null once the first row is there. A row with `archived: true` was summed up later: show
it, but do not offer undo, retry or rewind on it. A paired device may send this call too.

#### A call that did not run

A refused call is on the stream like one that failed: `tool.start`, `tool.complete` with `is_error: true` and the reason in
`result.error`, then `plugin.eternia-harness.tool.extra {tool_call_id, refused}`. Its row in a chat page has the same
`refused`. It comes from a record Hermes writes as it refuses the call (`turn_run/refused_call_records.py`), never from the
row's text: a call that is not in the record is an ordinary failed one, whatever its result says
(`chat_tools/refused_calls.py` decides the reason):

| Field | Says |
| --- | --- |
| `code` | `level` (the chat's level), `switched_off` (a person's switch), `held_back_by_install`, `cannot_run` (the tool needs something here), or `other` (any other guard) |
| `text` | one sentence, the one the agent was told |
| `level` | the chat's level at that moment, for `code: level`; else null |
| `group` | the toolset the tool is in; for a switch, the one that is off |

In the tool list, a tool that cannot run here has `needs {code, text}`: `running_chrome` or `setup`, and what to do about
it. `restorable_via` is the setting that changes a row. A tool that is always sent has it only when the config's
`tools.tool_search.never_defer` names it; without it Hermes always sends that tool.

### Console history: reviewed Redo

`runtime.operator.conversation.history.*`, `.undo.*`, `.redo.*`, `.checkpoint.*` and `.turn.changes`
(`rpc_methods/operator_history.py`) preview first and apply what was previewed. `checkpoint_store_busy` means
try again.

- **Redo** gives the last finished Undo back once, in the mode it was made in (chat, files or both), for seven
  days (`chat_undo/operator_redo.py`). A newer Undo replaces it. `redo.available` looks at no files;
  `redo.preview` answers a `preview_token`, which `redo.apply` needs with a new `operation_id`. Refusals:
  `redo_unavailable`, `redo_expired`, `history_changed`, `workspace_changed`, `restore_conflict`.
- **Files go first, then the chat.** When the files did not finish, the state is `partial`: `undo.recover`
  ends it with `direction` `finish` or `rollback` and the `recovery_revision` that `undo.status` gave. Both
  serve Undo and Redo. No model runs in any of this.

### Operator text admission

A composer reads its limit from `rpc.limits.operator_text` and refuses before it sends. The server's own
refusal, `message_invalid`, is final. The number has one owner, `chat_media/operator_message.py`.

### Operator model selection

`runtime.operator.conversation.models` answers `{…settings, read_revision, facts}`. `facts` holds the offered
`models`, the current and the default one, `can_save_model_default`, `can_reset_model_override`,
`model_is_default`, the thinking level and where it comes from, the picture mode, the lane that pays for the
next turn, token `usage`, and `provider_usage` per provider.

The pick itself is the session owner's `session.mutate`.

Compare `read_revision` only within one connection, account and chat, and drop a read older than one you
have.

`runtime.operator.conversation.controls` and `.control.set` read and set `approval_mode` and
`service_tier`. A write names the provider and model it was decided for and is refused `model_changed` when
they moved; other refusals are `setting_managed` and `setting_unavailable`.

`.controls` also answers the facts kept on the chat (`chat_settings/`): `standing_rule`; `scene`, a list of
`{by, text, revision}` whose `text` is null once cleared; `setup`, `{memory, narrators, revision}`; and `story`, true,
false, or null when it cannot be told. `runtime.persona.chat.scene.set` and `.setup.set` change them. `by` is a writer's
stable id and no name to show: `you`, or a kind and an id in small letters, digits and `-` (`world:mission-control`);
`narrator:` is Hermes' own, refused `scene_writer_refused`. At most 16 beside `you` have a part with text, and at
most 64 ever had one (`scene_writers_full`), and a scene has at most 2,000 characters over all parts (`scene_too_long`). A chat that goes on from another (upstream's
branch, `/new`, a helper's) starts with its `setup` and not its `scene`; a branch made in Eternia keeps both.

How much an agent of a shared realm may do in a chat is the realm's to set, whoever's the chat is: `.level.set` and an
`approval_mode` of `.control.set` answer `role_insufficient` to an account that may not publish the realm
(`chat_history/agent_reach.py::level_change_refusal`). This computer's own account is refused the same way where it is
known only to read the realm, and so is its rename of a workspace there, a new or moved-in one, and a level change
(`rpc_methods/account_fence.py::where_it_may_publish`).

`runtime.operator.conversation.level` answers how much the chat's agent may do, as one choice over its permission mode
and its approval mode (`chat_verbs/chat_level.py`):

| `level` | The agent |
| --- | --- |
| `look` | reads everything and changes nothing |
| `every` | has all tools and asks before each flagged step |
| `unsure` | has all tools and asks when Hermes is unsure |
| `never` | has all tools and does not ask; the hard floor and the deny rules stay |
| `custom` | has a pair that is none of these; it is read, never set |

Beside it: `default_level` (the agent's own), `is_default`, `levels` (those that can be set here), `writable`,
`locked_by` (`managed` when the install manages its settings) and `lifted_replies` (how many replies may still go past
the level). `.level.set` takes `level`, where null goes back to the agent's default, or `allow_next_reply: true`, which
leaves the level and lets one reply use all tools. Both settings are saved or neither. It answers the level as it then
is, and the chat's readers get `permission_changed`. Refusals: `invalid_level`, `setting_managed`,
`setting_unavailable`, `permissions_unreadable` when the file of chat permissions is damaged (every chat then reads
`look`, and the file is not written over), `conversation_busy` for a level other than `look` while the chat replies, and
`discussion_has_no_next_reply` for `allow_next_reply` on the chat of a discussion's member: no message there is a
person's own to it, so nothing would use it.

### One chat's own Chrome

`runtime.operator.conversation.chrome.connect` (the conversation's identity and `connect`) starts a Chrome for that chat,
or with `connect: false` closes it (`chat_tools/chat_chrome.py`). It is for the console of the computer the agent runs on;
anyone else is refused `only_on_this_computer`. It answers the identity and `chrome {state, code, text}`, and an agent's
detail asked for with a `session_id` has the same at `turn_tool_context.tool_surface.chrome`:

| `state` | `code` |
| --- | --- |
| `connected` | null |
| `can_connect` | null, or `chrome_did_not_start` right after a start that failed |
| `cannot_connect` | `chrome_not_installed`, `address_set_by_hand`, `chrome_flags_set_by_hand`, `browser_tools_missing`, `chat_in_a_discussion`, `only_on_this_computer` |

Only the chat's own turns reach it, whoever starts them: not another chat, a helper, a review, a side question, a
discussion or a schedule with a chat of its own. It raises no level and turns no toolset on. Its address stays in the
memory of the process that runs the chat; page code the agent runs has it, and so has any program of the same user on this
computer that runs a command or reads a file (the browser's folder and the page tool's own log name it). The Chrome is an installed one on a new folder and a port it picks; a second press starts no other. It is closed
with `connect: false`, within some seconds of the chat being archived or deleted, and when that process ends; a Chrome
somebody closes is not started again. Each time the chat's readers get `tools_changed`. Other refusals: `invalid_connect`,
and `profile_unavailable`.

### An agent's toolsets, on and off

`runtime.persona.toolset.list {persona_id, client_scope?}` answers `toolsets`: one row for every toolset the agent has or could have
here, on every edition (`chat_tools/bundled_toolsets.py`).

| Row field | Says |
| --- | --- |
| `toolset`, `tools` | its name, and the names of its tools |
| `on` | whether the agent has it |
| `off_by` | `person` (switched off here), `install` (this edition holds it back until a person allows it), or null when on |
| `locked` | `toolset_always_on` for the one that asks its person questions, or null |

`runtime.persona.toolset.approve {persona_id, toolset | toolsets: [names], mode: grant | revoke, reason?}` switches one
on or off, or several together: all of them or none. It answers `toolsets`, the rows after the write. A toolset that
stands as asked already is no refusal and writes nothing. Refusals, with the `toolset` they are about:
`toolset_always_on`, `toolset_not_the_agents`, `persona_not_found`, and on the bundled edition `toolset_no_platform` and
`toolset_not_shipped`. A change is one `runtime.lists.changed {kind: agents, persona_id}` for each persona it holds for.

The switch belongs to the profile the persona is bound to: it holds for every agent on that profile, another persona's
too, in every chat, from its next turn. Personas bound to no profile share the base profile's. The list names those
agents: `shared_with`, the `persona_instance_id` of each the asker may read, and `agents_unseen`, the number of the
others. A paired device may switch only where its account may publish every shared realm that holds one of them; else it
is answered `persona_not_found`.

### Operator thinking capability facts

Each offered model carries `reasoning_capabilities {provider, model, state, levels, default_effort,
provider_default_effort, source, api_mode, descriptions, unrecognised_levels}`, resolved in the agent's own
profile with that model's endpoint and mode (`providers/reasoning.py`). `state` is supported, unsupported or
unknown. Null `levels` means not known, which is not the same as none. `unrecognised_levels` are the
provider's own words this runtime cannot send. Reading them never fetches a catalog or a credential.

### Waiting approvals

`runtime.operator.conversation.approvals` lists what a chat waits on: `id`, `command`, `description`, `choices`
and `expires_at`, with secrets taken out. `choices` has `once` and `deny`, and in a person's own chat also
`session`: this kind of step in this chat, until its approval mode is set again
(`chat_turn/engine/standing_answers.py`). `summary` says in plain words what the step does, worked out by rule
from the command (`chat_settings/approval_summary.py`): one sentence of its own when a rule covers the whole
command, else what the command was flagged for and that it may do more; it is left out for a flag nobody wrote
words for. Whoever answers in the chat reads the same sentence there, on this computer and on a paired device:
upstream's `approval.request` and the `prompts` of `session.resume` have a closed shape, so it comes as
`plugin.eternia-harness.prompt.extra {prompt_id, summary}` just after the request, and as the `prompt_extras` of a
`chat_page` for a chat opened later, a list of the same rows. No words, no row. With `{scope: "install",
install_id, client_scope}` and nothing else it lists every waiting chat of the account, each row with its
`session_id`, `persona_instance_id`, `persona_id` and `workspace_id`. If one queue cannot be read the whole answer
is `approval_inventory_unavailable`, never a shorter list.

Answer with `runtime.operator.conversation.approval.respond {approval_id, choice}` on that exact chat. A choice that was
not offered is `invalid_approval_response`.
`approval_expired` does not say who answered it. A raise and a settle both send `runtime.lists.changed {kind:
chats, change: approvals_changed}`: read again then, and on every reconnect.

**Whose approval mode a turn runs under** (`chat_settings/session_controls.py::turn_approval_policy`): a managed
install's, if there is one. For a turn another chat here sent, that chat's own mode, else its profile's, with
its `approvals.deny` added; if that cannot be read, `manual`. Such a turn waits for a person without an expiry
(`expires_at` null), and the wait does not count against its time. Any other turn runs under its chat's saved
mode, else its profile's. Choosing a mode again ends earlier answers given for the chat.

### Chat goals

`runtime.chat.goal.set`, `.status`, `.pause`, `.resume` and `.clear` (`chat_settings/chat_goal.py`) drive
upstream's goal engine on one chat, named by `session_id`. `set` takes `goal`, `max_turns`, `contract` and
`gates` (shell commands that must pass). Every one answers `{goal: {status, turns_used, max_turns, gates,
last_verdict, …}}`, with `status: none` when there is no goal. The session owner judges each turn and sends
the next one. Refusals: `invalid_request`, `no_goal` (4001).

### Root chat missions

A mission is a saved chat with a goal. `runtime.mission.list` (console; `chat_history/mission_list.py`) takes
`install_id`, `client_scope` and `limit` (1–100, default 100) and answers every mission you may read, the most
urgent first. Each row gives `mission_id`, `title`, `workspace_id`, `phase` and, when its chat can be opened, the
`target`. The phases that want a person are `awaiting_input`, `failed` and `blocked`; then come `in_progress`,
`unknown` and `ready`. A read that could not finish is an error with no rows, so keep what is shown and try
again. Nothing announces that this list moved: read it again when it is shown.

### Optional Console follow-up suggestions

`runtime.console_suggestions.settings.get`, `.set`, `.subscribe` and `.unsubscribe` hold one setting:
`mode` (`off`, `manual`, `auto`) and `cooldown_seconds`, off and 3 unless set. Every call needs `install_id`;
a write sends `expected_revision` and the fields it changes. Refusals: `stale_revision`, `config_managed`,
`invalid_mode`, `invalid_cooldown`, `changes_required`. A malformed setting reads as off.

The suggestion is made on the engine connection by `suggestion.request`, with the chat's own model. In manual
mode it is made only when asked (`manual_mode_required`), and it is refused while a turn runs (`turn_active`).

### What an older turn was shown

`runtime.prompt_context.show {context_id}` answers the stored prompt row of a turn that ran before the session
owner did. Nothing writes these rows now. A missing one and one you may not read are both `{found: false,
context_id}`.

## Launcher generated-output invocation identity

An agent can call functions of the app. The serve or the session owner asks the client over the connection
the turn came with: one `launcher.*` request per call (300 s), each after a `launcher.app_functions.list` (3 s)
that only tells whether that client is still there. What a turn offers is what the client told as it declared
(`app_functions.declare {tools}`, the same shape as that list); a turn asks for nothing and waits for nobody. When the connection closes, open calls fail `connection_closed` and are never sent again. With
several Eternias attached, each turn sees and calls only what its own connection listed.

Every request carries `params._meta`, written by the runtime after whatever the model put there is removed
(`app_functions/launcher_app_functions.py::LauncherLink.request`):

- `origin`: `local` or `paired_device`, which the app uses to decide what this turn may reach.
- `invocation`, when the turn is known: `{channel, session_id, turn_id}`, with `persona_instance_id`,
  `profile` and `client_scope` if known. An operator turn adds `install_id` and `turn_request_id`, and only
  when the runtime verified all of them; without them there is no `invocation` on an operator turn at all.
  Use these to tie a generated page to the reply it belongs to. Neither the turn's token nor the transport's
  request id is unique enough.

The app's refusals reach the model with a `retry` of `never`, `after_change` or `later`
(`app_functions/launcher_app_function_answers.py`). A chat set to `read_only` blocks every function the app
marks as changing something, and an unmarked one that asks for confirmation.

## Lists and their change notices

The read calls behind each screen ask the owning feature (`rpc_methods/agent_reads.py`, `chat_reads.py`,
`workspace_reads.py`, `list_watch.py`). An unknown id is `not_found`.

| Call | Answers |
| --- | --- |
| `runtime.persona.instance.list {workspace_id? \| realm_id?}` | the agents placed there, in roster order; with neither, the five changed last. `working` null with `status: unknown` means the session owner did not answer; `status: not_set_up` that this computer holds no record or no profile of the agent, so a message to it is refused |
| `runtime.persona.instance.detail {instance_id, session_id?}` | one agent whole, with `settings` of exactly `model`, `provider` and `toolsets`, and in `persona_instance` the `provider_account` that pays its turns: `own`, `connections`, `account_folder` or null, and `default_level`, how much it may do in a chat that chose no level; a miss is `{found: false}`. `tool_resolution`, `turn_tool_context`, `permission_state` and `blocked_tools` are of its default chat, or of the chat `session_id`, which they then name as it was sent. A chat that is not there, not this agent's or not yours to read is `{ok: false, reason: chat_unavailable}` for all three |
| `runtime.persona.instance.steering {workspace_id}` | who steers whom, and the chart that set each line. `complete: false` with a `reason` means a missing line proves nothing |
| `runtime.persona.instance.resolve` | canonical ids for old spellings, or an exact [target](#agent-identity-edits) |
| `runtime.persona.instance.removals {persona_instance_ids}` | who took each of up to 50 agents off the map: `{agent_name, workspace_name, who: {kind, name, yours, account_device_id}}`. An agent the reader could not read there is left out, as an unknown id is |
| `runtime.persona.list`, `.get` | the agents and the profiles ready to use, each with `placements` and whether its own gateway runs |
| `runtime.workspace.list {realm_id?, limit?}` | workspaces, archived ones included, last used first; no limit unless you send one (1–200) |
| `runtime.workspace.get`, `runtime.realm.list`, `runtime.realm.get` | the same rows, one or all; realms by last change |
| `runtime.realm.agent_rekeys.resolve` | what an agent of a left realm is called now; only `rekeyed` names another agent |
| `runtime.skills.installed.list` | every installed skill |

- `runtime.workspace.list` echoes `scope {kind: install | realm | account, realm_id, limit}` and `complete`.
  Only a complete install scope proves that a workspace does not exist here.
- Workspace, realm and agent rows carry `actions`: per verb `{allowed, reason}` plus what the write's refusal
  would carry. They are the decision at read time; the write decides again. For a move, read the target
  realm's `move_workspace_in`, then the workspace's `move_realm`.

`runtime.lists.subscribe {watch?, client_scope?}` answers `{subscribed}` and then sends
`runtime.lists.changed {kind, …}`. It names what to read again, never the new row.

| `kind` | Names | Sent when |
| --- | --- | --- |
| `workspaces` | `workspace_id`, `realm_id`, `change` | a workspace, its folders or its last use moved |
| `realms` | `realm_id`, `change` | a realm moved |
| `agents` | `persona_instance_id` and `workspace_ids`, or `persona_id`; `change: retired` when the agent was removed | a placement or a profile moved |
| `chats` | `persona_instance_id`, `session_id`, `change` | created, deleted, archived, unarchived, renamed, titled, moved, `standing_rule_changed`, `scene_changed`, `setup_changed`, `turn_started`, `turn_ended`, `asked`, `answered`, `approvals_changed`, `permission_changed`, `tools_changed` |
| `calls` | | [a call](#the-call-one-connection-between-two-devices) came or went; operator only |
| `build` | | this install's own build moved |
| `boards` | `workspace_id`, `change` | a task board's sync brought `rows`, its commit `times` are known, or what of it is `unsent` moved. Hermes fetches only when a board is read: nothing here runs on a timer |

A saved chart is told on the same subscription as its own notification, `flow_graph.changed {graph_id,
owner_instance_id, revision}`. The follower reads the event log at least every half second
(`serve/socket/list_changes.py`), so another process's write is told too. Each connection hears only what its
account may read. Read again after a reconnect.

Hermes tells the end of an agent's turn; a client never polls for it. It logs `persona_chat.turn_ended` whether
the turn finished, failed or was interrupted, once the chat is let go or its next turn begins
(`chats/sessions/owner_events.py`), and then sends the `chats` notice with `change: turn_ended` for a listed chat
(`serve/socket/owner_activity.py`): a client that reads on the notice does not see the ended turn as still running. A
Hermes that died logs no end, and its own Eternia learns of that by the connection it lost. A client that was away reads the logged ends it missed with `runtime.events.after`, from the cursor it kept.

The other subscriptions are `runtime.persona.instance.subscribe` (`runtime.persona.instance.changed`),
`runtime.office.subscribe` (`runtime.office.patch`, [06](06-office-and-board.md)), and those named with their
family below.

### Events after a durable cursor

`runtime.events.after {cursor?, types?, limit?}` (read) replays the event log for a reader that was away. The
kinds are closed: `lens.episode.changed`, `lens.receipt.changed`, `persona_chat.turn_ended`. The answer is
`{events: [{event_id, type, at, payload}], next_cursor, at_tail}`; `limit` is 1–500, default 200, and a page
scans at most 4 MiB, so an empty page can still move the cursor. No cursor means "from now". A payload holds the
fields its contract declares (`vocabulary/event_contracts.py`) and no more, because Eternia's webhooks carry it to
other people's programs: ids, states and codes. A failed turn says why in `refusal_class` and `provider_refusal`;
the words its chat shows stay in the chat.

A cursor that no longer fits is a result with `refused`, naming the one to go on from: `journal_mismatch` and
`cursor_ahead_of_journal` give `tail_cursor`; `journal_truncated` gives `floor_cursor` and `lost_bytes`. An
unreadable line is passed over and named in `skipped`. Bad parameters: `cursor_invalid`, `types_invalid`,
`unknown_event_type`, `limit_invalid`.

## Agent identity edits

`agent_edits/` and `agents/identity/` guard every change to an agent, because one persona can stand in many
workspaces and one profile can back several personas.

**Name the exact agent.** A target is `{install_id, kind, persona_id, persona_instance_id, profile_id,
workspace_id, realm_id}` with `kind` `persona`, `instance` or `profile`; keep its nulls. The agent rows carry
`actions` for `edit`, `copy`, `delete`, `place` and `open_console`, each `{allowed, reason, target,
requires}`, and `impact`, which says who else the change reaches. Use the target given there. To resolve
one, send `runtime.persona.instance.resolve {install_id, targets}` with 1–200 entries of kind `instance`,
`placement` or `child`; only `resolved` may be used. Never pick a sibling by name or by date.

**Two revisions.** `runtime.persona.instance.detail` gives `revision` for the persona, sent as
`expected_revision` with `runtime.persona.update_profile` and `.set_skills`, and `instance_revision` for
`runtime.persona.instance.update_profile`. A late one is `stale_revision` with `current_revision`.

**Review, when it matters.** `runtime.agent.edit.preview {subject}` answers the editor's profile. Sent again
with `expected_profile_revision` and `intent {method, params}`, it answers a `decision`:

| Decision | Then |
| --- | --- |
| `allow`, `confirm` | send the write with `review {token, request_id, choice: "as_asked"}` |
| `copy_required` | preview again with `copy {mode: "persona", name}`, or `{mode: "new_seat", name, workspace_id, realm_id?, position?}`, then `choice: "independent_copy"` |
| `refuse` | nothing; `reason` says why |

A token lives five minutes and only in the serve that made it. On `review_required`, `review_expired`,
`review_stale`, `review_invalid` or `stale_profile_revision`, preview again. Repeating the same request after
a lost answer gives the same result; the same `request_id` with other content is `idempotency_conflict`. An
answer with `rolled_back: false` is half done: read the ids it names before anything else.

| Write | Changes |
| --- | --- |
| `runtime.persona.update_profile` | one of the name or the instructions, everywhere the persona stands |
| `runtime.persona.instance.update_profile` | this placement's name, goal, mission link or skills (`clear_skills`: none; `inherit_skills`: the persona's) |
| `runtime.persona.set_context`, `.set_skills` | which context files load, and the persona's skills |
| `runtime.character.assignment.set`, `.restore_previous`, `runtime.character.appearance.set` | the character and portrait, under their own integer revision and an `operation_id` |
| `runtime.profiles.avatar.set` | a profile's picture, for every persona on it |
| `runtime.media.context_file.write` | [a rules file](#media) |

Each answer adds `identity {request_id, target, profile, changed_fields, idempotent_replay, copy}`: use that
`profile` for the next section, and never assume the whole editor saved.

**Making and placing.** `runtime.agent.create` makes a new agent, and places it when a `workspace_id` is
given. `runtime.agent.place` places one that exists. Send one of them per gesture, never both. Each takes an
`idempotency_key` or a `request_id`, not both, and a repeat returns the same ids with
`idempotent_replay: true`. Both also make the agent's first chat (`default_chat_session_id`). A caller that moves a
saved chat onto the new copy next (`chat_owner.move`) sends `without_chat: true` to `runtime.agent.place`: the copy
gets none, the answer names none (null), and no empty chat stays behind in the history. `runtime.agent.duplicate` copies an agent, and `runtime.agent.delete` deletes such a copy
and nothing else
(`shipped_agent`, `not_a_copy`, `held_by_realm`, `instance_active`).
`runtime.agent.retire` takes one placement off the map ([06](06-office-and-board.md)). `agent_name_taken`
and `agent_name_required` guard names.

## Agent Flow

A chart is a saved picture of who steers whom; its owner is one agent (`flow_charts/`).

- `runtime.flow.get {graph_id}` answers `{found, graph_id, owner_instance_id, doc, revision, updated_at}`.
- `runtime.flow.list {instance_id?}` answers `flow_charts`: all that agent owns or appears in, or the five
  changed last.
- `runtime.flow.apply {graph, expected_revision, request_id?}` saves, from this computer only. Send null as
  the revision to create and the last read integer to replace. `stale_revision` carries `current_revision`.
  A chart is at most 256 KiB.

Repeat a lost save with the same `request_id`: the first outcome comes back, even after a later save.
`apply_incomplete` means the first try was cut off; read the chart and the steering before a new one.

A save that succeeded can still have steered only partly. Read `failed_count` and the `reason` of each row in
`reconciled` (`cycle`, `self_steering`, `unknown_instance`, `steering_failed`). Only lines that leave the
owner steer; the others come back as `non_owner_blueprint` or `unbound_source`. When agents could not all be
read (`instance_scan_partial`, `instance_scan_unavailable`), no old line is removed.

## Agent map and documents

The map's writes are in [06](06-office-and-board.md). On the wire:

- An item carries the `actor_key`, `actor_kind` and `revision` of its actor. A null kind is unknown; do not
  guess it from the furniture.
- `runtime.office.resolve_conflict` takes the `review_version` that `conflict_review_versions[actor_key]`
  gave. A key without one cannot be decided. A hold that moved is `stale_review_version` with
  `current_review_version`; one already decided is 4090
  `sync_conflict`: read the map again.
- `runtime.level.*`, `.map.*` and `.prefab.*` `set` and `clear` take `expect_sha256`: left out, no check;
  null, only if nothing is stored; a digest, only over those exact bytes. Else `sha256_mismatch` with
  `current_sha256`. A clear is local, and a later pull brings back what the realm still publishes.
- A level may name the saved map it was made from in `map`; a realm gets those maps and no other. A prefab is private:
  `runtime.prefab.share` copies it to a realm, whose shelf `list`, `get` and `clear` reach by `realm_id` instead of
  `profile`. A shared copy cleared here leaves the realm with the next publish.

## Discussions

`discussions/rpc.py` answers a small store of its own: tables, presets and runs, each owned by one account
inside one workspace. The operator without an account may only read `capabilities`, `run.list`, `run.get` and
`run.active`, and stop a run. Every other call needs `client_scope`. Every write needs the right to run
agents in that workspace, and refuses an archived one (`workspace_archived`). A run whose owner loses that
right is stopped before its next turn.

- **Writes** take `idempotency_key` and `expect_revision` (0 to create). `table.load_preset` checks
  `expect_preset_revision` as well. A repeat returns the first answer; changed content is
  `idempotency_conflict`; a late one is `stale_revision` with `current_revision`. Branch on `reason` and
  `field`.
- **`run.start`** opens a run of a table, **`run.start_room`** one from a `spec` alone. `run.send`,
  `.invite`, `.remove`, `.answer`, `.respond`, `.stop` and `.end` are commands in the run's own queue. To
  learn what became of one, call `run.get` with its `idempotency_key`: `command_result` says `pending`,
  `done`, `failed` with a reason, `cancelled_by_stop`, `unknown` or `not_recorded`. `done` proves the command
  ran, not that anyone replied. Stop and end cancel the waiting ones.
- **`run.get`** answers the run, members, tasks, progress and one page of the transcript; **`run.active`** the
  live runs of a workspace without it. A member's `display.code` is one of `ready`, `finished`, `queued`,
  `working`, `listening`, `waiting_input`, `uncertain`, `stopping`, `joining`, `removing`, `removed`,
  `failed`, `unknown`; its `label` is the text to show.
  A task that waits for an approval has `question.request {id, method: "approval", params}`: `command`, `description`,
  `choices` (`once`, `deny`) and the `summary` [an agent's own chat has](#waiting-approvals), when there is one.
  A task whose agent could not do a step has `stopped: [{tool, code, text, level, group}]`, at most five, each as
  [a call that did not run](#a-call-that-did-not-run) is told: on the member's latest turn, while and after it runs,
  until its next one starts or Hermes does. The member's level is its own in the discussion: read and set it with the
  `session_id` of the member.
- **`run.list`** pages an account's runs, newest first (`limit` 1–100, default 50; `after` takes
  `next_cursor`). Runs opened after the first page are not in it.
- **`roster {workspace_id, purpose}`** offers agents for a `room` or a `table`, each with `available` and
  `reason`. A table needs the agent placed, ready and not already seated; a room does not.
- **`run.member_models`** answers a member's model facts, and **`run.member_model`** sets `model_id` or
  `reasoning_effort` for that run. Saving an agent's default from here is refused
  (`invalid_model_selection`). `operation_outcome_unknown` means read the command's result before trying
  again.

`runtime.discussion.subscribe` watches one workspace when it is named: the answer carries its live runs and
`definition_seq`, and `runtime.discussion.changed` follows for runs, tables and presets. A gap in
`definition_seq` means load both lists again. **Without `workspace_id` one subscription covers every
workspace the account reads**: `workspace_id` is null, the runs are of all of them, and only run changes are
told. A notice can repeat a revision when only an attempt or a question moved. Every delivery is checked
against the account again.

## Realms and workspaces

### What a realm call must send

`runtime.realm.get {install_id, realm_id}` starts every screen. It returns `binding.binding_revision`. The
sync, agents and skills calls then need `install_id`, `realm_id`, `workspace_id` (null for the realm itself)
and that revision as `expected_binding`; `required` in the manifest lists the rest. A stale comparison is
refused: read again and let the person decide again. Realm calls run one at a time on this machine.

- **`runtime.realm.sync.status`** says what waits here, what a pull would bring, and which actions are open
  (`realm_sync/status.py`). `store_adopted: false` means the clone holds commits this store has not taken:
  the state then reads `behind`, and a publish is refused `sync_not_adopted` until a pull. `workspace_changes`
  and `publish_changes` list what the next publish would move; `incoming_artifact_counts` counts what a pull
  would. A changed skill that is not known to be the person's is listed in `agent_skills` (`skill`, `content`, the
  diff, `by_agent`) and stays out of every publish, named in `held_agent_skills`, until one is sent with
  `agent_skills: {skill: content}`, the content the person was shown
  ([why](01-system-architecture.md#a-shared-skill-somebody-changed-waits)).
- **`.changes {path?}`** lists the files the next publish would send, from this computer's copy alone (it never
  goes to the network): `revision` (the status's `sync_revision`) and a row per file with `path`, `family`,
  `change` (`added`, `changed`, `removed`), the counted lines and the `item_key` a revert takes. One file can hold
  several agents: `item_keys` names every item in it, `item_key` the first. With a listed `path` it answers that
  file's diff from the team's copy; `body: withheld` is a file that looks like it holds a password or a key.
- **`.pull`, `.publish`, `.revert`** take `expected_sync_revision` and `dry_run`. Publish, revert and resolve
  act only with `yes: true`. A revert names `all: true` or 1–200 items. A publish says whether it was
  previewed, unchanged, committed here or pushed; only pushed is shared.
- **`.resolve`** settles one hold by `family` (`record` or `profile_file`), `key`, `expected_hold_revision`
  and `take` (`local`, `remote`). A changed one is `row_changed`.
- **`.history {limit?, cursor?}`** lists the versions in the clone, without going to the network. A null
  cursor with `complete: false` means the 500-version window ended.
- **`runtime.realm.agents.show`, `.set`** hold which agents a workspace shares: exactly one of
  `workspace: true`, `none: true` or 1–200 `agents`. Saving is not publishing.

### Leaving and joining

`runtime.realm.revoked {install_id, realm_id, reason, occurred_at, server_name?}` is how the Launcher passes
on that the backend took this account's access away (`realm_kit/revocation.py`).

- **A member reason** makes the realm local at once: it stays here with its data, unbound, with
  `shared_from {server_id, server_name, reason, left_at, kept_skills}`. Its clone goes; the shared skills changed here
  and never published, and those you saved last and have nowhere else, move to the shared skills folder's archive first,
  and `kept_skills` says where (`[{skill, archived_to}]`, a path under that folder). Agents and workspaces that used
  the realm's copy of a skill of yours use yours again. `occurred_at` is required for these and must carry
  a time zone. A notice older than the present binding changes nothing (`stale: true`).
- **A git-host reason** leaves the realm bound and marks it: calls that need the host answer `realm_revoked`
  until one arrives with a good credential.
- The local copy then gets ids of its own (`rekey`: `owed`, `running`, `done`), as soon as nothing runs.
  `rekeyed_from` on its row maps the old ids to the new. Agents and chats stay parked under the old ids and
  come back if the realm is joined again. Every place in the store is classed for this in
  `realm_rekey/realm_rekey.py::STORE_PLACES` (it moves, parks or stays), so a new one must be added there. The
  map is written down before anything moves, and an interrupted run goes on with the same ids.

`runtime.realm.adopt {install_id, server_id, dry_run}` takes the server's realms onto this machine. A realm
you had left comes back fresh, beside the local copy, never as that copy bound again. If the copy's new ids
cannot be given now, nothing is adopted: `realm_busy`, `retryable: true`, with `running` (`turn`,
`work_run`, `rename_blocked`, `serve`) and `retry_after_ms`.

`runtime.realm.publishing.push` puts a ready folder on a realm's publishing branch, never the sync clone
(`realm_publishing/`), and only with a credential made for publishing (`sync_auth_failed`). First a dry run, which answers the exact `paths`; then `yes: true` with those `paths`,
refused `publishing_list_changed` when the folder differs. Hidden files and what `.publishignore` names are
left out. Anything that looks like a secret refuses the whole push, `sync_secret_excluded`, dry run included.
Every file is checked whatever its size, and one that cannot be read refuses it too, `sync_file_unreadable`;
both name the files in `paths`.

**A refusal over what is in a file** (`sync_secret_excluded` of a publish, a pull or a website, `skill_stays_local` of a
shared skill) marks each file as it is now in `contents` (`{path: mark}`); a file refused for its name has no mark. When
the person looked at it and says it holds no password or key,
`runtime.realm.files.looked {realm_id, place: "realm" | "website", files: {path: mark}}` lets it pass for that realm and
place until it changes (`realm_git/looked_files.py`). Only this computer's own Eternia may say so; there is no command
for it. The publish lists such files in the realm's `manifest.json` (`looked_at`), so the team's computers take them.

A pull does not stop over a key in a file the team has already: its answer lists them in `files_with_keys`
(`[{path, line, content}]`), without what is in them.

### Moving and putting away

- **`runtime.workspace.use`, `runtime.realm.use`** move this machine's active pointers. A newer choice that
  won is answered `applied: false`, `reason: "superseded"`, not as an error.
- **`runtime.realm.set_default`** chooses where a workspace made with no realm lands. The pointer, else the
  built-in default, else the active realm (`workspace_admin/default_realm.py`).
- **`runtime.realm.archive`** refuses, in this order: `realm_server_bound` (leave the server instead),
  `realm_is_active`, `realm_is_default`, `realm_not_empty` with its live `workspace_ids`. `.unarchive`
  refuses nothing but a wrong id. The flag is this machine's and is never shared.
- **`runtime.workspace.unarchive`** also lifts the workspace off the realm's delete ledger, so the next pull
  leaves it alone. In an archived realm: `realm_archived`.
- **`runtime.workspace.move_realm {workspace_id, realm_id, confirm_leave_realm?, credential?}`** moves a
  workspace. Leaving a server's realm removes it for that whole team at their next pull, so it needs the
  right to publish there and `confirm_leave_realm` with that realm's id or name
  (`workspace_move_confirm_required` names it). A realm's default workspace never leaves it
  (`realm_default_workspace`). The answer adds `moved`, `from_realm_id`,
  `active_workspace_id`, `publish_owed`, the realms to publish now, in that order, and `board_disconnected`:
  the workspace's task board had the repository of the server's realm it left and no longer syncs, and `chats_unshared`: how many chats were shared there and are no more. Moved back,
  the board joins that repository again, and a chat is shared again, when the person asks for it. `workspace_board_busy`: a task is being
  written this moment, nothing was moved, ask again.

### Skills of a workspace and a realm

`runtime.workspace.skills.list` (read), `.add` and `.remove` hold the skills every agent of a workspace gets.
In a realm with a server they need the right to publish it (`publish_right_required`, the realm's own code in
`detail`). `skill_not_found` means the pointer leads nowhere.

`runtime.realm.skills.list` answers `{realm_id, cloned, skills}`. `runtime.realm.skills.share` copies a
skill into the realm's clone (`copied: true`): preview first, then `dry_run: false` with `expected_share_revision`.
The next publish sends it. The skill it came from stays. When it was your own, the realm's workspaces and agents then
use the copy; an agent that also works outside the realm keeps its list, and its seats in the realm get their own.
`agents_affected` and `workspaces_affected` count them. When it was another realm's, every pointer stays. Refusals:
`realm_not_cloned`, `skill_stays_local`, `skill_name_taken`, `share_incomplete` (rolled back).

`runtime.skills.links.list` answers `{links, complete}`: one `{copy, origin, state, copy_saved_here}` per skill copied
into a realm on this computer, from another realm or from your own (`origin.source` is `local`; only this machine's own
Eternia is told of those). `state` is `same`, `origin_changed`, `copy_changed`, `both_changed`, `origin_gone` or
`unreadable`, against what both held when they last were the same. `copy_saved_here`: the copy holds what
you last saved in it, so nobody else changed it. A link shows only to who may read both realms; `complete` is false when
that could not be told.

`runtime.realm.skills.sync` brings one side of a link in step with the other: `realm_id` is the realm written,
`pointer` the skill it takes from. Preview first (`files`, `diff`, `unpublished`, `link_revision`; `unpublished`: the written side holds
text its realm's last version does not, which is gone after the press), then `dry_run: false` with
`expected_link_revision`; `row_changed` once either side moved. It changes this computer's clone alone and publishes
nothing. Refusals: `skill_not_linked`, `skill_not_found`, `skill_stays_local`. With your own skill as `pointer` it
sends your text into the realm's copy.

`runtime.realm.skills.settle` is the other way, for this machine's own Eternia alone: `pointer` is your own skill,
`realm_id` the realm whose copy differs. Preview (`files`, `diff`: what taking the copy changes in yours;
`link_revision`), then `dry_run: false` with `expected_link_revision` and `choice`. `realm`: yours takes the copy's text,
and `archived_to` says where the old one went. `mine`: both stay, and the link reads `origin_changed` until the copy
changes again. No right to publish is asked, since nothing in the realm changes. What `realm` replaced is a row of the
status' `kept_skills` too, with `own: true`.

`runtime.realm.skills.put_back` (this machine's own Eternia alone) puts such a version back, or one a pull moved to the
archive: `archived_to` as the row names it. Preview (`skill`, `own`, `files`, `diff`, `kept_revision`), then
`dry_run: false` with `expected_kept_revision`. In a realm it is your own unpublished change again. What stood there goes
to the archive (`archived_to` of the answer; null where the skill was gone), and the row is told no more.
`skill_not_found` for a path no row names, `row_changed` once either moved.

### Workspace slot methods

A workspace declares slots (`runtime.workspace.slots.declare`, shared with the realm); each machine fills
them with its own folders (`.slot.bind`, `.unbind`, `.clone`, `.create`, `.env.set`, this computer only).
`runtime.workspace.slots.show` answers `{document, here, shared_chats, unshared_chats}`: the chats this
machine shares there, and those it shared until the workspace left the realm. `here` has a row per slot:

| Key | Meaning |
| --- | --- |
| `bound_here`, `path`, `folder_missing` | bound and there; bound and gone; or never set up |
| `fill` | what this machine filled in, by shape, never by value |
| `unknowns` | for an unbound slot, the machines that have it |
| `default_context_files` | for a bound slot, the rules files an agent without its own choice reads |
| `default_clone_path` | for an unbound slot with a repository address, where a clone would go; else null |

The clone home is `<namespace folder>/repos/<realm folder>/<slot>`, and a repository is cloned once per
realm, so a path that already exists is there to bind, not to clone
(`workspaces/slots/workspace_slot_clone_home.py`).

**Setup recipe.** A repository can carry `.eternia/setup/recipe.json` (version 1): per platform its tools and
one script, and the keys and `.env` name they need. It changes by a commit there; no call writes it. It blocks
nothing: a slot is ready when its checkout is. `runtime.workspace.recipe.show` reads it (`no_recipe`,
`not_cloned` or `unreadable` when it cannot), and `.script` gives the script's text and `sha256`.
`.run_step`, this computer only, runs the script only when sent that `sha256` back (`script_changed`). A script
is a file directly in `.eternia/setup/`, and a hint or address that looks like a credential makes the whole
recipe unreadable.

## Media

A chat names a picture by a path in its text. Another machine cannot open that path, so the serve hands out
handles (`device_media/media_handles/`).

- `runtime.media.index` lists what may be fetched: `artifacts [{handle, reference, resource_id, kind,
  media_type, size_bytes, fetchable, remote, writable}]`, with `cap_bytes` and `truncated`. `reference` is
  the path the chat shows.
- `runtime.media.get {handle, resource_id?}` answers `{handle, media_type, size_bytes, encoding: "base64",
  data}`. A path is never accepted (`handle_invalid`), so no caller text can become a path.
- `runtime.media.context_file.write {resource_id, handle, text}` saves a rules file back, if it still has the
  content that `handle` stands for.

`kind` is `image` (from saved chats; image types only, because the model writes that line), `diff` (what a
patch changed) or `context_file` (`SOUL.md`, `AGENTS.md`, the skills snapshot). Only the first two rules files
can be written, only where the caller may write, and never through a symlink. A profile's `config.yaml` and memory files are never
listed. Nothing over 5 MiB is served, and nothing is served in parts.

Refusals: `handle_invalid`, `unknown_handle` (gone or changed: ask for the index again),
`conversation_owner_changed`, `artifact_too_large`, `artifact_unreadable`. A `remote` picture is fetched from
the paired machine that has it, which can take half a minute. A paired install uses `peer.media.get`, for
pictures of chats it asked for itself.

## Native Work methods

Two kinds of thing share the prefix `runtime.work.`, with separate ids:

- **A task** is a row of a workspace's board, named by install, owner, slot, note and id. Everything in this
  section but the next line.
- **What is running now** (a process, a build, a helper, a turn, a tool call) has an id `<kind>:<id>`:
  `runtime.work.running.list`, `.running.scoped`, `.cancel`, `.background.promote`. Cancelling a turn also
  cancels what it asked of others.

The boards are Markdown queue notes in Git (`work/boards/`; the notes and the writer are in
[06](06-office-and-board.md)). All calls are console and deferred, answers carry `version: 2`, and a refusal
is 4090 `{reason, detail}` with a word of `work/boards/work_store/reasons.py::Reason`. The manifest lists each
call's parameters.

**Start with `runtime.work.capabilities`.** It lists the `owners` you may use (one per workspace, and your
personal board), the state of each brain, and flags for what this serve can do; ask for a flag before using
its fields. Send the `owner` it gave with `install_id` on every other call. An owner that changed is
`work_owner_changed`.

**Reading.** `list` answers one board per slot, each with its queues. A board that cannot be read is listed
with `readable: false` and `refused`, and does not fail the others. One whose remote did not answer (it is asked
for 10 s, a fetch gets 60) has `refused: fetch_failed` and still lists the rows it held, with `stale: true` on the
answer. `kind: agent` answers one agent's rows over every board. `inspect` answers one task, or how it ended.
`observe: true` on `capabilities`, `list` and `inspect` reads only what is on disk: no fetch, no write.

A list never waits for the commit times: `updated_at` and `committed_at` are null while they are not known, and
`times_pending: true` says some are not. Hermes works them out behind the answer and keeps them
(`work_store/commit_times.py`). A card's `revision` does not depend on them.

**Writing.** Each write is one commit, and the commit is the save: the answer comes then (`receipt.pushed` false), and Hermes
pushes behind it. A `claim` (and a card dropped on the active column) is pushed before its answer, since that push decides
between two claimers. No other write asks the remote anything first: it goes on the rows this machine holds. Each board of `list` says what waits:
`unsent {count, since, state, reason, attention}`.

- `state` is `sending`, `waiting` (it failed and is tried again by itself: soon, then once a minute) or `failed` (a sign-in or
  a right is missing: tried again at the next edit, or at `runtime.work.unsent.retry {owner, board}`).
- `attention` holds the edits whose own row a teammate changed, claimed or removed first: `{id, row_id, title, action, reason,
  at}`. `reason` is `row_changed`, `row_gone`, `already_taken`,
  `id_exists` or `grammar_invalid`. They are neither forced nor lost; `runtime.work.unsent.dismiss {owner, board, id}` lets one go. Repeating such a
  request is refused with the same reason. Both calls answer the board's `unsent`; `board` is its slot.

- `request_id` makes it safe to repeat: the same one returns the first receipt with `replayed: true`, and the
  same one with other content is `idempotency_conflict`.
- Send the guard you were shown (`revision`, `line`, `expected_raw` or `guard`, as the manifest lists). When
  the row moved, the answer is `row_changed`.
- `start` writes a task and never claims it. From a chat the task is assigned to that agent, unless
  `assignee: null` leaves it for anyone.
- `claim` takes a task and starts the agent's turn on it. `goal_mode: "until_done"` keeps the agent going, at
  most 20 passes, until its work is judged done against the task and the tests it names. Refusals:
  `already_taken`, and `task_not_ready` when its parent task holds it back.
- `move` is a drag between columns. The board's own drops come from `inspect` as `drop_id`
  (`drop_not_allowed`). `answer` settles a question to the owner. `done` is the agent's ending, `close` the
  owner's; both archive the row with its result.
- `lend_skills` gives the task skills that whoever works it gets (`skills_not_loadable` writes nothing).
- `create_brain` makes a board where there is none. With `promote: true` it makes a private GitHub remote;
  nothing else ever does. Where `capabilities` answers `can_join` (`repo_name`; a full read also `tasks`, those of
  this machine that would go there) it joins the workspace's shared board, and `join` carries the IDs the person was
  shown: another task that would go is refused `row_changed`, with nothing sent. `may_be_short` says that a board let
  go of may miss tasks it listed.
- `pull` brings your own checkout up to its remote, only when it is clean. A write to a board without a remote
  moves the checkout that has its branch open, by fast-forward, and is `worktree_dirty` when that would
  overwrite something.

The operator writes as `operator` and may change what another holds; a device writes as `device:<id>` and may
not.

**Links and copies.** `board_links`, `link_board` and `unlink_board` show another workspace's board in this
one, eight at most, without copying a row. `copy_spec` gives the app what it needs to make a page of a board.

### Conversation-scoped Work

`runtime.work.context {client_scope, conversation}` turns a chat into a Work scope. The reference is `{kind:
"operator", workspace_id, persona_id, persona_instance_id, session_id}` (`work/boards/context.py`). That
agent is then the default `assignee` of a `start` and the default `who` of a `claim`, and `list` with
`view: "conversation"` shows its rows. `runtime.operator.conversation.targets` pages the agents a chat may
hand a task to; send the chosen `target_id` to `start` (`target_changed` when it no longer holds).

### Batches

A batch is a task whose rows are worked in branches of their own. `batch_id` is the task's id. Nothing is
stored for it: the state is read from the branches (`work/boards/batch/landing.py`).

| State | When |
| --- | --- |
| `STARTED` | a row is still on the board |
| `READY_TO_LAND` | every row is done, not all merged |
| `AWAITING_APPROVAL` | all are in the landing branch; also after a red gate |
| `APPROVING` | an approval's gate runs |
| `LANDED` | all are in the default branch |

`runtime.batch.status` reads it, with the gate each slot would run. `.land` merges the branches into the
landing one. `.approve` answers at once, then runs the gates and pushes if all are green. Refusals:
`batch_missing`, `state_transition_invalid`, `landing_in_progress`, and `push_contended`: something moved, so
land again.

A slot's gate is, in order: the declaration's `context.gate`; the command for its toolchain
(`work/boards/batch/gate.py::GATES_BY_TOOLCHAIN_KIND`); nothing to run, for a slot that only holds a board.
A slot with none of these is red.

### Schedule methods — the serve's scheduler

`runtime.schedule.arm`, `.disarm`, `.list`, `.pause`, `.resume` and `.move` drive `work_schedules/serve_scheduler.py`.
Upstream's own cron and its `cronjob_manage` tool are something else.

`arm` takes a `key`, a `trigger`, an `action`, the `chat_id` of the saved chat it runs in and, if wanted, a `title`.
Arming a key that exists returns it; `replace: true` changes it: a `chat_id` or `title` left out stays, and a paused
one stays paused. `enabled` says otherwise: true turns it on, false arms it paused.

**A schedule belongs to one chat.** Every run goes there, whatever chat its agent is in, as the agent copy that holds
the chat then; `action.persona_instance_id` is who held it when it was set or last ran. The chat is asked about when the
schedule is set or changed and again at each run (`work_schedules/job_chat.py`):

- No chat chosen (`chat_id` null, as in a schedule of before), a chat that was deleted or archived, or one whose copy
  was removed is `needs_chat`. Setting or resuming it is refused; a schedule that stands pauses at once, not first when
  it is due, and its `last_result` (`paused`) says which.
- A chat that moves to another copy of its agent takes its schedules along.
- A chat of another account, or one that names no account while a device of another account is paired, is
  `other_account`. That run is refused; the schedule stays on.

`move {key, chat_id}` puts a schedule into another chat, whose agent then runs it. Its times stay, and a paused one stays
paused unless `enabled: true` comes with it. The schedules of one chat are those of `list` with its `chat_id`.

An agent's `schedule_manage` names a chat or gets the one it is asked in. When that chat has a schedule already the
tool arms nothing and answers `needs_choice`: `where: here`, or `where: new_instance` for another copy of the agent, which
counts against the same limits as `agent_add_instance`.

| Trigger `kind` | Fires |
| --- | --- |
| `manual`, `at`, `every`, `cron` | never by itself; once; every `minutes`; by `expr` in `tz` |
| `when_idle` | when `root` was idle for `settle_seconds` (60); gives up after 15 minutes |

| Action `type` | Does |
| --- | --- |
| `persona_prompt` | sends the prompt to the schedule's chat |
| `run_task` | claims a task and works it, built from the task as it reads at that moment |
| `run_assignment` | the same for a fixed assignment |

- The serve fires a schedule when it is due; one an agent's tool armed for the next minute may start up to a minute
  late. It fires only what its own machine armed, and at most four turns at a time
  (`agent_runtime.scheduler.max_parallel`). An `every` or `cron` that was due while no serve ran fires once,
  and `last_result.missed` counts the rest.
- `ends {after_fires, until}` removes a schedule when it is spent; only fires that started a run count.
- At most one run of a schedule waits for its chat: one due again meanwhile is `skipped`. Two schedules of one chat run
  one after the other. A chat whose queue is full is tried again.
- A chat holds one goal, so a second `until_done` schedule in one chat is `schedule_invalid`.
- `skip_while_running` is on for `run_task`. A repeating task that waits on an answer from the owner is
  skipped until it has one.
- `run_task` keeps the note it was armed with. A task that moved, or whose id is no longer unique, is
  `row_changed` and starts nothing.
- `last_result` says why a fire started no run (`skipped`, `refused`). A last fire that was refused stays in
  the list, paused, so that this can be read. A refusal that is only about this moment (a drain, a held lock,
  a push race) is tried again.
- `list` answers `supports`: show a control only when its word is there.

## Messaging methods

`runtime.messaging.*` (`rpc_methods/messaging.py`) gives an agent its own bot on a chat app: Telegram, Discord or Slack. A
call names the agent (`persona_instance_id`, any copy of it), the app (`platform`) and the account (`client_scope`). A bot
is its account's own: another account's call answers `unknown_instance`.

- `bot.list` answers `{platforms, apps, on, keep_answering, bots, not_set_up, earlier_setup}`. Each bot has `people`, `refused` (the last 20
  who wrote and were not let in, by id and name), `token: present | absent` and `state`. The token is never shown.
  `earlier_setup` is the path of the retired bridge's token file while it is there, else null; Hermes neither reads nor
  deletes it. Only this computer's own console is told; a device always reads null.
- `platforms` are the apps this Hermes can run a bot on: it came with the app's package, or may fetch it when a bot first
  needs it. `apps` is `[{platform, label, keys: [{key, label, about, url}]}]`: what each gives for a bot, in upstream's own
  words from the app's `plugin.yaml`. Slack has two keys, the others one. A bot's `keys_held` names those that are saved;
  its `token` is `present` with all of them.
- `not_set_up` is `[{persona_instance_id, platform}]`: the agents made for a bot that have none on this computer. The mark
  is the agent's `spawned_by` (`bot.telegram`), which goes with its realm; the bot, its token and its people never do.
  `bot.add` with that very agent sets one up for it, with no copy beside it. `runtime.agent.directory` says `for_bot: true` of a
  marked agent: Eternia offers it for no new chat, and Hermes reuses it for none.
- `state` is `running` or says why not: `off`, `token_absent`, `refused_in_settings` (a person wrote
  `gateway.platform_adapters: false` into the agent's own `config.yaml`), `not_serving` (no chat owner runs), `guard_missing`,
  `app_left_out` (this Hermes came without the app's package and may not fetch it), `not_connected`.
- `why` stands beside `not_connected` alone: `eternia_closed` (`keep_answering` is off and the chat owner takes Eternia for
  closed, so it does not try), or how its latest attempt stands: `connecting`, `token_rejected` (never
  tried again until the token is saved anew), `token_in_use` (something else polls with the token), `app_settings`
  (the app itself has something off that a bot needs: Discord's Message Content Intent, or a permission of a Slack app),
  `fetching` (the app's package is on its way) or `unreachable` (tried again).
- `switch {on, keep_answering}` is one switch for all bots of the account. While it is on they answer as long as Eternia
  is open; with `keep_answering` also after Eternia is closed.
- `bot.add` makes the agent's bot and, beside the named copy, a copy of the agent for the bot alone, from the agent's
  profile: the answer's `persona_instance_id`, whose chats the app's are. With `made_for_it: true` the named copy was
  created just now for the bot: it is the bot's own itself, named after the app, and no second one is made. `bot.remove` takes the bot away and clears its
  token; the copy and its chats stay, and the bot added again gets it back.
- `bot.move {workspace_id}` takes the bot's own agent to another workspace, of any realm: the same agent, with its chats
  and its model; its token and people stay on this computer. Refused `unknown_workspace`, and `agent_busy` while it answers.
- `person.allow {user_id, name, owner}` and `person.revoke` say who may write to it, by the app's own id, in a direct
  message only. It counts from the next message on. That list is changed only here, never from the app.
- `token.set {token, key}` (`key` may be left out where the app has one) and `token.clear`, which clears all of the bot's keys, write the agent profile's own `.env`. They and `bot.remove` work on this computer
  only.

A person marked `owner` has in the chat what they have in Eternia. Anybody else only talks with the agent: text both
ways, its own instructions and character, and a web search. Their turn has no other tool, no memory, no notes about
its owner, no folder, no other chat, and nothing they say is kept outside that chat (`turn_run/guest_turn.py`). It is
asked at every turn.

- Only what that person writes in the app goes into their chat. From Eternia, a device, a schedule or another agent it
  takes nothing: a send is refused with `chat_of_a_guest`, on every connection to the chat owner, and nothing of it is
  stored (`chat_binding/acting_account.py`). Reading, renaming, archiving, deleting and stopping work.
  It cannot be branched either: a branch has the owner's tools, and the guest's words would stand in it as the owner's.
- They get the agent's answers and a few fixed sentences. An error, a notice about a sign-in, a model or credit, and the
  result of work that somebody else asked for are not sent to them; a turn that failed says "That did not work just now.
  Please try again later."
- No chat that came from an app is ever its agent's current one, not even the owner's own, so no schedule and no other
  agent goes on in it (`chat_binding/chat_bind.py`).

A person marked `owner` gets an approval as a message with buttons, once or deny. Anybody else is told that it waits in
Eternia. In the chat `/new` starts a new chat and `/stop` ends the running reply. `/model` tells the
owner which model answers and changes nothing; no other command does anything.

Every change has the chat owner look at the bots at once; read `bot.list` for the result. Refusals: `invalid_request`,
`unknown_platform`, `unknown_instance`, `unknown_workspace`, `agent_busy`, `profile_missing`, `token_invalid`.

## Lens

Every `runtime.lens.*` call takes `client_scope`, `subscribe` included (`runtime.lens.changed`). Send it every
time, and drop cached revisions when the account changes: a scoped revision counts only what that account can
see. A monitor belongs to the account that made its first draft. One with no owner is the operator's. A saved
sign-in belongs to one owner, reference and destination. For an account other than the operator, a poll
refuses local commands, local SQL, private addresses and Kubernetes proxies. An account may replace or withdraw a
shared recipe only if it was published from its own monitor here.

### Lens ingress — the push door

`POST /lens/<route_id>` on a listener inside the serve (`lens/ingress.py`), open only while a route exists. It
stands on loopback; only the operator can move it, with `ingress.bind`, and only to a private address
(`bind_host_not_local`).

| Route `auth` | Proof | Against replay |
| --- | --- | --- |
| `hmac` (default) | `X-Lens-Signature` over `<ts>:<body>` with `X-Lens-Timestamp`, or Svix | five minutes and the last 1024 nonces |
| `bearer`, for `alertmanager` only | `Authorization: Bearer <secret>` | the same body within five minutes is 409 `replay`; a restart forgets |

A bearer route needs a local bind (`bearer_needs_local_bind`) and is marked `weaker`, because its secret
travels with every request. The secret is in the answer to `ingress.register` once and nowhere after. A
taken push is 202; a refused one has no body and writes nothing. A body is at most 256 KiB.

## Wire value contracts

What a value means when two readers could disagree:

- **An integer is a JSON integer.** Never a string, a float or a boolean. A reader refuses anything else.
- **Not known is absent or null**, never a made-up number. What a tool reported is passed on as it was, so an
  `exit_code` of `-1` is `-1` everywhere.
- **No status word is `unknown`**, never `idle`.
- **An empty success is a failure.** `harness realm adopt` answers a list even when it adopted nothing; exit 0
  with no payload means it failed.
- **An offer** `{offered, reason, detail}` is the answer a fresh request would get now. It promises nothing
  about the end of the work: read the receipt for that. `runtime.local_llama.status` gives them for `start`,
  `stop` and `config.set`, and per model for `load` and `unload`. A load refused `replacement_required` wants
  the loaded model named in `replace_model_id`.
- **One local model is in memory at a time** (`local_llm/manager.py`). Turning llama on loads nothing. While a turn runs on
  the model, start, stop, load and unload are refused `active_turns`. A turn whose model is not loaded is refused
  `model_not_ready` and never moved to another provider. The serve that owns the store root stops llama when it ends.
- **A setting's bounds** come with it: `runtime.local_llama.config.get` answers `constraints` keyed like
  `config`. A bound includes its value unless it is marked exclusive, `less_than` names another field of the
  same preset, `values` is what may be saved and `load_values` what may be loaded.
- **Provider usage is a percentage** per window, `{label, used_percent, scope}` and its reset time. `scope:
  account` stops the whole login, `model` one family of models. A provider with no fresh numbers is left out
  of a chat's `provider_usage`. The token `usage` beside it counts this chat and is no quota.
- **An account's `email`, `organisation` and `plan`** are null when the provider did not say; nothing is put
  in their place. A sign-in's `provider_expires_at` is the provider's own deadline or null;
  `started_at` is when the attempt began, not that deadline.

## Invariants

1. Read one line at a time, branch on its kind, and ignore fields you do not know.
2. A wire addition is additive.
3. The caller comes from the connection, never from a parameter.
4. A listener beyond this machine is off until the person turns it on, and is TLS only.
5. A credential appears in one frame, once, and in no log line.
6. A `harness` command never registers MCP tools.

## Open rows

The gateway's are in [09](09-multi-device-runtime.md).
