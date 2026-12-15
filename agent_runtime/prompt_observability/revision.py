"""One agent's prompt revision: a short token that moves when what its chat sends the model does.

``runtime.prompt_observability.revision`` (row RT-PKG-ETERNIA-READS-AN-AGENTS-PROMPT-REVISION-WITH-ONE-CALL)
answers it so Eternia re-reads ``runtime.prompt_observability.agent`` only when the token moved, instead of
deriving a revision from the snapshot frame. Two facts make it, both already held:

* ``context_id`` — the agent's chat's newest persisted observability row's id (``context_store``), a hash
  over the turn that built it: it moves when a turn finishes;
* ``system_prompt_hash`` — the first 16 hex of the SHA-256 of the system prompt the chat stores (the one
  upstream reuses verbatim on the next turn): it moves when the system prompt does.

``revision`` is the first 16 hex of the SHA-256 of both. Read-only; no prompt text leaves this module.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_record_row

import hashlib
from typing import Any

from .context_store import load_chat_latest_context_row

__layer__ = "lanes"

__all__ = ["read_prompt_revision"]


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()[:16]


def _stored_system_prompt(session_id: str) -> str | None:
    from agent_runtime.chats import chat_list_session_db

    with chat_list_session_db() as session_db:
        if session_db is None:
            return None
        row = session_record_row(session_db, session_id)
    prompt = (row or {}).get("system_prompt")
    return prompt if isinstance(prompt, str) and prompt else None


def read_prompt_revision(instance_id: str, *, reader) -> dict[str, Any] | None:
    """``{persona_instance_id, session_id, context_id, system_prompt_hash, revision}`` for one offered agent
    (its canonical id; *instance_id* may be an alias); ``None`` when no offered agent has that id. An agent
    with no chat yet answers ``session_id`` and both facts null."""

    from agent_runtime.agents import instance_for_id
    from agent_runtime.agents import offered_persona_instances

    found = instance_for_id(instance_id, offered_persona_instances())
    if found is None:
        return None
    agent_id, instance = found
    session_id = str(getattr(instance, "default_chat_session_id", "") or "") or None
    if not reader.admits(session_id):
        return None
    context_id = system_prompt_hash = None
    if session_id is not None:
        row = load_chat_latest_context_row(instance.id, session_id)
        context_id = str((row or {}).get("context_id") or "") or None
        prompt = _stored_system_prompt(session_id)
        # MUTATION: answer ``None`` here and test_an_agents_prompt_revision_moves_with_its_system_prompt reddens.
        system_prompt_hash = _short_hash(prompt) if prompt is not None else None
    return {"persona_instance_id": agent_id, "session_id": session_id, "context_id": context_id,
            "system_prompt_hash": system_prompt_hash,
            "revision": _short_hash(f"{context_id or ''}|{system_prompt_hash or ''}")}
