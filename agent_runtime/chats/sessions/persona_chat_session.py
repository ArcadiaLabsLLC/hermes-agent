"""The persona chat's session row: owner, chat model override, effective model, native history tip.

Separate because it is the one reader/writer of the session DB row a chat is
bound to; the actor prewarm reads the same helpers so its signature matches.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import conversation_messages, session_record_row
from persistence.conversation.messages import ConversationRequest

import hashlib
import json
import logging

from agent_runtime.vocabulary import emit_json
from agent_runtime.agents import PersonaInstanceStore, canonical_persona_instance_id, chat_session_owner_instance_id, personas_equal
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.agents import load_chat_moves
from agent_runtime.chats.sessions.persona_chat_continuity import native_history_revision
from agent_runtime.chats.sessions.persona_chat_continuity.wire import (
    native_history_revision_of,
    native_history_revision_of_safe,
)
from agent_runtime.chats.sessions.persona_chat_continuity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.chats.sessions.chat_model_override import safe_chat_model_override_value

__layer__ = "stores"
__all__ = [
    "MODEL_SELECTION_RECEIPT",
    "TURN_EFFORT_RECEIPT",
    "TURN_MODEL_RECEIPT",
    "_chat_effective_model_payload",
    "_chat_model_override_from_config",
    "explicit_root_owner",
    "persona_chat_bound_owner",
    "persona_chat_native_history",
    "persona_chat_native_read",
    "persona_chat_native_revision",
    "persona_chat_native_revision_of_read",
    "persona_chat_native_tip",
    "persona_chat_session_owner",
    "recorded_chat_holder",
    "_resolve_chat_model_override",
    "resolve_turn_model_selection",
    "chat_session_model_config",
    "chat_model_source",
    "log_model_selection",
    "next_turn_model_selection",
    "reasoning_effort_label",
]


# Session creation and durability belong to ``persona_chat_durability``.

_logger = logging.getLogger(__name__)

#: One INFO line per admitted chat turn: the model it runs and the cascade tier
#: that chose it (``override`` = this chat's session override, ``instance`` =
#: the agent's instance override, ``profile`` = the persona/profile default).
TURN_MODEL_RECEIPT = "chat_turn_model root=%s provider=%s model=%s source=%s"

#: One INFO line per model write verb, applied or refused: which verb, which
#: target, the scope asked for, the choice, and the store the choice landed in.
MODEL_SELECTION_RECEIPT = (
    "model_selection verb=%s target=%s scope=%s chosen=%s outcome=%s saved=%s"
)


_CHAT_MODEL_OVERRIDE_CONFIG_KEY = "mission_control_chat_model_override"


def _session_row(session_db, session_id: str | None) -> dict[str, object]:
    if session_db is None or not session_id:
        return {}
    try:
        raw = session_record_row(session_db, session_id)
    except Exception:
        return {}
    return dict(raw) if isinstance(raw, dict) else {}


def chat_model_fingerprint(session_id, config):
    override = config.get(_CHAT_MODEL_OVERRIDE_CONFIG_KEY)
    if not session_id or not isinstance(override, dict) or not override.get("model"):
        return None
    encoded = json.dumps(override, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(session_id.encode()).hexdigest(), hashlib.sha256(encoded).hexdigest()


def effective_chat_config(session_id, config):
    """Resolve the exact override retired by an atomic agent default change.

    The effort tier is independent. No session write follows the instance
    commit, and the next explicit chat selection gets its own identity.
    """
    identity = chat_model_fingerprint(session_id, config)
    instance = config.get("persona_instance_id")
    if identity and instance and PersonaInstanceStore.chat_model_reset(instance, *identity):
        override = config[_CHAT_MODEL_OVERRIDE_CONFIG_KEY]
        config = dict(config)
        if override.get("reasoning_effort"):
            config[_CHAT_MODEL_OVERRIDE_CONFIG_KEY] = dict(override, provider=None, model=None)
        else:
            config.pop(_CHAT_MODEL_OVERRIDE_CONFIG_KEY)
    return config


def chat_session_model_config(session_db, session_id: str | None) -> dict[str, object]:
    return effective_chat_config(session_id, _stored_model_config(session_db, session_id))


def _stored_model_config(session_db, session_id):
    raw = _session_row(session_db, session_id)
    model_config = raw.get("model_config")
    if isinstance(model_config, dict):
        return dict(model_config)
    if isinstance(model_config, str) and model_config.strip():
        try:
            decoded = json.loads(model_config)
        except Exception:
            return {}
        if isinstance(decoded, dict):
            return decoded
    return {}


def recorded_chat_holder(session_id, config):
    """The recorded holder before alias resolution, including the move ledger's sole exception."""
    config_source = safe_assignment_token(config.get("source"))
    if config_source and config_source != PERSONA_CHAT_SESSION_SOURCE:
        return None

    metadata_owner = safe_assignment_token(config.get("persona_instance_id")) or None
    structural_owner = chat_session_owner_instance_id(session_id)
    if metadata_owner and structural_owner and metadata_owner != structural_owner:
        if load_chat_moves().get(safe_assignment_text(session_id, limit=200) or "") != metadata_owner:
            return None
    return metadata_owner or structural_owner


