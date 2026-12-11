"""Which connection a provider warm-up opens: one actor's client, URL and identity, typed.

The pre-connect (``preconnect``), its keep-warm chain (``keep_warm``) and the idle keeper
(``idle_connection``) all send credential-free ``HEAD`` requests on the connection an actor's
turn rides. This module resolves that connection once into a :class:`ConnectionTarget` and
opens connections on it (:func:`open_connections`); the three jobs share nothing else.

The request carries the actor's IDENTITY headers (``User-Agent``, ``originator`` --
:data:`IDENTITY_HEADERS`) and nothing else: a bare ``HEAD`` is what the edge in front of
``chatgpt.com`` challenges (``403`` with ``cf-mitigated: challenge`` and ``Connection: close``,
probed 2026-10-05), while with the identity the origin answers ``404 Connection: keep-alive`` and
the connection stays pooled. The SDK and the SDK-free client both add auth per request, never on
the ``httpx.Client``, so nothing here carries a credential.

h-conn-pool: the request goes through the client the TURN checks out, not the actor's primary
client. A codex / chat-completions turn sends on the per-request client
``agent._create_request_openai_client`` caches (an anthropic turn on
``_create_request_anthropic_client``'s); the target builds that client and leaves it cached
(released with a reuse reason), so the connection it warms sits in the pool of the very
``httpx.Client`` the turn's request rides. A loopback provider is never a target: a local router
has no handshake worth moving.
"""

from __future__ import annotations

import contextlib
import ipaddress
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

__layer__ = "policy"

logger = logging.getLogger(__name__)

#: The only headers copied from the actor's client: who is calling, never on whose account.
#: Lower-case names; matched case-insensitively.
IDENTITY_HEADERS = ("user-agent", "originator")

PRECONNECT_TIMEOUT_SECONDS = 3.0

STATUS_NO_CLIENT = "no_client"
STATUS_NO_URL = "no_base_url"
STATUS_LOOPBACK = "skipped_loopback"
STATUS_FAILED = "failed"
STATUS_NO_TARGET = "no_target"

#: API modes whose turn sends on ``agent._create_request_openai_client``'s cached client.
REQUEST_CLIENT_API_MODES = frozenset({"codex_responses", "chat_completions"})

#: The API mode whose turn sends on ``agent._create_request_anthropic_client``'s cached client.
ANTHROPIC_API_MODE = "anthropic_messages"

#: api mode -> the actor's (create, release) request-client method names.
_REQUEST_CLIENT_METHODS = {
    **{mode: ("_create_request_openai_client", "_close_request_openai_client") for mode in REQUEST_CLIENT_API_MODES},
    ANTHROPIC_API_MODE: ("_create_request_anthropic_client", "_close_request_anthropic_client"),
}


@dataclass(frozen=True)
class ConnectionTarget:
    """The pooled client a turn's request rides, the URL it sends to, and the identity it sends."""

    http: Any
    url: str
    host: str
    headers: tuple[tuple[str, str], ...]

    @property
    def closed(self) -> bool:
        return bool(getattr(self.http, "is_closed", False))


@dataclass(frozen=True)
class Address:
    """A provider URL and identity, held past the actor that had them (the process-pool keeper)."""

    url: str
    host: str
    headers: tuple[tuple[str, str], ...]


def _turn_client(agent: Any) -> Any:
    """The provider client the turn's request will go through; the primary ``agent.client`` on any failure."""

    names = _REQUEST_CLIENT_METHODS.get(str(getattr(agent, "api_mode", "") or ""))
    create, release = (getattr(agent, name, None) for name in names) if names else (None, None)
    if callable(create) and callable(release):
        try:
            from agent_runtime.transport_phase_trace import preconnect_checkout

            with preconnect_checkout():  # not a turn: no client_built, no receipt
                client = create(reason="prewarm_preconnect")
            release(client, reason="request_complete")
            return client
        except Exception:
            logger.debug("prewarm pre-connect could not check out the request client", exc_info=True)
    return getattr(agent, "client", None)


def _http_client(agent: Any) -> Any:
    """The ``httpx.Client`` under the turn's provider client, or None.

    ``openai.OpenAI._client`` and ``SdkFreeClient._client`` are both the client the turn's
    request goes through.
    """

    try:
        import httpx
    except Exception:
        return None
    http = getattr(_turn_client(agent), "_client", None)
    return http if isinstance(http, httpx.Client) else None


