# 09 — Multi-device runtime: one account, many machines, one runtime per machine

## What this domain is

The runtime half of the same-account multi-device program: what a Hermes runtime is and does so that a
person's computers and phones share one set of agents, each reachable from any of them. Eternia's half
(which install a page looks at, pairing, starting the local runtime) is
`EterniaLauncher/docs/mission_control/10-multi-device-architecture.md`. Wire facts are
[03](03-transport-and-wire.md)'s, replication is
[01](01-system-architecture.md)'s.

## The target, in one paragraph

Every machine runs its own Hermes with its own store and its own runtime. Machines reach each other
directly on the network over the authenticated socket lane; nothing is relayed through the Eternia
backend, which only introduces them. The account is the trust anchor: devices of one account pair without
a typed code. The realm is the identity anchor: realm sync copies an agent's durable id, so it is the same
agent on every machine. Which machine runs a turn is chosen per request: Eternia aims at an install, an
agent names its target by address ([05](05-chat-turn-lane.md)).

## The three tiers, and where this program stops

| tier | what it means | state |
|---|---|---|
| **1 — replication** | a realm pull that delivers a desk delivers a working agent with the same id | in the code ([01](01-system-architecture.md#what-travels-of-an-agent)) |
| **2 — communication** | devices and installs pair with separate credentials; agents, people and media cross | in the code, below |
| **3 — between accounts** | pairing or messaging between different accounts | not designed; every mechanism below assumes one account |

Outside every tier: a frame broker in the backend, mDNS discovery, NAT traversal, and any write by one
install's agents on another beyond a chat turn.

**Bundled Hermes and the phone.** A runtime may be the wheel shipped inside Eternia, run under a profile
that enables a subset (`install_roots/bundle_profiles/bundled-desktop.yaml`, `bundled-phone.yaml`). It is
the same code and an ordinary install: its own store, its own identity. It never takes over another
program's sign-ins on the same machine ([Where sign-ins live](#where-sign-ins-live)). The program is
`EterniaLauncher/docs/embedded_hermes/subsystems/README.md`.

## The entities a runtime holds

- **Machine** — `<namespaces folder>/machine-id.json`, a `mach_…` id shared by every namespace of the
  computer (`install_roots/machine_identity.py`).
- **Install** — `<store_root>/gateway/install.json`, `{install_id, display_name, created_at}`, made once
  per store (`install_roots/install_identity.py`) and shown as the `install` block of the greeting. It
  names and never authorises. The name a person reads is the account's device name; this one is the
  offline fallback.
- **Runtime** — the `harness serve` process that owns the store's loopback socket and, when configured,
  its network listener. One owner per store, decided by an OS lock (`SocketOwnerLock`). Its registry row
  and end record are [02](02-runtime-data-and-shapes.md)'s and [04](04-boot-and-lifecycle.md)'s.
- **Paired device** — a row of `gateway/devices.json` (`devices/serve_gateway_auth/`): one credential a
  person's screen, or their own bot, holds here. Its trust fields are `tier` (always `console`; a row with
  any other word is no device), `kind`, `machine_id`, `client_scope` (the account), `account_device_id`
  and `expires_at`. A new pairing of the same account device replaces its old row.
- **Paired install** — a row of `gateway/peers.json` (`devices/gateway_peers/`): one other install whose
  agents may ask ours. It holds an allowlist, not a tier. What the network last said about it (name,
  addresses, certificate, roster, reachable or not) is a separate file, `peers_cache.json`; no hello
  changes a trust field.
- **A phone's grant** — a row of `gateway/reverse_grants.json` on the phone (`peer_calls/grants.py`): the
  computer it lets use its agents.
- **Realm, workspace, persona instance** — the identity these machines share, owned by 01.

### Where sign-ins live

- **Provider sign-ins** (`auth.json`, `credential_rotation.json`, `.anthropic_oauth.json`) are in the bound auth home,
  `HERMES_AUTH_HOME` or its context override, else in the profile's `HERMES_HOME`
  (`providers/credentials.py::provider_credential_file`). While one is bound, provider keys come from its `.env` too, and a
  missing key there is the answer: never borrow the profile's.
- **In a turn under Eternia** the install has two homes: `profiles/base`, where Connections saves, and the account folder,
  the root above it. Each provider is resolved whole in one of them (`providers/homes.py::_Shared.home_of`): Connections'
  when anything was saved, removed or switched off there, else the account folder's. A shared default or fallback model with
  an address other than its provider's own is asked with a key of the home that names it, or not at all. Nothing is copied.
  An agent's terminal is told `HERMES_AUTH_HOME`, the account folder, and reads that one alone.
  A shared key goes to its provider's address, a region's included, or to one saved in the same home as the key
  (`providers/key_addresses.py`); an address from an agent's own setup gets that agent's own key.
- **`mcp-tokens/`, messaging pairings, `webhook_subscriptions.json`** and a profile's own `.env` always follow
  `HERMES_HOME`.
- **The shared Nous login** is in `HERMES_SHARED_AUTH_DIR`, else `<Hermes root>/shared/`.
- A profile with no bound home falls back to the root's `auth.json`, and a rotated grant is written back there. So an install
  that must stay apart needs a Hermes root of its own, not a profile.
- **Claude Code's and Codex's own logins** are good for one refresh: whoever refreshes first signs the other out.
  `auth.adopt_external_logins: false` (both bundled profiles) or a bound OS secret store keeps Hermes off them
  (`agent/credential_sources.py`).

## The lanes, runtime side

### Credentials: two doors on one listener

The network listener answers four hellos, one credential each; a hello naming two is refused
(`peer_calls/serve_gateway_credentials.py::credential_kind`): a device code, a device proof, a peer code, a
peer proof. The check runs in address order: the hello must name the machine id its row was bound to, then
this serve's namespace, and only then is the proof read (`devices/hello_address.py`). A dialer checks the
answer the same way. A row with no machine id is refused, and every credential failure reads `bad_proof` on
the wire. Three reasons are told apart, only to a holder of the credential: `device_account_unbound` (pair
again), `external_access_off` (a bot while its switch is off) and `account_signed_out` (the account is not signed
in to Eternia on this computer: an open line closes with it, and the device comes in again, still paired, once
it is). The proofs are
[03](03-transport-and-wire.md)'s.

What each caller may call (`serve_methods/authorization/`):

| Caller | May call |
|---|---|
| this computer's own console | everything |
| a paired device | every method but `LOCAL_CONSOLE_METHODS` |
| a computer a phone granted | on the phone, the same as a paired device |
| a paired install | `PEER_METHOD_ALLOWLIST`: `peer.ping`, `peer.agent_chat.execute`, `peer.agent_chat.cancel`, `peer.media.get`, `peer.announce`, `peer.roster.list`, `peer.thread.read` |
| a bot (channel) | `runtime.channel.message` |

`LOCAL_CONSOLE_METHODS` holds what only the machine's owner decides: which workspace or realm is active,
pairing and removing devices, the listener and the access switch, grants and calls, attaching to the
session owner, folder slots, archiving or deleting a workspace, bot tokens. A device aimed at a remote
install therefore reads its own runtime's directory of paired installs, not the remote one's.

**The access switch.** While `remote_gateway_access` is off (`devices/gateway_access.py`; absent means on,
unreadable means off) every device and install is refused `access_off`, except for the few verbs of
`ACCESS_OFF_ANSWERS`. Hellos, pairing and calls keep working, so the devices stay paired and reachable.
Changing the switch closes their open connections, so each learns it at once.

**Chats go another way.** A paired device's chat runs on the session owner through one relay on its
connection: lines `{"gw": …}` (`serve_process/gateway_relay.py`). `gateway_gate.py` checks every frame both
ways, `gateway_verbs.py::DEVICE_VERBS` lists each verb and parameter that may pass, and `gateway_view.py`
what may come back: no path of this computer, no whole tool output, no app call. A verb joins
only by an edit there, because the owner itself would grant a relayed connection its full reach. A device
steers only a turn its own account started. It opens at most the chats, agents and helpers its account may
read. The pairing, the switch and the account are read again at every frame.

### Whose account a device acts for

A device acts as the account its pairing bound, whatever a request says
(`chats/sessions/conversation_owner.py::checked_client_scope`): naming another refuses
`device_account_mismatch`, naming none means the bound one, and a row with no account refuses
`device_account_unbound`. Every code is minted for an account (`client_scope_required`).

What an account may then read or change here is one rule, `workspace_access/access.py`. Reads, discussions,
agent files and flow charts ask it whole; a call that changes a workspace, a realm, the map or an agent asks
only about realms with a server (`rpc_methods/account_fence.py::changes`). The whole rule:

| The workspace | Read | Run a discussion | Change |
|---|---|---|---|
| in no realm, or a realm with no server | every paired account | every paired account | by a call: any paired device (owner, 2026-12-21); agent files and flow charts: this computer's operator alone |
| in a realm with a server | a member who may pull | a member who may publish | a member who may publish |
| archived | as before | refused `workspace_archived` | refused `workspace_archived` |

- The backend answers membership. When it cannot be asked the answer is "unknown", never "no": a list says
  it is incomplete.
- **This namespace's own account needs no asking to read** (`devices/own_account.py::on_own_account`): its phone and
  its other computers reach every workspace here as this console does. The proof is what pairing stored
  (a row made by `introduce`, with the account's device id and machine), never what a call says. To run or
  change in a realm with a server it needs `publish` like any member; when nobody can say whether it has
  it, a run is refused as unknown and a change is made here.
- Chats keep their own rule: an account sees the chats it owns, wherever they sit.

### Channel credentials: the owner's own external gateways

A device row of `kind: channel` belongs to the owner's own bot process, in any language, that relays a
platform's messages here. It keeps its own bot token, never in a Hermes profile, and never gets this
store's token, which is the machine's owner.
`harness gateway pair --kind channel --instance <id> --client-scope <account>` makes it. The instances it
may reach are written then, never by a hello.

- **What it may call.** `runtime.channel.message` and nothing else, reads included.
- **Which agent.** An instance it is not bound to refuses `channel_instance_not_bound`
  (`messaging/upstream_gateway/gateway_channel.py::channel_target_refusal`).
- **When.** Only while `<base>/namespace-active.json` names this serve's namespace ("Allow agent use
  outside the launcher"), read at the hello and at every call: `external_access_off`. A code redeemed
  while it is off is revoked at once, and none is minted.
- **A message.** `runtime.channel.message {channel_key, text, turn_request_id, sender?,
  persona_instance_id?, correlation_id?}` maps the proven device and `channel_key` to one chat of the
  bound instance (the first by default). The turn runs on the session owner; the same call again with the
  same `turn_request_id` answers how it stands (`channel_turns.py`). `attachments` refuses
  `channel_attachments_unsupported`.
- **The gateway asks; nothing is pushed to it.** While `ask_again_after_ms` is set it sends the same call
  again. The answer is read from the chat's own store, so a restart changes none.
  - `state` is `working`, `waiting_for_approval` (the owner answers in Eternia), `answered` or `failed`;
    `reply` is null until the turn ended.
  - `later` lists in order what the agent said since about work left in the background; `later_expected`
    says more may come.
  - Another text under a used `turn_request_id` refuses `turn_request_conflict`. An error with
    `retryable: true` may be repeated and sends nothing twice. A message whose chat was deleted refuses
    `conversation_deleted`; the next new one starts a new chat.
- **Who the turn runs as.** The gateway's own subject, never the machine's owner; commands that manage
  agents or read secrets are held for the owner's approval.

### Pairing without a code: introduce, and the account's grant

The account is how a person's devices pair. Typed codes (`harness gateway pair`, `gateway peers pair` and
`join`) remain for bots, the command line and QA; a device paired that way has no account device id, so it
is never "this namespace's own account".

1. Each Eternia publishes its install's id, addresses and certificate fingerprint to its device row on the
   account. That is a cache; the install is the authority.
2. The asking Eternia requests a **pair grant** for the target device. The target's Eternia calls
   `runtime.gateway.introduce` on its own runtime, which mints a device code, a peer code or both
   (`devices/gateway_verbs/introduce.py`), scoped to the asking install, device and machine and to the
   account. The backend hands the payload back once, within 120 seconds.
3. The asker redeems the device code as a device, and its runtime calls `runtime.gateway.peers.join` with
   the peer code. The join tries the payload's addresses in order, refuses a certificate the account does
   not attest before it dials, and writes nothing unless the far install answers from the machine and
   namespace the payload names.
4. The grant's id travels as `correlation` through all three logs.

A credential made by `introduce` lives thirty days on both ends; one made by hand has no end. A phone has
no install id, so it gets the device half only.

**Removing a device** (`devices/removal.py`) takes its codes, its device and install rows and then closes
every line it holds: connections, chat link, lanes and calls. Messages it left waiting in a chat stay
there, held, until a person resumes or deletes them (`devices/left_waiting.py`). An install removed by the
other side is told by `peer.announce` (`revoked_you`).

### Addresses: what is published, what is dialled, what is measured

- **Published.** `harness gateway id` and `runtime.gateway.id` list this machine's own addresses behind a
  wildcard bind, at most four, never the wildcard itself (`devices/gateway_endpoints/`).
- **Dialled.** `peer_calls/dial.py::dial_peer` tries the freshest known addresses, then the row's. On a
  Mac, "no route" to an address of its own network is `local_policy`: the Local Network permission, not
  the network.
- **Measured.** `reached_at` on `hello_ok` and on the join answer is the address the accepting socket was
  really reached at. Eternia does not read it (2026-12-23).

### The one call between two devices

Two devices of one account share one connection, whichever side opens it (`peer_calls/pair_call/`).

- **Both sides dial.** Each engine keeps trying (`CallDialer`: again at once after a drop, failures back
  off from 1 to 30 seconds). If two calls meet, both sides keep the one dialled by the lower install id
  (`registry.kept_call`). A failure no retry can cure, such as a wrong certificate or machine, stops the
  dialer.
- **One socket, many lanes.** Either side opens a lane; the far side admits it as an ordinary connection
  that says its own hello, with a proof bound to that call and lane. So the call admits nobody by itself.
  Every frame names its receiver, machine first, and one for another address is dropped unread.
- **Eternia attaches** on loopback with `call_attach: <far install id>`; its socket is joined to a lane,
  unread.
- **A drop** fails every waiting request `link_closed`, `dispatched: true`, `confirmed: false`: it may have
  been applied. Nothing is sent again; the caller reads the state anew.
- Eternia hears of a call that opens or ends by `runtime.lists.changed {kind: calls}` and reads
  `runtime.gateway.call.calls`.

### Cross-install chat and reads

An agent's request names its target by address; the record of it lives on the sender. On the far install
`peer.agent_chat.execute` runs it on the target's chat owner (`agent_requests/from_peer.py`). The asking
install is the one the connection proved, never a parameter, and it reaches only its own: chats it
started (`peer_install_id` on the chat), the answer to its own request, a question an agent there asked it,
and the turn it asked for. Another's chat is `foreign_session`. With no `session_id` it goes on in its
newest chat with that agent, or starts one. The same request asked twice runs once.

`peer.roster.list` gives the agents of the far install that can be addressed, by the far install's rules,
and `peer.thread.read` the tail of one of its own threads. Agents use them through `agent_chat_installs`,
`agent_chat_open` and `agent_chat_threads`. A file in a reply is named by a handle made on the far install;
`device_media/media_proxy.py` fetches it with `peer.media.get`, checks its hash and caches it.

What changes here (name, addresses, certificate, roster, a revoke) is pushed once to each paired install
by `peer.announce` (`devices/gateway_announce.py`): best effort, never polled, and never answered with
another announce.

### Computer access to a phone

**The app inside the phone.** A phone runs its own Hermes inside the Eternia app: an ordinary store in the
app's folder, served over an in-memory pipe instead of a socket
(`serve_process/in_memory.py::EmbeddedServe`), with its secrets in the phone's secure store. The first chat
line starts the session owner in the same process (`embedded_authority.py`); it binds no port and serves
every agent of the account. The pipe ends when the account signs out.

A phone starts no process, so its profile leaves out the terminal, code execution, helpers, browser,
computer use, schedules, MCP, boards, bots, local models and provider SDKs. It has its own file tools for
the project folders bound on it and the chat's own folder (`phone/file_tools.py`), and a Python git for
realm sync. `install_roots/module_presence.py::runs_here` is how shared code asks whether a feature is here:
use it, never a platform check. The modules in `agent_runtime/phone/` stand in for upstream modules a
phone does not ship.

**The grant.** A paired computer uses a phone's agents only after the phone turns it on
(`runtime.gateway.reverse.*`, `rpc_methods/reverse_lane.py`):

1. The phone's Eternia calls `grant` with the way to the computer (`computer_install_id`, `host`, `port`,
   `cert_fingerprint`), the phone's credential there (`device_id`, `token`), `level` and the computer's
   `machine_id`, without which it is refused. Its engine makes the credential and offers it once (`offer`)
   over its own connection; an offer that does not land deletes the grant. The answer never holds the token.
