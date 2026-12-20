from enum import StrEnum
from typing import Final

__layer__ = "models"


class TaskState(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    DONE = "done"
    BLOCKED = "blocked"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RunState(StrEnum):
    QUEUED = "queued"
    STARTING = "starting"
    RUNNING = "running"
    WAITING_ON_TOOL = "waiting_on_tool"
    WAITING_ON_APPROVAL = "waiting_on_approval"
    COMPLETED = "completed"
    FAILED = "failed"
    STALE = "stale"
    CANCELLED = "cancelled"


class WorkerSessionState(StrEnum):
    IDLE = "idle"
    ASSIGNED = "assigned"
    RUNNING = "running"
    WAITING_ON_TOOL = "waiting_on_tool"
    WAITING_ON_PROOF = "waiting_on_proof"
    SELF_HEALING = "self_healing"
    WAITING_ON_HUMAN = "waiting_on_human"
    POSSESSED = "possessed"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    CLOSED = "closed"



#: The worker states in which a persona instance is an ACTIVE lane: the status
#: and snapshot rosters list it as a working agent
#: (``persona_assignments.summary.active_persona_instance_agent_summaries``),
#: whatever work pointers it does or does not carry. The one reader tests
#: membership; nothing compares a state to these words by hand.
ACTIVE_LANE_STATES: Final[frozenset[WorkerSessionState]] = frozenset(
    {
        WorkerSessionState.ASSIGNED,
        WorkerSessionState.RUNNING,
        WorkerSessionState.WAITING_ON_TOOL,
        WorkerSessionState.WAITING_ON_PROOF,
        WorkerSessionState.SELF_HEALING,
        WorkerSessionState.WAITING_ON_HUMAN,
        WorkerSessionState.POSSESSED,
    }
)
