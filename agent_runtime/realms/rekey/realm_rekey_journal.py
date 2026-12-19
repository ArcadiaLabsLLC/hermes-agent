"""The realm re-key's journal, read side (``realm_rekey/<old realm id>.json``).

Apart from ``agent_runtime.realms.rekey.realm_rekey`` (which writes it) so that the snapshot's realm row can read
:func:`rekeyed_from` without importing the operation (RT-REKEY-ID-MAP-FOR-ETERNIA).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import roots
from agent_runtime.store import RealmStore, WorkspaceStore, workspace_realm_assign_lock
from agent_runtime.vocabulary import NotFound, PersonaInstance, Realm, looks_like_persona_instance_id, read_json
from utils import atomic_json_write

__layer__ = "stores"
__all__ = [
    "JOURNAL_DIRNAME",
    "AgentRekey",
    "RekeyOutcome",
    "RekeyOwner",
    "RekeyState",
    "bind_rekey_owner",
    "adoption_stamp",
    "confirm_adoption",
    "clear_rekey_owner",
    "read_rekey_journal",
    "rekey_journal_path",
    "rekey_owner",
    "rekeyed_from",
    "require_rekey_access",
    "resolve_agent_rekeys",
]

JOURNAL_DIRNAME = "realm_rekey"


class RekeyState(str, Enum):
    OWED = "owed"
    RUNNING = "running"
    DONE = "done"


def rekey_journal_path(realm_id: str) -> Path:
    return roots.store_root() / JOURNAL_DIRNAME / f"{roots.safe_path_token(realm_id)}.json"


def read_rekey_journal(realm_id: str) -> dict[str, Any] | None:
    try:
        return read_json(rekey_journal_path(realm_id))
    except (OSError, ValueError):
        return None


def rekeyed_from(realm_id: str) -> dict[str, Any] | None:
    """``{realm_id, workspaces, agents, at}`` for a realm that is the local copy a finished re-key made — the
    ids it had while it was the team's, old -> new, and when it took its own (from that moment it has its own
    agents) — else ``None``. A read of the journals, which are filed under the OLD realm id."""
    directory = roots.store_root() / JOURNAL_DIRNAME
    for path in sorted(directory.glob("*.json")) if directory.is_dir() else []:
        try:
            journal = read_json(path)
            found = journal["map"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not isinstance(found, dict) or not isinstance(found.get("agents", {}), dict):
            continue
        if not isinstance(found.get("workspaces", {}), dict) or not isinstance(found.get("realm_old"), str):
            continue
        if journal.get("state") == RekeyState.DONE.value and found.get("realm_new") == realm_id:
            return {"realm_id": found["realm_old"], "workspaces": dict(found.get("workspaces") or {}),
                    "agents": dict(found.get("agents") or {}), "at": journal.get("done_at")}
    return None


@dataclass(frozen=True, slots=True)
class RekeyOwner:
    """Verified by Serve at adoption. Never taken from a grant payload or a leave notice."""

    install_id: str
    client_scope: str


def _binding_path(realm_id: str) -> Path:
    journal = rekey_journal_path(realm_id)
    return journal.parent / "bindings" / journal.name


def clear_rekey_owner(source: str) -> None:
    """Reset before creation and retire before completion. Pull can overwrite realm.created_at
    with the team's timestamp, so it cannot identify an install's adoption.
    """
    _binding_path(source).unlink(missing_ok=True)


def bind_rekey_owner(realm: Realm, owner: RekeyOwner | None, *, granted_at: datetime | None = None) -> None:
    """Only on fresh adoption. This private record never travels with the shared realm."""
    path = _binding_path(realm.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    import uuid
    atomic_json_write(path, {"realm_id": realm.id, "server_id": realm.server_id,
                             "generation": uuid.uuid4().hex, "bound_at": (granted_at or realm.created_at).isoformat(),
                             "owner": asdict(owner) if owner is not None else None})


def confirm_adoption(realm: Realm, owner: RekeyOwner | None, granted_at: datetime) -> None:
    """Stamp a pre-generation grant only on a verified refresh by its recorded owner.

    No status read, notice or sync operation can mint a generation. Never use a team
    timestamp for this transition or advance an existing adoption on a repeat grant.
    """
    if owner is None or not realm.server_id:
        return
    path = _binding_path(realm.id)
    if not path.exists():
        return
    if read_json(path) == {"realm_id": realm.id, "server_id": realm.server_id, "owner": asdict(owner)}:
        bind_rekey_owner(realm, owner, granted_at=granted_at)


def adoption_stamp(realm: Realm):
    """A team record's timestamp is replicated. The grant's incarnation is local."""
    if not realm.server_id:
        return None, realm.created_at
    path = _binding_path(realm.id)
    if not path.exists():
        # Directly created server realms have no broker adoption.
        return None, realm.created_at
    record = read_json(path)
    if record["realm_id"] != realm.id or record["server_id"] != realm.server_id:
        raise ValueError("Inconsistent realm binding")
    return record["generation"], datetime.fromisoformat(record["bound_at"])


def rekey_owner(realm: Realm) -> dict[str, str] | None:
    """An earlier incarnation of the same server realm grants no rights over this one."""
    from agent_runtime.realms.sync.realm_sync.revocation import read_realm_shared_from

    try:
        binding = read_json(_binding_path(realm.id))
    except (OSError, ValueError):
        return None
    server = realm.server_id or (read_realm_shared_from(realm.id) or {}).get("server_id")
    if (server and isinstance(binding, dict) and binding.get("realm_id") == realm.id
            and binding.get("server_id") == server
            and isinstance(binding.get("owner"), dict)):
        return binding["owner"]
    return None


def require_rekey_access(source: str, reader: RekeyOwner | None) -> None:
    """A leave replay can answer the destination realm id. Never hand it to a different account."""
    if reader is None:
        return
    try:
        realm = RealmStore().get(source)
    except NotFound:
        history = _history(source, reader)
        if not history:
            raise NotFound("resource unavailable") from None
        return
    if source != realm.id:
        raise NotFound("resource unavailable")
    _admit(reader, rekey_owner(realm))


class RekeyOutcome(str, Enum):
    REKEYED = "rekeyed"
    ORIGINAL_LIVE = "original_live"
    UNCHANGED = "unchanged"
    PENDING = "pending"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class _Replacement:
    realm_id_was: str
    realm_id: str
    persona_instance_id_was: str
    persona_instance_id: str
    at: datetime


@dataclass(frozen=True, slots=True)
class AgentRekey:
    """One admitted request. Only a completed, applicable transition carries a replacement."""

    requested_id: str
    status: RekeyOutcome
    replacement: _Replacement | None = None


@dataclass(frozen=True, slots=True)
class _Cycle:
    owner: object
    state: RekeyState
    realm: str
    agents: dict[str, str]
    at: datetime | None

    def completion(self) -> datetime:
        if self.at is None:
            raise ValueError("unfinished cycle")
        return self.at


def _cycle(path: Path, source: str, *, current: bool) -> _Cycle:
    """A source's history has one head and zero or more <old>.<new>.json records."""
    raw = read_json(path)
    mapping = raw["map"]
    destination, agents = mapping["realm_new"], mapping["agents"]
    if (mapping["realm_old"] != source or not isinstance(destination, str) or destination == source
            or roots.safe_path_token(destination, fallback=None) != destination or not isinstance(agents, dict)
            or not all(looks_like_persona_instance_id(old) and looks_like_persona_instance_id(new) and old != new
                       for old, new in agents.items())
            or len(set(agents.values())) != len(agents)):
        raise ValueError("invalid transition")
    state = RekeyState(raw["state"])
    if not current and (path.stem != f"{roots.safe_path_token(source)}.{destination}" or state != RekeyState.DONE):
        raise ValueError("invalid filed cycle")
    at = datetime.fromisoformat(raw["done_at"]) if state == RekeyState.DONE else None
    if at is not None and at.tzinfo is None:
        raise ValueError("missing time zone")
    return _Cycle(raw.get("owner"), state, destination, agents, at)


