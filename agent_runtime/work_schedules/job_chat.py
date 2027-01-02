"""The one chat a scheduled job runs in: whether it can run there, and which agent copy holds the chat now.

Asked when the job is set or changed, and again at each run. A chat that is gone is ``needs_chat``: the scheduler pauses
the job, which says why, until somebody chooses another chat. Every other no refuses that run alone."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from agent_runtime.work import Reason, WorkRefused, scheduled_runs_account

__layer__ = "lanes"
__all__ = ["JobChat", "chat_to_run_in", "is_job_of"]

NO_CHAT = "it needs a chat: choose the chat it runs in"
DELETED = "its chat was deleted"
ARCHIVED = "its chat is archived"
NO_COPY = "the agent copy that had its chat was removed"


class JobChat(NamedTuple):
    chat_id: str
    #: The copy that holds the chat now: a chat that moved takes its jobs along.
    instance_id: str
    #: The account the chat names; None for none.
    account: str | None


def chat_to_run_in(chat_id: str | None, *, was_with: str | None = None) -> JobChat:
    """``was_with``: the copy last known to hold it, whose store is read first."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chats import ChatNotFound, ConversationOwnerError, open_chat, recorded_client_scope

    if not chat_id:
        raise WorkRefused(Reason.NEEDS_CHAT, NO_CHAT)
    try:
        with open_chat(chat_id, likely_home=_home_of(was_with)) as (chat, _):
            root, holder, from_an_app = chat.root, chat.instance_id, chat.from_an_app
            account = recorded_client_scope(root)
    except ChatNotFound as gone:
        # MUTATION: answer DELETED for both and test_a_store_that_does_not_open_pauses_no_job reddens.
        if gone.reason != "session_not_found":
            raise WorkRefused(Reason.UNAVAILABLE, "its chat could not be read") from gone
        raise WorkRefused(Reason.NEEDS_CHAT, DELETED) from gone
    except ConversationOwnerError as unread:
        raise WorkRefused(Reason.DENIED, "whose chat it is could not be read") from unread
    # The idle sweep's own archive puts away nothing a person put away.
    if root.get("archived") and not root.get("auto_archived"):
        raise WorkRefused(Reason.NEEDS_CHAT, ARCHIVED)
    if from_an_app:
        raise WorkRefused(Reason.DENIED, "somebody writes to the agent there from a messaging app; choose another chat")
    if not holder:
        raise WorkRefused(Reason.NEEDS_CHAT, "its chat is no agent's")
    try:
        PersonaInstanceStore().get(holder)
    except FileNotFoundError as gone:
        raise WorkRefused(Reason.NEEDS_CHAT, NO_COPY) from gone
    except (OSError, ValueError) as unread:
        raise WorkRefused(Reason.UNAVAILABLE, f"{holder} could not be read") from unread
    _refuse_anothers_chat(account)
    return JobChat(str(root["id"]), holder, account)


def is_job_of(account: str, set_for: str | None, chat_id: str | None, was_with: str | None) -> bool:
    """Whether *account* reads and changes a job. ``set_for`` is the account it was set for. A job that names none is
    its chat's account's, or everybody's whose chat names none, as that chat is; where its chat cannot be read, it is
    *account*'s only in a namespace that is that account's alone."""
    from agent_runtime.chats import ChatNotFound, ConversationOwnerError, open_chat, recorded_client_scope
    from agent_runtime.devices import is_namespace_account

    if set_for is None and chat_id:
        try:
            with open_chat(chat_id, likely_home=_home_of(was_with)) as (chat, _):
                set_for = recorded_client_scope(chat.root)
            if set_for is None:
                return True
        except (ChatNotFound, ConversationOwnerError):
            pass
    # MUTATION: answer True for a job nobody is known for and test_a_job_is_its_persons reddens.
    return is_namespace_account(account) if set_for is None else set_for == account


def _home_of(instance_id: str | None) -> Path | None:
    from agent_runtime.agents import PersonaInstanceStore, agent_home

    try:
        return agent_home(PersonaInstanceStore().get(instance_id).persona_id) if instance_id else None
    except (OSError, ValueError):
        return None


def _refuse_anothers_chat(account: str | None) -> None:
    """A job's words are this computer's account's own: its chat is no other account's, and one that names none will do
    only while every paired device is on this account (``accounts_own.scheduled_runs_account``)."""
    from agent_runtime.devices import account_signed_in_here, is_namespace_account

    must_name = scheduled_runs_account()
    # MUTATION: drop either arm and test_a_job_keeps_to_the_accounts_own_chats reddens.
    if must_name is not None and account != must_name:
        raise WorkRefused(Reason.OTHER_ACCOUNT, "A device of another account could read that chat. Choose one of your "
                                                "own account's chats.")
    if account is not None and account_signed_in_here() and not is_namespace_account(account):
        raise WorkRefused(Reason.OTHER_ACCOUNT, "That chat belongs to another account.")
