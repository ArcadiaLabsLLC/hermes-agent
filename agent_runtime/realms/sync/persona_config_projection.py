"""Portable persona-definition projection for realm sync.

Realm sync used to publish each bound profile's **raw** ``config.yaml`` as the
``persona_config`` artifact and overwrite the member's file wholesale on pull
(``_destination_for_sync_path`` → ``<profile_home>/config.yaml`` → generic
write loop). That made it the last blind last-write-wins lane in the sync
surface — boards and the Mission Office got a 3-way baseline merge, skills got
the guarded inbox door — and it leaked two classes of content that must never
leave a machine:

1. **The base seed.** A persona bound to ``hermes_profile: base`` published
   ``profiles/base/config.yaml``; a member's pull overwrote THEIR fork seed —
   the file every new profile on that machine is created from. The Office
   realm-sync plan §5.1
   (``docs/archive/mission_control/2026-08-22-pre-consolidation/OFFICE_LAYOUT_REALM_SYNC_PLAN_2026-07-17.md``,
   launcher repo) explicitly ruled the base seed must never sync, but the guard
   was written against the base *persona id*, so
   a persona merely *bound to* the base profile home walked straight past it.
2. **Machine/installation-shaped content.** ``mcp_servers`` commands/args/env,
   absolute Windows paths, venv/install pointers, auth-shaped values. On another
   member's machine (or any non-Windows machine) they resolve to nothing and the
   member silently inherits a dead MCP server.

The fix is not "stop publishing the config" — persona DEFINITIONS live inside
``config.yaml`` (``agent_runtime.personas.<id>``), so an Office placement or a
workspace roster would otherwise reference a persona no member can materialize.
The fix is to publish a **synthesized projection**: an explicit allowlist of
shareable persona-definition keys, pruned to the persona set this realm actually
publishes, deterministic (sorted keys, LF) so republish is a no-op, and merged
key-wise on the pull side against a never-synced baseline with the same
adopt / converge / hold vocabulary the board / office / skill lanes use.

**Which SOURCE a published body is built from** (2026-07-25 regression, fixed):
the first cut treated *presence in* ``agent_runtime.personas.<id>`` as
completeness and published the raw override alone whenever the id appeared
there. On the live machine every persona carried a ONE-key override
(``chat_lane_restore_toolsets``) next to a 24-key resolved store record, so the
published ``store/personas.yaml`` was 304 bytes of one-key bodies — and the
accounting reported no drops, nothing synthesized, nothing missing: a clean
publish. A member pulling it adopted ``chat_lane_restore_toolsets`` and nothing
else, leaving Office placements pointing at personas they could not materialize.

Every published body is now built from the RESOLVED PERSONA RECORD — what
``config.ensure_persisted_personas`` returns (``{**catalog, **stored}``, store
wins) — with the allowlisted raw override filling in only the keys a record
cannot carry (``chat_lane_restore_toolsets`` and ``skills_remove`` are not
``AgentPersona`` fields, so config is their only source). The record wins on
conflict because the record is what this machine's runtime actually runs;
publishing the config value instead would ship a definition nothing here uses.
Disagreements are ACCOUNTED (``config_shadowed_keys``), never silently resolved.

Everything in this module is pure with respect to its inputs (the raw config
mapping and the persona records are injectable) so the allowlist, the pruning,
the portability validator, and the merge decision table are unit-testable
without a git repo.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field, fields
from pathlib import Path
from collections.abc import Callable
from typing import Any

from agent_runtime.realms.sync.persona_config_local import load_raw_config, raw_persona_overrides, resolved_persona_records
from agent_runtime.vocabulary import yaml_io

from agent_runtime.agents import shipped_agent
from agent_runtime.agents import reference_body
from agent_runtime.store import LEGACY_PERSONA_TOOLSETS_KEY, MACHINE_DEFAULT_FIELDS

__layer__ = "stores"

__all__ = [
    "PERSONA_DEF_ALLOWED_KEYS",
    "PERSONA_DEF_REQUIRED_KEYS",
    "PERSONA_ID_RE",
    "PORTABLE_CONFIG_KEYS",
    "PROJECTION_KIND",
    "PROJECTION_RELATIVE_PATH",
    "PROJECTION_SCHEMA_VERSION",
    "RECORD_STRUCTURAL_FIELDS",
    "RETIRED_PERSONA_CONFIG_KEYS",
    "PersonaConfigProjection",
    "allowlist_persona_def",
    "local_persona_bodies",
    "persona_def_hash",
    "plain",
    "project_persona_definitions",
    "stored_persona_ids",
]

# --- projection contract ---------------------------------------------------

PROJECTION_KIND = "realm_persona_config"
PROJECTION_SCHEMA_VERSION = 1

#: Published relative path of the synthesized projection inside a realm subtree.
#: Deliberately NOT ``profiles/<name>/config.yaml``: an older hermes maps that
#: path to ``<profile_home>/config.yaml`` and would overwrite a member's real
#: config with this personas-only document. ``store/personas.yaml`` is an
#: unknown path to every older client (``_destination_for_sync_path`` returns
#: ``None`` → the artifact is skipped), so old members degrade to "no persona
#: definitions" instead of losing their config.
PROJECTION_RELATIVE_PATH = "store/personas.yaml"

#: The ONLY persona-definition keys that may leave this machine.
#:
#: Deliberately excluded, with the reason:
#: - ``repo_scope`` — an absolute filesystem path to a checkout that exists only
#:   here (``X:/Unreal Engine/...``). ``repo_scope_label`` carries the portable
#:   half of that intent and IS published.
#: - ``readiness`` — runtime/derived state, not authored definition.
#: - ``model_override_issued_at`` — a local write-ordering guard (supersede
#:   clock); travelling it would let a stale realm snapshot win a local race.
#: - anything unknown — new keys are opt-in, never opt-out. Unknown keys are
#:   ACCOUNTED (``PersonaConfigProjection.dropped_keys``), never silently eaten.
#: Keys a write-back never carries forward from the member's own config: ruling R2
#: (2026-10-08) refuses ``agent_runtime.personas.<id>.toolsets``, so an adopt that
#: preserved it would re-write a key the startup migration strips.
RETIRED_PERSONA_CONFIG_KEYS: frozenset[str] = frozenset({LEGACY_PERSONA_TOOLSETS_KEY})

PERSONA_DEF_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "api_mode",
        # A copy names the agent it was made from (``agent_duplicate``); it
        # travels with the copy so a member sees "Based on" too.
        "based_on",
        "character_assignment",
        "autonomy",
        "chat_lane_restore_toolsets",
        "display_name",
        "hermes_profile",
        "include_core_context_files",
        "include_profile_memory",
        "iteration_budget",
        "max_api_calls",
        "max_total_tokens",
        "max_wall_seconds",
        "model",
        "provider",
        "repo_scope_label",
        "required_mcp_servers",
        "role",
        "skills",
        "skills_remove",
        "soul_overlay_path",
        "system_prompt_path",
    }
)

#: Non-persona configuration that is safe to publish alongside the definitions.
#:
#: Deliberately EMPTY. Everything else in ``config.yaml`` today is one of:
#: machine-shaped (``mcp_servers`` commands/env, paths), account-shaped
#: (provider/model defaults, gateway credentials), install-shaped (venv/plugin
#: pointers), or a member-local preference (display/skin/logging). Adopting a
#: publisher's harness feature flags onto a member's runtime is exactly the
#: invasiveness §5.1 refused for the base seed. Kept as a named constant so
#: promoting a genuinely portable policy key later is a one-line, reviewable
#: change with a test — not a quiet widening of the projection.
PORTABLE_CONFIG_KEYS: frozenset[str] = frozenset()

#: Persona-record attributes that are structural identity/versioning rather than
#: authored definition content. Excluded from the projection AND from the drop
#: accounting: reporting ``personas.dev.id`` as a dropped key on every publish is
#: noise that buries the drops an operator must actually read.
RECORD_STRUCTURAL_FIELDS: frozenset[str] = frozenset({"id", "schema_version"})

#: Keys without which a pulled definition cannot be materialized into a usable
#: persona — an Office placement would reference a name and a role that are not
#: there. The projection cannot invent what neither source carries, so a body
#: missing one of these is ACCOUNTED (``PersonaConfigProjection.incomplete``)
#: rather than refused: refusing would brick the whole realm publish over one
#: under-declared persona. What it must never be again is SILENT.
PERSONA_DEF_REQUIRED_KEYS: frozenset[str] = frozenset({"display_name", "role"})

#: Persona ids are written back with ``atomic_roundtrip_yaml_update`` on a
#: DOTTED key path (``agent_runtime.personas.<id>``), so a ``.`` in an id would
#: silently nest a new mapping level. Also the traversal guard for an untrusted
#: remote id.
PERSONA_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")


# --- projection --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PersonaConfigProjection:
    """The synthesized, publishable persona-definition document.

    ``personas`` is the pruned + allowlisted definition map. Everything else is
    accounting, and every key that was dropped, shadowed, borrowed from config,
    or absent has a row — a publish must never again be able to ship a partial
    definition and report a clean result.

    - ``dropped_keys`` — every key the allowlist removed, from EITHER source
      (record attributes such as ``repo_scope`` / ``readiness`` included).
    - ``synthesized`` — ids whose published body came entirely from the resolved
      persona record: ``config.yaml`` contributed no key to it. (Before
      2026-07-25 this meant "the id had no raw override at all"; the record is
      now the base for every body, so the useful signal is what config added.)
    - ``config_only`` — ids with a raw override but NO resolvable record. Their
      body is the raw declaration alone; nothing else exists to build from.
    - ``config_contributed_keys`` — dotted paths whose value came from the raw
      override because the record could not carry them
      (``chat_lane_restore_toolsets``, ``skills_remove``, or a key the record
      resolved empty).
    - ``config_shadowed_keys`` — dotted paths where ``config.yaml`` and the
      resolved record disagreed and the RECORD won. This is a config-vs-store
      divergence made visible at publish time instead of at a member's pull.
    - ``incomplete`` — published bodies missing a
      :data:`PERSONA_DEF_REQUIRED_KEYS` key; a member can adopt them but cannot
      fully materialize them.
    - ``missing`` — wanted ids with neither a record nor a usable override.
    - ``shipped`` — ``{id: version}`` of the shipped agents published as a
      reference (``bundled_agents.realm``): their body is
      :data:`~agent_runtime.agents.create.bundled_agents.realm.REFERENCE_BODY`, nothing more.
    """

    personas: dict[str, dict[str, Any]] = field(default_factory=dict)
    dropped_keys: list[str] = field(default_factory=list)
    synthesized: list[str] = field(default_factory=list)
    config_only: list[str] = field(default_factory=list)
    config_contributed_keys: list[str] = field(default_factory=list)
    config_shadowed_keys: list[str] = field(default_factory=list)
    incomplete: list[dict[str, Any]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    shipped: dict[str, str] = field(default_factory=dict)

    def document(self) -> dict[str, Any]:
        document = {
            "kind": PROJECTION_KIND,
            "personas": self.personas,
            "schema_version": PROJECTION_SCHEMA_VERSION,
        }
        if self.shipped:
            # Beside the bodies, never in one: a body is hashed for drift.
            document["shipped_agents"] = dict(sorted(self.shipped.items()))
        return document

    def to_bytes(self) -> bytes:
        """Deterministic bytes: sorted keys, block style, LF. Republishing an
        unchanged projection is a byte-for-byte no-op, so the publish
        change-detector (``_published_artifacts_differ``) stays honest."""

        text = yaml_io.dump(
            self.document(),
            sort_keys=True,
            default_flow_style=False,
            allow_unicode=True,
            width=4096,
        )
        return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")

    def hashes(self) -> dict[str, str]:
        return {persona_id: persona_def_hash(body) for persona_id, body in self.personas.items()}

    def as_dict(self) -> dict[str, Any]:
        return {
            "personas": sorted(self.personas),
            "dropped_keys": list(self.dropped_keys),
            "synthesized": list(self.synthesized),
            "config_only": list(self.config_only),
            "config_contributed_keys": list(self.config_contributed_keys),
            "config_shadowed_keys": list(self.config_shadowed_keys),
            "incomplete": [dict(row) for row in self.incomplete],
            "missing": list(self.missing),
            "shipped": dict(sorted(self.shipped.items())),
        }


def persona_def_hash(body: Any) -> str:
    """Semantic content hash of one persona definition (key-order independent)."""

    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def plain(value: Any) -> Any:
    """Coerce to plain YAML-safe scalars/containers, or raise ``TypeError``.

    Anything exotic (datetimes, dataclasses, ruamel nodes, sets) is refused so a
    published projection can never carry a type whose YAML round-trip differs
    between members — determinism is load-bearing for the change detector and
    the content hash.
    """

    if value is None:
        return None
    for kinds, coerce in _PLAIN_COERCIONS:
        if isinstance(value, kinds):
            return coerce(value)
    raise TypeError(type(value).__name__)


#: ``plain``'s type table, first match wins: ``str`` first, so a StrEnum member (``autonomy``)
#: publishes its plain value.
_PLAIN_COERCIONS: tuple[tuple[type | tuple[type, ...], Callable[[Any], Any]], ...] = (
    (str, str),
    ((bool, int, float), lambda value: value),
    ((list, tuple), lambda value: [plain(item) for item in value]),
    (dict, lambda value: {str(key): plain(item) for key, item in sorted(value.items(), key=lambda kv: str(kv[0]))}),
)


def allowlist_persona_def(persona_id: str, raw: Any, dropped: list[str]) -> dict[str, Any]:
    """Project ONE persona definition through :data:`PERSONA_DEF_ALLOWED_KEYS`.

    Every removed key is appended to ``dropped`` as a dotted path so the publish
    result can account for it — nothing is silently eaten.
    """

    body: dict[str, Any] = {}
    if not isinstance(raw, dict):
        dropped.append(f"personas.{persona_id}")
        return body
    for key in sorted(raw, key=str):
        name = str(key)
        if name not in PERSONA_DEF_ALLOWED_KEYS:
            dropped.append(f"personas.{persona_id}.{name}")
            continue
        try:
            body[name] = plain(raw[key])
        except TypeError:
            dropped.append(f"personas.{persona_id}.{name}")
    return body


def _record_field_names(record: Any) -> list[str]:
    """Definition-bearing attribute names carried by a resolved persona record.

    Dataclass fields when the record is one (``AgentPersona``), else its public
    attributes — the merge stays duck-typed so it is unit-testable without
    constructing a full store record. Deriving the name set FROM the record
    rather than hard-coding it is what keeps a newly added ``AgentPersona`` field
    accounted (as a drop) the day it lands instead of silently invisible: new
    keys are opt-in to the projection, never opt-out of the reporting.
    """

    try:
        names = [item.name for item in fields(record)]
    except TypeError:
        names = [name for name in dir(record) if not name.startswith("_")]
    return sorted(
        name
        for name in names
        if name not in RECORD_STRUCTURAL_FIELDS and not callable(getattr(record, name, None))
    )


def _record_to_def(persona_id: str, record: Any, dropped: list[str]) -> dict[str, Any]:
    """Project ONE resolved persona record through :data:`PERSONA_DEF_ALLOWED_KEYS`.

    This is the BASE of every published body (see the module docstring). The
    record is what ``config.ensure_persisted_personas`` resolves, so building
    from it is what keeps the projection in agreement with the runtime — and
    what retired the 2026-07-25 partial publish, where an id's mere presence in
    the raw override map was mistaken for a complete definition.

    Every attribute the allowlist excludes is appended to ``dropped``, so
    ``repo_scope`` (an absolute checkout path that exists only on this machine),
    ``readiness`` (derived runtime state) and ``model_override_issued_at`` (a
    local write-ordering clock) are reported rather than silently absent.
    """

    body: dict[str, Any] = {}
    for name in _record_field_names(record):
        if name not in PERSONA_DEF_ALLOWED_KEYS:
            dropped.append(f"personas.{persona_id}.{name}")
            continue
        value = getattr(record, name, None)
        if value is None or value == [] or value == {}:
            continue
        try:
            body[name] = plain(value)
        except TypeError:
            dropped.append(f"personas.{persona_id}.{name}")
    return body

def local_persona_bodies(
    persona_ids: list[str] | set[str],
    *,
    config_path: Path | None = None,
    records: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """What a publish would ship for each id RIGHT NOW — the ONE local body the
    pull, the drift walk and the revert compare against the baseline.

    Built by :func:`project_persona_definitions` over the resolved records and
    the raw override, exactly as the publish builds it, so "local" can never mean
    one thing to the publish and another to the pull (the defect this retired:
    the pull used to hash the raw ``config.yaml`` override alone, so a store edit
    was invisible to it and to status).
    """

    raw = load_raw_config(config_path)
    if records is None:
        records = resolved_persona_records(config_path)
    return project_persona_definitions(
        persona_ids, raw_config=raw, records=records, stored_ids=stored_persona_ids()
    ).personas


def project_persona_definitions(
    persona_ids: list[str] | set[str],
    *,
    raw_config: dict[str, Any] | None = None,
    records: dict[str, Any] | None = None,
    stored_ids: set[str] | None = None,
) -> PersonaConfigProjection:
    """Build the portable projection for exactly ``persona_ids``.

    Each body is the RESOLVED RECORD projected through the allowlist, with the
    allowlisted raw ``config.yaml`` override contributing ONLY the keys the
    record could not resolve. Presence in ``agent_runtime.personas.<id>`` is not
    completeness — treating it as completeness is exactly the defect this
    ordering retires (module docstring). Where both sources carry a key and
    disagree the record wins, because the record is what the runtime runs; the
    shadowed config key is reported, not silently discarded.

    Pruning to the wanted set is part of the contract: the projection must not
    leak definitions for personas this realm is not publishing
    (``resolve_realm_sync_artifacts`` already computes that set).

    A CONFIG-DECLARED persona (in ``config.yaml``, no store row: what a pull
    writes on a member) carries a machine-default setting
    (``persona_records.MACHINE_DEFAULT_FIELDS``) only where its config states it.
    Its record fills an omitted one with THIS machine's default, which no one
    chose for the persona: projected, a teammate's agent that chose no API mode
    read as changed on every member right after the pull, because the body
    hashed here was not the body the pull recorded
    (RT-REALM-PULLED-PERSONA-WITHOUT-API-MODE-READS-CHANGED). ``stored_ids`` is
    the store's persona ids (:func:`stored_persona_ids`), passed by the two callers
    that resolve against this machine's store — the publish and
    :func:`local_persona_bodies`; ``None`` treats every record as stored.
    """

    overrides = raw_persona_overrides(raw_config if raw_config is not None else load_raw_config())
    records = records or {}
    personas: dict[str, dict[str, Any]] = {}
    dropped: list[str] = []
    synthesized: list[str] = []
    config_only: list[str] = []
    config_contributed: list[str] = []
    config_shadowed: list[str] = []
    incomplete: list[dict[str, Any]] = []
    missing: list[str] = []
    shipped: dict[str, str] = {}
    for persona_id in sorted({str(item) for item in persona_ids}):
        if not PERSONA_ID_RE.match(persona_id):
            dropped.append(f"personas.{persona_id}")
            continue
        record = records.get(persona_id)
        reference = reference_body(record) if record is not None else None
        if reference is not None:
            # A shipped agent travels as a pointer: every member's build holds its
            # definition (RT-REALM-SHARES-A-SHIPPED-AGENT-BY-REFERENCE).
            personas[persona_id] = reference
            shipped[persona_id] = shipped_agent(persona_id).version
            continue
        raw_override = overrides[persona_id] if persona_id in overrides else None
        if record is None and raw_override is None:
            missing.append(persona_id)
            continue
        body = _record_to_def(persona_id, record, dropped) if record is not None else {}
        if record is not None and isinstance(raw_override, dict) and stored_ids is not None:
            if persona_id not in stored_ids:
                # The record's value is this machine's default unless the config
                # states one, and a stated one comes back from the override below.
                # MUTATION: drop this skip and
                # test_realm_pulled_persona_machine_defaults reddens.
                for name in MACHINE_DEFAULT_FIELDS:
                    body.pop(name, None)
        override_body = (
            allowlist_persona_def(persona_id, raw_override, dropped) if raw_override is not None else {}
        )
        contributed = 0
        for name in sorted(override_body):
            if name in body:
                # Both sources carry it. The record is runtime truth; naming the
                # divergence is how a config-vs-store drift stops being invisible
                # until a member pulls a definition their publisher never read.
                if body[name] != override_body[name]:
                    config_shadowed.append(f"personas.{persona_id}.{name}")
                continue
            body[name] = override_body[name]
            config_contributed.append(f"personas.{persona_id}.{name}")
            contributed += 1
        if not body:
            missing.append(persona_id)
            continue
        personas[persona_id] = body
        if record is None:
            config_only.append(persona_id)
        elif not contributed:
            synthesized.append(persona_id)
        absent = sorted(PERSONA_DEF_REQUIRED_KEYS - set(body))
        if absent:
            incomplete.append({"persona_id": persona_id, "missing_keys": absent})
    # ``PORTABLE_CONFIG_KEYS`` is empty by design (see the constant). Promoting a
    # key means wiring it into ``document()`` AND the pull merge; fail loud rather
    # than let a widened allowlist look like it published something it did not.
    assert not PORTABLE_CONFIG_KEYS, "PORTABLE_CONFIG_KEYS has no projection wiring yet"
    return PersonaConfigProjection(
        personas=personas,
        dropped_keys=sorted(set(dropped)),
        synthesized=sorted(set(synthesized)),
        config_only=sorted(set(config_only)),
        config_contributed_keys=sorted(set(config_contributed)),
        config_shadowed_keys=sorted(set(config_shadowed)),
        incomplete=sorted(incomplete, key=lambda row: str(row.get("persona_id"))),
        missing=sorted(set(missing)),
        shipped=shipped,
    )


def stored_persona_ids() -> set[str]:
    """The persona ids with a store row on this machine (the rest are config-declared)."""

    from agent_runtime.agents import AgentStore

    return {persona.id for persona in AgentStore().list_all()}
