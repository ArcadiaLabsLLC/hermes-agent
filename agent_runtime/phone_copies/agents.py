"""Packs each agent, workspace and own skill of this phone's local realms, says which were deleted, and takes them back.

A file holds one agent whole (its definition, its profile's own files and model, its seat and desk), one workspace or
one skill, as JSON whose bytes change only with what is in it. Taking back only ever adds: a record or file that is
here is never written over, no sync baseline is read or left, and what the files say is untrusted: every id and path is
checked, and a workspace of a server's realm is never written to. The journal, outside the store, names what was begun,
so a run that was stopped is finished by the next one, and what was made beside an agent is made once.
"""

from __future__ import annotations

import base64
import json
import re
import shutil
import tempfile
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from hashlib import sha256
from pathlib import Path
from typing import Any

from agent_runtime.agent_lifecycle import _carried_model_config, create_agent_profile, place_if_missing
from agent_runtime.agents import (
    AGENT_OWNER_FILE, REPLICA_RETIRE_BATCH_SUFFIX, AgentStore, PersonaInstanceStore, agent_path, ensure_persisted_personas, is_shipped_id, name_is_taken,
    persona_instance_path, persona_instances_archive_dir, persona_instances_dir, portrait_png, shipped_profile_tokens,
    shipped_soul_for_turn,
)
from agent_runtime.flow_charts import FlowGraphStore, parse_flow_graph_doc
from agent_runtime.install_roots import get_shared_skills_dir, resolve_persona_profile, roots
from agent_runtime.office import OfficeStore, office_dir
from agent_runtime.phone_copies.pieces import LeftOut, Packed, PackedFile, PhoneCopyRefused, TakenBack, blanked
from agent_runtime.realm_families import (
    LEVEL_FAMILY, MAP_FAMILY, adopt_persona_def, apply_replicated_steering, graph_id_for_owner,
    persona_def_admission_refusal, project_flow_graph, project_persona_definitions, project_persona_instance,
    refuse_persona_instance, replicate_instance,
)
from agent_runtime.realm_git import is_skill_folder_junk
from agent_runtime.realm_kit import (
    CORE_CONTEXT_FILENAMES, MEMORY_DESTINATION, DocumentStore, document_publish_scan, own_skill_copies, path_refusal,
    refuse_entity, validate_document,
)
from agent_runtime.skills import HARNESS_SKILLS, _cached_dir_hash, iter_skill_packages, publishability
from agent_runtime.store import RealmStore, WorkspaceStore, realm_write_lock
from agent_runtime.vocabulary import (
    SYNC_HASH_EXCLUDE, AgentPersona, InstanceKind, NotFound, OfficeActor, OfficeSurface,
    from_jsonable, key_line, safe_id, to_jsonable, yaml_io,
)
from agent_runtime.workspaces import DEFAULT_REALM_ID, DEFAULT_WORKSPACE_ID
from hermes_cli.profiles import get_profile_dir, list_profile_names
from hermes_constants import get_default_hermes_root

__layer__ = "lanes"
__all__ = ["default_chats", "deleted_agents", "pack_agents", "take_back_agents"]

FORMAT = 1
#: The files of an agent's profile that are the agent. Nothing else of a profile is packed, or written by a copy.
_PROFILE_FILES = ("SOUL.md", *CORE_CONTEXT_FILENAMES, MEMORY_DESTINATION, "memories/USER.md")
_PORTRAIT = re.compile(r"assets/portraits/([0-9a-f]{64})\.png")
_SKILL = re.compile(r"[A-Za-z0-9][\w.-]{0,99}(/[A-Za-z0-9][\w.-]{0,99})?", re.ASCII)
_PERSONA = re.compile(r"[A-Za-z0-9_-]{1,120}")
#: What the files of one agent or skill may hold together; with base64 it stays under what a copy's file may be.
_MOST_BYTES = 24 << 20
#: What an agent's file says that is no difference between two agents: where it sits, its chat, who steers it.
_PLACE_FIELDS = ("realm_id", "workspace_id", "steered_by", "spawned_by")


class _Damaged(ValueError):
    """The packed file is not what this module writes."""


@contextmanager
def _reading(store: str) -> Iterator[None]:
    try:
        yield
    except PhoneCopyRefused:
        raise
    except Exception as exc:  # whatever a store raises for a record that does not read
        # MUTATION: pass here and test_a_damaged_store_is_never_packed packs without the agent.
        raise PhoneCopyRefused("store_damaged", store) from exc


