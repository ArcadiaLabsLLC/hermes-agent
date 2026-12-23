"""Admits a run's servers (invariant 4): ``admit_mcp_servers`` under the single-flight mutex
with its time budget, the resident scope recorded before the caller may build the agent."""

from __future__ import annotations

import contextvars
import threading
import time
from typing import Any, Callable, Mapping

from agent_runtime.mcp.vocabulary import MCP_NOT_REGISTERED_ON_LANE
from agent_runtime.vocabulary import positive_float

from agent_runtime.mcp.admission.outcomes import McpAdmission, McpAdmissionDenial, McpAdmissionOutcome
from agent_runtime.mcp.admission.resident import RESIDENT_SCOPES
from agent_runtime.mcp.admission.start_search import START_SEARCHES
from agent_runtime.mcp.admission.transport import _default_registrar, mcp_sdk_available
from agent_runtime.mcp.vocabulary import MCP_ADMISSION_LANE_BUSY, MCP_CLIENT_DISABLED, MCP_ADMISSION_TIMEOUT, MCP_SDK_UNAVAILABLE, logger

__layer__ = "lanes"

__all__ = ["Admission", "admit_mcp_servers"]


#: Process-wide admission mutex. Held for the FULL duration of a registration
#: attempt — including past a caller's timeout — because the worker thread, not
#: the caller, releases it. A second admission that arrives while one is in
#: flight is refused, never interleaved.
_ADMISSION_LOCK = threading.Lock()


def admit_mcp_servers(
    admission: McpAdmission | None,
    *,
    register: Callable[[Mapping[str, Mapping[str, Any]]], Any] | None = None,
    timeout_seconds: float | None = None,
    abandon: Callable[[], Any] | None = None,
    watched: bool = True,
    tell: Callable[[frozenset[str]], Any] | None = None,
) -> McpAdmissionOutcome:
    """Register the admitted servers' tools for this run. Bounded, single-flight.

    ``watched``: a person reads this turn as it runs, so it waits only a moment for a server the owner's start is
    still connecting (``start_search``). ``tell`` hears what it waits for there.

    ``abandon`` (h-turn-wait; a prewarm's yield gauge, a turn's Stop) is polled while the caller
    waits: a truthy answer stops the WAIT early and the outcome reads as a timeout
    (the registrar keeps running, as it does past the budget). A prewarm waits here
    inside ``WORKDIR_LOCK``; a turn behind it must not wait out a 20 s spawn.

    Returns an outcome rather than raising: a capability probe must never be able
    to fail a turn. Every degradation is typed —
    ``mcp_admission_lane_busy`` (another admission still in flight after this
    one's budget, which the mutex wait and the registration share),
    ``mcp_admission_timeout`` (budget exhausted; the registrar keeps running in
    the background and may land for a LATER turn, which is why the timeout row
    says "not available for this turn" rather than "failed"), and
    ``mcp_not_registered_on_lane`` (the registrar returned but the server is not
    in the registry) — so the turn can state the truth and finish without the
    server. There is no fallback lane behind these codes: the harness-side
    ``qa.request_screenshot`` decision contract they used to point at was removed
    with the mission lane, so a denial is terminal for this route. The agent-facing
    wording says exactly that and names the operator as the only one who can lift
    it — being pointed at a lane that does not exist is the improvisation the
    sentence was written to prevent.
    """

    if admission is None or admission.is_empty:
        return McpAdmissionOutcome(denied=tuple(admission.denied) if admission else ())
    if register is None and not _mcp_client_enabled():
        return _client_disabled_outcome(admission)
    return Admission(
        admission,
        register=register,
        timeout_seconds=timeout_seconds,
        abandon=abandon,
        watched=watched,
        tell=tell,
    ).run()


#: How often a waiting admission asks its ``abandon`` gauge (h-turn-wait): the most a
#: turn waits on a prewarm parked here, beyond the unwind.
_ABANDON_POLL_SECONDS = 0.05


