"""A note for one turn, on the gateway's must-deliver channel (``agent._gateway_turn_context_notes``): it lands behind the
cached prefix and is stamped into the user row's ``api_content`` sidecar, so later turns replay it unchanged, the row a
person reads is untouched, and the stored system prompt and tools stay byte-identical."""

from __future__ import annotations

from typing import Any

__layer__ = "policy"
__all__ = ["prompt_in_force", "stage_turn_note"]


def prompt_in_force(agent: Any) -> str:
    """The system prompt this agent's turn will send, as far as the fork can read it before the run:
    a warm agent's cached prompt, else the stored prompt a continuing session restores."""
    cached = getattr(agent, "_cached_system_prompt", None)
    if isinstance(cached, str) and cached:
        return cached
    from agent_runtime.upstream_doors import agent_session_store

    store = agent_session_store(agent)
    session_id = getattr(agent, "session_id", None)
    if store is None or not session_id:
        return ""
    try:
        record = store.sessions.get(session_id)
    except Exception:
        return ""
    prompt = record.system_prompt if record is not None else None
    return prompt if isinstance(prompt, str) else ""


def stage_turn_note(agent: Any, note: str) -> None:
    """Queue ``note`` on upstream's one-shot must-deliver channel, after any note already staged."""
    prior = getattr(agent, "_gateway_turn_context_notes", "") or ""
    agent._gateway_turn_context_notes = f"{prior}\n\n{note}" if prior else note
