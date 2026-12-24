"""When the newest item of an RSS or Atom feed was published. Nothing else of the feed leaves this module.

An item counts by when it was published; when it was changed counts only where that is all it says. A time
without a zone is not used, nor one more than a day ahead: a wrong clock there would hide every later item.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any

from .transport import ReadReason

__layer__ = "lanes"

_AHEAD = timedelta(days=1)


def newest_item(body: bytes) -> tuple[float | None, ReadReason]:
    from defusedxml import ElementTree, DefusedXmlException

    try:
        root = ElementTree.fromstring(body)  # entities, and with them expansion and outside files, are refused
    except (ElementTree.ParseError, DefusedXmlException, ValueError, LookupError):
        return None, ReadReason.NO_FEED_ITEMS
    limit = datetime.now(UTC) + _AHEAD
    moments = [moment for item in root.iter() if _name(item) in ("item", "entry")
               if (moment := _item_moment(item)) is not None and moment <= limit]
    if not moments:
        return None, ReadReason.NO_FEED_ITEMS
    return float(int(max(moments).timestamp() * 1000)), ReadReason.OK


def _name(node: Any) -> str:
    return node.tag.rpartition("}")[2].lower() if isinstance(node.tag, str) else ""


def _item_moment(item: Any) -> datetime | None:
    stated = {_name(child): (child.text or "").strip() for child in item}
    for word in ("pubdate", "published", "date", "updated"):
        if stated.get(word):
            return _moment(stated[word])
    return None


def _moment(text: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        try:
            moment = parsedate_to_datetime(text)
        except ValueError:
            return None
        if moment.tzinfo is None and text.endswith("-0000"):  # RFC 5322: UTC, from a writer that hides its zone
            moment = moment.replace(tzinfo=UTC)
    return moment if moment.tzinfo is not None else None
