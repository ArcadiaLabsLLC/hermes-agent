"""The METHOD lane — named JSON-RPC 2.0 methods on the serve transports (the package map, rule 16).

Entry points (what calls in):

* ``dispatch.handle_request`` / ``dispatch.is_rpc_frame`` — the serve dispatcher
  (``harness_parts.serve.request_dispatch``) routes a ``jsonrpc``/``method`` frame here.
* ``method_manifest.manifest`` — rides ``ready`` / ``hello_ok`` / the ``version`` reply.
* ``protocol`` — the frames and ``ERR_*`` codes every handler and several
  services (``chat_turn``, ``persona_open_chat``, ``scope_activation``) spend.

Modules, lowest layer first (no module imports one above it — W0-G6).

Models:

- ``protocol``: the JSON-RPC 2.0 frame vocabulary: error codes, ok/err/notification frames, the deferred-reply
  sentinel and ``RpcContext`` (and the protocol prose, as its docstring).
- ``registry``: the ``@method`` registry of every named call with its tier.
- ``reasons``: names every ``data.reason`` this lane's own guards refuse with (``RpcRefusal``).
- ``twin_params``: lists the parameters each command-line-twin method honours, for the manifest's ``params``
  block.
- ``param_readers``: the refusing parameter readers (text, flag, string list), one validation body raising each
  lane's own exception.
- ``request_origin``: reads a request's optional ``origin`` (which Eternia action, caller and trigger asked) and
  carries it as one bounded token onto the serve's log receipts.

Policy:

- ``params``: the typed parameter readers the verb families share (workspace id, correlation id, level and map
  expectations and ids), ``ParamRefused`` and the shared guard frames.
- ``office_errors``: turns store exceptions into JSON-RPC error frames, as data, for the four office write verbs.

Lanes:

- ``caller_scope``: which account a caller may act as on a request; a paired device is held to the scope its
  pairing bound.
- ``chat_refusals``: a chat turn's and a chat open's refusals on the wire, the serve's JSON-RPC code for each kind.
- ``method_manifest``: the manifest that rides ``ready``, ``hello_ok`` and the ``version`` reply: methods, tiers,
  params and limits.
- ``dispatch``: detects a JSON-RPC frame, normalises the request, checks the caller against the method's tier and
  runs its handler.
- ``account_fence``: declares whose facts every read-tier method answers and hides a workspace's facts from an
  account that may not read that workspace, answering as if missing.
- ``identity``: the shared reply for agent edits (create, duplicate, delete, portrait, character) that turns the
  ``agents`` door's refusals into error frames.
- ``office_read``: ``runtime.office.get/subscribe/unsubscribe``: reads and watches a workspace's office, and logs
  every office write.
- ``office_actor_writes``: ``runtime.office.upsert/remove``: adds, changes or removes one actor row in the office.
- ``office_surface_writes``: ``runtime.office.surface.update/resolve_conflict``: updates the office surface and
  resolves a conflicting write.
- ``board``: ``runtime.board.card.*`` and ``.resolve_conflict``: adds, edits, moves, archives and restores a board
  card through the board store.
- ``level``: ``runtime.level.get/set/clear``: reads, saves and clears a workspace's level document.
- ``map``: ``runtime.map.list/get/set/clear``: lists, reads, saves and clears map documents.
- ``prefab``: ``runtime.prefab.*``: lists, reads, saves and clears a profile's prefab shelf.
- ``agent``: ``runtime.agent.*``: creates, places, retires, duplicates, deletes and previews edits to agents, and
  lists templates and the agent directory.
- ``chat``: opens an agent's chat, prewarms an agent, creates a conversation and sends or steers a chat message.
- ``chat_send_params``: reads ``runtime.chat.message``, ``.steer`` and ``peer.agent_chat.execute`` params into the
  chat turn's typed sends.
- ``chat_verbs``: a chat's history, search, content, rename, archive, delete, queue, rules, turn resolve and audit,
  and creating an agent instance.
- ``chat_goal``: ``runtime.chat.goal.*``: sets, reads, pauses, resumes and clears upstream's goal engine on a chat.
- ``chat_prompt_context``: ``runtime.prompt_context.chat``: one chat's latest prompt context in one call.
- ``channel``: ``runtime.channel.message``: takes one inbound message from the owner's own external gateway
  (Telegram and the like) into an agent.
- ``client``: ``runtime.client.capabilities``: records which server-to-client requests a connected client can
  answer.
- ``home``: ``runtime.home.next_chat.ensure/get``: makes sure Home has a ready next chat and reads it.
- ``operator_conversation``: reads, messages, stops and reports the status of one existing operator
  conversation.
- ``operator_inspection``: a conversation's models, settings, controls, memory, permissions, skills and approval
  answers, without running a turn.
- ``operator_history``: a conversation's checkpoints and undo/redo history: preview, apply, restore and recover.
- ``operator_subagents``: lists and inspects a conversation's child agents and sends them commands.
- ``console_operations``: the Agent Console's agent settings: model, profile, context, skills, permissions,
  toolsets, flows, prompt context and skill sync.
- ``console_suggestions``: the Console's suggestion settings and a conversation's suggestions, through the
  console drafts service.
- ``instance_history``: ``runtime.mission.list``: the account's native conversation directory.
- ``running_work_scoped``: ``runtime.work.running.scoped``: what is running now in one chat, agent or workspace,
  polled by revision, and which dispatches settled.
- ``work``: ``runtime.work.cancel/restart/background.promote`` and running lists: stops, restarts, backgrounds and
  lists what is running now.
- ``work_tasks``: ``runtime.work.<operation>``: the board Task operations, run off the reader lane.
- ``batch``: ``runtime.batch.*``: plans, starts, watches, stops, approves and lands a dispatcher batch of board
  rows.
- ``schedule``: ``runtime.schedule.*``: arms, disarms, lists, pauses and resumes the serve's clock that starts
  agent turns.
- ``scope``: ``runtime.workspace.use`` and ``runtime.realm.use/create/set_default/archive/unarchive``: switches
  the active workspace or realm and manages realms.
- ``workspace``: ``runtime.workspace.*``: creates, renames, archives, unarchives and deletes a workspace, moves it
  between realms and lists its conversations.
- ``workspace_slots``: a workspace's repo slots, recipes, category, guidance, artifacts and chat share/fold, and
  an agent's slots and recall.
- ``workspace_reads``: reads workspaces, realms, boards, operator channels and an agent's steering, fenced to the
  asking account.
- ``read_frames``: the read-tier calls' shared frame: their honoured params, id and scope readers, the account
  fence's refusal and the list and detail answers.
- ``agent_reads``: ``runtime.persona.instance.list/subscribe/resolve`` and ``runtime.persona.list/get``: a
  workspace's agents as lean rows and their watch, agent templates and alias resolution.
- ``chat_reads``: ``runtime.persona.chat.list/get/trace``: an agent's chats as lean rows, one chat by id and an
  agent's chat trace.
- ``list_watch``: ``runtime.lists.subscribe``: watches every list Eternia reads by call and pushes which one moved.
- ``prompt_reads``: ``runtime.prompt_observability.revision`` and ``runtime.skills.installed.list/get``: an agent's
  prompt revision token and the installed skill catalog.
- ``realm``: ``runtime.realm.sync.*``, ``.agents.*``, ``.adopt``, ``.publishing.push``: syncs, publishes and
  adopts a realm through the realms door.
- ``media``: ``runtime.media.index/get``: lists and streams media by handle, in chunks shared with the peer lane.
- ``project_files``: ``runtime.files.status/diff``: git status and one file's diff in this device's project
  folder.
- ``agent_files``: ``runtime.agent.files.*``: browses, reads, searches and writes an agent's roots as one confined
  file tree.
- ``peer``: the ``peer.*`` calls one install serves another: ping, agent chat run and cancel, media, announce,
  roster and thread read.
- ``gateway_peers``: lists and watches paired installs and their rosters, and reads and sets this machine's LAN
  listen and access settings.
- ``peer_roster``: asks a paired install who is on it, on this install's behalf, and caches the answer
  (``runtime.gateway.peers.roster``'s body).
- ``gateway_actions``: ``runtime.gateway.id/introduce/peers.join/peers.revoke/devices.list``: this install's
  identity, pairing and device list.
- ``reverse_lane``: ``runtime.gateway.reverse.*`` and ``.call.*``: phone grants, offers and accepts, and dialing,
  listening for and hanging up device calls.
- ``provider``: ``runtime.provider.*``: model providers: catalog, models, sign-in, keys, usage, refresh and
  sign-out.
- ``provider_agent_scope``: answers a provider read for one agent, under that agent's profile, the way its turn
  would run.
- ``default_model``: ``runtime.default_model.set/get``: reads and saves the serve profile's default model and
  provider.
- ``profile_identity``: ``runtime.profile.identity.get``: which profile this serve runs, beside the one a terminal
  ``hermes`` would edit.
- ``profiles``: ``runtime.profiles.avatar`` and ``.avatar.set``: reads and saves a profile's avatar image.
- ``speech``: ``runtime.speech.*``: speech model status, load and unload, streaming recognition, synthesis and
  call settings.
- ``text``: ``runtime.text.summarize``: one short summary through the user's own auxiliary model.
- ``local_inference``: ``runtime.embed.texts`` and ``runtime.vision.tag``: text embeddings and image tags from
  small local ONNX models.
- ``admission``: ``runtime.admission.*``: lets another Hermes process reserve, release and read the shared
  local-model memory budget.
- ``health``: ``runtime.health``: the same health block ``harness health`` prints.
- ``build_status``: ``runtime.build.status``: whether this serve runs the code that is installed.
- ``course``: ``runtime.course.checkout/commit/pull_request``: authors an agent on a git course.
- ``characters``: ``runtime.characters.*``: lists and reads character sheets and runs their generation steps
  (compose, rows, turnaround, reroll, recolour).
- ``character_assignment``: reads, sets and restores an agent's character, its appearance and portrait, with
  revision checks.
- ``pets``: ``runtime.pets.*``: a pet's portrait and sprite, the pet gallery and installing a pet.
- ``settles``: ``runtime.settles.list/rearm``: lists the settle-push outbox and re-arms a stuck entry.
- ``lens``: ``runtime.lens.*``: Eternia Lens: create, list, watch, episodes, proposals, receipts, budget, ingress
  and undo.
- ``lens_recipes``: ``runtime.lens.recipe.*``: lists, shares, withdraws and adds a workspace's shared Lens
  recipes.
- ``skills_pending``: ``runtime.skills.pending.*`` and ``.changes.list``: lists, approves and rejects staged skill
  writes and lists applied ones.
- ``skill_grants``: lists, adds and removes a workspace's own skills, and lists and shares a realm's folder
  skills.
- ``events_after``: ``runtime.events.after``: Lens and agent-turn events after a durable cursor, for a webhook
  source catching up.
- ``discussion``: ``runtime.discussion.*``: the discussions feature's calls and its change feed.
- ``messaging``: ``runtime.messaging.*``: the messaging bridge's status, its subscription and the messaging verbs.
- ``lazy_families``: registers the families that load on first ask, where the profile ships them (local LLM,
  discussions, Work tasks, batch, messaging).

Each verb family registers its handlers on import; the family import below is
in the original definition order, so ``method_names()`` and ``manifest()`` are
the same table the single module built. Stores written: none directly — every
write goes through the owning store (``OfficeStore``, ``LevelStore``,
``MapStore``, ``PrefabStore``, the agent/chat services). Never imported from here:
``hermes_cli.harness_parts.entry``.
"""

