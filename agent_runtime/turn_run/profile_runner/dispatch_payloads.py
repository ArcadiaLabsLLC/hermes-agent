"""Who an agent-to-agent message goes to, as the operator reads it: the name alone, and the name with the message's start."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import (
    OPERATOR_DISPATCH_TARGET_MAX,
    has_secret_value,
    scrub_secret_values,
)

__layer__ = "stores"

__all__ = [
    "_agent_chat_target",
    "_agent_chat_target_label",
]


def _agent_chat_target(tool_name: str | None, invocation: Any) -> str | None:
    """The agent an ``agent_chat_send`` names, bounded; none for another tool or a name carrying a secret value."""

    if tool_name != "agent_chat_send" or not isinstance(invocation, dict):
        return None
    persona = str(invocation.get("target") or "").strip()
    return None if has_secret_value(persona) else persona[:OPERATOR_DISPATCH_TARGET_MAX] or None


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
