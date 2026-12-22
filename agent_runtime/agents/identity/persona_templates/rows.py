"""The persona (agent template) wire rows: one ``agents[]`` row per persona, one
``available_personas[]`` row per profile template, and the label sanitizers those
rows pass through. A pure read: admitting new profiles as personas is the caller's
explicit step (``profile_persona_discovery.admit_new_profile_personas``).
"""

from __future__ import annotations

import logging
import re

from agent_runtime.agents.create.bundled_agents import directory_fields
from agent_runtime.agents.identity.persona_assignments import display_name_for_profile, persona_instance_visibility_ref
from agent_runtime.agents.identity.persona_lifecycle import is_agent_copy
from agent_runtime.agents.profiles.persona_profiles import effective_toolsets
from agent_runtime.vocabulary import TEXT_SECRET_ASSIGNMENT_RE, safe_model_label, skill_pointer_row
from agent_runtime.skills import skill_pointers
from agent_runtime.install_roots import available_profile_template_summaries as available_profile_templates
from agent_runtime.agents.readiness_demand import READINESS_NOT_CHECKED
from agent_runtime.chat_tools import resolve_tool_visibility
from agent_runtime.agent_readiness import profile_readiness_for_visibility

__layer__ = "stores"

__all__ = [
    "_agent_summary",
    "profile_card_fields",
    "available_persona_summary",
    "safe_repo_scope_label",
    "_safe_text",
]

logger = logging.getLogger(__name__)


def profile_card_fields(agent, readiness, choice=None):
    """The template facts shown on both the profile and a placed agent's card; ``default_model`` is the model
    the agent's profile holds (``choice``, read here when not given)."""
    if choice is None:
        from agent_runtime.agents.profiles.profile_model import persona_profile_model

        choice = persona_profile_model(agent)
    return {
        "profile_readiness": readiness["readiness"],
        "readiness_summary": readiness["summary"],
        "default_model": safe_model_label(choice.model),
    }


