"""Persona <-> profile resolution that READS: the bound profile's toolset declaration
and the profile -> persona promotion.

Split out of ``agent_runtime.agents.identity.personas`` (lane LAYERS L4): ``personas`` keeps the
persona vocabulary (roles, aliases, blocked-tool sets, ``ToolsetDeclaration``) and
declares ``models``; the functions here read profile YAML, the roster and the
store, so they are ``stores``.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from agent_runtime.vocabulary import PROFILE_ROLE_SENTINEL, AgentPersona
from agent_runtime.agents.identity.personas import _UPSTREAM_DEFAULT_TOOLSETS, HARNESS_LANE_DEFAULT_TOOLSETS, TOOLSET_SOURCE_LANE_DEFAULT, TOOLSET_SOURCE_PROFILE_CONFIG, TOOLSET_SOURCE_PROFILE_CONFIG_UNREADABLE, TOOLSET_SOURCE_PROFILE_UNRESOLVED, AutonomyLevel, DeclarationIssue, DeclarationIssueKind, ToolsetDeclaration, validate_toolsets

__layer__ = "stores"

_LOGGER = logging.getLogger(__name__)


def _upstream_default_toolsets() -> frozenset[str]:
    try:
        from hermes_cli.config_defaults import DEFAULT_CONFIG

        values = DEFAULT_CONFIG.get("toolsets") or []
        names = frozenset(str(name).strip() for name in values if str(name or "").strip())
        return names or frozenset(_UPSTREAM_DEFAULT_TOOLSETS)
    except Exception:  # pragma: no cover - defensive; the literal is the same value
        return frozenset(_UPSTREAM_DEFAULT_TOOLSETS)


def declared_lane_toolsets(persona: AgentPersona) -> ToolsetDeclaration:
    """The harness lane's capability declaration for ``persona``.

    Resolution (R-S0a-2), from the persona's BOUND profile — not the ambient
    ``HERMES_HOME`` — so the answer does not change with the operator's active
    profile:

    * no bound/resolvable profile home ⇒ the lane default, ``profile_unresolved``
    * ``toolsets:`` absent, not a list, empty, or exactly the upstream default
      ``["hermes-cli"]`` ⇒ the lane default, ``lane_default``
    * anything else ⇒ that list verbatim, ``profile_config``

    Treating the bare ``["hermes-cli"]`` as undeclared is reading the upstream
    default as the default it is (``hermes_cli.config_defaults`` writes it for an
    unset key), not overriding an operator: any list an operator actually wrote —
    ``[harness_core, discord]``, or a stale explicit ``[hermes-cli, …]`` — is
    honored verbatim and shows up as ``profile_config`` in ``tool-diff``.

    * a ``config.yaml`` that exists but will not read or parse ⇒ the lane
      default, ``profile_config_unreadable``, with one ``config_read_failed``
      issue naming the exception class

    Never raises and never widens: a read fault resolves to the narrow lane
    default, the same asymmetry ``default_permission_mode`` applies to an
    unparseable permission mode — but it is TYPED, never a debug line an
    operator cannot tell from an honest default. A declared name nothing knows
    is carried in ``unknown`` with an ``unknown_toolset`` issue (ruling R4: a
    typed warning; the rest of the declaration resolves).

    Cheap and registry-free: path arithmetic plus the mtime-cached YAML parse
    ``profile_readiness`` already performs, then a static ``TOOLSETS`` expansion.
    It must NEVER import ``model_tools`` — the toolset-NAME half of an agent
    create is import-free because of that (S0a A6a), and
    ``tests/agent_runtime/test_toolset_declaration.py`` asserts it in a
    subprocess.
    """

    from agent_runtime.chat_tools import expand_toolset_names, unknown_toolset_names

    def _resolved(
        declared: tuple[str, ...],
        source: str,
        *,
        profile: str | None,
        config_path: str | None,
        read_fault: str | None = None,
    ) -> ToolsetDeclaration:
        toolsets = tuple(validate_toolsets(expand_toolset_names(declared)))
        unknown = unknown_toolset_names(toolsets)
        issues = tuple(
            DeclarationIssue(DeclarationIssueKind.CONFIG_READ_FAILED, read_fault, config_path)
            for read_fault in ((read_fault,) if read_fault else ())
        ) + tuple(
            DeclarationIssue(DeclarationIssueKind.UNKNOWN_TOOLSET, name, config_path)
            for name in unknown
        )
        issues += _legacy_persona_toolsets_issues(persona)
        issues += _root_only_knob_issues(persona)
        return ToolsetDeclaration(
            toolsets=toolsets,
            declared=declared,
            source=source,
            profile=profile,
            config_path=config_path,
            issues=issues,
            unknown=unknown,
        )

    profile_name = str(getattr(persona, "hermes_profile", "") or "").strip() or None
    config_path = None
    try:
        from agent_runtime.store import cached_yaml_file
        from agent_runtime.agents.profiles.profile_context import resolve_persona_profile

        binding = resolve_persona_profile(persona)
        profile_name = binding.hermes_profile or profile_name
        if binding.profile_home is None:
            return _resolved(
                HARNESS_LANE_DEFAULT_TOOLSETS,
                TOOLSET_SOURCE_PROFILE_UNRESOLVED,
                profile=profile_name,
                config_path=None,
            )
        config_path = binding.profile_home / "config.yaml"
        raw = cached_yaml_file(config_path, default=_UNREAD)
        if raw is _UNREAD:
            # The cache answers its default for BOTH "absent" and "would not
            # read"; only the second is a fault. Absent stays the lane default.
            raw = _read_config_or_raise(config_path) if config_path.exists() else {}
        raw = raw or {}
        value = raw.get("toolsets") if isinstance(raw, dict) else None
    except Exception as exc:  # a declaration read must never break a turn — and never hide
        _LOGGER.warning(
            "declared_lane_toolsets: %s for persona %r could not be read (%s); resolving the narrow lane default",
            config_path or "profile config",
            getattr(persona, "id", None),
            type(exc).__name__,
        )
        return _resolved(
            HARNESS_LANE_DEFAULT_TOOLSETS,
            TOOLSET_SOURCE_PROFILE_CONFIG_UNREADABLE,
            profile=profile_name,
            config_path=str(config_path) if config_path is not None else None,
            read_fault=type(exc).__name__,
        )

    path_text = str(config_path)
    if not isinstance(value, list):
        return _resolved(
            HARNESS_LANE_DEFAULT_TOOLSETS,
            TOOLSET_SOURCE_LANE_DEFAULT,
            profile=profile_name,
            config_path=path_text,
        )
    names = tuple(str(name).strip() for name in value if str(name or "").strip())
    if not names or set(names) == set(_upstream_default_toolsets()):
        return _resolved(
            HARNESS_LANE_DEFAULT_TOOLSETS,
            TOOLSET_SOURCE_LANE_DEFAULT,
            profile=profile_name,
            config_path=path_text,
        )
    return _resolved(
        names,
        TOOLSET_SOURCE_PROFILE_CONFIG,
        profile=profile_name,
        config_path=path_text,
    )


_UNREAD = object()


def legacy_persona_toolsets_issues(
    personas: Mapping[str, Any] | None,
    *,
    persona_id: str | None = None,
    config_path: str | None = None,
) -> tuple[DeclarationIssue, ...]:
    """The refusal of ``agent_runtime.personas.<id>.toolsets`` (ruling R2, 2026-10-08).

    The key admitted nothing since S0a A1 and ``AgentPersona.toolsets`` is gone.
    Ignoring it silently would let an operator keep editing a list that does
    nothing, so each carrier is one typed ``persona_toolsets_key_refused`` issue
    — the row ``tool-diff`` and the HUD already print. It is NOT a raise: the
    config read feeds the snapshot producer, and a raise there took the live
    serve's producer down on every rebuild (2026-10-09). ``persona_id`` narrows
    the scan to one persona."""

    from agent_runtime.store import LEGACY_PERSONA_TOOLSETS_KEY, _legacy_key

    issues: list[DeclarationIssue] = []
    for pid, overrides in (personas or {}).items():
        key = str(pid or "").strip()
        if not key or (persona_id is not None and key != persona_id):
            continue
        if isinstance(overrides, dict) and LEGACY_PERSONA_TOOLSETS_KEY in overrides:
            issues.append(
                DeclarationIssue(DeclarationIssueKind.LEGACY_PERSONA_TOOLSETS_KEY, _legacy_key(key), config_path)
            )
    return tuple(issues)


def root_only_knob_issues(persona_id: str) -> tuple[DeclarationIssue, ...]:
    """One ``root_only_knob_in_profile_config`` issue per profile-config copy of a root-only knob.

    The keys are ``store.ROOT_ONLY_CONFIG_KEYS`` (one list; a new root-only knob joins by
    being on it). Examined: every ``profiles/<name>/config.yaml`` plus the active home's
    config, never the root itself. A per-agent key (``personas.<id>.…``) is this agent's
    only under its id or an alias of it; a harness-wide key (``mission_chat.…``) is every
    agent's, since every lane runs by the root value. Raises like any read — the caller
    (``persona_profiles``) turns a fault into no rows, as it does for the twin above.
    """

    from hermes_constants import get_config_path

    from agent_runtime.vocabulary import persona_id_aliases
    from agent_runtime.store import _profile_config_paths, scan_misplaced_root_only_keys

    ids = {persona_id, *persona_id_aliases(persona_id)}
    paths = _profile_config_paths()
    active = get_config_path()
    if active not in paths:
        paths.append(active)
    issues: list[DeclarationIssue] = []
    for row in scan_misplaced_root_only_keys(paths)["rows"]:
        # MUTATION: drop this filter and
        # test_a_per_agent_root_only_key_is_only_its_own_agents_issue reddens.
        if row["persona_id"] is not None and row["persona_id"] not in ids:
            continue
        issues.append(
            DeclarationIssue(
                DeclarationIssueKind.ROOT_ONLY_KNOB_IN_PROFILE_CONFIG,
                row["key"],
                row["config_path"],
                root_config_path=row["root_config_path"],
                set_in_root=bool(row["set_in_root"]),
            )
        )
    return tuple(issues)


def _legacy_persona_toolsets_issues(persona: AgentPersona) -> tuple[DeclarationIssue, ...]:
    """The ruling-R2 refusal row when the config the catalog reads carries
    ``agent_runtime.personas.<id>.toolsets`` — the row ``tool-diff`` and the HUD
    print. Best-effort: a read fault here is the catalog's to report, not this one's."""

    try:
        from hermes_constants import get_config_path

        from agent_runtime.store import cached_yaml_file

        path = get_config_path()
        loaded = cached_yaml_file(path, default=None)
        runtime = loaded.get("agent_runtime") if isinstance(loaded, dict) else None
        personas = runtime.get("personas") if isinstance(runtime, dict) else None
        if not isinstance(personas, dict):
            return ()
        return legacy_persona_toolsets_issues(
            personas, persona_id=str(getattr(persona, "id", "") or ""), config_path=str(path)
        )
    except Exception as exc:  # a declaration read must never break a turn
        _LOGGER.debug("legacy persona toolsets scan skipped: %s", type(exc).__name__)
        return ()


def _root_only_knob_issues(persona: AgentPersona) -> tuple[DeclarationIssue, ...]:
    """The rows naming each profile-config copy of a ROOT-only knob for this agent
    (:func:`root_only_knob_issues`). Best-effort like its twin above:
    a read fault yields no rows, never a raise out of the declaration."""

    try:
        return root_only_knob_issues(str(getattr(persona, "id", "") or ""))
    except Exception as exc:  # a declaration read must never break a turn
        _LOGGER.debug("root-only knob scan skipped: %s", type(exc).__name__)
        return ()


def _read_config_or_raise(path) -> object:
    """The uncached read, run only when the cached one already failed on a file
    that exists — so the fault's exception CLASS reaches the declaration."""

    from agent_runtime.vocabulary import yaml_io

    return yaml_io.load(path.read_text(encoding="utf-8"))


