"""Helpers shared by the ``test_persona_assignments*.py`` files (split 2026-11-02)."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from pathlib import Path

from agent_runtime.install_roots import paths
from agent_runtime.config import AgentRuntimeConfig
from agent_runtime.vocabulary import AgentPersona, AgentRun
from agent_runtime.vocabulary import to_jsonable
from agent_runtime.vocabulary import RunState
from hermes_state import SessionDB
from hermes_time import now
from utils import atomic_json_write


def _seed_run(
    persona_id: str,
    task_id: str,
    stage_id: str | None = None,
    *,
    session_id: str | None = None,
) -> AgentRun:
    """Persist a run row without ``RunStore.open_run``.

    The run store is now historical/read-only. Tests that exercise projections
    seed a representative historical row directly.
    """

    ts = now()
    run = AgentRun(
        id=f"run_{uuid.uuid4().hex[:12]}",
        persona_id=persona_id,
        task_id=task_id,
        stage_id=stage_id,
        state=RunState.RUNNING,
        started_at=ts,
        last_heartbeat_at=ts,
        session_id=session_id,
    )
    atomic_json_write(paths.run_path(run.id), to_jsonable(run), indent=2, sort_keys=True)
    return run


REPO_ROOT = Path(__file__).resolve().parents[2]


def _persona(persona_id: str = "dev", *, role: str = "dev") -> AgentPersona:
    return AgentPersona(
        id=persona_id,
        display_name=f"{persona_id} worker",
        role=role,
        model="gpt-test",
        provider="openai-codex",
        api_mode="codex_responses",
        system_prompt_path="agent_runtime/prompts/dev.md",
        hermes_profile=f"profile-{persona_id}",
    )


def _assignment_config() -> AgentRuntimeConfig:
    # S56: the persona-instance runtime / assignment store are unconditional now;
    # the enterprise_worker_sessions gate block was deleted.
    return AgentRuntimeConfig()


class _TranscriptDB(SessionDB):
    """The chat lane's session store for these rows: a real store on a fresh ``state.db``.

    Each open is a new empty store, as each open of the old in-memory double was. A subclass
    defined HERE is deliberately NOT canonical persistence (its class module is not
    ``hermes_state``), so the ``unknown_chat_session`` / ``foreign_chat_session`` guards decline
    to refuse against it. The fork's reads of retired ``SessionDB`` methods go through the store
    handle it keeps (``agent_runtime.upstream_doors.session_store``), so they answer from the
    same rows. ``close()`` keeps the handle, as the old double's did: one test hands the same
    store to several chat commands, each of which closes what it was given.
    """

    def __init__(self):
        home = os.environ.get("HERMES_HOME") or None
        super().__init__(Path(tempfile.mkdtemp(prefix="persona-chat-", dir=home)) / "state.db")

    def close(self):
        return None

    def session_ids(self) -> list[str]:
        """Every session this store holds."""
        return [row["id"] for row in self.list_sessions_rich(
            limit=-1, include_children=True, include_archived=True, include_hidden=True,
            include_subagents=True, project_compression_tips=False)]

    def model_config(self, session_id: str) -> dict:
        """The session's stored ``model_config``."""
        raw = (self.get_session(session_id) or {}).get("model_config")
        return (json.loads(raw) if isinstance(raw, str) else raw) or {}

    def transcript(self, session_id: str) -> list[dict]:
        """The session's live rows, oldest first."""
        return self.get_messages(session_id)


class _FailingTranscriptDB(_TranscriptDB):
    def __init__(self, operation: str):
        super().__init__()
        self.operation = operation

    def create_session(self, session_id, source, **kwargs):
        if self.operation == "session_create":
            raise OSError("simulated canonical session create failure")
        return super().create_session(session_id, source, **kwargs)

    def append_message(self, session_id, role, content=None, **kwargs):
        if self.operation == "operator_append" and role == "user":
            raise OSError("simulated canonical operator append failure")
        if self.operation == "assistant_append" and role == "assistant":
            raise OSError("simulated canonical assistant append failure")
        return super().append_message(session_id, role, content, **kwargs)