def _history(source: str, reader: RekeyOwner | None) -> list[_Cycle] | None:
    """None means uncertain, never a reason to fall through to an older copy."""
    head = rekey_journal_path(source)
    try:
        files = list(head.parent.iterdir())
    except FileNotFoundError:
        return []
    prior = [p for p in files if p.name.startswith(head.stem + ".") and p.suffix == ".json" and p != head]
    if head not in files:
        return None if prior else []
    try:
        latest = _cycle(head, source, current=True)
        _admit(reader, latest.owner)
        return [latest, *(_cycle(path, source, current=False) for path in prior)]
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return None


def _admit(reader: RekeyOwner | None, owner: object) -> None:
    if reader is not None and owner != asdict(reader):
        raise NotFound("resource unavailable")


@dataclass(frozen=True, slots=True)
class _Roster:
    ids: dict[str, str]
    live: dict[str, PersonaInstance]
    offered: set[str]
    workspaces: dict[str, str | None]

    def check(self, key: str, realm_id: str) -> None:
        from agent_runtime.agents import is_machine_local_instance

        instance = self.live.get(key)
        if (instance is None or instance.id not in self.offered or is_machine_local_instance(instance)
                or instance.realm_id != realm_id or self.workspaces.get(instance.workspace_id) != realm_id):
            raise NotFound("resource unavailable")


