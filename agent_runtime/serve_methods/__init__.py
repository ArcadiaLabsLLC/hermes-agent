"""The method lane: decides which named call runs, and for whom (fork feature ``serve-methods``).

The door of the feature: upstream code and every other fork feature import only the names in ``__all__``; the
modules here import one another, never this door. Its part folders:

- ``serve_rpc/``: the METHOD lane, named JSON-RPC 2.0 methods on the serve transports: the protocol, the registry the
  ``rpc-methods`` feature's verb families register with at start-up, the dispatcher and the manifest.
- ``authorization/``: who may call what: ``authorize`` (the decision, and on an allow the one mint of the
  ``AuthorizedCaller`` guarded features require) and ``remote_connection`` (is a live connection one of your devices).
- ``gateway/``: ``gateway_extensions``, the wiring on upstream's ``tui_gateway`` server, and ``rendered_contracts``,
  the contracts the TypeScript generator reads.
- ``contracts/``: which gateway contract registry this process validates its wire against, and the generated catalog.

The surface is served lazily (PEP 562, ``lazy_door``): the modules import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from __future__ import annotations

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "authorize": "agent_runtime.serve_methods.authorization.authority",
    "caller_for_connection": "agent_runtime.serve_methods.authorization.callers",
    "is_machine_owner": "agent_runtime.serve_methods.authorization.callers",
    "is_signed_in_user": "agent_runtime.serve_methods.authorization.callers",
    "remote_connection": "agent_runtime.serve_methods.authorization.connections",
    "authorize_call": "agent_runtime.serve_methods.authorization.decision",
    "paired_device_answers": "agent_runtime.serve_methods.authorization.decision",
    "ACCESS_OFF_ANSWERS": "agent_runtime.serve_methods.authorization.method_tables",
    "CHANNEL_METHOD_ALLOWLIST": "agent_runtime.serve_methods.authorization.method_tables",
    "LOCAL_CONSOLE_METHODS": "agent_runtime.serve_methods.authorization.method_tables",
    "PEER_METHOD_ALLOWLIST": "agent_runtime.serve_methods.authorization.method_tables",
    "TurnRequesters": "agent_runtime.serve_methods.authorization.turn_tokens",
    "bound_cli_requester": "agent_runtime.serve_methods.authorization.turn_tokens",
    "cli_requester_scope": "agent_runtime.serve_methods.authorization.turn_tokens",
    "contract_catalog": "agent_runtime.serve_methods.contracts.contract_catalog",
    "contract_catalog_data": "agent_runtime.serve_methods.contracts.contract_catalog_data",
    "catalog_forced_in_this_process": "agent_runtime.serve_methods.contracts.contract_seam",
    "contract_registry": "agent_runtime.serve_methods.contracts.contract_seam",
    "contract_seam": "agent_runtime.serve_methods.contracts.contract_seam",
    "gateway_contracts": "agent_runtime.serve_methods.contracts.contract_seam",
    "models_wait_in_this_process": "agent_runtime.serve_methods.contracts.contract_seam",
    "publish_catalog_without_pydantic": "agent_runtime.serve_methods.contracts.contract_seam",
    "pydantic_contracts_enabled": "agent_runtime.serve_methods.contracts.contract_seam",
    "use_catalog_in_this_process": "agent_runtime.serve_methods.contracts.contract_seam",
    "wait_with_the_models": "agent_runtime.serve_methods.contracts.contract_seam",
    "gateway_extensions": "agent_runtime.serve_methods.gateway.gateway_extensions",
    "CANONICAL_METHODS": "agent_runtime.serve_methods.gateway.rendered_contracts",
    "EVENTS": "agent_runtime.serve_methods.gateway.rendered_contracts",
    "METHODS": "agent_runtime.serve_methods.gateway.rendered_contracts",
    "SERVER_REQUESTS": "agent_runtime.serve_methods.gateway.rendered_contracts",
    "rendered_contracts": "agent_runtime.serve_methods.gateway.rendered_contracts",
    "serve_rpc": "agent_runtime.serve_methods.serve_rpc",
    "caller_client_scope": "agent_runtime.serve_methods.serve_rpc.caller_scope",
    "caller_scope": "agent_runtime.serve_methods.serve_rpc.caller_scope",
    "handle_request": "agent_runtime.serve_methods.serve_rpc.dispatch",
    "is_rpc_frame": "agent_runtime.serve_methods.serve_rpc.dispatch",
    "manifest": "agent_runtime.serve_methods.serve_rpc.method_manifest",
    "read_flag": "agent_runtime.serve_methods.serve_rpc.param_readers",
    "read_strings": "agent_runtime.serve_methods.serve_rpc.param_readers",
    "read_text": "agent_runtime.serve_methods.serve_rpc.param_readers",
    "CORRELATION_ID_INVALID_REASON": "agent_runtime.serve_methods.serve_rpc.params",
    "ParamRefused": "agent_runtime.serve_methods.serve_rpc.params",
    "_correlation_id_param": "agent_runtime.serve_methods.serve_rpc.params",
    "_level_expect_param": "agent_runtime.serve_methods.serve_rpc.params",
    "_level_workspace_id_or_error": "agent_runtime.serve_methods.serve_rpc.params",
    "_map_expect_param": "agent_runtime.serve_methods.serve_rpc.params",
    "_map_id_or_error": "agent_runtime.serve_methods.serve_rpc.params",
    "_text_param": "agent_runtime.serve_methods.serve_rpc.params",
    "_workspace_id_param": "agent_runtime.serve_methods.serve_rpc.params",
    "expect_revision_invalid": "agent_runtime.serve_methods.serve_rpc.params",
    "unknown_workspace": "agent_runtime.serve_methods.serve_rpc.params",
    "updated_by_invalid": "agent_runtime.serve_methods.serve_rpc.params",
    "workspace_id_required": "agent_runtime.serve_methods.serve_rpc.params",
    "DEFERRED": "agent_runtime.serve_methods.serve_rpc.protocol",
    "ERR_CONFLICT": "agent_runtime.serve_methods.serve_rpc.protocol",
    "ERR_HANDLER_FAILED": "agent_runtime.serve_methods.serve_rpc.protocol",
    "ERR_INVALID_PARAMS": "agent_runtime.serve_methods.serve_rpc.protocol",
    "ERR_INVALID_REQUEST": "agent_runtime.serve_methods.serve_rpc.protocol",
    "ERR_NOT_FOUND": "agent_runtime.serve_methods.serve_rpc.protocol",
    "ANSWER_LANE": "agent_runtime.serve_methods.serve_rpc.protocol",
    "READ_LANE": "agent_runtime.serve_methods.serve_rpc.protocol",
    "RPC_CONTRACT_VERSION": "agent_runtime.serve_methods.serve_rpc.protocol",
    "RpcContext": "agent_runtime.serve_methods.serve_rpc.protocol",
    "defer_answer": "agent_runtime.serve_methods.serve_rpc.protocol",
    "defer_or_inline": "agent_runtime.serve_methods.serve_rpc.protocol",
    "defer_or_refuse": "agent_runtime.serve_methods.serve_rpc.protocol",
    "defer_read": "agent_runtime.serve_methods.serve_rpc.protocol",
    "deferred_reply": "agent_runtime.serve_methods.serve_rpc.protocol",
    "err": "agent_runtime.serve_methods.serve_rpc.protocol",
    "failed_frame": "agent_runtime.serve_methods.serve_rpc.protocol",
    "is_deferred": "agent_runtime.serve_methods.serve_rpc.protocol",
    "logger": "agent_runtime.serve_methods.serve_rpc.protocol",
    "ok": "agent_runtime.serve_methods.serve_rpc.protocol",
    "reason_code": "agent_runtime.serve_methods.serve_rpc.protocol",
    "refused_frame": "agent_runtime.serve_methods.serve_rpc.protocol",
    "RpcRefusal": "agent_runtime.serve_methods.serve_rpc.reasons",
    "_METHODS": "agent_runtime.serve_methods.serve_rpc.registry",
    "_METHOD_TIERS": "agent_runtime.serve_methods.serve_rpc.registry",
    "caller_may_send_pictures": "agent_runtime.serve_methods.serve_rpc.registry",
    "ensure_lazy_families": "agent_runtime.serve_methods.serve_rpc.registry",
    "is_registered": "agent_runtime.serve_methods.serve_rpc.registry",
    "lazy_family": "agent_runtime.serve_methods.serve_rpc.registry",
    "method": "agent_runtime.serve_methods.serve_rpc.registry",
    "method_tier": "agent_runtime.serve_methods.serve_rpc.registry",
    "publish_params": "agent_runtime.serve_methods.serve_rpc.registry",
    "NO_ORIGIN": "agent_runtime.serve_methods.serve_rpc.request_origin",
    "PART_LIMIT": "agent_runtime.serve_methods.serve_rpc.request_origin",
    "current_origin": "agent_runtime.serve_methods.serve_rpc.request_origin",
    "origin_scope": "agent_runtime.serve_methods.serve_rpc.request_origin",
    "origin_token": "agent_runtime.serve_methods.serve_rpc.request_origin",
    "CHAT_VERB_METHOD_PARAMS": "agent_runtime.serve_methods.serve_rpc.twin_params",
    "HEALTH_METHOD_PARAMS": "agent_runtime.serve_methods.serve_rpc.twin_params",
    "REALM_METHOD_PARAMS": "agent_runtime.serve_methods.serve_rpc.twin_params",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
