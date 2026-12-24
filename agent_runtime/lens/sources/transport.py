"""The HTTP read every Lens poll source shares: classified, bounded, never redirected.

Manual ``docs/agent-runtime-harness/lens.md#feeds-and-sources`` (stage L1), ported in spirit from Companion's
``monitor_http_transport.dart``:

* the address is upstream's to judge (``utils.url_safety``): ``is_safe_url`` before a byte
  is sent and the SSRF-guarded client again at connect, so a host that re-resolves cannot
  reach loopback, private, CGNAT, link-local or an IPv4 wrapped in IPv6, unless an
  operator-only feed opted in (``allow_private_network``) and a person sealed it. How far one read may
  reach is its :class:`Reach`; an account's monitor reaches public addresses only, whatever
  ``security.allow_private_urls`` says. Behind a proxy set in the environment the proxy resolves the
  name again, so there the connect check does not apply;
* a redirect is never followed (a 3xx is an ``unavailable`` read, so a redirect
  cannot walk a classified URL onto an unclassified one);
* the body is capped at :data:`MAXIMUM_BODY_BYTES`, each network step at :data:`TIMEOUT_SECONDS`
  and the whole read at :data:`TOTAL_SECONDS` (:class:`_Deadline`): one thread reads every monitor's
  feeds, so a server that answers a byte at a time must not hold it;
* only :data:`ENCODINGS` are asked for and unpacked, :data:`UNFOLD_BYTES` of the answer at a time, so a
  small body cannot unfold far past the cap;
* a caller that holds :class:`Validators` (the poller, per ``http_json`` / ``http_html`` feed, in memory)
  sends ``If-None-Match`` / ``If-Modified-Since``; a ``304`` then answers
  ``not_modified`` and the caller replays the value it last read (manual
  ``docs/agent-runtime-harness/lens.md#pacing``). A validator never reaches the store;
* a ``429`` / ``503`` with ``Retry-After`` (upstream's ``parse_retry_after_seconds``) answers it as a
  bounded delay in ``ReadResult.retry_after_ms`` (at most :data:`MAXIMUM_RETRY_AFTER_MS`), which
  the poller turns into a pause of every feed on that host (manual
  ``docs/agent-runtime-harness/lens.md#pacing``) — an integer, never the header's text;
* every read names its reader: ``User-Agent: EterniaLens/<version>`` (:data:`USER_AGENT`,
  manual ``docs/agent-runtime-harness/lens.md#pacing``).

A failed read answers a typed :class:`ReadReason` and the HTTP status — never the
body, a header or an exception message, so nothing a server says (an echoed
token, a stack trace) can reach the store.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import threading
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Iterator

from agent.retry_utils import parse_retry_after_seconds
from agent_runtime.upstream_doors import address_is_private, guarded_lookup
from agent_runtime.vocabulary import __version__
from utils.url_safety import SSRFConnectionBlocked, create_ssrf_safe_client, is_safe_url
from ..feed import address_parts
from .robots import Robots

__layer__ = "lanes"

USER_AGENT = f"EterniaLens/{__version__}"
#: The longest pause a ``Retry-After`` buys (1 h); a longer one is cut to it.
MAXIMUM_RETRY_AFTER_MS = 60 * 60 * 1000
#: The statuses whose ``Retry-After`` pauses the host.
RETRY_AFTER_STATUSES = frozenset({429, 503})
#: The statuses that refuse a page to this reader rather than say it is absent or busy.
REFUSING_STATUSES = frozenset({403, 451})
MAXIMUM_BODY_BYTES = 1024 * 1024
TIMEOUT_SECONDS = 10.0
#: The whole read, connect to last byte. The step limit starts again with each byte received.
TOTAL_SECONDS = 20.0
#: The compressions a read asks for and unpacks (none, or one of these).
ENCODINGS = ("gzip", "deflate")
#: How much of an answer is unpacked at once. Both encodings unfold at most about 1000 to 1, so a body
#: passes :data:`MAXIMUM_BODY_BYTES` by 1 MiB at most before it is cut.
UNFOLD_BYTES = 1024
#: The block some VPNs and proxies answer with in place of a site's real address (RFC 2544).
STAND_IN_ADDRESSES = ipaddress.ip_network("198.18.0.0/15")


class Reach(Enum):
    """Which addresses one read may be sent to."""

    #: Public ones only, whatever ``security.allow_private_urls`` or ``security.fake_ip_ranges`` say.
    PUBLIC_ONLY = "public_only"
    #: What this installation's own address settings allow.
    GUARDED = "guarded"
    #: The operator's own network too: the feed opted in and a person sealed it.
    PRIVATE = "private"


class ReadReason(str, Enum):
    OK = "ok"
    HTTP_STATUS = "http_status"
    TIMEOUT = "timeout"
    NETWORK = "network"
    REDIRECT_REFUSED = "redirect_refused"
    TOO_LARGE = "too_large"
    NOT_JSON = "not_json"
    SELECTOR_MISSING = "selector_missing"
    NOT_A_NUMBER = "not_a_number"
    PRIVATE_ADDRESS_REFUSED = "private_address_refused"
    #: This computer's VPN or proxy answered the site's name with a stand-in address.
    STAND_IN_ADDRESS_REFUSED = "stand_in_address_refused"
    #: The feed reads a private address and no person has sealed the monitor for it: nothing was sent.
    PRIVATE_NEEDS_SEAL = "private_needs_seal"
    CREDENTIAL_MISSING = "credential_missing"
    #: The feed's credential is saved for another address (or for none): it is never sent.
    CREDENTIAL_HOST_MISMATCH = "credential_host_mismatch"
    NO_SERIES = "no_series"
    AMBIGUOUS_SERIES = "ambiguous_series"
    QUERY_FAILED = "query_failed"
    WATCHER_OFFLINE = "watcher_offline"
    #: The source answered, but the feed's value type or plausible range refused it (W2).
    TYPE_MISMATCH = "type_mismatch"
    IMPLAUSIBLE = "implausible"
    #: The feed's outlier guard refused the read (W2(c)).
    OUTLIER = "outlier"
    #: A total cost needed an exchange rate and held no current dated one (W5).
    FX_STALE = "fx_stale"
    #: A ``push`` feed is written by its ingress route only; nothing reads it (L3).
    PUSH_ONLY = "push_only"
    #: A ``sql_readonly`` statement that does not begin with SELECT / WITH (L4).
    STATEMENT_REFUSED = "statement_refused"
    #: A ``command_allowlisted`` argv outside its allow list (L4).
    COMMAND_REFUSED = "command_refused"
    #: The command did not start, or exited non-zero (L4).
    COMMAND_FAILED = "command_failed"
    #: A command feed of a manifest that is not sealed (a preview of a draft; L4).
    NOT_SEALED = "not_sealed"
    SOURCE_FAILED = "source_failed"
    #: A conditional read's ``304``: the server asserted the last representation unchanged (W3).
    #: Not a gap — the poller records the feed's last value with this reason.
    NOT_MODIFIED = "not_modified"
    #: The host's shared read budget deferred a due read past the continuity limit (W3), or a preview
    #: that may not read the host yet (``retry_after_ms`` says how long).
    HOST_BUDGET_DEFERRED = "host_budget_deferred"
    #: The page states no product as machine data (``http_html``).
    NO_PRODUCT_DATA = "no_product_data"
    #: The page's offers disagree and the feed names no ``item`` that settles it.
    AMBIGUOUS_PRODUCT = "ambiguous_product"
    #: The page states its price in another currency than the feed's, or in none.
    CURRENCY_MISMATCH = "currency_mismatch"
    #: The page's event is cancelled, or postponed with no new date.
    EVENT_CANCELLED = "event_cancelled"
    #: The page states a time without its time zone: it could be any of several moments.
    TIME_ZONE_MISSING = "time_zone_missing"
    #: The answer is no RSS or Atom feed, or no item of it says when it was published.
    NO_FEED_ITEMS = "no_feed_items"
    #: The site refuses this reader the page (:data:`REFUSING_STATUSES`).
    BLOCKED = "blocked"
    #: The site answered with a check that its reader is a person. It is told, never taken.
    CAPTCHA = "captcha"
    #: The site's robots rules keep this reader off the page.
    ROBOTS_REFUSED = "robots_refused"


@dataclass(frozen=True, slots=True)
class ReadResult:
    value: float | None
    reason: ReadReason
    http_status: int | None = None
    #: The answer's value-free skeleton (``lens.shapes``) when the source answered a document;
    #: kept off :meth:`to_json` — it is the poller's, for ``store_shapes``, never the preview's.
    shape: tuple[tuple[str, str], ...] | None = None
    #: A ``429`` / ``503``'s ``Retry-After``, or a site's crawl delay, as a delay in ms
    #: (0…:data:`MAXIMUM_RETRY_AFTER_MS`) to pause the host by; on a preview the host's budget deferred,
    #: the wait. In :meth:`to_json` when there is one.
    retry_after_ms: int | None = None
    #: The requests this read made, the poller's to charge the host's budget; off :meth:`to_json` too.
    host_reads: int = 1

    @property
    def status(self) -> str:
        return "available" if self.value is not None else "unavailable"

    def to_json(self) -> dict[str, Any]:
        wait = {} if self.retry_after_ms is None else {"retry_after_ms": self.retry_after_ms}
        return {"status": self.status, "number": self.value, "reason": self.reason.value,
                "http_status": self.http_status, **wait}


#: The longest validator kept; a longer ``ETag`` / ``Last-Modified`` is not sent back.
MAXIMUM_VALIDATOR_BYTES = 256


@dataclass(slots=True)
class Validators:
    """One feed's conditional-read validators, held in memory by its poller (never stored),
    with ``answer`` — the read the source made of the document they name. Set together, so
    a ``304`` against them can only mean that read; a failed read in between moves neither."""

    etag: str | None = None
    last_modified: str | None = None
    answer: ReadResult | None = None
    #: The site's robots rules (``http_html``), kept with the rest of what this feed remembers.
    robots: Robots | None = None

    def request_headers(self) -> dict[str, str]:
        sent = {"If-None-Match": self.etag, "If-Modified-Since": self.last_modified}
        return {name: value for name, value in sent.items() if value is not None}

    def remember(self, headers: Any) -> None:
        self.etag, self.last_modified = _validator(headers.get("etag")), _validator(headers.get("last-modified"))
        self.answer = None


def _validator(value: str | None) -> str | None:
    if value is None or not value.isascii() or not value.isprintable() or len(value) > MAXIMUM_VALIDATOR_BYTES:
        return None
    return value


def unavailable(reason: ReadReason, http_status: int | None = None) -> ReadResult:
    return ReadResult(value=None, reason=reason, http_status=http_status)


def replayed(failed: ReadResult, validators: Validators | None) -> ReadResult:
    """A ``304``: the document is the one the validators name, so its read answers again —
    a value under ``not_modified``, a failed selection under its own reason (its skeleton kept)."""

    answer = None if validators is None else validators.answer
    if failed.reason is not ReadReason.NOT_MODIFIED or answer is None:
        return failed
    reason = ReadReason.NOT_MODIFIED if answer.value is not None else answer.reason
    return replace(answer, reason=reason, http_status=failed.http_status)


@dataclass(frozen=True, slots=True)
class Fetched:
    """A 2xx answer. ``cut`` is True when the body went on past :data:`MAXIMUM_BODY_BYTES`."""

    body: bytes
    cut: bool
    http_status: int
    headers: Any


class _Deadline:
    """Ends one read at :data:`TOTAL_SECONDS`, whatever step it is in, by shutting its connection down.

    httpx limits each step only. The connection is held as a duplicate handle taken when it opens, so
    the end also reaches a TLS handshake or a header that arrives a byte at a time."""

    def __init__(self) -> None:
        self.expired = False
        self._connection: socket.socket | None = None
        self._timer = threading.Timer(TOTAL_SECONDS, self._expire)
        self._timer.daemon = True

    def __enter__(self) -> _Deadline:
        self._timer.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._timer.cancel()
        if self._connection is not None:
            self._connection.close()

    def trace(self, event: str, info: dict[str, Any]) -> None:
        """httpx's ``trace`` request extension: takes the connection as it opens."""

        if event != "connection.connect_tcp.complete":
            return
        opened = info["return_value"].get_extra_info("socket")
        if opened is not None:
            self._connection = opened.dup()
            if self.expired:
                self._shut()

    def _expire(self) -> None:
        self.expired = True
        self._shut()

    def _shut(self) -> None:
        try:
            if self._connection is not None:
                self._connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # already closed: the read is over


