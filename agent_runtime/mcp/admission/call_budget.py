"""Meters every registered tool of an admitted server against the run's call budget, read from the
resident scope's slot at dispatch; a tool that cannot be metered is removed."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Iterable, Mapping

from agent_runtime.mcp.admission.outcomes import McpAdmissionDenial, McpCallBudget
from agent_runtime.mcp.admission.resident import RESIDENT_SCOPES, SLOT_ATTR, BudgetSlot, ResidentScope
from agent_runtime.mcp.admission.vocabulary import MCP_ADMISSION_BUDGET_EXHAUSTED, MCP_TOOLSET_PREFIX, logger

__layer__ = "lanes"

__all__ = ["bind_call_budget"]


# ── the per-run call budget's counting seam ─────────────────────────────────
#
# The count is taken at DISPATCH, over exactly the tools this run's admission
# registered. That is the only place where "an admitted MCP call happened" is a
# fact rather than an inference: the tool list is not the control surface here
# (a model can call an advertised tool any number of times), and the runner's
# tool-start progress hook can only OBSERVE — it has no refuse path that does
# not also end the turn, which §7 does not ask for and §3's threat model does
# not want (an agent that loses the launcher should still be able to write up
# what it saw).
#
# Mechanically: ``registry.dispatch`` reads ``entry.handler`` per call, so
# replacing that attribute with a metered wrapper is a complete interception —
# no upstream edit, no parallel dispatch path. Since D1.01 the wrapper lives as
# long as the resident scope and reads the run's budget from the scope's
# :class:`~.resident.BudgetSlot` at call time, so binding a run's budget is an
# attribute write, never a registration (no ``registry.generation`` move).

#: Attribute the wrapper stashes the original handler under. Also the marker
#: that answers "is this handler already metered?", which is what keeps a
#: re-admission after a FAILED teardown from stacking two meters on one tool.
_UNMETERED_HANDLER_ATTR = "_mcp_admission_unmetered_handler"


def bind_call_budget(
    servers: Iterable[str],
    configs: Mapping[str, Mapping[str, Any]],
    reused: Mapping[str, ResidentScope],
    budget: McpCallBudget,
    *,
    on_exhausted: Callable[[McpAdmissionDenial, dict[str, Any]], None] | None = None,
) -> list[str]:
    """Bind this run's budget to every admitted server's scope. Fails CLOSED.

    A reused (resident) scope gets the budget written into its slot. A freshly
    registered one gets a new slot, every tool metered against it, and is
    remembered as resident. A tool that cannot be metered is DEREGISTERED rather
    than left callable: an unbounded admitted tool is the exact exposure the
    budget exists to close, and removing it degrades into surfaces that already
    exist — if that empties the server's scope, the caller's registry read
    reports the server as ``mcp_not_registered_on_lane``.

    Returns the prefixed names it could not meter (and therefore removed).
    """

    names = [str(name).strip() for name in servers or () if str(name or "").strip()]
    if not names:
        return []
    try:
        from tools.registry import registry
    except Exception:  # pragma: no cover - registry is always importable in-process
        logger.warning(
            "MCP admission could not reach the tool registry to install the per-run "
            "call budget; the admitted tools are not metered",
            exc_info=True,
        )
        return []

    unmetered: list[str] = []
    for server in names:
        scope = reused.get(server)
        if scope is not None:
            scope.slot.bind(budget, on_exhausted)
            continue
        slot = BudgetSlot()
        slot.bind(budget, on_exhausted)
        unmetered.extend(_meter_server(registry, server, slot))
        RESIDENT_SCOPES.record(server, configs.get(server), slot)
    if unmetered:
        logger.warning(
            "MCP admission removed %d admitted tool(s) it could not meter: %s",
            len(unmetered),
            ", ".join(sorted(unmetered)),
        )
    return unmetered


def _meter_server(registry: Any, server: str, slot: BudgetSlot) -> list[str]:
    """Meter every registered tool of ``mcp-<server>`` against ``slot``; remove the rest."""

    toolset = f"{MCP_TOOLSET_PREFIX}{server}"
    try:
        tool_names = list(registry.get_tool_names_for_toolset(toolset) or [])
    except Exception:  # pragma: no cover - defensive
        logger.warning("MCP admission could not list %r for metering", toolset, exc_info=True)
        return []
    unmetered: list[str] = []
    for tool_name in tool_names:
        if _meter_registered_tool(registry, server, tool_name, slot):
            continue
        unmetered.append(tool_name)
        try:
            registry.deregister(tool_name)
        except Exception:  # pragma: no cover - defensive
            logger.error(
                "MCP admission could neither meter nor remove %r; it is admitted "
                "WITHOUT a per-run call bound",
                tool_name,
                exc_info=True,
            )
    return unmetered


def _meter_registered_tool(registry: Any, server: str, tool_name: str, slot: BudgetSlot) -> bool:
    """Swap one registered tool's handler for a slot-metered one."""

    try:
        entry = registry.get_entry(tool_name)
        if entry is None:  # pragma: no cover - raced against a deregister
            return False
        handler = getattr(entry, "handler", None)
        if not callable(handler):
            return False
        if getattr(entry, "is_async", False):
            # Upstream registers every MCP tool with ``is_async=False`` (the
            # handler bridges to the MCP loop itself), and the refusal path
            # returns a STRING — which an async entry's dispatch would try to
            # await. Rather than guess at a coroutine shape we do not need, an
            # async admitted tool is left unmetered ⇒ removed by the caller.
            # Pinned by a drift test, so upstream changing this is loud.
            logger.warning(
                "MCP admission cannot meter async tool %r; it will not be admitted",
                tool_name,
            )
            return False
        # Unwrap first: a re-admission after a teardown that FAILED would
        # otherwise meter a meter, and the outer one's budget would be the only
        # one anybody could read.
        base = getattr(handler, _UNMETERED_HANDLER_ATTR, handler)
        entry.handler = _metered_handler(base, server=server, tool_name=tool_name, slot=slot)
        return True
    except Exception:
        logger.warning("MCP admission could not meter %r", tool_name, exc_info=True)
        return False


