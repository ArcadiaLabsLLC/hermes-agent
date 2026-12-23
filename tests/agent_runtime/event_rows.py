"""The event log's newest rows, oldest first: what a test looks for after a write."""

from agent_runtime.store import EventLog


def newest_events(count):
    return [event for _offset, event in EventLog().iter_from_offset(0)][-count:]