def _bytes(document: Mapping[str, Any]) -> bytes:
    return json.dumps({"format": FORMAT, **document}, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


# ── what is here ──


@dataclass(slots=True)
class _Here:
    """This phone's local realms, read whole or refused."""

    realms: dict[str, Any]
    workspaces: dict[str, Any]
    server_workspaces: set[str]
    personas: dict[str, AgentPersona]
    instances: dict[str, Any]
    #: ``workspace id -> its desks``
    desks: dict[str, list[OfficeActor]] = field(default_factory=dict)

    def is_local(self, instance: Any) -> bool:
        if instance.workspace_id in self.server_workspaces:
            return False
        return instance.workspace_id in self.workspaces or not instance.realm_id or instance.realm_id in self.realms


def _read_here() -> _Here:
    with _reading("realms"):
        every = {realm.id: realm for realm in RealmStore().list_all(include_archived=True)}
        realms = {key: realm for key, realm in every.items() if not realm.server_id}
        if DEFAULT_REALM_ID not in realms:
            raise ValueError("no local realm")
    with _reading("workspaces"):
        spaces = {space.id: space for space in WorkspaceStore().list_all(include_archived=True)}
        shared = {key for key, space in spaces.items() if space.realm_id in every and space.realm_id not in realms}
        if DEFAULT_WORKSPACE_ID not in spaces:
            raise ValueError("no default workspace")
    with _reading("agents"):
        personas = {persona.id: persona for persona in ensure_persisted_personas()}
        scan = PersonaInstanceStore().scan_all()
        if scan.unreadable or not personas:
            raise ValueError("unreadable agents")
    here = _Here(realms, {key: space for key, space in spaces.items() if key not in shared}, shared, personas,
                 {row.id: row for row in scan.instances})
    with _reading("office"):
        store = OfficeStore()
        for key in here.workspaces:
            if not store.surface_exists(key):
                if office_dir(key).exists() and any(office_dir(key).glob("actors/*.json")):
                    raise ValueError("desks with no office")
                continue
            store.get_surface(key)
            desks = store.scan_actors(key)
            # MUTATION: drop this and test_a_damaged_store_is_never_packed packs an agent without its desk.
            if desks.unreadable:
                raise ValueError("unreadable desks")
            here.desks[key] = list(desks.actors)
    if any(desk.persona_instance_id for desks in here.desks.values() for desk in desks) and not persona_instances_dir().is_dir():
        raise PhoneCopyRefused("store_damaged", "agents")
    return here


# ── packing ──


def _skill_files(folder: Path, title: str, left_out: list[LeftOut], *, most: int = _MOST_BYTES) -> dict[str, Any]:
    """The files of a skill's folder. Raises ``OSError`` for one that does not read."""

    files: dict[str, Any] = {}
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder)
        if is_skill_folder_junk(rel.parts) or path.is_symlink() or not path.is_file():
            continue
        part = rel.as_posix()
        # The refusal the taking back asks too: its secret and excluded names, and what no computer could write.
        if path_refusal(part) is not None:
            left_out.append(LeftOut(title, part, "secret_file"))
            continue
        if path.stat().st_size > most:
            left_out.append(LeftOut(title, part, "withheld"))
            continue
        data = path.read_bytes()
        most -= len(data)
        entry = _packed_bytes(data)
        if path.suffix.lower() == ".md":  # a skill without its SKILL.md is none, so prose is blanked, not left out
            entry = {"text": blanked(data.decode("utf-8", "replace"))}
            if _data(entry) != data:
                left_out.append(LeftOut(title, part, "key_blanked"))
        # MUTATION: skip this check and test_keys_never_leave_the_phone finds the script's token in the copy.
        elif key_line(data.decode("utf-8", "ignore")) is not None:
            left_out.append(LeftOut(title, part, "secret_file"))
            continue
        if path.stat().st_mode & 0o100:
            entry["runs"] = True
        files[part] = entry
    return files


def _packed_bytes(data: bytes) -> dict[str, Any]:
    try:
        return {"text": data.decode("utf-8")}
    except UnicodeDecodeError:
        return {"base64": base64.b64encode(data).decode("ascii")}


def _profile_skills(home: Path) -> Iterator[tuple[str, Path]]:
    """The profile's own skills: a shipped one nobody changed is in every build."""

    shipped = publishability.read_bundled_manifest(home / "skills" / ".bundled_manifest")
    for slug, folder in iter_skill_packages(home / "skills"):
        origin = shipped.get(slug.rpartition("/")[2])
        if origin is None or (origin and origin != _cached_dir_hash(folder)):
            yield slug, folder


def _own_profile(persona_id: str, profile: str | None) -> str | None:
    """The profile when it is this agent's own: never the person's main one, nor a shipped agent's lent to another."""

    lent = profile in (None, "", "default") or (not is_shipped_id(persona_id) and profile in shipped_profile_tokens())
    return None if lent else profile


def _persona_part(persona: AgentPersona, left_out: list[LeftOut]) -> dict[str, Any]:
    """An agent's definition, model and own files. Raises ``OSError`` for a file that does not read."""

    title, shipped = persona.display_name, is_shipped_id(persona.id)
    body = project_persona_definitions([persona.id], records={persona.id: persona}).personas.get(persona.id)
    if body is None:
        raise FileNotFoundError("definition")
    if (clean := blanked(body, own_record=True)) != body:
        left_out.append(LeftOut(title, "definition", "key_blanked"))
    part: dict[str, Any] = {"persona_id": persona.id, "name": title, "definition": clean, "model": {}, "files": {}}
    binding = resolve_persona_profile(persona)
    if _own_profile(persona.id, binding.hermes_profile) is None:
        return part
    home = binding.profile_home
    if home is None:
        raise FileNotFoundError("profile")
    part["model"] = _carried_model_config(home)
    for name in _PROFILE_FILES:
        path = home / name
        if (shipped and name == "SOUL.md") or not path.exists():
            continue  # a shipped agent speaks with the build's own
        text = path.read_text(encoding="utf-8", errors="replace")
        if (clean := blanked(text)) != text:
            left_out.append(LeftOut(title, name, "key_blanked"))
        part["files"][name] = {"text": clean}
    for slug, folder in _profile_skills(home):
        part["files"].update({f"skills/{slug}/{name}": entry for name, entry in _skill_files(folder, title, left_out).items()})
    return part