def persona_chat_session_owner(session_db, session_id: str | None) -> str | None:
    """Resolve the immutable owner of a canonical persona-chat transcript.

    SessionDB's typed ``source`` column is the authority that makes a row a
    persona chat.  Older rows predate the duplicated ownership fields in
    ``model_config``; their server-minted id still carries the exact instance
    owner.  Requiring the duplicate field made those rows visible through the
    history projection but impossible to open or message.

    New rows persist both forms.  If both are present they must agree, so a
    corrupt metadata write cannot reassign another instance's transcript — the
    one exception is a chat the move lane moved to another instance of its agent
    (``persona_chat_move.move_chat``): the metadata may then name the instance
    the move ledger (``persona_assignments.chat_moves``) records, and no other.
    """

    raw = _session_row(session_db, session_id)
    if safe_assignment_token(raw.get("source")) != PERSONA_CHAT_SESSION_SOURCE:
        return None
    config = chat_session_model_config(session_db, session_id)
    owner = recorded_chat_holder(session_id, config)
    if not owner:
        return None

    # Retired singleton/operator ids are recorded as durable aliases during
    # persona-instance reconciliation.  Resolve those aliases here so history,
    # open and send all name the same current instance authority.
    try:
        from agent_runtime.agents import load_persona_instance_aliases

        aliases = load_persona_instance_aliases()
    except Exception:
        aliases = {}
    seen: set[str] = set()
    while owner in aliases and owner not in seen:
        seen.add(owner)
        owner = aliases[owner]
    return canonical_persona_instance_id(owner) or owner


def explicit_root_owner(
    session_db, session_id: str | None, *, instance_store, persona_instance_id: str | None, persona_id
) -> str | None:
    """The instance owning an explicitly named chat root when it belongs to this target, else None.

    The owner is ``persona_chat_session_owner``'s; an owner row the store cannot read counts as no
    owner. Persona spelling has ONE authority on both sides (``personas_equal``): comparing a token
    form with a colon form once refused every agent-to-agent reply for a profile persona as foreign
    (2026-08-24, dispatch-2540634d5cf3).

    A caller's instance pin is an identity check on the very field ownership is defined by, so it is
    authoritative about OWNERSHIP but not about WHOSE BRAIN RUNS: *persona_id* picked this turn's
    persona, model and profile, and a pin naming the owner while the caller named a different persona
    would run that persona inside this instance's thread. The pin therefore overrides the persona
    check only where the owner row's persona is missing or unreadable (the F1 note in the guard tests).
    """

    owner = persona_chat_session_owner(session_db, session_id)
    owner_instance = None
    try:
        owner_instance = instance_store.get(owner) if owner else None
    except Exception:
        owner_instance = None
    owner_persona = getattr(owner_instance, "persona_id", None)
    pin_proves_ownership = bool(persona_instance_id) and owner == persona_instance_id
    owner_persona_known = bool(safe_assignment_token(owner_persona))
    persona_ok = personas_equal(owner_persona, persona_id) or (
        pin_proves_ownership and not owner_persona_known
    )
    if (
        not owner
        or owner_instance is None
        or not persona_ok
        or (persona_instance_id and owner != persona_instance_id)
    ):
        return None
    return owner


