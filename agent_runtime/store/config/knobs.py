"""The per-turn ROOT-config readers: the chat-lane restore list, the workdir, the ``mission_chat_*`` knobs and the
redaction mode.

Map: ``agent_runtime/store/config/__init__.py``.
"""

from __future__ import annotations

import logging

from agent_runtime.store.config.schema import OBSERVE, STRICT, normalize_dispatch_session_policy, normalize_redaction_mode
from agent_runtime.store.runtime_config import MissionChatConfig
from typing import Any, Callable

from agent_runtime.vocabulary import persona_id_aliases
from agent_runtime.vocabulary import optional_str
from agent_runtime.store.config.loader import (
    harness_root_config_path,
    load_agent_runtime_config,
    load_root_runtime_config,
)
from agent_runtime.store.config.persona_records import _expand_machine_root_tokens
from agent_runtime.store.config.schema import AgentRuntimeConfig
from agent_runtime.store.config.sections import _compaction_threshold_tokens, _string_list

logger = logging.getLogger(__name__)

__layer__ = "policy"


def _root_knob(cfg: AgentRuntimeConfig | None, name: str, coerce: Callable[[Any], Any]) -> Any:
    """One ``mission_chat.<name>`` knob: from ``cfg`` when one is given, else from
    the ROOT config (harness-wide policy — see :func:`harness_root_config_path`).

    The six ``mission_chat_*`` readers below are this one shape; a root-config
    fault degrades to the built-in default rather than failing the turn. Every
    ``name`` read here is on ``schema.ROOT_ONLY_CONFIG_KEYS`` (the one root-only
    list), so a profile copy of it is reported, not silently dead.
    """

    default = getattr(MissionChatConfig(), name)
    if cfg is not None:
        return coerce(getattr(cfg.mission_chat, name, default))
    try:
        return coerce(getattr(load_root_runtime_config().mission_chat, name))
    except Exception:  # pragma: no cover - defensive; a config fault must not kill a turn
        logger.debug("mission_chat %s load failed; using the built-in default", name, exc_info=True)
        return default


def _compaction_knob(value: Any) -> int:
    return _compaction_threshold_tokens(value, MissionChatConfig().compaction_threshold_tokens)


def _dispatch_policy_knob(value: Any) -> str:
    return normalize_dispatch_session_policy(value, MissionChatConfig().dispatch_session_policy)


def chat_lane_restore_toolsets(persona_id: str, cfg: AgentRuntimeConfig | None = None) -> list[str]:
    """Per-persona operator override for the chat-lane toolset cost policy.

    Read from ``agent_runtime.personas.<id>.chat_lane_restore_toolsets`` in
    the ROOT ``config.yaml`` (see :func:`harness_root_config_path` — this is
    harness-global operator policy, and an active profile's own config must
    not shadow it): a list of toolsets to RESTORE onto that persona's
    operator / mission chat lane after the default policy
    (``chat_lane_toolsets.DEFAULT_CHAT_LANE_EXCLUDED_TOOLSETS``) would exclude
    them (browser / vision / heavy-dev). Restore is un-exclusion, not a grant —
    a restored toolset is only kept if the persona's own DECLARED toolsets
    already resolved it into the lane. There is no role backstop behind that:
    S61/S64 made profile/persona declarations the sole capability authority and
    ``personas.validate_toolsets`` carries no role ceiling, so the intersection
    IS the whole guarantee. See ``chat_lane_toolsets``' module docstring.

    Honors the legacy ``alice_supervisor`` ⇄ ``neko_supervisor`` alias so an
    older config keyed on either name is respected. Absent / malformed → ``[]``
    (the default policy applies unchanged)."""

    persona_id = str(persona_id or "").strip()
    if not persona_id:
        return []
    cfg = cfg or load_agent_runtime_config(harness_root_config_path())
    personas = cfg.personas if isinstance(getattr(cfg, "personas", None), dict) else {}
    keys = [persona_id, *persona_id_aliases(persona_id)]
    for key in keys:
        raw = personas.get(key)
        if isinstance(raw, dict) and "chat_lane_restore_toolsets" in raw:
            return _string_list(raw.get("chat_lane_restore_toolsets"))
    return []