def _portrait(body: Mapping[str, Any], persona: AgentPersona, title: str, left_out: list[LeftOut]) -> dict[str, Any]:
    chosen = (body.get("character_assignment") or {}).get("portrait") or {}
    if chosen.get("mode") != "custom":
        return {}
    home = resolve_persona_profile(persona).profile_home
    name = f"assets/portraits/{str(chosen.get('handle')).removeprefix('sha256:')}.png"
    try:
        if home is not None and chosen.get("profile") == persona.hermes_profile:
            return {name: _packed_bytes((home / name).read_bytes())}
    except OSError:
        pass
    left_out.append(LeftOut(title, "portrait", "unreadable"))
    return {}


def _plain(record: Any) -> dict[str, Any]:
    """A stored record as it is packed: without the revision and dates a rewrite of the same content moves."""
    return {key: value for key, value in to_jsonable(record).items() if key not in SYNC_HASH_EXCLUDE}


def _document(family: Any, token: str, title: str, left_out: list[LeftOut]) -> str | None:
    scan = document_publish_scan(family, {token})
    if scan.refused:
        raise ValueError(f"{family.noun} refused")
    if not scan.artifacts:
        return None
    text = scan.artifacts[0].read_bytes().decode("utf-8")
    if key_line(text) is not None:
        left_out.append(LeftOut(title, family.noun, "secret_file"))
        return None
    return text


def _workspace_part(here: _Here, key: str, left_out: list[LeftOut]) -> dict[str, Any]:
    space, store = here.workspaces[key], OfficeStore()
    realm = here.realms.get(space.realm_id) or here.realms[DEFAULT_REALM_ID]
    level = _document(LEVEL_FAMILY, roots.safe_path_token(key), space.name, left_out)
    named = validate_document(LEVEL_FAMILY, level.encode()).get("map") if level else None
    token = roots.safe_path_token(named) if isinstance(named, str) and named.strip() else None
    chart = _document(MAP_FAMILY, token, space.name, left_out) if token else None
    record = _plain(space)
    return {
        "kind": "workspace", "workspace_id": key, "realm": {"id": realm.id, "name": realm.name},
        "record": {name: record.get(name) for name in ("name", "agent_ids", "default_blueprint_id", "isolation",
                                                      "max_concurrent_lanes", "archived", "skills")},
        "folders": store.get_surface(key).folders if store.surface_exists(key) else None,
        "desks": [_plain(desk) for desk in here.desks.get(key, ()) if not desk.persona_instance_id],
        "level": level, "maps": {token: chart} if chart else {}}


def _seat(here: _Here, row: Any, left_out: list[LeftOut]) -> dict[str, Any]:
    desk = next((desk for desk in here.desks.get(row.workspace_id, ()) if desk.persona_instance_id == row.id), None)
    chart = FlowGraphStore().current(graph_id_for_owner(row.id))
    graph = project_flow_graph(chart) if chart else None
    seat = {"row": project_persona_instance(row, settings_travel=True), "desk": _plain(desk) if desk else None, "graph": graph,
            "own_name": bool(row.display_name_custom), "adopted_from_global": row.adopted_from_global}
    if (clean := blanked(seat, own_record=True)) != seat:
        left_out.append(LeftOut(row.display_name, "seat", "key_blanked"))
    return clean | {"default_chat": row.default_chat_session_id}


def _pack(here: _Here) -> tuple[dict[str, dict[str, Any]], list[LeftOut]]:
    """``key -> its document`` of everything of the local realms, and what is not in it."""

    found: dict[str, dict[str, Any]] = {}
    left_out: list[LeftOut] = []
    parts: dict[str, dict[str, Any] | None] = {}
    for persona in here.personas.values():
        try:
            parts[persona.id] = _persona_part(persona, left_out)
        except OSError as exc:
            parts[persona.id] = None
            left_out.append(LeftOut(persona.display_name, Path(str(exc.filename or exc)).name, "unreadable"))
    seated = {row.persona_id for row in here.instances.values() if here.is_local(row)}
    for row in here.instances.values():
        if not here.is_local(row):
            continue
        part = parts.get(row.persona_id)
        if InstanceKind.of(row.id, row.persona_id) is not InstanceKind.PLACED or row.persona_id not in parts:
            left_out.append(LeftOut(row.display_name, "seat", "withheld"))
        elif part is not None:
            with _reading("flow_graphs"):
                seat = _seat(here, row, left_out)
            files = part["files"] | _portrait(seat["row"], here.personas[row.persona_id], row.display_name, left_out)
            found[f"agent:{row.id}"] = {"kind": "agent", **part, "files": files, "seat": seat}
    for persona_id, part in parts.items():
        if part is not None and persona_id not in seated:
            found[f"agent:template:{persona_id}"] = {"kind": "agent", **part, "seat": None}
    for key in here.workspaces:
        with _reading("workspaces"):
            found[f"workspace:{key}"] = _workspace_part(here, key, left_out)
    with _reading("skills"):
        for slug, folder in iter_skill_packages(get_shared_skills_dir()):
            if slug in HARNESS_SKILLS:
                continue
            try:
                found[f"skill:{slug}"] = {"kind": "skill", "name": slug, "files": _skill_files(folder, slug, left_out)}
            except OSError as exc:
                left_out.append(LeftOut(slug, Path(str(exc.filename or "")).name, "unreadable"))
    return found, left_out


