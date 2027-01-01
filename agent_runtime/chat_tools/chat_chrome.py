"""One chat's own Chrome: started when a person asks for it, reached by that chat's own turns and by nothing else.

The address is kept in this process's memory for the chat it was started for, never in a setting or the environment.
A page tool asks upstream for the address it drives (``browser.session_cdp.get_cdp_override_raw``); one set by hand is
answered first and never replaced, and only then does a turn of a connected chat get its own. Whose turn it is comes
from the turn's binding (``vocabulary.current_turn_origin``), which a helper, a review and a side question of the turn
copy: each marks itself, and is refused by its mark. No binding, no address.

The process that runs the chats starts, holds and stops the Chrome (upstream's launcher: a free port the Chrome picks,
a folder made for it and deleted with it). The serve, which lists a chat's tools, only knows that one runs, by its
process, and never its address.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import functools
import logging
import platform
import threading
from typing import Any

from agent_runtime.chat_tools.browser_to_open import BROWSER_TOOL, ask_for_a_browser_to_open
from agent_runtime.chat_tools.tool_needs import has_the_browser_program
from agent_runtime.vocabulary import current_turn_origin, register_process_state

__layer__ = "stores"
__all__ = ["CANNOT_CONNECT", "CAN_CONNECT", "CONNECTED", "chrome_connect_rpc", "chrome_facts", "chrome_scope",
           "hide_chrome_address", "note_chats_chrome", "refused_chrome", "shown_chat"]

logger = logging.getLogger(__name__)

CONNECTED, CAN_CONNECT, CANNOT_CONNECT = "connected", "can_connect", "cannot_connect"
_TEXTS = {
    None: "Connect Chrome for this chat to use this tool.",
    CONNECTED: "Chrome is connected to this chat.",
    "chrome_did_not_start": "Chrome did not start. Try again.",
    "chrome_not_installed": "Install Chrome, Edge, Brave or Chromium on this computer first.",
    "address_set_by_hand": "This agent already uses the Chrome address in browser.cdp_url or BROWSER_CDP_URL.",
    "chrome_flags_set_by_hand": "browser.chromium_args sets Chrome's port or profile folder. Remove that first.",
    "browser_tools_missing": "Hermes' browser tools are not installed on this computer.",
    "chat_in_a_discussion": "Chrome cannot be connected to a chat inside a discussion.",
    "only_on_this_computer": "Connect Chrome on the computer this agent runs on.",
}
_KEY = "chat-chrome:"
_START_WITHIN_SECONDS = 20
_LOOK_EVERY_SECONDS = 3.0
_LOOKS_PER_CHAT_READ = 5
#: What a turn's own agent writes as; a review, a side question and every other copy of it name themselves.
_THE_TURNS_OWN = frozenset({"assistant_tool", "foreground"})
#: The chat whose tools are being listed; its turn is not running here.
_SHOWN: ContextVar[str] = ContextVar("eternia_chat_whose_tools_are_shown", default="")


@dataclass
class _ChatChrome:
    pid: int
    started: float
    home: str = ""
    address: str = ""  # empty where the Chrome is only known of
    persona_id: str = ""
    watch: Any = None
    looks: int = 0
    calls: list[dict] = field(default_factory=list)  # the environments its harness was called with


class _Chromes:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.of_chat: dict[str, _ChatChrome] = {}
        self.hidden: dict[str, set[str]] = defaultdict(set)
        self.turns: dict[str, threading.Lock] = defaultdict(threading.Lock)


_CHROMES = _Chromes()
register_process_state(__name__, _CHROMES.reset, holds=("_CHROMES",))


def _runs(chrome: _ChatChrome) -> bool:
    import psutil

    try:
        process = psutil.Process(chrome.pid)
        return process.create_time() == chrome.started and process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _chat_of_this_call() -> str:
    """The chat whose own agent is acting here, or none."""
    from agent.delegation_context import is_delegated_child_context
    from tools.skill_provenance import get_current_write_origin

    # MUTATION: drop either and test_nothing_a_connected_chats_turn_starts_reaches_its_chrome reaches it.
    if is_delegated_child_context() or get_current_write_origin() not in _THE_TURNS_OWN:
        return ""
    return (current_turn_origin() or {}).get("chat_session_id", "")


def _own() -> _ChatChrome | None:
    from hermes_constants import hermes_home_key

    chrome = _CHROMES.of_chat.get(_chat_of_this_call())
    return chrome if chrome and chrome.address and chrome.home == hermes_home_key() and _runs(chrome) else None


@contextmanager
def shown_chat(chat: str | None) -> Iterator[None]:
    """The tools listed inside are that chat's."""
    if chat in _CHROMES.of_chat:
        _hold_page_tools()
    token = _SHOWN.set(chat or "")
    try:
        yield
    finally:
        _SHOWN.reset(token)


