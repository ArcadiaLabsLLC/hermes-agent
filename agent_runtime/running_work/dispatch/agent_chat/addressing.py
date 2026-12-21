"""``agent_chat_send``'s local target, checked BEFORE the send is accepted.

RT-AGENT-CHAT-SEND-DISPLAY-NAME-ACCEPTED (found live 2026-11-06, Eternia w1106b-live-a):
``agent_chat_send {persona_id: "QA Agent A"}`` — a DISPLAY NAME — passed the syntactic persona check
(``resolve_mission_chat_persona_id`` tokenizes it to ``QA_Agent_A``), was dispatched, and only the
background delivery refused ``unknown persona QA_Agent_A``, after the sender had been told it was sent.

:func:`resolve_send_target` answers synchronously, from the same sender-scoped addressable roster
``agent_chat_threads`` lists:

- a ``personainst_*`` handle passes as given — unless it is profile-backed (a stored instance, or a
  ``personainst_profile_<name>`` channel) and its persona or its persona's profile is gone
  (:func:`agent_runtime.agents.unreachable_reason`, the rule that already hides such an agent from the
  roster): then it is refused ``unsupported_persona``
  listing the addressable handles (RT-AGENT-CHAT-SEND-ACCEPTS-AN-AGENT-WITH-NO-PROFILE, seen live
  2026-11-15: Base's send to the invented ``personainst_profile_charsheet`` answered ``dispatched: true``
  and failed in the background "Hermes profile 'charsheet' does not exist");
- an id naming a configured persona passes as given;
- otherwise a display name naming exactly ONE addressable instance (case and spacing ignored) is
  rewritten to that instance's handle;
- two or more → refused ``ambiguous_target`` (the word and candidate shape
  :mod:`agent_runtime.running_work.dispatch.target_policy` owns) with the candidates' handles;
- none → refused ``not_here`` listing the addressable handles (a bare name never reaches a paired
  machine, owner 2026-12-04) — except an id-shaped target
  when NO teammate is addressable (a bare home has no roster to judge it by; the handler decides).
"""

from __future__ import annotations

from types import SimpleNamespace

from agent_runtime.running_work.dispatch.agent_request_route import REASON_NOT_HERE

from agent_runtime.running_work.dispatch.agent_chat.lane import _instance_handle, refusal_json

__layer__ = "lanes"
__all__ = ["admit_send", "resolve_send_target"]

#: How many addressable handles a refusal lists (a roster is small; the bound keeps a reply short).
_LISTED = 20


def _folded(text) -> str:
    return " ".join(str(text or "").split()).casefold()


def _addressable(requested_by_session):
    from agent_runtime.workspaces import workspace_scope
    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.agents import PersonaInstanceStore, sender_scope_workspace_id

    cfg = load_agent_runtime_config()  # the CLI lane's own read (``chat_turn_message``): one answer
    personas = list(ensure_persisted_personas(cfg))
    store = PersonaInstanceStore()
    # Reading the roster writes no row (RT-A-SEND-TO-AN-AGENT-WITH-NO-INSTANCE-IN-REACH-IS-PLACED-OR-REFUSED):
    # it used to mint the scope's hidden copies as a side effect.
    # MUTATION: write a row here (``store.update``) and test_reading_the_addressable_roster_writes_no_row reddens.
    roster = workspace_scope.addressable_roster(
        store.list_all(),
        scope_workspace_id=sender_scope_workspace_id(requested_by_session, instance_store=store),
    )
    return cfg, personas, [instance for instance in roster if getattr(instance, "id", None)]


def resolve_send_target(persona_id: str, *, requested_by_session=None) -> tuple[str, str | None]:
    """``(target, None)`` — the id to send to — or ``(persona_id, refusal_json)``."""

    handle = _instance_handle(persona_id)
    if handle is not None:
        # Judged on its own facts (the store and the profiles folder), never deferred for an empty
        # roster: a namespace whose only agent is the sender has no teammates to list, and that is
        # exactly where an invented handle was accepted live (2026-11-15, w1115e-h4). The roster is
        # read only to word a refusal.
        # The clean handle is what is judged AND what is sent on (``lane._instance_handle``, the one
        # spelling owner): a model writes "@personainst_…".
        why = _unreachable_handle(handle)
        if why is None:
            return handle, None
        return persona_id, _no_teammate(persona_id, _addressable(requested_by_session)[2], why)
    from agent_runtime.vocabulary import safe_assignment_token
    from agent_runtime.agents import persona_by_id as _persona_by_id

    cfg, personas, roster = _addressable(requested_by_session)
    if _persona_by_id(cfg, persona_id) is not None:
        return persona_id, None
    wanted = _folded(persona_id)
    names = {getattr(persona, "id", None): _folded(getattr(persona, "display_name", None)) for persona in personas}
    matches = [instance for instance in roster
               if wanted in (_folded(getattr(instance, "display_name", None)), names.get(instance.persona_id))]
    if len(matches) == 1:
        return matches[0].id, None
    if matches:
        from agent_runtime.running_work.dispatch.target_policy import AMBIGUOUS_TARGET, TargetCandidate

        listed = [TargetCandidate(instance.id, getattr(instance, "display_name", None) or instance.id)
                  for instance in matches][:_LISTED]
        return persona_id, refusal_json(
            f"{persona_id!r} names {len(matches)} teammates; send to one of their handles: "
            + ", ".join(candidate.instance_id for candidate in listed) + ".",
            error_kind=AMBIGUOUS_TARGET, target_persona=persona_id,
            candidates=[candidate.as_dict() for candidate in listed],
        )
    if not roster and safe_assignment_token(persona_id) == persona_id:
        # No roster to judge an id-shaped target against (a bare home): the handler's own check decides.
        return persona_id, None
    # A bare name never falls through to a paired machine (owner 2026-12-04): not here is the answer.
    # MUTATION: answer ``unsupported_persona`` here and test_a_bare_unknown_name_is_not_here_and_reaches_no_peer reddens.
    return persona_id, _no_teammate(persona_id, roster, None, error_kind=REASON_NOT_HERE)


