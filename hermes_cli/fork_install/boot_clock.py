"""Monotonic anchors that split the CLI's own import tax into named segments.

Why this module exists (boot-window plan BW-0, 2026-08-17). The serve child's
``booting`` frame already carries ``interpreter_ms`` — process creation to the
first instruction of ``_cmd_serve`` — and on the 2026-08-17 cold boot that ONE
number was 20,421 ms against a warm baseline of ~2,000 ms. Everything after it
was attributed to the millisecond (``orphaned_turn_sweep_ms``, …, 1,437 ms in total); everything before it was one
opaque 20-second phase. **A phase nobody can attribute is a phase nobody can
fix**, and two of the plan's optimisation stages aim at numbers that live inside
it, so the split lands first and alone.

The anchors are plain module globals written by the four places that can see the
boundaries:

* ``MAIN_IMPORT_STARTED`` — ``hermes_cli/main.py``'s first statement. Everything
  before it is the interpreter itself plus ``site`` plus the ``hermes_cli``
  package import.
* ``MAIN_IMPORT_COMPLETED`` — the last statement of ``main.py``'s module scope.
  The span between the two is ``main.py``'s own ~450 module-scope imports.
* ``MAIN_ENTERED`` — the first statement of ``main()``.
* ``BYTECODE_SWEEP_MS`` / ``HARNESS_PARSER_MS`` — durations recorded by the two
  known-expensive steps between ``main()`` and the command's own entry: the
  launch-time stale-``__pycache__`` sweep, and the ``hermes_cli.harness_parts.entry`` import
  that pulls in the whole of ``agent_runtime`` (and, through
  ``tool_visibility`` → ``model_tools``, a full plugin-discovery walk) while the
  top-level argument parser is being assembled.

**Stdlib only, and it must stay that way.** ``main.py`` imports this at its very
top, so anything this module reaches for is paid before the first anchor is even
readable — which would put the measurement inside the thing being measured.

Absence means "not measured", never zero — the same contract
``agent_runtime.boot_timeline.interpreter_ms`` already keeps for the psutil
anchor it cannot always get. A fabricated zero is worse than a missing key:
a reader cannot tell it from a genuinely instant phase.

Nothing here is authority. Every value is additive observability, and every
writer below is written so that failing to write costs a missing key and
nothing else.

**Each mark is write-once, by its real lifetime** (owner 2026-12-20, row
``RT-PKG-THE-COMMAND-LINES-BOOT-CLOCK-AND-SERVE-ENTRY-KEEP-NO-LOOSE-GLOBALS``). They stay
process-wide because the start-up records them before anything could own them, so how
they change is guarded instead:

* the two import marks (``MAIN_IMPORT_STARTED``, ``MAIN_IMPORT_COMPLETED``, written at
  ``main.py``'s module scope) are write-once per process: the first value stands. A command run
  through ``runpy`` imports ``hermes_cli.main`` a second time beside ``__main__``, and must run;
* the per-call marks (``MAIN_ENTERED``, ``BYTECODE_SWEEP_MS``, ``HARNESS_PARSER_MS``, all
  written inside ``main()``) belong to the boot ``main()`` starts:
  :func:`mark_main_entered` opens a new :class:`_Boot`, and each of its marks is write-once
  within it. A process that calls ``main()`` twice reports the second call's timings, never
  the first's. A per-call mark written while no boot is open is not recorded.

Readers take :func:`boot_marks`, a read-only view of the import marks and the current boot.
"""

from __future__ import annotations

import time
from types import MappingProxyType

from hermes_cli.fork_install import spent

#: ``time.monotonic()`` at ``hermes_cli/main.py``'s first statement.
MAIN_IMPORT_STARTED: float | None = None

#: ``time.monotonic()`` at the end of ``hermes_cli/main.py``'s module scope.
MAIN_IMPORT_COMPLETED: float | None = None

#: What the process had spent at each of these marks and at ``MAIN_ENTERED`` (``spent.look``).
LOOKS: dict[str, spent.Look] = {}


class _Boot:
    """One ``main()`` call's marks, each written once: ``entered`` (``time.monotonic()`` at ``main()``'s first
    statement), ``bytecode_sweep_ms`` (wall ms in ``_sweep_stale_bytecode_if_checkout_changed``) and
    ``harness_parser_ms`` (wall ms importing ``hermes_cli.harness_parts.entry`` and registering its parser)."""

    __slots__ = ("entered", "bytecode_sweep_ms", "harness_parser_ms")

    def __init__(self, entered: float) -> None:
        self.entered = entered
        self.bytecode_sweep_ms: int | None = None
        self.harness_parser_ms: int | None = None

    def record(self, field: str, elapsed_ms: int) -> None:
        # MUTATION: drop this guard and test_a_boot_mark_is_written_once reddens (a second write in one boot passes).
        if getattr(self, field) is not None:
            raise BootMarkAlreadyRecorded(f"boot mark {field} is write-once within a boot and was already recorded")
        setattr(self, field, int(max(0, elapsed_ms)))


#: The boot the latest ``main()`` call opened; ``None`` before any.
_BOOT: _Boot | None = None


