"""The persona chat's model: the chat model override in its session row, the effective model, and its native history tip.

Separate because it is the one writer of the model choice in the session DB row a chat is bound to (``stored_chat_row``
reads that row); the actor prewarm reads the same helpers so its signature matches.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import conversation_messages, session_next_run
from persistence.conversation.messages import ConversationRequest

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import logging

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agent_readiness import effective_model_payload
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.chat_settings.chat_model_override import safe_chat_model_override_value
from agent_runtime.chats import recorded_client_scope
from agent_runtime.chats import stored_model_config, stored_session_row

__layer__ = "stores"
__all__ = [
    "MODEL_SELECTION_RECEIPT",
    "chat_model_override_from_config",
    "persona_chat_native_history",
    "chat_session_model_config",
    "chat_model_source",
    "log_model_selection",
    "next_turn_model_selection",
    "reading_chat",
]


# Session creation and durability belong to ``persona_chat_durability``.

_logger = logging.getLogger(__name__)
_READ: ContextVar[str | None] = ContextVar("chat_whose_model_is_read", default=None)

#: One INFO line per model write verb, applied or refused: which verb, which
#: target, the scope asked for, the choice, and the store the choice landed in.
MODEL_SELECTION_RECEIPT = (
    "model_selection verb=%s target=%s scope=%s chosen=%s outcome=%s saved=%s"
)


CHAT_MODEL_OVERRIDE_CONFIG_KEY = "mission_control_chat_model_override"


def chat_model_fingerprint(session_id, config):
    override = config.get(CHAT_MODEL_OVERRIDE_CONFIG_KEY)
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
        override = config[CHAT_MODEL_OVERRIDE_CONFIG_KEY]
        config = dict(config)
        if override.get("reasoning_effort"):
            config[CHAT_MODEL_OVERRIDE_CONFIG_KEY] = dict(override, provider=None, model=None)
        else:
            config.pop(CHAT_MODEL_OVERRIDE_CONFIG_KEY)
    return config


def chat_session_model_config(session_db, session_id: str | None) -> dict[str, object]:
    return effective_chat_config(session_id, stored_model_config(session_db, session_id))


def persist_chat_model_override(
    *,
    session_db,
    session_id: str | None,
    override: dict[str, object] | None,
) -> dict[str, object]:
    if session_db is None or not session_id:
        return apply_chat_model_override({}, override)
    from agent_runtime.store import chat_root_config_lock
    from persistence.conversation.sessions import ReplaceSessionConfig

    # Read and replace under the root's config lock: a standing rule (or any key) written between the
    # read and the replace would otherwise be overwritten by this stale copy.
    # MUTATION: drop this lock and test_a_model_select_racing_a_rule_set_keeps_both reddens.
    with chat_root_config_lock(session_id):
        # MUTATION: skip this and test_a_chat_that_does_not_read_stays_nobodys's pick writes the row anew.
        recorded_client_scope(stored_session_row(session_db, session_id))  # one that does not read is not written anew
        current = apply_chat_model_override(chat_session_model_config(session_db, session_id), override)
        session_db.sessions.replace_session_config(
            session_id, ReplaceSessionConfig(model_config=current, model=(override or {}).get("model") or None)
        )
    return current


def apply_chat_model_override(current: dict[str, object], override: dict[str, object] | None) -> dict[str, object]:
    if override is not None:
        if override.get("clear") is True:
            current.pop(CHAT_MODEL_OVERRIDE_CONFIG_KEY, None)
        else:
            if "reasoning_effort" not in override:
                # A model-only write (a turn's own --provider/--model, a picker choice) keeps
                # the chat's effort tier; only an explicit effort or a clear moves it.
                kept = (chat_model_override_from_config(current) or {}).get("reasoning_effort")
                override = {**override, "reasoning_effort": kept} if kept else override
            current[CHAT_MODEL_OVERRIDE_CONFIG_KEY] = override
    return current


def chat_model_override_from_config(model_config: dict[str, object]) -> dict[str, object] | None:
    raw = model_config.get(CHAT_MODEL_OVERRIDE_CONFIG_KEY)
    if not isinstance(raw, dict):
        return None
    provider = safe_chat_model_override_value(raw.get("provider"), field="provider")
    model = safe_chat_model_override_value(raw.get("model"), field="model")
    effort = stored_reasoning_effort(raw.get("reasoning_effort"))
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


def stored_reasoning_effort(value) -> str | None:
    """A stored chat-tier effort, or ``None``: an unreadable value is ignored, never run."""

    if not isinstance(value, str):
        return None
    from agent_runtime.agents import normalize_reasoning_effort_override

    try:
        return normalize_reasoning_effort_override(value)
    except ValueError:
        return None


def chat_model_source(selection: dict[str, object]) -> str:
    """The cascade tier that chose ``effective_model``: override | instance | profile."""

    if selection.get("chat_provider") or selection.get("chat_model"):
        return "override"
    if selection.get("instance_provider") or selection.get("instance_model"):
        return "instance"
    return "profile"


@contextmanager
def reading_chat(session_id: str | None) -> Iterator[None]:
    """What a stored policy restored inside resolves to is chat ``session_id``'s: it does not name its chat."""

    token = _READ.set(session_id)
    try:
        yield
    finally:
        _READ.reset(token)


def chat_being_read() -> str | None:
    return _READ.get()


def next_turn_model_selection(
    *,
    session_db,
    session_id: str | None,
    persona,
    config,
    instance,
) -> dict[str, object]:
    """THE answer to "which model and effort would this chat's next turn run on, and why" — read-only.

    Every reader (what Eternia shows for a chat, a lead reading its helper) asks this function, which writes nothing.
    ``session_id`` ``None`` is a chat not yet made. ``model_source`` says which tier chose the model.

    A chat the session authority has opened runs what its stored policy says; the fork's own override does not count.
    """

    with reading_chat(session_id):
        held = session_next_run(session_db, session_id) if session_id and session_db is not None else None
    if held is not None:
        return _authority_model(held, persona=persona, config=config, instance=instance)
    override = chat_model_override_from_config(chat_session_model_config(session_db, session_id)) if session_id else None
    selection = effective_model_payload(persona=persona, config=config, override=override, instance=instance)
    source = (override or {}).get("source")
    return {**selection, "model_source": source if source == "turn" else chat_model_source(selection)}


def _authority_model(held, **cascade) -> dict[str, object]:
    """The cascade's answer for the run *held* (``session_next_run``): what differs from the agent's own is the chat's."""

    provider, model, effort = held
    override: dict[str, object] = {"source": "session"}
    selection = effective_model_payload(override=None, **cascade)
    if model and (provider or selection["effective_provider"], model) != (
            selection["effective_provider"], selection["effective_model"]):
        override |= {"provider": provider, "model": model}
        selection = effective_model_payload(override=override, **cascade)
    if effort != selection["effective_reasoning_effort"]:
        selection = effective_model_payload(override={**override, "reasoning_effort": effort}, **cascade)
    return {**selection, "model_source": chat_model_source(selection)}


def log_model_selection(*, verb: str, target: str | None, scope: str, chosen: str | None,
                        outcome: str, saved: str | None) -> None:
    _logger.info(MODEL_SELECTION_RECEIPT, verb, target or "-", scope, chosen or "-",
                 outcome, saved or "-")


def persona_chat_native_history(session_db, active_session_id: str) -> list[dict]:
    return conversation_messages(session_db, active_session_id, ConversationRequest(
        include_lineage=True, repair_alternation=True))