from __future__ import annotations

from agent_runtime.serve.authorization.decision import authorize_call
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.serve.rpc.serve_rpc import (
    protocol,
    registry,
    character_assignment,
    dispatch,
    params,
    office_read,
    office_actor_writes,
    office_surface_writes,
    board,
    level,
    map,
    prefab,
    agent,
    chat,
    home,
    channel,
    operator_conversation,
    operator_history,
    operator_inspection,
    console_suggestions,
    operator_subagents,
    console_operations,
    chat_prompt_context,
    running_work_scoped,
    instance_history,
    scope,
    workspace,
    workspace_slots,
    work,
    media,
    project_files,
    agent_files,
    peer,
    gateway_peers,
    gateway_actions,
    reverse_lane,
    provider,
    default_model,
    profile_identity,
    speech,
    text,
    local_inference,
    admission,
    health,
    build_status,
    chat_verbs,
    chat_goal,
    schedule,
    realm,
    course,
    client,
    characters,
    pets,
    profiles,
    settles,
    lens,
    lens_recipes,
    skills_pending,
    skill_grants,
    events_after,
    agent_reads,
    chat_reads,
    list_watch,
    prompt_reads,
    workspace_reads,
    lazy_families,
)
from agent_runtime.serve.rpc.serve_rpc.protocol import (
    DEFERRED,
    ERR_CONFLICT,
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_METHOD_NOT_FOUND,
    ERR_NOT_FOUND,
    RPC_CONTRACT_VERSION,
    RPC_REVISION,
    RpcContext,
    deferred_reply,
    is_deferred,
    notification,
    ok,
)
from agent_runtime.serve.rpc.serve_rpc.registry import (
    _METHODS,
    _METHOD_TIERS,
    method,
    method_names,
    method_tier,
    method_tiers,
)
from agent_runtime.serve.rpc.serve_rpc.dispatch import handle_request, is_rpc_frame
from agent_runtime.serve.rpc.serve_rpc.method_manifest import manifest
from agent_runtime.serve.rpc.serve_rpc.params import CORRELATION_ID_INVALID_REASON
from agent_runtime.serve.rpc.serve_rpc.office_read import _runtime_office_get
from agent_runtime.serve.rpc.serve_rpc.office_actor_writes import _runtime_office_upsert
from agent_runtime.serve.rpc.serve_rpc.agent import _runtime_agent_create
from agent_runtime.serve.rpc.serve_rpc.media import MEDIA_CONTRACT
from agent_runtime.serve.rpc.serve_rpc.peer import (
    PEER_ANNOUNCE_NAMES_OTHER_REASON,
    PEER_CHAT_NOT_A_PEER_REASON,
    PEER_PING_CONTRACT,
    PEER_THREAD_UNREADABLE_REASON,
)

__layer__ = "lanes"

__all__ = [
    "CORRELATION_ID_INVALID_REASON",
    "DEFERRED",
    "ERR_CONFLICT",
    "ERR_HANDLER_FAILED",
    "ERR_INVALID_PARAMS",
    "ERR_METHOD_NOT_FOUND",
    "ERR_NOT_FOUND",
    "MEDIA_CONTRACT",
    "PEER_ANNOUNCE_NAMES_OTHER_REASON",
    "PEER_CHAT_NOT_A_PEER_REASON",
    "PEER_PING_CONTRACT",
    "PEER_THREAD_UNREADABLE_REASON",
    "RPC_CONTRACT_VERSION",
    "RPC_REVISION",
    "STDIO_OWNER",
    "_METHODS",
    "_METHOD_TIERS",
    "RpcContext",
    "_runtime_agent_create",
    "_runtime_office_get",
    "_runtime_office_upsert",
    "authorize_call",
    "deferred_reply",
    "handle_request",
    "is_deferred",
    "is_rpc_frame",
    "manifest",
    "method",
    "method_names",
    "method_tier",
    "method_tiers",
    "notification",
    "ok",
]