class BootMarkAlreadyRecorded(RuntimeError):
    """A per-call boot mark was written a second time in its boot; the first value stands."""


def mark_main_import_started() -> None:
    """Anchor ``main.py``'s module import; a later import of it keeps the first."""

    global MAIN_IMPORT_STARTED
    if MAIN_IMPORT_STARTED is None:
        MAIN_IMPORT_STARTED = time.monotonic()
        LOOKS["MAIN_IMPORT_STARTED"] = spent.look()


def mark_main_import_completed() -> None:
    """Anchor the end of ``main.py``'s module scope; a later import of it keeps the first."""

    global MAIN_IMPORT_COMPLETED
    if MAIN_IMPORT_COMPLETED is None:
        MAIN_IMPORT_COMPLETED = time.monotonic()
        LOOKS["MAIN_IMPORT_COMPLETED"] = spent.look()


def mark_main_entered() -> None:
    """Open the boot this ``main()`` call starts: its entry anchor, and fresh per-call marks."""

    global _BOOT
    # MUTATION: keep the previous boot when one is open and the double-main tests redden (their second main()
    # writes the first boot's marks again).
    _BOOT = _Boot(time.monotonic())
    LOOKS["MAIN_ENTERED"] = spent.look()


def record_bytecode_sweep_ms(elapsed_ms: int) -> None:
    """Record what this boot's launch-time bytecode sweep cost. Write-once within the boot."""

    if _BOOT is not None:
        _BOOT.record("bytecode_sweep_ms", elapsed_ms)


def record_harness_parser_ms(elapsed_ms: int) -> None:
    """Record what this boot's ``hermes_cli.harness_parts.entry`` import + parser registration cost. Write-once
    within the boot."""

    if _BOOT is not None:
        _BOOT.record("harness_parser_ms", elapsed_ms)


def boot_marks() -> MappingProxyType:
    """The import marks and the current boot's marks, read-only (``None`` = not measured)."""

    boot = _BOOT
    return MappingProxyType({
        "MAIN_IMPORT_STARTED": MAIN_IMPORT_STARTED,
        "MAIN_IMPORT_COMPLETED": MAIN_IMPORT_COMPLETED,
        "MAIN_ENTERED": boot.entered if boot is not None else None,
        "BYTECODE_SWEEP_MS": boot.bytecode_sweep_ms if boot is not None else None,
        "HARNESS_PARSER_MS": boot.harness_parser_ms if boot is not None else None,
    })


def import_tax_segments(
    *,
    process_start: float | None,
    dispatch_reached: float | None,
) -> dict[str, int]:
    """The named segments of ``interpreter_ms``, as far as they were measured.

    ``process_start`` is the psutil-derived process-creation instant on the
    monotonic clock (``BootTimeline.process_start_monotonic``) and
    ``dispatch_reached`` is the instant the command's own timeline started
    (``BootTimeline.started_monotonic``). Together with the module anchors above
    they close the gap:

    ``interpreter_boot_ms + main_import_ms + <argparse-build residue>
    + dispatch_ms ≈ interpreter_ms``

    Every key is omitted when either of its two endpoints is missing, so a
    platform that will not report a creation time loses ``interpreter_boot_ms``
    and keeps the rest instead of reporting a nonsense span. Spans are clamped
    at zero — a clamped 0 beats a nonsense -3, the same rule
    ``boot_timeline._ms`` already applies.

    ``bytecode_sweep_ms`` and ``harness_parser_ms`` are DURATIONS, not spans:
    they need no endpoints and are simply passed through when recorded. Both sit
    INSIDE ``dispatch_ms``; they are reported beside it because the sum is the
    point — a ``dispatch_ms`` of 18 s that is 0.3 s of sweep and 17 s of harness
    import calls for a different fix than the reverse.
    """

    marks = boot_marks()
    started, completed, entered = marks["MAIN_IMPORT_STARTED"], marks["MAIN_IMPORT_COMPLETED"], marks["MAIN_ENTERED"]
    segments: dict[str, int] = {}
    if process_start is not None and started is not None:
        segments["interpreter_boot_ms"] = _ms(started - process_start)
    if started is not None and completed is not None:
        segments["main_import_ms"] = _ms(completed - started)
    if entered is not None and dispatch_reached is not None:
        segments["dispatch_ms"] = _ms(dispatch_reached - entered)
    if marks["BYTECODE_SWEEP_MS"] is not None:
        segments["bytecode_sweep_ms"] = int(marks["BYTECODE_SWEEP_MS"])
    if marks["HARNESS_PARSER_MS"] is not None:
        segments["harness_parser_ms"] = int(marks["HARNESS_PARSER_MS"])
    return segments


def reset_for_tests() -> None:
    """Clear the import marks and close the boot. Tests only — production imports ``main.py`` once per process."""

    global MAIN_IMPORT_STARTED, MAIN_IMPORT_COMPLETED, _BOOT
    MAIN_IMPORT_STARTED = None
    MAIN_IMPORT_COMPLETED = None
    _BOOT = None
    LOOKS.clear()


def _ms(seconds: float) -> int:
    """Whole milliseconds, never negative (mirrors ``boot_timeline._ms``)."""

    return int(max(0.0, seconds) * 1000)
