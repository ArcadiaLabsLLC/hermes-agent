"""Hermes' files were replaced while it runs: an update from a terminal, a ``git pull``, another account's Eternia.

What is loaded goes on, but what loads from now on is another version's: an agent's first tool call was refused for a
module that is gone. Eternia starts Hermes again as soon as it is idle, so a message sent meanwhile is taken and kept as
always and its turn begins in the next Hermes (:func:`hold_new_turns`); a running reply is left alone. It waits while an
update is at work too. If no restart comes, for a reply that takes long or with nobody there to do it, the chats go on.
"""

from __future__ import annotations

import asyncio
import functools
import logging
import time
from pathlib import Path

from agent_runtime.build_identity import build_stamp, running_build_status
from agent_runtime.upstream_doors import checkout_revision_fingerprint

__layer__ = "lanes"
__all__ = ["an_update_is_at_work", "files_were_replaced", "hold_new_turns"]

logger = logging.getLogger(__name__)

#: How long new turns wait for the restart, from the first one that had to.
HOLDS_AT_MOST_S = 120.0
_LOOKS_EVERY_S = 0.25

#: The commit looked at last, and whether its code is other than what runs here.
_judged: tuple[str, bool] | None = None
_since: float | None = None


def files_were_replaced() -> bool:
    """Two small files are read; only a commit not seen before is compared, by code and not by name."""
    global _judged

    stamp = build_stamp()
    if stamp.commit is None or not stamp.repo_root:  # a packaged Hermes is replaced while it is closed
        return False
    commit = (checkout_revision_fingerprint(Path(stamp.repo_root)) or "").rpartition(":")[2]
    if commit in ("", "unresolved", stamp.commit):
        return False
    if _judged is None or _judged[0] != commit:
        # MUTATION: answer yes for any other commit and a page of the docs holds every chat.
        _judged = commit, running_build_status().stale
    return _judged[1]


def an_update_is_at_work(root: Path) -> bool:
    from hermes_cli.update_lock import MARKER_NAME, read_live_update

    return read_live_update(path=root / MARKER_NAME) is not None


def hold_new_turns() -> None:
    """Put on with the rest of Eternia's part (``owner_whole``)."""
    from gateway.session_authority import SessionAuthority

    claim = SessionAuthority._claim_with_retry
    if hasattr(claim, "__wrapped__"):
        return

    @functools.wraps(claim)
    async def once_the_files_are_ours(self, ref, live):
        while await asyncio.to_thread(_holds):
            if self._drain_stopping(ref, live):  # this Hermes ends: the message stays for the next
                return None
            await asyncio.sleep(_LOOKS_EVERY_S)
        return await claim(self, ref, live)

    SessionAuthority._claim_with_retry = once_the_files_are_ours


def _holds() -> bool:
    global _since
    from hermes_constants import get_default_hermes_root

    if not (files_were_replaced() or an_update_is_at_work(get_default_hermes_root())):
        _since = None
        return False
    if _since is None:
        _since = time.monotonic()
        logger.warning("Hermes' files are being replaced: new turns wait up to %.0f s for the restart", HOLDS_AT_MOST_S)
    # MUTATION: no limit and test_a_message_waits_for_the_restart's last one is never answered.
    return time.monotonic() - _since < HOLDS_AT_MOST_S
