"""Helpers shared by the ``test_persona_assignments*.py`` files (split 2026-11-02)."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from agent_runtime.runtime_config import AgentRuntimeConfig
from agent_runtime.vocabulary import AgentPersona
from tests._downstream.state_db_scope import open_test_store


REPO_ROOT = Path(__file__).resolve().parents[2]


def _persona(persona_id: str = "dev", *, role: str = "dev") -> AgentPersona:
    return AgentPersona(
        id=persona_id,
        display_name=f"{persona_id} worker",
        role=role,
        hermes_profile=f"profile-{persona_id}",
    )


def _assignment_config() -> AgentRuntimeConfig:
    # S56: the persona-instance runtime / assignment store are unconditional now;
    # the enterprise_worker_sessions gate block was deleted.
    return AgentRuntimeConfig()


def _TranscriptDB():
    """An independent, unmarked native handle per fixture."""
    home = Path(tempfile.mkdtemp(prefix="persona-chat-", dir=os.environ["HERMES_HOME"]))
    return open_test_store(home / "state.db", canonical=False)


def _FailingTranscriptDB(operation):
    db = _TranscriptDB()
    append = db.messages.append

    def refuse_create(spec):
        raise OSError("simulated canonical session create failure")

    def write(session_id, message, **kwargs):
        if operation == "operator_append" and message.role == "user":
            raise OSError("simulated canonical operator append failure")
        if operation == "assistant_append" and message.role == "assistant":
            raise OSError("simulated canonical assistant append failure")
        return append(session_id, message, **kwargs)

    if operation == "session_create":
        db.sessions.create = refuse_create
    db.messages.append = write
    return db
