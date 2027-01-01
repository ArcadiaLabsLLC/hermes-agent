"""The one reader of ``_METHODS``: frame detection, request normalisation and
:func:`handle_request`, which authorizes a caller against the method's tier and
runs the handler.
"""

from __future__ import annotations

import functools
from functools import partial
from dataclasses import replace
from collections.abc import Callable
from typing import Any

from agent_runtime.messaging import channel_target_refusal
from agent_runtime.build_identity import execution_identity
from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE, CALLER_PEER

from agent_runtime.serve_methods.authorization.authority import authorize
from agent_runtime.serve_methods.authorization.callers import CONSOLE_KINDS
from agent_runtime.serve_methods.serve_rpc.protocol import (
    ERR_HANDLER_FAILED,
    ERR_INVALID_PARAMS,
    ERR_INVALID_REQUEST,
    ERR_METHOD_NOT_FOUND,
    JSONRPC_VERSION,
    RpcContext,
    err,
    handler_failed,
    shown_to,
)
from agent_runtime.serve_methods.serve_rpc.request_origin import origin_scope, origin_token
from agent_runtime.serve_methods.serve_rpc.registry import (
    _METHODS,
    ensure_lazy_families,
    method_names,
    method_takes_client_scope,
    method_tier,
)

__layer__ = "lanes"

__all__ = [
    "_normalize_request",
    "handle_request",
    "is_rpc_frame",
]


def is_rpc_frame(message: Any) -> bool:
    """Does this frame belong to the METHOD lane rather than the argv lane?

    Deliberately generous on the way IN and strict once inside: a frame naming
    ``jsonrpc`` or ``method`` is claimed here even when malformed, so the
    caller gets a typed JSON-RPC error instead of the argv lane's
    ``invalid_request`` complaining about a missing ``argv``. The argv lane has
    never sent either key, so nothing is taken from it.
    """

    return isinstance(message, dict) and ("jsonrpc" in message or "method" in message)


def _normalize_request(req: Any) -> tuple[Any, str, dict] | dict:
    """Validate a JSON-RPC request enough for safe local dispatch.

    Copied from ``tui_gateway/server.py:1672`` with one addition: the
    ``jsonrpc`` member is CHECKED. Upstream can skip it because its transport
    carries nothing else; here the same line could have been an argv request,
    so the version member is what makes the routing decision auditable rather
    than assumed.
    """

    if not isinstance(req, dict):
        return err(None, ERR_INVALID_REQUEST, "invalid request: expected an object")

    rid = req.get("id")
    version = req.get("jsonrpc")
    if version != JSONRPC_VERSION:
        return err(
            rid,
            ERR_INVALID_REQUEST,
            f'invalid request: jsonrpc must be "{JSONRPC_VERSION}"',
            {"reason": "bad_jsonrpc_version", "jsonrpc": version},
        )

    name = req.get("method")
    if not isinstance(name, str) or not name:
        return err(
            rid,
            ERR_INVALID_REQUEST,
            "invalid request: method must be a non-empty string",
            {"reason": "bad_method"},
        )

    params = req.get("params", {})
    if params is None:
        params = {}
    elif not isinstance(params, dict):
        return err(
            rid,
            ERR_INVALID_PARAMS,
            "invalid params: expected an object",
            {"reason": "params_not_an_object"},
        )

    return rid, name, params


