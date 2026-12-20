"""A complete instance roster for one sharing decision, including archived identities."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from stat import S_ISDIR
from types import MappingProxyType

from agent_runtime.agents.identity.persona_assignments.instance_kind import InstanceKind, is_machine_local_instance
from agent_runtime.agents.identity.persona_assignments.scan import read_instance_row
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.locations import persona_instances_archive_dir
from agent_runtime.vocabulary import PersonaInstance, PersonaInstancesUnreadable

__layer__ = "stores"
__all__ = ["InstanceVisibility", "scan_instance_visibility"]


@dataclass(frozen=True, slots=True)
class InstanceVisibility:
    """A decision and its source rows travel together. No fallback to a partial roster."""

    records: Mapping[str, PersonaInstance]
    local_ids: frozenset[str]

    def is_local(self, instance_id: str, persona_id: str = "") -> bool:
        # A desk can outlive its row, but it still identifies its persona.
        return instance_id in self.local_ids or InstanceKind.of(instance_id, persona_id) is not InstanceKind.PLACED


def _archived_local_ids() -> set[str]:
    """A retire moves the row before removing its desk. The surface retains its key even
    after office archive retention prunes the desk. Read only batch rows, never receipts."""
    try:
        batches = list(persona_instances_archive_dir().iterdir())
    except FileNotFoundError:
        return set()
    private = set()
    for batch in batches:
        if not S_ISDIR(batch.stat().st_mode):
            continue
        for path in batch.iterdir():
            if path.suffix.lower() != ".json":
                continue
            row = read_instance_row(path)
            if is_machine_local_instance(row):
                private.add(row.id)
    return private


def scan_instance_visibility() -> InstanceVisibility:
    """Read live rows before archives so a concurrent retirement cannot fall between reads."""
    try:
        scan = PersonaInstanceStore().scan_all()
        if scan.unreadable:
            raise PersonaInstancesUnreadable(f"{scan.unreadable} unreadable instance row(s)")
        records = {row.id: row for row in scan.instances}
        if len(records) != len(scan.instances):
            raise PersonaInstancesUnreadable("Duplicate instance identity")
        private = {row.id for row in scan.instances if is_machine_local_instance(row)}
        private.update(_archived_local_ids())
        return InstanceVisibility(MappingProxyType(records), frozenset(private))
    except PersonaInstancesUnreadable:
        raise
    except Exception as exc:
        raise PersonaInstancesUnreadable("Cannot establish instance visibility") from exc
