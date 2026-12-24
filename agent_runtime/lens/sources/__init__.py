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
- ``http_html``: GETs a page or a feed, within the site's robots rules, and takes the one number it states.
- ``feed_items``: when the newest item of an RSS or Atom feed was published.
- ``product_data``: the price, stock or event start in a page's JSON-LD, microdata or price meta tags, or why there is none.
- ``robots``: a site's robots rules (RFC 9309) for Lens's own name.
- ``prometheus``: runs one instant Prometheus query, directly or through ``kubectl proxy``, and takes its single
  sample.
- ``sql_readonly``: runs one read-only SELECT against a local SQLite file, opened read-only, and takes its number.
- ``transport``: the one HTTP read the sources share: resolves and classifies the address, never follows redirects,
  caps the body.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, Callable, Collection, Sequence

from agent_runtime.upstream_doors import private_addresses_allowed

from ..feed import (
    SEALED_ONLY_FEED_KINDS, FeedKind, ReadingRefusal, fx_feed_id, outlier_refused, total_cost, typed_reading,
)
from ..host_budget import HostBudget, host_key, is_private_reader, shared_budget
from . import command, http_html, http_json, prometheus, sql_readonly
from .transport import Reach, ReadReason, ReadResult, Validators, unavailable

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
_ADDRESS_REFUSALS = frozenset({ReadReason.PRIVATE_ADDRESS_REFUSED, ReadReason.STAND_IN_ADDRESS_REFUSED})
_HTTP_KINDS = CONDITIONAL_KINDS | {FeedKind.PROMETHEUS}

# A caller-provided allow list or file path cannot confer local operator
# privileges. A read-only SQLite connection could still read the Lens store.
_LOCAL_ONLY = {
    FeedKind.SQL_READONLY: ReadReason.STATEMENT_REFUSED,
    FeedKind.COMMAND_ALLOWLISTED: ReadReason.COMMAND_REFUSED,
}


def private_hosts(manifest: dict[str, Any] | None) -> frozenset[str]:
    """The private hosts a sealed ``manifest`` reads: a person has said yes to these."""

    feeds = [] if manifest is None else manifest["feeds"]
    return frozenset(key for feed in feeds if is_private_reader(feed) and (key := host_key(feed)) is not None)


def _reach(feed: dict[str, Any], *, owner: str | None, sealed: bool) -> Reach:
    if owner is not None:
        return Reach.PUBLIC_ONLY
    if sealed:
        return Reach.PRIVATE if is_private_reader(feed) else Reach.GUARDED
    # No person has said yes to this manifest, so the installation's switch for private addresses
    # does not speak for it either.
    return Reach.PUBLIC_ONLY if private_addresses_allowed() else Reach.GUARDED


def _needs_seal(feed: dict[str, Any], reach: Reach) -> bool:
    """A private address refused only because nobody has sealed the monitor."""

    return is_private_reader(feed) or reach is Reach.PUBLIC_ONLY


def read_feed_source(feed: dict[str, Any], *, owner: str | None, client: Any = None,
                     sealed: bool = False, approved: Collection[str] = (), budget: HostBudget | None = None,
                     validators: Validators | None = None) -> ReadResult:
    """``sealed`` is True only for a read of a SEALED manifest (the poller): a command feed
    runs from nothing else, so a draft's preview never executes a proposed argv, and a private
    address is asked from nothing else, so no proposal reads the operator's own network before a
    person says yes (``private_needs_seal``). ``approved`` names the :func:`private_hosts` the
    monitor's sealed revision already reads, which its next draft's preview may ask.

    With ``budget`` the read is one of its host's: when it may not start now nothing is asked, and the
    answer is ``host_budget_deferred`` with the time to wait. The poller asks its budget itself.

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
    sealed = sealed or host_key(feed) in approved
    reach = _reach(feed, owner=owner, sealed=sealed)
    if not sealed and "via" in feed["source"]:
        return unavailable(ReadReason.PRIVATE_NEEDS_SEAL)
    headers = {"Accept": "application/json"}
    ref = feed.get("credential_ref")
    if ref is not None:
        credential = resolve_credential(ref, owner=owner, host=feed_host(feed))
        if isinstance(credential, CredentialRefusal):
            return unavailable(ReadReason(credential.value))
        headers.update(credential.headers())
    extra: dict[str, Any] = {"reach": reach} if kind in _HTTP_KINDS else {}
    if validators is not None and kind in CONDITIONAL_KINDS:
        extra["validators"] = validators
    key = None if budget is None else host_key(feed)
    if key is not None:
        started = datetime.now(UTC)
        wait_ms = budget.begin(key, started, private=is_private_reader(feed))
        if wait_ms:
            return replace(unavailable(ReadReason.HOST_BUDGET_DEFERRED), retry_after_ms=wait_ms)
    result = unavailable(ReadReason.SOURCE_FAILED)
    try:
        result = reader(feed, headers=headers, client=client, **extra)
    except Exception:
        return result
    finally:
        if key is not None:
            budget.finish(key, started, reads=result.host_reads, retry_after_ms=result.retry_after_ms)
    if owner is None and not sealed and result.reason in _ADDRESS_REFUSALS and _needs_seal(feed, reach):
        return unavailable(ReadReason.PRIVATE_NEEDS_SEAL)
    return result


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


def preview_reads(manifest: dict[str, Any], *, owner: str | None, client: Any = None,
                  approved: Collection[str] = ()) -> dict[str, ReadResult]:
    """One read per feed, typed as the poller would store it, in manifest order. A preview
    is of a manifest that is not sealed, so a command feed answers ``not_sealed`` and a private
    address outside ``approved`` ``private_needs_seal``. It spends from the same host budget as the
    watcher, and a read that must wait answers how long instead of waiting.

    A converting feed's rate is this preview's own read of its rate feed (W5); the
    outlier guard has no history in a preview, so it abstains."""

    raw = {feed["id"]: read_feed_source(feed, owner=owner, client=client, approved=approved,
                                       budget=shared_budget())
           for feed in manifest["feeds"]}
    feeds = {feed["id"]: feed for feed in manifest["feeds"]}
    out: dict[str, ReadResult] = {}
    for feed_id, feed in feeds.items():
        rate_id = fx_feed_id(feed)
        rate = None if rate_id is None else typed_result(feeds[rate_id], raw[rate_id]).value
        out[feed_id] = typed_result(feed, raw[feed_id], fx_rate=rate)
    return out