def _mcp_client_enabled() -> bool:
    """Config ``mcp.client``, asked BEFORE anything imports the client runtime.

    Its reader lives in ``agent_runtime.mcp.environment``, which every distribution
    ships; the client runtime (``tools.mcp.connection`` / ``manager`` / ``runtime``)
    is what a build with the switch off omits. Asked only on the production path: a caller-supplied ``register``
    is not the client, so the switch says nothing about it (the SDK flag's rule)."""

    from agent_runtime.mcp.environment import mcp_client_enabled

    return mcp_client_enabled()


def _client_disabled_outcome(admission: McpAdmission) -> McpAdmissionOutcome:
    """Every admitted server denied with ``mcp_client_disabled``; nothing imported."""

    disabled = tuple(
        McpAdmissionDenial(
            server=name,
            code=MCP_CLIENT_DISABLED,
            summary=(
                f"'{name}' was not registered because this hermes distribution runs no "
                "MCP client (config mcp.client is off) — not because the server is unavailable."
            ),
            fix_hint=(
                "This build deliberately ships without the MCP client, so installing a "
                "package will not help. Finish the turn without the server and say what "
                "went unverified; an operator can run the persona on a distribution with "
                "mcp.client on."
            ),
        )
        for name in admission.server_names
    )
    return McpAdmissionOutcome(
        attempted=True,
        denied=tuple(admission.denied) + disabled,
        execution_denied=disabled,
    )


