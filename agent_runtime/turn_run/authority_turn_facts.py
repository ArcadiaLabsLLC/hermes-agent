"""What a persona's turn on upstream's session authority leaves beside its history rows: one append-only line
per turn in ``<profile_home>/turn_facts/<chat root>.jsonl``, written once when the policy door
(:mod:`.authority_policy`) closes the turn, and sent live as ``plugin.eternia-harness.turn.facts`` on the
session's own replayable stream, before the gateway publishes ``message.complete``.

A line joins its history row on ``display_metadata.submission_id``. A turn that merged several of the
person's queued messages lists them all in ``submission_ids``. A line holds:

- ``origin``: who sent the turn: ``kind``, ``ref`` and ``sender``. The kind is the submission id's prefix (``ref``
  what follows it) as far as the admission's proven principal may send one: a person's own computer or phone is
  ``user`` whatever it named the message, and anyone else's plain message is ``other``. A relayed agent request is
  ``agent``; a delivered agent result is ``delivery``, its ``ref`` the dispatch id and its ``session_id`` the first id
  of the chat the result was written in (absent for a paired install's, whose chat is not here). ``sender`` is the admission's
  author, and for an ``other`` the id its principal proves. A turn the gateway started itself (finished background
  work, a goal round) is ``automatic``: it has no submission, and ``submission_id`` is its row's ``message_id``.
- ``voice_turn``: true when the person said the message aloud, off its admission; absent when it was typed.
- ``turn_model``: the model asked for with this one message, off its admission (Answer again with another model);
  absent otherwise. ``model`` is what answered, a fallback too.
- ``run_budget``: the run's budget accounting (:func:`.run_budget.safe_accounting_block`), its trip
  included; None when the turn ran under no budget.
- ``checkpoint``: the wall checkpoint's summary when it engaged, else None.
- ``model``, ``provider``, ``reasoning_effort``, ``reasoning_tokens``: what answered, and this turn's thinking tokens
  (:func:`answered_with`); absent when no model answered.
- ``usage``: the tokens of this turn's calls, what answered and the account or plan each billed
  (``record.turn_usage``); no prices, and absent when no call was made. The RPC adds ``cost`` to it when asked.
- ``turn_outcome``: the tests the turn ran, the commits it made and the files it wrote, secrets masked
  (``record.turn_outcome``); absent when it left none.
- ``reply_added``: what the live reply ended with and its history row does not hold, secrets masked: the warning that an
  edit failed, or the reason a reply is empty. The row's words are not repeated; absent when nothing was added.
- ``face``: the face the turn's last answer was saved with (``display_metadata.face`` of its row), for a chat that is
  opened again while the agent replies; absent for an agent without faces and for a reply that says nothing on purpose.
- ``cut_off``: true when Hermes itself stopped or restarted under the turn (Eternia was closed): nobody pressed Stop.
  Absent for a turn a person stopped, which upstream reports with the same outcome.
- ``plan_progress``: where the plan stood when the turn ended, in the shape ``tool.extra`` brings it live; only on a
  turn that called ``todo_list``, and None when it left no plan. The chat's newest line with the key is its plan now.
- ``unread_steers``: what a person added to the turn, one text each time, that nobody read: they stopped it, or
  it ended before its first step. Secrets masked; absent when there is none.
- ``clarify_request``: the question a turn ended with that nobody watched, or whose person had closed Eternia. ``question_waits``, beside it as the line is told
  and read (never kept): true while it is the chat's newest line, false once a person skipped it. A skip is a line of
  its own, ``question_skipped``: the question's submission id (:func:`skip_question`).
- ``notices``: the harness notices steered into the turn (``code``, ``title``, ``text``).

It is a fact log, not state: nothing reads it to decide what runs. The ``turn_facts`` RPC reads it back for a
reload, and answers a waiting or running message with its ids, its origin and what was asked with it, off its admission; the plugin's ``on_session_delete`` removes it with its chat (an archived chat keeps it).
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import register_process_state

__layer__ = "lanes"
__all__ = ["REFUSED_CALLS", "answered_with", "far_pictures", "forget_turn_facts", "keep_far_pictures", "leave_question_open", "note_plan_call", "own_message", "own_words",
           "read_turn_facts", "record_turn_facts", "skip_question", "skipped_question_note"]

logger = logging.getLogger(__name__)

#: A session id names a file here: nothing that could leave the folder.
_SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")
#: The sender kind a submission id's prefix names; any other id is the person's own message.
_ORIGINS = {"work": "work", "sched": "schedule", "run": "run", "dispatch": "agent", "delivery": "delivery",
            "msg": "messaging", "lens": "lens", "discussion": "discussion"}
#: What a sender that is neither this computer nor its Lens may be: never a row, a schedule or the person.
_OUTSIDERS = frozenset({"agent", "delivery", "messaging", "discussion"})
_FACTS_EVENT = "turn.facts"
#: Beside a chat's facts: the pictures in it that lie on a paired computer.
_FAR_PICTURES = ".pictures"
#: Beside them too: the calls Hermes refused in the chat (``refused_call_records``).
REFUSED_CALLS = ".refused"
#: The agent attribute the turn's steered notices wait on, the latest per code: the one
#: ``agent_runtime.chat_turn.steer_runtime_notice`` writes.
_NOTICES_ATTR = "_turn_runtime_notices"
#: The agent attribute that says its running turn called ``todo_list``.
_PLAN_ATTR = "_turn_called_todo_list"
#: The agent attribute its last turn's calls and ``turn_outcome`` fold wait on (``operator_turn_runtime``).
_SPENT_ATTR = "_turn_spent_and_left"
#: What a row of each ``turn_outcome`` list says in words.
_LEFT_WORDS = {"tests": "command", "commits": "command", "files": "path"}


#: What a running turn asked the person who closed Eternia, by its chat, until the turn's line is written.
_left: dict[str, dict[str, Any]] = {}
register_process_state(__name__, _left.clear, holds=("_left",))
#: A chat's newest line decides whether its question waits: a skip looks and writes in one step.
_WRITING = threading.Lock()


def record_turn_facts(ctx: Any, turn: Any, notice: dict[str, str] | None = None,
                      unread_steers: list[str] | None = None) -> dict[str, Any] | None:
    """Append the turn's line and send it to the chat's viewers; the line, or None when the turn names no
    submission. ``turn`` is the policy's ``OperatorTurn``, None when the policy refused the turn before composing
    one, with the ``notice`` that says why. Never raises: a fact log never fails the turn it describes."""

    try:
        return _append_turn_line(ctx, turn, notice, unread_steers)
    except Exception:
        logger.warning("turn facts for session %s not recorded", getattr(ctx, "session_id", ""), exc_info=True)
        return None


def _append_turn_line(ctx: Any, turn: Any, notice: dict[str, str] | None,
                      unread_steers: list[str] | None) -> dict[str, Any] | None:
    from hermes_cli.plugin_events import emit_plugin_session_event

    from agent_runtime.chats import face_of_last_answer, redacted_chat_text
    from agent_runtime.runtime_config import PLUGIN_ID

    from agent_runtime.turn_run.run_budget import safe_accounting_block

    session_id = _chat_root(str(ctx.session_id or ""))
    ids = _submission_ids(ctx)
    path = _facts_path(session_id)
    if path is None:
        return None
    if ids:
        origin = _settled_origin(ctx, ids[0])
    # MUTATION: write no line and test_each_kind_of_background_work's chat cannot say its wakes were automatic.
    elif automatic := _automatic(session_id, str(ctx.inbound_message_id or "")):
        ids, origin = [automatic], {"kind": "automatic", "ref": automatic}
    else:
        return None
    checkpoint = getattr(turn, "wall_checkpoint", None)
    accounting = turn.ledger.accounting() if turn is not None else {"budgets": []}
    agent = getattr(turn, "agent", None)
    line = {
        "v": 1, "session_id": session_id, "submission_id": ids[0], "submission_ids": ids, "origin": origin, **_asked_with(_with_admissions(lambda held: held.get(admission_id=str(ctx.inbound_message_id or "")))),
        "run_budget": safe_accounting_block(accounting) if accounting["budgets"] else None,
        "checkpoint": checkpoint.summary() if checkpoint is not None and checkpoint.engaged else None,
        **(getattr(turn, "answered", None) or {}),
        **_spent_and_left(agent, getattr(turn, "answered", None) or {}), **_plan_of_the_turn(agent), **_question_of_the_turn(turn),
        **({"face": face} if (face := face_of_last_answer(agent)) else {}),
        # MUTATION: leave it out and test_a_reply_cut_off_by_closing_says_so's turn reads as stopped by the person.
        **({"cut_off": True} if getattr(turn, "cut_off", False) else {}),
        # Masked as the chat's rows and its settled messages are (``chats.mask_settled_inputs``).
        # MUTATION: write them as they are and test_words_added_before_a_stop_come_back finds the key on disk.
        **({"unread_steers": [redacted_chat_text(text) for text in unread_steers]} if unread_steers else {}),
        "notices": [*_take_notices(agent), *([notice] if notice else [])],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with _WRITING:
        _write(path, line)
    if "clarify_request" in line:
        line["question_waits"] = True
    emit_plugin_session_event(PLUGIN_ID, session_id, _FACTS_EVENT, line)
    return line


def _write(path: Path, line: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(line, ensure_ascii=False, allow_nan=False) + "\n")


def skip_question(session_id: str, submission_id: str) -> dict[str, str]:
    """A person will not answer the question the unwatched turn ``submission_id`` ended with: ``{status}``, ``skipped``, or
    ``already_resolved`` when it does not wait any more. Told as the skip of a live question is; nothing is sent."""

    from hermes_cli.plugin_events import emit_plugin_session_event

    from agent_runtime.chats import owner_prompt_settled
    from agent_runtime.runtime_config import PLUGIN_ID

    with _WRITING:
        line = next(iter(read_turn_facts(session_id, [submission_id])), {})
        if not line.get("question_waits"):
            return {"status": "already_resolved"}
        root = line["session_id"]
        _write(_facts_path(root), {"v": 1, "session_id": root, "question_skipped": submission_id})
    emit_plugin_session_event(PLUGIN_ID, root, _FACTS_EVENT, {**line, "question_waits": False})
    owner_prompt_settled(session_id=root, kind="clarify", prompt_id=submission_id)
    return {"status": "skipped"}


def skipped_question_note(session_id: str) -> str:
    """What the chat's next answered turn is told of a skipped question; ``""`` without one."""

    path = _facts_path(_chat_root(session_id))
    for line in reversed(_kept_lines(path) if path is not None else []):
        if line.get("question_skipped"):
            return ("[The person skipped the question you last asked in this chat. No answer to it will come: do not wait "
                    "for one.]")
        if line.get("model"):  # a turn that reached no model was told nothing
            break
    return ""