def _base_url(agent: Any) -> str:
    url = str(getattr(agent, "base_url", "") or "").strip()
    if not url:
        url = str(getattr(getattr(agent, "client", None), "base_url", "") or "").strip()
    return url


def _identity_headers(agent: Any) -> tuple[tuple[str, str], ...]:
    """The actor client's :data:`IDENTITY_HEADERS`, from the first source that has them.

    ``agent._client_kwargs["default_headers"]`` is what every client of the actor is built from;
    the SDK's ``_custom_headers`` / the SDK-free ``_default_headers`` and the SDK's ``user_agent``
    cover an actor built some other way.
    """

    client = getattr(agent, "client", None)
    kwargs = getattr(agent, "_client_kwargs", None)
    sources = (
        kwargs.get("default_headers") if isinstance(kwargs, dict) else None,
        getattr(client, "_custom_headers", None),
        getattr(client, "_default_headers", None),
        {"user-agent": getattr(client, "user_agent", None)},
    )
    headers: dict[str, str] = {}
    for source in sources:
        for name, value in (source.items() if isinstance(source, dict) else ()):
            key = str(name).lower()
            if key in IDENTITY_HEADERS and key not in headers and isinstance(value, str) and value:
                headers[key] = value
    return tuple(headers.items())


def _is_loopback(host: str) -> bool:
    if host in ("localhost", "") or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def address_of(agent: Any) -> Address | str:
    """``agent``'s provider URL and identity, or the status saying why there is none to warm."""

    url = _base_url(agent)
    host = (urlsplit(url).hostname or "").lower()
    if not url or not host:
        return STATUS_NO_URL
    if _is_loopback(host):
        return STATUS_LOOPBACK
    return Address(url, host, _identity_headers(agent))


def resolve(agent: Any) -> ConnectionTarget | str:
    """The connection ``agent``'s turn rides, or the ``STATUS_*`` saying why there is none."""

    http = _http_client(agent)
    if http is None:
        return STATUS_NO_CLIENT
    address = address_of(agent)
    if isinstance(address, str):
        return address
    return ConnectionTarget(http, address.url, address.host, address.headers)


def open_connections(target: ConnectionTarget, count: int) -> tuple[str, int]:
    """``count`` ``HEAD`` requests on ``target``, each held open until all are answered.

    A held response keeps its connection checked out, so each ``HEAD`` takes a connection of its
    own (an idle one first, then a new one). Returns the first status and how many connections
    the server left open.
    """

    statuses: list[str] = []
    kept = 0
    headers = dict(target.headers)
    with contextlib.ExitStack() as held:
        for _ in range(count):
            response = held.enter_context(
                target.http.stream("HEAD", target.url, headers=headers, timeout=PRECONNECT_TIMEOUT_SECONDS)
            )
            # Drain the (empty) body through the raw stream: h11 reaches DONE so the close below
            # returns the connection to the pool, while ``read()`` would close -- and free -- it
            # before the next ``HEAD`` is sent.
            for _ in response.stream:
                pass
            statuses.append(str(response.status_code))
            kept += int(str(response.headers.get("connection", "")).strip().lower() != "close")
    return statuses[0], kept


def head_once(target: ConnectionTarget, receipt: str) -> str:
    """ONE ``HEAD`` on ``target``, logged under ``receipt``; the status (fail-open)."""

    import time

    started = time.perf_counter()
    try:
        status, kept = open_connections(target, 1)
    except Exception:
        logger.debug("keep-warm failed for %s", target.host, exc_info=True)
        status, kept = STATUS_FAILED, 0
    logger.info(receipt, target.host, status, kept, max(0, int((time.perf_counter() - started) * 1000)))
    return status


__all__ = [
    "ANTHROPIC_API_MODE",
    "IDENTITY_HEADERS",
    "PRECONNECT_TIMEOUT_SECONDS",
    "REQUEST_CLIENT_API_MODES",
    "STATUS_FAILED",
    "STATUS_LOOPBACK",
    "STATUS_NO_CLIENT",
    "STATUS_NO_TARGET",
    "STATUS_NO_URL",
    "Address",
    "ConnectionTarget",
    "address_of",
    "head_once",
    "open_connections",
    "resolve",
]