def chat_lane_defer_tools(persona_id: str, cfg: AgentRuntimeConfig | None = None) -> list[str]:
    """Per-persona chat-lane DEFER list: tools that leave the eager array for the bridge listing.

    Read from ``agent_runtime.personas.<id>.chat_lane_defer_tools`` in the ROOT
    ``config.yaml``, for the reason :func:`chat_lane_restore_toolsets` gives. Unlike the
    toolset cost policy it is posture-independent — ``unbounded`` does not bypass it —
    because deferring removes nothing: a deferred tool is still listed by name in
    ``tool_search``'s description and called through ``tool_call``
    (``agent_runtime.chat_tools.chat_lane_defer``). It is never a grant either: a name the lane's
    toolsets did not produce defers nothing. Absent / malformed → ``[]``."""

    persona_id = str(persona_id or "").strip()
    if not persona_id:
        return []
    cfg = cfg or load_agent_runtime_config(harness_root_config_path())
    personas = cfg.personas if isinstance(getattr(cfg, "personas", None), dict) else {}
    for key in (persona_id, *persona_id_aliases(persona_id)):
        raw = personas.get(key)
        if isinstance(raw, dict) and "chat_lane_defer_tools" in raw:
            return _fold_renamed_tools(_string_list(raw.get("chat_lane_defer_tools")))
    return []


#: Tool names an upstream release folded into one tool, old -> new. A persona defer list
#: written before the fold names the old tools; read literally it defers nothing and the
#: folded tool rides eager. v0.22.2 folded the five vault verbs into ``browser_vault``.
_FOLDED_TOOL_NAMES = dict.fromkeys(
    ("browser_vault_list", "browser_vault_unlock", "browser_vault_fill",
     "browser_vault_save_login", "browser_vault_enter_code"),
    "browser_vault",
)


def _fold_renamed_tools(names: list[str]) -> list[str]:
    """Map each pre-fold name to the tool that replaced it, first occurrence kept."""

    return list(dict.fromkeys(_FOLDED_TOOL_NAMES.get(n, n) for n in names))


def mission_chat_compaction_threshold_tokens(cfg: AgentRuntimeConfig | None = None) -> int:
    """The chat-lane compaction cap in tokens; ``0`` ⇒ no lane cap.

    Harness-wide operator policy, so it loads through
    :func:`load_root_runtime_config` for exactly the reason
    :func:`mission_chat_default_max_seconds` documents — one sticky-active
    profile's own ``config.yaml`` must not decide when every OTHER profile's
    threads compact. A config fault degrades to the shipped default rather than
    failing the turn.
    """

    return _root_knob(cfg, "compaction_threshold_tokens", _compaction_knob)


def mission_chat_clarify_token_binding(cfg: AgentRuntimeConfig | None = None) -> bool:
    """Whether a clarify answer is bound to its question's thread by token.

    Mirrors :func:`mission_chat_dispatch_session_policy` exactly, and for the
    same reason: this decides how EVERY profile's clarify round-trips thread, so
    it is harness-wide operator policy read from the ROOT config, and a config
    fault degrades to the built-in default (``True``) rather than failing the
    turn. The gate is checked at the two seams that matter — minting a ticket
    when a turn asks a question, and resolving an echoed token when a turn
    answers one — so flipping it off returns the lane to today's precedence with
    no migration and nothing to unwind."""

    return _root_knob(cfg, "clarify_token_binding", bool)


#: The S4 A/B flag (lane h-prompt-surface, ruling R4): the ROOT ``config.yaml`` key
#: ``agent_runtime.mission_chat.lean_operative_rules``. Read RAW, not through
#: ``MissionChatConfig``: that dataclass rides the ``runtime_config`` wire via
#: ``asdict(cfg)``, and an A/B switch is not a snapshot field.
LEAN_OPERATIVE_RULES_KEY = ("agent_runtime", "mission_chat", "lean_operative_rules")


def mission_chat_lean_operative_rules() -> bool:
    """Whether the chat lane serves the deduped operative rules. Default False.

    Off is today's prompt byte for byte. On drops the rules the upstream
    foundation already states and moves the ``agent_chat_send`` threading
    bullets to that tool's describe doc (``agent_runtime/chat_tools/tool_full_descriptions.py``).
    Harness-wide, so ROOT config only; a fault reads as off.
    """

    try:
        from agent_runtime.store.parse_cache import cached_yaml_file

        node: Any = cached_yaml_file(harness_root_config_path(), default=None)
        for key in LEAN_OPERATIVE_RULES_KEY:
            node = node.get(key) if isinstance(node, dict) else None
        return node is True
    except Exception:  # pragma: no cover - defensive; a config fault must not change the prompt
        logger.debug("lean_operative_rules load failed; serving the full rules", exc_info=True)
        return False


