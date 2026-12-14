"""The agent log a census reads: ``agent.log`` and its rotations, line by line, and the ``--since`` window.

Read-only; safe against a live serve's log. Kept from the snapshot-build census when that census went with
the frame (row RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL): the turn
timing census and the turn latency check read the same files.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Iterable

__layer__ = "wiring"

__all__ = ["default_log_path", "log_files", "parse_duration", "read_lines"]

_DURATION = re.compile(r"^(\d+)([smhd])$")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def parse_duration(text: str) -> timedelta:
    """``90s`` / ``30m`` / ``2h`` / ``1d``; anything else is a ``ValueError``."""

    match = _DURATION.match(str(text).strip().lower())
    if not match:
        raise ValueError(f"duration must look like 90s, 30m, 2h or 1d, not {text!r}")
    return timedelta(**{_UNITS[match.group(2)]: int(match.group(1))})


def log_files(path: Path) -> list[Path]:
    """``agent.log`` and its numbered rotations, oldest first."""

    rotated = []
    for candidate in path.parent.glob(path.name + ".*"):
        suffix = candidate.name[len(path.name) + 1:]
        if suffix.isdigit():
            rotated.append((int(suffix), candidate))
    ordered = [item for _, item in sorted(rotated, reverse=True)]
    if path.exists():
        ordered.append(path)
    return ordered


def read_lines(files: Iterable[Path]) -> Iterable[str]:
    for file in files:
        try:
            with open(file, encoding="utf-8", errors="replace") as handle:
                yield from handle
        except OSError:
            continue


def default_log_path() -> Path:
    """``<HERMES_HOME>/logs/agent.log`` — through the authority that owns it."""

    from hermes_constants import get_hermes_home

    from hermes_cli.logs import LOG_FILES

    return Path(get_hermes_home()) / "logs" / LOG_FILES["agent"]
