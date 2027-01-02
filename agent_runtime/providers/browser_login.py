"""Machine sign-in over Hermes's canonical account flows; no second OAuth engine.

A serve (and a sign-in child) never opens a browser on its own machine, for any provider: the client that
asked for the sign-in shows the link. :func:`never_open_a_browser_here` registers :class:`_SignInBrowser` as the
process's preferred ``webbrowser`` controller (the stdlib registry, public Python); its ``open`` launches
nothing and hands the URL to the running sign-in. Upstream's flows run unchanged: the drivers that take
``open_browser=False`` say so, and Anthropic's login, which prints its link and reads ``input()``, has its
terminal routed by context (:data:`_SIGN_IN`): the process streams are routed once
(:func:`_ensure_context_streams`), and only the running sign-in's prints, pasted line and browser call reach it,
so no upstream module attribute is ever replaced (row
``RT-PKG-ETERNIAS-ANTHROPIC-SIGN-IN-RUNS-WITHOUT-SWAPPING-UPSTREAMS-NAMES``).
"""

from __future__ import annotations

__layer__ = "stores"

from contextlib import AbstractContextManager, contextmanager, redirect_stderr, redirect_stdout
from contextvars import ContextVar
import io
import json
import logging
import re
import sys
import webbrowser
from types import SimpleNamespace
from typing import Callable, Iterator

logger = logging.getLogger(__name__)


def _persist(provider_id: str, state: dict) -> None:
    """Save a fresh login to the selected store without changing inference selection."""
    from agent_runtime.upstream_doors import auth_persist_provider_state
    auth_persist_provider_state(provider_id, state, set_active=False)


def _codex(verify: Callable[[str, str], None], flow: str, expiry=None) -> None:
    """Connect an account in the selected store without choosing an inference route."""
    from agent_runtime import upstream_doors as doors
    state = (doors.codex_browser_login(open_browser=False, on_verification=verify, on_expiry=expiry)
             if flow == "browser" else doors.codex_device_code_login(on_verification=verify, on_expiry=expiry))
    doors.codex_save_tokens(state["tokens"], last_refresh=state["last_refresh"], set_active=False)


def _xai(verify: Callable[[str, str], None], flow: str, expiry=None) -> None:
    """A fresh grant belongs to this profile, never the account it previously borrowed."""
    from agent_runtime.upstream_doors import xai_device_code_login
    state = xai_device_code_login(open_browser=False, on_verification=verify, on_expiry=expiry)
    _persist("xai-oauth", {**state, "auth_mode": "oauth_device_code"})


def _minimax(verify: Callable[[str, str], None], flow: str, expiry=None) -> None:
    """Connect without changing the selected provider or model."""
    from agent_runtime.upstream_doors import minimax_oauth_login
    state = minimax_oauth_login(open_browser=False, on_verification=verify, persist=False, on_expiry=expiry)
    _persist("minimax-oauth", state)


def _nous(verify: Callable[[str, str], None], flow: str, expiry=None) -> None:
    """Preserve free-tier connectors, or connect a fresh account to this profile."""
    from hermes_cli import anon_auth
    from agent_runtime import upstream_doors as doors

    current = anon_auth.current_nous_state()
    if current and anon_auth.is_guest_state(current):
        for state in anon_auth.run_sign_in():
            if isinstance(state, anon_auth.Code):
                verify(state.link, state.code)
            if state.terminal:
                if not state.ok:
                    raise RuntimeError("Nous sign-in did not finish")
                return
        raise RuntimeError("Nous sign-in ended without confirmation")
    state = doors.nous_device_code_login(open_browser=False, on_verification=verify, on_expiry=expiry)
    _persist("nous", state)
    doors.nous_sync_pool_from_auth_store()


#: Anthropic's PKCE page shows the operator a ``code#state`` string to paste back.
_ANTHROPIC_AUTHORIZE_URL = re.compile(r"https://claude\.ai/oauth/authorize\?\S+")