def persona_chat_bound_owner(session_id: str | None) -> str | None:
    """Resolve a uniquely bound root when its canonical transcript is gone.

    This is deliberately narrower than trusting a caller-supplied instance id:
    the persisted instance binding itself must name the exact root, and an
    ambiguous binding is treated as unowned.  It preserves safe cleanup of a
    stale binding without permitting a foreign-root delete.
    """

    exact_session = safe_assignment_text(session_id, limit=240)
    if not exact_session:
        return None
    matches = []
    try:
        instances = PersonaInstanceStore().list_all()
    except Exception:
        return None
    for instance in instances:
        bound = safe_assignment_text(getattr(instance, "default_chat_session_id", None), limit=240)
        if bound == exact_session:
            matches.append(safe_assignment_token(getattr(instance, "id", None)))
    unique = {item for item in matches if item}
    return next(iter(unique)) if len(unique) == 1 else None


def _persist_chat_model_override(
    *,
    session_db,
    session_id: str | None,
    override: dict[str, object] | None,
) -> dict[str, object]:
    if session_db is None or not session_id:
        return _apply_chat_model_override({}, override)
    from agent_runtime.store import chat_root_config_lock
    from persistence.conversation.sessions import ReplaceSessionConfig

    # Read and replace under the root's config lock: a standing rule (or any key) written between the
    # read and the replace would otherwise be overwritten by this stale copy.
    # MUTATION: drop this lock and test_a_model_select_racing_a_rule_set_keeps_both reddens.
    with chat_root_config_lock(session_id):
        current = _apply_chat_model_override(chat_session_model_config(session_db, session_id), override)
        session_db.sessions.replace_session_config(
            session_id, ReplaceSessionConfig(model_config=current, model=(override or {}).get("model") or None)
        )
    return current


def _apply_chat_model_override(current: dict[str, object], override: dict[str, object] | None) -> dict[str, object]:
    if override is not None:
        if override.get("clear") is True:
            current.pop(_CHAT_MODEL_OVERRIDE_CONFIG_KEY, None)
        else:
            if "reasoning_effort" not in override:
                # A model-only write (a turn's own --provider/--model, a picker choice) keeps
                # the chat's effort tier; only an explicit effort or a clear moves it.
                kept = (_chat_model_override_from_config(current) or {}).get("reasoning_effort")
                override = {**override, "reasoning_effort": kept} if kept else override
            current[_CHAT_MODEL_OVERRIDE_CONFIG_KEY] = override
    return current


def _chat_model_override_from_config(model_config: dict[str, object]) -> dict[str, object] | None:
    raw = model_config.get(_CHAT_MODEL_OVERRIDE_CONFIG_KEY)
    if not isinstance(raw, dict):
        return None
    provider = safe_chat_model_override_value(raw.get("provider"), field="provider")
    model = safe_chat_model_override_value(raw.get("model"), field="model")
    effort = _chat_reasoning_effort(raw.get("reasoning_effort"))
    if not provider and not model and not effort:
        return None
    return {
        "schema_version": 1,
        "provider": provider,
        "model": model,
        "reasoning_effort": effort,
        "source": safe_assignment_text(raw.get("source"), limit=80) or "session",
        "scope": "mission_control_chat_session",
        "updated_at": safe_assignment_text(raw.get("updated_at"), limit=80) or None,
    }


def _chat_reasoning_effort(value) -> str | None:
    """A stored chat-tier effort, or ``None``: an unreadable value is ignored, never run."""

    if not isinstance(value, str):
        return None
    from agent_runtime.agents import normalize_reasoning_effort_override

    try:
        return normalize_reasoning_effort_override(value)
    except ValueError:
        return None