def note_plan_call(tool_name: Any = None, session_id: Any = None, **_context: Any) -> None:
    """``post_tool_call``: the running turn called ``todo_list``; a helper's own list is not the chat's plan."""
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    if tool_name == "todo_list" and agent is not None and session_id == agent.session_id:
        setattr(agent, _PLAN_ATTR, True)


def _plan_of_the_turn(agent: Any) -> dict[str, Any]:
    from agent_runtime.chat_turn import todo_items_of
    from agent_runtime.chat_turn import safe_plan_progress
    from agent_runtime.turn_run.profile_runner.tool_payloads import todo_plan_progress

    # MUTATION: answer for every turn and test_a_reopened_chat_knows_how_far_its_plan_is's plain turn carries a plan.
    if not getattr(agent, _PLAN_ATTR, False):
        return {}
    setattr(agent, _PLAN_ATTR, False)
    return {"plan_progress": safe_plan_progress(todo_plan_progress(todo_items_of(agent)))}


def _spent_and_left(agent: Any, answered: dict[str, Any]) -> dict[str, Any]:
    """The turn's ``usage`` and ``turn_outcome``, read off the turn's own calls whether or not it ended with a reply."""
    from agent_runtime.chat_turn import usage_of_calls
    from agent_runtime.vocabulary import scrub_secret_values

    calls, outcome = getattr(agent, _SPENT_ATTR, None) or ((), None)
    if outcome is None:
        return {}
    # MUTATION: keep it on the agent and a turn refused before its first call repeats the last one's.
    setattr(agent, _SPENT_ATTR, None)
    usage = usage_of_calls(list(calls), provider=answered.get("provider") or getattr(agent, "provider", None),
                           model=answered.get("model") or getattr(agent, "model", None))
    left = outcome.block()
    for rows, said in ((left[kind], said) for kind, said in _LEFT_WORDS.items()) if left else ():
        for row in rows:  # this file is kept
            row[said] = scrub_secret_values(row[said])
    return {**({"usage": usage} if usage else {}), **({"turn_outcome": left} if left else {})}