def mission_chat_dispatch_session_policy(cfg: AgentRuntimeConfig | None = None) -> str:
    """Which thread a dispatch lands in when the caller names none.

    Harness-wide operator policy, so it loads through
    :func:`load_root_runtime_config` for the same reason the budget default
    does — a sticky-active profile's own ``config.yaml`` must not be able to
    change how every OTHER profile's dispatches thread. A config fault degrades
    to the built-in default rather than failing the turn.

    The precedence rule (explicit ``session_id`` / ``new_session`` always wins
    over this) is decided in one place:
    :func:`agent_runtime.running_work.dispatch.dispatch_session_policy.resolve_dispatch_session_decision`."""

    return _root_knob(cfg, "dispatch_session_policy", _dispatch_policy_knob)


def mission_chat_default_max_seconds(cfg: AgentRuntimeConfig | None = None) -> float:
    """The wall budget a mission-chat turn gets when ``--max-seconds`` is absent.

    Harness-wide operator policy, so it loads through
    :func:`load_root_runtime_config` — a sticky-active profile's own
    ``config.yaml`` must not be able to shorten (or extend) every other
    profile's turns (the same shadowing bug :func:`harness_root_config_path`
    documents for ``chat_lane_restore_toolsets``). A config fault degrades to
    the historical default rather than failing the turn."""

    return _root_knob(cfg, "default_max_seconds", float)


def resolve_mission_chat_max_seconds(
    requested: float | None, cfg: AgentRuntimeConfig | None = None
) -> float:
    """The wall budget one mission-chat turn gets — the precedence chokepoint.

    An explicit request (the CLI's ``--max-seconds``, a relay hop's chosen
    window) ALWAYS wins, including a value outside the config clamp: the clamp
    guards a deployment-wide default from a fat-fingered stanza, it is not a cap
    on a caller who states a number. Only ``None`` — "no opinion" — falls through
    to :func:`mission_chat_default_max_seconds`.

    One function so the precedence is decided in one place; the parser default is
    ``None`` precisely so "absent" and "explicitly 240" remain distinguishable.
    """

    if requested is None:
        return mission_chat_default_max_seconds(cfg)
    try:
        value = float(requested)
    except (TypeError, ValueError):
        return mission_chat_default_max_seconds(cfg)
    return value if value > 0 else mission_chat_default_max_seconds(cfg)


def resolve_mission_chat_turn_seconds(
    requested: float | None, *, attended: bool, cfg: AgentRuntimeConfig | None = None
) -> float | None:
    """The wall budget one mission-chat turn runs under, or ``None`` for no wall clock.

    Owner ruling 2026-11-12 (``RT-CHAT-TURN-FOUR-MINUTE-CLOCK``): a turn a person sent and is
    watching (``attended`` — :func:`agent_runtime.chat_turn.engine.turn_attendance.attended_for_requester`) runs with
    no wall clock unless its caller states one; the step cap, the stream-stall retries and the
    operator's Stop are its backstops, as on upstream's CLI. A number the caller states is honoured
    on every turn, and an unattended turn (a relay, a dispatch, a schedule, a Work pass) that states
    none keeps :func:`mission_chat_default_max_seconds`.
    """

    # MUTATION: drop ``attended and`` (or return the default here) and
    # test_mission_chat_budget_default's "attended turn has no wall clock" rows redden.
    if attended and _stated_positive_seconds(requested) is None:
        return None
    return resolve_mission_chat_max_seconds(requested, cfg)


def _stated_positive_seconds(requested: object) -> float | None:
    if requested is None or isinstance(requested, bool):
        return None
    try:
        value = float(requested)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def mission_chat_dispatch_max_seconds(cfg: AgentRuntimeConfig | None = None) -> float:
    """The wall budget a DETACHED dispatch's target turn gets.

    Loads through :func:`load_root_runtime_config` for exactly the reason
    :func:`mission_chat_default_max_seconds` documents — a sticky-active
    profile's own ``config.yaml`` must not be able to change how every other
    profile's background work is budgeted — and degrades to the built-in
    default rather than failing the dispatch."""

    return _root_knob(cfg, "dispatch_max_seconds", float)