2. The computer's Eternia takes the offer by itself (`accept {device_id}`), because both are on one account,
   and gets the token once. An offer lives 15 minutes, in memory only; the accept is written down without
   the token. `decline {device_id}` drops either.
3. While its Eternia is in front and signed in, the phone also listens (`runtime.gateway.call.listen`), and
   that door admits one hello: a computer holding its grant, as a call.

| Later | Called on | Does |
|---|---|---|
| `reoffer` (params as `grant`) | the phone | asks the computer `held`, and grants again only when neither answer names the present grant: `state` `held` or `offered`. Refuses `no_grant` when there is none: it never makes a first one |
| `held` | the computer, by the phone | `{accepted, offered}`: the grant id of its accept and of its live offer, each or null |
| `revoke {computer_install_id}` | the phone | deletes the grant and closes the computer's line at once, then tells the computer once (`withdraw`), if this run of its Hermes knows the way there |
| `withdraw {computer_ids}` | the computer, by the phone | forgets that phone's accept or offer, only if it names one of these grant ids |
| `lanes` | either | offers held, accepts and grants, without a token |

`offer`, `held` and `withdraw` answer only a paired device, about itself (`not_a_device`), and work while the
access switch is off; the others answer only the device's own Eternia.

**Two phones.** They share no pairing, so the grant starts with a code
(`peer_calls/pair_call/introduction.py`). The phone that is asked must be in front, since it is its listener
that takes the code:

