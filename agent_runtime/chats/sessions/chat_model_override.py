"""Validate a chat model request and construct its session override."""

from __future__ import annotations

import re
from datetime import UTC, datetime

__layer__ = "policy"

_CHAT_PROVIDER_MODEL_RE = re.compile(r"^[A-Za-z0-9_.:/@+-]{1,200}$")


def safe_chat_model_override_value(value, *, field: str) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if not _CHAT_PROVIDER_MODEL_RE.fullmatch(text):
        raise ValueError(
            f"{field} contains unsupported characters; only letters, numbers, '.', '_', '-', '+', '/', ':', and '@' are allowed"
        )
    return text


def requested_chat_model_override(args) -> dict[str, object] | None:
    """The chat-model override a request asks for: a provider/model pick, a clear, or ``None``.

    ``args`` carries ``provider``, ``model`` and ``use_agent_default``. Picking
    a model and asking for the agent default at once is a ``ValueError``.
    """
    use_default = bool(getattr(args, "use_agent_default", False))
    provider = safe_chat_model_override_value(getattr(args, "provider", None), field="provider")
    model = safe_chat_model_override_value(getattr(args, "model", None), field="model")
    if use_default and (provider or model):
        raise ValueError("use_agent_default cannot be combined with provider or model")
    if use_default:
        return {
            "schema_version": 1,
            "clear": True,
            "source": "operator",
            "scope": "mission_control_chat_session",
            "updated_at": datetime.now(UTC).isoformat(),
        }
    if not provider and not model:
        return None
    return {
        "schema_version": 1,
        "provider": provider,
        "model": model,
        "source": "operator",
        "scope": "mission_control_chat_session",
        "updated_at": datetime.now(UTC).isoformat(),
    }