def handle_request(req: Any, context: RpcContext | None = None) -> dict:
    """Answer one JSON-RPC request. Always returns a frame — never raises.

    A handler that raises becomes ``-32000`` rather than escaping into the
    serve reader loop: this lane shares a thread with the transport dispatcher,
    and a read method is not permitted to take a durable service down.

    ``context`` is optional and defaults to an EMPTY one rather than to
    ``None``, so a handler can always ask ``context.emit is None`` instead of
    guarding the argument itself. A caller that omits it (every test, and the
    argv lane's own probes) gets a caller with no push channel, which is the
    truth about it.

    **The authorization gate is here, and it is here rather than in
    :func:`method`'s wrapper on purpose** (Stage A3). This is the single point
    every frame on both transports passes through, so a method cannot be
    registered around it: the tier declaration rides the decorator, the decision
    runs here, and there is no per-method opt-out to forget. It also leaves the
    handlers callable directly — which every unit test in this repo does — so
    landing the gate did not rewrite the suites that exercise the functions
    below.

    Ordering matters and is deliberate: an UNKNOWN method is answered
    ``-32601`` before the gate runs. A refusal that told a caller which names
    exist would be leaking the surface to someone who may not use it; a
    ``method_not_found`` tells them nothing they could not learn from a manifest
    they were already sent. And a caller refused for scope must not be able to
    probe the registry by watching which name changes the error code — which it
    cannot, because the gate's refusal names only the tier it wanted.
    """

    context = context or RpcContext()
    normalized = _normalize_request(req)
    if isinstance(normalized, dict):
        return normalized

    ensure_lazy_families()
    rid, name, params = normalized
    fn = _METHODS.get(name)
    if fn is None:
        return err(
            rid,
            ERR_METHOD_NOT_FOUND,
            f"unknown method: {name}",
            {"reason": "unknown_method", "methods": method_names()},
        )
    # The NAME travels beside the tier because gateway Stage 6's caller kind is
    # answered by an allowlist rather than by a tier word (``PEER_METHOD_ALLOWLIST``).
    # Passed unconditionally rather than only for peers: a gate that received
    # the method sometimes would be a gate whose answer depended on which arm
    # the caller happened to reach, which is the shape this module exists to
    # retire.
    decision = authorize(method_tier(name), context.caller, method=name)
    if decision.ok:
        # A channel credential's instance binding and the external-access switch
        # (RT-EXTERNAL-GATEWAY-CHANNEL-CREDENTIAL / -SWITCH-GATE): the only rule that
        # reads which instance the request AIMS at; authority stays the caller's.
        decision = channel_target_refusal(context.caller, name, params) or decision
    if not decision.ok:
        # ``detail`` when the policy supplied one, the tier sentence otherwise.
        # The dispatcher still does not KNOW any policy — it renders whichever
        # sentence the decision carried — and the fallback is unchanged, so no
        # existing refusal's wording moves. WS4 is the one arm that sets it,
        # because "requires the console tier" is false for a caller that holds
        # console and is refused on its KIND.
        return err(
            rid,
            ERR_HANDLER_FAILED,
            decision.detail or f"{name} requires the {decision.tier} tier",
            decision.refusal_data(),
        )
    # The policy's allow minted the authority a guarded feature requires (option A, ``serve_methods.authorization``).
    # MUTATION: leave it unset and test_a_dispatched_call_hands_its_feature_the_serves_authority reddens.
    context = replace(context, authority=decision.authority)
    from agent_runtime.chats import chat_principal_scope

    try:
        context, params = _authenticated_request(context, name, params)
        if "execution_id" in req and req["execution_id"] != execution_identity()["execution_id"]:
            return err(rid, 4090, "The connected service belongs to another Hermes installation.",
                       {"reason": "execution_identity_mismatch"})
        # The request's ``origin`` (ids only, on the envelope) for this handler and any reply it defers.
        with origin_scope(origin_token(req)), chat_principal_scope(context.principal):
            answer = fn(rid, params, context)
            if context.principal is not None:
                context.principal.require_live()
            return shown_to(context.principal, answer)
    except Exception as exc:  # the boundary is the point
        return handler_failed(rid, name, exc)