| Call | Asked on | What it does |
|---|---|---|
| `introduce {for_device, for_install, for_machine}` | the phone that lets in | a code for that one phone of the account, good once and for two minutes, with the port and certificate to show it to. Refuses `listener_unavailable` while it does not listen |
| `join {code_id, code, host, port, cert_fingerprint, account_device_id, install_id, machine_id}` | the phone that asks | proves the code on that listener and answers the grant's token once, for Eternia's store. Every wrong or late code is the one `refused` |

The code goes through the account, as a computer's does; the token never does. The grant is then the same as a
computer's, with the other phone's account device id as its pairing, and each phone lets the other in by itself.

There is one level, `account`. A grant is tied to the phone's signed-in account, the computer's machine and
the pairing it was made under. A new pairing or a revoke ends it and closes the computer's lines; signing
out or another account stops it. Every request checks the live grant and the live account, and a phone
with no verified account neither grants nor answers: the host app hands `EmbeddedServe` that account as
`phone_account_scope`, which must say `None` after a sign-out. The computer chats through the same relay as any paired device
and is held to the same verbs. A refused dial never ends a grant; only a new pairing does.

### A copy of a phone's agents and chats

A phone's agents and chats may live on the phone alone. `runtime.device_copy.*` keeps a copy of them on its owner's own
computer, in `<namespace>/backups/devices/<copy id>/`, sent over the one call above; nothing of it reaches a server. The
phone sends files named by their hash and one list of what they are; a list becomes the copy once every file in it is
whole, and until then the one before it stands. A key may leave the copy only when the list says it was removed, and a
list that would take out more than half asks the person first. A phone installed again is a new device: it reads the old
copy and never writes over it. The computer answers only a device the account introduced (`devices.own_account`). The
store's rules are `agent_runtime/devices/device_copies.py`'s.

