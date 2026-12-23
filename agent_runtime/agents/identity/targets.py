"""Resolve typed agent targets on one install without electing a sibling or borrowing a chat.

Exact resolution proves that one reachable record stands behind an id. The answer to
``runtime.persona.instance.resolve``, which also proves any requested office or chart
binding, is ``agent_views.target_replies``.
"""

from __future__ import annotations

from collections import defaultdict
from enum import StrEnum

from agent_runtime.agents.identity.persona_assignments.identity_lookup import _aliases
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.identity.roster import persona_profiles
from agent_runtime.agents.identity.roster_reach import unreachable_reason
from agent_runtime.install_roots import roots
from agent_runtime.vocabulary import PersonaInstance

__layer__ = "lanes"
__all__ = ["ExactInstances", "TargetRefused", "TargetStatus", "install_id", "target_for"]


def install_id() -> str:
    """Read the identity without creating one or redirecting a missing binding."""
    from agent_runtime.install_roots import read_install_identity

    return read_install_identity(roots.store_root()).install_id or ""


def target_for(persona, instance=None, *, kind=None, canonical_id=None, installation=None) -> dict:
    """Serialize a verified binding. A persona selection never invents a seat."""
    return {
        "install_id": install_id() if installation is None else installation,
        "kind": kind or ("instance" if instance is not None else "persona"),
        "persona_id": persona.id,
        "persona_instance_id": (canonical_id or instance.id) if instance is not None else None,
        "profile_id": persona.hermes_profile or None,
        "workspace_id": getattr(instance, "workspace_id", None) or None,
        "realm_id": getattr(instance, "realm_id", None) or None,
    }


class TargetStatus(StrEnum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    DENIED = "denied"
    MISSING = "missing"
    UNAVAILABLE = "unavailable"


class TargetRefused(ValueError):
    def __init__(self, status: TargetStatus, reason: str):
        super().__init__(reason)
        self.status = status
        self.reason = reason

    def row(self) -> dict:
        return {"status": self.status, "reason": self.reason, "target": None, "instance": None, "parents": []}


class ExactInstances:
    """One scan per request. Never let alias preference mask a conflicting physical record."""

    def __init__(self, *, scan=None, profiles: dict[str, str | None] | None = None):
        self.records: dict[str, list[PersonaInstance]] = defaultdict(list)
        self.profiles = profiles  # persona id -> hermes_profile; read once, on the first resolve
        self.aliases: dict[str, str] = {}
        self.unavailable = True
        try:
            scan = scan if scan is not None else PersonaInstanceStore().scan_all()
            if scan.unreadable:
                return
            self.aliases = _aliases(scan.instances)
        except (OSError, ValueError):
            return
        self.unavailable = False
        for instance in scan.instances:
            try:
                self.records[self.canonical(instance.id)].append(instance)
            except TargetRefused:
                # A cycle fails just its component. It never contributes an electable row.
                continue

    def canonical(self, asked_id: str) -> str:
        if self.unavailable:
            raise TargetRefused(TargetStatus.UNAVAILABLE, "instances_unreadable")
        seen = set()
        while asked_id in self.aliases:
            if asked_id in seen:
                raise TargetRefused(TargetStatus.AMBIGUOUS, "ambiguous_instance")
            seen.add(asked_id)
            asked_id = self.aliases[asked_id]
        return asked_id

    def resolve(self, asked_id: str) -> tuple[str, PersonaInstance]:
        canonical = self.canonical(asked_id)
        found = self.records.get(canonical)
        if not found:
            raise TargetRefused(TargetStatus.MISSING, "instance_not_found")
        if len(found) != 1:
            raise TargetRefused(TargetStatus.AMBIGUOUS, "ambiguous_instance")
        instance = found[0]
        if self.profiles is None:
            self.profiles = persona_profiles()
        reason = unreachable_reason(instance, self.profiles)
        if reason:
            raise TargetRefused(TargetStatus.MISSING, reason)
        return canonical, instance
