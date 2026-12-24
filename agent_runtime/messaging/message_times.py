"""The time in front of a message is read back whatever its time zone is called.

With message times on, the gateway writes ``[Tue 2026-04-28 13:40:53 EST]`` before a message, the zone named as the
system names it. Windows says "Eastern Standard Time", and upstream's two readers of that stamp take no space in a name:
the stamp stayed in the text and a second one was put before it.
"""

from __future__ import annotations

import re
from typing import Any

from agent_runtime.vocabulary import when_whole

__layer__ = "lanes"
__all__ = ["read_every_zone_name"]

_READERS = ("gateway.message_timestamps", "persistence.sqlite.conversation._store.rules")
_UPSTREAMS_NAME = r"(?P<tz>[A-Za-z0-9_+\-/:]+)"
#: Words of any language ("Mitteleuropäische Zeit"), short, on the one line and inside the one bracket.
_ANY_NAME = r"(?P<tz>[^\[\]\r\n]{1,80})"


def read_every_zone_name() -> None:
    """Called at each profile's registration; takes hold once a process."""
    for module in _READERS:
        when_whole(module, "zone-names", _widen)


def _widen(module: Any) -> None:
    stamp = module._TIMESTAMP_PREFIX_RE
    # MUTATION: leave it as it is and test_a_message_time_stands_once reddens.
    module._TIMESTAMP_PREFIX_RE = re.compile(stamp.pattern.replace(_UPSTREAMS_NAME, _ANY_NAME), stamp.flags)