def _question_of_the_turn(turn: Any) -> dict[str, Any]:
    """The question the turn ended with, for whoever sent it: one nobody watches (``MissionChatClarifyCapture``), or one
    whose person closed Eternia (:func:`leave_question_open`)."""

    request = getattr(turn, "request", None)
    capture = getattr(getattr(request, "clarify_callback", None), "__self__", None)
    asked = _left.pop(str(getattr(request, "root_chat_session_id", "")), None) or getattr(capture, "request", None)
    # MUTATION: answer {} and test_a_question_asked_back_is_answered_in_its_thread never reaches the asker.
    # The agent that asked: ``clarify_waiting`` lists the question while it is not answered.
    return {"clarify_request": asked, "persona_instance_id": request.persona_instance_id} if isinstance(asked, dict) else {}


def leave_question_open(session_id: str, question: str, choices: list[str]) -> None:
    """The running turn of ``session_id`` ends with ``question``, which nobody is there to answer. One it asks besides
    joins it, and then no choice answers them all."""

    chat = _chat_root(session_id)
    before = _left.get(chat)
    if before is None:
        _left[chat] = {"question": question, **({"choices": list(choices)} if choices else {})}
    elif question not in before["question"]:
        _left[chat] = {"question": f"{before['question']}\n\n{question}"}