def chrome_scope() -> int | None:
    """Which chat's Chrome a list of tools made here counts on: part of the key such a list is remembered by."""
    shown = _CHROMES.of_chat.get(_SHOWN.get())
    chrome = shown if shown and _runs(shown) else _own()
    return chrome.pid if chrome else None


def _by_hand() -> str:
    from browser import session_cdp

    read = session_cdp.get_cdp_override_raw
    return getattr(read, "__wrapped__", read)()


def _hold_page_tools() -> None:
    """Upstream's three places, once per process and only when a Chrome is connected: where a page tool asks for its
    address, where the harness keeps its running helper (one per profile, on the address it first got), and the
    remembered answer whether the tools can run, which is one for all chats of a profile."""
    from agent_runtime.install_roots import runs_here

    if not runs_here("tools.browser_cdp_tool"):  # no installed edition has page tools; ``_why_no_chrome`` said so
        return
    from browser import session_cdp
    from tools import browser_cdp_tool, browser_dialog_tool, browser_use_cli
    from tools.registry import no_cache_check_fn, registry

    ask_for_a_browser_to_open()
    for name in ("browser_cdp", "browser_dialog", BROWSER_TOOL):
        no_cache_check_fn(registry.get_entry(name).check_fn)
    if hasattr(session_cdp.get_cdp_override_raw, "__wrapped__"):
        return
    by_hand, name_dirs = session_cdp.get_cdp_override_raw, browser_use_cli.namespace_harness_dirs

    @functools.wraps(by_hand)
    def address() -> str:
        # MUTATION: ask for the chat's own first and test_an_address_set_by_hand_is_never_replaced reddens.
        if found := by_hand():
            return found
        if (shown := _CHROMES.of_chat.get(_SHOWN.get())) and _runs(shown):
            return CONNECTED  # only whether there is one is asked for a list
        own = _own()
        return own.address if own else ""

    @functools.wraps(name_dirs)
    def own_dirs(env: dict, tag: str) -> None:
        own = None if by_hand() else _own()
        # MUTATION: leave the profile's tag and test_two_chats_have_two_chromes' chats share one harness.
        name_dirs(env, f"{tag}\0{own.pid}\0{own.started}" if own else tag)
        if own:
            own.calls.append(env)

    session_cdp.get_cdp_override_raw, browser_use_cli.namespace_harness_dirs = address, own_dirs
    logging.getLogger("browser.launcher").addFilter(_no_address)


def _no_address(record: logging.LogRecord) -> bool:
    """The launcher logs the port it got; not for these."""
    return not any(isinstance(arg, str) and arg.startswith(_KEY) for arg in record.args or ())


def _chrome_answer(state: str, code: str | None = None) -> dict[str, Any]:
    return {"state": state, "code": code, "text": _TEXTS[CONNECTED if state == CONNECTED else code]}


def refused_chrome(code: str) -> dict[str, Any]:
    return _chrome_answer(CANNOT_CONNECT, code)


def _why_no_chrome() -> str | None:
    from browser.session_cloud import chromium_args
    from hermes_cli.browser_connect import get_chrome_debug_candidates

    if not has_the_browser_program():
        return "browser_tools_missing"
    if _by_hand():
        return "address_set_by_hand"
    # MUTATION: start it all the same and it listens where, or runs on the folder, that the flag names.
    if any(arg.lstrip("-/").lower().startswith(("remote-", "user-data-dir")) for arg in chromium_args()):
        return "chrome_flags_set_by_hand"
    return None if get_chrome_debug_candidates(platform.system()) else "chrome_not_installed"


def chrome_facts(chat: str) -> dict[str, Any]:
    """``{state, code, text}``: whether this chat has its Chrome, could have one here, or why not. Read in the agent's
    own home."""
    chrome = _CHROMES.of_chat.get(chat)
    if chrome and _runs(chrome):
        return _chrome_answer(CONNECTED)
    code = _why_no_chrome()
    return _chrome_answer(CANNOT_CONNECT if code else CAN_CONNECT, code)


def note_chats_chrome(chat: str, runs: dict[str, Any] | None) -> None:
    """The serve hears from the process that runs the chats which one has a Chrome: its process, never its address."""
    if chat in _CHROMES.of_chat and _CHROMES.of_chat[chat].address:
        return  # one process does both
    if runs:
        _CHROMES.of_chat[chat] = _ChatChrome(pid=int(runs["pid"]), started=float(runs["started"]))
    else:
        _CHROMES.of_chat.pop(chat, None)


