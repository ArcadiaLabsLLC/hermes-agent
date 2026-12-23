"""What is this computer's account's own, in no workspace: its schedules and its Personal board.

Neither record names an account, so they are the account's that is signed in here: this computer and its own devices
read and change them, and nobody else (owner 2026-12-23). Who that is, ``devices.own_account`` proves.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused

__layer__ = "stores"
__all__ = ["accounts_own_refusal", "accounts_own_unavailable", "refuse_a_board_it_may_not_read",
           "scheduled_runs_account"]


def accounts_own_refusal() -> WorkRefused:
    """The refusal of a caller not proven to be on this computer's account, with what the person can do about it."""

    from agent_runtime.devices import account_signed_in_here

    if not account_signed_in_here():
        return WorkRefused(Reason.SIGNED_OUT_HERE, "Nobody is signed in on that computer. Sign in there first, then "
                                                   "pair this device through your account.")
    return WorkRefused(Reason.OTHER_ACCOUNT, "This belongs to the account that computer is signed in with. If that is "
                                             "your account: end this device's old pairing on that computer; then it "
                                             "pairs again by itself.")


def accounts_own_unavailable() -> dict[str, Any]:
    """The same as a state, for an answer that goes on without it."""

    refused = accounts_own_refusal()
    return {"state": "unavailable", "reason": refused.reason.value, "detail": refused.detail}


def refuse_a_board_it_may_not_read(scope, reads):
    """Refuses a board that is not there and, as one that is not there, a paired account's in a workspace it may not
    read. The personal board is there for every computer, so it says why. ``reads``: a workspace id (or the personal
    board's) -> True, False, or None when it could not be checked; None for this computer."""
    # MUTATION: leave out *reads* and test_a_paired_account_works_on_no_board_of_a_team_it_is_not_in lists its tasks.
    told = scope is not None and (reads is None or reads(scope.workspace_id))
    if told is None:
        raise WorkRefused(Reason.UNAVAILABLE)
    if not told and scope is not None and scope.workspace_id == PERSONAL_BOARD_ID:
        raise accounts_own_refusal()
    if not told:
        raise WorkRefused(Reason.OWNER_CHANGED)


def scheduled_runs_account() -> str | None:
    """The account a chat must name to take a schedule's run, whose words are this account's own; None when every paired
    device is on it, and the agent's current chat will do. Refused when no chat could be kept to it."""

    from agent_runtime.devices import account_signed_in_here, every_device_is_on_own_account, own_account_scope

    if every_device_is_on_own_account():
        return None
    if (account := own_account_scope()) is not None:
        return account
    # MUTATION: answer None and test_a_scheduled_run_keeps_to_the_accounts_own_chat runs where any device reads it.
    if not account_signed_in_here():
        raise WorkRefused(Reason.SIGNED_OUT_HERE, "A device paired with this computer could read the run, and nobody is "
                                                  "signed in here. Sign in on this computer, or end that device's pairing.")
    raise WorkRefused(Reason.OTHER_ACCOUNT, "A device paired with this computer could read the run, and it is not known to "
                                            "be on your account. End its old pairing, or pair one of your own devices "
                                            "through your account.")