def effective_toolsets(persona: AgentPersona) -> list[str]:
    """The toolsets this persona's harness lane admits by.

    ONE authority since S0a A1: the profile's declaration
    (:func:`declared_lane_toolsets`), expanded to member toolset names. Every
    existing caller — the chat chokepoint's bounded branch, the visibility
    preview, the snapshot agents drawer, the worker/dev task lanes — follows
    from here — the one place the persona-level list was retired as an admission
    input (the field itself was deleted 2026-10-08).
    """

    return list(declared_lane_toolsets(persona).toolsets)


# ── profile → persona promotion ───────────────────────────────────────────────
# Promoting a raw Hermes profile into a persisted persona is a persona-lifecycle
# operation; its caller is the ``POST /api/plugins/eternia-harness/profiles/{name}/promote``
# endpoint (through ``agent_runtime.plugin_doors.harness_dashboard``).
#
def promote_profile_to_persona(
    profile_name: str,
    *,
    slot_role: str,
    personas: dict[str, AgentPersona] | None = None,
    agent_store=None,
) -> AgentPersona:
    """Mint and persist a persona that wraps the raw Hermes profile ``profile_name``.

    A profile is only a *template* — it carries no persona record — so promotion
    persists that record and points ``hermes_profile`` at the profile. When a
    matching persisted persona exists its settings are cloned; otherwise the
    supplied role remains data and runtime defaults provide the chat settings.

    Stores are imported lazily: ``agent_runtime.store.config`` imports this module, so a
    top-level import would close a cycle.
    """

    from agent_runtime.agents.identity.agent_store import AgentStore

    store = agent_store if agent_store is not None else AgentStore()
    known = dict(personas or {})
    explicit_single_template = (
        next(iter(personas.values())) if personas is not None and len(personas) == 1 else None
    )
    cfg = None
    if not known:
        try:
            for persona in store.list_all():
                known[persona.id] = persona
        except Exception:
            pass
        from agent_runtime.store import load_agent_runtime_config
        from agent_runtime.agents.identity.roster import ensure_persisted_personas

        cfg = load_agent_runtime_config()
        for persona in ensure_persisted_personas(cfg):
            known.setdefault(persona.id, persona)
    template = next(
        (
            persona
            for persona in known.values()
            if str(getattr(persona, "role", "") or "").strip() == str(slot_role or "").strip()
        ),
        None,
    ) or known.get(str(slot_role or "").strip()) or explicit_single_template
    new_id = profile_name if profile_name not in known else f"{profile_name}_{slot_role}"
    if template is not None:
        persona = replace(
            template,
            id=new_id,
            display_name=f"{profile_name} ({slot_role})",
            hermes_profile=profile_name,
            skills=list(template.skills),
            required_mcp_servers=list(template.required_mcp_servers),
            readiness={},
        )
    else:
        if cfg is None:
            from agent_runtime.store import load_agent_runtime_config

            cfg = load_agent_runtime_config()
        role = str(slot_role or "").strip() or PROFILE_ROLE_SENTINEL
        persona = AgentPersona(
            id=new_id,
            display_name=f"{profile_name} ({role})",
            role=role,
            model=cfg.default_model,
            provider=cfg.default_provider,
            api_mode=cfg.default_api_mode,
            # No ``toolsets=``: the minted persona's capability is its bound
            # profile's own ``toolsets:`` (``declared_lane_toolsets``).
            system_prompt_path="",
            autonomy=AutonomyLevel.PROPOSE_ONLY.value,
            hermes_profile=profile_name,
            include_profile_memory=True,
        )
    saved = store.save(persona)
    # The owner-ruled seed keys (2026-10-03: hermes seeds them on persona create).
    from agent_runtime.agents.create.persona_seed_defaults import persona_profile_homes, seed_persona_profile

    for home in persona_profile_homes([saved]):
        seed_persona_profile(home)
    return saved


#: The canonical spelling of the ruled ``alice_supervisor`` / ``neko_supervisor``
#: pair (``vocabulary.persona_records._PERSONA_ID_ALIASES`` owns the pair itself).