def _unbound_denial(server: str, tool_name: str) -> McpAdmissionDenial:
    """The refusal for a resident tool dispatched while no admitted run holds its budget."""

    return McpAdmissionDenial(
        server=server,
        code=MCP_ADMISSION_BUDGET_EXHAUSTED,
        summary=(
            f"'{tool_name}' was refused: no admitted run holds a call budget for "
            f"'{server}' right now, so it has no calls to spend."
        ),
        fix_hint=(
            "Only a run that admitted the server may call its tools. Finish without it "
            "and say what went unverified."
        ),
    )


def _metered_handler(
    handler: Callable[..., Any],
    *,
    server: str,
    tool_name: str,
    slot: BudgetSlot,
) -> Callable[..., Any]:
    """``handler(args, **kwargs) -> str``, charged against the bound run's call budget.

    On exhaustion it returns the typed row INSTEAD of dispatching, in the same
    ``{"error": ...}`` JSON envelope the MCP handlers already return for their
    circuit breaker — so the model reads it as a normal tool refusal with a
    reason, the turn keeps running, and the agent can still write up what it has.
    An empty slot (no admitted run) refuses every call: the fail-closed direction.
    """

    def _metered(*args: Any, **kwargs: Any) -> Any:
        budget, on_exhausted = slot.current()
        if budget is None:
            denial = _unbound_denial(server, tool_name)
            payload = dict(denial.row())
            payload["error"] = denial.summary
            payload["tool"] = tool_name
            return json.dumps(payload, ensure_ascii=False)
        denial = budget.consume(server, tool_name)
        if denial is None:
            return handler(*args, **kwargs)
        snapshot = budget.snapshot()
        first = snapshot.get("refused") == 1
        if first and on_exhausted is not None:
            try:
                on_exhausted(denial, snapshot)
            except Exception:  # pragma: no cover - a notification must never fail a tool
                logger.debug("MCP admission budget notification failed", exc_info=True)
        # The first refusal is the event; the rest are the loop it exists to
        # bound, and a looping agent must not be able to flood agent.log.
        logger.log(
            logging.WARNING if first else logging.DEBUG,
            "MCP admission budget exhausted (%d/%d, %d refused): refused %r",
            snapshot.get("spent"),
            snapshot.get("limit"),
            snapshot.get("refused"),
            tool_name,
        )
        payload = dict(denial.row())
        payload["error"] = denial.summary
        payload["tool"] = tool_name
        payload["budget"] = snapshot
        return json.dumps(payload, ensure_ascii=False)

    setattr(_metered, _UNMETERED_HANDLER_ATTR, handler)
    setattr(_metered, SLOT_ATTR, slot)
    return _metered
