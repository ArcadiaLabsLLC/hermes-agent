"""The persona (agent template) wire rows: one ``agents[]`` row per persona, one
``available_personas[]`` row per profile template, the profile-template memo, the
profile-persona discovery tick, and the label sanitizers those rows pass through.
"""

from __future__ import annotations

import logging
import re
import threading
import time

from agent_runtime.install_roots import paths
from agent_runtime.agents.create.bundled_agents import directory_fields
from agent_runtime.agents.identity.persona_assignments import persona_instance_visibility_ref
from agent_runtime.persona_chat_history.vocabulary import _SECRET_RE
from agent_runtime.agents.identity.persona_lifecycle import is_agent_copy
from agent_runtime.agents.profiles.persona_profiles import effective_toolsets
from agent_runtime.vocabulary import register_process_state, skill_pointer_row
from agent_runtime.skills import skill_pointers
from agent_runtime.install_roots import available_profile_template_summaries as available_profile_templates
from agent_runtime.readiness_demand import READINESS_NOT_CHECKED
from agent_runtime.chat_tools import profile_readiness_for_visibility, resolve_tool_visibility

__layer__ = "stores"

__all__ = [
    "_PROFILE_TEMPLATE_TTL_SECONDS",
    "_agent_summary",
    "available_persona_summary",
    "_display_name_for_profile",
    "_maybe_reconcile_profile_personas",
    "_profile_persona_reconcile_lock",
    "_profile_persona_reconcile_tick",
    "_profile_template_memo",
    "_profile_templates_cached",
    "_safe_model_label",
    "_safe_repo_scope_label",
    "_safe_text",
]

logger = logging.getLogger(__name__)


