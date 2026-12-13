"""``runtime.profile.identity.get`` — the serve profile beside the terminal's sticky profile.

Tier read, no params, answered on the read lane; read-only (no write, no
event). Result: ``{contract, ok, name, cli_active_profile,
cli_active_profile_differs}`` — the snapshot frame's ``parity.profile`` block,
key for key, from its one owner
:func:`agent_runtime.install_roots.profile_identity.runtime_profile_identity` (never imported
from ``snapshot``, W0-G6). ``name`` is the profile this serve runs;
``cli_active_profile`` the one a bare ``hermes model`` in a terminal edits.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext, defer_read, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"

__all__ = ["PROFILE_IDENTITY_CONTRACT", "_runtime_profile_identity_get"]

#: This read's own result-shape number (the ``DEFAULT_MODEL_CONTRACT`` precedent).
PROFILE_IDENTITY_CONTRACT = 1

METHOD_NAME = "runtime.profile.identity.get"


@method(METHOD_NAME, tier=TIER_READ)
def _runtime_profile_identity_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The serve profile, the CLI's sticky profile and whether they differ. No params."""

    def answer() -> dict:
        from agent_runtime.install_roots import runtime_profile_identity

        return ok(rid, {"contract": PROFILE_IDENTITY_CONTRACT, "ok": True, **runtime_profile_identity()})

    return defer_read(rid, METHOD_NAME, context, answer)
