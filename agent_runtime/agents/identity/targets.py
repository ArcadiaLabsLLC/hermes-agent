"""Resolve typed agent targets on one install without electing a sibling or borrowing a chat.

The alias-only RPC is a spelling lookup. Exact resolution also proves that a single
reachable record and any requested office or chart binding agree in this scope.
"""

from __future__ import annotations

from collections import defaultdict
from enum import StrEnum
from typing import Any

from agent_runtime.vocabulary import persona_instance_id_for_placement
from agent_runtime.agents.identity.persona_assignments.identity_lookup import MAX_RESOLVE_IDS, _aliases
from agent_runtime.agents.identity.persona_assignments.roster import read_persona_instance_steering
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.identity.persona_assignments.summary import persona_instance_list_row
from agent_runtime.agents.identity.roster import ensure_persisted_personas, persona_profiles
from agent_runtime.agents.identity.roster_reach import unreachable_reason
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.install_roots import roots
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import PersonaInstance, TIER_READ, safe_assignment_token

__layer__ = "lanes"
__all__ = ["ExactInstances", "TargetRefused", "install_id", "resolve_agent_targets", "target_for"]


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


class _Status(StrEnum):
    RESOLVED = "resolved"
    AMBIGUOUS = "ambiguous"
    DENIED = "denied"
    MISSING = "missing"
    UNAVAILABLE = "unavailable"


class TargetRefused(ValueError):
    def __init__(self, status: _Status, reason: str):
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
            raise TargetRefused(_Status.UNAVAILABLE, "instances_unreadable")
        seen = set()
        while asked_id in self.aliases:
            if asked_id in seen:
                raise TargetRefused(_Status.AMBIGUOUS, "ambiguous_instance")
            seen.add(asked_id)
            asked_id = self.aliases[asked_id]
        return asked_id

    def resolve(self, asked_id: str) -> tuple[str, PersonaInstance]:
        canonical = self.canonical(asked_id)
        found = self.records.get(canonical)
        if not found:
            raise TargetRefused(_Status.MISSING, "instance_not_found")
        if len(found) != 1:
            raise TargetRefused(_Status.AMBIGUOUS, "ambiguous_instance")
        instance = found[0]
        if self.profiles is None:
            self.profiles = persona_profiles()
        reason = unreachable_reason(instance, self.profiles)
        if reason:
            raise TargetRefused(_Status.MISSING, reason)
        return canonical, instance


_REQUIRED = {
    "instance": {"persona_instance_id"},
    "placement": {"workspace_id", "placement_id"},
    "child": {"workspace_id", "persona_instance_id", "parent_instance_id"},
}
_OPTIONAL = {"instance": {"persona_id", "workspace_id"}, "placement": {"persona_id"}, "child": {"flow_graph_id"}}