def _agent_summary(agent, *, include_tool_details: bool = False, readiness=None, home_agent: bool = False):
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
    summary = {
        "persona_id": agent.id,
        "display_name": agent.display_name,
        "role": agent.role,
        "hermes_profile": agent.hermes_profile,
        "profile_readiness": readiness["readiness"],
        "readiness_summary": readiness["summary"],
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
        "model_configured": bool(agent.model),
        "provider_configured": bool(agent.provider),
        "default_model": _safe_model_label(getattr(agent, "model", None)),
        "default_provider": _safe_model_label(getattr(agent, "provider", None)),
        **_first_chat_model(agent),
        "autonomy": agent.autonomy,
        "core_context_files": "enabled" if getattr(agent, "include_core_context_files", False) else "isolated",
        "repo_scope_label": _safe_text(getattr(agent, "repo_scope_label", None)) or _safe_repo_scope_label(getattr(agent, "repo_scope", None)),
        # ``origin`` / ``based_on`` / ``agent_name`` / persona-level ``locally_changed``: the same additive keys
        # the directory rows carry, from their one owner. The directory lists placed instances only, so an
        # agent placed nowhere reaches Eternia with its Eternia mark or Based on line only through this row
        # (RT-FU-AN-AGENT-PLACED-NOWHERE-TELLS-ETERNIA-IT-SHIPS-WITH-ETERNIA-OR-WHAT-IT-IS-BASED-ON).
        **directory_fields(agent),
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
    no instance), so the persona's own model, its profile config's default and the runtime default rank as
    a turn ranks them and Eternia never works the tiers out itself for an agent with no instance yet
    (RT-AN-AGENT-WITH-NO-INSTANCE-YET-PUBLISHES-THE-MODEL-ITS-FIRST-CHAT-RUNS-ON). Both config reads are the
    loader's mtime-cached parse, so a build pays one parse per profile. A resolver failure publishes
    ``None`` (no answer), never a guess.
    """

    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.persona_chat_session import next_turn_model_selection

    try:
        selection = next_turn_model_selection(
            session_db=None, session_id=None, persona=agent, config=load_agent_runtime_config(), instance=None,
        )
    except Exception:
        logger.debug("first-chat model resolution failed for %s", getattr(agent, "id", "?"), exc_info=True)
        selection = {}
    return {
        "effective_model": _safe_model_label(selection.get("effective_model")),
        "effective_provider": _safe_model_label(selection.get("effective_provider")),
    }


# Profile-template discovery re-parses every profile YAML (~0.7s of one
# snapshot core, measured 2026-07-09) and the catalog changes only when the
# operator installs/creates a profile. Same TTL-memo treatment as the skill
# catalog in prompt_observability — observability rows, never authority; a
# new profile appears on the first core built after the TTL lapses.
_PROFILE_TEMPLATE_TTL_SECONDS = 15.0


_profile_template_memo: dict = {"at": 0.0, "rows": None, "fn": None}


def _reset_profile_template_memo() -> None:
    _profile_template_memo.update(rows=None, at=0.0)


register_process_state(__name__, _reset_profile_template_memo, holds=("_profile_template_memo",))


_profile_persona_reconcile_lock = threading.Lock()


_profile_persona_reconcile_tick: dict = {"root": None, "at": 0.0}


def _maybe_reconcile_profile_personas() -> None:
    """Admit new local profiles at most once per root per discovery window.

    A failed scan does not advance the tick, so the next snapshot retries.
    Other snapshot paths still work, with the failure visible in runtime logs.
    """
    root = str(paths.store_root())
    with _profile_persona_reconcile_lock:
        at = time.monotonic()
        if (
            root == _profile_persona_reconcile_tick["root"]
            and at - _profile_persona_reconcile_tick["at"] < _PROFILE_TEMPLATE_TTL_SECONDS
        ):
            return
        try:
            from agent_runtime.agents.profiles.profile_persona_discovery import reconcile_profile_personas

            reconcile_profile_personas()
        except Exception:
            logger.exception("Named Hermes profile auto-discovery failed")
            return
        _profile_persona_reconcile_tick.update(root=root, at=at)


def _profile_templates_cached() -> list:
    """Memo keyed on BOTH the TTL and the fetcher's identity: a
    monkeypatched `available_profile_templates` invalidates the memo
    immediately instead of being masked for a TTL window."""
    import time

    fetcher = available_profile_templates
    now = time.monotonic()
    if (
        _profile_template_memo["rows"] is not None
        and _profile_template_memo["fn"] is fetcher
        and now - _profile_template_memo["at"] < _PROFILE_TEMPLATE_TTL_SECONDS
    ):
        return _profile_template_memo["rows"]
    try:
        rows = list(fetcher())
    except Exception:
        rows = []
    _profile_template_memo["rows"] = rows
    _profile_template_memo["at"] = now
    _profile_template_memo["fn"] = fetcher
    return rows


def available_persona_summary(agents) -> list[dict]:
    """One placeable row per profile template, carrying the spellings that work.

    The launcher's Presets lane takes ``persona_id`` off these rows verbatim
    into ``runtime.agent.create`` -> ``--persona``, so a row that advertises a
    spelling the CLI's own authority withholds places something the operator did
    not choose. ``profile_<name>`` is exactly such a spelling for a profile that
    TWO personas declare: it still parses (decision D-U1 exempts every
    ``profile_`` id from the roster check) but ``profile_persona_resolution``
    returns no match for an ambiguously-owned profile, so the resolver
    synthesises a persona with config defaults and NO toolsets — a different
    agent from the id printed beside it.

    So the spellings come from :func:`agent_create.accepted_persona_spellings`,
    the one authority for "how may an operator name this row", asked once per
    OWNER of the profile. Three shapes fall out of that, and the third is why
    this function still has to think:

    * two or more owners — the authority answers each owner's bare id and
      withholds ``profile_<name>``, so the row advertises the ids and not the
      profile spelling.
    * exactly one owner — bare id first, then ``profile_<name>``, which inherits
      that owner's defaults.
    * no owner at all — the template-only placement lane the launcher's library
      exists for. The per-persona authority cannot answer it (there is no
      persona to key on) and its synthesis is INTENDED here, so the row supplies
      ``profile_<name>`` itself and the list is never empty.

    A profile that is the home of a copy the person made — an independent copy
    (the persona store's record pairs ``agent_<digest>`` with ``agent-<digest>``)
    or a duplicate (its persona records ``based_on``),
    :func:`persona_lifecycle.is_agent_copy` — is no template: it is that agent,
    already listed, and placing it again would offer a second door to it (rows
    ``RT-A-COPYS-OWN-PROFILE-IS-LISTED-AS-A-PROFILE-TEMPLATE`` and
    ``RT-A-DUPLICATE-YOU-MADE-MAY-ALSO-BE-LISTED-AS-A-PROFILE-TEMPLATE``, reviews
    w1118a.52 D3 and w1118a.53 D10: the runtime decides what a template is,
    never a name rule in Eternia).

    ``backs_persona_id`` follows the same rule for the same reason. It used to
    be built by a dict comprehension keyed on profile name, which silently kept
    whichever owner iterated LAST; a row that names one of two owners as the
    persona it places is the same lie in a different field.
    """

    templates = _profile_templates_cached()
    if not templates:
        return []
    # Local import: ``agent_create`` reaches into the CLI's persona resolver,
    # and snapshot builds must not pay that import when there are no templates.
    from agent_runtime.agents.create.agent_create.request import accepted_persona_spellings

    roster = list(agents or [])
    owners_by_profile: dict[str, list] = {}
    for agent in roster:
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
        item = {
            "persona_id": f"profile_{profile_name}",
            "display_name": _display_name_for_profile(profile_name),
            "role": "profile",
            "hermes_profile": profile_name,
            "source": "hermes_profile",
            "template_only": True,
            "profile_readiness": "available",
        }
        description = _safe_text(str(getattr(template, "description", "") or ""))
        if description:
            item["description"] = description
        owners = owners_by_profile.get(profile_name, [])
        spellings: list[str] = []
        for owner in owners:
            for spelling in accepted_persona_spellings(owner, roster):
                if spelling and spelling not in spellings:
                    spellings.append(spelling)
        item["persona_spellings"] = spellings or [item["persona_id"]]
        if len(owners) == 1:
            item["backs_persona_id"] = str(getattr(owners[0], "id", "") or "")
        summaries.append(item)
    return summaries


def _display_name_for_profile(profile_name: str) -> str:
    words = [part for part in re.split(r"[-_\s]+", profile_name.strip()) if part]
    return " ".join(part[:1].upper() + part[1:] for part in words) or profile_name


def _safe_repo_scope_label(value):
    if not value:
        return None
    text = str(value).replace("\\", "/").rstrip("/")
    name = text.rsplit("/", 1)[-1]
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", name).strip("-._")[:64] or None


def _safe_model_label(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.:/@+-]{1,220}", text):
        return None
    return text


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
    text = _SECRET_RE.sub("[redacted secret]", text)
    if len(text) > 500:
        return f"{text[:497]}…"
    return text