def _authenticated_request(context: RpcContext, name: str, params: dict) -> tuple[RpcContext, dict]:
    """Resolve authority once, including for strict verbs. Wire scopes can only narrow a request."""
    from agent_runtime.chats import ChatPrincipal, ConversationOwnerError, checked_client_scope
    from agent_runtime.chat_history import AgentReach
    from agent_runtime.devices import on_own_account
    from agent_runtime.serve_methods.serve_rpc import caller_scope
    from agent_runtime.serve_methods.serve_rpc.caller_scope import caller_client_scope
    from agent_runtime.workspace_access import AccessReader

    caller = context.caller
    kind = getattr(caller, "kind", None)
    if kind not in CONSOLE_KINDS:
        # Only this computer's own console reads every account's chats; anyone else is answered as if they never asked.
        # MUTATION: list the kinds that may not and test_only_the_console_lists_every_accounts_chats reddens.
        params = {key: value for key, value in params.items() if key != "all_accounts"}
    elif name.startswith("runtime.discussion."):
        scope = caller_client_scope(params, caller)
        return replace(context, principal=ChatPrincipal(
            client_scope=scope, operator=True, proves_own=partial(on_own_account, caller, scope))), params
    if kind not in (CALLER_PEER, CALLER_COMPUTER, CALLER_DEVICE):
        return context, params
    signed_in = partial(_account_is_here, context.disconnect)
    if not signed_in():
        raise ConversationOwnerError("account_signed_out")
    if kind == CALLER_PEER:
        paired = partial(caller_scope.peer_is_paired, caller.peer_install_id)
        if not caller.peer_install_id or not paired():
            raise ConversationOwnerError("peer_install_unknown")
        principal = ChatPrincipal(peer_install_id=caller.peer_install_id, row_current=paired, account_current=signed_in)
        return _delivered_while(replace(context, principal=principal), paired), params
    if kind == CALLER_COMPUTER:
        binding = context.computer_binding
        if binding is None:
            raise ConversationOwnerError("device_account_unbound")
        bound = binding.scope_for(caller.computer_id, caller.computer_grant)
        scope = checked_client_scope(params, bound, device=True)
        context = _delivered_while(context, binding.current)
        principal = ChatPrincipal(client_scope=scope, computer_grant_current=binding.current, account_current=signed_in,
                                  proves_own=partial(on_own_account, caller, scope, grant_current=binding.current))
    else:
        scope = caller_client_scope(params, caller)

        def paired() -> bool:
            return caller_scope.device_identity(caller.device_id)[1] is not None

        # MUTATION: leave the emit as it was and test_a_notice_waits_for_nobody_unpaired hears the list change.
        context = _delivered_while(context, paired)
        principal = ChatPrincipal(client_scope=scope, row_current=paired, account_current=signed_in,
                                  proves_own=partial(on_own_account, caller, scope))
    # MUTATION: leave it out and test_chat_calls_follow_the_agents_workspace's calls are let in for everybody.
    principal = replace(principal, agent_refusal=AgentReach(
        lambda: AccessReader(scope, False, principal.own)).refuses)
    # Existing verbs which declare client_scope receive the checked projection too.
    if scope is not None and _hears_client_scope(name):
        params = {**params, "client_scope": scope}
    return replace(context, principal=principal), params


def _account_is_here(disconnect: Callable[[str], None] | None) -> bool:
    """Whether a paired caller is served now: while its account is signed in to Eternia on this computer. Its line closes
    when not, and it comes in again by itself, still paired, once the account is back. This computer's own window is
    never asked."""

    from agent_runtime.agents import account_said_to_be_out

    # MUTATION: answer True and test_a_paired_line_hears_a_notice_while_the_account_is_signed_in's device hears it.
    if not account_said_to_be_out():
        return True
    if disconnect is not None:
        disconnect("account_signed_out")
    return False


def _delivered_while(context: RpcContext, current: Callable[[], bool]) -> RpcContext:
    """*context* whose frames, replies and later notices alike, go out only while the caller's account is signed in here
    and its credential stands, a person's words in them as another device reads them."""

    from agent_runtime.chat_media import outward_answer

    emit = context.emit
    if emit is None:
        return context

    def deliver(frame: dict) -> None:
        if _account_is_here(context.disconnect) and current():
            emit(outward_answer(frame))

    return replace(context, emit=deliver)


def _hears_client_scope(name: str) -> bool:
    """Whether method ``name`` may read ``client_scope``: its published ``params`` list it, or it
    publishes none and was not registered ``takes_client_scope=False`` (``registry.method``). A method
    publishing a list without it never reads one, and a strict one refuses a key it does not take."""

    keys = _published_params().get(name)
    # MUTATION: drop the registration check and test_device_hello_account's remote scoped running-work
    # read is refused -32602 invalid_parameters field client_scope.
    return "client_scope" in keys if keys is not None else method_takes_client_scope(name)


@functools.cache
def _published_params() -> dict[str, tuple[str, ...]]:
    from agent_runtime.serve_methods.serve_rpc.method_manifest import manifest

    return {name: tuple(keys) for name, keys in manifest()["params"].items()}
