"""Provision the private identity of an explicitly authored agent."""

from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hermes_cli.profiles import get_profile_dir
from hermes_constants import get_hermes_home

from agent_runtime.vocabulary import yaml_io
from agent_runtime.agents.locations import agent_path
from agent_runtime.agents.create.agent_profile_create import OWNER_FILE, create_agent_profile
from agent_runtime.agents.create.bundled_agents import shipped_soul_for_turn
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.vocabulary import NotFound
from agent_runtime.store import agent_create_lock, agent_record_write_lock
from agent_runtime.vocabulary import AgentPersona, PersonaInstance, PROFILE_PERSONA_PREFIX, apply_instance_model_overrides, is_profile_persona
from agent_runtime.chats import PersonaChatPersistenceError
from agent_runtime.vocabulary import MODEL_SELECTION_KEYS, is_secret_field_name
from agent_runtime.store import WorkspaceStore
from agent_runtime.agents.identity.agent_store import AgentStore
from agent_runtime.realm_kit import content_refusal, payload_refusal
from agent_runtime.agents.identity.persona_assignments.chat_binding import assert_bindable
from agent_runtime.agents.identity.persona_assignments.errors import RetiredPersonaInstanceError
from agent_runtime.agents.identity.persona_assignments.identity import persona_chat_session_id_for, persona_instance_id_for_placement

if TYPE_CHECKING:
    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

__layer__ = "stores"

_OWNER_FILE = OWNER_FILE


def _text_from(path: Path | None, roots: tuple[Path, ...]) -> str | None:
    if path is None:
        return None
    resolved = path.resolve()
    if resolved.suffix.lower() not in {".md", ".txt"}:
        return None
    if not any(resolved.is_relative_to(root.resolve()) for root in roots):
        return None
    if not resolved.is_file():
        return None
    data = resolved.read_bytes()
    if content_refusal(data) is not None:
        raise ValueError("A source prompt contains a credential-shaped assignment.")
    return data.decode("utf-8")


#: The source's ``model:`` keys a copy carries: which model, through which provider
#: and endpoint, spoken how. Never ``api_key`` (nor ``api``, which the runtime also
#: reads as a key): the copy's turns borrow the head's sign-in, as the source's do.
_CARRIED_MODEL_KEYS = MODEL_SELECTION_KEYS
#: The fields of a named custom endpoint (``providers.<key>`` or a legacy
#: ``custom_providers`` item) a copy carries. An allowlist: ``api_key``,
#: ``key_env``, ``key_cmd``, ``extra_headers`` and ``extra_body`` can hold or fetch
#: a credential and stay with the source.
_CARRIED_ENDPOINT_KEYS = (
    "name", "api", "url", "base_url", "api_mode", "transport",
    "model", "default_model", "models", "context_length",
)


def _without_credential_names(value: Any) -> Any:
    """``value`` without any nested field (inside ``models``, say) the one key rule
    (``redaction.is_secret_field_name``) names a secret; a secret VALUE under another name is
    :func:`_credential_free`'s second step."""

    if isinstance(value, dict):
        return {
            key: _without_credential_names(item) for key, item in value.items() if not is_secret_field_name(key)
        }
    if isinstance(value, list):
        return [_without_credential_names(item) for item in value]
    return value


def _credential_free(fields: dict[str, Any]) -> dict[str, Any]:
    """Drop credential-named nested fields, then each field whose value still
    carries a secret-shaped assignment.

    Realm portability is not this test: a copy stays on this machine, and a raw
    profile ``config.yaml`` never publishes (``realm_sync.persona_artifacts``).
    """

    fields = {key: _without_credential_names(value) for key, value in fields.items()}
    return {key: value for key, value in fields.items() if payload_refusal({key: value}, check_portability=False) is None}


def _named_endpoint(config: dict[str, Any], provider: str) -> dict[str, Any]:
    """The source's own ``custom:<name>`` endpoint entry, credential fields left out."""

    from hermes_cli.providers import custom_provider_aliases

    wanted = provider.strip().lower()
    providers = config.get("providers")
    for key, entry in (providers.items() if isinstance(providers, dict) else ()):
        if isinstance(entry, dict) and wanted in custom_provider_aliases(str(entry.get("name") or key), str(key)):
            carried = _credential_free({k: entry[k] for k in _CARRIED_ENDPOINT_KEYS if k in entry})
            return {"providers": {key: carried}} if carried else {}
    legacy = config.get("custom_providers")
    for entry in legacy if isinstance(legacy, list) else ():
        if isinstance(entry, dict) and wanted in custom_provider_aliases(
            str(entry.get("name") or ""), str(entry.get("provider_key") or ""),
        ):
            carried = _credential_free({k: entry[k] for k in _CARRIED_ENDPOINT_KEYS if k in entry})
            return {"custom_providers": [carried]} if carried else {}
    return {}