def mission_chat_dispatch_max_concurrent(cfg: AgentRuntimeConfig | None = None) -> int:
    """How many detached dispatches may run at once (executor width)."""

    return _root_knob(cfg, "dispatch_max_concurrent", int)


def resolve_mission_chat_dispatch_max_seconds(
    requested: float | None, cfg: AgentRuntimeConfig | None = None
) -> float:
    """The DETACHED-dispatch budget precedence chokepoint.

    Mirrors :func:`resolve_mission_chat_max_seconds` exactly — an explicit
    caller-stated number always wins, ``None`` falls through to config — so the
    two lanes cannot drift into two different precedence rules. It is a separate
    function rather than a flag on the first because they resolve DIFFERENT
    config keys, and collapsing them behind a boolean is precisely the
    fragile-flag shape this repo's rulings forbid."""

    if requested is None:
        return mission_chat_dispatch_max_seconds(cfg)
    try:
        value = float(requested)
    except (TypeError, ValueError):
        return mission_chat_dispatch_max_seconds(cfg)
    return value if value > 0 else mission_chat_dispatch_max_seconds(cfg)


def mission_chat_workdir(persona_id: str, cfg: AgentRuntimeConfig | None = None) -> str | None:
    """Per-persona repo grounding for the mission-chat lane.

    Read from ``agent_runtime.personas.<id>.workdir`` in the ROOT
    ``config.yaml`` (see :func:`harness_root_config_path`): an absolute
    directory the persona's chat turns run in, so its ``terminal`` / ``file``
    tools resolve relative paths against a real repo instead of whatever cwd the
    serve process happens to hold (G6). ``${roots.…}`` machine tokens are
    expanded here, exactly like ``repo_scope``, so the stanza stays portable
    across machines; an unresolvable token is left literal and surfaces as a
    typed ``mission_chat_workdir_unresolved`` row rather than a fabricated path.

    Honors the legacy ``alice_supervisor`` ⇄ ``neko_supervisor`` alias.
    Absent / blank → ``None`` (the lane keeps the process cwd, unchanged).
    Resolution of the whole ladder (config → workspace pointer → repo_scope →
    cwd) lives in :mod:`agent_runtime.chat_turn.engine.mission_chat_workdir`; this only reads the
    key."""

    persona_id = str(persona_id or "").strip()
    if not persona_id:
        return None
    cfg = cfg or load_agent_runtime_config(harness_root_config_path())
    personas = cfg.personas if isinstance(getattr(cfg, "personas", None), dict) else {}
    keys = [persona_id, *persona_id_aliases(persona_id)]
    for key in keys:
        raw = personas.get(key)
        if isinstance(raw, dict) and "workdir" in raw:
            value = optional_str(raw.get("workdir"))
            if value is None:
                return None
            return _expand_machine_root_tokens(
                value, field=f"agent_runtime.personas.{key}.workdir"
            )
    return None


#: ``agent_runtime.scheduler.max_parallel`` in the ROOT config: how many scheduled turns may be in flight.
SCHEDULER_MAX_PARALLEL_KEY = ("agent_runtime", "scheduler", "max_parallel")


def scheduler_max_parallel(default: int) -> int:
    """The serve scheduler's cap on scheduled turns in flight; ``0`` is unlimited (dispatcher plan §2.3).

    Harness-wide, so ROOT config only, read at call time (each tick). Absent, negative, a bool or not an
    integer reads as ``default`` (the scheduler's built-in 4); a config fault reads as ``default`` too.
    """

    try:
        from agent_runtime.store.parse_cache import cached_yaml_file

        node: Any = cached_yaml_file(harness_root_config_path(), default=None)
        for key in SCHEDULER_MAX_PARALLEL_KEY:
            node = node.get(key) if isinstance(node, dict) else None
    except Exception:  # pragma: no cover - defensive; a config fault must not stop the scheduler
        logger.debug("scheduler.max_parallel load failed; using the built-in cap", exc_info=True)
        return default
    if isinstance(node, bool) or not isinstance(node, int) or node < 0:
        return default
    return node


def redaction_mode(config: Any | None = None) -> str:
    """The root config's redaction mode (``strict`` when the config cannot be read)."""
    if config is None:
        try:
            config = load_root_runtime_config()
        except Exception:
            return STRICT
    return normalize_redaction_mode(getattr(config, "redaction_mode", STRICT))


def redaction_observe_enabled(config: Any | None = None) -> bool:
    return redaction_mode(config) == OBSERVE
