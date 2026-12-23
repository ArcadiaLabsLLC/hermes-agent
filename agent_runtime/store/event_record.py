"""Decode persisted Hermes journal records; replay callers must see gaps."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from functools import lru_cache

from agent_runtime.vocabulary import Event, from_jsonable

__layer__ = "stores"

# Byte-preserving reads isolate invalid UTF-8 to the affected line.
_BAD_UTF8 = re.compile("[\udc80-\udcff]")


class UnreadableEvent(ValueError):
    """Replay across this record needs an authoritative snapshot."""


@lru_cache(maxsize=128)
def _warn_damage(digest: str, disposition: str) -> None:
    logging.getLogger(__name__).warning("event_journal_damage record=%s disposition=%s", digest, disposition)


def _report(line: str, disposition: str) -> None:
    raw = line.rstrip("\r\n").encode("utf-8", "surrogateescape")
    _warn_damage(hashlib.sha256(raw).hexdigest()[:16], disposition)


def decode_event_record(line: str) -> Event:
    clean = line.lstrip("\x00")
    try:
        if _BAD_UTF8.search(clean):
            raise ValueError("invalid UTF-8")
        raw = json.loads(clean)
        if not isinstance(raw, dict):
            raise ValueError("expected event object")
        event = from_jsonable(Event, raw)
        if (event.ts is None or event.ts.tzinfo is None or not isinstance(event.type, str)
                or not isinstance(event.payload, dict)):
            raise ValueError("invalid event fields")
    except (ValueError, TypeError, AttributeError, RecursionError) as exc:
        _report(line, "unreadable")
        raise UnreadableEvent("unreadable event journal record") from exc
    if len(clean) != len(line):
        _report(line, "recovered_nul_prefix")
    return event

