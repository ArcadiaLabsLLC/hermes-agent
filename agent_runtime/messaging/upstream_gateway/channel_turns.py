"""One message of an external gateway as one turn on the session owner, and what the gateway hears when it asks.

A gateway cannot be pushed to, so it asks: the same ``runtime.channel.message`` again, with its ``turn_request_id``, is
the same turn, and answers how that stands. Everything it is told is read from the chat's own store, so neither a
restart nor a lost connection changes an answer. The turn runs under the gateway's own subject, which is nobody the
machine knows: its agent-management commands wait for the owner's approval in Eternia.
"""

from __future__ import annotations

import itertools
import json
import time
from hashlib import sha256
from pathlib import Path
from typing import Any

from agent_runtime.messaging.locations import messaging_turns_dir
from agent_runtime.messaging.upstream_gateway.gateway_channel import channel_session_key
from agent_runtime.vocabulary import CHANNEL_SUBJECT_PROVIDER, iso_timestamp

__layer__ = "lanes"
__all__ = ["ChannelTurnRefused", "channel_turn"]

ASK_AGAIN_MS = 2000
REMEMBER_SECONDS = 30 * 24 * 3600.0


class ChannelTurnRefused(Exception):
    """``reason`` is the wire's; ``later`` says the same call may work in a while, and that it is safe to repeat."""

    def __init__(self, reason: str, message: str, *, later: bool = False) -> None:
        super().__init__(message)
        self.reason, self.later = reason, later


def channel_turn(*, device_id: str, name: str, client_scope: str | None, instance_id: str, channel_key: str,
                 turn_request_id: str, sender: str | None, text: str, client: Any = None) -> dict[str, Any]:
    """Send the message once, and say how its turn stands: ``state`` (``working``, ``waiting_for_approval``,
    ``answered``, ``failed``), the ``reply`` of an ended one, and in ``later`` what the agent said since about work
    it had left in the background (``later_expected`` while more may come)."""
    from persistence_assembly import open_persistence_reader

    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.chats import redacted_chat_text
    from agent_runtime.work import PersonaTurnExecutor, Reason, WorkRefused

    turns, client = PersonaTurnExecutor(), client or AuthorityClient()
    home = turns.profile_home(instance_id)
    if home is None:
        gone = turns.can_start(instance_id)
        if gone is Reason.DRAIN_BEGUN:
            raise ChannelTurnRefused(gone.value, "Hermes is about to stop; send this again in a while", later=True)
        # MUTATION: answer the second for both and test_an_agent_without_a_profile's owner looks for a lost agent.
        if gone is None:
            raise ChannelTurnRefused("profile_missing", "this agent has no Hermes profile to chat in, so nothing was "
                                                        "sent. Choose one for it in Eternia, then send this again")
        raise ChannelTurnRefused("persona_instance_not_found", f"persona instance not found: {instance_id}")
    # A platform's own message ids repeat between conversations, so the id is this conversation's.
    turn_id = sha256("\x1f".join((device_id, channel_key, turn_request_id)).encode()).hexdigest()[:40]
    submission_id, mine = f"msg:channel:{turn_id}", f"channel:{device_id}:"
    message = f"{sender}: {text}" if sender else text

    def admitted() -> Any:
        if not (home / "state.db").is_file():
            return None
        with open_persistence_reader(home) as db:
            return next(iter(db.admissions.match(request_id=submission_id)), None)

    row, sent = admitted(), messaging_turns_dir() / "channel" / turn_id
    if row is None and sent.exists():
        # MUTATION: send it again and test_a_deleted_conversation's old message is a second turn in the new chat.
        raise ChannelTurnRefused("conversation_deleted", "the chat of this message was deleted; it is not sent again")
    if row is None:
        source = f"channel:{name}"
        try:
            turns.submit_from_person(
                client, instance_id, message, submission_id=submission_id,
                subject="auth:v1:" + json.dumps([CHANNEL_SUBJECT_PROVIDER, "", device_id], separators=(",", ":")),
                origin={"messaging": {"platform": name, "chat_id": channel_key, "thread_id": None},
                        "queued_at": iso_timestamp(time.time())},
                turn_author={"id": mine + turn_id, "name": f"{sender} ({name})" if sender else name},
                open_chat=lambda: _conversation(
                    client, home, instance_id, channel_session_key(device_id, channel_key), channel_key=channel_key,
                    title=f"{source} · {channel_key}", client_scope=client_scope, channel_source=source,
                    channel_sender=" ".join((sender or "").split())[:80]))
        except WorkRefused as refused:
            raise ChannelTurnRefused(refused.reason.value, str(refused), later=refused.reason in (
                Reason.UNAVAILABLE, Reason.UNKNOWN, Reason.DRAIN_BEGUN)) from refused
        _remember(sent)
        row = admitted()
    elif row.payload.get("text") not in (message, redacted_chat_text(message)):  # its owner masks it once it ended
        raise ChannelTurnRefused("turn_request_conflict", "this turn_request_id was sent with another message")
    return {"turn_request_id": turn_request_id, "session_id": row.target_session_id,
            "persona_instance_id": instance_id, "channel_key": channel_key, **_stands(home, row, client, mine)}


def _conversation(client: Any, home: Path, instance_id: str, key: str, **made: Any) -> str:
    """The conversation's one chat; a new one when the person deleted it, whose key the owner never gives again."""
    from hermes_cli.gateway_client import GatewayRPCError

    for deleted in itertools.count():
        try:
            return client.create_chat(home, instance_id, request_id=f"{key}-{deleted}" if deleted else key, **made)
        except GatewayRPCError as refusal:
            if str(refusal) != "not_found":
                raise


def _remember(sent: Path) -> None:
    """The message was sent, whatever becomes of its chat; one no gateway still asks about is forgotten."""
    sent.parent.mkdir(parents=True, exist_ok=True)
    for old in sent.parent.iterdir():
        if time.time() - old.stat().st_mtime > REMEMBER_SECONDS:
            old.unlink(missing_ok=True)
    sent.touch()


def _stands(home: Path, row: Any, client: Any, mine: str) -> dict[str, Any]:
    from agent_runtime.turn_requests import background_answers, reply_text
    from agent_runtime.store import owner_work
    from persistence_assembly import open_persistence_reader

    if row.status == "unknown":
        # Its owner died with it: settled, so the conversation goes on, and never run again.
        client.resolve_unknown(home, row.target_session_id, row.admission_id, row.generation)
    elif row.status != "terminal":
        waits = any(chat.waiting and chat.session_id == row.target_session_id for chat in owner_work().chats)
        return {"state": "waiting_for_approval" if waits and row.status == "started" else "working", "reply": None,
                "later": [], "later_expected": False, "ask_again_after_ms": ASK_AGAIN_MS}
    with open_persistence_reader(home) as db:
        settled = db.admissions.settled_result(admission_id=row.admission_id)
    result = ((settled.result if settled is not None else None) or {}).get("result")
    said = background_answers(home, row.admission_id, mine=mine)
    return {"state": "answered" if (row.status, row.outcome) == ("terminal", "completed") else "failed",
            "reply": reply_text({"status": row.status, "outcome": row.outcome, "result": result}),
            "later": [words for _admission, words in said.said], "later_expected": said.waiting,
            "ask_again_after_ms": 10 * ASK_AGAIN_MS if said.waiting else None}
