"""The METHOD lane — named JSON-RPC 2.0 methods on the serve transports (the package map, rule 16).

Entry points (what calls in):

* ``dispatch.handle_request`` / ``dispatch.is_rpc_frame`` — the serve dispatcher
  (``harness_parts.serve.request_dispatch``) routes a ``jsonrpc``/``method`` frame here.
* ``registry.manifest`` — rides ``ready`` / ``hello_ok`` / the ``version`` reply.
* ``protocol`` — the frames and ``ERR_*`` codes every handler and several
  services (``chat_turn``, ``persona_open_chat``, ``scope_activation``) spend.

Modules, lowest layer first (no module imports one above it — W0-G6):

=======================  ======  ================================================
module                   layer   owns
=======================  ======  ================================================
protocol                 models  frames, ``ERR_*`` codes, ``RpcContext`` (and the
                                 protocol prose, as its docstring)
registry                 models  ``_METHODS`` / ``_METHOD_TIERS`` and ``@method``
                                 (the rule-12 reference registry), the manifest
reasons                  models  ``RpcRefusal``: every ``data.reason`` a guard here spends
twin_params              models  the honoured ``params`` of every argv-twin method (L4.22)
param_readers            models  the refusing readers (``read_text``, ``read_flag``,
                                 ``read_strings``), each lane's own exception
params                   policy  the typed parameter readers, ``ParamRefused``, and
                                 the guard frames every office/level verb shares
office_errors            policy  store exception -> frame rows and the MRO walker
                                 the four office write verbs' tables use
dispatch                 lanes   ``handle_request``: the one reader of ``_METHODS``
office_read              lanes   ``runtime.office.get/subscribe/unsubscribe``
office_actor_writes      lanes   ``runtime.office.upsert/remove``
office_surface_writes    lanes   ``runtime.office.surface_update/resolve_conflict``
board                    lanes   ``runtime.board.card.*`` / ``.resolve_conflict`` (the
                                 board's write twins over ``BoardStore``)
level                    lanes   ``runtime.level.*``
map                      lanes   ``runtime.map.*``
prefab                   lanes   ``runtime.prefab.*`` (a profile's prefab shelf)
agent                    lanes   ``runtime.agent.create/retire``
chat                     lanes   open_chat, prewarm, ``runtime.chat.message/steer``
chat_send_params         lanes   the chat verbs' params read into the chat turn's typed
                                 sends, then handed to ``perform_chat_turn``
channel                  lanes   ``runtime.channel.message`` (the owner's external gateways)
operator_conversation    lanes   exact-session read, message, Stop and execution status
operator_inspection      lanes   native session model controls, usage and skills
chat_prompt_context      lanes   ``runtime.prompt_context.chat`` (one chat's latest prompt
                                 context, through the store's latest-pointer index)
running_work_scoped      lanes   ``runtime.work.running.scoped`` (a chat's, agent's or workspace's
                                 running work, lean, polled by revision)
instance_history         lanes   account-scoped native conversation directory
scope                    lanes   ``runtime.workspace.use`` / ``runtime.realm.use``
workspace_slots          lanes   ``runtime.workspace.slots.*`` / ``.slot.*`` (repo slots) and the
                                 workspace's content (``.category.set``, ``.guidance.set``,
                                 ``.artifacts.list``, ``.chat.share``, ``.chat.fold``)
work                     lanes   ``runtime.work.cancel`` / ``.restart`` (Stop and Restart a row)
media                    lanes   ``runtime.media.index/get``
project_files            lanes   ``runtime.files.status`` / ``.diff`` (git on this device's folder; local console)
agent_files              lanes   ``runtime.agent.files.tree/read/grep`` (an agent's roots as one
                                 confined tree; ``agent_runtime/workspaces/project_files/agent_tree.py``)
peer                     lanes   the ``peer.*`` verbs
gateway_peers            lanes   ``runtime.gateway.peers.*``
gateway_actions          lanes   ``runtime.gateway.id`` / ``.introduce`` / ``.peers.join`` /
                                 ``.peers.revoke`` / ``.devices.list`` (the ``harness gateway``
                                 verbs, run in process)
reverse_lane             lanes   ``runtime.gateway.reverse.dial`` / ``.hangup`` / ``.lanes`` (a
                                 phone's outbound lane to a computer it granted)
provider                 lanes   ``runtime.provider.*`` (catalog, sign-in, usage)
default_model            lanes   ``runtime.default_model.set`` / ``.get`` (the serve
                                 profile's ``model.default`` / ``model.provider``)
profile_identity         lanes   ``runtime.profile.identity.get`` (the serve profile beside
                                 the terminal's sticky one; ``agent_runtime/install_roots/profile_identity.py``)
speech                   lanes   ``runtime.speech.*`` (load, recognize, synthesize)
text                     lanes   ``runtime.text.summarize`` (an auxiliary-task summary;
                                 ``agent_runtime/console/drafts/text_summary.py``)
local_inference          lanes   ``runtime.embed.texts`` / ``runtime.vision.tag`` (small
                                 local ONNX models; ``agent_runtime/providers/local_inference/``)
admission                lanes   ``runtime.admission.*`` (the model memory budget)
health                   lanes   ``runtime.health`` (the ``harness health`` block)
build_status             lanes   ``runtime.build.status`` (the running build against the
                                 installed one; ``agent_runtime/install_roots/build_status.py``)
chat_verbs               lanes   the chat-family argv twins (history, instance
                                 create, turn resolve, queue skill, delete)
chat_goal                lanes   ``runtime.chat.goal.*`` (upstream's goal engine on a
                                 chat root; ``agent_runtime/chat_turn/engine/chat_goal.py``)
schedule                 lanes   ``runtime.schedule.arm/disarm/list`` (the serve's
                                 scheduler; ``work_store/serve_scheduler.py``)
realm                    lanes   ``runtime.realm.sync.*`` / ``.skills.*`` /
                                 ``.agents.*`` / ``.adopt`` (the realm argv twins)
course                   lanes   ``runtime.course.*`` (agent authoring on a git
                                 course; ``agent_runtime/work/course/course_authoring.py``)
characters               lanes   ``runtime.characters.list/status/thumb/sprite/recolour``
                                 (the character-sheet read twins; recolour writes)
pets                     lanes   ``runtime.pets.thumb`` (a pet's idle-frame portrait,
                                 bytes inline; ``agent/pet/store.py``) and
                                 ``runtime.pets.gallery`` / ``.sprite`` / ``.install`` (the
                                 ``harness pets`` verbs' payloads, run in process)
profiles                 lanes   ``runtime.profiles.avatar`` (a profile's avatar image,
                                 bytes inline; ``profile_context.profile_home_for_token``)
character_assignment     lanes   ``runtime.character.assignment.*`` (shared agent identity)
settles                  lanes   ``runtime.settles.list/rearm`` (the settle-push
                                 outbox's operator verbs)
lens                     lanes   ``runtime.lens.*`` (Eternia Lens; code under
                                 ``agent_runtime/lens/``)
lens_recipes             lanes   ``runtime.lens.recipe.list/share/withdraw/add`` (a
                                 workspace's shared Lens recipes; ``lens/recipe_shelf.py``)
skills_pending           lanes   ``runtime.skills.pending.list/approve/reject`` (staged
                                 skill writes; ``agent_runtime/skills/review_pending.py``)
                                 and ``runtime.skills.changes.list`` (applied changes)
skill_grants             lanes   ``runtime.workspace.skills.list`` / ``.add`` / ``.remove`` (the
                                 ``skills`` feature's workspace skills), ``runtime.realm.skills.list``
                                 / ``.share`` (a realm's folder skills; Share moves a local one in)
events_after             lanes   ``runtime.events.after`` (Lens/turn events after a durable
                                 cursor; ``agent_runtime/store/event_cursor.py``)
reads                    lanes   the lean, scoped lists and their detail calls:
                                 ``runtime.persona.instance.list``,
                                 ``runtime.persona.list`` / ``.get``,
                                 ``runtime.workspace.list`` / ``.get``,
                                 ``runtime.realm.list`` / ``.get``,
                                 ``runtime.board.list`` / ``.get``,
                                 ``runtime.persona.chat.list``,
                                 ``runtime.persona.chat.trace``,
                                 ``runtime.operator.channel.list`` / ``.get``,
                                 ``runtime.persona.instance.resolve`` (never ``snapshot``)
=======================  ======  ================================================

Each verb family registers its handlers on import; the family import below is
in the original definition order, so ``method_names()`` and ``manifest()`` are
the same table the single module built. Stores written: none directly — every
write goes through the owning store (``OfficeStore``, ``LevelStore``,
``MapStore``, ``PrefabStore``, the agent/chat services). Never imported from here:
``hermes_cli.harness_parts.entry``.
"""

from __future__ import annotations

from agent_runtime.chat_tools import authorize_call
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
    reads,
    workspace_reads,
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
    manifest,
    method,
    method_names,
    method_tier,
    method_tiers,
)
from agent_runtime.serve.rpc.serve_rpc.dispatch import handle_request, is_rpc_frame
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