def _id(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 200 and value.strip() == value


def _valid(item: Any) -> bool:
    if not isinstance(item, dict) or not all(_id(value) for value in item.values()):
        return False
    kind = item.get("kind")
    if kind not in _REQUIRED or not _REQUIRED[kind] <= item.keys():
        return False
    if set(item) - _REQUIRED[kind] - _OPTIONAL[kind] - {"kind"}:
        return False
    if "placement_id" in item and item["placement_id"] != safe_assignment_token(item["placement_id"]):
        return False
    return True


class _Batch:
    def __init__(self, installation: str, scope: str | None, check: Any = None):
        from agent_runtime.chats import readable_chat_ids

        self.installation = installation
        self.personas = {record.id: record for record in ensure_persisted_personas()}
        self.index = ExactInstances(profiles=persona_profiles(self.personas.values()))
        self.workspaces = {ws.id: ws for ws in WorkspaceStore().list_all(include_archived=True)}
        self.actors: dict[str, Any] = {}
        self.steering: dict[str, dict] = {}
        self.running = PersonaInstanceStore.agents_in_turn(record for records in self.index.records.values() for record in records)
        self.check = check
        self.readable = readable_chat_ids(
            (record.default_chat_session_id for records in self.index.records.values() for record in records),
            client_scope=scope,
        )

    def _placement(self, target: dict, seat: PersonaInstance, canonical: str, profile: str | None) -> None:
        from agent_runtime.office import OfficeStore

        workspace = target["workspace_id"]
        if workspace not in self.actors:
            self.actors[workspace] = OfficeStore().scan_actors(workspace)
        scan = self.actors[workspace]
        if scan.unreadable:
            raise TargetRefused(_Status.UNAVAILABLE, "authority_unavailable")
        actors = [actor for actor in scan.actors if actor.state == "active" and actor.persona_instance_id
                  and self.index.canonical(actor.persona_instance_id) == canonical]
        if not actors:
            raise TargetRefused(_Status.MISSING, "placement_not_found")
        if len(actors) != 1:
            raise TargetRefused(_Status.AMBIGUOUS, "ambiguous_instance")
        actor = actors[0]
        if (actor.workspace_id != workspace or actor.persona_id != seat.persona_id
                or (actor.backing_profile and actor.backing_profile != profile)):
            raise TargetRefused(_Status.DENIED, "target_mismatch")

    def _parents(self, workspace: str | None, canonical: str) -> list[dict]:
        if not workspace:
            return []
        if workspace not in self.steering:
            coverage = read_persona_instance_steering(workspace, check=self.check)
            # An unproven parent is not the reader's to see, so it is no edge: only a real failure stops the read.
            if not coverage["complete"] and coverage["reason"] != "membership_unproven":
                raise TargetRefused(_Status.UNAVAILABLE, coverage["reason"])
            self.steering[workspace] = {
                row["persona_instance_id"]: row["parents"] for row in coverage["steering"]
            }
        return self.steering[workspace].get(canonical, [])

    def _child(self, target: dict, parents: list[dict]) -> None:
        parent_id, parent = self.index.resolve(target["parent_instance_id"])
        # MUTATION: skip the graph check and test_child_requires_its_actual_steering_edge reddens.
        if parent.workspace_id != target["workspace_id"] or not any(
                edge["persona_instance_id"] == parent_id and
                ("flow_graph_id" not in target or edge["flow_graph_id"] == target["flow_graph_id"])
                for edge in parents):
            raise TargetRefused(_Status.MISSING, "child_not_found")

    def resolve(self, target: dict) -> dict:
        asked = (persona_instance_id_for_placement(target["placement_id"]) if "placement_id" in target
                 else target["persona_instance_id"])
        canonical, seat = self.index.resolve(asked)
        if self.check is not None:
            from agent_runtime.workspace_access import Access

            answer = self.check.instance(seat)
            if answer is Access.UNKNOWN:
                raise TargetRefused(_Status.UNAVAILABLE, "membership_unavailable")
            # MUTATION: skip this refusal and test_read_accounts' stranger resolves another account's agent.
            if answer is not Access.ALLOWED:
                raise TargetRefused(_Status.MISSING, "instance_not_found")
        if (target.get("persona_id", seat.persona_id) != seat.persona_id
                or target.get("workspace_id", seat.workspace_id) != seat.workspace_id):
            raise TargetRefused(_Status.DENIED, "target_mismatch")
        persona = self.personas.get(seat.persona_id)
        if persona is None:
            raise TargetRefused(_Status.MISSING, "persona_not_found")
        if resolve_persona_profile(persona).readiness != "ready":
            raise TargetRefused(_Status.MISSING, "profile_missing")
        subject = target_for(persona, seat, canonical_id=canonical, installation=self.installation)
        if seat.workspace_id:
            workspace = self.workspaces.get(seat.workspace_id)
            if workspace is None:
                raise TargetRefused(_Status.MISSING, "workspace_not_found")
            if seat.realm_id and seat.realm_id != workspace.realm_id:
                raise TargetRefused(_Status.DENIED, "target_mismatch")
            subject["realm_id"] = workspace.realm_id
        if "placement_id" in target:
            self._placement(target, seat, canonical, persona.hermes_profile)
        parents = self._parents(seat.workspace_id, canonical)
        if "parent_instance_id" in target:
            self._child(target, parents)
        row = persona_instance_list_row(seat, persona, instance_id=canonical, in_turn=self.running)
        if row["loaded_chat_session_id"] not in self.readable:
            row["loaded_chat_session_id"] = None
        return {"status": _Status.RESOLVED, "reason": None, "target": subject, "instance": row, "parents": parents}


def resolve_agent_targets(params: dict, *, authority: Any, check: Any = None) -> dict:
    """One ordered result for every exact target, including redacted negative answers. With *check* (the asking
    reader's ``workspaces.AccessCheck``), an agent it may not read is ``instance_not_found``. *authority* is the
    serve's ``AuthorizedCaller``, asked again at read tier."""
    from agent_runtime.vocabulary import authority_refusal
    from agent_runtime.chats import ConversationOwnerError, current_chat_principal, request_client_scope

    targets = params.get("targets")
    if (set(params) - {"targets", "install_id", "client_scope"} or not _id(params.get("install_id"))
            or not isinstance(targets, list) or not 1 <= len(targets) <= MAX_RESOLVE_IDS
            or not all(map(_valid, targets))):
        raise ValueError("invalid_params")
    scope = request_client_scope(params)
    principal = current_chat_principal()
    rows = []
    try:
        if principal is not None:
            principal.require_live()
        if authority_refusal(authority, method="runtime.persona.instance.resolve", tier=TIER_READ) is not None:
            raise TargetRefused(_Status.DENIED, "scope_denied")
        installation = install_id()
        if not installation:
            raise TargetRefused(_Status.UNAVAILABLE, "authority_unavailable")
        if installation != params["install_id"]:
            raise TargetRefused(_Status.DENIED, "installation_changed")
        batch = _Batch(installation, scope, check)
        for target in targets:
            try:
                rows.append(batch.resolve(target))
            except TargetRefused as exc:
                rows.append(exc.row())
        if principal is not None:
            principal.require_live()
    except TargetRefused as exc:
        rows = [exc.row() for _ in targets]
    except ConversationOwnerError:
        rows = [TargetRefused(_Status.DENIED, "scope_denied").row() for _ in targets]
    except (OSError, ValueError):
        rows = [TargetRefused(_Status.UNAVAILABLE, "authority_unavailable").row() for _ in targets]
    return {"resolutions": [dict(row, index=i) for i, row in enumerate(rows)]}