def _resolve_chat_model_override(
    *,
    session_db,
    session_id: str | None,
    requested_override: dict[str, object] | None,
) -> dict[str, object] | None:
    model_config = _persist_chat_model_override(
        session_db=session_db,
        session_id=session_id,
        override=requested_override,
    )
    return _chat_model_override_from_config(model_config)


def _chat_effective_model_payload(
    *,
    persona,
    config,
    override: dict[str, object] | None,
    instance=None,
) -> dict[str, object]:
    """Effective-model cascade for one chat turn.

    Tiers (highest wins): chat-session override > instance override >
    persona default > agent_runtime config default. Reasoning effort cascades the
    same way: the chat's own effort > the instance's > the profile's. ``default_*`` stays the
    persona/config tier so the instance tier is reported honestly instead of
    being folded in silently; ``agent_*`` is what future turns/runs of THIS
    agent use when no chat override is active.
    """
    default_provider = getattr(persona, "provider", None) or getattr(config, "default_provider", None)
    default_model = getattr(persona, "model", None) or getattr(config, "default_model", None)
    from agent_runtime.agents import resolve_persona_profile, persona_profile_context
    # An instance whose persona left the roster still gets a summary; it has no
    # profile to scope into, so only the instance and config tiers apply.
    binding = resolve_persona_profile(persona) if persona is not None else None
    chat_effort = (override or {}).get("reasoning_effort")
    effort = chat_effort or getattr(instance, "reasoning_effort", None)
    reasoning = None
    if binding is not None and binding.readiness == "ready":
        with persona_profile_context(binding):
            if not default_model or not default_provider:
                from agent_runtime.store import load_agent_runtime_config
                profile_config = load_agent_runtime_config()
                default_model = default_model or profile_config.default_model
                default_provider = default_provider or profile_config.default_provider
            effective_model = ((override or {}).get("model") or getattr(instance, "model", None)
                               or default_model)
            reasoning = reasoning_config_for(effort, effective_model)
    elif effort:
        from hermes_constants import parse_reasoning_effort
        reasoning = parse_reasoning_effort(effort)
    instance_provider = getattr(instance, "provider", None) if instance is not None else None
    instance_model = getattr(instance, "model", None) if instance is not None else None
    agent_provider = instance_provider or default_provider
    agent_model = instance_model or default_model
    provider = (override or {}).get("provider") or agent_provider
    model = (override or {}).get("model") or agent_model
    from agent_runtime.providers import turn_api_mode
    from agent_runtime.providers import ReasoningCapabilities, reasoning_capabilities

    # The agent tier's api_mode belongs to the agent tier's provider: a chat override onto
    # another provider derives its own (RT-CONV-MODEL-SELECT-STALE-API-MODE). The run
    # (``persona_runtime``), the prewarm and the runtime signature read this one answer.
    tier_api_mode = getattr(instance, "api_mode", None) or getattr(persona, "api_mode", None)
    effective_api_mode = turn_api_mode(agent_provider, tier_api_mode, provider, model)
    capabilities = ReasoningCapabilities(provider, model)
    if binding is not None and binding.readiness == "ready":
        with persona_profile_context(binding):
            from hermes_cli.config import load_config

            profile_config = load_config() or {}
            model_config = profile_config.get("model") or {}
            api_mode = turn_api_mode(agent_provider, getattr(instance, "api_mode", None) or (
                model_config.get("api_mode") if isinstance(model_config, dict) else None), provider, model)
            capabilities = reasoning_capabilities(
                provider, model, api_mode=api_mode,
                default_effort=reasoning_effort_label(reasoning_config_for(None, model)),
                config=profile_config,
                base_url=getattr(instance, "base_url", None) or (
                    model_config.get("base_url") if isinstance(model_config, dict) else None),
            )
    elif binding is None:
        capabilities = reasoning_capabilities(provider, model, api_mode=turn_api_mode(
            agent_provider, getattr(instance, "api_mode", None), provider, model))
    return {
        "default_provider": default_provider,
        "default_model": default_model,
        "instance_provider": instance_provider,
        "instance_model": instance_model,
        "agent_provider": agent_provider,
        "agent_model": agent_model,
        "chat_provider": (override or {}).get("provider"),
        "chat_model": (override or {}).get("model"),
        "effective_provider": provider,
        "effective_model": model,
        "effective_api_mode": effective_api_mode,
        "effective_reasoning_effort": reasoning_effort_label(reasoning),
        "chat_reasoning_effort": chat_effort,
        "reasoning_effort_source": ("conversation" if chat_effort else "instance" if effort
                                    else "profile" if reasoning else "default"),
        "reasoning_capabilities": capabilities.wire(),
        "model_is_default": not bool(override and ((override.get("provider") or "") or (override.get("model") or ""))),
        "model_is_instance_override": bool(instance_provider or instance_model),
        "scope": "mission_control_chat_session",
    }


