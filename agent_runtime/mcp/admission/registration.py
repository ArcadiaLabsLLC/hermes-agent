"""Admits a run's servers (invariants 4 and 6): ``admit_mcp_servers`` under the single-flight mutex
with its time budget, its call budget armed over every registered tool before the caller may build
the agent."""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Mapping

from agent_runtime.mcp.admission.vocabulary import MCP_NOT_REGISTERED_ON_LANE
from agent_runtime.vocabulary import positive_float

from agent_runtime.mcp.admission.call_budget import bind_call_budget
from agent_runtime.mcp.admission.outcomes import McpAdmission, McpAdmissionDenial, McpAdmissionOutcome, McpCallBudget
from agent_runtime.mcp.admission.resident import RESIDENT_SCOPES
from agent_runtime.mcp.admission.transport import _default_registrar, classify_admission_transport, mcp_sdk_available
from agent_runtime.mcp.admission.vocabulary import MCP_ADMISSION_LANE_BUSY, MCP_CLIENT_DISABLED, MCP_ADMISSION_TIMEOUT, MCP_SDK_UNAVAILABLE, logger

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
    on_budget_exhausted: Callable[[McpAdmissionDenial, dict[str, Any]], None] | None = None,
    abandon: Callable[[], Any] | None = None,
) -> McpAdmissionOutcome:
    """Register the admitted servers' tools for this run. Bounded, single-flight.

    ``abandon`` (h-turn-wait; a prewarm's yield gauge) is polled while the caller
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

    Registration is also where the run's CALL budget is armed: every tool this
    admission puts in the registry is metered by a fresh :class:`McpCallBudget`
    before the caller is allowed to construct the agent, so a run can never see
    an admitted tool that is not counted. ``on_budget_exhausted`` is an optional,
    never-raising notification for the operator surfaces (the runner turns it
    into a ``run.progress`` row); it is called on the FIRST refusal only, from
    whichever thread dispatched the tool.
    """

    if admission is None or admission.is_empty:
        return McpAdmissionOutcome(denied=tuple(admission.denied) if admission else ())
    if register is None and not _mcp_client_enabled():
        return _client_disabled_outcome(admission)
    return Admission(
        admission,
        register=register,
        timeout_seconds=timeout_seconds,
        on_budget_exhausted=on_budget_exhausted,
        abandon=abandon,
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
    the registrar) → the meter (one :class:`McpCallBudget` per admission) →
    :meth:`register_bounded` (the worker, waited on for the bounded budget) →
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
        on_budget_exhausted: Callable[[McpAdmissionDenial, dict[str, Any]], None] | None,
        abandon: Callable[[], Any] | None = None,
    ) -> None:
        self.admission = admission
        self.register = register
        self.on_budget_exhausted = on_budget_exhausted
        self.abandon = abandon
        self.budget = positive_float(timeout_seconds) or admission.connect_timeout_seconds
        self.servers = dict(admission.server_configs)
        self.started = time.perf_counter()
        self.done = threading.Event()
        self.box: dict[str, Any] = {}
        self.transport_paths: dict[str, str] = {}
        #: Servers whose resident scope this admission reused (no registrar, no generation move).
        self.reused: tuple[str, ...] = ()
        # One meter per admission ⇒ the budget resets per run by construction, with
        # no reset path to forget to call.
        self.call_budget = McpCallBudget(admission.max_tool_calls_per_run)

    def run(self) -> McpAdmissionOutcome:
        busy = self.acquire()
        if busy is not None:
            return busy
        self.classify()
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

    def classify(self) -> None:
        # Classified HERE — after the mutex, before the registrar — because both
        # facts have to be true at once: nothing else can be registering (so the
        # reading is not racing another admission's spawn), and this run has not yet
        # registered anything (so a cold server still reads cold). Only on the
        # production path: a caller-supplied ``register`` means the live transport
        # map is not what will be consulted, and classifying against it would be a
        # confident label for a path that was never taken.
        if self.register is None:
            self.transport_paths = classify_admission_transport(self.admission.server_names)

    def _work(self) -> None:
        try:
            # D1.01: a server whose resident scope still stands for this admission is not
            # re-registered; only the rest reach the registrar.
            reused, fresh = RESIDENT_SCOPES.partition(self.servers)
            self.reused = tuple(name for name in self.admission.server_names if name in reused)
            if fresh:
                registrar = self.register or _default_registrar
                self.box["tools"] = registrar(dict(fresh))
            # Meter INSIDE the worker, still holding the admission mutex, so a
            # registration that outran the caller's timeout and lands late is
            # metered too. An admitted tool that is not counted would be exactly
            # the unbounded surface this budget exists to retire.
            bind_call_budget(
                self.admission.server_names,
                self.servers,
                reused,
                self.call_budget,
                on_exhausted=self.on_budget_exhausted,
            )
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

        worker = threading.Thread(target=self._work, name="mcp-admission", daemon=True)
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
                    "agent_runtime.mcp.admission.connect_timeout_seconds into the turn budget."
                ),
            )
            for name in self.admission.server_names
        )
        return McpAdmissionOutcome(
            attempted=True,
            duration_ms=duration_ms,
            denied=tuple(self.admission.denied) + timed_out,
            execution_denied=timed_out,
            # The meter is already armed and the worker will install it if the
            # registration lands late, so the run stays bounded even on the path
            # where the caller gave up on it.
            call_budget=self.call_budget,
            # A timeout is almost always a COLD spawn that outran the budget, and
            # saying so is the difference between "MCP is slow" and "that server
            # takes longer to start than the turn allows".
            transport_paths=self.transport_paths,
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
        unregistered = tuple(_unregistered_denial(name, sdk_missing=sdk_missing) for name in missed)
        return McpAdmissionOutcome(
            attempted=True,
            admitted=tuple(name for name in names if name in registered),
            duration_ms=duration_ms,
            denied=tuple(self.admission.denied) + unregistered,
            execution_denied=unregistered,
            call_budget=self.call_budget,
            transport_paths=self.transport_paths,
            reused=tuple(name for name in self.reused if name in registered),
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
