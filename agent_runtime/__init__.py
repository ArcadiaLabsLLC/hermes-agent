"""Lean Hermes-native Agent Runtime Harness core."""

__layer__ = "models"

__version__ = "0.1.0"

from .models import AgentPersona, AgentRun, Event, Incident
from .personas import AgentRole, AutonomyLevel
from agent_runtime.vocabulary.states import RunState, TaskState
from . import read_only_snapshot as _read_only_snapshot

# The store reader opens an unwritable, checkpointed home immutable (RT-SESSIONS-EXPORT-HOME-WRITES).
_read_only_snapshot.install()

__all__ = [
    "AgentPersona",
    "AgentRole",
    "AgentRun",
    "AutonomyLevel",
    "Event",
    "Incident",
    "RunState",
    "TaskState",
]