def question_asked_back(submission_id: str) -> dict[str, Any] | None:
    """The question the turn of another agent's request ``submission_id`` ended with, as ``{clarify_token,
    chat_session_id, requested_by, question, choices, …}``; None for any other. The request's id is its token;
    ``requested_by`` is who sent it, off its admission: ``agent:<id>``, or ``peer:<install id>`` of a paired install."""

    from gateway.session_identity import parse_authenticated_subject

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.vocabulary import AGENT_SUBJECT_PROVIDER, PEER_REQUESTED_BY_PREFIX

    if not submission_id.startswith("dispatch:") or (took := _took(submission_id)) is None:
        return None
    home, chat, principal = took
    provider, install, agent = parse_authenticated_subject(principal) or ("", "", "")
    if provider != AGENT_SUBJECT_PROVIDER:
        return None
    by = f"{PEER_REQUESTED_BY_PREFIX}{install}" if agent == install else f"agent:{agent}"
    with process_home_scope(home):
        asked = next((line["clarify_request"] for line in read_turn_facts(chat, [submission_id])
                      if line.get("clarify_request")), None)
    return {**asked, "clarify_token": submission_id, "chat_session_id": chat, "requested_by": by} if asked else None


def own_message(ctx: Any) -> str | None:
    """The submission this computer's person or a paired device's wrote for this turn; None when anything it answers
    came from something or someone else, or that cannot be told."""

    ids = _submission_ids(ctx)
    try:
        return ids[0] if ids and all(_settled_origin(ctx, one)["kind"] == "user" for one in ids) else None
    except Exception:
        logger.warning("who sent the turn of session %s cannot be told", ctx.session_id, exc_info=True)
        return None