def chat_model_source(selection: dict[str, object]) -> str:
    """The cascade tier that chose ``effective_model``: override | instance | profile."""

    if selection.get("chat_provider") or selection.get("chat_model"):
        return "override"
    if selection.get("instance_provider") or selection.get("instance_model"):
        return "instance"
    return "profile"


def resolve_turn_model_selection(
    *,
    session_db,
    session_id: str | None,
    requested_override: dict[str, object] | None,
    persona,
    config,
    instance,
    turn_override: dict[str, object] | None = None,
) -> dict[str, object]:
    """The model ONE chat turn runs: apply the turn's own override request, read
    the session's stored one, fold the cascade (:func:`_fold_turn_model`), and receipt the result.

    ``turn_override`` (RT-CHAT-TURN-MODEL-AND-REDO, ``_requested_turn_model``) is folded over the
    stored override for this turn only: nothing is written, so the next turn runs on the chat's own."""

    override = _resolve_chat_model_override(
        session_db=session_db, session_id=session_id, requested_override=requested_override,
    )
    if turn_override:
        override = {**(override or {}), **turn_override}
    selection = _fold_turn_model(session_db=session_db, session_id=session_id, override=override,
                                 persona=persona, config=config, instance=instance)
    _logger.info(
        TURN_MODEL_RECEIPT, session_id or "-", selection.get("effective_provider") or "-",
        selection.get("effective_model") or "-", selection["model_source"],
    )
    return selection


def next_turn_model_selection(
    *,
    session_db,
    session_id: str | None,
    persona,
    config,
    instance,
    dispatched_from: dict[str, str] | None = None,
) -> dict[str, object]:
    """THE answer to "which model and effort would this chat's next turn run on, and why" — read-only.

    RT-THE-MODEL-A-CHAT-SHOWS-IS-THE-MODEL-ITS-NEXT-REPLY-RUNS-ON: the turn resolves its model through
    :func:`resolve_turn_model_selection`, which adds the dispatch-lineage tiers the plain cascade lacks;
    every reader (what Eternia shows for a chat, the prewarm's key, a lead reading its helper) asks this
    function, which folds the same tiers over the chat's STORED override and writes nothing. ``session_id``
    ``None`` is a chat not yet made (a draft); ``dispatched_from`` (``predecessor_chat_session_id``,
    ``requested_by_session``) is the lineage a thread not yet minted will carry, so a lead reads the model a
    dispatch to its helper would run on before it sends it. ``model_source`` says which tier chose it.
    """

    override = _chat_model_override_from_config(chat_session_model_config(session_db, session_id)) if session_id else None
    return _fold_turn_model(session_db=session_db, session_id=session_id, override=override, persona=persona,
                            config=config, instance=instance, dispatched_from=dispatched_from)


