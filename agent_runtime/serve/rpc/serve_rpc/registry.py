"""The ``@method`` registry — the program's reference implementation of rule 12.

``_METHODS`` (name → handler) and ``_METHOD_TIERS`` (name → tier) are written
ONLY by :func:`method`; the manifest and the dispatcher read them. Every verb
family module registers itself on import, and ``serve_rpc/__init__`` imports
the families in their original registration order so ``method_names()`` and
``manifest()`` are unchanged by the package split.
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.vocabulary import TIER_CONSOLE, TIERS

from agent_runtime.serve.rpc.serve_rpc.protocol import RPC_CONTRACT_VERSION, RPC_REVISION, RpcContext, err, ok

__layer__ = "lanes"

__all__ = [
    "_METHODS",
    "_METHOD_TIERS",
    "_ensure_batch_methods",
    "_ensure_discussion_methods",
    "_ensure_local_llama_methods",
    "_ensure_messaging_methods",
    "_ensure_work_methods",
    "ensure_lazy_families",
    "manifest",
    "method",
    "method_names",
    "method_takes_client_scope",
    "method_tier",
    "caller_may_send_pictures",
    "method_tiers",
]


_METHODS: dict[str, Callable[[Any, dict, RpcContext], dict]] = {}


#: name → the tier a caller must hold to run it. A PARALLEL registry rather than
#: a field on the handler, for the same reason ``_METHODS`` is a dict and not an
#: attribute sweep: the manifest and the gate both want the whole mapping, and a
#: thing you can iterate is a thing a test can assert is complete. Every entry is
#: written by :func:`method`, which has no default — see there.
#:
#: The classification rule is one line: **a level MUTATION is ``console``,
#: everything else is ``read``.** So the four ``runtime.office`` writes and both
#: ``runtime.agent`` verbs are ``console`` (the word their own docstrings and
#: canon 06 already used), while ``get`` / ``subscribe`` / ``unsubscribe`` are
#: ``read``.
#:
#: ``runtime.persona.prewarm`` is the one row worth arguing, and it is ``read``:
#: its contract is that it "writes no store state, emits no event and mints no
#: id", which is the same sentence that makes ``runtime.office.get`` a read. It
#: spends CPU, but spending CPU is a rate-limiting question and rate limiting is
#: not a tier — a verb that writes nothing is ``read`` whoever calls it.
#:
#: The gateway's two chat verbs (Stage 3) are the row that stretches the one-line
#: rule, and they are ``console``: a chat turn is not itself a level mutation,
#: but it RUNS AN AGENT WITH TOOLS, which can place, retire, write and dispatch.
#: A tier below ``console`` for them would be a door around ``console``. The full
#: argument, including why a new ``chat`` word would have refused every
#: already-paired console device, is on ``_runtime_chat_message``.
_METHOD_TIERS: dict[str, str] = {}

#: The methods registered ``takes_client_scope=False``: they refuse a key they do not know and read no
#: account scope, so the dispatcher hands a paired device's checked scope to none of them
#: (``dispatch._hears_client_scope``).
_METHODS_WITHOUT_CLIENT_SCOPE: set[str] = set()


def method(name: str, tier: str, *, takes_client_scope: bool = True):
    """Register a handler AND declare the tier a caller must hold to run it.

    ``takes_client_scope=False`` is the declaration of a STRICT method that publishes no ``params``
    list: it refuses a key it does not know and reads no account scope, so the serve dispatcher never
    writes a paired device's checked ``client_scope`` into its params (row
    ``RT-PKG-A-DEVICE-PAIRED-WITHOUT-AN-ACCOUNT-IS-REFUSED-ON-EVERY-HELLO-AND-A-BOUND-DEVICES-STRICT-CALLS-ANSWER``).
    The default is the safe direction: a method that reads ``client_scope`` and forgets the flag
    still receives the checked scope; a strict one that forgets it refuses a device's call loudly.

    ``tier`` is REQUIRED and has no default. A default is what turns a
    registration into a hole — either it defaults open, and a new verb ships
    unguarded the day someone forgets, or it defaults closed and a forgotten
    read verb breaks a client that was working. Requiring the word makes
    "which tier is this?" a question the author answers at the moment they know
    the answer, and makes a tierless method unrepresentable rather than merely
    untested.

    An unknown tier raises HERE, at import, rather than at the first call: the
    registry is built when the module loads, so a typo is a boot failure with a
    name in it instead of a verb that mysteriously refuses in the field.
    """

    if tier not in TIERS:
        raise ValueError(
            f"unknown tier {tier!r} for method {name!r}; expected one of {TIERS}"
        )

    def dec(fn):
        _METHODS[name] = fn
        _METHOD_TIERS[name] = tier
        if takes_client_scope:
            _METHODS_WITHOUT_CLIENT_SCOPE.discard(name)
        else:
            _METHODS_WITHOUT_CLIENT_SCOPE.add(name)
        return fn

    return dec


def _ensure_discussion_methods():
    if "runtime.discussion.capabilities" not in _METHODS:
        from agent_runtime.serve.rpc.serve_rpc.discussion import register
        register(method, ok, err)


def _ensure_local_llama_methods():
    from agent_runtime.install_roots import runs_here

    # The phone's profile switches the local LLM adapter off (bundled-phone.yaml; it ships pinned), so it has
    # no such methods.
    if "runtime.local_llama.status" not in _METHODS and runs_here("agent_runtime.providers.local_llama"):
        from agent_runtime.providers import register_local_llama_rpc as register
        register(method, ok, err)


def _ensure_work_methods():
    from agent_runtime.install_roots import runs_here

    # MUTATION: back to a presence probe and test_feature_gates_ask_the_profile's verb case reddens (the
    # phone ships Work pinned).
    if "runtime.work.capabilities" not in _METHODS and runs_here("agent_runtime.work.boards.service"):
        from agent_runtime.serve.rpc.serve_rpc.work_tasks import register
        register(method)


def _ensure_batch_methods():
    # The batch dispatcher rides Work (dispatcher plan §3); the phone's profile switches both off.
    from agent_runtime.install_roots import batch_dispatcher_runs_here, runs_here

    if "runtime.batch.plan" not in _METHODS and batch_dispatcher_runs_here() and runs_here("agent_runtime.work.boards.service"):
        from agent_runtime.serve.rpc.serve_rpc.batch import register
        register(method)


def _ensure_messaging_methods():
    from agent_runtime.install_roots import runs_here

    # p10-messaging: both bundle manifests switch the package off, so a bundled build has no such methods.
    if "runtime.messaging.status" not in _METHODS and runs_here("agent_runtime.messaging.platforms"):
        from agent_runtime.serve.rpc.serve_rpc.messaging import register
        register(method)


#: The lazily registered verb families, in registration order. The ONE list both
#: :func:`method_names` and ``dispatch.handle_request`` read (through
#: :func:`ensure_lazy_families`), so a new family is one row here rather than a
#: call copied into two sites that drift.
_LAZY_FAMILIES: tuple[Callable[[], None], ...] = (
    _ensure_local_llama_methods,
    _ensure_discussion_methods,
    _ensure_work_methods,
    _ensure_batch_methods,
    _ensure_messaging_methods,
)


def ensure_lazy_families() -> None:
    """Register every lazy verb family (each ``_ensure_*`` is idempotent)."""

    for ensure in _LAZY_FAMILIES:
        ensure()


def method_names() -> list[str]:
    # Registration is lazy to keep imports one-directional and avoid eager
    # filesystem/process work on every client of the method manifest.
    ensure_lazy_families()
    return sorted(_METHODS)


def method_tier(name: str) -> str:
    """The declared tier, or ``console`` for a name that has none.

    Unreachable through :func:`method`, which requires the word. It is the
    fallback for a registry mutated by some other path (a test monkeypatching
    ``_METHODS``, a future dynamic registration), and it fails CLOSED because the
    only safe answer to "nobody declared what this needs" is the strongest tier.
    """

    return _METHOD_TIERS.get(name, TIER_CONSOLE)


def caller_may_send_pictures(connection) -> bool:
    """Whether the caller behind a socket connection may call ``runtime.chat.message`` (so send its pictures): the
    socket admitter is handed this and reads it before it accepts an enlarged chat line."""

    from agent_runtime.serve.authorization.callers import caller_for_connection
    from agent_runtime.serve.authorization.decision import authorize_call
    from agent_runtime.chat_turn import CHAT_MESSAGE_METHOD

    return authorize_call(method_tier(CHAT_MESSAGE_METHOD), caller_for_connection(connection),
                          method=CHAT_MESSAGE_METHOD).ok


def method_takes_client_scope(name: str) -> bool:
    """False for a method registered ``takes_client_scope=False`` (see :func:`method`)."""

    return name not in _METHODS_WITHOUT_CLIENT_SCOPE


def method_tiers() -> dict[str, str]:
    """The whole mapping, sorted, for the manifest and for tests."""

    return {name: method_tier(name) for name in method_names()}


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
    2026-10-10): ``serve_rpc.twin_params.TWIN_METHOD_PARAMS`` and the
    ``runtime.board.*`` writes from ``board.BOARD_METHOD_PARAMS`` (characters, health,
    the five chat-family verbs and the ten ``runtime.realm.*`` verbs in the first).

    ``limits`` says how much a client may SEND, under the same additive rule.
    ``operator_text`` is ``operator_message.operator_text_admission()``: the length
    every operator-text door (``runtime.chat.message``, ``runtime.chat.steer``,
    ``runtime.operator.conversation.message``, the CLI) admits, and the unit it counts
    in, so a composer can refuse before send instead of copying the number.
    ``files`` is ``operator_files.files_limits()`` — the native conversation lane's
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
    from agent_runtime.serve.rpc.serve_rpc.chat_send_params import CHAT_TURN_METHOD_PARAMS
    from agent_runtime.chats import CONVERSATION_LIST_METHOD, CONVERSATION_LIST_METHOD_PARAMS, MISSION_PARAMS
    from agent_runtime.chat_turn import files_limits
    from agent_runtime.chat_turn import images_limits
    from agent_runtime.vocabulary import PERMISSION_MODES
    from agent_runtime.chat_turn import operator_text_admission
    from agent_runtime.chats import (OPEN_CHAT_METHOD, OPEN_CHAT_METHOD_PARAMS,
                                     CREATE_CONVERSATION_METHOD, CREATE_CONVERSATION_METHOD_PARAMS)
    from agent_runtime.discussions import DISCUSSION_METHODS, DISCUSSION_PREFIX
    from agent_runtime.realms import REALM_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.board import BOARD_METHOD_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.read_frames import READ_METHOD_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.home import ENSURE_PARAMS as HOME_ENSURE_PARAMS, GET_PARAMS as HOME_GET_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.channel import CHANNEL_MESSAGE_METHOD_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.twin_params import (COURSE_METHOD_PARAMS, PERSONA_TOOLSET_METHOD_PARAMS, SKILL_CHANGES_METHOD_PARAMS,
                              TWIN_METHOD_PARAMS)
    from agent_runtime.agents import METHOD_PARAMS as SUBAGENT_METHOD_PARAMS
    from agent_runtime.install_roots import runs_here

    # The Work read params ride beside the Work methods: where the profile switches Work off (the
    # phone's, bundled-phone.yaml) there are neither, as ``_ensure_work_methods`` registers none.
    installed = method_names()
    WORK_READ_METHOD_PARAMS: dict[str, tuple[str, ...]] = {}
    if runs_here("agent_runtime.work.boards.service"):
        from agent_runtime.work import BATCH_METHOD_PARAMS, READ_METHOD_PARAMS as work_params
        WORK_READ_METHOD_PARAMS = {k: v for k, v in {**work_params, **BATCH_METHOD_PARAMS}.items() if k in installed}
    LOCAL_LLAMA_METHOD_PARAMS: dict[str, tuple[str, ...]] = {}
    if runs_here("agent_runtime.providers.local_llama"):
        from agent_runtime.providers import LOCAL_LLAMA_METHOD_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.workspace_slots import WORKSPACE_CONTENT_METHOD_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.agent_files import AGENT_FILES_METHOD_PARAMS
    from agent_runtime.serve.rpc.serve_rpc.media import MEDIA_METHOD_PARAMS

    return {
        "contract": RPC_CONTRACT_VERSION,
        "revision": RPC_REVISION,
        "methods": installed,
        "tiers": method_tiers(),
        "params": {
            name: list(keys) for name, keys in sorted({
                **CHAT_TURN_METHOD_PARAMS,
                **{DISCUSSION_PREFIX + op: tuple(sorted((*required, *optional)))
                   for op, (_, required, optional) in DISCUSSION_METHODS.items()},
                "runtime.agent.create": AGENT_CREATE_METHOD_PARAMS,
                "runtime.agent.place": AGENT_PLACE_METHOD_PARAMS,
                OPEN_CHAT_METHOD: OPEN_CHAT_METHOD_PARAMS,
                "runtime.channel.message": CHANNEL_MESSAGE_METHOD_PARAMS,
                CREATE_CONVERSATION_METHOD: CREATE_CONVERSATION_METHOD_PARAMS,
                CONVERSATION_LIST_METHOD: CONVERSATION_LIST_METHOD_PARAMS,
                "runtime.mission.list": MISSION_PARAMS,
                "runtime.home.next_chat.ensure": HOME_ENSURE_PARAMS,
                "runtime.home.next_chat.get": HOME_GET_PARAMS,
                **TWIN_METHOD_PARAMS,
                "runtime.realm.revoked": REALM_PARAMS["runtime.realm.revoked"],
                "runtime.realm.skills.list": ("client_scope", "expected_binding", "install_id", "realm_id", "workspace_id"),
                "runtime.realm.skills.share": ("credential", "dry_run", "expected_binding", "expected_share_revision", "install_id", "pointer", "realm_id", "workspace_id"),
                **COURSE_METHOD_PARAMS,
                **PERSONA_TOOLSET_METHOD_PARAMS,
                **SKILL_CHANGES_METHOD_PARAMS,
                **BOARD_METHOD_PARAMS,
                **READ_METHOD_PARAMS,
                **SUBAGENT_METHOD_PARAMS,
                **WORK_READ_METHOD_PARAMS,
                **WORKSPACE_CONTENT_METHOD_PARAMS,
                **AGENT_FILES_METHOD_PARAMS,
                **MEDIA_METHOD_PARAMS,
                **EDIT_METHOD_PARAMS,
                **LOCAL_LLAMA_METHOD_PARAMS,
                # Listed with the workspace content contract the launcher mirrors.
                "runtime.persona.instance.recall.set": ("persona_instance_id", "enabled", "issued_at"),
            }.items())
        },
        "limits": {"operator_text": operator_text_admission(), "files": files_limits(), "images": images_limits()},
        "permission_modes": list(PERMISSION_MODES),
    }
