"""The chat owner gets its moment of rest: one that was asked to leave does leave, however steady the work is.

An outdated owner ends once nothing runs in it, and upstream waits for that moment without a limit: with several agents
at work there may never be one, and the old code or the old engine goes on for good. So after :data:`FIRST_AFTER_S` the
next replies wait a little while those that run finish, each at its chat's ``claim_gate``, where upstream has them wait
for a compression. Nothing is cut or refused: a message sent meanwhile is taken and kept as always, and starts when the
wait is over, or in the next owner. A reply that needs longer than the wait, or that waits for another agent's, is not
waited for: the others go on, and the next try is twice as long.

What can still hold the owner: a reply longer than :data:`LONGEST_S` beside others, a helper an agent left at work, and
a program an agent started and wants to hear the end of. Ending those would be somebody's loss.
"""

from __future__ import annotations

import asyncio
import functools
import logging

__layer__ = "lanes"
__all__ = ["let_the_owner_rest"]

logger = logging.getLogger(__name__)

#: How long a busy owner is waited for as upstream does, and between two tries.
FIRST_AFTER_S = 120.0
#: How long the next replies wait, the first time and at most.
SHORTEST_S, LONGEST_S = 15.0, 120.0
#: A chat opened meanwhile waits too; and between the owner's last look and its closing of the door nothing may start.
_LOOKS_EVERY_S, _CLOSES_WITHIN_S = 0.1, 1.0


def let_the_owner_rest() -> None:
    """Put on with the rest of Eternia's part (``owner_whole``)."""

    from gateway import restart_when_idle

    if not hasattr(restart_when_idle.await_idle, "__wrapped__"):
        restart_when_idle.await_idle = _with_a_limit(restart_when_idle.await_idle)


def _with_a_limit(await_idle):
    @functools.wraps(await_idle)
    async def rests(runner) -> bool:
        from gateway.run_sessions_only import runner_sessions_only

        if not runner_sessions_only(runner):  # messages of a messaging gateway do not all wait at these gates
            return await await_idle(runner)
        idle, gates = asyncio.ensure_future(await_idle(runner)), []
        try:
            pause = SHORTEST_S
            while not await _is_done(idle, FIRST_AFTER_S):
                logger.info("asked to leave and still at work: the next replies wait up to %.0f s", pause)
                until = asyncio.get_running_loop().time() + pause
                while asyncio.get_running_loop().time() < until and not idle.done():
                    # MUTATION: close none and test_steady_work_gives_an_outdated_owner_its_rest's next reply starts.
                    await _close_the_gates(runner, gates)
                    await _is_done(idle, _LOOKS_EVERY_S)
                if idle.done():
                    break
                # MUTATION: keep them closed and test_steady_work_gives_an_outdated_owner_its_rest's reply never comes.
                _open(gates)
                pause = min(2 * pause, LONGEST_S)
            return await idle
        finally:
            idle.cancel()
            # The owner closes its door right after this answer; if it does not (its transport did not settle), or was
            # asked to stay, the chats go on.
            asyncio.get_running_loop().call_later(_CLOSES_WITHIN_S, _open, gates)

    return rests


async def _is_done(task: asyncio.Future, within: float) -> bool:
    return bool((await asyncio.wait({task}, timeout=within))[0])


async def _close_the_gates(runner, gates: list[asyncio.Lock]) -> None:
    """The gate of every chat that is not behind one already: a compression's, which opens it itself."""

    from gateway.session_authorities import all_authorities

    for authority in all_authorities(runner):
        for live in list(authority.sessions.values()):
            if not live.claim_gate.locked():
                await live.claim_gate.acquire()  # free, so at once
                gates.append(live.claim_gate)


def _open(gates: list[asyncio.Lock]) -> None:
    while gates:
        gates.pop().release()