class _SignInStepFailed(RuntimeError):
    """A driver step that failed with a closed wire code (``run_browser_login`` reads ``.code``)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _paste_refusal(line: str, expected_state: str) -> str | None:
    """Why a pasted Anthropic line cannot be the code for this link, or None when it can.

    The state is split exactly as upstream's ``run_hermes_oauth_login_pure`` splits it, so a
    line this passes is one upstream's CSRF guard passes too, and a line it refuses is one
    upstream would have ended the whole sign-in on.
    """
    if not line:
        return "code_empty"
    parts = line.split("#")
    return None if (parts[1] if len(parts) > 1 else "") == expected_state else "code_mismatch"


# Deferred FH-UPSTREAM-PR-ANTHROPIC-OAUTH-LOGIN-TAKES-LINK-AND-CODE-CALLBACKS: once upstream's Anthropic sign-in takes
# open_browser / on_verification like Codex, xAI and MiniMax, this link catching and the print/input routing it needs
# can be deleted.
class _AnthropicTerminal:
    """One Anthropic sign-in's terminal: the link it shows goes to ``verify`` once, the pasted line comes from the
    sign-in's reader (the command's stdin, or the serve's in-process queue ``runtime.provider.signin.complete``
    writes)."""

    def __init__(self, verify: Callable[[str, str], None]) -> None:
        self._verify = verify
        self.link: str | None = None
        self.handed = False

    def show_link(self, url: str) -> None:
        if self.link is None:
            self.link = url
            # MUTATION: drop this call and test_a_sign_in_hands_the_link_and_completes_with_the_pasted_code reddens.
            self._verify(url, "")

    def printed(self, text: str) -> None:
        """Upstream prints the authorize link before it asks the browser; either reaches :meth:`show_link`."""
        for match in _ANTHROPIC_AUTHORIZE_URL.finditer(text):
            self.show_link(match.group(0))

    def read_line(self) -> str:
        """The next pasted line whose ``#state`` is the shown link's; ``""`` (EOF) when the paste ends.

        A pasted line that is empty or whose ``#state`` is not the shown link's would end upstream's whole
        sign-in; it is refused here instead (a ``code_rejected`` event with ``code_empty`` / ``code_mismatch``)
        and the next pasted line is read.
        """
        from urllib.parse import parse_qs, urlsplit

        if self.link is None:
            raise RuntimeError("anthropic_authorize_url_missing")
        expected = parse_qs(urlsplit(self.link).query).get("state", [""])[0]
        while True:
            raw = _read_pasted_line()
            if not raw:
                return ""
            line = raw.strip()
            refusal = _paste_refusal(line, expected)
            if refusal is None:
                self.handed = True
                return line + "\n"
            _emit_event({"event": "code_rejected", "code": refusal})


def _anthropic(verify: Callable[[str, str], None], flow: str, expiry=None) -> None:
    """Upstream's own ``hermes auth add anthropic --type oauth``, its terminal routed to this sign-in.

    PKCE, the state check, the exchange and the pool write stay upstream's. A matching code upstream then
    cannot exchange ends as ``exchange_failed``, not ``login_failed``: past the state check upstream returns no
    credentials only when the exchange failed or answered no access token.
    """
    from hermes_cli.auth_commands import auth_add_command

    terminal = _AnthropicTerminal(verify)
    _ensure_context_streams()
    bound = _SIGN_IN.set(terminal)
    try:
        auth_add_command(SimpleNamespace(provider="anthropic", auth_type="oauth", label=None, priority=None))
    except SystemExit:
        if terminal.handed:
            raise _SignInStepFailed("exchange_failed") from None
        raise
    finally:
        _SIGN_IN.reset(bound)


#: The running Anthropic sign-in's terminal, for this context only.
_SIGN_IN: ContextVar[_AnthropicTerminal | None] = ContextVar("provider_login_terminal", default=None)


_DRIVERS = {"openai-codex": _codex, "xai-oauth": _xai, "minimax-oauth": _minimax, "nous": _nous,
            "anthropic": _anthropic}


def supports_browser_login(provider: str) -> bool:
    return provider in _DRIVERS


def browser_login_methods(provider: str) -> list[str]:
    if provider == "openai-codex":
        return ["browser", "device_code"]
    if provider == "anthropic":
        return ["paste_code"]
    return ["device_code"] if supports_browser_login(provider) else []


def default_login_method(provider: str) -> str:
    """``device_code`` where offered, else the provider's only method."""
    methods = browser_login_methods(provider)
    return "device_code" if "device_code" in methods or not methods else methods[0]


class _Discard(io.TextIOBase):
    """Do not retain printed token-bearing exceptions, even in a memory buffer."""
    def write(self, value: str) -> int:
        return len(value)

    def flush(self) -> None:
        pass