def _title(document: Mapping[str, Any]) -> str:
    if document["kind"] == "workspace":
        return str(document["record"]["name"])[:300]
    seat = document.get("seat")
    return str((seat["row"].get("display_name") if seat else None) or document["name"])[:300]


def pack_agents() -> Packed:
    """Every agent, workspace and own skill of this phone's local realms. A server's realm comes back from its server."""

    found, left_out = _pack(_read_here())
    return Packed([PackedFile(key, document["kind"], _title(document), _bytes(document))
                   for key, document in sorted(found.items())], left_out)


# ── what was deleted ──


def _archived(folder: Path, pattern: str) -> list[Path]:
    """The matching paths, oldest first; ``glob`` alone answers a folder that does not read with nothing."""

    try:
        batches = sorted(folder.iterdir())
    except FileNotFoundError:
        return []
    ending, _, inner = pattern.partition("/")
    found: list[Path] = []
    for batch in batches:
        if batch.name.endswith(ending) and batch.is_dir():
            next(batch.iterdir(), None)
            found += sorted(batch.glob(inner))
    return found


def _deleted_skills() -> set[str]:
    """The shared skills whose last change an agent or a person made with the skills tool was its delete, as upstream's
    ledger in each profile's home names it. A ledger that does not read names none, so the copy keeps its file."""

    root, last = get_shared_skills_dir().resolve(), {}
    for home in [get_default_hermes_root(), *map(get_profile_dir, list_profile_names())]:
        try:
            lines = (Path(home) / "skills" / ".curator_ledger.jsonl").read_text(encoding="utf-8-sig").split("\n")
        except (OSError, UnicodeError):
            continue
        for line in lines:
            try:
                row = json.loads(line)
                deleted, at = row["action"] in ("delete", "archive", "purge"), str(row["ts"])
                folders = {Path(item["path"]).parent.resolve() for item in (*row["before"], *row["after"])
                           if Path(item["path"]).name == "SKILL.md"}
            except (ValueError, KeyError, TypeError):
                continue
            for slug in (folder.relative_to(root).as_posix() for folder in folders if folder.is_relative_to(root)):
                last[slug] = max(last.get(slug, ("", False)), (at, deleted))
    # MUTATION: answer every slug and test_a_deleted_agent_stays_deleted lets a skill go that was only edited.
    return {slug for slug, (_at, deleted) in last.items() if deleted}


def _deletions(here: _Here) -> set[str]:
    """The keys a person or an agent deleted, by the record the delete wrote, less those that are here again."""

    gone: set[str] = set()
    with _reading("agents"):
        for row in _archived(persona_instances_archive_dir(), "_retire/*.json"):
            # MUTATION: count these too and test_a_deleted_agent_stays_deleted names the realm's removal.
            if not row.parent.name.endswith(REPLICA_RETIRE_BATCH_SUFFIX) and row.stem not in here.instances:
                gone.add(f"agent:{row.stem}")
        for receipt in _archived(roots.store_root() / "agents_archive", "_delete/*/delete-receipt.json"):
            persona_id = json.loads(receipt.read_text(encoding="utf-8"))["persona_id"]
            if persona_id not in here.personas:
                gone.add(f"agent:template:{persona_id}")
    for realm in here.realms.values():
        gone |= {f"workspace:{key}" for key in realm.deleted_workspace_ids or () if key not in here.workspaces}
    with _reading("skills"):
        live = {slug for slug, _folder in iter_skill_packages(get_shared_skills_dir())}
        gone |= {f"skill:{slug}" for slug in _deleted_skills() - live}
    return gone


def deleted_agents() -> set[str]:
    """The keys a copy may let go: what was deleted here on purpose, and what is now kept under another key or by a
    server (an agent that got its first seat, a workspace or skill that moved into a server's realm)."""

    here = _read_here()
    gone = _deletions(here)
    for row in here.instances.values():
        gone.add(f"agent:template:{row.persona_id}" if here.is_local(row) else f"agent:{row.id}")
    gone |= {f"workspace:{key}" for key in here.server_workspaces}
    with _reading("skills"):
        live = {slug for slug, _folder in iter_skill_packages(get_shared_skills_dir())}
        for realm in RealmStore().list_all(include_archived=True):
            if realm.server_id:
                gone |= {f"skill:{own.removeprefix('local/')}" for own in own_skill_copies(realm.id)
                         if own.removeprefix("local/") not in live}
    return gone


# ── taking back ──


