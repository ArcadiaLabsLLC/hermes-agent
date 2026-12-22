"""The method lane's manifest: which methods this runtime offers, the credential each wants and the
parameters each honours, for the greeting frames (``ready`` / ``hello_ok`` / the ``version`` reply).

It reads the ``@method`` registry, where every verb family publishes its parameter table when it loads
(``registry.publish_params``), so it imports no family; the lower features' tables it reads from their doors.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.serve.rpc.serve_rpc.protocol import RPC_CONTRACT_VERSION, RPC_REVISION
from agent_runtime.serve.rpc.serve_rpc.registry import method_names, method_tiers, published_params

__layer__ = "lanes"


def _required() -> dict[str, list[str]]:
    """Which of its ``params`` a method is refused without, additive like them: only the families whose own check reads
    such a table (``REALM_REQUIRED``, ``DISCUSSION_METHODS``). A method not in it says nothing about what it needs."""

    from agent_runtime.discussions import DISCUSSION_METHODS, DISCUSSION_PREFIX
    from agent_runtime.realms import REALM_REQUIRED_PARAMS

    discussions = {DISCUSSION_PREFIX + op: sorted(needs) for op, (_, needs, _optional) in DISCUSSION_METHODS.items()}
    return dict(sorted({**discussions, **{name: list(keys) for name, keys in REALM_REQUIRED_PARAMS.items()}}.items()))


def manifest() -> dict[str, Any]:
    """What this runtime's method lane offers, for the greeting frames.

    Rides ``ready`` / ``hello_ok`` / the ``version`` reply. A client reads it
    once and knows both which methods exist and whether it understands their
    shape; a runtime that predates the lane carries no ``rpc`` block at all,
    which reads as "argv only" rather than as an error.

    ``tiers`` (Stage A1) says WHAT CREDENTIAL each method wants, so a connector
    can know before it tries. Additive by the set-plus-integer rule this
    module's header states and the D12 rollout already proved: it adds a key
    beside ``methods`` and changes no existing method's request or result shape,
    so ``RPC_CONTRACT_VERSION`` does not move. A client that ignores it is a
    client that keeps working — which is the point of shipping the declaration
    one stage ahead of the enforcement.

    It is deliberately a MAP and not a per-method sub-object. A tier is one
    string, and ``{"runtime.office.get": "read"}`` is the shape a client can
    index; wrapping each value in ``{"tier": …}`` would buy room for fields that
    do not exist and would make the addition of one look like a shape change.

    ``params`` (R-C8) says WHICH KEYS a method honours, for the same reason and
    under the same additive rule. The C5 field run is why: a console send to the
    Mac was refused before a byte left the launcher, because the launcher's
    lowering could see that ``runtime.chat.message`` EXISTS and not that it
    ignores ``workspace_name``, and a client that cannot tell "ignored" from
    "honoured" must assume the worst about every key it is not certain of. This
    lane ignores unknown params by contract — a client cannot be refused for a
    key a runtime has never heard of — so the only way to make that safe is to
    publish what is heard. It covers opening and sending chats: they are the
    ones whose surface an operator types into, and a block that claimed to be
    exhaustive over twenty-six methods would be a promise this function cannot
    keep. A client reading a manifest with NO ``params`` block reads it as "the
    runtime that predates R-C8", not as "no params" — the same way a runtime
    with no ``rpc`` block at all reads as "argv only".

    Send parameters come from ``chat_turn``'s normalizer tuples; open parameters
    come from ``persona_open_chat``. Scoped opens never fall back to an older,
    account-blind lane. The argv twins publish theirs too (owner ruling L4.22,
    2026-10-10): ``serve_rpc.twin_params.TWIN_METHOD_PARAMS`` (characters, health,
    the five chat-family verbs and the ten ``runtime.realm.*`` verbs).

    ``limits`` says how much a client may SEND, under the same additive rule.
    ``operator_text`` is ``operator_message.operator_text_admission()``: the length
    every operator-text door (``runtime.chat.message``, ``runtime.chat.steer``,
    ``runtime.operator.conversation.message``, the CLI) admits, and the unit it counts
    in, so a composer can refuse before send instead of copying the number.
    ``files`` is ``files_capability()`` — the native conversation lane's
    ``files_capability()``, one owner of the number (D2.01) — the bound on
    ``runtime.chat.message``'s ``files`` (RT-MISSION-CHAT-MESSAGE-TAKES).
    ``images`` is ``operator_images.images_limits()``: the count, decoded bytes per
    picture and media types ``runtime.chat.message``'s ``images`` is refused on.

    ``permission_modes`` is ``permission_modes.PERMISSION_MODES``: the modes a person
    may pick for a session (``runtime.persona.permission.set``), in the order a
    chooser lists them. A constant, so it rides the manifest rather than a call.

    ``revision`` is :data:`~agent_runtime.serve.rpc.serve_rpc.protocol.RPC_REVISION`: how
    new the answers are, rising with each answer a client is built to rely on.
    A client floors on it and asks its user to update the harness below the
    floor, so an older answer reads as "update" and never as an empty or
    refused one. Additive like the blocks above; a manifest without it is a
    runtime from before it, revision 0.
    """

    from agent_runtime.agents import AGENT_CREATE_METHOD_PARAMS, AGENT_PLACE_METHOD_PARAMS, EDIT_METHOD_PARAMS
    from agent_runtime.chats import CONVERSATION_LIST_METHOD, CONVERSATION_LIST_METHOD_PARAMS, files_capability
    from agent_runtime.chat_views import MISSION_PARAMS
    from agent_runtime.vocabulary import PERMISSION_MODES
    from agent_runtime.chat_turn import images_limits, operator_text_admission
    from agent_runtime.chats import (OPEN_CHAT_METHOD, OPEN_CHAT_METHOD_PARAMS,
                                     CREATE_CONVERSATION_METHOD, CREATE_CONVERSATION_METHOD_PARAMS)
    from agent_runtime.discussions import DISCUSSION_METHODS, DISCUSSION_PREFIX
    from agent_runtime.realms import REALM_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.twin_params import (COURSE_METHOD_PARAMS, PERSONA_TOOLSET_METHOD_PARAMS, SKILL_MODE_METHOD_PARAMS,
                              TWIN_METHOD_PARAMS)
    from agent_runtime.subagents import METHOD_PARAMS as SUBAGENT_METHOD_PARAMS
    from agent_runtime.install_roots import runs_here

    # The Work read params ride beside the Work methods: where the profile switches Work off (the
    # phone's, bundled-phone.yaml) there are neither, as ``lazy_families.ensure_work_methods`` registers none.
    installed = method_names()
    WORK_READ_METHOD_PARAMS: dict[str, tuple[str, ...]] = {}
    if runs_here("agent_runtime.work.boards.service"):
        from agent_runtime.work import BATCH_METHOD_PARAMS, READ_METHOD_PARAMS as work_params
        WORK_READ_METHOD_PARAMS = {k: v for k, v in {**work_params, **BATCH_METHOD_PARAMS}.items() if k in installed}
    LOCAL_LLAMA_METHOD_PARAMS: dict[str, tuple[str, ...]] = {}
    if runs_here("agent_runtime.local_llm.manager"):
        from agent_runtime.local_llm import LOCAL_LLAMA_METHOD_PARAMS

    return {
        "contract": RPC_CONTRACT_VERSION,
        "revision": RPC_REVISION,
        "methods": installed,
        "tiers": method_tiers(),
        "params": {
            name: list(keys) for name, keys in sorted({
                **published_params(),
                **{DISCUSSION_PREFIX + op: tuple(sorted((*required, *optional)))
                   for op, (_, required, optional) in DISCUSSION_METHODS.items()},
                "runtime.agent.create": AGENT_CREATE_METHOD_PARAMS,
                "runtime.agent.place": AGENT_PLACE_METHOD_PARAMS,
                OPEN_CHAT_METHOD: OPEN_CHAT_METHOD_PARAMS,
                CREATE_CONVERSATION_METHOD: CREATE_CONVERSATION_METHOD_PARAMS,
                CONVERSATION_LIST_METHOD: CONVERSATION_LIST_METHOD_PARAMS,
                "runtime.mission.list": MISSION_PARAMS,
                **TWIN_METHOD_PARAMS,
                "runtime.realm.revoked": REALM_PARAMS["runtime.realm.revoked"],
                "runtime.realm.skills.list": ("client_scope", "expected_binding", "install_id", "realm_id", "workspace_id"),
                "runtime.realm.skills.share": ("credential", "dry_run", "expected_binding", "expected_share_revision", "install_id", "pointer", "realm_id", "workspace_id"),
                **COURSE_METHOD_PARAMS,
                **PERSONA_TOOLSET_METHOD_PARAMS,
                **SKILL_MODE_METHOD_PARAMS,
                **SUBAGENT_METHOD_PARAMS,
                **WORK_READ_METHOD_PARAMS,
                **EDIT_METHOD_PARAMS,
                **LOCAL_LLAMA_METHOD_PARAMS,
                # Listed with the workspace content contract the launcher mirrors.
                "runtime.persona.instance.recall.set": ("persona_instance_id", "enabled", "issued_at"),
            }.items())
        },
        "required": _required(),
        "limits": {"operator_text": operator_text_admission(), "files": files_capability(), "images": images_limits()},
        "permission_modes": list(PERMISSION_MODES),
    }
