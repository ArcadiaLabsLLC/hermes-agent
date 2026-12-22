"""A request to another agent while chats run on the session owner: one message in the target's chat, one reply.

The request is submitted to the target's chat as ``dispatch:<id>`` and its answer to the sender's as ``delivery:<id>``,
each by the agent that wrote it (:func:`agent_subject`), never the machine's owner. One id is one admission however often
it is sent, so neither runs twice. What is owed is one note per request (``chat_turn.note_run``), written before the
request is sent and dropped once its answer is in the sender's chat; the serve reads the notes about once a second
(:func:`settle_requests`, the queued-send runner's pass), so a killed owner or serve loses none. A turn lost with its
owner is told as "may have run" and never sent again.

A request to a paired install is only noted here: the serve holds that install's connection (``running_work.far_result``). The
same request from there runs in :func:`run_peer_request`.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from agent_runtime.running_work import KILL_GRACE_SECONDS, REQUEST_ORIGIN_KEY as _KEY, SendRefused
from agent_runtime.vocabulary import AGENT_SUBJECT_PROVIDER, register_process_state

logger = logging.getLogger(__name__)

__layer__ = "lanes"
__all__ = ["OwnerRequest", "agent_subject", "chain_of_the_turn", "note_far_request", "owner_requests", "peer_answer",
           "run_peer_request", "send_request", "settle_requests", "stop_request"]

#: How long a request its chat's owner holds no admission for may still be on its way there.
_SENDING_S = 60.0
#: How long until a reply that could not be delivered, or a paired install that was still at work, is asked again.
_AGAIN_S = 5.0
#: How often an unfinished request's owner is asked itself: one that ended with it queued or running is started again.
_WAKE_S = 30.0
#: An owner's refusals that pass by themselves.
_FOR_NOW = frozenset({"runtime_draining", "runtime_retired", "storage_unavailable", "queue_full"})
_MAY_HAVE_RUN = ("the process that ran it ended before it replied; it may have run, in part or whole, and was not sent "
                 "again. Read their thread before you ask again.")

#: ``<what>:<dispatch id>`` -> when to do it next. This process's pacing only; what is owed is in the notes.
_NEXT: dict[str, float] = {}
register_process_state(__name__, _NEXT.clear, holds=("_NEXT",))


def _due_now(what: str, dispatch_id: str, seconds: float) -> bool:
    key, now = f"{what}:{dispatch_id}", time.monotonic()
    if _NEXT.get(key, 0.0) > now:
        return False
    _NEXT[key] = now + seconds
    return True


class OwnerRequest(NamedTuple):
    """A request in flight, as running-work's readers take a queued send."""

    args: dict[str, Any]
    root_session_id: str
    client_message_id: str
    state: str
    queued_at: str


def agent_subject(install: str, agent: str) -> str:
    """Who an agent's message is from, as its admission proves it (``admission_sender.principal_caller``)."""

    return "auth:v1:" + json.dumps([AGENT_SUBJECT_PROVIDER, install, agent], separators=(",", ":"))


def _author(agent: str, name: str) -> dict[str, Any]:
    return {"id": f"agent:{agent}", "name": name or agent, "is_bot": True}


def _here(agent: str) -> tuple[str, dict[str, Any]]:
    """``(subject, turn author)`` of an agent of this install."""

    from agent_runtime.agents import install_id, persona_instance_display_name

    return agent_subject(install_id(), agent), _author(agent, persona_instance_display_name(agent))


# ── the request ──────────────────────────────────────────────────────────────


def _target_home(persona_id: str) -> Path:
    from agent_runtime.agents import AgentStore
    from agent_runtime.install_roots import resolve_persona_profile

    home = resolve_persona_profile(AgentStore().get(persona_id)).profile_home
    if home is None:
        raise SendRefused(f"{persona_id} has no profile to chat in; nothing was sent.", "unsupported_persona")
    return home