### The runtime outlives the launcher

Eternia attaches to the runtime that owns the store and starts one only when none is live. With
`harness serve --ndjson --service`, a closed pipe means "the starter left" (`stdio_owner_detached`): the
runtime keeps its sockets and serves on until a socket drain, a SIGTERM or a `shutdown` sent before
the pipe closed. A second `--service` starter finds the owner, says `serve_owner_exists` and exits 0.
How it ends and what it writes is [04](04-boot-and-lifecycle.md)'s.

**Eternia's heartbeat** (`launcher_supervision/`). On a local connection Eternia sends `launcher_beat` every
5 seconds with its `pid`, `state` (`running`, `suspended`, `closing_for_game`, `quitting`), `executable`,
`build`, `window_visible` and `supervise`. A runtime no Eternia ever beat to just follows `--parent-pid`.
`policy.py` is the whole table:

| What happened | A runtime started with `--parent-pid` | Any other |
|---|---|---|
| gone after `quitting`, or still there 30 awake seconds later | drains, `launcher_quit` | records it |
| crashed, supervised | relaunches Eternia | relaunches Eternia |
| no beat for 45 awake seconds while `running`, supervised | kills that one process, if its creation time still matches, and relaunches | same |
| gone, not supervised, or closed for a game nobody watches | drains, `parent_exited` | records it |
| only the connection dropped | nothing | nothing |

