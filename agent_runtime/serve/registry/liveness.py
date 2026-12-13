"""Is the process behind a registry row still the serve that wrote it: the classification, read at READ time.

A stale row is a state, not an error, and it has four spellings. The reader proves each one and never trusts the
file:

* ``live`` — the pid is alive, its start time matches the baseline recorded at registration, and its command
  line still looks like a hermes serve.
* ``stale_dead_pid`` — the pid is gone. Nothing to connect to.
* ``stale_recycled_pid`` — the pid is alive but is a DIFFERENT process wearing a recycled number (start-time
  mismatch, or a command line that is not a hermes serve). This repo was already bitten by PID recycling
  (``tools/process_registry._host_pid_is_ours``): connecting to, or signalling, a recycled pid is the same defect
  one layer up.
* ``unknown`` — a probe could not answer. This is the FAIL-SAFE direction and it is never collapsed into
  ``live``: "I could not read this process's start time" is not evidence that it is mine. Guessing "mine" attaches
  a client to a stranger; guessing "stale" lets a prune delete a running service's row.

The OS questions are asked through an injected :class:`ProcessProbe` so the classifier is testable against
synthetic processes; a probe that answers ``None`` lands in ``unknown``, never in a guess.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable

from agent_runtime.vocabulary import process_start_ticks

__layer__ = "models"

__all__ = [
    "CLASSIFICATION_LIVE",
    "CLASSIFICATION_STALE_DEAD_PID",
    "CLASSIFICATION_STALE_RECYCLED_PID",
    "CLASSIFICATION_UNKNOWN",
    "ProcessProbe",
    "classify_serve_instance",
    "default_process_probe",
    "pid_alive",
    "safe_probe",
]

CLASSIFICATION_LIVE = "live"
CLASSIFICATION_STALE_DEAD_PID = "stale_dead_pid"
CLASSIFICATION_STALE_RECYCLED_PID = "stale_recycled_pid"
CLASSIFICATION_UNKNOWN = "unknown"

#: Tokens that must appear in a live process's command line for it to pass as a hermes serve. Matched
#: case-insensitively against the whole line, so both ``python -m hermes_cli.main harness serve --ndjson`` and a
#: packaged ``hermes.exe harness serve`` satisfy it.
_SERVE_CMDLINE_TOKENS = ("hermes", "serve")


@dataclass(frozen=True)
class ProcessProbe:
    """The three questions classification asks the OS about a pid; each may answer ``None`` for "could not tell"."""

    alive: Callable[[int], bool | None]
    start_time: Callable[[int], int | None]
    cmdline: Callable[[int], str | None]


def default_process_probe() -> ProcessProbe:
    return ProcessProbe(alive=pid_alive, start_time=process_start_ticks, cmdline=_process_cmdline)


def pid_alive(pid: int) -> bool | None:
    """Liveness WITHOUT signalling. None when it cannot be determined.

    Never ``os.kill(pid, 0)``: on Windows CPython routes signal 0 through ``GenerateConsoleCtrlEvent``, so the
    probe would Ctrl-C the target's whole console group (bpo-14484). ``gateway.status._pid_exists`` is the
    repo's one correct answer. Public because ``SocketOwnerLock`` asks the identical question of its owner
    sidecar's pid and must not spell it a second way.
    """

    try:
        from agent_runtime.upstream_doors import pid_exists

        return bool(pid_exists(int(pid)))
    except Exception:
        return None


def _process_cmdline(pid: int) -> str | None:
    try:
        import psutil

        parts = psutil.Process(int(pid)).cmdline()
    except Exception:
        return None
    if not parts:
        return None
    return " ".join(str(part) for part in parts)


def _looks_like_serve(cmdline: str) -> bool:
    lowered = str(cmdline).lower()
    return all(token in lowered for token in _SERVE_CMDLINE_TOKENS)


def safe_probe(call: Callable[[], Any]) -> Any:
    """A probe's answer, or ``None`` when it raised: an unanswerable probe is ``unknown``, never a crash."""

    try:
        return call()
    except Exception:
        return None


def classify_serve_instance(
    record: dict[str, Any], *, probe: ProcessProbe | None = None
) -> tuple[str, str]:
    """``(classification, reason)`` for one registry record.

    The fail-safe direction is ``unknown``: every probe that cannot answer lands there, never on ``live``.
    """

    prober = probe or default_process_probe()
    pid = record.get("pid")
    if not isinstance(pid, int) or pid <= 0:
        return CLASSIFICATION_UNKNOWN, "pid_missing"

    alive = safe_probe(lambda: prober.alive(pid))
    if alive is None:
        return CLASSIFICATION_UNKNOWN, "liveness_unreadable"
    if not alive:
        return CLASSIFICATION_STALE_DEAD_PID, "pid_not_running"

    baseline = record.get("started_at_ticks")
    observed = safe_probe(lambda: prober.start_time(pid))
    if baseline is None:
        start_time_reason = "no_identity_baseline"
    elif observed is None:
        start_time_reason = "start_time_unreadable"
    elif int(observed) != int(baseline):
        # Alive, but not the process that registered: the number was recycled.
        return CLASSIFICATION_STALE_RECYCLED_PID, "start_time_mismatch"
    else:
        start_time_reason = ""
        if pid == os.getpid():
            # This process's OWN row, proven by a matching start time: the command line is only the recycled-pid
            # fallback for FOREIGN rows, and ours is whatever launched us (a pytest path, a relative entry
            # point) — never evidence against our own identity.
            return CLASSIFICATION_LIVE, ""

    cmdline = safe_probe(lambda: prober.cmdline(pid))
    if cmdline is None:
        cmdline_reason = "cmdline_unreadable"
    elif not _looks_like_serve(cmdline):
        # A MATCHING identity baseline outranks this (a matching start time is proof, an unparseable command
        # line only weak evidence); with no baseline, a non-serve command line is the only recycling signal.
        if start_time_reason == "":
            cmdline_reason = "cmdline_not_serve_like"
        else:
            return CLASSIFICATION_STALE_RECYCLED_PID, "cmdline_not_serve_like"
    else:
        cmdline_reason = ""

    if start_time_reason:
        return CLASSIFICATION_UNKNOWN, start_time_reason
    if cmdline_reason:
        return CLASSIFICATION_UNKNOWN, cmdline_reason
    return CLASSIFICATION_LIVE, ""
