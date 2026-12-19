"""Ends an admitted scope: ``release_mcp_admission`` (the end of every admitted run: the budget is
unbound, the resident scope kept) and ``teardown_mcp_admission`` / ``drop_resident_scopes`` (the scope
removed, the transport kept warm)."""

from __future__ import annotations

import time
from typing import Any, Iterable, Sequence

from agent_runtime.mcp.admission.outcomes import McpAdmissionDenial, McpTeardownOutcome
from agent_runtime.mcp.admission.registration import _ADMISSION_LOCK
from agent_runtime.mcp.admission.resident import RESIDENT_SCOPES, deregister_server_tools
from agent_runtime.mcp.admission.vocabulary import MCP_ADMISSION_TEARDOWN_FAILED, logger

__layer__ = "lanes"

__all__ = ["drop_resident_scopes", "release_mcp_admission", "teardown_mcp_admission"]


def release_mcp_admission(
    servers: Iterable[str] | None,
    *,
    budget: Any = None,
    lock_timeout_seconds: float = 5.0,
) -> McpTeardownOutcome:
    """The end of an admitted run: unbind its call budget, KEEP the resident scope.

    D1.01 (owner ruling 2026-10-10, superseding R2's per-run teardown): the scope
    lives for the transport session plus the admission content; isolation is
    ``scope_toolsets_to_admission``. So the registry is left exactly as the run
    found it (``registry.generation`` unmoved) and the next admitting run binds
    its own budget into the same slot.

    Never raises. Every fault becomes a typed ``mcp_admission_teardown_failed``
    row: a finished turn must never be failed by its own cleanup.

    ``budget`` names the releasing run (run-serialization S5): only its binding is
    cleared, so a concurrent run of the same scope keeps its own. ``None`` clears every
    binding (the explicit retirement path, :func:`drop_resident_scopes`).
    """

    names = [str(name).strip() for name in servers or () if str(name or "").strip()]
    started = time.perf_counter()
    if not names:
        return McpTeardownOutcome()
    failures: list[McpAdmissionDenial] = []
    removed: list[str] = []
    # A registration whose CALLER timed out keeps running on its worker thread;
    # waiting for it here keeps its late bind from landing after this release.
    held = _ADMISSION_LOCK.acquire(timeout=max(0.0, float(lock_timeout_seconds)))
    if not held:
        failures.append(_in_flight_denial(names))
    try:
        # Only a scope that no longer stands is deregistered (session gone or
        # replaced, a tool lost); a valid one is kept with its slot cleared.
        removed = RESIDENT_SCOPES.release_slots(names, budget=budget)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("MCP admission release failed: %s", exc, exc_info=True)
        failures.append(_registry_fault_denial(", ".join(names), exc))
    finally:
        if held:
            _ADMISSION_LOCK.release()
    return McpTeardownOutcome(
        servers=tuple(names),
        removed_tool_names=tuple(removed),
        failures=tuple(failures),
        duration_ms=int((time.perf_counter() - started) * 1000),
    )


def drop_resident_scopes(
    servers: Iterable[str] | None = None,
    *,
    lock_timeout_seconds: float = 5.0,
) -> McpTeardownOutcome:
    """Retire resident scopes explicitly: ``servers``, or every one in the current home.

    The registry tools go and the memo forgets them; the transport stays (process exit
    owns connections, ``tools.mcp.runtime.shutdown_mcp_servers``). Never raises.
    """

    names = RESIDENT_SCOPES.server_names() if servers is None else servers
    return teardown_mcp_admission(names, lock_timeout_seconds=lock_timeout_seconds)


def _in_flight_denial(names: Sequence[str]) -> McpAdmissionDenial:
    return McpAdmissionDenial(
        server=", ".join(names),
        code=MCP_ADMISSION_TEARDOWN_FAILED,
        summary=(
            "An MCP admission was still in flight when this run's scope was released; "
            "a late registration may bind its budget after the release."
        ),
        fix_hint=(
            "Bounded by agent_runtime.mcp.admission.connect_timeout_seconds. The "
            "next run's toolset scope still refuses any MCP toolset it was not "
            "admitted, so this is residue, not exposure."
        ),
    )


def _registry_fault_denial(server: str, exc: BaseException) -> McpAdmissionDenial:
    return McpAdmissionDenial(
        server=server,
        code=MCP_ADMISSION_TEARDOWN_FAILED,
        summary=(
            f"'{server}' scope could not be released after the run "
            f"({type(exc).__name__}), so its registry scope outlived it unchanged."
        ),
        fix_hint=(
            "Isolation falls back to the per-run toolset scope until the process "
            "recycles. Check tools/registry.py deregister for this toolset."
        ),
    )