def admit_send(
    persona_id: str,
    *,
    instance_id: str | None,
    session_id: str | None,
    clarify_token: str | None,
    requested_by_session,
    chain,
) -> str | None:
    """The turn's OWN target resolver, asked now: ``None`` when the turn would run, else its refusal.

    Row RT-FU-A-SEND-TO-AN-UNPLACED-AGENT-GOES-BACK-TO-THE-SENDER-AND-A-REFUSED-SEND-SAYS-OK (seen live
    2026-11-21, dispatch-c58c34703868): Base's ``wait=false`` send to ``@personainst_base`` (itself)
    answered ``ok: true, dispatched: true`` and the background turn refused it ``relay_cycle``. The
    cycle, depth, unknown-persona, ambiguous-target and retired-target answers belong to the turn's
    front door; this asks that door's resolver (``chat_turn_target``, through the chat-turn door's
    :func:`~agent_runtime.chat_turn.engine.mission_chat_door.run_turn_target`) with the very fields the turn will be
    handed, so the two cannot disagree, and a refused send is never queued. No rule is restated here.
    """
    from agent_runtime.chat_turn import run_turn_target

    args = SimpleNamespace(
        persona_id=persona_id,
        persona_instance_id=instance_id,
        session_id=session_id,
        clarify_token=clarify_token,
        requested_by_session=str(requested_by_session or "").strip() or None,
        relay_chain=list(chain or ()),
    )
    try:
        payload = run_turn_target(args)
    except Exception as exc:  # the turn could not be resolved: nothing is promised on it
        return refusal_json(
            f"could not check the target before sending ({type(exc).__name__}); nothing was sent.",
            error_kind="send_target_unresolved", target_persona=persona_id,
        )
    if payload is not None and payload.get("ok"):
        return None
    payload = payload or {}
    extra = {key: payload[key] for key in ("relay_chain", "candidates", "persona_instance_id")
             if payload.get(key) is not None}
    return refusal_json(
        str(payload.get("error") or "the send was refused before it was queued"),
        error_kind=str(payload.get("error_kind") or "send_target_unresolved"),
        target_persona=persona_id,
        **extra,
    )


def _unreachable_handle(handle: str) -> str | None:
    """Why no message can reach the instance *handle* names, or ``None`` when one can.

    *handle* arrives clean, as ``lane._instance_handle`` spelled it: this function strips nothing.

    The same rule the roster offer uses (``roster_reach.unreachable_reason``), asked at admission, so a
    send is refused in the turn that made it instead of being accepted and failing in the background.
    """
    from agent_runtime.agents import PersonaInstanceStore, persona_profiles, unreachable_reason

    try:
        instance = PersonaInstanceStore().get(handle)
    except FileNotFoundError:
        instance = None
    except Exception:  # an unreadable row is the handler's to judge, never a refusal here
        return None
    if instance is None and handle.startswith(_PROFILE_CHANNEL):
        # A ``profile_<name>`` persona's canonical channel the store has not minted yet (the channel id
        # is ``personainst_`` + its persona id): reachable while that persona is stored and its profile exists.
        instance = SimpleNamespace(role="profile", persona_id=handle.removeprefix("personainst_"))
    if instance is None:
        # Any other unstored handle (a placement the handler mints on first use, ``personainst_qa_agent_2``)
        # is the handler's to judge: it derives the persona from the handle and refuses an unknown one.
        return None
    profiles = persona_profiles()
    reason = unreachable_reason(instance, profiles)
    if reason == "persona_not_found":
        return f"its agent {instance.persona_id!r} no longer exists"
    if reason == "profile_missing":
        return f"its Hermes profile {profiles.get(instance.persona_id)!r} does not exist"
    return None


#: The canonical channel id of a ``profile_<name>`` persona (``persona_instance_id_for``).
_PROFILE_CHANNEL = "personainst_profile_"


def _no_teammate(persona_id: str, roster, why: str | None, *, error_kind: str = "unsupported_persona") -> str:
    listed = [{"handle": instance.id, "display_name": getattr(instance, "display_name", None) or instance.id}
              for instance in roster][:_LISTED]
    reason = f" ({why})" if why else ""
    where = " on this machine" if error_kind == REASON_NOT_HERE else ""
    elsewhere = (" An agent on a paired machine is reached only by its address (agent_chat_threads(machine=…))."
                 if error_kind == REASON_NOT_HERE else "")
    return refusal_json(
        f"no teammate is addressed as {persona_id!r}{where}{reason}; send to a persona id or one of these handles: "
        + (", ".join(f"{row['handle']} ({row['display_name']})" for row in listed) or "none are addressable")
        + "." + elsewhere,
        error_kind=error_kind, target_persona=persona_id, addressable=listed,
    )
