"""Whether this Hermes could run a local model, answered before anything is downloaded.

One answer shape for every kind of model (``runtime.local_models.readiness``); the feature that runs a kind hands
in its own facts. Nothing here reads a model folder, loads, reserves, downloads or probes the hardware: the memory
check uses the budget only when this process already built it. What was not checked is named in ``not_checked``,
and an answer Hermes does not have is ``unknown``, never a refusal.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable

from agent_runtime.local_llm.model_admission import known_admission
from agent_runtime.vocabulary import Refusal

__layer__ = "stores"

__all__ = ["READINESS_CONTRACT", "ReadinessRefused", "answer_readiness", "unknown_readiness"]

READINESS_CONTRACT = 1


class ReadinessRefused(Refusal):
    """A malformed ask. ``reason`` names the parameter."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason, self.code, self.data = reason, "invalid_params", {}


def _answer(kind: Any, model: Any, state: str, not_checked: Iterable[str], **facts: Any) -> dict:
    return {"contract": READINESS_CONTRACT, "kind": kind, "model": model, "state": state,
            "not_checked": list(not_checked), **facts}


def unknown_readiness(kind: Any, model: Any, reason: str, **facts: Any) -> dict:
    return _answer(kind, model, "unknown", ("model", "engine", "memory"), reason=reason, **facts)


def answer_readiness(params: dict, *, absent_modules: Callable[[], list[str]], estimate: Callable[[int], int],
                    models: Iterable[str] | None = None, load_error: str | None = None,
                    authority: Any = None) -> dict:
    """``supported``, ``model_unknown``, ``engine_missing``, ``too_large`` or ``unknown`` for ``params``' model.

    ``models``: the ids the engine reads, or None when a model is only recognised by its files.
    ``estimate``: resident bytes for a download of that many bytes. ``load_error``: the class of this
    process's last failed load of the model."""
    kind, model, size = params.get("kind"), params.get("model"), params.get("model_bytes")
    if not isinstance(model, str) or not model:
        raise ReadinessRefused("model_invalid", "model must be a non-empty string")
    if size is not None and (type(size) is not int or size <= 0):
        raise ReadinessRefused("model_bytes_invalid", "model_bytes must be a positive integer")
    if models is not None and model not in models:
        return _answer(kind, model, "model_unknown", ("engine", "memory"), models=sorted(models))
    unread = [] if models is not None else ["model"]
    try:
        absent = absent_modules()
    except (ImportError, ValueError) as exc:  # a half-installed package: find_spec cannot say
        return unknown_readiness(kind, model, "engine_unreadable", error_class=type(exc).__name__)
    if absent:
        return _answer(kind, model, "engine_missing", [*unread, "memory"], modules=absent)
    budget = authority or known_admission()
    if size is None or budget is None:
        unread.append("memory")
    elif (needed := estimate(size)) > (capacity := budget.capacity("ram")):
        return _answer(kind, model, "too_large", unread, required_bytes=needed, capacity_bytes=capacity)
    if load_error is not None:
        return _answer(kind, model, "unknown", unread, reason="load_failed", error_class=load_error)
    return _answer(kind, model, "supported", unread)
