"""What on this computer is a realm's: the one check every record a pull brings passes, whichever family it is of.

A realm holds here the workspaces whose record names it, the agents shared with it (its definition baseline, which the
definition pull settles first, and the build's own) and the seats in its workspaces. A record for anything another
realm holds, or nobody, is refused with a row in the pull's report: it is never written, and never deleted later.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cached_property
from typing import Any

from agent_runtime.agents import PersonaInstanceStore, is_shipped_id, persona_instance_path
from agent_runtime.install_roots import roots
from agent_runtime.realm_kit import Refusal, SyncFamily, persona_config_baseline_path
from agent_runtime.store import RealmStore, WorkspaceStore, read_sync_baseline
from agent_runtime.vocabulary import NotFound, is_machine_local_instance

__layer__ = "stores"
__all__ = ["RealmsOwn"]

NAMES_ANOTHER_REALM = "names_another_realm"
HELD_ELSEWHERE = "held_elsewhere"
WORKSPACE_OUTSIDE_REALM = "workspace_outside_realm"
AGENT_NOT_SHARED = "agent_not_shared"
AGENT_HELD_ELSEWHERE = "agent_held_elsewhere"
LOCAL_ROW_UNREADABLE = "local_row_unreadable"

_SAID = {
    NAMES_ANOTHER_REALM: "the record is not one of this realm's",
    HELD_ELSEWHERE: "this computer holds the workspace outside this realm",
    WORKSPACE_OUTSIDE_REALM: "the workspace is not one of this realm's here",
    AGENT_NOT_SHARED: "the agent is not one shared with this realm",
    AGENT_HELD_ELSEWHERE: "this computer holds the agent outside this realm",
    LOCAL_ROW_UNREADABLE: "the agent's record here does not read, so nothing says whose it is",
}


class RealmsOwn:
    """What of this computer is ``realm_id``'s, read once. Every question answers a code of the report, or None."""

    def __init__(self, realm_id: str) -> None:
        self.realm_id = realm_id

    @cached_property
    def workspaces(self) -> frozenset[str]:
        return frozenset(item.id for item in WorkspaceStore().list_all(include_archived=True) if item.realm_id == self.realm_id)

    @cached_property
    def _shared_agents(self) -> frozenset[str]:
        return frozenset(read_sync_baseline(persona_config_baseline_path(self.realm_id)))

    @cached_property
    def _agents_here(self) -> frozenset[str]:
        from agent_runtime.agents import ensure_persisted_personas

        return frozenset(str(persona.id) for persona in ensure_persisted_personas())

    @cached_property
    def _is_the_persons_alone(self) -> bool:
        """A realm no server holds is shared with nobody: what it brings, the person did on another computer."""

        try:
            return not RealmStore().get(self.realm_id).server_id
        except NotFound:
            return False

    @cached_property
    def held_elsewhere(self) -> frozenset[str]:
        """The workspaces here that another realm holds, or nobody, and that no pull of this realm takes."""

        held = [item for item in WorkspaceStore().list_all(include_archived=True) if item.realm_id != self.realm_id]
        # The person's move between realms of their own is followed on their other computers.
        # MUTATION: answer every one and test_a_move_out_disconnects_the_board reddens.
        return frozenset(item.id for item in held if not (item.realm_id and self._is_the_persons_alone))

    def record(self, kind: str, stem: str, record: Mapping[str, Any] | None) -> str | None:
        """A workspace or realm record filed as ``stem``."""

        name = record.get("id" if kind == SyncFamily.REALM else "realm_id") if record is not None else None
        # MUTATION: answer None here and test_a_workspace_the_realm_does_not_hold_stays_as_it_is reddens.
        if name != self.realm_id or roots.safe_path_token(str(record.get("id"))) != stem:
            return NAMES_ANOTHER_REALM
        return HELD_ELSEWHERE if kind == SyncFamily.WORKSPACE and record.get("id") in self.held_elsewhere else None

    def workspace(self, workspace_id: Any) -> str | None:
        return None if workspace_id in self.workspaces else WORKSPACE_OUTSIDE_REALM

    def agent(self, persona_id: Any) -> str | None:
        return None if persona_id in self._shared_agents or is_shipped_id(str(persona_id or "")) else AGENT_NOT_SHARED

    def seat(self, instance_id: str) -> str | None:
        """A seat this computer holds under ``instance_id``; one it does not hold is nobody else's."""

        if not persona_instance_path(instance_id).is_file():
            return None
        try:
            held = PersonaInstanceStore().get(instance_id)
        except Exception:
            return LOCAL_ROW_UNREADABLE
        ours = held.workspace_id in self.workspaces or (held.workspace_id is None and held.realm_id == self.realm_id)
        # MUTATION: answer None and test_a_placed_agent_is_one_of_the_realms reddens.
        return None if ours and not is_machine_local_instance(held) else AGENT_HELD_ELSEWHERE

    def seat_body(self, instance_id: str, body: Mapping[str, Any]) -> str | None:
        """The realm's body for a seat."""

        return self.seat(instance_id) or self.agent(body.get("persona_id")) or self.workspace(body.get("workspace_id"))

    def desk(self, actor_key: str, persona_id: Any, instance_id: str | None) -> str | None:
        """A desk of the realm: the seat it stands for, or an agent by its definition alone."""

        for seat in {key for key in (actor_key, instance_id) if key}:
            if (code := self.seat(seat)) is not None:
                return code
        if instance_id is None and persona_id not in self._agents_here:
            return None  # a desk nobody here answers at
        return self.agent(persona_id)


def refusal(key: str, code: str) -> Refusal:
    return Refusal(key, code, _SAID[code])
