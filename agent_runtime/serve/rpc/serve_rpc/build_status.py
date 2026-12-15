"""``runtime.build.status`` — is this serve running the code that is installed?

Tier read, no params, answered on the read lane; read-only (no write, no event). Result:
``{contract, ok, state, stale, reason, compared_by, running, installed, commits_since, code_changes,
checked_at}`` from its one owner :func:`agent_runtime.install_roots.running_build_status` (the
``install-roots`` feature's build part), which reads the checkout fresh on every call. Its own method,
not a field on ``runtime.health``: that answer is the ``providers`` feature's interpreter and package
health, and the build facts belong to ``install-roots``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_INVALID_PARAMS, RpcContext, defer_read, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = ["BUILD_STATUS_CONTRACT", "BUILD_STATUS_UNEXPECTED_PARAMS_REASON", "_runtime_build_status"]

#: This read's own result-shape number (the ``PROFILE_IDENTITY_CONTRACT`` precedent).
BUILD_STATUS_CONTRACT = 1
#: ``data.reason`` for a call that sent parameters: the read takes none.
BUILD_STATUS_UNEXPECTED_PARAMS_REASON = "unexpected_params"

METHOD_NAME = "runtime.build.status"


@method(METHOD_NAME, tier=TIER_READ)
def _runtime_build_status(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The running build against the installed build, and whether a restart would load new code. No params."""
    if params:
        return err(rid, ERR_INVALID_PARAMS, f"{METHOD_NAME} takes no parameters.",
                   {"reason": BUILD_STATUS_UNEXPECTED_PARAMS_REASON})

    def answer() -> dict:
        from agent_runtime.install_roots import running_build_status

        return ok(rid, {"contract": BUILD_STATUS_CONTRACT, "ok": True, **running_build_status().payload()})

    return defer_read(rid, METHOD_NAME, context, answer)