def fetch_json(url: str, *, headers: dict[str, str], params: dict[str, str] | None = None,
               reach: Reach, client: Any = None, validators: Validators | None = None) -> tuple[Any, ReadResult | None]:
    """``(document, None)`` on a 2xx JSON body, else ``(None, the failed read)``.

    With ``validators``: they are sent, a ``304`` answers ``not_modified``, and a 2xx JSON
    body replaces them with the response's own."""

    answer, failed = fetch(url, headers=headers, params=params, reach=reach, client=client,
                           validators=validators)
    if answer is None:
        return None, failed
    try:
        document = json.loads(answer.body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, unavailable(ReadReason.NOT_JSON, answer.http_status)
    if validators is not None:
        validators.remember(answer.headers)
    return document, None


def _addresses(url: str) -> list[Any]:
    """What the site's name resolves to; nothing when it does not."""

    _scheme, host, port = address_parts(url)
    try:
        return [ipaddress.ip_address(row[4][0].partition("%")[0]) for row in guarded_lookup(host, port)]
    except (OSError, ValueError):
        return []


def _public(url: str) -> bool:
    """Every address of the site is public, judged without this installation's own exceptions."""

    found = _addresses(url)
    return bool(found) and all(address.is_global and not address_is_private(address) for address in found)


def _refused_address(url: str) -> ReadReason:
    """Why an address was refused, in the word that tells a person what to change."""

    if any(address in STAND_IN_ADDRESSES for address in _addresses(url)):
        return ReadReason.STAND_IN_ADDRESS_REFUSED
    return ReadReason.PRIVATE_ADDRESS_REFUSED


def _sendable(url: str, *, reach: Reach) -> tuple[Any, ReadReason | None]:
    """The address as it will be sent to, or why nothing may be sent there."""

    import httpx

    # A credential and DNS classification are bound to the manifest origin.
    # Refuse disagreement with the HTTP transport before sending any headers.
    try:
        target = httpx.URL(url)
        scheme, host, port = address_parts(url)
    except (ValueError, httpx.InvalidURL):
        return None, ReadReason.NETWORK
    if (target.scheme != scheme or host not in (target.host, target.raw_host.decode("ascii"))
            or target.userinfo or (target.port is not None and target.port != port)):
        return None, ReadReason.NETWORK
    if reach is not Reach.PRIVATE and not (is_safe_url(url) and (reach is Reach.GUARDED or _public(url))):
        return None, _refused_address(url)
    return target, None


def _unread(response: Any, *, conditional: bool) -> ReadResult | None:
    """The failed read an answer's status or compression makes, or None when its body may be read."""

    status = response.status_code
    if conditional and status == 304:
        return unavailable(ReadReason.NOT_MODIFIED, 304)
    if response.headers.get("cf-mitigated", "").strip().lower() == "challenge":
        return unavailable(ReadReason.CAPTCHA, status)
    if 300 <= status < 400:
        return unavailable(ReadReason.REDIRECT_REFUSED, status)
    if not 200 <= status < 300:
        failed = unavailable(ReadReason.HTTP_STATUS, status)
        seconds = parse_retry_after_seconds(response.headers)
        if status in RETRY_AFTER_STATUSES and seconds is not None:
            failed = replace(failed, retry_after_ms=min(int(seconds * 1000), MAXIMUM_RETRY_AFTER_MS))
        return failed
    if response.headers.get("content-encoding", "identity").strip().lower() not in ("", "identity", *ENCODINGS):
        return unavailable(ReadReason.SOURCE_FAILED, status)
    return None


def _in_pieces(stream: Any) -> Any:
    """``stream``'s bytes as they came, :data:`UNFOLD_BYTES` at a time: httpx unpacks each piece whole, and
    one network read is 64 KiB."""

    import httpx

    class Pieces(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            for chunk in stream:
                for start in range(0, len(chunk), UNFOLD_BYTES):
                    yield chunk[start:start + UNFOLD_BYTES]

        def close(self) -> None:
            stream.close()

    return Pieces()


def _body(response: Any) -> Fetched:
    response.stream = _in_pieces(response.stream)
    body = bytearray()
    for chunk in response.iter_bytes():
        body += chunk
        if len(body) > MAXIMUM_BODY_BYTES:
            break
    return Fetched(body=bytes(body[:MAXIMUM_BODY_BYTES]), cut=len(body) > MAXIMUM_BODY_BYTES,
                   http_status=response.status_code, headers=response.headers)


def fetch(url: str, *, headers: dict[str, str], params: dict[str, str] | None = None, reach: Reach,
          client: Any = None, validators: Validators | None = None,
          keep_start: bool = False) -> tuple[Fetched | None, ReadResult | None]:
    """``(answer, None)`` on a 2xx, else ``(None, the failed read)``: the one request every source makes.

    ``validators`` are sent; the caller remembers the answer's own once it has read the body. A body
    over the limit is ``too_large``, or with ``keep_start`` its first :data:`MAXIMUM_BODY_BYTES`."""

    import httpx

    target, refused = _sendable(url, reach=reach)
    if refused is not None:
        return None, unavailable(refused)
    owned = client is None
    if owned:
        limits = {"timeout": TIMEOUT_SECONDS, "follow_redirects": False}
        client = (httpx.Client(**limits) if reach is Reach.PRIVATE
                  else create_ssrf_safe_client(public_only=reach is Reach.PUBLIC_ONLY, **limits))
    conditional = {} if validators is None else validators.request_headers()
    sent = {**headers, **conditional, "User-Agent": USER_AGENT, "Accept-Encoding": ", ".join(ENCODINGS)}
    deadline = _Deadline()
    try:
        with deadline, client.stream("GET", target, headers=sent, params=params, follow_redirects=False,
                                     extensions={"trace": deadline.trace}) as response:
            failed = _unread(response, conditional=bool(conditional))
            answer = _body(response) if failed is None else None
    except SSRFConnectionBlocked:
        return None, unavailable(_refused_address(url))
    except httpx.TimeoutException:
        return None, unavailable(ReadReason.TIMEOUT)
    except httpx.HTTPError:
        return None, unavailable(ReadReason.TIMEOUT if deadline.expired else ReadReason.NETWORK)
    finally:
        if owned:
            client.close()
    if deadline.expired:  # a body with no stated length ends quietly when the connection does
        return None, unavailable(ReadReason.TIMEOUT)
    if answer is not None and answer.cut and not keep_start:
        return None, unavailable(ReadReason.TOO_LARGE, answer.http_status)
    return answer, failed