#: Where a paste-code driver reads the pasted line; unset, this child's stdin.
_READ_LINE: ContextVar[Callable[[], str] | None] = ContextVar("provider_login_read_line", default=None)


def _read_pasted_line() -> str:
    reader = _READ_LINE.get()
    if reader is not None:
        return reader()
    stdin = sys.stdin
    return (stdin.target if isinstance(stdin, _ContextStdin) else stdin).readline()


#: The running sign-in's event sink, for a driver event that is not its terminal one.
_EMIT: ContextVar[Callable[[dict], None] | None] = ContextVar("provider_login_emit", default=None)


def _emit_event(event: dict) -> None:
    sink = _EMIT.get()
    if sink is not None:
        sink(event)


@contextmanager
def _process_quiet() -> Iterator[None]:
    """The sign-in child owns its process: silence all of its output and logging."""
    previous_logging = logging.root.manager.disable
    try:
        # Canonical CLI helpers retain their terminal UX. It is not this wire protocol.
        logging.disable(logging.CRITICAL)
        with redirect_stdout(_Discard()), redirect_stderr(_Discard()):
            yield
    finally:
        logging.disable(previous_logging)


#: True inside :func:`quiet_current_thread`: this context's prints and root-handled records vanish.
_QUIET: ContextVar[bool] = ContextVar("provider_login_quiet", default=False)


class _QuietContextStream(io.TextIOBase):
    """``sys.stdout``/``sys.stderr`` stand-in: a running sign-in sees its own context's writes, a quiet context's
    writes vanish, others pass."""

    def __init__(self, target) -> None:
        self.target = target

    def write(self, value: str) -> int:
        if (terminal := _SIGN_IN.get()) is not None:
            terminal.printed(value)
        return len(value) if _QUIET.get() else self.target.write(value)

    def fileno(self) -> int:
        if _SIGN_IN.get() is not None:
            raise io.UnsupportedOperation("a sign-in's terminal has no descriptor")
        return self.target.fileno()

    def flush(self) -> None:
        if not _QUIET.get():
            self.target.flush()

    def __getattr__(self, name: str):
        return getattr(self.target, name)


class _QuietContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _QUIET.get()


_QUIET_FILTER = _QuietContextFilter()


class _ContextStdin(io.TextIOBase):
    """``sys.stdin`` stand-in: a running sign-in reads its own pasted line, everyone else the real stdin.

    No descriptor inside a sign-in, so ``input()`` takes its ``readline`` path rather than the terminal's.
    """

    def __init__(self, target) -> None:
        self.target = target

    def readable(self) -> bool:
        return True

    def readline(self, *args) -> str:
        terminal = _SIGN_IN.get()
        return terminal.read_line() if terminal is not None else self.target.readline(*args)

    def fileno(self) -> int:
        if _SIGN_IN.get() is not None:
            raise io.UnsupportedOperation("a sign-in's terminal has no descriptor")
        return self.target.fileno()

    def __getattr__(self, name: str):
        return getattr(self.target, name)


def _ensure_context_streams() -> None:
    """The quiet routes plus the context stdin; idempotent, installed once and left in place."""
    _ensure_quiet_routes()
    if not isinstance(sys.stdin, _ContextStdin):
        sys.stdin = _ContextStdin(sys.stdin)


def _ensure_quiet_routes() -> None:
    """Route the process streams and root handlers through the quiet check; idempotent.

    Installed once and left in place: a non-quiet context's writes and records pass
    unchanged, so there is no per-sign-in swap and nothing to restore. A stream or root
    handler something else installs later is wrapped the next time a sign-in goes quiet.
    """
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if not isinstance(stream, _QuietContextStream):
            setattr(sys, name, _QuietContextStream(stream))
    for handler in logging.root.handlers:
        handler.addFilter(_QUIET_FILTER)


@contextmanager
def quiet_current_thread() -> Iterator[None]:
    """:func:`_process_quiet` for a sign-in that shares its process (no subprocess allowed).

    Only THIS context's prints and root-handled log records are dropped, so the host keeps
    its own output while a driver's token-bearing prints and errors still die unseen. A
    thread the driver itself starts is not covered — the drivers print from the calling
    thread, and the wire (the ``emit`` callback) never carries their output either way.
    """
    _ensure_quiet_routes()
    token = _QUIET.set(True)
    try:
        yield
    finally:
        _QUIET.reset(token)