class Admission:
    """One :func:`admit_mcp_servers` call, as its phases.

    ``run`` = :meth:`acquire` (the single-flight mutex, waited on within the budget;
    one still held when the budget is spent is a typed ``lane_busy``) → :meth:`classify` (warm / cold, after the mutex and before
    the registrar) → :meth:`register_bounded` (the worker, waited on for the bounded budget) →
    :meth:`timed_out` or :meth:`outcome`. The WORKER releases the mutex, never the
    caller (:meth:`_work`'s ``finally``): on a timeout the caller returns while the
    registration is still connecting.
    """

    def __init__(
        self,
        admission: McpAdmission,
        *,
        register: Callable[[Mapping[str, Mapping[str, Any]]], Any] | None,
        timeout_seconds: float | None,
        abandon: Callable[[], Any] | None = None,
        watched: bool = True,
        tell: Callable[[frozenset[str]], Any] | None = None,
    ) -> None:
        self.admission = admission
        self.watched, self.tell = watched, tell
        self.register = register
        self.abandon = abandon
        self.budget = positive_float(timeout_seconds) or admission.connect_timeout_seconds
        self.servers = dict(admission.server_configs)
        self.started = time.perf_counter()
        self.done = threading.Event()
        self.box: dict[str, Any] = {}
        #: Servers whose resident scope this admission reused (no registrar, no generation move).
        self.reused: tuple[str, ...] = ()
        #: Servers the owner's start is still connecting: this turn runs without them, a later one has them.
        self.connecting: frozenset[str] = frozenset()

    def run(self) -> McpAdmissionOutcome:
        # Before the mutex and out of the budget, so no other agent's turn waits with this one.
        self.connecting = START_SEARCHES.still_connecting(
            self.servers, watched=self.watched, stopped=self.abandon, tell=self.tell)
        self.servers = {name: config for name, config in self.servers.items() if name not in self.connecting}
        self.started = time.perf_counter()
        busy = self.acquire()
        if busy is not None:
            return busy
        finished = self.register_bounded()
        if finished is None:
            return McpAdmissionOutcome(attempted=True, denied=tuple(self.admission.denied))
        duration_ms = self.elapsed_ms()
        return self.outcome(duration_ms) if finished else self.timed_out(duration_ms)

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self.started) * 1000)

    def remaining_budget(self) -> float:
        """What is left of this admission's ONE budget (the mutex wait spends it too)."""

        return max(0.0, self.budget - (time.perf_counter() - self.started))

    def acquire(self) -> McpAdmissionOutcome | None:
        """Take the single-flight mutex, WAITING for an in-flight admission.

        Owner ruling 2026-10-10 (queue-sweep L1.11): the next admission waits on
        the mutex within its own budget instead of refusing at once, so one
        abandoned registration (its worker still connecting past its caller's
        budget) no longer starves the next turn. ``abandon`` stops the wait as it
        stops the registration wait. Only a mutex still held when the budget is
        spent answers ``mcp_admission_lane_busy``.
        """

        if _ADMISSION_LOCK.acquire(blocking=False):
            return None
        while (remaining := self.remaining_budget()) > 0:
            if _ADMISSION_LOCK.acquire(timeout=min(_ABANDON_POLL_SECONDS, remaining)):
                return None
            if self.abandon is not None and self.abandon():
                break
        busy = tuple(
            McpAdmissionDenial(
                server=name,
                code=MCP_ADMISSION_LANE_BUSY,
                summary=(
                    f"Another MCP admission was still in flight in this process after "
                    f"this turn's {self.budget:.0f}s admission budget, so '{name}' "
                    "was not registered for this turn."
                ),
                fix_hint=(
                    "MCP registration is process-global; admissions are serialized on "
                    "purpose. There is no harness-side contract to take instead, so the "
                    "only routes are: retry the turn, or finish this one without the "
                    "server and say what went unverified."
                ),
            )
            for name in self.admission.server_names
        )
        return McpAdmissionOutcome(
            attempted=True,
            duration_ms=self.elapsed_ms(),
            denied=tuple(self.admission.denied) + busy,
            execution_denied=busy,
        )

    def _work(self) -> None:
        try:
            # D1.01: a server whose resident scope still stands for this admission is not
            # re-registered; only the rest reach the registrar.
            reused, fresh = RESIDENT_SCOPES.partition(self.servers)
            self.reused = tuple(name for name in self.admission.server_names if name in reused)
            if fresh:
                registrar = self.register or _default_registrar
                self.box["tools"] = registrar(dict(fresh))
            # Record INSIDE the worker, still holding the admission mutex, so a
            # registration that outran the caller's timeout and lands late is
            # remembered too.
            for name, config in fresh.items():
                RESIDENT_SCOPES.record(name, config)
        except Exception as exc:  # pragma: no cover - defensive; surfaced as a typed denial
            self.box["error"] = exc
            logger.warning("MCP admission registration failed: %s", exc, exc_info=True)
        finally:
            # The WORKER releases the mutex, never the caller: on a timeout the
            # caller returns while this registration is still connecting, and
            # releasing here is what keeps a second admission from interleaving
            # against the global registry mid-spawn.
            _ADMISSION_LOCK.release()
            self.done.set()

    def register_bounded(self) -> bool | None:
        """Run the registrar on its worker; True when it finished inside the budget.

        ``None`` when the worker could not even start — the mutex is released
        here then, because no worker exists to release it.
        """

        # The turn's own context: on the session owner the agent's profile is bound there and not in the process, and
        # the registry keeps each profile's tools apart.
        # MUTATION: start the bare thread and test_two_agents_in_one_owner_each_have_their_own_servers finds no such tool.
        worker = threading.Thread(target=contextvars.copy_context().run, args=(self._work,), name="mcp-admission",
                                  daemon=True)
        try:
            worker.start()
        except Exception:  # pragma: no cover - thread exhaustion; never strand the mutex
            _ADMISSION_LOCK.release()
            logger.warning("MCP admission could not start its registration thread", exc_info=True)
            return None
        budget = self.remaining_budget()
        if self.abandon is None:
            return self.done.wait(budget)
        deadline = time.perf_counter() + budget
        while not self.done.wait(min(_ABANDON_POLL_SECONDS, max(0.0, deadline - time.perf_counter()))):
            if time.perf_counter() >= deadline or self.abandon():
                return False
        return True

    def timed_out(self, duration_ms: int) -> McpAdmissionOutcome:
        budget = self.budget
        timed_out = tuple(
            McpAdmissionDenial(
                server=name,
                code=MCP_ADMISSION_TIMEOUT,
                summary=(
                    f"'{name}' did not finish registering within {budget:.0f}s, so it is "
                    "not available for this turn."
                ),
                fix_hint=(
                    "The turn continues without it and there is no harness-side contract "
                    "to take instead — report that plainly and finish without it rather "
                    "than improvising a second lane. If the "
                    "server is slow to start, start it before the turn rather than raising "
                    "agent_runtime.mcp_admission.connect_timeout_seconds into the turn budget."
                ),
            )
            for name in self.admission.server_names
        )
        return McpAdmissionOutcome(
            attempted=True,
            duration_ms=duration_ms,
            denied=tuple(self.admission.denied) + timed_out,
            execution_denied=timed_out,
            # A timeout is almost always a COLD spawn that outran the budget, and
            # saying so is the difference between "MCP is slow" and "that server
            # takes longer to start than the turn allows".
        )

    def outcome(self, duration_ms: int) -> McpAdmissionOutcome:
        from agent_runtime.mcp.lane import registered_mcp_server_names

        registered = registered_mcp_server_names()
        names = self.admission.server_names
        missed = tuple(name for name in names if name not in registered)
        # WHY nothing registered, before WHICH server did not. A runtime with no MCP
        # client registers nothing for every server at once, and saying "the server
        # did not connect" of a server nothing ever tried to reach is the sentence
        # that cost weeks (see MCP_SDK_UNAVAILABLE). Read only on the production
        # path: a caller-supplied ``register`` is not the SDK's registrar, so the
        # flag says nothing about what it did.
        sdk_missing = bool(missed) and self.register is None and not mcp_sdk_available()
        unregistered = tuple(
            _connecting_denial(name) if name in self.connecting else _unregistered_denial(name, sdk_missing=sdk_missing)
            for name in missed)
        return McpAdmissionOutcome(
            attempted=True,
            admitted=tuple(name for name in names if name in registered),
            duration_ms=duration_ms,
            denied=tuple(self.admission.denied) + unregistered,
            execution_denied=unregistered,
            reused=tuple(name for name in self.reused if name in registered),
        )


