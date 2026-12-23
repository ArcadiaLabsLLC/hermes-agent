"""``runtime.admission.status``: the one local-model memory budget, read by Eternia's speech settings.

Contract: ``docs/agent-runtime-harness/runtime-speech-methods.md``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ

from agent_runtime.serve_methods import RpcContext, ok
from agent_runtime.serve_methods import method

__layer__ = "lanes"

__all__ = [
    "ADMISSION_CONTRACT",
    "_runtime_admission_status",
]

ADMISSION_CONTRACT = 1


@method("runtime.admission.status", tier=TIER_READ)
def _runtime_admission_status(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Pools, capacities and every reservation. Params: none."""
    from agent_runtime.local_llm import admission

    return ok(rid, {"contract": ADMISSION_CONTRACT, **admission().status()})
