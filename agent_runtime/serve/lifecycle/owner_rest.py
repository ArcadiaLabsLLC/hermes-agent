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
import contextlib
import functools
import logging

__layer__ = "lanes"
__all__ = ["Gates", "let_the_owner_rest"]

logger = logging.getLogger(__name__)

#: How long a busy owner is waited for as upstream does, and between two tries.
FIRST_AFTER_S = 120.0
#: How long the next replies wait, the first time and at most.
SHORTEST_S, LONGEST_S = 15.0, 120.0
#: A chat opened meanwhile waits too. And upstream looks again after its "nothing runs" and mostly finds a last reply still
#: being handed over: it asks anew within a moment, and nobody who does not ask again is held up longer than this.
_LOOKS_EVERY_S, _ASKS_AGAIN_WITHIN_S = 0.1, 1.0


class Gates:
    """The chats' gates that are closed: a chat's next turn waits at its own."""

    def __init__(self) -> None:
        self._held: list[asyncio.Lock] = []

    async def close(self, runner) -> None:
        """The gate of every chat that is free this very moment. Any other is a compression's, which opens it itself, or
        somebody's who waits at it: the next look, a moment later, tries it again."""

        from gateway.session_authorities import all_authorities

        for authority in all_authorities(runner):
            for live in list(authority.sessions.values()):
                if live.claim_gate in self._held:
                    continue
                with contextlib.suppress(TimeoutError):
                    # MUTATION: no limit and test_a_gate_that_is_not_free_at_once_holds_up_nothing stands at the first one.
                    async with asyncio.timeout(0):
                        await live.claim_gate.acquire()
                        self._held.append(live.claim_gate)

    def open(self) -> None:
        while self._held:
            self._held.pop().release()


class _Rest:
    """One request to leave: when the chats' gates close or open next, and those that are closed."""

    def __init__(self, now: float):
        self.next_change, self.pause, self.gates, self.asked = now + FIRST_AFTER_S, SHORTEST_S, Gates(), 0
        self.closed = False

    async def goes_on(self, runner, now: float) -> None:
        if now >= self.next_change:
            self.closed = not self.closed
            if self.closed:
                logger.info("asked to leave and still at work: the next replies wait up to %.0f s", self.pause)
                self.next_change, self.pause = now + self.pause, min(2 * self.pause, LONGEST_S)
            else:
                # MUTATION: keep them closed and test_steady_work_gives_an_outdated_owner_its_rest's reply never comes.
                self.gates.open()
                self.next_change = now + FIRST_AFTER_S
        if self.closed:
            # MUTATION: close none and test_steady_work_gives_an_outdated_owner_its_rest's next reply starts.
            await self.gates.close(runner)


#: The request this owner waits on; a process runs one gateway.
_rest: _Rest | None = None


def let_the_owner_rest() -> None:
    """Put on with the rest of Eternia's part (``owner_whole``)."""

    from gateway import restart_when_idle

    if not hasattr(restart_when_idle.await_idle, "__wrapped__"):
        restart_when_idle.await_idle = _with_a_limit(restart_when_idle.await_idle)


def _with_a_limit(await_idle):
    @functools.wraps(await_idle)
    async def rests(runner) -> bool:
        global _rest
        from gateway.run_sessions_only import runner_sessions_only

        if not runner_sessions_only(runner):  # messages of a messaging gateway do not all wait at these gates
            return await await_idle(runner)
        loop = asyncio.get_running_loop()
        # MUTATION: begin anew at each asking and test_steady_work_gives_an_outdated_owner_its_rest waits for good.
        rest = _rest = _rest or _Rest(loop.time())
        rest.asked += 1
        idle = asyncio.ensure_future(await_idle(runner))
        try:
            await rest.goes_on(runner, loop.time())
            while not (await asyncio.wait({idle}, timeout=_LOOKS_EVERY_S))[0]:
                await rest.goes_on(runner, loop.time())
            return await idle
        finally:
            idle.cancel()
            loop.call_later(_ASKS_AGAIN_WITHIN_S, _forget, rest, rest.asked)

    return rests


def _forget(rest: _Rest, asked: int) -> None:
    """The owner closed its own door meanwhile, or was asked to stay: whatever waits goes on, here or in the next one."""

    global _rest
    if rest.asked == asked:
        rest.gates.open()
        _rest = None