def _connecting_denial(name: str) -> McpAdmissionDenial:
    return McpAdmissionDenial(
        server=name,
        code=MCP_ADMISSION_TIMEOUT,
        summary=f"'{name}' is still connecting, so it is not available for this turn.",
        fix_hint=("Finish this turn without it and say so. Once the server has answered, the next message has its "
                  "tools; if it never does, check that it is running."),
        starting=True,
    )


def _unregistered_denial(name: str, *, sdk_missing: bool) -> McpAdmissionDenial:
    """The typed row for an admitted server that did not register."""

    if sdk_missing:
        return McpAdmissionDenial(
            server=name,
            code=MCP_SDK_UNAVAILABLE,
            summary=(
                f"'{name}' registered nothing because this hermes runtime has no MCP "
                "client installed — not because the server is unavailable."
            ),
            fix_hint=(
                "Install the optional MCP client into the runtime's venv "
                '(pip install "hermes-agent[mcp]" — the `mcp` extra in pyproject.toml) '
                "and then RESTART the hermes runtime: availability is read once at "
                "import, so an install does not reach a running process. Nothing about "
                "the server, its command or its declaration needs changing."
            ),
        )
    return McpAdmissionDenial(
        server=name,
        code=MCP_NOT_REGISTERED_ON_LANE,
        summary=(
            f"'{name}' was admitted for this run but did not register — the server "
            "did not connect or advertised no tools."
        ),
        fix_hint=(
            "Check the server is running and its command resolves on this machine "
            "(hermes harness persona tool-diff <persona> --explain-mcp), then retry."
        ),
    )
