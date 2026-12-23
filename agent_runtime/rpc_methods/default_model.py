"""``runtime.default_model.set`` / ``.get`` — the serve profile's runtime default pair.

A translation shim over :func:`agent_runtime.providers.default_model.set_runtime_default_model`,
which owns the validation (upstream ``switch_model``), the write (upstream
``save_config``), the closed refusal set and the event. Validation can fetch a
provider catalog, so the call goes to the worker lane when the transport has one.

Params: ``provider`` and ``model`` (required), ``requested_by`` (optional, a
label carried on the event). Result: ``{contract, ok, changed, profile, provider,
model, api_mode, previous: {provider, model}, warning}``. A refusal is an error
frame whose ``data.reason`` is one of
``provider_required``, ``model_required``, ``config_managed``, ``config_unreadable``,
``shadowed_by_runtime_override``, ``model_rejected``, ``config_write_failed``
(:class:`~agent_runtime.providers.default_model.DefaultModelRefused`).

``runtime.default_model.get`` (tier read, no params) answers
:func:`~agent_runtime.providers.default_model.read_runtime_default_model` on the
read lane: ``{contract, ok, profile, model, provider, api_mode, model_source,
provider_source}`` — the resolved default
(:func:`~agent_runtime.providers.default_model.runtime_default_summary`) plus the
``contract`` / ``ok`` / ``profile`` stamps ``set`` answers with.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE, TIER_READ
from agent_runtime.serve import _text_param
from agent_runtime.serve import (
    ERR_INVALID_PARAMS,
    RpcContext,
    defer_or_inline,
    defer_read,
    err,
    ok,
)
from agent_runtime.serve import method

__layer__ = "lanes"

__all__ = [
    "DEFAULT_MODEL_CONTRACT",
    "_runtime_default_model_get",
    "_runtime_default_model_set",
]

#: This family's own result-shape number (the ``PROVIDER_CONTRACT`` precedent).
DEFAULT_MODEL_CONTRACT = 1

METHOD_NAME = "runtime.default_model.set"
READ_METHOD_NAME = "runtime.default_model.get"

def _default_model_answer(rid: Any, provider: str | None, model: str | None, requested_by: str | None) -> dict:
    from agent_runtime.providers import set_runtime_default_model

    result = set_runtime_default_model(provider=provider, model=model, requested_by=requested_by)
    return ok(rid, {"contract": DEFAULT_MODEL_CONTRACT, **result})


@method(METHOD_NAME, tier=TIER_CONSOLE)
def _runtime_default_model_set(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Set the serve profile's ``model.default`` / ``model.provider``. Params: ``provider``, ``model``; ``requested_by`` optional."""
    provider = _text_param(params, "provider")
    model = _text_param(params, "model")
    requested_by = _text_param(params, "requested_by")
    if provider is None:
        return err(rid, ERR_INVALID_PARAMS, f"{METHOD_NAME} refused: provider_required", {"reason": "provider_required"})
    if model is None:
        return err(rid, ERR_INVALID_PARAMS, f"{METHOD_NAME} refused: model_required", {"reason": "model_required"})
    return defer_or_inline(rid, METHOD_NAME, context, lambda: _default_model_answer(rid, provider, model, requested_by))


@method(READ_METHOD_NAME, tier=TIER_READ)
def _runtime_default_model_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The serve profile's resolved runtime default (``runtime_default_summary``). No params."""

    def answer() -> dict:
        from agent_runtime.providers import read_runtime_default_model

        return ok(rid, {"contract": DEFAULT_MODEL_CONTRACT, **read_runtime_default_model()})

    return defer_read(rid, READ_METHOD_NAME, context, answer)