@dataclass(slots=True)
class _Journal:
    """``begun``: the files a run is taking back; ``beside``: the ids it made for a copy beside, by key and content."""

    begun: dict[str, str]
    beside: dict[str, dict[str, str]]

    @staticmethod
    def _path() -> Path:
        return Path(get_default_hermes_root()) / "backups" / "taken_back.json"

    @classmethod
    def read(cls) -> _Journal:
        with _reading("journal"):
            try:
                said = json.loads(cls._path().read_text(encoding="utf-8"))
            except FileNotFoundError:
                return cls({}, {})
            return cls(dict(said["begun"]), dict(said["beside"]))

    def save(self) -> None:
        from utils import atomic_json_write

        self._path().parent.mkdir(parents=True, exist_ok=True)
        atomic_json_write(self._path(), {"begun": self.begun, "beside": self.beside}, sort_keys=True)


def _checked_document(key: str, data: bytes) -> dict[str, Any]:
    """The document of *key*, its shape and every id and path in it checked, or :class:`_Damaged`."""

    try:
        document = json.loads(data)
        kind, _, name = key.partition(":")
        if document["format"] != FORMAT or document["kind"] != kind:
            raise _Damaged("kind")
        _CHECKS[kind](name, document)
        _title(document)
        return document
    except _Damaged:
        raise
    except Exception as exc:  # any shape a hostile or broken file can have
        raise _Damaged(type(exc).__name__) from exc


def _need(right: Any) -> None:
    if not right:
        raise _Damaged("content")


def _check_files(files: Mapping[str, Any], allowed: Callable[[str], bool]) -> None:
    for name, entry in files.items():
        # MUTATION: drop ``path_refusal`` and test_a_hostile_file_writes_nothing's skill writes beside its folder.
        _need(allowed(name) and path_refusal(name) is None and not any(part.startswith(".") for part in name.split("/")))
        _data(entry)


def _data(entry: Mapping[str, Any]) -> bytes:
    return entry["text"].encode() if "text" in entry else base64.b64decode(entry["base64"], validate=True)


def _agent_file(name: str) -> bool:
    if name.startswith("skills/"):
        return name.count("/") >= 2
    return name in _PROFILE_FILES or _PORTRAIT.fullmatch(name) is not None