def _fold_turn_model(
    *,
    session_db,
    session_id: str | None,
    override: dict[str, object] | None,
    persona,
    config,
    instance,
    dispatched_from: dict[str, str] | None = None,
) -> dict[str, object]:
    """The cascade with the dispatch-lineage tiers folded in: the ONE fold the turn and every reader share."""

    lineage: dict[str, str] = {}
    if not (override or {}).get("model"):
        lineage = dict(dispatched_from) if dispatched_from is not None else _dispatch_lineage(session_db, session_id)
    own_effort = (override or {}).get("reasoning_effort")
    inherited = _predecessor_override(session_db, lineage.get("predecessor_chat_session_id"))
    if inherited is not None:
        override = {**inherited, "reasoning_effort": own_effort or inherited.get("reasoning_effort")}
    selection = _chat_effective_model_payload(
        persona=persona, config=config, override=override, instance=instance,
    )
    if not selection.get("effective_model"):
        # The last tier, below the profile's: the dispatcher's own chat model, so a relay from an agent
        # that has one never fails ``model_unset`` on a target whose every tier is empty.
        dispatcher = _lineage_override(session_db, lineage.get("requested_by_session"), "dispatcher")
        if dispatcher is not None:
            override = {**dispatcher, "reasoning_effort": own_effort}
            selection = _chat_effective_model_payload(
                persona=persona, config=config, override=override, instance=instance,
            )
    source = (override or {}).get("source")
    selection["model_source"] = (source if source in (*_LINEAGE_SOURCES, "turn")
                                 else chat_model_source(selection))
    return selection


#: The cascade tiers a dispatched thread inherits (``_lineage_override``), named in the turn's model receipt.
_LINEAGE_SOURCES = ("dispatch_predecessor", "dispatcher")


def _dispatch_lineage(session_db, session_id: str | None) -> dict[str, str]:
    """A dispatched thread's ``_dispatched_from`` (``predecessor_chat_session_id``, ``requested_by_session``)."""

    stored = chat_session_model_config(session_db, session_id).get("_dispatched_from")
    if not isinstance(stored, dict):
        return {}
    return {key: text for key in ("predecessor_chat_session_id", "requested_by_session")
            if (text := safe_assignment_text(stored.get(key), limit=240))}


def _lineage_override(session_db, session_id: str | None, source: str) -> dict[str, object] | None:
    """The chat-model override stored on ``session_id`` (a dispatch lineage session), sourced ``source``.

    RT-RELAY-DISPATCH-THREAD-NO-MODEL (found live 2026-11-06): a dispatch mints a FRESH thread for its
    target (``dispatch_session_policy``), so the model the operator chose on the target's console thread
    stayed behind and the thread refused ``model_unset``. The thread it supersedes is the one the sticky
    policy would have continued: its chat model ranks where the thread's own would (above the instance's).
    Read every turn, never copied, so a later pick on that thread reaches the next dispatch.
    """

    if not session_id:
        return None
    found = _chat_model_override_from_config(chat_session_model_config(session_db, session_id))
    if not found or not found.get("model"):
        return None
    return {**found, "source": source}


#: How far back a dispatched thread follows its predecessors for a chat model (a cycle stops sooner).
_LINEAGE_HOPS = 32


def _predecessor_override(session_db, session_id: str | None) -> dict[str, object] | None:
    """The first chat model found walking ``_dispatched_from`` predecessors from ``session_id``.

    Every fresh dispatch repoints the target's default thread at itself, so the next dispatch's
    predecessor is the LAST dispatched thread, which holds no model of its own; the walk reaches the
    console thread the operator chose the model on.
    """

    seen: set[str] = set()
    while session_id and session_id not in seen and len(seen) < _LINEAGE_HOPS:
        seen.add(session_id)
        found = _lineage_override(session_db, session_id, "dispatch_predecessor")
        if found is not None:
            return found
        session_id = _dispatch_lineage(session_db, session_id).get("predecessor_chat_session_id")
    return None


