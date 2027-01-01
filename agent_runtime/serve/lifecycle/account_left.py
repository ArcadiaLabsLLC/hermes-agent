"""A process works in an account's folder until that account leaves Eternia on this computer, and one that runs outside
Eternia only while the account allows that too, not only at its start (``fork_install.namespace_bootstrap``): asked again
before each turn and each tool call. The process with every chat outlives the service that started it, so a sign-out is
read from what Eternia says of the account; Eternia closed, or its service gone, is no sign-out."""

from __future__ import annotations

import logging
import os

from agent_runtime.agents import account_signed_out
from agent_runtime.install_roots import NamespaceRefused, launcher_spawned, namespace_stamp, reachable_outside, runs_here

__layer__ = "lanes"
__all__ = ["ACCOUNT_LEFT", "account_left_refusal"]

logger = logging.getLogger(__name__)

ACCOUNT_LEFT = ("The account this agent belongs to is no longer signed in to Eternia on this computer, or no longer lets its "
                "agents work outside Eternia, so nothing more was done here. Sign in there again, or switch on \"Allow agent "
                "use outside the launcher\", and send the message again.")


def account_left_refusal() -> str | None:
    """Why this process may do nothing more, or None."""
    namespace = namespace_stamp(os.environ)
    if not namespace:
        return None
    # MUTATION: leave this out and test_a_run_ends_with_its_account reddens.
    if account_signed_out(os.environ):
        logger.info("a run ends: its account left Eternia")
        return ACCOUNT_LEFT
    # MUTATION: drop the mark and test_a_run_ends_with_its_account reddens.
    if launcher_spawned(os.environ):
        return None
    try:
        reachable_outside(namespace, os.environ)
        return None
    except NamespaceRefused as refused:
        # The process with every chat may have been started from a terminal and serve an open Eternia since.
        # MUTATION: leave this out and test_a_run_ends_with_its_account reddens.
        if _has_the_chats() and _eternia_is_open():
            return None
        logger.info("a run outside Eternia ends: %s", refused.reason.value)
        return ACCOUNT_LEFT


def _eternia_is_open() -> bool:
    if not runs_here("agent_runtime.launcher_supervision"):  # a phone has no desktop Eternia beside it
        return False
    from agent_runtime.serve.lifecycle.eternia_open import eternia_is_open

    return eternia_is_open()


def _has_the_chats() -> bool:
    from gateway.session_cron import owner_for_home
    from hermes_constants import get_hermes_home

    return owner_for_home(get_hermes_home()) is not None