def teardown_mcp_admission(
    servers: Iterable[str] | None,
    *,
    lock_timeout_seconds: float = 5.0,
) -> McpTeardownOutcome:
    """Remove an admitted server's resident registry scope. Keeps the transport warm.

    Not the end of a run any more (that is :func:`release_mcp_admission`, D1.01):
    this is the explicit retirement verb, and it forgets the resident memo for
    the servers it removes. Deregisters every tool in each admitted ``mcp-<server>`` toolset.
    ``registry.deregister`` exempts ``mcp-*`` from the plugin-ownership gate, and
    dropping the LAST tool of a toolset also drops its toolset check and every
    alias pointing at it — so both spellings a run could have resolved
    (``mcp-launcher_qa`` and the bare ``launcher_qa`` alias) go with it.

    The transport is deliberately untouched: ``tools.mcp.models.get_runtime_store().servers`` keeps the
    connection, so the next admitted run re-registers off the live session
    instead of paying a fresh spawn + handshake. Process exit still owns the
    connections (``tools.mcp.runtime.shutdown_mcp_servers``).

    Only ever called with servers an admission registered, and admission only ever runs
    on the harness lane (``persona_runtime.mission_chat_reply`` is the sole
    producer of ``AgentRunRequest.mcp_admission``), so this can never remove a
    scope that an MCP-registering entry point's ``discover_mcp_tools()`` created.

    Never raises. Every fault becomes a typed ``mcp_admission_teardown_failed``
    row: a finished turn must never be failed by its own cleanup.
    """

    names = [str(name).strip() for name in servers or () if str(name or "").strip()]
    started = time.perf_counter()
    if not names:
        return McpTeardownOutcome()

    failures: list[McpAdmissionDenial] = []
    # A registration whose CALLER timed out keeps running on its worker thread
    # (that is why the worker, not the caller, releases the mutex). Waiting for
    # it here is what stops teardown from racing a late registration and leaving
    # exactly the residue it exists to remove.
    held = _ADMISSION_LOCK.acquire(timeout=max(0.0, float(lock_timeout_seconds)))
    if not held:
        failures.append(
            McpAdmissionDenial(
                server=", ".join(names),
                code=MCP_ADMISSION_TEARDOWN_FAILED,
                summary=(
                    "An MCP admission was still in flight when this run's scope was torn "
                    "down; the scope was removed anyway and a late registration may have "
                    "re-added tools."
                ),
                fix_hint=(
                    "Bounded by agent_runtime.mcp.admission.connect_timeout_seconds. The "
                    "next run's toolset scope still refuses any MCP toolset it was not "
                    "admitted, so this is residue, not exposure."
                ),
            )
        )
    try:
        RESIDENT_SCOPES.forget(names)
        removed = _deregister_toolset_scopes(names, failures)
    finally:
        if held:
            _ADMISSION_LOCK.release()

    return McpTeardownOutcome(
        servers=tuple(names),
        removed_tool_names=tuple(removed),
        failures=tuple(failures),
        duration_ms=int((time.perf_counter() - started) * 1000),
    )


def _deregister_toolset_scopes(
    names: Sequence[str], failures: list[McpAdmissionDenial]
) -> list[str]:
    """Registry-only scope removal. Never imports ``tools.mcp.connection`` (SDK)."""

    try:
        from tools.registry import registry
    except Exception:  # pragma: no cover - registry is always importable in-process
        failures.append(
            McpAdmissionDenial(
                server=", ".join(names),
                code=MCP_ADMISSION_TEARDOWN_FAILED,
                summary="The tool registry was unavailable, so no admitted MCP scope was removed.",
                fix_hint="The next run's toolset scope still refuses un-admitted MCP toolsets.",
            )
        )
        return []

    removed: list[str] = []
    for name in names:
        try:
            removed.extend(deregister_server_tools(name, registry))
        except Exception as exc:
            logger.warning("MCP admission teardown failed for %r: %s", name, exc, exc_info=True)
            failures.append(
                McpAdmissionDenial(
                    server=name,
                    code=MCP_ADMISSION_TEARDOWN_FAILED,
                    summary=(
                        f"'{name}' tools could not be deregistered after the run "
                        f"({type(exc).__name__}), so its registry scope outlived it."
                    ),
                    fix_hint=(
                        "Isolation falls back to the per-run toolset scope until the process "
                        "recycles. Check tools/registry.py deregister for this toolset."
                    ),
                )
            )
    return removed