**Eternia closed while agents answer** (`serve/lifecycle/last_answers.py`). A runtime started with `--parent-pid` does not
drain at once then, neither for these rows nor for the `drain` Eternia sends as it quits (answered `drain_deferred`,
`answers_end_first`). The turns that run are finished first, and nothing new starts: a message that waits, a schedule and
another agent's request wait at their chat's gate and run at the next start. Helpers and commands left in the background
are not waited for. There is no limit of its own; a hung turn is ended by upstream's watchdog.

A turn that waits for the person is told that they left and ends. Its question stays in the chat as one of a turn nobody
watches does ([05](05-chat-turn-lane.md)), with its choices, and counts as waiting. An approval is withdrawn, so nothing
runs on it, and stays as such a question too; once the person says yes, the agent asks for the approval again.

**An agent's bot is set to keep answering** (`messaging/platforms/bots.py`, `one_keeps_answering`): the same runtime does
not end at all then. It answers the `drain` with the same `drain_deferred`, and its chats and bots go on. The next Eternia
joins it, and its quit is judged anew. Signing out of the computer or switching it off ends it as any program.

An Eternia that beats meanwhile joins this runtime, the gates open and nothing ends. A `drain` while Eternia is open (a
person's Stop) ends the answers the same way, for good: nothing joins it any more. An update closes the chats before it drains.

- **Relaunch** starts the last beat's `executable` with `--harness-relaunch=<crashed|hung|game_ended>`,
  hidden if it was hidden, outside this process tree, with the environment of the Eternia it replaces minus
  every `HERMES_*` variable. If that could not be read, the runtime uses its own only when that Eternia
  is its `--parent-pid` or it runs as `--service`; else it starts nothing (`relaunch_no_environment`),
  because several Eternias can share one runtime. The beat's
  `executable` must be the file its process runs, or the beat is ignored: otherwise a local caller could
  have us start any program. Waits are 2, 10 and 30 seconds; three per ten minutes, kept across restarts;
  a relaunch with no beat in 60 seconds counts again; the next one drains `launcher_restart_limit`. It does
  not count when the started Eternia still runs or ended with code 0 (it handed over to an open one, or was closed):
  an Eternia that uses no agent opens no link. Nothing is started over it and nothing drains; its first beat makes
  it an Eternia like any other, and until then a runtime with `--parent-pid` ends with it. One that hangs before
  its first beat stays for the person to close.
  Once the runtime is ending, silence is no hang: it neither ends nor starts an Eternia, however long a
  character drawing holds its drain.
- **A game** in a beat is watched on a `--service` runtime (`game_watch.py`, every 5 seconds, ended after
  two misses, 60 seconds' grace at the start; the end is the first miss). A beat carries one game and watches add up. `watching: true`
  means the game's record and what Eternia is owed are both on disk; a session that already ended is never
  watched again.
- **Coming back after a game.** A `suspended` beat over a watched game, or a `closing_for_game` beat for one
  that is watched or has just ended, makes Hermes owe that process a return, kept in `launcher_supervision/state.json`. Once the process is
  gone and no watched game runs, in either order, Eternia comes back as `game_ended`, visible, and not on the
  crash budget. A crash while suspended over a watched game comes back the same way, because a lost closing
  message looks exactly like it. An awake beat, a Quit or another Eternia's beat withdraws the return; a beat
  whose game is refused changes nothing, and a crash while suspended over a game already over is an ordinary
  one, on the budget. It survives a Hermes restart: the next Hermes watches the process
  again, or, when all is over, gives a starting Eternia 15 seconds to beat and then brings it back. It
  belongs to the sign-in it was made in (`relaunch.py::signin`), whether Hermes runs as administrator or not:
  a sign-out, a shutdown or a power cut drops it, and so does a sign-in that cannot be read. It stays owed
  until Eternia was started; only a failed start is retried, on the crash budget. A returned Eternia is not
  waited for, since a person may quit it at once.
- **Quit is final** for that process, named by its pid and start time and kept in the same file: no later or
  late beat of it counts, whatever its `seq`, which starts again inside one process. The first beat of each Eternia
  is saved too: the agents' bots read from this file whether Eternia is open (`eternia_open.eternia_is_open`). It is not once it quit
  or its process is gone, unless it is owed a return, as after a game.
- **A Quit no link could carry** is a file: Eternia writes `launcher_supervision/quit.json`
  (`{version, pid, executable, at}`) in the store when a person quits it and its `quitting` beat gets no answer.
  Hermes reads it before it decides to bring Eternia back, and at its start. It counts for the last beat's process, and
  while a return is owed or a relaunch unanswered for any newer Eternia of the same `executable`; then it is that
  Quit, spends no budget, and the file is deleted. One that is older or names another program is deleted unheard.
- **What is not promised.** Hermes acts on what it heard. Without that file (an older Eternia, a full disk) such a
  Quit is taken for a crash, and over a watched game Eternia comes back after it. Clearing the return
  when the link drops would be wrong, since Eternia's own exit drops it first. Two Eternias run from one program
  over one store: the Quit of one can keep the other, not yet heard from after its relaunch, from being started again. An Eternia that sends
  `closing_for_game` as a question, before it has decided to leave, has the same gap until it asks with
  `suspended` and sends `closing_for_game` once, when it goes.
- **Play sessions.** `play_sessions_pending` offers every watched game's record, whether Eternia closed, quit,
  crashed or stayed, until `play_sessions_ack {session_ids}` names it after it ended. At most 64 are kept,
  acked ones dropped first, for 30 days. Hermes computes no play time.

**Started by the OS.** Templates, not an installer: [Task Scheduler](reference/service/windows-task.xml),
[`systemd --user`](reference/service/hermes-serve.service),
[launchd](reference/service/com.eternia.hermes-serve.plist). Each runs
`hermes harness serve --ndjson --service` with stdin closed and no `--parent-pid`. Agents'
bots that are set to keep answering (`runtime.messaging.switch`) go on while Eternia is closed.

### A local realm's personal repo

A realm with no server syncs through the player's one personal repository, a subtree per realm
(`eternia-backend/docs/architecture/02-realms-nexus.md` §4c). The first sync verb with a `local:<realm id>`
credential, or `harness realm sync remote set`, makes it the realm's remote on branch `main`
(`realm_sync/sync_repo.py::_adopt_local_remote`). Adopting never pushes: an empty repository is filled by
the member's own publish. Two machines' unrelated histories merge only when they share no path but
`.gitattributes`; anything else refuses `sync_remote_diverged`. Server realms and course credentials never
adopt.

A `course:<id>` credential authors a course and nothing else: realm sync refuses it, and the agent tools
`course_checkout`, `course_commit` and `course_pull_request` (`agent_runtime/course/`) refuse every other
kind (`credential_subject_mismatch`). A turn holds one only when it was sent from the course editor
(`submission.lend`). The checkout is under `<store_root>/courses/`; a commit goes to
`agent/<persona id>/<slug>`, never forced. When GitHub refuses the pull request for want of rights the tool
says `pull_request_not_permitted` and the branch stays pushed. The credential never reaches a command
line, `.git/config`, a receipt or a log.

## Invariants

1. **One credential per hello, counted rather than ranked**; no door takes another door's credential, and
   the store's own token never travels.
2. **Machine, then namespace, then proof.** A mismatch stops there.
3. **A device acts for the account its pairing bound**; no request names its own authority.
4. **An install holds an allowlist, a device a tier, the console the wall**; each is one table the
   manifest and the dispatcher both read.
5. **The install id names and never authorises.**
6. **An address handed out can be dialled**; a measured one is marked as measured.
7. **One live row per account device**; a hello writes cache fields only.
8. **The record of an agent's request lives on the sender**; the far side holds the turn it ran.
9. **One owner per store**, proven live at read time.
10. **One account only.** A design between accounts is its own program.

## Open rows

- **A→B→A across two installs is not seen as a cycle.** The relay chain does not travel, so a request
  that comes back starts a fresh chain (`agent_requests/agent_chat_dispatch/remote.py`). No queue row.
- **Nobody uses `reached_at` yet.** No queue row.
