"""Our own schedule maths: the next slot of an ``EVERY`` or ``CRON`` trigger, the same on every platform.

Owner 2026-12-11 (``RT-PKG-A-SCHEDULE-READS-THE-SAME-ON-EVERY-PLATFORM-FROM-OUR-OWN-SMALL-PARSER``): a
phone ships neither upstream's ``cron`` package nor ``croniter``, and on desktop upstream's maths load its
whole cron runner; so the scheduler reads its two clock kinds here, with the standard library only.

* **EVERY n** is ``n`` minutes after the last slot, added in UTC, so a clock change never stretches it.
* **CRON** is the standard five fields, ``minute hour day-of-month month day-of-week``, each a comma list
  of ``*``, ``n``, ``a-b``, ``*/s`` or ``a-b/s`` in numbers only (day-of-week ``0``-``7``, both ends
  Sunday). Day-of-month and day-of-week both restricted (neither starts with ``*``) match EITHER, as in
  every cron since Vixie; otherwise both must match. Anything else (six fields, names, phrases), and a
  spec with no slot in the next 30 years (``0 0 30 2 *``, a backwards range), is refused:
  :class:`ValueError`, which the scheduler turns into ``schedule_invalid`` at arm.
* **A CRON spec reads on the wall clock of its zone.** A wall time the spring change skips fires when
  the clock reads it an hour later (it is read at the zone's offset before the change); a wall time the
  autumn change repeats fires once, on its first pass.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

__layer__ = "models"
__all__ = ["CronSpec", "every_next", "parse_cron", "zone"]

#: A CRON spec that matches no slot this many years ahead never fires (a 29 February on a set weekday is
#: the longest real wait: 28 years).
_HORIZON_YEARS = 30
#: Spring changes are at most this long; a wall time skipped by one is looked for this far behind.
_LONGEST_CLOCK_CHANGE = timedelta(hours=3)
_MINUTE = timedelta(minutes=1)

#: Field name, lowest and highest value, in spec order.
_FIELDS = (("minute", 0, 59), ("hour", 0, 23), ("day of month", 1, 31), ("month", 1, 12), ("day of week", 0, 7))


def zone(tz: str) -> ZoneInfo:
    """The IANA zone ``tz``; :class:`ValueError` for an unknown one."""

    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone {tz!r}") from exc


def every_next(minutes: int, after: datetime) -> datetime:
    """The slot ``minutes`` after ``after``, in UTC."""

    return after.astimezone(UTC) + timedelta(minutes=minutes)


def _number(text: str, name: str, low: int, high: int) -> int:
    if not text.isdigit() or not low <= int(text) <= high:
        raise ValueError(f"{name} {text!r} is not a number from {low} to {high}")
    return int(text)


def _item(item: str, name: str, low: int, high: int) -> range:
    span, _, step_text = item.partition("/")
    step = _number(step_text, f"{name} step", 1, high) if step_text else 1
    if span == "*":
        return range(low, high + 1, step)
    first, dash, last = span.partition("-")
    if step_text and not dash:
        raise ValueError(f"{name} {item!r}: a step needs * or a range before it")
    start = _number(first, name, low, high)
    return range(start, (_number(last, name, low, high) if dash else start) + 1, step)


def _field(text: str, name: str, low: int, high: int) -> frozenset[int]:
    return frozenset(value for item in text.split(",") for value in _item(item, name, low, high))


@dataclass(frozen=True)
class CronSpec:
    """A parsed five-field CRON spec: the values each field allows (day of week ``0`` is Sunday)."""

    minutes: frozenset[int]
    hours: frozenset[int]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    either_day: bool

    def _day_matches(self, wall: datetime) -> bool:
        on_day, on_weekday = wall.day in self.days, (wall.weekday() + 1) % 7 in self.weekdays
        return (on_day or on_weekday) if self.either_day else (on_day and on_weekday)

    def _walls(self, start: datetime):
        """Every matching naive wall time from ``start`` (a whole minute) on, in order, for the horizon."""

        wall, last_year = start, start.year + _HORIZON_YEARS
        while wall.year <= last_year:
            if wall.month not in self.months:
                wall = (wall.replace(day=28) + timedelta(days=4)).replace(day=1, hour=0, minute=0)
            elif not self._day_matches(wall):
                wall = (wall + timedelta(days=1)).replace(hour=0, minute=0)
            elif wall.hour not in self.hours:
                wall = (wall + timedelta(hours=1)).replace(minute=0)
            elif wall.minute not in self.minutes:
                wall += _MINUTE
            else:
                yield wall
                wall += _MINUTE

    def next_after(self, after: datetime, tz: str) -> datetime:
        """The first slot strictly after ``after``, in UTC; :class:`ValueError` when none is in the horizon."""

        where = zone(tz)
        local = after.astimezone(where)
        start = local.replace(tzinfo=None, second=0, microsecond=0, fold=0)
        if (local - _LONGEST_CLOCK_CHANGE).utcoffset() != local.utcoffset():
            start -= _LONGEST_CLOCK_CHANGE  # a wall time the change skipped may read after ``after``
        for wall in self._walls(start):
            slot = wall.replace(tzinfo=where)
            if slot > after:
                return slot.astimezone(UTC)
        raise ValueError(f"no slot within {_HORIZON_YEARS} years")


def parse_cron(expr: str) -> CronSpec:
    """A five-field CRON spec; :class:`ValueError` names the first thing that is not one."""

    fields = expr.split()
    if len(fields) != len(_FIELDS):
        raise ValueError(f"a cron spec is five fields, got {len(fields)} in {expr!r}")
    minutes, hours, days, months, weekdays = (_field(text, *shape) for text, shape in zip(fields, _FIELDS))
    return CronSpec(minutes, hours, days, months, frozenset(day % 7 for day in weekdays),
                    either_day=not fields[2].startswith("*") and not fields[4].startswith("*"))
