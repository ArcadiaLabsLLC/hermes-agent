"""A run's record and an incident's."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from agent_runtime.vocabulary.states import RunState

__layer__ = "models"


@dataclass(slots=True)
class AgentRun:
    id: str
    persona_id: str
    task_id: str
    stage_id: str | None
    state: RunState
    started_at: datetime
    last_heartbeat_at: datetime
    finished_at: datetime | None = None
    iteration_budget: int = 90
    max_wall_seconds: float | None = None
    max_api_calls: int | None = None
    max_total_tokens: int | None = None
    cost_usd: float = 0.0
    session_id: str | None = None
    final_decision: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    progress: dict[str, Any] | None = None
    schema_version: int = 1


@dataclass(slots=True)
class Incident:
    id: str
    task_id: str | None
    run_id: str | None
    kind: str
    summary: str
    detail_path: str | None
    opened_at: datetime
    closed_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    schema_version: int = 1
