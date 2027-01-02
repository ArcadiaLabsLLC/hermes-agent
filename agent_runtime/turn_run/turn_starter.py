"""Who started a turn, off the records of the session owner: a person, one of their devices, or the gateway itself.

``authority_policy`` binds what is answered here around the turn; what cannot be read is held as an outsider's.
"""

from __future__ import annotations

import logging
from dataclasses import replace

__layer__ = "lanes"
__all__ = ["_as_for_a_persons_message", "_attendance", "_sent_from_an_app", "_turn_requester"]

logger = logging.getLogger(__name__)


def _attendance(owner, submission_id, run):
    """Whether a person sent this turn (``turn_attendance.started_by_itself``). A round the gateway queued itself, as a
    Work task's goal goes on, is what the last message sent before it was."""
    from agent_runtime.chat_turn import turn_requester
    from agent_runtime.chat_turn import started_by_itself
    from agent_runtime.vocabulary import CALLER_UNKNOWN
    from gateway.session_persistence import authority_persistence

    author = watched = None
    if owner:
        authority, session_id, _generation = owner
        rows = authority_persistence(authority).admissions.list(session_id=session_id, pending_only=False)
        running = (authority.sessions[session_id].event_stream.execution or {}).get("admission_id")
        own = next((row for row in rows if row.admission_id == running), None)
        now, watched = (own.seq, not own.principal_id.startswith("automation:")) if own is not None else (-1, False)
        # MUTATION: keep the round's own row and test_a_work_tasks_next_round_is_the_work_tasks reddens.
        sent = max((row for row in rows if row.seq <= now and not row.principal_id.startswith("automation:")),
                   key=lambda row: row.seq, default=None)
        if sent is not None:
            submission_id = submission_id or sent.request_id
            author = (sent.payload.get("cli_turn_v1") or {}).get("turn_author")
    by_a_person = turn_requester().kind != CALLER_UNKNOWN and not (author or {}).get("is_bot")
    if str(submission_id or "").startswith("discussion:"):  # a member's message is a bot's: its proven sender counts
        by_a_person = turn_requester().kind != CALLER_UNKNOWN
    return started_by_itself(submission_id, by_a_person=by_a_person, no_person=run.get("no_person"), lead=run.get("lead"),
                             watched=watched)


def _as_for_a_persons_message():
    from agent_runtime.chat_turn import started_by_itself

    return started_by_itself("ahead", by_a_person=True, watched=True)


def _turn_requester(owner):
    """Who started the turn, off its admission's principal; ``UNKNOWN_CALLER``, which is held like any outsider, for
    one that is neither you nor your device, or that cannot be read. A turn the gateway queued itself (a goal round,
    a finished process or sub-agent) names nobody, and no record says which message set it off: it is yours only when
    every message sent before it, to this chat or one it was branched from, is; and of the devices that wrote there, one
    not proven to be on this account stands for all."""
    from agent_runtime.devices import turn_is_on_own_account
    from agent_runtime.vocabulary import CALLER_UNKNOWN, LOCAL_CONSOLE, UNKNOWN_CALLER

    try:
        from gateway.session_persistence import authority_persistence

        authority, session_id, _generation = owner
        admissions = authority_persistence(authority).admissions
        row = admissions.get(admission_id=authority.sessions[session_id].event_stream.execution["admission_id"])
        if not row.principal_id.startswith("automation:"):
            return _sender(row)
        senders = [_sender(sent) for sent in _sent_before(authority, session_id, row.seq)]
        if any(sender.kind == CALLER_UNKNOWN for sender in senders):
            return UNKNOWN_CALLER
        # MUTATION: answer the first sender and test_what_is_the_accounts_own's round goes on as the own phone's.
        return min((sender for sender in senders if sender is not LOCAL_CONSOLE), key=turn_is_on_own_account,
                   default=LOCAL_CONSOLE)
    except Exception:
        logger.warning("who started this turn cannot be read; it is held as an outsider's", exc_info=True)
        return UNKNOWN_CALLER


def _sent_from_an_app(owner):
    """Whether the running turn answers a message somebody wrote on a messaging app; no when that cannot be read."""
    from gateway.session_persistence import authority_persistence

    try:
        authority, session_id, _generation = owner
        running = authority.sessions[session_id].event_stream.execution["admission_id"]
        row = authority_persistence(authority).admissions.get(admission_id=running)
        return row.principal_id.startswith("messaging:")
    except Exception:
        logger.warning("who wrote in the chat of session %s cannot be read", owner and owner[1], exc_info=True)
        return False


def _sender(row):
    """Who sent an admission, a paired device by its id."""
    from agent_runtime.chat_turn import principal_caller
    from agent_runtime.devices import labelled_device
    from agent_runtime.vocabulary import CALLER_DEVICE

    caller = principal_caller(row.principal_id)
    return replace(caller, device_id=labelled_device(row.payload)) if caller.kind == CALLER_DEVICE else caller


def _sent_before(authority, session_id, seq):
    """The people's admissions before *seq* in the chat and in each chat it was branched from: a branch copies the
    words, not who sent them. A compressed chat keeps its first id, and a reset starts without the words. Raises when a
    chat on the way is gone, does not read, or holds words no admission accounts for: a chat from before the session
    authority (``old_chats.adopt_chat``) says nowhere that a bot did not write in it. The person's own terminal is theirs."""
    from gateway.session_authorities import admission_owner
    from gateway.session_persistence import authority_persistence

    store, sent, seen = authority_persistence(authority), [], set()
    while session_id:
        chat = store.sessions.get(session_id)
        if chat is None or chat.model_config_corrupt or session_id in seen:
            raise LookupError(f"who wrote in chat {session_id} cannot be read")
        seen.add(session_id)
        own = [row for row in store.admissions.list(session_id=session_id, pending_only=False)
               if row.seq < seq and not row.principal_id.startswith("automation:")]
        origin = None if chat.reset_from else chat.branched_from or chat.parent_session_id
        if not own and (len(seen) == 1 or not origin):  # an unwritten branch between two others adds no words
            raise LookupError(f"nobody is recorded as writing in chat {session_id}")
        if not origin and chat.source not in ("cli", "tui") and _older_words(store, session_id):
            raise LookupError(f"chat {session_id} holds words from before its senders were recorded")
        sent += own
        session_id = admission_owner(authority, origin) if origin else None
    return sent


def _older_words(store, session_id):
    """Whether the chat held a message to its agent when its first admitted turn started."""
    from agent_runtime.upstream_doors import session_db_read_all

    return bool(session_db_read_all(store, (
        "SELECT 1 FROM messages WHERE session_id=? AND role='user' AND id<=("
        "SELECT MIN(transcript_mark) FROM session_admissions WHERE target_session_id=?) LIMIT 1"),
        (session_id, session_id)))