def own_words(ctx: Any, stored: Any) -> str | None:
    """The person's part of a message upstream joined with background results that waited beside it
    (``gateway.session_queue_batch``), whose row would show them the results as their own words; None for any other."""

    labels = {True: "[Internal notification, not user input]\n", False: "[User message]\n"}
    if isinstance(stored, list) and stored and isinstance(stored[0], dict):  # with pictures: the text names them too
        stored = stored[0].get("text")
    if not isinstance(stored, str) or not _submission_ids(ctx) or not all(label in stored for label in labels.values()):
        return None
    root = _chat_root(str(ctx.session_id or ""))
    said, automatic, at = [], False, min(stored.index(label) for label in labels.values())
    before = stored[:at]  # a picture's note
    for row in sorted(_with_admissions(lambda held: held.list(session_id=root)) or (), key=lambda row: row.seq):
        if row.status != "started":
            continue
        result = row.principal_id.startswith("automation:")
        if not stored.startswith(labels[result], at):
            return None
        start, at = at + len(labels[result]), at + len(labels[result]) + len(row.payload["text"])
        automatic = automatic or result
        said += [] if result else [stored[start:at]]
        at += len("\n\n") if stored.startswith("\n\n", at) else 0
    return before + "\n\n".join(said) + stored[at:] if automatic else None


def _submission_ids(ctx: Any) -> list[str]:
    metadata = ctx.persist_user_display_metadata or {}
    return [str(i) for i in (metadata.get("submission_ids") or [metadata.get("submission_id")]) if i]


def answered_with(agent: Any, raw: dict[str, Any]) -> dict[str, Any]:
    """What answered the turn whose upstream result is ``raw``: a fallback that took over, a saved local model by the
    name the person gave it. ``reasoning_tokens`` sums this turn's calls (upstream's own field runs on over the chat)."""

    if raw.get("failed") or not raw.get("api_calls"):
        return {}
    model, provider = raw.get("model"), raw.get("provider")
    # MUTATION: skip this and test_a_turn_on_a_saved_local_model's line names the router's alias.
    if (saved := getattr(agent, "_saved_local_model", None)) and model == saved[0]:
        _, model, provider = saved
    effort = getattr(agent, "reasoning_config", None) or {}
    return {**_reply_added(raw), "model": model, "provider": provider,
            "reasoning_effort": "none" if effort.get("enabled") is False else effort.get("effort"),
            # MUTATION: read raw["reasoning_tokens"] and the second turn of test_a_turns_facts_name_what_answered adds up.
            "reasoning_tokens": sum(row["reasoning_tokens"] for row in raw.get("usage_ledger") or ()) or None}


def _reply_added(raw: dict[str, Any]) -> dict[str, str]:
    """``reply_added``: upstream words it after the reply is stored (``agent.turn_finalizer``), and never on an
    interrupted turn, whose ``final_response`` may be the engine's account of where the stop landed."""
    from agent_runtime.vocabulary import scrub_secret_values

    # MUTATION: skip this and test_a_stopped_turn's chat reads "Operation interrupted: …" as the agent's words.
    if raw.get("interrupted"):
        return {}
    said, last = raw.get("final_response"), (raw.get("messages") or [{}])[-1]
    kept = (last.get("content") if last.get("role") == "assistant" else "") or ""
    kept = "" if kept == "(empty)" else kept  # what upstream stores for a reply of no words
    if not isinstance(said, str) or not isinstance(kept, str) or not said.startswith(kept):
        return {}  # a plugin reworded the reply
    added = said[len(kept):].strip()
    # MUTATION: answer {} and test_what_is_put_under_a_reply_is_there_when_the_chat_is_reopened misses the warning.
    return {"reply_added": scrub_secret_values(added)} if added else {}


def _take_notices(agent: Any) -> list[dict[str, str]]:
    kept = getattr(agent, _NOTICES_ATTR, None) or {}
    if kept:
        setattr(agent, _NOTICES_ATTR, {})
    return list(kept.values())


def _automatic(session_id: str, message_id: str) -> str:
    """``message_id``, which the turn's row carries too, when the gateway admitted the turn itself; else ``""``."""
    rows = _with_admissions(lambda held: held.match(session_id=session_id, request_id=message_id)) or ()
    return message_id if any(row.principal_id.startswith("automation:") for row in rows) else ""


def _settled_origin(ctx: Any, submission_id: str) -> dict[str, Any]:
    """The running turn's origin, off its admission (``ctx.inbound_message_id``)."""
    from gateway.session_ingress import admission_author

    row = _with_admissions(lambda held: held.get(admission_id=str(ctx.inbound_message_id or "")))
    return _origin(submission_id, row.principal_id if row is not None else "", admission_author.get())


