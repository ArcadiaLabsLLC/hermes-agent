"""Persona cache routing and redaction-safe request evidence."""
import hashlib
import json
from typing import Any, Optional

__layer__ = "stores"

def persona_content_cache_key(instructions: str, tools: Optional[list[dict[str, Any]]]) -> Optional[str]:
    """Content-address the prompt cache key from the static request prefix.

    Returns ``pck_<sha256[:24]>`` of (instructions + sorted tool schemas), or
    None when there is nothing static to key on. The cache key is a routing
    hint only — never a correctness boundary — so two requests sharing a system
    prompt and tool set intentionally resolve to the same warm prefix bucket.

    The fix this exists for: recurring cron jobs build session_id as
    ``cron_<id>_<timestamp>``, so using session_id as the cache key made every
    fire cache-cold. The static prefix (identity + tools) is identical across
    fires, so hashing it gives a stable key that stays warm within the
    provider's cache TTL. Sorting tools by name keeps the hash insertion-order
    independent.
    """
    if not instructions and not tools:
        return None
    tools_part = ""
    if tools:
        sorted_tools = sorted(
            (t for t in tools if isinstance(t, dict)),
            key=lambda t: str(t.get("name") or t.get("type") or ""),
        )
        tools_part = json.dumps(
            sorted_tools, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
    # \x00 separator so instructions ending in the tool JSON can't collide with
    # a request whose instructions contain that JSON and whose tools are empty.
    content = f"{instructions or ''}\x00{tools_part}"
    digest = hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()[:24]
    return f"pck_{digest}"

#: Prefix of a persona-instance cache scope (lane h-prompt-surface S6, ruling R5).
PERSONA_CACHE_SCOPE_PREFIX = "persona_chat:"


def persona_cache_scope_id(persona_instance_id: Any, fallback: Any) -> Any:
    """The chat lane's ``cache_scope_id``: ``persona_chat:<persona_instance_id>``.

    Scoped to the persona INSTANCE (ruling R5), never wider: two chats of one
    instance send byte-identical ``instructions + tools`` and now share the Codex
    ``session_id`` / ``x-client-request-id`` headers, so a new chat's first turn can
    reuse the bucket the previous chat filled. An instance belongs to exactly one
    persona, so two personas never share a scope. With no instance id the scope
    stays ``fallback`` (the chat session id), the pre-S6 routing.
    """

    instance = str(persona_instance_id or "").strip()
    return f"{PERSONA_CACHE_SCOPE_PREFIX}{instance}" if instance else fallback


def apply_persona_cache_routing(
    request: dict[str, Any],
    *,
    cache_scope_id: Any,
    session_id: Any,
    is_codex_backend: bool,
) -> dict[str, Any]:
    """The request for one FINAL Responses request (lane DOORS-A 2026-09-24).

    Runs as ``llm_request`` middleware on the kwargs upstream's
    ``ResponsesApiTransport.build_kwargs`` produced, so it overwrites the values IN PLACE
    wherever upstream put them (top-level ``prompt_cache_key``, xAI's ``extra_body`` copy,
    the Codex ``session_id`` / ``x-client-request-id`` headers) instead of re-deriving the
    placement. With a persona ``cache_scope_id``: the body key becomes the
    content-addressed :func:`persona_content_cache_key` (instructions + wire tools; the
    scope never enters it) and both Codex headers carry the bounded scope. Without one the
    request is untouched.
    """

    from agent_runtime.upstream_doors import (
        codex_bounded_prompt_cache_key as _bounded_prompt_cache_key,
    )

    req = dict(request)
    instructions = req.get("instructions")
    tools = req.get("tools")
    scope = str(cache_scope_id or "").strip()
    if scope:
        key = persona_content_cache_key(instructions, tools) or session_id
        bounded = _bounded_prompt_cache_key(key)
        if "prompt_cache_key" in req:
            if bounded:
                req["prompt_cache_key"] = bounded
            else:
                req.pop("prompt_cache_key", None)
        extra_body = req.get("extra_body")
        if isinstance(extra_body, dict) and "prompt_cache_key" in extra_body and bounded:
            req["extra_body"] = {**extra_body, "prompt_cache_key": bounded}
        if is_codex_backend:
            scoped = _bounded_prompt_cache_key(scope)
            existing = req.get("extra_headers")
            headers = dict(existing) if isinstance(existing, dict) else {}
            headers.update({"session_id": scoped, "x-client-request-id": scoped})
            req["extra_headers"] = headers
    return req


def route_persona_cache(request: Any, *, api_mode: Any = None, **_context: Any) -> Optional[dict[str, Any]]:
    """The eternia-harness ``llm_request`` half for cache routing; None when not a persona
    Codex/Responses turn."""

    if api_mode != "codex_responses" or not isinstance(request, dict):
        return None
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    if agent is None:
        return None
    from agent.codex_responses_adapter import classify_responses_route

    is_codex_backend, _xai, _github = classify_responses_route(agent)
    rewritten = apply_persona_cache_routing(
        request, cache_scope_id=getattr(agent, "cache_scope_id", None),
        session_id=getattr(agent, "session_id", None), is_codex_backend=is_codex_backend,
    )
    return rewritten if rewritten != request else None
