"""A saved chat's own row, read off the open store: who holds it and the model config stored in it.

Below ``persona_chat_session``, which chooses a chat's model and reads both here. The stored config is as written: whether a
model chosen in it still counts is ``persona_chat_session.chat_session_model_config``'s to say.
"""

from __future__ import annotations

import json

from agent_runtime.chats.sessions.chat_record import chat_holder
from agent_runtime.upstream_doors import session_record_row

__layer__ = "stores"
__all__ = ["persona_chat_session_owner", "stored_model_config", "stored_session_row"]


def stored_session_row(session_db, session_id: str | None) -> dict[str, object]:
    if session_db is None or not session_id:
        return {}
    try:
        raw = session_record_row(session_db, session_id)
    except Exception:
        return {}
    return dict(raw) if isinstance(raw, dict) else {}


def stored_model_config(session_db, session_id):
    raw = stored_session_row(session_db, session_id)
    model_config = raw.get("model_config")
    if isinstance(model_config, dict):
        return dict(model_config)
    if isinstance(model_config, str) and model_config.strip():
        try:
            decoded = json.loads(model_config)
        except Exception:
            return {}
        if isinstance(decoded, dict):
            return decoded
    return {}


def persona_chat_session_owner(session_db, session_id: str | None) -> str | None:
    """The instance that holds saved chat *session_id* in *session_db* (``chat_record.chat_holder``), else ``None``."""

    raw = stored_session_row(session_db, session_id)
    return chat_holder({**raw, "id": session_id}) if raw else None
