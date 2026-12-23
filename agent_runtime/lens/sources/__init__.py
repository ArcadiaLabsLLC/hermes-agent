"""Lens poll sources: feed kind -> its reader (the table, not a ladder).

:func:`read_feed_source` is the one door a poll or a preview reads through. It
resolves the feed's ``credential_ref`` from the home's Lens credential file FOR THIS
READ (``lens.credentials``) and hands the source only the request headers; a
reference this monitor owner does not hold is a ``credential_missing`` read and one saved for
another address a ``credential_host_mismatch`` read — never an unauthenticated one,
and never a secret sent to an address its owner did not save it for.

:func:`typed_result` is the one place a read meets its feed's ``value_type``,
``plausible`` range, outlier guard and total cost (W2, W5): the poller records it
and the preview returns it, so a preview never shows a value the poller would
store as a gap.

Its modules:

- ``command``: runs one allow-listed argv from a sealed manifest, without a shell and time-capped, and reads its
  number.
- ``http_json``: GETs a JSON document and takes the one finite number its bounded selector lands on.
- ``http_html``: GETs a shop's page, within the site's robots rules, and takes the price or the stock it states.
- ``product_data``: the price or stock in a page's JSON-LD, microdata or price meta tags, or why there is none.
- ``robots``: a site's robots rules (RFC 9309) for Lens's own name.
- ``prometheus``: runs one instant Prometheus query, directly or through ``kubectl proxy``, and takes its single
  sample.
- ``sql_readonly``: runs one read-only SELECT against a local SQLite file, opened read-only, and takes its number.
- ``transport``: the one HTTP read the sources share: resolves and classifies the address, never follows redirects,
  caps the body.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Callable, Sequence

from ..feed import (
    SEALED_ONLY_FEED_KINDS, FeedKind, ReadingRefusal, fx_feed_id, outlier_refused, total_cost, typed_reading,
)
from ..host_budget import is_private_reader
from . import command, http_html, http_json, prometheus, sql_readonly
from .transport import ReadReason, ReadResult, Validators, unavailable

__layer__ = "lanes"

SOURCE_READERS: dict[FeedKind, Callable[..., ReadResult]] = {
    FeedKind.HTTP_JSON: http_json.read,
    FeedKind.HTTP_HTML: http_html.read,
    FeedKind.PROMETHEUS: prometheus.read,
    FeedKind.SQL_READONLY: sql_readonly.read,
    FeedKind.COMMAND_ALLOWLISTED: command.read,
}
#: The kinds whose reader takes conditional-read ``validators`` (W3; Prometheus queries are not
#: conditional).
CONDITIONAL_KINDS = frozenset({FeedKind.HTTP_JSON, FeedKind.HTTP_HTML})

# A caller-provided allow list or file path cannot confer local operator
# privileges. A read-only SQLite connection could still read the Lens store.
_LOCAL_ONLY = {
    FeedKind.SQL_READONLY: ReadReason.STATEMENT_REFUSED,
    FeedKind.COMMAND_ALLOWLISTED: ReadReason.COMMAND_REFUSED,
}


def read_feed_source(feed: dict[str, Any], *, owner: str | None, client: Any = None,
                     sealed: bool = False, validators: Validators | None = None) -> ReadResult:
    """``sealed`` is True only for a read of a SEALED manifest (the poller): a command feed
    runs from nothing else, so a draft's preview never executes a proposed argv.

    ``validators`` makes a :data:`CONDITIONAL_KINDS` read conditional (the poller's, per
    feed); other kinds ignore them."""

    from ..credentials import CredentialRefusal, feed_host, resolve_credential

    kind = FeedKind(feed["kind"])
    if kind is FeedKind.PUSH:
        return unavailable(ReadReason.PUSH_ONLY)
    if owner is not None:
        if kind in _LOCAL_ONLY:
            return unavailable(_LOCAL_ONLY[kind])
        if is_private_reader(feed):
            return unavailable(ReadReason.PRIVATE_ADDRESS_REFUSED)
    if kind in SEALED_ONLY_FEED_KINDS and not sealed:
        return unavailable(ReadReason.NOT_SEALED)
    reader = SOURCE_READERS.get(kind)
    if reader is None:
        return unavailable(ReadReason.SOURCE_FAILED)
    headers = {"Accept": "application/json"}
    ref = feed.get("credential_ref")
    if ref is not None:
        credential = resolve_credential(ref, owner=owner, host=feed_host(feed))
        if isinstance(credential, CredentialRefusal):
            return unavailable(ReadReason(credential.value))
        headers.update(credential.headers())
    conditional = {"validators": validators} if validators is not None and kind in CONDITIONAL_KINDS else {}
    try:
        return reader(feed, headers=headers, client=client, **conditional)
    except Exception:
        return unavailable(ReadReason.SOURCE_FAILED)


def typed_result(feed: dict[str, Any], result: ReadResult, *, history: Sequence[float] = (),
                 fx_rate: float | None = None) -> ReadResult:
    """``result`` as a rule would see it: a read the feed's type, range or outlier guard
    refuses is a gap; a money read with a ``total_cost`` is its total.

    ``history`` is the feed's recent raw reads (the outlier window); ``fx_rate`` the
    current dated exchange rate when the feed converts, else None."""

    value, refusal = typed_reading(feed, result.value)
    if value is not None and outlier_refused(feed, list(history), value):
        value, refusal = None, ReadingRefusal.OUTLIER
    if value is not None:
        value, refusal = total_cost(feed, value, fx_rate)
    if refusal is None:
        return replace(result, value=value)
    return replace(result, value=None, reason=ReadReason(refusal.value))


def preview_reads(manifest: dict[str, Any], *, owner: str | None, client: Any = None) -> dict[str, ReadResult]:
    """One read per feed, typed as the poller would store it, in manifest order. A preview
    is of a manifest that is not sealed, so a command feed answers ``not_sealed``.

    A converting feed's rate is this preview's own read of its rate feed (W5); the
    outlier guard has no history in a preview, so it abstains."""

    raw = {feed["id"]: read_feed_source(feed, owner=owner, client=client)
           for feed in manifest["feeds"]}
    feeds = {feed["id"]: feed for feed in manifest["feeds"]}
    out: dict[str, ReadResult] = {}
    for feed_id, feed in feeds.items():
        rate_id = fx_feed_id(feed)
        rate = None if rate_id is None else typed_result(feeds[rate_id], raw[rate_id]).value
        out[feed_id] = typed_result(feed, raw[feed_id], fx_rate=rate)
    return out