def chain_of_the_turn(session_id: str) -> tuple[str, ...]:
    """The agents on the way of the turn the session owner runs on this thread: what its request carried, then its own;
    none outside one."""

    from agent_runtime.chat_turn import relay_chain_of, turn_submission
    from agent_runtime.running_work import sender_persona

    speaker = sender_persona(session_id) if (sent := turn_submission()) else None
    # MUTATION: answer () and test_a_request_never_loops_reaches_only_its_accounts_chats_and_waits_its_turn comes back round to the asker.
    return (*relay_chain_of(sent), speaker[1]) if speaker else ()


def _noted_request(sender_root: str, dispatch_id: str, message: str, **facts: Any) -> tuple[dict[str, Any], str]:
    """``(the request's note, the asking agent)``."""

    from agent_runtime.chat_turn import lead_of, turn_submission
    from agent_runtime.running_work import sender_persona

    agent = (sender_persona(sender_root) or ("", ""))[1]
    return {"dispatch_id": dispatch_id, "sender_root": sender_root, "sender_agent": agent,
            "parent_turn_id": turn_submission(), "lead": lead_of(turn_submission()), "ask": message[:4000],
            "dispatched_at": time.time(), **facts}, agent


def send_request(dispatch_id: str, target: Any, *, session_id: str | None, clarify_token: str | None, new_session: Any,
                 message: str, title: str | None, max_seconds: float, sender_root: str, notify_operator: bool) -> str:
    """Submit the request to the target's chat; that chat's id. The chat is one the asker's own account may read (the
    named one, or the target's current one when the thread policy goes on), else a new one of that account."""

    from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError, GatewayUnavailableError

    from agent_runtime.chat_turn import AuthorityClient, no_person_sends, submit_lent_run
    from agent_runtime.chats import chat_in_lane, recall_reader
    from agent_runtime.running_work import (
        derive_dispatch_title, resolve_dispatch_session_decision)

    lane = {"handle": target.handle, "default_session": target.default_session, "asker": sender_root, "peer": False}
    root = (_thread_that_asked(clarify_token, sender_root) if clarify_token else "") or session_id or ""
    # MUTATION: skip this and test_a_request_never_loops_reaches_only_its_accounts_chats_and_waits_its_turn's
    # request lands in the other account's chat.
    if root and not chat_in_lane(root, **lane):
        raise SendRefused(f"{root!r} is no thread of yours with {target.handle}; nothing was sent.", "foreign_session")
    if not root and target.default_session and not resolve_dispatch_session_decision(new_session=new_session).mint:
        root = target.default_session if chat_in_lane(target.default_session, **lane) else ""
    if not target.instance_id:
        raise SendRefused(f"{target.persona} has no agent here to take the request; nothing was sent.", "no_instance_in_scope")
    request, asker = _noted_request(sender_root, dispatch_id, message, target_persona=target.persona, title=title or "",
                              target_instance_id=target.instance_id, notify_operator=notify_operator)
    subject, author = _here(asker)
    client, home = AuthorityClient(), _target_home(target.persona)
    try:
        root = root or client.create_chat(home, target.instance_id, title=title or derive_dispatch_title(message),
                                          request_id=f"dispatch-open-{dispatch_id}",
                                          client_scope=recall_reader(sender_root).account)
        submit_lent_run(client, home, root, message, subject=subject, submission_id=f"dispatch:{dispatch_id}",
                        turn_author=author, origin={_KEY: {**request, "subject": subject}}, max_wall_seconds=max_seconds,
                        relay_chain=chain_of_the_turn(sender_root),
                        # MUTATION: name False and test_a_schedules_word_holds_down_a_chain_of_agents loses its folder.
                        no_person=no_person_sends(),
                        # MUTATION: leave it out and test_a_request_follows_its_senders_chat's command runs unasked.
                        lead=request["lead"] or sender_root)
    except (GatewayRPCError, GatewayUnavailableError) as refusal:
        raise SendRefused(f"the owner of their chat did not take the request ({refusal}); nothing was sent.",
                          "dispatch_queue_failed") from refusal
    except (GatewayClientError, TimeoutError):
        if not root:
            raise
        logger.warning("whether request %s arrived is not known yet", dispatch_id, exc_info=True)  # its note settles it
    return root


