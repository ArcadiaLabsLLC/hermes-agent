"""Agent-chat dispatch payload fields: the target label, the order and its scrubbing.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import (
    OPERATOR_DISPATCH_ORDER_MAX,
    OPERATOR_DISPATCH_TARGET_MAX,
    has_secret_value,
    operator_block_head,
    scrub_secret_values,
)

__layer__ = "stores"

__all__ = [
    "_agent_chat_dispatch_fields",
    "_agent_chat_target_label",
    "_scrub_dispatch_order",
]


def _agent_chat_target_label(tool_name: str | None, invocation: Any) -> str | None:
    """Operator label for an agent-to-agent relay: who was messaged plus a
    bounded excerpt of the briefing. Secret VALUES are scrubbed in place and a
    persona id carrying one is refused — the relay stays legible, never leaky."""

    if tool_name != "agent_chat_send" or not isinstance(invocation, dict):
        return None
    persona = str(invocation.get("target") or "").strip()
    if not persona or has_secret_value(persona):
        return None
    excerpt = scrub_secret_values(" ".join(str(invocation.get("message") or "").split()))
    if len(excerpt) > 90:
        excerpt = excerpt[:89] + "…"
    return f"→ {persona}: {excerpt}" if excerpt else f"→ {persona}"


def _scrub_dispatch_order(message: Any) -> str | None:
    """The FULL relay order for the operator console's dispatch tile: the one
    operator-view rule (``vocabulary.operator_block_head``), newlines PRESERVED
    (never whitespace-collapsed like ``target_label``), head-bounded at
    ``OPERATOR_DISPATCH_ORDER_MAX`` with its cut marker.
    """

    return operator_block_head(message, limit=OPERATOR_DISPATCH_ORDER_MAX)


def _agent_chat_dispatch_fields(tool_name: str | None, invocation: Any) -> dict[str, str]:
    """Structured dispatch fields for an ``agent_chat_send`` relay so the
    operator console renders a first-class ``→ target`` chip and the FULL order
    without re-parsing the prose ``target_label`` (which excerpts to 90 chars).
    ``target_label``/``summary`` prose stay byte-identical — these are additive
    keys alongside them. Consistent with :func:`_agent_chat_target_label`: when
    the persona carries a secret value, both the label and these fields drop it."""

    if tool_name != "agent_chat_send" or not isinstance(invocation, dict):
        return {}
    fields: dict[str, str] = {}
    persona = str(invocation.get("target") or "").strip()
    if persona and not has_secret_value(persona):
        fields["dispatch_target"] = persona[:OPERATOR_DISPATCH_TARGET_MAX]
    order = _scrub_dispatch_order(invocation.get("message"))
    if order:
        fields["dispatch_order"] = order
    return fields