#: The name :class:`_SignInBrowser` is registered under; not a console browser's name, so upstream's
#: ``_can_open_graphical_browser`` asks it (and it opens nothing).
SIGN_IN_BROWSER = "hermes-sign-in"


# Hands Anthropic's link to its sign-in until FH-UPSTREAM-PR-ANTHROPIC-OAUTH-LOGIN-TAKES-LINK-AND-CODE-CALLBACKS lands
# (upstream's Anthropic sign-in taking open_browser / on_verification); the no-launch policy itself stays.
class _SignInBrowser(webbrowser.BaseBrowser):
    """The process's preferred browser: launches nothing; inside a sign-in it hands the URL to that sign-in."""

    def __init__(self) -> None:
        super().__init__(SIGN_IN_BROWSER)
        self._told = False

    def open(self, url: str, new: int = 0, autoraise: bool = True) -> bool:
        if (terminal := _SIGN_IN.get()) is not None:
            terminal.show_link(url)
        elif not self._told:
            self._told = True
            logger.info("a browser open was asked outside a sign-in; this process opens none")
        # True ends webbrowser.open's walk here: no browser after this one in the list is ever tried.
        return True


def never_open_a_browser_here() -> None:
    """Make :class:`_SignInBrowser` this process's preferred browser; idempotent.

    Called at the serve's entry and the sign-in child's: a process that signs in for a client never opens a
    browser on its own machine. ``register(preferred=True)`` puts it ahead of every other entry, and it ends every
    open. So the standard browsers, which ``register`` would list first, are never asked here, and looking for them
    in every folder of PATH costs a start on Windows about 7,000 looks: the list begins empty.
    """
    if getattr(webbrowser, "_tryorder", ()) is None:
        webbrowser._tryorder = []
    if SIGN_IN_BROWSER in getattr(webbrowser, "_browsers", ()):
        return
    # MUTATION: skip this register and test_a_browser_open_during_a_sign_in_launches_nothing reddens.
    webbrowser.register(SIGN_IN_BROWSER, None, _SignInBrowser(), preferred=True)


def run_browser_login(
    provider: str, *, home: str, flow: str | None, emit: Callable[[dict], None],
    read_line: Callable[[], str] | None = None,
    quiet: Callable[[], AbstractContextManager[None]] = _process_quiet,
) -> int:
    """One sign-in, one selected home, one terminal event through ``emit``.

    The sign-in child (:func:`browser_login_command`) binds ``emit`` to its stdout
    and reads a pasted code from its stdin; an in-process runner binds both to
    queues and ``quiet`` to :func:`quiet_current_thread`. The drivers are the same.
    """
    def send(event: dict) -> None:
        emit({**event, "home": home})

    def verify(url: str, code: str) -> None:
        send({"event": "code", "verification_uri": url, "user_code": code})
        send({"event": "pending"})

    def expiry(started_at: float, expires_at: float) -> None:
        send({"event": "expiry", "provider_started_at": started_at, "provider_expires_at": expires_at})

    methods = browser_login_methods(provider)
    chosen = flow or default_login_method(provider)
    if chosen not in methods:
        send({"event": "error", "ok": False, "code": "unsupported_flow"})
        return 1
    reader = _READ_LINE.set(read_line)
    sink = _EMIT.set(send)
    try:
        with quiet():
            _DRIVERS[provider](verify, chosen, expiry)
    except (Exception, SystemExit, KeyboardInterrupt) as error:
        # Never serialize the exception message, response body, or token payload.
        codes = {"codex_browser_port_busy": "browser_busy",
                 "codex_browser_callback_timeout": "expired",
                 "codex_browser_auth_denied": "denied", "access_denied": "denied",
                 "expired_token": "expired", "exchange_failed": "exchange_failed"}
        code = "cancelled" if isinstance(error, KeyboardInterrupt) else codes.get(getattr(error, "code", None), "login_failed")
        send({"event": "error", "ok": False, "code": code, "reason": "Sign-in did not finish."})
        return 1
    finally:
        _EMIT.reset(sink)
        _READ_LINE.reset(reader)
    send({"event": "done", "ok": True})
    return 0


def browser_login_command(provider: str, *, home: str, flow: str | None = None) -> int:
    """One owned child, one selected home, one terminal NDJSON event."""
    output = sys.stdout
    never_open_a_browser_here()

    def emit(event: dict) -> None:
        output.write(json.dumps(event) + "\n")
        output.flush()

    return run_browser_login(provider, home=home, flow=flow, emit=emit)
