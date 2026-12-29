"""The runtime-wide default chat permission mode: the one reader of the ``tool_permissions.default_mode`` root-config
knob, and the typed faults behind it. The chat tool permissions, the tool visibility preview and every other consumer
read the default here."""

from __future__ import annotations

import logging
from typing import Any

from agent_runtime.vocabulary import (
    PERMISSION_MODE_READ_ONLY,
    PERMISSION_MODE_UNBOUNDED,
    FALLBACK_DEFAULT_PERMISSION_MODE,
    SUPPORTED_PERMISSION_MODES,
    effective_permission_mode,
    normalize_permission_mode,
)

__layer__ = "stores"
__all__ = ["PERMISSION_SOURCE_LENS", "cost_cut_applies", "default_permission_mode"]

#: ``permission_source`` of the chat Lens holds for one of its unattended turns.
PERMISSION_SOURCE_LENS = "lens"

logger = logging.getLogger(__name__)


def default_permission_mode(cfg: Any | None = None) -> str:
    """The runtime-wide default chat permission mode. THE single config reader.

    Harness-wide operator policy, so it loads through
    ``config.load_root_runtime_config`` for the same reason the terminal-envelope
    grants and MCP admission do: a sticky-active profile's own ``config.yaml``
    must not be able to widen (or narrow) the posture of the whole runtime.

    Never raises. A config that will not load is a FAULT, and a fault resolves to
    the bounded tier — the same asymmetry the parser applies to an unknown value
    (``config._tool_permission_config``): the shipped default is the wide mode,
    but nothing the runtime failed to read may hand out more capability than the
    operator wrote.
    """

    try:
        resolved = cfg
        if resolved is None:
            from agent_runtime.runtime_config import load_root_runtime_config

            resolved = load_root_runtime_config()
        block = getattr(resolved, "tool_permissions", None)
        mode = normalize_permission_mode(getattr(block, "default_mode", "") if block else "")
    except Exception:  # pragma: no cover - defensive; a config fault must narrow
        logger.debug("tool-permission default config load failed; using bounded", exc_info=True)
        return FALLBACK_DEFAULT_PERMISSION_MODE
    if mode not in SUPPORTED_PERMISSION_MODES:
        # The parser already clamps; this is the belt for a hand-built config
        # object (tests, callers passing ``cfg=``) that never went through it.
        return FALLBACK_DEFAULT_PERMISSION_MODE
    return effective_permission_mode(mode)


def cost_cut_applies(mode: str | None, *, source: str = "") -> bool:
    """Whether a chat on ``mode`` goes without the heavy tools of the bounded tier. Read only takes away what may change
    something and nothing else, so it is cut only where this install's chats are. ``source``: who set the mode; the chat
    of an unattended Lens turn, which reads text from outside, is always cut."""

    if source == PERMISSION_SOURCE_LENS:
        return True
    effective = effective_permission_mode(mode)
    if effective == PERMISSION_MODE_READ_ONLY:
        effective = default_permission_mode()
    return effective not in (PERMISSION_MODE_UNBOUNDED, PERMISSION_MODE_READ_ONLY)