def _thread_that_asked(clarify_token: str, sender_root: str) -> str:
    """The thread of the question this answers; only the agent whose request it was asked in answers it."""

    from agent_runtime.chat_turn import CLARIFY_TOKEN_FOREIGN, clarify_asking_turn, question_asked_back
    from agent_runtime.running_work import sender_persona

    asked = question_asked_back(clarify_token) or clarify_asking_turn(clarify_token) or {}
    # MUTATION: skip this and test_a_question_asked_back_is_answered_in_its_thread's other agent answers it.
    asker = (sender_persona(sender_root) or ("", ""))[1]
    if clarify_token.startswith("dispatch:") and asked.get("requested_by") != f"agent:{asker}":
        raise SendRefused("clarify_token names no question they asked you; nothing was sent. Answer in their thread "
                          "with session_id instead.", CLARIFY_TOKEN_FOREIGN)
    return str(asked.get("chat_session_id") or "")


def note_far_request(dispatch_id: str, spec: dict[str, Any], *, sender_root: str, message: str, title: str | None,
                     notify_operator: bool) -> None:
    """A request to a paired install, which the serve sends (:func:`settle_requests`)."""

    from agent_runtime.chat_turn import note_run

    request, _asker = _noted_request(sender_root, dispatch_id, message, target_persona=spec["persona_id"], title=title or "",
                               target_instance_id="", notify_operator=notify_operator, far=spec)
    note_run(f"dispatch:{dispatch_id}", "", {_KEY: request})


# ── what became of it ────────────────────────────────────────────────────────


def _standing(home: Any, submission_id: str, subject: str | None = None) -> tuple[str, Any]:
    """``(status, the reply's result once it ended)`` of a submission in the store at ``home``; status ``""`` when it
    holds none. ``subject`` None: whoever sent it."""

    from persistence_assembly import open_persistence_reader

    from agent_runtime.chat_turn import question_asked_back

    with open_persistence_reader(home) as db:
        rows = db.admissions.match(request_id=submission_id, **({"principal_id": subject} if subject else {}))
        if not rows:
            return "", None
        row = rows[-1]
        if row.status == "unknown":
            return "unknown", {"state": "unknown", "error": _MAY_HAVE_RUN}
        if row.status != "terminal":
            return str(row.status), None
        saved = db.admissions.settled_result(admission_id=row.admission_id)
    asked = question_asked_back(submission_id)
    return "terminal", {**_result(row.outcome, ((saved.result if saved else None) or {}).get("result") or {}),
                        "target_session_id": row.target_session_id, **({"clarify_request": asked} if asked else {})}


def _result(outcome: str | None, turn: dict[str, Any]) -> dict[str, Any]:
    from gateway.session_bot_outcome import owner_stopped

    lost = outcome == "interrupted" and (not turn or owner_stopped(turn))
    state = "unknown" if lost else _STATES.get(outcome or "", "error")
    reply = str(turn.get("final_response") or "")
    error = _WHY.get(state) or str(turn.get("error") or reply or "their turn failed")[:600]
    return {"state": state, "reply": reply if state in _WHY or state == "completed" else "",
            "error": "" if state == "completed" else error}


#: An ended admission's outcome as the reply's state; any other outcome failed.
_STATES = {"completed": "completed", "interrupted": "cancelled", "cancelled": "cancelled"}
_WHY = {"unknown": _MAY_HAVE_RUN, "cancelled": "the request was stopped before it replied"}


def _notes() -> list[tuple[dict[str, Any], dict[str, Any]]]:
    from agent_runtime.chat_turn import sent_runs

    return [(note, note["origin"][_KEY]) for note in sent_runs(_KEY)]


def owner_requests() -> list[OwnerRequest]:
    """Every request whose answer is still owed, oldest first."""

    from datetime import datetime, timezone

    from agent_runtime.chat_turn import chat_root_send_queue as send_queue

    found = []
    for note, request in sorted(_notes(), key=lambda pair: pair[1]["dispatched_at"]):
        status = "started" if request.get("far") else _standing(note["home"], note["submission_id"], request["subject"])[0]
        found.append(OwnerRequest({send_queue.ORIGIN_ARG: {_KEY: request}}, note["root_session_id"], note["submission_id"],
                                  send_queue.STATE_RUNNING if status == "started" else send_queue.STATE_QUEUED,
                                  datetime.fromtimestamp(request["dispatched_at"], timezone.utc).isoformat()))
    return found