def _agent_summary(agent, *, include_tool_details: bool = False, readiness=None, home_agent: bool = False, seats=()):
    # Route through the same TTL-memoized readiness resolve_tool_visibility uses
    # (below) instead of a direct profile_readiness_for_persona call, so one build
    # computes readiness at most once per agent instead of twice. Identical result
    # for this path: readiness is task/stage-independent here, and the memo shares
    # the exact inputs (id/profile/skills/mcp/provider/model/api_mode).
    if readiness is None:
        readiness = profile_readiness_for_visibility(agent)
    # An agent nobody asked for yet (``readiness_demand``) resolves no tools: the
    # row's tool scalars are null until it is readied (owner 2026-11-22).
    # MUTATION: resolve visibility for a not-checked row too and
    # test_readiness_demand's "a not-checked agent resolves no tools" reddens.
    checked = readiness["readiness"] != READINESS_NOT_CHECKED
    tool_resolution = resolve_tool_visibility(agent, profile_readiness=readiness) if checked else None
    from agent_runtime.agents.profiles.profile_model import persona_profile_model

    # The model the agent's profile holds (owner 2026-12-20); the keys keep their persona-era names.
    choice = persona_profile_model(agent)
    summary = {
        "persona_id": agent.id,
        "display_name": agent.display_name,
        "role": agent.role,
        "hermes_profile": agent.hermes_profile,
        **profile_card_fields(agent, readiness, choice),
        "skills": [skill_pointer_row(pointer) for pointer in skill_pointers(agent.skills)],
        "missing_skills": readiness.get("missing_skills", []),
        "required_mcp_servers": list(agent.required_mcp_servers),
        "effective_required_mcp_servers": readiness.get("effective_required_mcp_servers", []),
        "missing_mcp_servers": readiness.get("missing_mcp_servers", []),
        "skill_hash_mismatches": readiness.get("skill_hash_mismatches", []),
        # ABSENT is not MATCHING (H-H7): readiness has published the split since
        # the hash-states lane landed, but this row copied only the mismatch
        # half, so no frame the launcher ever received could tell "the two
        # copies agreed" from "there is no installed copy to compare".
        "skill_hash_absent": readiness.get("skill_hash_absent", []),
        # The DECLARED lane set (S0a A1 moved the authority into
        # ``effective_toolsets``): the launcher's agent card "Toolsets" tag block
        # became truthful with no launcher change, because this row stopped
        # projecting a per-persona list no admission path reads.
        "toolsets": effective_toolsets(agent),
        "model_configured": bool(choice.model),
        "provider_configured": bool(choice.provider),
        "default_provider": safe_model_label(choice.provider),
        **_first_chat_model(agent),
        "autonomy": agent.autonomy,
        "core_context_files": "enabled" if getattr(agent, "include_core_context_files", False) else "isolated",
        "repo_scope_label": _safe_text(getattr(agent, "repo_scope_label", None)) or safe_repo_scope_label(getattr(agent, "repo_scope", None)),
        # ``origin`` / ``based_on`` / ``agent_name`` / persona-level ``locally_changed``: the same additive keys
        # the directory rows carry, from their one owner. The directory lists placed instances only, so an
        # agent placed nowhere reaches Eternia with its Eternia mark or Based on line only through this row
        # (RT-FU-AN-AGENT-PLACED-NOWHERE-TELLS-ETERNIA-IT-SHIPS-WITH-ETERNIA-OR-WHAT-IT-IS-BASED-ON).
        **directory_fields(agent, seats),
        # The agent Home starts on: hermes' one ordering
        # (``readiness_demand.home_agent_persona_id``), never Eternia's.
        "home_agent": bool(home_agent),
    }
    if include_tool_details and tool_resolution is None:
        summary.update({"permission_mode": None, "mutation_boundary": None, "tool_count": None,
                        "blocked_tools_count": None, "effective_toolsets": None,
                        "visibility_ref": persona_instance_visibility_ref(agent.id)})
    elif include_tool_details:
        # Deferred: ``tool_permissions`` imports ``tool_visibility``, which this
        # module already imports at load time; keeping the reader local avoids
        # widening the module-load graph for one scalar fallback.
        from agent_runtime.chat_tools import default_permission_mode

        # Residue-slim R2: same tool-detail eviction as persona_instance_summary.
        # The heavy payloads (tool_resolution / turn_tool_context /
        # permission_state / blocked_tools) leave the row behind a typed
        # ``visibility_ref`` pointer, fetched on demand via
        # ``harness persona-instance detail``; ``agent_hud_state`` is RETIRED
        # (runtime_hud.py is the single HUD authority). The head keeps only the
        # SCALARS the agents drawer renders, derived at emit from the same
        # tool-visibility resolution.
        summary.update(
            {
                # Fallback follows the RUNTIME DEFAULT, not a bounded literal: the
                # agents drawer must not render a posture no turn actually runs
                # under (2026-08-09 ruling). ``blocked_tools_count`` moves 22 → 17
                # under the unbounded default — the registry-hygiene names, which
                # never yield to a mode.
                "permission_mode": tool_resolution.get("permission_mode") or default_permission_mode(),
                "mutation_boundary": tool_resolution["mutation_boundary"],
                "tool_count": tool_resolution["final_tool_count"],
                "blocked_tools_count": len(tool_resolution["blocked_tools"]),
                "effective_toolsets": tool_resolution["effective_toolsets"],
                "visibility_ref": persona_instance_visibility_ref(agent.id),
            }
        )
    return summary


def _first_chat_model(agent) -> dict[str, str | None]:
    """``effective_model`` / ``effective_provider``: what an agent's FIRST chat runs on, before any instance.

    Asked of the one resolver every turn folds (``persona_chat_session.next_turn_model_selection``, no chat,
    no instance), so its profile config's model and the runtime default rank as a turn ranks them and Eternia never works the tiers out itself for an agent with no instance yet
    (RT-AN-AGENT-WITH-NO-INSTANCE-YET-PUBLISHES-THE-MODEL-ITS-FIRST-CHAT-RUNS-ON). Both config reads are the
    loader's mtime-cached parse, so a build pays one parse per profile. A resolver failure publishes
    ``None`` (no answer), never a guess.
    """

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.chats import next_turn_model_selection

    try:
        selection = next_turn_model_selection(
            session_db=None, session_id=None, persona=agent, config=load_agent_runtime_config(), instance=None,
        )
    except Exception:
        logger.debug("first-chat model resolution failed for %s", getattr(agent, "id", "?"), exc_info=True)
        selection = {}
    return {
        "effective_model": safe_model_label(selection.get("effective_model")),
        "effective_provider": safe_model_label(selection.get("effective_provider")),
    }


