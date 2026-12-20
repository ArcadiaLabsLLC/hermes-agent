"""The ``@method`` registry — the program's reference implementation of rule 12.

``_METHODS`` (name → handler) and ``_METHOD_TIERS`` (name → tier) are written
ONLY by :func:`method`; the manifest (``method_manifest``) and the dispatcher read them. Every verb
family module registers itself on import, and ``serve_rpc/__init__`` imports
the families in their original registration order so ``method_names()`` and
``method_manifest.manifest()`` are unchanged by the package split.
"""

from __future__ import annotations

from typing import Any, Callable

from agent_runtime.vocabulary import TIER_CONSOLE, TIERS

from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext, err, ok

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