def settle_requests(in_background: Callable[..., Any]) -> None:
    """One pass of the serve: every request that ended is answered to its sender. ``in_background`` runs a call to a
    paired install, which may take as long as the far turn."""

    for note, request in _notes():
        try:
            if request.get("far"):
                _settle_far(note, request, in_background)
            else:
                _settle_here(note, request)
        except Exception:
            logger.warning("request %s could not be settled in this pass", request.get("dispatch_id"), exc_info=True)


def _settle_here(note: dict[str, Any], request: dict[str, Any]) -> None:
    from agent_runtime.chat_turn import AuthorityClient

    dispatch_id = request["dispatch_id"]
    status, result = _standing(note["home"], note["submission_id"], request["subject"])
    if not status:
        if time.time() - request["dispatched_at"] > _SENDING_S:
            _deliver_answer(note, request, {"state": "error", "error": "it never reached their chat; nothing ran."})
        return
    if result is not None:
        _deliver_answer(note, request, {"target_session_id": note["root_session_id"], **result})
        return
    if _asker_was_stopped(request) and _due_now("stop", dispatch_id, _AGAIN_S):
        stop_request(dispatch_id)
    elif _due_now("wake", dispatch_id, _WAKE_S):
        AuthorityClient().receipt(Path(note["home"]), note["root_session_id"], _admission(note, request))


def _admission(note: dict[str, Any], request: dict[str, Any]) -> str:
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(note["home"]) as db:
        rows = db.admissions.match(request_id=note["submission_id"], principal_id=request["subject"])
    return rows[-1].admission_id if rows else ""


def _asker_was_stopped(request: dict[str, Any]) -> bool:
    """A person's Stop of the turn that sent it stops the request too."""

    from agent_runtime.chats import chat_store_home

    home = chat_store_home(request["sender_root"]) if request.get("parent_turn_id") else None
    if home is None:
        return False
    _status, result = _standing(home, request["parent_turn_id"])
    return result is not None and result["state"] == "cancelled"


def _settle_far(note: dict[str, Any], request: dict[str, Any], in_background: Callable[..., Any]) -> None:
    from agent_runtime.running_work import claim_far_call, request_remote_cancel

    dispatch_id, spec = request["dispatch_id"], request["far"]
    stop = request.get("stop") or ("operator_stop" if _asker_was_stopped(request) else "")
    if stop and not request.get("sent"):
        _deliver_answer(note, request, {"state": "cancelled", "error": f"it was cancelled before it was sent ({stop})."})
        return
    if stop and _due_now("stop", dispatch_id, _AGAIN_S):
        in_background(request_remote_cancel, {"dispatch_id": dispatch_id, "remote_install_id": spec["remote_install_id"]},
                      reason=stop)
    if _due_now("ask", dispatch_id, _AGAIN_S) and claim_far_call(dispatch_id, spec["remote_install_id"], request["sender_root"]):
        in_background(_ask_far, note, request)


def _ask_far(note: dict[str, Any], request: dict[str, Any]) -> None:
    """Send the request to its install, or ask after it: the same id is the same turn there however often it is sent."""

    from agent_runtime.running_work import REMOTE_UNREACHABLE_REASON, far_result, release_far_call

    try:
        asked = bool(request.get("sent"))
        result = far_result(request["dispatch_id"], request["far"], sent=lambda: _mark(note, sent=True), asked=asked)
        away = result is not None and (result.get("remote") or {}).get("reason") == REMOTE_UNREACHABLE_REASON
        if result is None or (asked and away):
            if time.time() - request["dispatched_at"] < float(request["far"]["max_seconds"]) + KILL_GRACE_SECONDS:
                return
            result = {"state": "unknown", "error": "their computer did not answer in time; it may have run there."}
        _deliver_answer(note, request, result)
    finally:
        release_far_call(request["dispatch_id"])