def _asked_with(row: Any) -> dict[str, Any]:
    """``voice_turn`` and ``turn_model`` of an admission. Messages that ran as one turn were all spoken or all typed, and
    one with a model of its own runs alone (``gateway.session_queue_batch``)."""

    payload = row.payload if row is not None else {}
    model = ((payload.get("cli_turn_v1") or {}).get("model_override") or {}).get("model")
    # MUTATION: answer {} and test_a_spoken_message_says_so's reopened chat shows it as typed.
    return {**({"voice_turn": True} if (payload.get("surface_v1") or {}).get("voice_turn") else {}),
            **({"turn_model": model} if model else {})}


def _origin(submission_id: str, principal: str, author: Any) -> dict[str, Any]:
    from agent_runtime.chat_turn import principal_caller
    from agent_runtime.vocabulary import AGENT_CALLER, CALLER_UNKNOWN, LENS_CALLER, LOCAL_CONSOLE
    from gateway.session_identity import parse_authenticated_subject

    prefix, _, ref = submission_id.partition(":")
    named, caller = _ORIGINS.get(prefix) if ref else None, principal_caller(principal)
    # MUTATION: trust every sender's prefix and test_a_waiting_message_says_who_sent_it's outsider is a Work row.
    if caller.kind == CALLER_UNKNOWN:
        kind = named if named in _OUTSIDERS else "other"
    elif caller in (LOCAL_CONSOLE, LENS_CALLER) or named == "discussion":
        kind = named or "user"
    else:  # a paired device: a person's message, whatever it is called
        kind = "user"
    origin: dict[str, Any] = {"kind": kind, "ref": ref if kind == named else submission_id}
    sender = {key: author.get(key) for key in ("id", "name")} if isinstance(author, dict) else {}
    if kind == "other":
        sender = {"id": (parse_authenticated_subject(principal) or ("", "", None))[2], "name": sender.get("name")}
    if any(sender.values()):
        origin["sender"] = sender
    # MUTATION: skip the caller and test_an_outsiders_delivery_names_no_chat learns where another agent works.
    if kind == "delivery" and caller == AGENT_CALLER and (chat := _chat_that_answered(ref)):
        origin["session_id"] = chat
    return origin


def _chat_that_answered(dispatch_id: str) -> str:
    """The first id of the chat here that took the request ``dispatch_id``; ``""`` when none did."""

    took = _took(f"dispatch:{dispatch_id}")
    return took[1] if took else ""


def _took(submission_id: str) -> tuple[Path, str, str] | None:
    """``(home, first id, sender's principal)`` of the chat here that took the message ``submission_id``."""
    from agent_runtime.chats import chat_store_reader

    from agent_runtime.store import owner_homes

    for home in owner_homes():
        try:
            with chat_store_reader(home) as db:
                if rows := db.admissions.match(request_id=submission_id):
                    chat = rows[-1].target_session_id
                    return home, next(iter(db.lineage.lineage(chat)), chat), rows[-1].principal_id
        except Exception:
            logger.warning("the chats of %s cannot be read for the message %s", home, submission_id, exc_info=True)
    return None


def _with_admissions(read: Any) -> Any:
    """``read(the profile's admissions)``, or None when they do not read: an origin decides nothing."""
    from hermes_constants import get_hermes_home
    from agent_runtime.chats import chat_store_reader

    try:
        with chat_store_reader(get_hermes_home()) as db:
            return read(db.admissions)
    except Exception:
        logger.warning("the chat's waiting messages cannot be read", exc_info=True)
        return None


def _unfinished(session_id: str) -> list[dict[str, Any]]:
    """A line for each message that waits or runs in the chat: who sent it, and nothing not known yet. A message is
    admitted before any viewer hears of it, so none is asked about too early."""

    lines = []
    for row in _with_admissions(lambda held: held.list(session_id=session_id)) or ():
        if row.principal_id.startswith("automation:"):
            continue  # upstream's own rounds say so in ``pending``
        author = next((held["turn_author"] for held in row.payload.values()
                       if isinstance(held, dict) and held.get("turn_author")), None)
        lines.append({"v": 1, "session_id": session_id, "submission_id": row.request_id,
                      "submission_ids": [row.request_id], "origin": _origin(row.request_id, row.principal_id, author), **_asked_with(row)})
    return lines


