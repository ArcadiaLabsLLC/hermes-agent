"""The METHOD lane — named JSON-RPC 2.0 methods on the serve transports (the package map, rule 16).

Entry points (what calls in):

* ``dispatch.handle_request`` / ``dispatch.is_rpc_frame`` — the serve dispatcher
  (``serve_process.request_dispatch``) routes a ``jsonrpc``/``method`` frame here.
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

Lanes:

- ``caller_scope``: which account a caller may act as on a request; a paired device is held to the scope its
  pairing bound.
- ``method_manifest``: the manifest that rides ``ready``, ``hello_ok`` and the ``version`` reply: methods, tiers,
  params and limits.
- ``dispatch``: detects a JSON-RPC frame, normalises the request, checks the caller against the method's tier and
  runs its handler.

The verb families are the fork feature ``rpc-methods`` (``agent_runtime/rpc_methods/``): each registers its
handlers with ``registry`` when that feature loads, which the serve process does at start-up, so this lane
imports no family. Stores written: none. Never imported from here: ``hermes_cli.harness_parts.entry``.

"""

from __future__ import annotations

from agent_runtime.serve.authorization.decision import authorize_call
from agent_runtime.vocabulary import STDIO_OWNER
from agent_runtime.serve.rpc.serve_rpc import (
    protocol,
    registry,
    dispatch,
    params,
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

__layer__ = "lanes"

__all__ = [
    "CORRELATION_ID_INVALID_REASON",
    "DEFERRED",
    "ERR_CONFLICT",
    "ERR_HANDLER_FAILED",
    "ERR_INVALID_PARAMS",
    "ERR_METHOD_NOT_FOUND",
    "ERR_NOT_FOUND",
    "RPC_CONTRACT_VERSION",
    "RPC_REVISION",
    "STDIO_OWNER",
    "_METHODS",
    "_METHOD_TIERS",
    "RpcContext",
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