def _mark(note: dict[str, Any], **facts: Any) -> bool:
    """Add to the request's note; False when it was answered meanwhile."""

    from agent_runtime.chat_turn import note_run

    for current, request in _notes():
        if current["submission_id"] == note["submission_id"]:
            kept = {key: value for key, value in current.items() if key not in ("submission_id", "root_session_id", "origin")}
            note_run(current["submission_id"], current["root_session_id"], {_KEY: {**request, **facts}}, **kept)
            return True
    return False


def _deliver_answer(note: dict[str, Any], request: dict[str, Any], result: dict[str, Any]) -> None:
    """Send the answer to the asker's chat once, as the agent that gave it, and drop the note. An owner that cannot take
    it now is asked again."""

    from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError

    from agent_runtime.chat_turn import AuthorityClient, drop_run, submit_lent_run
    from agent_runtime.chats import chat_store_home
    from agent_runtime.running_work import format_dispatch_delivery, sender_persona

    dispatch_id, root = request["dispatch_id"], request["sender_root"]
    if not _due_now("deliver", dispatch_id, _AGAIN_S):
        return
    home = chat_store_home(root) if sender_persona(root) else None
    if home is None:
        logger.warning("request %s answered, but no agent owns %r any more: its reply is dropped", dispatch_id, root)
    else:
        if request.get("far"):
            install = request["far"]["remote_install_id"]
            subject, author = agent_subject(install, install), _author(install, request["far"]["remote_display_name"])
        else:
            subject, author = _here(request["target_instance_id"])
        text = format_dispatch_delivery({**request, "state": result["state"], "result": _admitted_words(request, result),
                                         "completed_at": time.time(), "target_session_id": result.get("target_session_id")})
        try:
            sent = dict(subject=subject, submission_id=f"delivery:{dispatch_id}", turn_author=author)
            if request.get("lead"):  # the asking turn was another chat's request: what goes on with it still is
                submit_lent_run(AuthorityClient(), home, root, text, lead=request["lead"], **sent)
            else:
                AuthorityClient().submit(home, root, text, **sent)
        except GatewayRPCError as refusal:
            if str(refusal) in _FOR_NOW:
                return
            # A conflict is an earlier pass's delivery, with its own time in the text.
            if str(refusal) != "admission_conflict":
                logger.warning("the reply to request %s was refused by its chat's owner: %s", dispatch_id, refusal)
        except (GatewayClientError, TimeoutError):  # nothing sent, or not known: the same id again
            logger.info("the reply to request %s waits for its chat's owner", dispatch_id, exc_info=True)
            return
    drop_run(note["submission_id"])
    for key in [key for key in _NEXT if key.endswith(f":{dispatch_id}")]:
        del _NEXT[key]