def _rekey_roster(ids: set[str]) -> _Roster:
    from agent_runtime.agents import PersonaInstanceStore, instances_by_identity, offered, persona_profiles
    from agent_runtime.agents import resolve_persona_instance_ids

    scan = PersonaInstanceStore().scan_all()
    if scan.unreadable:
        raise NotFound("resource unavailable")
    rows = scan.instances
    return _Roster(resolve_persona_instance_ids(ids, instances=rows), dict(instances_by_identity(rows)),
                   {row.id for row in offered(rows, persona_profiles())}, {w.id: w.realm_id for w in WorkspaceStore().list_all()})


def _resolve_one(source: str, key: str, original: Realm | None, head: _Cycle | None,
                 matches: list[tuple[_Cycle, str]], roster: _Roster,
                 reader: RekeyOwner | None) -> tuple[RekeyOutcome, _Replacement | None]:
    """Never consult an older candidate after a refusal, an unresolved cycle or a tie."""
    if key in roster.live:
        roster.check(key, source)
    if not matches or head is None:
        if original is None or key not in roster.live:
            raise NotFound("resource unavailable")
        return RekeyOutcome.UNCHANGED, None
    if head.state != RekeyState.DONE:
        if matches[0][0] is not head:
            raise NotFound("resource unavailable")
        return RekeyOutcome.PENDING, None
    cycle, old = max(matches, key=lambda pair: pair[0].completion())
    _admit(reader, cycle.owner)
    replacement = _Replacement(source, cycle.realm, old, cycle.agents[old], cycle.completion())
    if original is not None:
        # Adoption precedes pull. A removed agent may stay parked even after pull.
        if original.server_id and key in roster.live:
            return RekeyOutcome.ORIGINAL_LIVE, None
        return RekeyOutcome.AMBIGUOUS, None
    if (sum(c.at == cycle.at for c, _ in matches) != 1 or cycle.completion() > head.completion()
            or key in roster.live or roster.ids[cycle.agents[old]] == key):
        return RekeyOutcome.AMBIGUOUS, None
    destination = RealmStore().get(cycle.realm)
    if destination.id != cycle.realm or destination.server_id or destination.archived:
        raise NotFound("resource unavailable")
    target = roster.ids[cycle.agents[old]]
    roster.check(target, destination.id)
    if target != cycle.agents[old]:
        return RekeyOutcome.AMBIGUOUS, None
    return RekeyOutcome.REKEYED, replacement


def resolve_agent_rekeys(source: str, ids: list[str], *, reader: RekeyOwner | None) -> list[AgentRekey]:
    """One coherent read under the writer's lock. None is reserved for the machine operator.

    Refuse the whole batch on hidden resources. Only a completed, applicable transition discloses
    destination ids. No profile, session, other agent or owner field crosses the door.
    Pinned by tests/agent_runtime/test_realm_agent_rekeys_rpc.py.
    """
    with workspace_realm_assign_lock():
        try:
            original = RealmStore().get(source)
        except NotFound:
            original = None
        if original is not None:
            if original.id != source or original.archived:
                raise NotFound("resource unavailable")
            _admit(reader, rekey_owner(original))
        cycles = _history(source, reader)
        if cycles is None:
            if reader is not None:
                raise NotFound("resource unavailable")
            return [AgentRekey(item, RekeyOutcome.AMBIGUOUS) for item in ids]
        keys = set(ids)
        for cycle in cycles:
            keys.update(cycle.agents)
            keys.update(cycle.agents.values())
        roster = _rekey_roster(keys)
        # Index the histories once and check each requested identity once, including duplicate aliases.
        by_id: dict[str, list[tuple[_Cycle, str]]] = {}
        for cycle in cycles:
            for old in cycle.agents:
                by_id.setdefault(roster.ids[old], []).append((cycle, old))
        head = cycles[0] if cycles else None
        answers = {key: _resolve_one(source, key, original, head, by_id.get(key, []), roster, reader)
                   for key in {roster.ids[item] for item in ids}}
        return [AgentRekey(item, *answers[roster.ids[item]]) for item in ids]