def _check_agent(name: str, document: dict[str, Any]) -> None:
    persona_id, body, seat = document["persona_id"], document["definition"], document["seat"]
    _need(_PERSONA.fullmatch(persona_id) and isinstance(document["name"], str) and isinstance(document["model"], dict))
    _need((body.get("origin") == "eternia") == is_shipped_id(persona_id))
    if not is_shipped_id(persona_id):
        _need(persona_def_admission_refusal(persona_id, body) is None)
        profile = body.get("hermes_profile")
        _need(profile is None or re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", profile))
        from_jsonable(AgentPersona, {"id": persona_id, **body})
    _check_files(document["files"], _agent_file)
    for part, entry in document["files"].items():
        if found := _PORTRAIT.fullmatch(part):
            portrait_png(base64.b64encode(_data(entry)).decode("ascii"))
            _need(sha256(_data(entry)).hexdigest() == found[1])
    if seat is None:
        _need(name == f"template:{persona_id}")
        return
    # MUTATION: drop the refusal and test_a_hostile_file_writes_nothing's bad id makes an agent.
    _need(seat["row"]["id"] == name and seat["row"]["persona_id"] == persona_id
          and refuse_persona_instance(name, seat["row"], settings_travel=True) is None)
    if seat["desk"] is not None:
        _need(refuse_entity(name, payload=seat["desk"]) is None)
        from_jsonable(OfficeActor, seat["desk"])
    if seat["graph"] is not None:
        parse_flow_graph_doc(seat["graph"])


def _check_workspace(name: str, document: dict[str, Any]) -> None:
    record, realm = document["record"], document["realm"]
    _need(name == document["workspace_id"] == safe_id(name) == roots.safe_path_token(name))
    _need(realm["id"] == safe_id(realm["id"]) == roots.safe_path_token(realm["id"]) and realm["name"].strip())
    _need(isinstance(record["name"], str) and record["name"].strip() and record["isolation"] in ("soft", "hard"))
    _need(all(isinstance(item, str) for item in [*record["agent_ids"], *record["skills"], *(document["folders"] or ())]))
    for desk in document["desks"]:
        _need(refuse_entity(name, payload=desk) is None and not desk.get("persona_instance_id")
              and desk["actor_key"] == safe_id(desk["actor_key"]))
        from_jsonable(OfficeActor, desk)
    if document["level"] is not None:
        validate_document(LEVEL_FAMILY, document["level"].encode())
    for token, text in document["maps"].items():
        _need(token == roots.safe_path_token(token))
        validate_document(MAP_FAMILY, text.encode())


def _check_skill(name: str, document: dict[str, Any]) -> None:
    _need(name == document["name"] and _SKILL.fullmatch(name) and name not in HARNESS_SKILLS and path_refusal(name) is None)
    _need("SKILL.md" in document["files"])
    _check_files(document["files"], lambda _name: True)


_CHECKS = {"agent": _check_agent, "workspace": _check_workspace, "skill": _check_skill}


def _write_absent(home: Path, name: str, entry: Mapping[str, Any]) -> None:
    from utils import atomic_write_bytes

    target = home / name
    if target.exists() or target.is_symlink() or not target.resolve().is_relative_to(home.resolve()):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(target, _data(entry))
    if entry.get("runs") is True:
        target.chmod(target.stat().st_mode | 0o100)


def _carried(model: Mapping[str, Any]) -> dict[str, Any]:
    """The model choice through the allowlist a copy of an agent goes through: no key, no other setting."""

    with tempfile.TemporaryDirectory(prefix="phone-copy-") as folder:
        (Path(folder) / "config.yaml").write_text(yaml_io.dump(dict(model)), encoding="utf-8")
        return _carried_model_config(Path(folder))


def _make_persona(document: Mapping[str, Any], persona_id: str, profile: str | None, name: str) -> None:
    """The agent's profile, then its record; only what is not here is written."""

    origin, body, files = document["persona_id"], document["definition"], document["files"]
    if shipped := persona_id == origin and is_shipped_id(origin):
        place_if_missing(origin, dry_run=False)
        profile = AgentStore().get(origin).hermes_profile
    made = agent_path(persona_id).is_file()
    source = AgentStore().get(origin) if is_shipped_id(origin) else None
    if own := _own_profile(persona_id, profile):
        home = Path(get_profile_dir(own))
        if not home.exists():
            soul = files.get("SOUL.md")
            create_agent_profile(own, owner="phone-copy", config=_carried(document["model"]),
                                 soul=_data(soul).decode() if soul else shipped_soul_for_turn(source) if source else None)
        for part, entry in files.items():
            _write_absent(home, part, entry)
        if not shipped:
            _write_absent(home, AGENT_OWNER_FILE, {"text": "phone-copy"})
    if made or shipped:
        return
    if source is not None:
        AgentStore().save(replace(source, id=persona_id, display_name=name, hermes_profile=profile, origin=None,
                                  bundled_version=None, based_on={"id": origin, "name": source.display_name}))
        return
    body = {**body, "display_name": name, "hermes_profile": profile}
    known = AgentPersona.__dataclass_fields__
    AgentStore().save(from_jsonable(AgentPersona, {"id": persona_id, **{k: v for k, v in body.items() if k in known}}))
    # The same person's own agent on their other device: its settings come with it.
    adopt_persona_def(persona_id, body, realm_id=DEFAULT_REALM_ID, settings_travel=True)


def _workspace_for(key: Any, here: _Here) -> Any:
    """The local workspace an agent goes to. A server's is never one: what is in it goes to other people."""

    # MUTATION: look the id up in every workspace and test_a_hostile_file_writes_nothing seats it in the server's.
    if key in here.workspaces:
        return here.workspaces[key]
    try:
        space = WorkspaceStore().get(str(safe_id(key)))
        if RealmStore().get(space.realm_id).server_id is None:
            return space
    except (NotFound, OSError):
        pass
    return here.workspaces[DEFAULT_WORKSPACE_ID]


def _seat_again(seat: Mapping[str, Any], instance_id: str, persona_id: str, profile: str | None, name: str,
                here: _Here, *, as_it_was: bool) -> None:
    store, office = PersonaInstanceStore(), OfficeStore()
    space = _workspace_for(seat["row"].get("workspace_id"), here)
    if seat["desk"] is not None and not office.actor_exists(space.id, instance_id):
        office.ensure_surface(space.id, created_by="phone_copy")
        desk = json.loads(json.dumps(seat["desk"]))
        old = desk["actor_key"]
        desk.update(actor_key=instance_id, persona_instance_id=instance_id, persona_id=persona_id, workspace_id=space.id)
        for item in desk["items"]:
            item["persona_id"] = persona_id
            item["item_id"] = item["item_id"].replace(old, instance_id)
            if item.get("display_name"):
                item["display_name"] = name
        office.adopt_remote_actor(from_jsonable(OfficeActor, desk), updated_by="phone_copy")
    if not persona_instance_path(instance_id).exists():
        row = {key: value for key, value in seat["row"].items() if key != "steered_by"}
        row.update(id=instance_id, persona_id=persona_id, workspace_id=space.id, realm_id=space.realm_id, display_name=name)
        if ((row.get("character_assignment") or {}).get("portrait") or {}).get("mode") == "custom" and profile:
            row = json.loads(json.dumps(row))
            row["character_assignment"]["portrait"]["profile"] = profile
        replicate_instance(store, row, realm_id=space.realm_id, settings_travel=True)
    kept = {"display_name_custom": seat["own_name"] is True, "adopted_from_global": seat["adopted_from_global"]}
    store.patch_fields(instance_id, **{key: value for key, value in kept.items() if value})
    if as_it_was and seat["graph"] is not None:
        chart = parse_flow_graph_doc(seat["graph"])
        if chart.graph_id == graph_id_for_owner(instance_id) and FlowGraphStore().current(chart.graph_id) is None:
            FlowGraphStore().set_doc(chart, requested_by="phone-copy")


def _make_workspace(document: Mapping[str, Any], key: str, name: str, here: _Here) -> None:
    """The workspace, called *name*; with no name it was here before, and gets only the parts it lacks."""

    store, office, record = WorkspaceStore(), OfficeStore(), document["record"]
    if name:
        realm_id = document["realm"]["id"]
        try:
            if RealmStore().get(realm_id).server_id is not None:
                realm_id = DEFAULT_REALM_ID
        except NotFound:
            RealmStore().create(name=document["realm"]["name"], realm_id=realm_id)
        try:
            space = store.get(key)
        except NotFound:
            space = store.create(name=name, workspace_id=key, realm_id=realm_id)
        store.save(replace(space, **{field: record[field] for field in (
            "agent_ids", "default_blueprint_id", "isolation", "max_concurrent_lanes", "skills")}, archived=record["archived"] is True))
    if document["folders"] is not None and not office.surface_exists(key):
        office.adopt_remote_surface(OfficeSurface(workspace_id=key, folders=list(document["folders"])), updated_by="phone_copy")
    for desk in document["desks"]:
        if office.surface_exists(key) and not office.actor_exists(key, desk["actor_key"]):
            office.adopt_remote_actor(from_jsonable(OfficeActor, {**desk, "workspace_id": key}), updated_by="phone_copy")
    level = document["level"]
    if level is not None and key != document["workspace_id"]:
        level = level.replace(json.dumps(f"ws-{document['workspace_id']}"), json.dumps(f"ws-{key}"))
    documents = [(LEVEL_FAMILY, roots.safe_path_token(key), level), *((MAP_FAMILY, *item) for item in document["maps"].items())]
    for family, token, text in documents:
        if text is not None and not family.document_path(token).exists():
            DocumentStore(family).write(token, text.encode())


def _make_skill(document: Mapping[str, Any], slug: str) -> None:
    root = get_shared_skills_dir()
    if (root / slug).exists():
        return
    (root / slug).parent.mkdir(parents=True, exist_ok=True)
    # Whole or not at all: a skill half written would load as one.
    with tempfile.TemporaryDirectory(prefix=".phone-copy-", dir=root) as folder:
        stage = Path(folder) / "skill"
        for name, entry in document["files"].items():
            if name == "SKILL.md" and slug != document["name"]:
                text = _data(entry).decode()
                entry = {"text": re.sub(r"(?m)^name:.*$", f"name: {slug.rpartition('/')[2]}", text, count=1)}
            _write_absent(stage, name, entry)
        shutil.move(str(stage), str(root / slug))


def _comparable(document: Mapping[str, Any]) -> dict[str, Any]:
    """What two files of one key must share to be the same agent, workspace or skill."""

    same = json.loads(json.dumps({key: value for key, value in document.items() if key != "format"}))
    if seat := same.get("seat"):
        seat.pop("default_chat")
        for part in (seat["row"], seat["desk"] or {}):
            for name in _PLACE_FIELDS:
                part.pop(name, None)
    return same


def _persona_of(document: Mapping[str, Any]) -> dict[str, Any]:
    part = {key: document[key] for key in ("definition", "model", "files")}
    return part | {"files": {name: entry for name, entry in part["files"].items() if not _PORTRAIT.fullmatch(name)}}


class _TakingBack:
    def __init__(self, beside: Collection[str]) -> None:
        self.beside = set(beside)
        self.here = _read_here()
        self.packed = _pack(self.here)[0]
        self.deleted = _deletions(self.here)
        self.journal = _Journal.read()
        self.seated: list[tuple[str, Mapping[str, Any]]] = []
        self.done: list[str] = []
        self.made: dict[str, Mapping[str, Any]] = {}

    def take(self, key: str, data: bytes) -> TakenBack:
        try:
            document = _checked_document(key, data)
        except _Damaged:
            return TakenBack(key, key.partition(":")[2][:300], "damaged")
        return TakenBack(key, _title(document), self._take(key, document, sha256(data).hexdigest()))

    def _take(self, key: str, document: Mapping[str, Any], content: str) -> str:
        persona = document.get("persona_id")
        if self.journal.begun.get(key) != content:
            here = self.packed.get(key)
            if here is not None and _comparable(here) == _comparable(document):
                return "already_here"
            # MUTATION: skip this and test_a_deleted_agent_stays_deleted sees it come back.
            if key in self.deleted or f"agent:template:{persona}" in self.deleted:
                return "deleted_here"
            if key.startswith("workspace:") and here is not None and key not in self.beside:
                _make_workspace(document, document["workspace_id"], "", self.here)
                now = _workspace_part(self.here, document["workspace_id"], [])
                self.packed[key] = now
                return "restored" if _comparable(now) == _comparable(document) else "differs_here"
            if self._taken(key, document):
                return self._beside(key, document, content) if key in self.beside else "differs_here"
            self.journal.begun[key] = content
            self.journal.save()
        self._make(document, self._as_it_was(document))
        self.done.append(key)
        if persona and not is_shipped_id(persona):
            self.made[persona] = document
        # A shipped agent was here before its seat: a memory of its own that it has here stays, and is said.
        if persona and is_shipped_id(persona) and self._keeps_other_words(document):
            return "differs_here"
        return "restored"

    def _taken(self, key: str, document: Mapping[str, Any]) -> bool:
        """Whether what is here has the id, the agent or the profile of the file and is not the same."""

        if document["kind"] == "workspace":
            return key in self.packed or document["workspace_id"] in self.here.server_workspaces
        if document["kind"] == "skill":
            return (get_shared_skills_dir() / document["name"]).exists()
        if key in self.packed or (document["seat"] and document["seat"]["row"]["id"] in self.here.instances):
            return True
        persona_id = document["persona_id"]
        if is_shipped_id(persona_id):
            return False
        if (here := self._persona_here(persona_id)) is not None:
            return _persona_of(here) != _persona_of(document)
        profile = _own_profile(persona_id, document["definition"].get("hermes_profile"))
        return persona_id in self.here.personas or bool(profile and Path(get_profile_dir(profile)).exists())

    def _persona_here(self, persona_id: str) -> Mapping[str, Any] | None:
        # MUTATION: drop ``made`` and test_a_new_phone_gets_its_agents_back calls the agent's second seat different.
        return self.made.get(persona_id) or next((item for item in self.packed.values() if item.get("persona_id") == persona_id), None)

    def _keeps_other_words(self, document: Mapping[str, Any]) -> bool:
        here = self._persona_here(document["persona_id"])
        return here is not None and any(
            here["files"].get(name, entry) != entry for name, entry in document["files"].items())

    def _as_it_was(self, document: Mapping[str, Any]) -> dict[str, str]:
        if document["kind"] == "agent":
            seat = document["seat"]
            return {"persona": document["persona_id"], "profile": document["definition"].get("hermes_profile") or "",
                    "name": document["name"], "instance": seat["row"]["id"] if seat else "",
                    "seat_name": _title(document)}
        name = document["workspace_id"] if document["kind"] == "workspace" else document["name"]
        return {"id": name, "name": _title(document) if document["kind"] == "workspace" else name}

    def _beside(self, key: str, document: Mapping[str, Any], content: str) -> str:
        """A copy under ids of its own. They are made from the file's content and noted before anything is written, so
        the same file asked for again finds what it made."""

        # MUTATION: leave the note out and test_a_copy_beside_is_made_once makes a second one.
        if (made := self.journal.beside.get(f"{key}@{content}")) is None:
            made = self._new_ids(document, sha256(f"{key}@{content}".encode()).hexdigest())
            self.journal.beside[f"{key}@{content}"] = made
            self.journal.begun[f"{key}@beside"] = content
            self.journal.save()
        elif self.journal.begun.get(f"{key}@beside") != content:
            return "beside"
        self._make(document, made)
        self.done.append(f"{key}@beside")
        return "beside"

    def _new_ids(self, document: Mapping[str, Any], digest: str) -> dict[str, str]:
        if document["kind"] == "skill":
            return {"id": f"{document['name'][:90]}-{digest[:6]}", "name": document["name"]}
        if document["kind"] == "workspace":
            return {"id": f"{document['workspace_id'][:100]}_{digest[:6]}", "name": f"{_title(document)[:100]} (copy)"}
        name = f"{document['name'][:100]} (copy)"
        if name_is_taken(name):
            name = f"{document['name'][:100]} (copy {digest[:4]})"
        seat, instance = document["seat"], ""
        if seat:
            old = instance = seat["row"]["id"]
            if old in self.here.instances:
                instance = f"{re.sub(r'_agent_[^_]*$', '', old)}_agent_{digest[:8]}"
        return {"persona": f"agent_{digest[:24]}", "profile": f"agent-{digest[:24]}", "name": name, "instance": instance,
                "seat_name": name}

    def _make(self, document: Mapping[str, Any], ids: Mapping[str, str]) -> None:
        if document["kind"] == "skill":
            _make_skill(document, ids["id"])
        elif document["kind"] == "workspace":
            _make_workspace(document, ids["id"], ids["name"], self.here)
        else:
            _make_persona(document, ids["persona"], ids["profile"] or None, ids["name"])
            if seat := document["seat"]:
                _seat_again(seat, ids["instance"], ids["persona"], ids["profile"] or None, ids["seat_name"], self.here,
                            as_it_was=ids["instance"] == seat["row"]["id"])
                self.seated.append((ids["instance"], seat["row"]))

    def finish(self) -> None:
        """Who steers whom, once every agent is here, and the end of the journal's entries."""

        for instance_id, row in self.seated:
            if parents := [str(parent) for parent in row.get("steered_by") or ()]:
                apply_replicated_steering(PersonaInstanceStore(), instance_id, parents, realm_id=DEFAULT_REALM_ID)
        if self.done:
            for key in self.done:
                self.journal.begun.pop(key, None)
            self.journal.save()


_ORDER = {"skill": 0, "workspace": 1, "agent": 2}


def take_back_agents(files: Mapping[str, bytes], *, beside: Collection[str] = ()) -> list[TakenBack]:
    """Puts back what *files* (key to packed bytes) holds and this phone lacks. What is here stays as it is; for a key
    in *beside* that differs from it a copy is made next to it. Called again after a stop it finishes, with no doubles."""

    with realm_write_lock():
        taking = _TakingBack(beside)
        answers = [taking.take(key, files[key]) for key in sorted(
            files, key=lambda key: (_ORDER.get(key.partition(":")[0], 3), key))]
        taking.finish()
    return answers


def default_chats(files: Mapping[str, bytes]) -> dict[str, str]:
    """``agent instance id -> its current chat`` as the packed agents name them, to bind once the chats are here."""

    chats: dict[str, str] = {}
    for key, data in files.items():
        if key.startswith("agent:"):
            try:
                seat = _checked_document(key, data)["seat"]
            except _Damaged:
                continue
            if seat and isinstance(seat["default_chat"], str) and seat["default_chat"]:
                chats[seat["row"]["id"]] = seat["default_chat"]
    return chats
