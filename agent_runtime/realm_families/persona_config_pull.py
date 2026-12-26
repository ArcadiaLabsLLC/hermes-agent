"""The persona-definition pull for realm sync: the key-wise three-way merge, the adopt door and its never-synced baseline."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from collections.abc import Callable
from typing import Any

from agent_runtime.realm_kit import own_skill_copies, persona_config_baseline_path
from agent_runtime.realm_families.other_realms import keep_other_realms_skills, without_other_realms
from agent_runtime.realm_families.persona_config_local import load_raw_config, raw_persona_overrides
from agent_runtime.realm_families.persona_config_projection import (
    PERSONA_DEF_ALLOWED_KEYS,
    PERSONA_ID_RE,
    PROJECTION_KIND,
    PROJECTION_RELATIVE_PATH,
    PersonaConfigProjection,
    allowlist_persona_def,
    local_persona_bodies,
    persona_def_hash,
)
from agent_runtime.vocabulary import yaml_io

from hermes_constants import get_config_path

from agent_runtime.agents import REFERENCE_BODY, is_reference_body, is_shipped_id
from agent_runtime.agent_lifecycle import place_if_missing
from agent_runtime.store import read_sync_baseline, write_sync_baseline
from agent_runtime.vocabulary import REASON_CONVERGED, PullAction, PullDecision, classify_three_way_pull

__layer__ = "stores"

__all__ = [
    "PersonaConfigPullSummary",
    "adopt_persona_def",
    "apply_persona_config_pull",
    "config_only_keys",
    "merge_persona_def",
    "persona_def_admission_refusal",
    "read_persona_config_baseline",
    "read_remote_persona_defs",
    "record_backed_keys",
    "update_persona_config_baseline_after_publish",
    "write_persona_config_baseline",
]


def _record_field_types() -> dict[str, str]:
    from agent_runtime.vocabulary import AgentPersona

    return {item.name: str(item.type) for item in fields(AgentPersona)}


def record_backed_keys() -> frozenset[str]:
    """Shared keys the persona RECORD carries — adopt writes these into the store."""

    return frozenset(PERSONA_DEF_ALLOWED_KEYS & set(_record_field_types()))


def config_only_keys() -> frozenset[str]:
    """Shared keys no ``AgentPersona`` field carries (``chat_lane_restore_toolsets``):
    ``config.yaml`` is their only home, on publish and on adopt."""

    return frozenset(PERSONA_DEF_ALLOWED_KEYS - set(_record_field_types()))


def adopt_persona_def(
    persona_id: str,
    remote_body: dict[str, Any],
    *,
    realm_id: str,
    config_path: Path | None = None,
    store: Any = None,
) -> str:
    """Write ONE adopted shared body where the runtime reads it. Returns the
    destination: ``"record"`` or ``"config"``.

    The pull's adopt arm and the revert's, spelled once.

    - **A persona with a store record**: the record-backed shared keys go through
      ``AgentStore.save`` — the same single write path ``harness persona
      set-skills`` uses — because the record is what resolution
      reads and a config key would be shadowed by it. A shared key the remote
      body omits is cleared to the value the projection reads as absent
      (``None`` / ``[]``); a non-nullable field (``display_name``, ``role``,
      ``autonomy``, the bools) keeps its local value, since the record cannot
      express its absence. Machine-local fields (``repo_scope``, ``readiness``,
      the issue clocks) are never touched. The config-only shared keys still go
      to ``config.yaml``, their only home; the member's other config keys stay.
    - **No store record** (a config-declared persona, or a new one): today's
      key-wise config write, unchanged — minting a store row here would freeze
      every other field of that persona (the ``persona_not_persisted`` ruling).
    """

    from dataclasses import replace

    from utils import atomic_roundtrip_yaml_update

    from agent_runtime.agents import AgentStore

    if is_shipped_id(persona_id):
        # The build owns a shipped agent's definition; no realm body is written over it.
        return "shipped"
    path = Path(config_path) if config_path is not None else get_config_path()
    local_raw = raw_persona_overrides(load_raw_config(path)).get(persona_id)
    store = store if store is not None else AgentStore()
    try:
        record = store.get(persona_id)
    except Exception:  # no store row: the config lane owns this persona
        record = None
    mine = record.skills if record is not None else (local_raw or {}).get("skills")
    # The list on this computer keeps naming the person's own where the realm's names its copy (``names_the_realms_copies``).
    # MUTATION: leave ``own`` empty and test_an_agent_that_also_works_elsewhere_keeps_the_persons_own reddens.
    own = {copy: skill for skill, copy in own_skill_copies(realm_id).items() if skill in (mine or ())}
    incoming = [own.get(skill, skill) for skill in remote_body.get("skills") or ()]
    skills = keep_other_realms_skills(incoming, mine, realm_id)
    if skills:
        remote_body = {**remote_body, "skills": skills}
    if record is None:
        from agent_runtime.store import agent_record_write_lock
        with agent_record_write_lock("persona", persona_id):
            local_raw = raw_persona_overrides(load_raw_config(path)).get(persona_id)
            atomic_roundtrip_yaml_update(
                path, f"agent_runtime.personas.{persona_id}", merge_persona_def(local_raw, remote_body)
            )
        return "config"

    types = _record_field_types()
    updates: dict[str, Any] = {}
    for name in sorted(record_backed_keys()):
        if name in remote_body:
            value = remote_body[name]
        elif "None" in types[name]:
            value = None
        elif types[name].startswith("list"):
            value = []
        else:
            continue
        if getattr(record, name) != value:
            updates[name] = value
    if updates:
        from agent_runtime.agents import CharacterAssignmentReplication
        character = updates.pop("character_assignment", record.character_assignment)
        # An older peer omitting the optional field cannot relinquish the
        # receiver's established record authority.
        if "character_assignment" not in remote_body:
            character = record.character_assignment
        if character != record.character_assignment:
            store.save(replace(record, **updates), character_change=CharacterAssignmentReplication(record.character_assignment, character))
        elif updates:
            store.save(replace(record, **updates))

    only = config_only_keys()
    current = dict(local_raw) if isinstance(local_raw, dict) else {}
    wanted = {
        key: value
        for key, value in current.items()
        if str(key) not in only
    }
    wanted.update({key: remote_body[key] for key in sorted(only) if key in remote_body})
    if wanted != current and (wanted or local_raw is not None):
        atomic_roundtrip_yaml_update(path, f"agent_runtime.personas.{persona_id}", wanted)
    return "record"


# --- baseline sidecar (never synced, never published) ------------------------


def read_persona_config_baseline(realm_id: str) -> dict[str, str]:

    return read_sync_baseline(persona_config_baseline_path(realm_id))


def write_persona_config_baseline(realm_id: str, entries: dict[str, str]) -> None:

    write_sync_baseline(persona_config_baseline_path(realm_id), entries)


def update_persona_config_baseline_after_publish(realm_id: str, projection: PersonaConfigProjection) -> None:
    """Record the published definition hashes as the new baseline so the next
    pull sees local == baseline (no spurious conflict on my own publish)."""

    baseline = read_persona_config_baseline(realm_id)
    baseline.update(projection.hashes())
    write_persona_config_baseline(realm_id, baseline)


# --- pull -------------------------------------------------------------------


@dataclass(slots=True)
class PersonaConfigPullSummary:
    """Typed accounting for the persona-definition pull merge.

    Nothing is silently dropped and nothing is silently overwritten:

    - ``adopted`` — the member had no copy, or an unchanged copy the realm moved
      forward; written through :func:`adopt_persona_def` (the store record when
      one exists, else key-wise into ``agent_runtime.personas.<id>``).
    - ``converged`` — local already equals remote (no write).
    - ``kept_local`` — the member edited it and the realm did not; stays local
      and unpublished.
    - ``held`` — BOTH sides changed (or edit-vs-remove): the member's definition
      is left untouched and surfaced for an explicit resolve. Divergent content
      is never clobbered (skill-inbox precedent).
    - ``retained`` — the realm stopped publishing it. Unlike a board card, a
      persona definition is referenced by Office placements, persona instances,
      and running assignments, so it is NEVER removed from a member's config by
      a sync; it is kept and reported.
    - ``refused`` — a definition the guarded door would not admit (hostile id,
      machine-shaped value, secret-shaped value). Per-entity isolation: one bad
      definition can never abort the pull.
    - ``shipped`` — ids this build ships that the realm uses: resolved from the
      build, nothing written. ``shipped_ignored`` — those whose realm body was a
      full definition (an older publisher's), ignored. ``shipped_placed`` — those
      this install held no agent for, so the shipped reference was added.
    """

    adopted: list[str] = field(default_factory=list)
    converged: list[str] = field(default_factory=list)
    kept_local: list[str] = field(default_factory=list)
    held: list[str] = field(default_factory=list)
    retained: list[str] = field(default_factory=list)
    refused: list[dict[str, str]] = field(default_factory=list)
    dropped_keys: list[str] = field(default_factory=list)
    source: str | None = None
    shipped: list[str] = field(default_factory=list)
    shipped_ignored: list[str] = field(default_factory=list)
    shipped_placed: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.adopted or self.shipped_placed)

    def as_dict(self) -> dict[str, Any]:
        return {
            "adopted": sorted(set(self.adopted)),
            "converged": sorted(set(self.converged)),
            "kept_local": sorted(set(self.kept_local)),
            "held": sorted(set(self.held)),
            "retained": sorted(set(self.retained)),
            "refused": list(self.refused),
            "dropped_keys": sorted(set(self.dropped_keys)),
            "source": self.source,
            "shipped": sorted(set(self.shipped)),
            "shipped_ignored": sorted(set(self.shipped_ignored)),
            "shipped_placed": sorted(set(self.shipped_placed)),
        }


def _projection_from_document(data: Any) -> tuple[dict[str, Any], list[str]] | None:
    """Parse the NEW ``store/personas.yaml`` document → (defs, dropped)."""

    if not isinstance(data, dict) or data.get("kind") != PROJECTION_KIND:
        return None
    personas = data.get("personas")
    if not isinstance(personas, dict):
        return {}, []
    dropped: list[str] = []
    defs: dict[str, Any] = {}
    for persona_id in sorted(personas, key=str):
        raw = personas[persona_id]
        if is_reference_body(raw):
            # A reference to an agent this build does not ship has nothing to resolve to.
            if is_shipped_id(persona_id):
                defs[str(persona_id)] = dict(REFERENCE_BODY)
            else:
                dropped.append(f"personas.{persona_id}.origin")
            continue
        body = allowlist_persona_def(str(persona_id), raw, dropped)
        if body:
            defs[str(persona_id)] = body
    return defs, dropped


def read_remote_persona_defs(subtree: Path, *, realm_id: str | None = None) -> tuple[dict[str, Any], list[str], str | None]:
    """Persona definitions carried by a pulled realm subtree's ``store/personas.yaml`` (the projection),
    re-projected through the same allowlist on ingest — a publisher is not trusted to have filtered correctly.

    Returns ``(defs, dropped_keys, source)``; ``source`` is ``None`` when the subtree carries no readable
    projection (nothing to reconcile). A realm still in the pre-projection ``profiles/<name>/config.yaml``
    layout carries none: those files are ignored.
    """

    projection_path = subtree.joinpath(*PROJECTION_RELATIVE_PATH.split("/"))
    if not projection_path.is_file():
        return {}, [], None
    try:
        data = yaml_io.load(projection_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml_io.YAMLError):
        data = None
    parsed = _projection_from_document(data)
    if parsed is None:
        return {}, [], None
    defs, dropped = parsed
    if realm_id is not None:
        defs = {persona_id: without_other_realms(body, realm_id) for persona_id, body in defs.items()}
    return defs, dropped, "projection"


def _refusal(persona_id: str, code: str, message: str) -> dict[str, str]:
    return {"persona_id": persona_id, "code": code, "message": message}


def merge_persona_def(local_raw: Any, remote_body: dict[str, Any]) -> dict[str, Any]:
    """The value written back for an adopted persona.

    The realm owns the SHARED surface (:data:`PERSONA_DEF_ALLOWED_KEYS`); the
    member keeps every other key they authored. Without this, adopting a realm
    definition would silently delete the member's own machine-shaped keys — the
    member's ``repo_scope`` pointing at THEIR checkout is the concrete case —
    which is the same clobber class this whole change exists to retire.
    """

    preserved = {
        str(key): value
        for key, value in (local_raw or {}).items()
        if isinstance(local_raw, dict)
        and str(key) not in PERSONA_DEF_ALLOWED_KEYS
    }
    if isinstance(local_raw, dict) and local_raw.get("character_assignment") is not None and remote_body.get("character_assignment") is None:
        # A pre-capability publisher has no assignment opinion.
        remote_body = {**remote_body, "character_assignment": local_raw["character_assignment"]}
    return {**preserved, **remote_body}


def persona_def_admission_refusal(persona_id: str, remote_body: dict[str, Any]):
    """The shared ``sync_admission.Refusal`` for one incoming definition, or
    ``None`` — the door the pull holds, in the shape the revert lane reads."""

    from agent_runtime.realm_kit import Refusal, refuse_entity
    from agent_runtime.agents import CharacterAssignmentRefused, validate_character_record

    try:
        validate_character_record(remote_body.get("character_assignment"), persona=True)
    except CharacterAssignmentRefused as exc:
        return Refusal(persona_id, exc.reason.value, exc.detail)

    return refuse_entity(
        persona_id,
        payload=remote_body,
        prefix=f"personas.{persona_id}",
        prose_keys=frozenset(),
    )


def _admission_refusal(persona_id: str, remote_body: dict[str, Any]) -> dict[str, str] | None:
    """Per-definition admission through the SHARED guard.

    Was two inline scans here; ``sync_admission`` is now the one authority every
    specialized applier runs (defect (b) — board / office / skill had no scan at
    all because their families are excluded from the generic loop that carries
    ``_assert_no_secret_artifacts``). ``prose_keys=frozenset()`` keeps this lane
    scanning EVERY key: a persona definition is 100% wiring — its keys are
    themselves an allowlist — so nothing here is exempt prose.
    """

    refusal = persona_def_admission_refusal(persona_id, remote_body)
    return None if refusal is None else _refusal(persona_id, refusal.code, refusal.message)


def apply_persona_config_pull(
    realm_id: str,
    subtree: Path,
    *,
    dry_run: bool = False,
    config_path: Path | None = None,
    records: dict[str, Any] | None = None,
) -> PersonaConfigPullSummary:
    """Merge pulled persona definitions into the member's persona, key-wise.

    ONE authority (owner ruling 2026-09-28): the local body compared against the
    baseline is the resolved record's projection (:func:`local_persona_bodies`,
    what a publish would ship), and an adopt writes where resolution reads
    (:func:`adopt_persona_def` — the store record through ``AgentStore.save`` when
    one exists, else the key-wise ``agent_runtime.personas.<id>`` write through
    ``utils.atomic_roundtrip_yaml_update``). The member's own machine sections
    (``mcp_servers``, ``model``, ``display``, everything else) are untouched by
    construction. Decisions come from the SHARED ``sync_merge.classify_three_way_pull``
    against a never-synced baseline sidecar; there is no second merge engine.
    """

    summary = PersonaConfigPullSummary()
    remote, dropped, source = read_remote_persona_defs(Path(subtree), realm_id=realm_id)
    summary.source = source
    summary.dropped_keys = sorted(set(dropped))
    if source is None:
        # An older/other realm that carries no persona definitions at all. Do not
        # touch the baseline — absence here is "not published", never "removed".
        return summary

    path = Path(config_path) if config_path is not None else get_config_path()
    baseline = read_persona_config_baseline(realm_id)
    # "Local" is the body a publish would ship right now — the resolved record
    # plus the config-only keys — never the raw override alone.
    local = local_persona_bodies(
        [pid for pid in set(remote) | set(baseline) if PERSONA_ID_RE.match(pid)],
        config_path=path,
        records=records,
        realm_id=realm_id,
    )

    step = _PullStep(realm_id, summary, baseline, path, dry_run)
    for persona_id in sorted(set(remote) | set(baseline)):
        remote_body = remote.get(persona_id)
        if is_shipped_id(persona_id):
            _settle_shipped(summary, baseline, persona_id, remote_body, local.get(persona_id), dry_run=dry_run)
            continue
        if not PERSONA_ID_RE.match(persona_id):
            summary.refused.append(
                _refusal(persona_id, "invalid_persona_id", "persona id is not a safe config key")
            )
            continue
        if remote_body is not None:
            refusal = _admission_refusal(persona_id, remote_body)
            if refusal is not None:
                summary.refused.append(refusal)
                continue

        local_body = local.get(persona_id)
        local_hash = persona_def_hash(local_body) if local_body else None
        remote_hash = persona_def_hash(remote_body) if remote_body else None
        decision = classify_three_way_pull(local_hash, remote_hash, baseline.get(persona_id))
        handler = _PULL_HANDLERS.get(decision.action)
        if handler is None:
            raise ValueError(f"persona-config pull has no handler for {decision.action!r}")
        handler(step, persona_id, remote_body, remote_hash, decision)

    if not dry_run:
        write_persona_config_baseline(realm_id, baseline)
    return summary


@dataclass(frozen=True, slots=True)
class _PullStep:
    """What every per-action handler of one persona-definition pull writes into."""

    realm_id: str
    summary: PersonaConfigPullSummary
    baseline: dict[str, str]
    config_path: Path
    dry_run: bool


def _pull_noop(step: _PullStep, persona_id: str, remote_body: Any, remote_hash: str | None, decision: PullDecision) -> None:
    if remote_body is not None:
        step.summary.converged.append(persona_id)
    else:
        # ``absent_both``: neither side has it any more. Retire the stale
        # baseline entry so the sidecar never outlives what it tracks.
        step.baseline.pop(persona_id, None)


def _pull_keep_local(step: _PullStep, persona_id: str, remote_body: Any, remote_hash: str | None, decision: PullDecision) -> None:
    step.summary.kept_local.append(persona_id)


def _pull_archive_local(step: _PullStep, persona_id: str, remote_body: Any, remote_hash: str | None, decision: PullDecision) -> None:
    # Remote stopped publishing it. A persona definition is referenced by
    # Office placements / instances / assignments — never delete it here.
    step.summary.retained.append(persona_id)
    step.baseline.pop(persona_id, None)


def _pull_conflict(step: _PullStep, persona_id: str, remote_body: Any, remote_hash: str | None, decision: PullDecision) -> None:
    step.summary.held.append(persona_id)


def _pull_write_remote(step: _PullStep, persona_id: str, remote_body: Any, remote_hash: str | None, decision: PullDecision) -> None:
    if remote_body is None:
        return
    if decision.reason == REASON_CONVERGED:
        # Both sides moved to the SAME content: only the baseline needs
        # to catch up. Rewriting an identical definition would churn the
        # member's config file for nothing.
        step.summary.converged.append(persona_id)
    else:
        step.summary.adopted.append(persona_id)
        if not step.dry_run:
            adopt_persona_def(persona_id, remote_body, realm_id=step.realm_id, config_path=step.config_path)
    step.baseline[persona_id] = remote_hash or ""


_PULL_HANDLERS: dict[PullAction, Callable[[_PullStep, str, Any, str | None, PullDecision], None]] = {
    PullAction.NOOP: _pull_noop,
    PullAction.KEEP_LOCAL: _pull_keep_local,
    PullAction.ARCHIVE_LOCAL: _pull_archive_local,
    PullAction.CONFLICT: _pull_conflict,
    PullAction.WRITE_REMOTE: _pull_write_remote,
}


def _settle_shipped(
    summary: PersonaConfigPullSummary,
    baseline: dict[str, str],
    persona_id: str,
    remote_body: dict[str, Any] | None,
    local_body: dict[str, Any] | None,
    *,
    dry_run: bool,
) -> None:
    """A shipped id in a pull: the build's definition stands; nothing is written over it.

    The baseline records this install's own body, so drift never reads another
    member's build (or an older publisher's definition) as a local change.
    """

    if remote_body is None:
        baseline.pop(persona_id, None)
        return
    summary.shipped.append(persona_id)
    if not is_reference_body(remote_body):
        summary.shipped_ignored.append(persona_id)
    if local_body is None and place_if_missing(persona_id, dry_run=dry_run):
        summary.shipped_placed.append(persona_id)
        local_body = dict(REFERENCE_BODY)
    baseline[persona_id] = persona_def_hash(local_body or REFERENCE_BODY)
