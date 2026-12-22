"""What a chat's owner does with an automated message its last life lost mid-turn.

Upstream asks a person whether to send a lost message again, and holds the chat until they answer. It settles its own
automation without asking (``gateway.session_unattended_unknown``: when any owner starts, before any chat runs, and
again when a chat meets one); it reads the fork's as a person's. Here it learns the fork's: such a message ends
``interrupted``, is never sent again, and what waits behind it runs. One that shares its turn with a person's message
is left for them.
"""

from __future__ import annotations

__layer__ = "lanes"
__all__ = ["settle_lost_automation"]


def settle_lost_automation() -> None:
    """Called by the eternia-harness plugin's registration, so every owner has it, a phone's too. Once a process."""
    from gateway import session_unattended_unknown as upstream

    is_unattended = upstream.is_unattended
    if getattr(is_unattended, "knows_the_forks", False):
        return

    def with_the_forks(row) -> bool:
        return is_unattended(row) or _is_the_forks(row)

    with_the_forks.knows_the_forks = True
    upstream.is_unattended = with_the_forks


def _is_the_forks(row) -> bool:
    """The id says automation only from a sender proven to be this computer, its Lens or an agent: a paired device names its
    own messages, and those are a person's whatever they are called."""
    from agent_runtime.chat_turn.engine.admission_sender import principal_caller
    from agent_runtime.chat_turn.engine.turn_attendance import SUBMISSION_KINDS
    from agent_runtime.vocabulary import AGENT_CALLER, LENS_CALLER, LOCAL_CONSOLE

    ours = tuple(prefix for prefix, kind in SUBMISSION_KINDS.items() if kind.settles_itself)
    # MUTATION: drop the sender check and test_a_killed_owners_turn_is_never_run_again ends the device's unasked.
    return (row.get("request_id") or "").startswith(ours) and principal_caller(
        row.get("principal_id") or "") in (LOCAL_CONSOLE, LENS_CALLER, AGENT_CALLER)