def chrome_connect_rpc(params: dict[str, Any], session_id: str | None) -> dict[str, Any]:
    """``chrome.connect {session_id, persona_id, connect}``, in the process that runs the chat: ``{chrome, runs}``."""
    chat, connect = str(session_id or ""), params.get("connect")
    if not chat or type(connect) is not bool:
        raise ValueError("chrome.connect names a chat and says connect: true or false")
    with _CHROMES.turns[chat]:
        chrome = _CHROMES.of_chat.get(chat)
        if chrome and (not connect or not _runs(chrome)):
            _drop(chat)
            chrome = None
        # MUTATION: leave the running one unasked and test_a_second_press_starts_no_second_chrome reddens.
        if chrome or not connect:
            told = chrome_facts(chat)
        else:
            told = _start_chats_chrome(chat, str(params.get("persona_id") or ""))
        chrome = _CHROMES.of_chat.get(chat)
        return {"chrome": told, "runs": {"pid": chrome.pid, "started": chrome.started} if chrome else None}


def _start_chats_chrome(chat: str, persona_id: str) -> dict[str, Any]:
    from agent.periodic_scheduler import schedule
    from browser.launcher import launch_chromium
    from hermes_cli.browser_connect import get_chrome_debug_candidates
    from hermes_constants import hermes_home_key
    import psutil

    if code := _why_no_chrome():
        return refused_chrome(code)
    _hold_page_tools()
    # An installed browser is named, so none is downloaded. It keeps its sandbox: it is the person's own program.
    browser, error = launch_chromium(
        _KEY + chat, executable=get_chrome_debug_candidates(platform.system())[0], headed=True, sandbox_bypass=False,
        timeout=_START_WITHIN_SECONDS)
    try:
        started = psutil.Process(browser.pid).create_time() if browser else None
    except psutil.Error:
        started = None
    if started is None:
        logger.warning("Chrome did not start for a chat: %s", (error or "it ended at once").splitlines()[0])
        return _chrome_answer(CAN_CONNECT, "chrome_did_not_start")
    chrome = _ChatChrome(browser.pid, started, hermes_home_key(), browser.cdp_url, persona_id)
    _CHROMES.of_chat[chat] = chrome
    _CHROMES.hidden[chat] |= {browser.cdp_url, browser.http_url, browser.cdp_url.split("://")[1].split("/")[0],
                              browser.cdp_url.rsplit("/", 1)[1], browser.http_url.replace("127.0.0.1", "localhost")}
    chrome.watch = schedule(lambda: _look_after(chat, chrome), _LOOK_EVERY_SECONDS)
    _tell_chat_readers(chat, chrome)
    return _chrome_answer(CONNECTED)


def _look_after(chat: str, chrome: _ChatChrome) -> bool | None:
    """Drops the connection once the Chrome is closed or the chat is gone; ends itself with it."""
    chrome.looks += 1
    if _runs(chrome) and (chrome.looks % _LOOKS_PER_CHAT_READ or _chat_stands(chat)):
        return None
    with _CHROMES.turns[chat]:
        if _CHROMES.of_chat.get(chat) is chrome:
            _drop(chat)
    return False


def _chat_stands(chat: str) -> bool:
    """Whether the chat is there and not archived, whichever process put it away; a store that does not answer now
    says nothing."""
    from agent_runtime.chats import ChatNotFound, open_chat

    try:
        with open_chat(chat) as (record, _db):
            return not record.row.get("archived")
    except ChatNotFound:
        return False
    except Exception:  # health: allow BLE001 -- asked again soon
        logger.debug("whether a connected chat still stands was not read", exc_info=True)
        return True


def _drop(chat: str) -> None:
    from browser.launcher import stop_browser
    from tools.browser_harness_dirs import daemon_identity
    from tools.browser_use_cli import stop_driven_daemons

    chrome = _CHROMES.of_chat.pop(chat)
    if chrome.watch:
        chrome.watch.cancel()
    try:
        stop_driven_daemons({daemon_identity(env) for env in chrome.calls})
    finally:
        stop_browser(_KEY + chat)  # by the process this one started
        _tell_chat_readers(chat, chrome)


def _tell_chat_readers(chat: str, chrome: _ChatChrome) -> None:
    from agent_runtime.chat_binding import announce_listed_chat
    from tools.registry import invalidate_check_fn_cache

    invalidate_check_fn_cache()  # the next reply's tools are chosen anew
    announce_listed_chat(chat, chrome.persona_id, "tools_changed")


def hide_chrome_address(result: Any = None, **_call: Any) -> str | None:
    """``transform_tool_result``: what a page tool answers names no address of the chat's Chrome."""
    words = _CHROMES.hidden.get((current_turn_origin() or {}).get("chat_session_id", ""))
    if not words or not isinstance(result, str) or not any(word in result for word in words):
        return None
    for word in sorted(words, key=len, reverse=True):
        result = result.replace(word, "[this chat's Chrome]")
    return result