def _admitted_words(request: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """The answer without its words when the thread they are from is another account's now."""

    from agent_runtime.chats import ChatNotFound, open_chat, recall_reader

    if request.get("far") or not result.get("reply"):
        return result
    try:
        with open_chat(result["target_session_id"]) as (chat, _db):
            if recall_reader(request["sender_root"]).admits(chat):
                return result
    except ChatNotFound:
        pass
    return {"state": "error", "error": "their thread is not yours to read any more, so the reply is not passed on."}


def stop_request(dispatch_id: str, *, reason: str = "operator_cancel") -> str | None:
    """Stop a request and no other work of its target; ``cancelled``, ``stopping`` or ``already_finished``, None when none
    of that id is owed an answer. Its answer still comes, and says it was stopped."""

    from agent_runtime.chat_turn import AuthorityClient

    note, request = next((pair for pair in _notes() if pair[1]["dispatch_id"] == dispatch_id), (None, None))
    if note is None:
        return None
    if request.get("far"):  # the serve holds the way there
        return "stopping" if _mark(note, stop=reason) else "already_finished"
    was = AuthorityClient().withdraw(Path(note["home"]), note["root_session_id"], _admission(note, request))
    return {"queued": "cancelled", "started": "stopping"}.get(was, "already_finished")


# ── a paired install's request, run here ─────────────────────────────────────


def _peer_submission(peer: str, turn_request_id: str) -> str:
    return f"dispatch:{peer}:{turn_request_id}"


def run_peer_request(args: Any, peer: str, session_id: str | None) -> dict[str, Any]:
    """The turn install *peer* asked for, on its target's chat owner; the payload its caller reads. ``session_id``: the
    chat of its own it goes on in, else a new one that is that install's alone. Waits on the request's own worker until the
    turn ends; asked again after a serve that died meanwhile, :func:`peer_answer` finds it."""

    from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError, GatewayUnavailableError

    from agent_runtime.chat_turn import AuthorityClient, bind_peer_turn_root, read_chat_turn_receipt, run_turn_target, submit_lent_run
    from agent_runtime.running_work import derive_dispatch_title, resolve_chat_lane_target

    asked, submission_id, subject = args.client_message_id, _peer_submission(peer, args.client_message_id), agent_subject(peer, peer)
    admitted = run_turn_target(args)
    if not admitted.get("ok"):
        return admitted
    target, refusal = resolve_chat_lane_target(admitted.get("persona_instance_id") or args.persona_id)
    if refusal is not None:
        return json.loads(refusal)
    client = AuthorityClient()
    try:
        home = _target_home(target.persona)
        if not session_id:
            session_id = client.create_chat(home, target.instance_id, title=args.title or derive_dispatch_title(args.message),
                                            request_id=f"peer-open-{peer}-{asked}", peer_install_id=peer)
            bind_peer_turn_root(asked, peer, session_id)
        receipt = submit_lent_run(client, home, session_id, args.message, subject=subject, submission_id=submission_id,
                                  turn_author=_author(peer, _install_name(peer)), max_wall_seconds=args.max_seconds,
                                  lead=f"install:{peer}")
    except (GatewayRPCError, GatewayUnavailableError, SendRefused) as refused:
        return _answer_payload({"state": "error", "error": f"{refused}; nothing ran."}, session_id)
    stopped = False
    while (answer := _standing(home, submission_id, subject)[1]) is None:
        time.sleep(1.0)
        try:
            if not stopped and getattr(read_chat_turn_receipt(asked), "stop_requested", False):
                client.withdraw(home, session_id, receipt["admission_id"])
                stopped = True
            elif _due_now("wake", submission_id, _WAKE_S):
                client.receipt(home, session_id, receipt["admission_id"])
        except (GatewayClientError, TimeoutError):  # asked again on a later round
            logger.info("the owner of chat %s does not answer yet", session_id)
    return _answer_payload(answer, session_id)


def _install_name(peer: str) -> str:
    from agent_runtime.devices import peer_store_root, usable_peers

    return next((str(row.record.display_name) for row in usable_peers(peer_store_root())
                 if row.record.peer_install_id == peer), "")


def _answer_payload(result: dict[str, Any], session_id: str | None) -> dict[str, Any]:
    from agent_runtime.chat_turn import ChatErrorKind

    ok = result["state"] == "completed"
    kind = {"unknown": str(ChatErrorKind.CHAT_TURN_MAY_HAVE_RUN)}.get(result["state"], "agent_request_failed")
    return {"ok": ok, "capability_id": "mission.chat.message", "session_id": session_id, "reply": result.get("reply") or "",
            "state": result["state"], **({"clarify_request": asked} if (asked := result.get("clarify_request")) else {}),
            **({} if ok else {"error": result["error"], "error_kind": kind, "stopped": result["state"] == "cancelled"})}


def peer_answer(peer: str, turn_request_id: str) -> dict[str, Any] | None:
    """The payload of the turn install *peer* asked for earlier, once it ended; None before."""

    from agent_runtime.chats import open_chat_stores

    submission_id, subject = _peer_submission(peer, turn_request_id), agent_subject(peer, peer)
    with open_chat_stores() as stores:
        homes = {scope.head_home for scope, db in stores if db is not None}
    for home in homes:
        _status, result = _standing(home, submission_id, subject)
        if result is not None:
            return _answer_payload(result, result.get("target_session_id"))
    return None