def _carried_model_config(home: Path) -> dict[str, Any]:
    """The ``config.yaml`` a copy of the agent at ``home`` starts from.

    It answers through the same model and endpoint as its source (row
    ``RT-AGENT-COPY-DROPS-ITS-SOURCES-MODEL-ENDPOINT``), and carries no
    credential value and no other setting the copy owns.
    """

    path = home / "config.yaml"
    if path.is_symlink() or not path.is_file():
        return {}
    config = yaml_io.load(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        return {}
    model = config.get("model")
    if isinstance(model, str):
        model = {"default": model}
    if not isinstance(model, dict):
        return {}
    carried = _credential_free({
        key: value for key in _CARRIED_MODEL_KEYS if isinstance((value := model.get(key)), str)
    })
    if not carried:
        return {}
    provider = carried.get("provider", "")
    endpoint = _named_endpoint(config, provider) if provider.strip().lower().startswith("custom:") else {}
    return {"model": carried, **endpoint}


def _profile_source(source_id: str) -> tuple[AgentPersona | None, Path]:
    source = next((person for person in ensure_persisted_personas() if person.id == source_id), None)
    profile = source.hermes_profile if source else None
    if source is None and is_profile_persona(source_id):
        profile = source_id.removeprefix(PROFILE_PERSONA_PREFIX)
    return source, get_profile_dir(profile) if profile else get_hermes_home()


def _copy_model_config(source_home: Path, source_instance: PersonaInstance | None) -> dict[str, Any]:
    """The copy profile's starting ``config.yaml``: its source profile's model block, under the source
    instance's model override when it has one, so the copy runs on the model the instance ran on (an
    agent's model is its profile's, owner 2026-12-20). An override onto another provider drops the
    source's endpoint, which belongs to the source's provider."""

    config = _carried_model_config(source_home)
    override = {key: getattr(source_instance, name, None)
                for key, name in (("default", "model"), ("provider", "provider"), ("api_mode", "api_mode"))}
    override = {key: value for key, value in override.items() if isinstance(value, str) and value.strip()}
    if not override:
        return config
    block = dict(config.get("model") or {})
    if override.get("provider") and override["provider"] != block.get("provider"):
        block, config = {}, {}
    block.update(override)
    return {**config, "model": block}


def _stage_profile(
    home: Path, source_home: Path, source: AgentPersona | None, owner: str, source_instance: PersonaInstance | None,
) -> None:
    # The copy's prompt is its own profile's SOUL.md: the one its source's turn reads
    # (a shipped agent's is the build's, else the source profile's SOUL.md).
    shipped = shipped_soul_for_turn(source) if source else None
    soul = shipped if shipped is not None else _text_from(source_home / "SOUL.md", (source_home,))
    # The one profile creator (``agent_profile_create``), never a hand staging.
    create_agent_profile(home.name, owner=owner, config=_copy_model_config(source_home, source_instance), soul=soul)


def _provision(
    source_id: str, persona_id: str, profile: str, display_name: str,
    source_instance: PersonaInstance | None, *, reservation_owner: str | None = None,
) -> None:
    home = get_profile_dir(profile)
    owner = source_id if source_instance is None else f"{source_id}\n{source_instance.id}"
    if reservation_owner:
        owner += f"\n{reservation_owner}"
    store = AgentStore()
    try:
        existing = store.get(persona_id)
    except NotFound:
        existing = None
    if existing is not None and reservation_owner and (not home.is_dir() or existing.display_name != display_name):
        raise ValueError("The reserved identity changed.")
    if existing is not None and existing.hermes_profile != profile:
        raise ValueError("The destination persona already has a different profile.")
    source, source_home = _profile_source(source_id)
    base = source or AgentPersona(source_id, display_name, "agent")
    base = apply_instance_model_overrides(base, source_instance)
    if existing is None:
        carried = {"skills": base.skills, **{key: getattr(source_instance, key, None)
                                            for key in ("model", "provider", "api_mode")}}
        for key, value in carried.items():
            if payload_refusal({key: value}) is not None:
                raise ValueError(f"The source agent's {key} setting is not portable.")
    if home.exists() or home.is_symlink():
        marker = home / _OWNER_FILE
        if home.is_symlink() or marker.is_symlink() or not marker.is_file() or marker.read_text(encoding="utf-8") != owner:
            raise ValueError("The destination agent profile already has a different owner.")
    else:
        _stage_profile(home, source_home, source, owner, source_instance)
    if existing is not None:
        return
    store.save(replace(
        base,
        id=persona_id,
        display_name=display_name,
        hermes_profile=profile,
        skills=list(base.skills),
        required_mcp_servers=[],
        repo_scope=None,
        repo_scope_label=None,
        readiness={},
        skills_override_issued_at=None,
        character_assignment=None,
    ))


def _archive_unbound_identity(store: PersonaInstanceStore, persona_id: str, profile: str, *,
                              reservation_owner: str | None = None) -> None:
    home = get_profile_dir(profile)
    marker = home / _OWNER_FILE
    if home.is_symlink() or marker.is_symlink() or not marker.is_file():
        raise ValueError("The agent profile has no verifiable owner.")
    if reservation_owner and not marker.read_text(encoding="utf-8").endswith(f"\n{reservation_owner}"):
        raise ValueError("The agent profile is no longer owned by this creation.")
    with agent_record_write_lock("persona", persona_id):
        scan = store.scan_all()
        if scan.unreadable or any(item.persona_id == persona_id for item in scan.instances):
            raise ValueError("The agent identity may still be referenced.")
        personas = ensure_persisted_personas()
        if any(p.id != persona_id and p.hermes_profile == profile for p in personas):
            raise ValueError("The backing profile is referenced by another persona.")
        persona_file = agent_path(persona_id)
        if persona_file.exists() and AgentStore().get(persona_id).hermes_profile != profile:
            raise ValueError("The agent persona has a different backing profile.")
        # Preserve evidence (and any files written between phases) outside the
        # active persona and profile inventories.
        archive = home.parent / ".retired-independent-agents" / uuid.uuid4().hex
        archive.mkdir(parents=True)
        retired_persona = persona_file.exists()
        if retired_persona:
            os.replace(persona_file, archive / "persona.json")
        os.replace(home, archive / "profile")
    if retired_persona:
        from agent_runtime.store import EventLog, emit_store_event

        # The failed create's record is gone: the same cue ``AgentStore.save`` gives.
        emit_store_event(EventLog(), "persona.updated", {"persona_id": persona_id, "display_name": None}, domain="store")


def archive_failed_placement_identity(
    store: PersonaInstanceStore, instance: PersonaInstance, placement_id: str, *, reservation_owner: str,
) -> None:
    digest = hashlib.sha256(f"placement:{placement_id}".encode()).hexdigest()[:24]
    persona_id, profile = f"agent_{digest}", f"agent-{digest}"
    if instance.persona_id == persona_id:
        with agent_create_lock(f"identity-{digest}"):
            _archive_unbound_identity(store, persona_id, profile, reservation_owner=reservation_owner)


def _create_digest(placement_id: str | None, workspace_id: str | None, creation_key: str | None) -> str:
    anchor = f"placement:{placement_id}" if placement_id else f"create:{workspace_id}:{creation_key or uuid.uuid4().hex}"
    return hashlib.sha256(anchor.encode()).hexdigest()[:24]


def planned_identity(placement: str, key: str) -> tuple[str, str]:
    digest = _create_digest(placement or None, None, key)
    return f"agent_{digest}", f"agent-{digest}"


def _source_instance(store: PersonaInstanceStore, source_persona_id: str, source_instance_id: str | None):
    try:
        source_instance = store.get(source_instance_id) if source_instance_id else None
    except (NotFound, FileNotFoundError) as exc:
        raise ValueError("The source agent no longer exists.") from exc
    if source_instance and source_instance.persona_id != source_persona_id:
        raise ValueError("The source agent does not belong to the requested persona.")
    return source_instance


def create_agent_template(
    store: PersonaInstanceStore,
    *,
    source_persona_id: str,
    display_name: str,
    creation_key: str,
    source_instance_id: str | None = None,
    refuse_taken_name: bool = False,
    reservation_owner: str | None = None,
) -> AgentPersona:
    """A NEW agent made with no workspace: its persona and profile only, a template.

    No instance and no chat: an instance stands in a workspace, and this create
    names none (rows ``RT-FU-A-NEW-AGENT-MADE-WITH-NO-WORKSPACE-HAS-NO-INSTANCE-UNTIL-IT-IS-PLACED``,
    ``RT-FU-CREATE-INDEPENDENT-COPY-LEAVES-AN-INSTANCE-PLACED-NOWHERE``; owner
    2026-11-21: every live agent is a placed instance). Its first New chat places
    one, as for any template (``agent_create.staff.reuse_or_place``).

    One identity per ``creation_key``: a retry of the same key returns the agent
    it already made before the name is asked, so it never meets its own name.
    """

    digest = _create_digest(None, None, creation_key)
    persona_id, profile = f"agent_{digest}", f"agent-{digest}"
    source_instance = _source_instance(store, source_persona_id, source_instance_id)
    with agent_create_lock(f"identity-{digest}"):
        try:
            made = AgentStore().get(persona_id)
        except NotFound:
            made = None
        # MUTATION: ask the name before this lookup and
        # test_a_retry_after_a_crash_before_the_receipt_answers_its_own_agent reddens
        # (the retry meets its own agent's name).
        if made is None and refuse_taken_name:
            from agent_runtime.agents.create.agent_create.outcome import AgentCreateNameTaken
            from agent_runtime.agents.create.agent_duplicate import name_is_taken

            if name_is_taken(display_name):
                raise AgentCreateNameTaken(display_name)
        _provision(source_persona_id, persona_id, profile, display_name, source_instance, reservation_owner=reservation_owner)
        return AgentStore().get(persona_id)


def create_independent_agent(
    store: PersonaInstanceStore,
    *,
    source_persona_id: str,
    display_name: str,
    placement_id: str | None = None,
    creation_key: str | None = None,
    source_instance_id: str | None = None,
    workspace_id: str | None = None,
    realm_id: str | None = None,
    client_scope: str | None = None,
    correlation_id: str | None = None,
    refuse_taken_name: bool = False,
    reservation_owner: str | None = None,
    session_id: str | None = None,
) -> PersonaInstance:
    """One identity per placement or explicit create intent, including retries.

    ``refuse_taken_name`` raises :class:`AgentCreateNameTaken` before anything is
    written when a FRESH mint would take a name an agent already has; a retry of
    the same key returns its own agent first and never meets its own name. The
    caller holds ``AGENT_NAME_LOCK`` around the call, as ``runtime.agent.create``
    does (row ``RT-INDEPENDENT-AGENT-COPY-HAS-ONE-ACTION``, seen 2026-11-19: two
    copies of Base both named "Base Agent copy")."""

    if not workspace_id:
        # An instance stands in a workspace; with none, the agent is its template only
        # (:func:`create_agent_template`). MUTATION: drop this refusal and
        # test_an_independent_agent_instance_is_never_made_in_no_workspace reddens.
        raise ValueError("An agent's instance needs a workspace; with none, make its template only.")
    if placement_id is None:
        try:
            workspace = WorkspaceStore().get(workspace_id)
        except NotFound as exc:
            raise ValueError("The destination workspace does not exist.") from exc
        if realm_id is not None and realm_id != workspace.realm_id:
            raise ValueError("The destination workspace belongs to a different realm.")
        realm_id = workspace.realm_id
    digest = _create_digest(placement_id, workspace_id, creation_key)
    persona_id = f"agent_{digest}"
    profile = f"agent-{digest}"
    placement = placement_id or f"independent_{digest[:16]}_agent_{digest[16:]}"
    source_instance = _source_instance(store, source_persona_id, source_instance_id)
    with agent_create_lock(f"identity-{digest}"):
        try:
            existing = store.get(persona_instance_id_for_placement(placement))
        except (NotFound, FileNotFoundError):
            existing = None
        if existing is not None and (reservation_owner or existing.persona_id != persona_id):
            raise ValueError("The placement already belongs to a different agent.")
        if existing is not None:
            _provision(source_persona_id, persona_id, profile, display_name, source_instance)
            return existing
        if refuse_taken_name and not (reservation_owner and agent_path(persona_id).exists()):
            from agent_runtime.agents.create.agent_create.outcome import AgentCreateNameTaken
            from agent_runtime.agents.create.agent_duplicate import name_is_taken

            if name_is_taken(display_name):
                raise AgentCreateNameTaken(display_name)
        instance_id = persona_instance_id_for_placement(placement)
        assert_bindable(
            store,
            persona_id=persona_id,
            session_id=session_id or persona_chat_session_id_for(instance_id),
            persona_instance_id=instance_id,
        )
        _provision(source_persona_id, persona_id, profile, display_name, source_instance, reservation_owner=reservation_owner)
        try:
            return store.add_instance(
                persona_id=persona_id,
                placement_id=placement,
                session_id=session_id,
                display_name=display_name,
                workspace_id=workspace_id,
                realm_id=realm_id,
                client_scope=client_scope,
                correlation_id=correlation_id,
            )
        except (OSError, ValueError, PersonaChatPersistenceError, RetiredPersonaInstanceError):
            _archive_unbound_identity(store, persona_id, profile, reservation_owner=reservation_owner)
            raise
