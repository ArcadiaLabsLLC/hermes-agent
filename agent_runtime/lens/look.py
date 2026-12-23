"""A scheduled LOOK at a monitor: the message a work schedule sends its agent, with the monitor's readings written in.

The agent is lent nothing: no tool, no reach into the store. What an Episode's opening block carries (``tool``) is
what this carries, the same typed numbers and recorded gaps under the same byte bound, and the same fence around the
words of its sources. Who may have one is ``work_schedules.monitor_look``'s to judge."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .evidence_read import read_evidence
from .store import LensStore
from .tool import evidence_lines, typed_feeds
from .wire_value import format_utc

__layer__ = "lanes"

#: How far back a schedule's first look reads.
FIRST_LOOK = timedelta(hours=24)
#: A look reaches back at least this many reads of the slowest feed, however short its period.
_READS = 4


def look_message(store: LensStore, manifest: dict[str, Any], ask: str, *, since: datetime | None,
                 now: datetime) -> str:
    """*ask*, then ``manifest``'s readings since *since* (the last look), as they stand *now*."""

    monitor_id, feeds = manifest["monitor_id"], manifest["feeds"]
    slowest = timedelta(milliseconds=max(feed["interval_ms"] for feed in feeds))
    span = max(FIRST_LOOK if since is None else now - since, slowest * _READS)
    window = read_evidence(store, monitor_id, [feed["id"] for feed in feeds], now=now, span=span)
    typed = {"monitor_id": monitor_id, "feeds": typed_feeds(feeds),
             "newest": [store.latest(monitor_id, feed["id"]) for feed in feeds],
             "evidence": None if window is None else window.to_json()}
    return "\n".join([
        ask.strip(),
        "",
        f"[LENS LOOK — {monitor_id}]",
        (f"This is a scheduled look at the Eternia Lens monitor {monitor_id}, not an alert. Its readings up to "
         f"{format_utc(now)} are written below, oldest first.{_oldest_left_out(window, now - span)} Answer in a few lines, "
         "and say so when there is no new reading."),
        "",
        *evidence_lines(typed, feeds),
    ])


def _oldest_left_out(window: Any, wanted: datetime) -> str:
    # MUTATION: answer "" and test_monitor_look's flood of readings says nothing of the ones left out.
    if window is None:
        return " They were too many to write in, so only the newest of each feed is here."
    if window.requested_start > wanted + timedelta(seconds=1):
        return (f" There were too many to write them all in: those before {format_utc(window.requested_start)} "
                "were left out.")
    return ""
