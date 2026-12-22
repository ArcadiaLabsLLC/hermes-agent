"""The harness query core: four read-only questions, small typed answers.

One authority for the questions an agent or an operator asks before acting:
who is on the roster, what one instance is, which chat sessions it holds and
whether each is hot/busy/cold, and whether a live QA session exists — each
answered with the exact instance and session ids it rests on.

Reads only the first-class readers the CLI verbs already call:
``PersonaInstanceStore.scan_all`` / ``.get`` (the roster rows),
``persona_chat_history_summary`` (the chat directory, including the runtime
observation), ``AgentStore`` + ``resolve_mcp_admission`` (the MCP resolution an
instance would get). Writes nothing: no ``ensure_*``, no mint, no event.

Runtime state is observed, not inferred. Only the process that owns the
resident-actor registry (the serve) can say ``hot`` / ``busy`` / ``cold``; any
other process answers ``unknown`` and every answer names its observer, so a
reply read off a CLI one-shot can never be mistaken for a live observation.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Final

__layer__ = "lanes"

__all__ = [
    "LIVE_RUNTIME_STATES",
    "QA_PERSONA_ID",
    "QUESTIONS",
    "answer",
    "observer",
    "resolve_instance",
]

#: The runtime states that mean an actor is resident in the serve right now.
LIVE_RUNTIME_STATES: Final[frozenset[str]] = frozenset({"hot", "busy"})
#: The persona whose sessions ``live_qa`` reports.
QA_PERSONA_ID: Final = "qa"
#: Default and ceiling for how many sessions one answer hydrates.
DEFAULT_SESSION_LIMIT: Final = 10
MAX_SESSION_LIMIT: Final = 50


def observer() -> dict[str, Any]:
    """Who is answering, and whether it can see resident actors at all."""

    from hermes_constants import get_hermes_home

    from agent_runtime.install_roots import roots
    from agent_runtime.chats import persona_chat_runtime_observer

    observes = persona_chat_runtime_observer() is not None
    return {
        "runtime_observer_id": f"serve:{os.getpid()}" if observes else "external_cli",
        "observes_runtime_state": observes,
        # Which store and which home produced this answer: roster answers are
        # home-independent, admission answers are not (operations.md, "Roots").
        "store_root": str(roots.store_root()),
        "hermes_home": str(get_hermes_home()),
    }


def _readable_default_chats(instances: list[Any], reader: Any) -> dict[str, str | None]:
    """``{instance id: its default chat}``, None for one the asking agent may not read (``reader``: None is a person's
    own question)."""

    chats = {instance.id: instance.default_chat_session_id or None for instance in instances}
    if reader is None:
        return chats
    readable = reader.readable(chats.values())
    # MUTATION: answer every chat and test_an_agent_reads_its_accounts_chats_alone's roster names the other's.
    return {key: chat if chat in readable else None for key, chat in chats.items()}


def _instance_row(instance: Any, profiles: dict[str, str | None], default_chat: str | None) -> dict[str, Any]:
    """One instance's row; ``profiles`` is the roster's ``persona_profiles``, read once per answer."""

    return {
        "persona_instance_id": instance.id,
        "persona_id": instance.persona_id,
        "role": instance.role,
        "display_name": instance.display_name,
        "state": "idle",
        "mode": instance.mode,
        "profile_id": profiles.get(instance.persona_id),
        "workspace_id": instance.workspace_id,
        "default_chat_session_id": default_chat,
    }


def resolve_instance(token: str | None) -> Any | None:
    """The stored instance a token names: an instance id, or a persona id.

    A ``personainst_`` token is read verbatim (the store resolves legacy
    spellings); anything else is an agent's id, answered by its placed instance
    (``placed_instance_for``), never the hidden copy ``personainst_<persona>``
    nothing mints any more (RT-FU-THE-LAST-READERS-THAT-GUESS-AN-AGENTS-HIDDEN-
    COPY-NAME-ASK-FOR-ITS-PLACED-INSTANCE). ``None`` on a miss or an agent
    placed nowhere — never a write.
    """

    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore, placed_instance_for

    value = str(token or "").strip()
    if not value:
        return None
    if not value.startswith("personainst_"):
        # MUTATION: read persona_instance_id_for(value) here and
        # test_a_harness_query_on_an_agents_id_answers_its_placed_instance reddens.
        return placed_instance_for(value)
    try:
        return PersonaInstanceStore().get(value)
    except Exception:  # a miss is an answer, not a crash
        return None


def _roster(args: dict[str, Any]) -> dict[str, Any]:
    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore

    from agent_runtime.agents.identity.roster import persona_profiles

    scan = PersonaInstanceStore().scan_all()
    profiles = persona_profiles()
    chats = _readable_default_chats(scan.instances, args.get("reader"))
    rows = [_instance_row(instance, profiles, chats[instance.id]) for instance in scan.instances]
    return {"instances": rows, "count": len(rows), "unreadable_rows": scan.unreadable}


def _mcp_resolution(instance: Any) -> dict[str, Any]:
    """CONFIGURED and ADMITTED as resolved now, under ``observer.hermes_home``.

    Never EXERCISED: whether a turn actually called a server is on that turn's
    receipt (its ``mcp__*`` tool-trace row in ``persona chat history``),
    and this answer says so rather than standing in for it. ``sdk`` is whether
    the OBSERVING process has an MCP client at all (the ``mcp`` extra): admitted
    servers register nothing without one, which a turn reports only after the
    fact as ``mcp_sdk_unavailable``.
    """

    from agent_runtime.mcp import MCP_SDK_UNAVAILABLE, mcp_sdk_available, resolve_mcp_admission
    from agent_runtime.agents.identity.agent_store import AgentStore

    base = {
        "basis": "resolved_now",
        "exercised":"not_answered_here: cite a turn's mcp__* tool-trace row",
        "sdk": "available" if mcp_sdk_available() else MCP_SDK_UNAVAILABLE,
    }
    persona = next((item for item in AgentStore().list_all() if item.id == instance.persona_id), None)
    if persona is None:
        return {**base, "basis": "unresolved", "reason": "persona_not_in_agent_store"}
    admission = resolve_mcp_admission(persona)
    return {
        **base,
        "enabled": admission.enabled,
        "configured": list(admission.requested),
        "admitted": list(admission.server_names),
        "denied": [row.get("code") for row in admission.denial_rows()],
    }


def _instance(args: dict[str, Any]) -> dict[str, Any]:
    from agent_runtime.agents.identity.roster import persona_profiles

    instance = resolve_instance(args.get("instance"))
    if instance is None:
        return _miss(args)
    default_chat = _readable_default_chats([instance], args.get("reader"))[instance.id]
    return {
        "instance": {
            **_instance_row(instance, persona_profiles(), default_chat),
            "steered_by": list(instance.steered_by),
            "chat_head_home": instance.chat_head_home,
            "chat_head_kind": instance.chat_head_kind,
            # The instance's OWN tier only; what its chats run on is ``next_models``.
            "model": instance.model,
            "provider": instance.provider,
            "reasoning_effort": instance.reasoning_effort,
        },
        "next_models": _next_models(instance, withheld=default_chat != (instance.default_chat_session_id or None)),
        "mcp": _mcp_resolution(instance),
    }


def _model_answer(selection: dict[str, Any]) -> dict[str, Any]:
    return {key: selection.get(key) for key in (
        "effective_provider", "effective_model", "effective_reasoning_effort", "model_source")}


def _next_models(instance: Any, *, withheld: bool = False) -> dict[str, Any]:
    """What this instance's chats run next, read through the one resolver the turn folds.

    RT-FU-A-LEAD-CANNOT-READ-ITS-HELPERS-MODEL-BEFORE-DISPATCHING: a lead read only the instance's own
    override (``instance.model``) while the target's chat ran another the operator picked in the console.
    ``default_chat`` is that chat's next turn; ``new_dispatch`` is the fresh thread a dispatch to this
    instance mints by default (``dispatch_session_policy``), which inherits the default chat's pick
    (``persona_chat_session.next_turn_model_selection``). An unreadable answer says so, never guesses.
    ``withheld``: the default chat is one the asking agent may not read, so neither it nor its model is named.
    """

    from contextlib import nullcontext

    from agent_runtime.chats import next_turn_model_selection, open_chat

    try:
        from agent_runtime.runtime_config import load_agent_runtime_config
        from agent_runtime.agents.identity.roster import ensure_persisted_personas
        from agent_runtime.vocabulary import apply_instance_model_overrides

        config = load_agent_runtime_config()
        persona = next((row for row in ensure_persisted_personas(config) if row.id == instance.persona_id), None)
        if persona is None:
            return {"basis": "unresolved", "reason": "persona_not_in_roster"}
        persona = apply_instance_model_overrides(persona, instance)
        default_chat = str(instance.default_chat_session_id or "") or None
        with open_chat(default_chat) if default_chat else nullcontext((None, None)) as (_, session_db):
            common = {"session_db": session_db, "persona": persona, "config": config, "instance": instance}
            return {
                "basis": "resolved_now",
                "default_chat_session_id": None if withheld else default_chat,
                "default_chat": None if withheld else _model_answer(
                    next_turn_model_selection(session_id=default_chat, **common)),
                "new_dispatch": _model_answer(next_turn_model_selection(
                    session_id=None, dispatched_from={"predecessor_chat_session_id": default_chat or ""}, **common)),
            }
    except Exception as exc:  # a read must answer; the turn's own receipt stays the record
        return {"basis": "unresolved", "reason": f"{type(exc).__name__}"}


def _session_rows(instance_ids: frozenset[str], limit: int, reader: Any) -> list[dict[str, Any]]:
    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore
    from agent_runtime.chats import persona_chat_history_summary

    rows = persona_chat_history_summary(
        persona_instances=PersonaInstanceStore().list_all(),
        limit=limit,
        transcript=False,
        only_instance_ids=instance_ids,
        reader=reader,
    )
    return [
        {
            "persona_instance_id": row.get("persona_instance_id"),
            "session_id": row.get("session_id"),
            "active_session_id": row.get("active_session_id"),
            "title": row.get("title"),
            "state": row.get("state"),
            "runtime_state": row.get("runtime_state"),
            "runtime_observer_id": row.get("runtime_observer_id"),
            "message_count": row.get("message_count"),
            "updated_at": row.get("updated_at"),
        }
        for row in rows
    ]


def _limit(args: dict[str, Any]) -> int:
    try:
        value = int(args.get("limit") or DEFAULT_SESSION_LIMIT)
    except (TypeError, ValueError):
        value = DEFAULT_SESSION_LIMIT
    return min(max(value, 1), MAX_SESSION_LIMIT)


def _sessions(args: dict[str, Any]) -> dict[str, Any]:
    instance = resolve_instance(args.get("instance"))
    if instance is None:
        return _miss(args)
    rows = _session_rows(frozenset({instance.id}), _limit(args), args.get("reader"))
    for row in rows:
        row["is_default"] = row["session_id"] == instance.default_chat_session_id
    return {"persona_instance_id": instance.id, "sessions": rows, "count": len(rows)}


def _live_qa(args: dict[str, Any]) -> dict[str, Any]:
    """Is there a QA session an agent can USE right now — by id, or no.

    ``live`` holds sessions the serve observes resident (hot/busy). ``resumable``
    holds open sessions that exist but are not resident (or whose state this
    process cannot see). A persona definition, or a grep hit for ``qa``, is
    neither.
    """

    from agent_runtime.agents.identity.persona_assignments import PersonaInstanceStore
    from agent_runtime.chats import canonical_chat_persona_id

    qa_ids = frozenset(
        instance.id
        for instance in PersonaInstanceStore().list_all()
        if canonical_chat_persona_id(instance.persona_id) == QA_PERSONA_ID
    )
    rows = _session_rows(qa_ids, _limit(args), args.get("reader")) if qa_ids else []
    open_rows = [row for row in rows if row["state"] == "open"]
    live = [row for row in open_rows if row["runtime_state"] in LIVE_RUNTIME_STATES]
    resumable = [row for row in open_rows if row["runtime_state"] not in LIVE_RUNTIME_STATES]
    return {
        "qa_instance_ids": sorted(qa_ids),
        "live": live,
        "resumable": resumable,
        "verdict": _qa_verdict(live, resumable, observes=observer()["observes_runtime_state"]),
    }


def _qa_verdict(live: list, resumable: list, *, observes: bool) -> str:
    if live:
        return "live_session"
    if not resumable:
        return "no_qa_session"
    if not observes:
        return "runtime_state_unobservable_here"
    return "no_live_session"


def _miss(args: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": False,
        "error": "not_found",
        "detail": f"no persona instance resolves from {args.get('instance')!r}",
    }


#: Routing is data: one handler per question, and the tuple below is its keys.
_HANDLERS: Final[dict[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
    "roster": _roster,
    "instance": _instance,
    "sessions": _sessions,
    "live_qa": _live_qa,
}
QUESTIONS: Final[tuple[str, ...]] = tuple(_HANDLERS)


def answer(question: str, **args: Any) -> dict[str, Any]:
    """Answer one question; the envelope always names the question and observer."""

    handler = _HANDLERS.get(str(question or "").strip())
    if handler is None:
        return {"ok": False, "error": "unknown_question", "question": question, "questions": list(QUESTIONS)}
    body = handler(args)
    return {"ok": True, **body, "question": question, "observer": observer()}
