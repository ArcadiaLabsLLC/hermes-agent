"""``runtime.embed.texts`` — a small local ONNX model on the speech pack.

Translation shims over :mod:`agent_runtime.providers.local_inference.service`; the contract a client
integrates from is ``docs/agent-runtime-harness/runtime-local-inference-methods.md``. It loads a
model and spends CPU inference, so it is ``console`` tier and answers on the transport's worker
lane when it has one.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE

from agent_runtime.serve import (
    RpcContext,
    defer_or_inline,
    ok,
)
from agent_runtime.serve import method

__layer__ = "lanes"

__all__ = ["_runtime_embed_texts"]

def _service():
    from agent_runtime.providers import local_inference_service as service

    return service()


@method("runtime.embed.texts", tier=TIER_CONSOLE)
def _runtime_embed_texts(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Embed up to 64 texts. Params: ``model`` (``bge-small-en-v1.5``), ``models_dir``, ``texts``.
    Result: ``{contract, model, dim, encoding, vectors}`` (base64 little-endian float32, unit length)."""
    name = "runtime.embed.texts"
    return defer_or_inline(rid, name, context, lambda: ok(rid, _service().embed_texts(params)))
