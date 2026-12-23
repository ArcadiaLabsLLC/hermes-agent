"""``runtime.local_models.readiness``: whether this Hermes could run a local model, asked before its download.

Contract: ``docs/agent-runtime-harness/runtime-local-inference-methods.md``. Each kind is answered by the feature
that runs it. It loads, reserves and downloads nothing, so it is ``read`` tier.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ

from agent_runtime.serve_methods import RpcContext, ok
from agent_runtime.serve_methods import method

__layer__ = "lanes"

__all__ = ["_runtime_local_models_readiness"]


@method("runtime.local_models.readiness", tier=TIER_READ)
def _runtime_local_models_readiness(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Params: ``kind`` (``embed``, ``stt``, ``tts``), ``model``, optional ``model_bytes`` (the download's size).
    Result: ``{contract, kind, model, state, not_checked, …}``; a kind nobody answers is ``unknown``."""
    params = params if isinstance(params, dict) else {}
    kind = params.get("kind")
    if kind == "embed":
        from agent_runtime.local_inference import local_inference_service

        return ok(rid, local_inference_service().readiness(params))
    if kind in ("stt", "tts"):
        from agent_runtime.speech import speech_readiness

        return ok(rid, speech_readiness(params))
    from agent_runtime.local_llm import unknown_readiness

    return ok(rid, unknown_readiness(kind, params.get("model"), "kind_not_answered"))