#: One INFO line per run that holds an agent: the effort its next request
#: carries, read off the agent itself (so a reused or prewarmed actor whose
#: config disagrees with ``requested`` shows the disagreement).
def reasoning_config_for(effort: str | None, model: str | None) -> dict | None:
    """The instance's effort when given, else the ACTIVE profile's
    ``agent.reasoning_effort`` (per-model override first) — the chokepoint every
    upstream surface uses. Read inside the persona's profile scope, so
    ``load_config`` is that profile's. The resident actor's
    ``turn_reasoning_config`` and the effective-model payload both resolve here."""

    from hermes_constants import parse_reasoning_effort

    if effort:
        return parse_reasoning_effort(effort)
    try:
        from hermes_cli.config import load_config
        from hermes_constants import resolve_reasoning_config

        return resolve_reasoning_config(load_config() or {}, model or "")
    except Exception:
        _logger.debug("profile reasoning effort unreadable", exc_info=True)
        return None


TURN_EFFORT_RECEIPT = (
    "chat_turn_effort root=%s turn=%s model=%s requested=%s effort=%s source=%s actor=%s"
)


def reasoning_effort_label(config) -> str | None:
    """``{"enabled": .., "effort": ..}`` as the one word the wire carries; None = no config."""

    if not isinstance(config, dict):
        return None
    if config.get("enabled") is False:
        return "none"
    return str(config.get("effort") or "") or None


def log_model_selection(*, verb: str, target: str | None, scope: str, chosen: str | None,
                        outcome: str, saved: str | None) -> None:
    _logger.info(MODEL_SELECTION_RECEIPT, verb, target or "-", scope, chosen or "-",
                 outcome, saved or "-")


def persona_chat_native_tip(session_db, root_session_id: str) -> str:
    from agent_runtime.upstream_doors import is_session_store, session_store

    if not is_session_store(session_db):
        return root_session_id
    return session_store(session_db).lineage.resolve_resume_target(root_session_id)


def persona_chat_native_history(session_db, active_session_id: str) -> list[dict]:
    return conversation_messages(session_db, active_session_id, ConversationRequest(
        include_lineage=True, repair_alternation=True))


def persona_chat_native_read(session_db, root_session_id: str):
    """``(stamp, tip, history)``: the lineage stamp, THEN the read it vouches for.

    The order is the guarantee. A write landing between the two bumps a revision
    the stamp does not carry, so the stamp can only ever be OLDER than the history
    it is stored with, never newer — a later equal stamp proves the history is still
    what a fresh read returns. ``stamp`` is ``None`` when the store carries none
    (lineage-stamp plan S3).
    """
    from agent_runtime.chats.sessions.session_lineage_stamp import lineage_stamp

    try:
        stamp = lineage_stamp(session_db, root_session_id)
    except Exception:  # a stamp is an optimisation; the read stays the authority
        _logger.debug("lineage stamp unavailable for %s", root_session_id, exc_info=True)
        stamp = None
    tip = persona_chat_native_tip(session_db, root_session_id)
    return stamp, tip, persona_chat_native_history(session_db, tip)


def persona_chat_native_revision(session_db, root_session_id: str) -> str:
    try:
        return native_history_revision(session_db, root_session_id)
    except Exception:
        history = persona_chat_native_history(
            session_db, persona_chat_native_tip(session_db, root_session_id)
        )
        return f"{root_session_id}:{hashlib.sha256(emit_json(history).encode('utf-8')).hexdigest()[:16]}"


def persona_chat_native_revision_of_read(
    session_db,
    root_session_id: str,
    active_session_id: str,
    history: list[dict],
    *,
    safe_history: list[dict] | None = None,
) -> str:
    """``persona_chat_native_revision`` of a lineage the caller has just read.

    ``active_session_id`` and ``history`` are what ``persona_chat_native_tip`` and
    ``persona_chat_native_history`` returned for ``root_session_id`` on this thread; the
    revision is hashed from that read instead of a second full lineage read. A store
    without the two native readers, or a hash that fails, takes the fresh-read path.
    ``safe_history``, when given, IS ``safe_native_history(history)`` and is hashed as is.
    """

    from agent_runtime.upstream_doors import is_session_store

    if is_session_store(session_db):
        try:
            if safe_history is not None:
                return native_history_revision_of_safe(active_session_id, safe_history)
            return native_history_revision_of(active_session_id, history)
        except Exception:
            pass
    return persona_chat_native_revision(session_db, root_session_id)
