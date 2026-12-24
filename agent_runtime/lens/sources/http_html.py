"""The ``http_html`` poll source: GET a page or a feed, take the one number it states.

It reads what the site gives any reader that says its name: the page as sent, no script run, no
browser. The site's own refusal ends the read and is the reason (``robots_refused``,
``blocked``, ``captcha``, or ``http_status`` with its 429); it is never worked round.

``robots.txt`` is read first, through the same transport and so under the same address rules, and
never with the feed's sign-in. A site without one (any 4xx but 429) allows all; a server error, no
answer or a 429 means "not now": the page is not read, and the next poll asks again. The rules are
kept in the feed's memory for a day, a crawl delay pauses the host, and the extra request is
charged to the host's budget (``ReadResult.host_reads``).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from ..feed import PageField, feed_address, listing_currency
from .feed_items import newest_item
from .product_data import product_answer
from .robots import Robots, read_robots
from .transport import (
    MAXIMUM_RETRY_AFTER_MS, REFUSING_STATUSES, Reach, ReadReason, ReadResult, Validators, fetch, replayed,
    unavailable,
)

__layer__ = "lanes"

_PAGE = "text/html, application/xhtml+xml"
_FEED = "application/rss+xml, application/atom+xml, application/xml, text/xml"
_NOTHING_STATED = frozenset({ReadReason.NO_PRODUCT_DATA, ReadReason.NO_FEED_ITEMS})
#: Words that stand only in the pages bot checks send in place of the one asked for. A captcha beside a
#: shop's own form has none of them. Written from memory on 2026-12-23, not checked against live pages: one
#: that is out of date leaves the older word (``no_product_data``), never a wrong number.
_BOT_CHECKS = (b"_cf_chl_opt", b"captcha-delivery.com", b"px-captcha", b"Incapsula incident ID",
               b"/errors/validateCaptcha")


def read(feed: dict[str, Any], *, headers: dict[str, str], reach: Reach, client: Any = None,
         validators: Validators | None = None) -> ReadResult:
    """One read; with ``validators`` it is conditional and remembers the site's robots rules."""

    import httpx

    memory = validators if validators is not None else Validators()
    url = feed_address(feed)
    parts = urlsplit(url)
    site = f"{parts.scheme}://{parts.netloc}"
    asked = memory.robots is None or not memory.robots.current(site)
    if asked:
        memory.robots, failed = _robots(site, reach=reach, client=client)
        if failed is not None:
            return failed
    if not memory.robots.allows(httpx.URL(url).raw_path.decode("ascii")):
        return unavailable(ReadReason.ROBOTS_REFUSED)
    result = _page(feed, url, headers=headers, reach=reach, client=client, validators=validators)
    delay = memory.robots.crawl_delay_seconds
    if delay and result.retry_after_ms is None:
        result = replace(result, retry_after_ms=min(int(delay * 1000), MAXIMUM_RETRY_AFTER_MS))
    return replace(result, host_reads=2) if asked else result


def _robots(site: str, *, reach: Reach, client: Any) -> tuple[Robots | None, ReadResult | None]:
    answer, failed = fetch(f"{site}/robots.txt", headers={"Accept": "text/plain"}, reach=reach,
                           client=client, keep_start=True)
    if answer is not None:
        return read_robots(site, answer.body.decode("utf-8-sig", "replace")), None
    if failed.reason is ReadReason.HTTP_STATUS and 400 <= failed.http_status < 500 and failed.http_status != 429:
        return Robots(site), None
    return None, failed


def _page(feed: dict[str, Any], url: str, *, headers: dict[str, str], reach: Reach, client: Any,
          validators: Validators | None) -> ReadResult:
    field = PageField(feed["source"]["field"])
    answer, failed = fetch(url, headers={**headers, "Accept": _FEED if field is PageField.NEWEST_ITEM else _PAGE},
                           reach=reach, client=client, validators=validators, keep_start=True)
    if failed is not None:
        if failed.reason is ReadReason.HTTP_STATUS and failed.http_status in REFUSING_STATUSES:
            return replace(failed, reason=ReadReason.BLOCKED)
        return replayed(failed, validators)
    if field is PageField.NEWEST_ITEM:
        value, reason = newest_item(answer.body)
    else:
        # Prices, currencies, times and schema.org words are ASCII in every encoding a page is sent in.
        value, reason = product_answer(answer.body.decode("utf-8", "replace"), field=field,
                                       item=feed["source"].get("item"), currency=listing_currency(feed))
    if reason in _NOTHING_STATED and any(word in answer.body for word in _BOT_CHECKS):
        return unavailable(ReadReason.CAPTCHA, answer.http_status)
    if answer.cut and reason in _NOTHING_STATED:
        reason = ReadReason.TOO_LARGE
    result = ReadResult(value=value, reason=reason, http_status=answer.http_status)
    if validators is not None:
        validators.remember(answer.headers)
        validators.answer = result
    return result