def _profile_templates() -> list:
    """The live profile templates; ``[]`` when they cannot be read, so the summary
    degrades to no template rows instead of failing the read it rides on."""
    try:
        return list(available_profile_templates())
    except Exception:
        logger.debug("profile template read failed", exc_info=True)
        return []


def available_persona_summary(agents) -> list[dict]:
    """One placeable row per stored persona that owns a profile template, named by the persona's own id.

    The launcher's Presets lane takes ``persona_id`` off these rows verbatim into
    ``runtime.agent.create``, so each row names a stored persona exactly: a persona is named by
    its id, never by its profile. A profile no stored persona owns is no row (profile discovery
    stores its ``profile_<name>`` persona first); a profile two personas own is two rows.

    A profile that is the home of a copy the person made — an independent copy
    (the persona store's record pairs ``agent_<digest>`` with ``agent-<digest>``)
    or a duplicate (its persona records ``based_on``),
    :func:`persona_lifecycle.is_agent_copy` — is no template: it is that agent,
    already listed, and placing it again would offer a second door to it (rows
    ``RT-A-COPYS-OWN-PROFILE-IS-LISTED-AS-A-PROFILE-TEMPLATE`` and
    ``RT-A-DUPLICATE-YOU-MADE-MAY-ALSO-BE-LISTED-AS-A-PROFILE-TEMPLATE``, reviews
    w1118a.52 D3 and w1118a.53 D10: the runtime decides what a template is,
    never a name rule in Eternia).
    """

    templates = _profile_templates()
    if not templates:
        return []
    owners_by_profile: dict[str, list] = {}
    for agent in agents or []:
        profile = str(getattr(agent, "hermes_profile", "") or "").strip()
        persona_id = str(getattr(agent, "id", "") or "").strip()
        if profile and persona_id:
            owners_by_profile.setdefault(profile, []).append(agent)
    copy_homes = {
        profile
        for profile, owners in owners_by_profile.items()
        if any(is_agent_copy(owner) for owner in owners)
    }
    summaries: list[dict] = []
    for template in templates:
        profile_name = str(getattr(template, "name", "") or "").strip()
        if not profile_name or profile_name in copy_homes:
            continue
        description = _safe_text(str(getattr(template, "description", "") or ""))
        # MUTATION: list an unowned profile here and
        # test_a_profile_no_stored_persona_owns_is_not_offered_as_a_template reddens.
        for owner in owners_by_profile.get(profile_name, []):
            item = {
                # MUTATION: answer ``profile_<name>`` here and
                # test_a_template_row_names_its_persona_by_its_own_id reddens.
                "persona_id": str(owner.id),
                "display_name": display_name_for_profile(profile_name),
                "role": "profile",
                "hermes_profile": profile_name,
                "source": "hermes_profile",
                "template_only": True,
                "profile_readiness": "available",
            }
            if description:
                item["description"] = description
            summaries.append(item)
    return summaries


def safe_repo_scope_label(value):
    if not value:
        return None
    text = str(value).replace("\\", "/").rstrip("/")
    name = text.rsplit("/", 1)[-1]
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-._")[:64] or None


def _safe_text(value):
    """Operator-console text: paths allowed, secret assignments masked in place.

    This used to drop the ENTIRE string when it looked path-ish, which silently
    nulled dev decision rationales/summaries (any real dev rationale names a
    file) and starved the conversation projection of thinking/turn detail.
    Mission Control is an operator surface: repo paths are the content, not a
    leak. Only secret-shaped assignments are redacted, and in place.
    """

    if not isinstance(value, str):
        return None
    text = " ".join(value.strip().split())
    if not text:
        return None
    text = TEXT_SECRET_ASSIGNMENT_RE.sub("[redacted secret]", text)
    if len(text) > 500:
        return f"{text[:497]}…"
    return text
