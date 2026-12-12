"""The model-input record: the redaction-safe account of what this turn actually sent the model.

Holds ``_attach_model_input_observability`` / ``_model_input_observability`` (the record itself), the wire user
message and its receipt (``_wire_user_message``, read off ``_current_turn_user_row``), the first-turn test, the
bounded redacted message preview and the agent-owned cache-routing facts. Its parts live beside it: the compaction
receipt (``chat_compaction_receipt``), the system-prompt sections (``system_prompt_sections``), the request's
measured parts (``prompt_surface_accounting``) and prompt redaction (``prompt_redaction``).
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

from agent_runtime.chat_turn.engine.profile_runner.models import AgentRunRequest
from agent_runtime.chat_turn.engine.profile_runner.chat_compaction_receipt import _chat_compaction_observability
from agent_runtime.chat_turn.engine.profile_runner.prompt_redaction import _redact_prompt_text
from agent_runtime.chat_turn.engine.profile_runner.prompt_surface_accounting import (
    _PROMPT_SURFACE_LOG_KEYS,
    _agent_tool_names,
    _agent_tools_json_bytes,
    _agent_wire_aliases,
    _agent_wire_tool_chars,
    _prompt_surface,
    _rendered_skills_prompt_chars,
    _surface_fields,
)
from agent_runtime.chat_turn.engine.profile_runner.system_prompt_sections import (
    _system_prompt_reuse,
    _system_prompt_section_receipts,
)

__layer__ = "stores"

logger = logging.getLogger(__name__)

__all__ = [
    "_agent_cache_routing_observability",
    "_attach_model_input_observability",
    "_current_turn_user_row",
    "_message_preview",
    "_model_input_observability",
    "_wire_user_message",
]


def _attach_model_input_observability(raw_result: Any, *, agent, request: AgentRunRequest) -> None:
    if not isinstance(raw_result, dict):
        return
    raw_result.setdefault("model_input_observability", _model_input_observability(agent=agent, request=request))


def _model_input_observability(*, agent, request: AgentRunRequest) -> dict[str, Any]:
    system_prompt = getattr(agent, "_cached_system_prompt", None)
    if not system_prompt and hasattr(agent, "_build_system_prompt"):
        try:
            system_prompt = agent._build_system_prompt(request.system_message)
        except Exception:
            system_prompt = request.system_message or ""
    messages: list[dict[str, Any]] = []
    system_prompt_sections: list[dict[str, Any]] = []
    if system_prompt:
        system_preview = _message_preview(
            "system", str(system_prompt), source="hermes_system_prompt"
        )
        messages.append(system_preview)
        system_prompt_sections = _system_prompt_section_receipts(
            agent=agent,
            system_message=request.system_message,
            system_prompt=str(system_prompt),
            captured_content=system_preview["content"],
        )
    # T4 (2026-08-09): record the WIRE, not the composition. ``request.user_message``
    # is what the turn COMPOSED; the persona-chat persistence boundary
    # (``persona_chat_continuity.safe_native_message``) may bound it in place on
    # the live actor BEFORE the first provider call, so the composed text is not
    # what the model received. Recording the composition is what let the 20k-char
    # amputation (F1) run live and invisibly for weeks — the record showed a
    # 56 KB user turn the provider metered at 4.2 k tokens.
    wire_user_message, wire_receipt = _wire_user_message(agent=agent, request=request)
    messages.append(
        _message_preview("user", wire_user_message, source="mission_chat_user_message")
    )
    cache_routing = _agent_cache_routing_observability(agent)
    per_tool_chars = _agent_wire_tool_chars(agent)
    surface = _prompt_surface(
        agent=agent,
        per_tool_chars=per_tool_chars,
        system_prompt=str(system_prompt or ""),
        user_message=wire_user_message,
    )
    if _is_first_turn(agent):
        logger.info(
            "prompt_surface tools=%d tool_chars=%d promoted_mcp_chars=%d listing_chars=%d "
            "system_chars=%d skills_entries=%d hud_chars=%d deferred=%d unavailable=%d",
            *(surface[key] for key in _PROMPT_SURFACE_LOG_KEYS),
        )
    return {
        # Typed provenance for the row above: which copy it is, how the composed
        # and wire sizes compare, and — when they differ — that the boundary
        # bounded this turn. Never a silent fallback: an unavailable wire row
        # says so instead of quietly recording the composition as if it were the
        # wire.
        "user_message_wire": wire_receipt,
        # T5 (2026-08-09): the threshold this root will actually compact at,
        # read off the live compressor. `prompt_observability._context_budget`
        # prefers it over the static `window x compaction_ratio` derivation,
        # which does not know the lane cap exists and reported 892,500 while the
        # compressor held 150,000.
        "context_compaction": _chat_compaction_observability(agent),
        "schema_version": 1,
        "kind": "redaction_safe_final_model_input",
        "platform": request.platform,
        "profile": request.profile,
        "session_id": request.session_id,
        "task_id": request.task_id,
        "enabled_toolsets": list(request.enabled_toolsets or []),
        "disabled_toolsets": list(request.disabled_toolsets or []),
        "tool_schema": {
            "schema_version": 1,
            "kind": "actual_model_tools",
            "final_model_tools": _agent_tool_names(agent),
            "tool_count": len(_agent_tool_names(agent)),
            # Wire size of the tool schemas, which ship in FULL on every API call
            # (agent/conversation_loop.py passes tools=agent.tools each time).
            # Names alone hid the largest fixed slice of the prompt from the
            # context inspector. Same measurement as `hermes prompt-size`.
            "json_bytes": _agent_tools_json_bytes(agent),
            # Per tool, the compact-JSON chars of its definition AS THE WIRE CARRIES IT
            # (the fork's wire briefs applied), largest first: what each tool costs a
            # turn, so a cut lands against a number (lane h-prompt-tools S0). Tokens
            # are chars/4 — upstream's rule — never a tokenizer the venv lacks.
            "per_tool_chars": per_tool_chars,
            # The transport's bridge alias, reversed by ``tool_surface.unaliased_wire_names``.
            **({"bridge_aliases": aliases} if (aliases := _agent_wire_aliases(agent)) else {}),
            # The cost layer's account of this form (toolvis slice 4): every name the persona
            # may call that is NOT above, and the one rule that moved it. Absent — never
            # fabricated — when the tool form's owner did not derive one for this actor.
            **_surface_fields(agent),
        },
        # The first-turn composition by part, in chars (names and counts only).
        "prompt_surface": surface,
        **({"cache_routing": cache_routing} if cache_routing is not None else {}),
        "skip_context_files": bool(request.skip_context_files),
        "skip_memory": bool(request.skip_memory),
        "system_message_supplied": request.system_message is not None,
        "message_count": len(messages),
        "messages": messages,
        **(
            {"system_prompt_sections": system_prompt_sections}
            if system_prompt_sections
            else {}
        ),
        # The turn sent the chat's STORED prompt (upstream reused it verbatim), not this turn's build:
        # the slot headings it actually carries let the record's workspace receipt claim only those.
        **_system_prompt_reuse(agent, str(system_prompt or "")),
        # T8 (2026-07-18): the rendered compact skills-index text's char count —
        # what ``.skills_prompt_snapshot.json`` ACTUALLY contributed to the
        # prompt this turn, distinct from the loaded-file byte estimate the
        # context-file row carries (the 41 KB snapshot renders to ~9 KB of index
        # text in the prompt). Measured against the AGENT's own resolved tool
        # set so the launcher attributes the real in-prompt cost, not the file
        # size. Omitted (never fabricated) when unmeasurable. See
        # ``_rendered_skills_prompt_chars``.
        **(
            {"skills_prompt_chars": _skills_chars}
            if (_skills_chars := _rendered_skills_prompt_chars(agent)) is not None
            else {}
        ),
    }


def _current_turn_user_row(agent: Any) -> tuple[dict[str, Any] | None, str | None]:
    """This turn's user row as the agent actually holds it, or a typed reason.

    ``_persist_user_message_idx`` is the agent's OWN pointer at the current
    turn's user message (``agent/turn_context.py``, re-anchored after preflight
    compression), so it names the exact dict every provider call for this turn
    reads — including after an in-place boundary rewrite. It is used rather than
    "the last user row" because a todo-snapshot or injected row appended after
    the turn's message would otherwise steal the capture.
    """

    messages = getattr(agent, "messages", None)
    if not isinstance(messages, list):
        return None, "no_message_list"
    index = getattr(agent, "_persist_user_message_idx", None)
    if not isinstance(index, int):
        return None, "no_turn_index"
    if index < 0 or index >= len(messages):
        return None, "index_out_of_range"
    row = messages[index]
    if not isinstance(row, dict) or str(row.get("role") or "").lower() != "user":
        return None, "row_not_a_user_row"
    return row, None


def _wire_user_message(*, agent: Any, request: AgentRunRequest) -> tuple[str, dict[str, Any]]:
    """The user text this turn actually SUBMITTED, plus a typed receipt.

    Returns ``(text, receipt)``. ``receipt["source"]`` is ``agent_wire`` when the
    text was read off the agent's own current-turn row and ``request_composed``
    when it could not be (with ``receipt["unavailable_reason"]`` naming which
    of the five typed reasons ``_current_turn_user_row`` returns applied —
    that function is the vocabulary's only producer, so it is also its only
    authority).

    ``bounded`` is the alarm this exists to raise: the composed and wire sizes
    differ, so something between composition and the wire rewrote the turn. On
    the persona-chat lane that is the per-envelope bound in
    ``persona_chat_continuity``; anywhere else it is a finding.
    """

    composed = request.user_message if isinstance(request.user_message, str) else str(
        request.user_message or ""
    )
    receipt: dict[str, Any] = {
        "schema_version": 1,
        "source": "request_composed",
        "composed_chars": len(composed),
        "wire_chars": len(composed),
        "bounded": False,
    }
    row, reason = _current_turn_user_row(agent)
    if row is None:
        receipt["unavailable_reason"] = reason
        return composed, receipt
    content = row.get("content")
    if not isinstance(content, str):
        receipt["unavailable_reason"] = "content_not_text"
        return composed, receipt
    receipt["source"] = "agent_wire"
    receipt["wire_chars"] = len(content)
    receipt["bounded"] = len(content) != len(composed)
    return content, receipt


def _agent_cache_routing_observability(agent) -> dict[str, Any] | None:
    """Read the agent-owned redaction-safe final-request cache facts.

    The request builder copies these from the short-lived Responses transport
    only after request overrides and provider-specific header/body routing.
    Other transports and test doubles simply omit the block; absence is honest
    and never fabricated.
    """

    value = getattr(agent, "_last_cache_routing_observability", None)
    return dict(value) if isinstance(value, dict) else None


def _is_first_turn(agent: Any) -> bool:
    """True when no assistant row precedes this turn's user row (the uncached turn)."""

    row, _ = _current_turn_user_row(agent)
    if row is None:
        return False
    messages = agent.messages
    return not any(
        isinstance(item, dict) and str(item.get("role") or "") == "assistant"
        for item in messages[: agent._persist_user_message_idx]
    )


def _message_preview(role: str, content: str, *, source: str) -> dict[str, Any]:
    raw = str(content or "")
    safe = _redact_prompt_text(raw)
    encoded = safe.encode("utf-8", errors="replace")
    limit = 60000
    preview = safe
    truncated = False
    if len(encoded) > limit:
        preview = encoded[:limit].decode("utf-8", errors="ignore")
        truncated = True
    return {
        "role": role,
        "source": source,
        "content": preview,
        "truncated": truncated,
        "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest().upper(),
    }