def read_turn_facts(session_id: str, submission_ids: Any = None) -> list[dict[str, Any]]:
    """The chat's lines in the order written, then one for each message that waits or runs (:func:`_unfinished`);
    only those naming one of ``submission_ids`` when given."""

    session_id = _chat_root(str(session_id or ""))
    path = _facts_path(session_id)
    if path is None:
        return []
    wanted = {str(i) for i in submission_ids} if isinstance(submission_ids, (list, tuple)) else None
    kept, told = [], set()
    for line in _kept_lines(path):
        if skipped := line.get("question_skipped"):
            if kept and kept[-1].get("submission_id") == skipped:
                kept[-1]["question_waits"] = False
            continue
        told.update(line.get("submission_ids") or ())
        kept.append(line)
    coming = [line for line in _unfinished(session_id) if line["submission_id"] not in told]
    # A message on its way may be the person's answer.
    if kept and not coming and kept[-1].get("clarify_request"):
        kept[-1].setdefault("question_waits", True)
    return [line for line in kept + coming if wanted is None or wanted & set(line.get("submission_ids") or ())]


def _kept_lines(path: Path) -> list[dict[str, Any]]:
    lines = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else ():
        try:
            line = json.loads(raw)
        except ValueError:
            continue  # a line cut by a crash mid-write
        if isinstance(line, dict):
            lines.append(line)
    return lines


def forget_turn_facts(session_ids: Iterable[str]) -> None:
    """The deleted chats' facts go with them."""

    for sid in session_ids:
        path = _facts_path(str(sid or ""))
        if path is not None:
            path.unlink(missing_ok=True)
            path.with_suffix(_FAR_PICTURES).unlink(missing_ok=True)
            path.with_suffix(REFUSED_CALLS).unlink(missing_ok=True)


def keep_far_pictures(home: Path, session_id: str, install: str, media: Any) -> None:
    """Keep the handles paired install ``install`` minted for the pictures its reply in this chat names: the files are
    on its disk, so nothing here can find them again. They go with the chat."""

    path = _facts_path(session_id, home)
    if path is None or not isinstance(media, list) or not media:
        return
    path = path.with_suffix(_FAR_PICTURES)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({"peer_install_id": install, "sender_session_id": session_id, "media": media}, ensure_ascii=False)
    if not path.is_file() or line not in path.read_text(encoding="utf-8").splitlines():  # a reply sent again
        with path.open("a", encoding="utf-8") as out:
            out.write(line + "\n")


def far_pictures() -> list[dict[str, Any]]:
    """Every chat's :func:`keep_far_pictures`, newest first, as the media scope takes them (it checks each again)."""

    from agent_runtime.store import owner_homes

    kept = []
    for path in (path for home in owner_homes() for path in (home / "turn_facts").glob(f"*{_FAR_PICTURES}")):
        try:
            kept.append((path.stat().st_mtime, path.read_text(encoding="utf-8").splitlines()))
        except OSError:
            continue  # its chat was just deleted
    rows = []
    for raw in (raw for _at, lines in sorted(kept, reverse=True) for raw in reversed(lines)):
        try:
            rows.append(json.loads(raw))
        except ValueError:
            continue  # a line cut by a crash mid-write
    return rows


def _chat_root(session_id: str, home: Path | None = None) -> str:
    """The chat's first part, whose id the lists and the stream name: a compression moves its turns to a new part."""

    from hermes_constants import get_hermes_home
    from agent_runtime.chats import chat_store_reader

    with chat_store_reader(Path(home or get_hermes_home())) as db:
        # MUTATION: answer ``session_id`` and test_authority_compressed_chat loses the turns after the compression.
        return next(iter(db.lineage.lineage(session_id)), session_id)


def _facts_path(session_id: str, home: Path | None = None) -> Path | None:
    from hermes_constants import get_hermes_home

    if not _SESSION_ID.fullmatch(session_id) or ".." in session_id:
        return None
    return Path(home or get_hermes_home()) / "turn_facts" / f"{session_id}.jsonl"
