"""Eternia's app functions on a session-authority turn: which connection answers them, per session.

The authority has no serve connection to ask, so a connection DECLARES itself a session's app-functions
answerer (``plugin.eternia-harness.app_functions.declare``) and gets a fresh token in that reply, which no other
connection sees. A request goes out as the plugin event ``plugin.eternia-harness.app_function.request`` (a
JSON-RPC frame with its own id); an answer (``plugin.eternia-harness.app_functions.answer``) settles it only when it
carries the session's current token; every other answer is refused and logged. A later declaration replaces the
earlier one. A session nobody declared binds no link: the turn is offered no app function, and a call reaches no
client. No hook says that a declaring connection closed, so each call first asks it for its list: silence is the
typed ``no_launcher`` refusal within that short wait, never the call's own long one. A request given up, by a later
declaration or because its time ran out, is taken back with ``plugin.eternia-harness.app_function.withdrawn`` (its id).

A declaration holds at once, for a turn that runs too. Who may declare and answer is checked before these handlers, as for
sending a message: a connection that named its account, by ``chat_binding.acting_account._require_its_own``, on that
account's chats alone; a paired device never, by ``serve_process.gateway_verbs.DEVICE_VERBS``. What a function may do is
judged by the Eternia that answers, by its own list and the turn's origin (``_meta.origin``), never by an earlier one's.

The plugin makes ONE :class:`AuthorityAnswerers` per registration (its profile), so nothing is a process
global; the policy door (``agent_runtime.chat_turn``) reaches it through the registered RPC handler.
"""

from __future__ import annotations

import hmac
import logging
import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from agent_runtime.app_functions.launcher_app_functions import (
    LIST_METHOD, LauncherLink, app_function_entries, app_functions_shown, bind_launcher_link, forget_launcher_connection, hold_app_functions,
    reset_launcher_link)
from agent_runtime.upstream_doors import chat_is_watched
from agent_runtime.vocabulary import CLIENT_REQUESTS, ClientRequestFailed, is_response_frame

__layer__ = "stores"
__all__ = ["AuthorityAnswerers", "REQUEST_EVENT", "WITHDRAWN_EVENT", "app_functions_of_chat", "chat_answerers"]

logger = logging.getLogger(__name__)

REQUEST_EVENT = "app_function.request"
WITHDRAWN_EVENT = "app_function.withdrawn"


class _Answerer:
    """A session's declared answerer: the sink its requests are emitted on (``ClientRequests`` settles by sink), and the
    app functions it told as it declared."""

    def __init__(self, ctx, session_id: str, tools=None) -> None:
        self.entries = app_function_entries(tools)
        self.ctx, self.session_id, self.token = ctx, session_id, secrets.token_urlsafe(32)
        #: The answerer declared after this one, and how many running turns began with this one.
        self.successor, self.turns = None, 0
        self.offer = object()  # these entries, in what a list that is only read is remembered by

    def emit(self, frame: dict) -> None:
        if not self.ctx.emit_to_session(self.session_id, REQUEST_EVENT, frame):
            # No viewer took it: Eternia is not open on this chat. Settled now, as a typed no_launcher refusal.
            CLIENT_REQUESTS.abandon(self, reason="no_launcher")

    def withdraw(self, request_id: str) -> None:
        """Nobody waits for this answer any more: its Eternia takes the approval card away."""
        # MUTATION: say nothing and test_an_app_function_reaches_only_the_eternia_that_declared_it reddens.
        self.ctx.emit_to_session(self.session_id, WITHDRAWN_EVENT, {"id": request_id})


def chat_answerers() -> AuthorityAnswerers | None:
    """The eternia-harness plugin's, of the profile at hand; None with the plugin off."""
    from hermes_cli.plugin_rpc import plugin_rpc_handler

    return getattr(plugin_rpc_handler("plugin.eternia-harness.app_functions.declare"), "__self__", None)


@contextmanager
def app_functions_of_chat(session_id: str | None) -> Iterator[None]:
    """The tools listed inside are that chat's: what the Eternia that has it open offers counts as there. What a turn is
    offered and may call is :meth:`AuthorityAnswerers.turn_link`'s alone."""
    answerer = None
    if session_id and chat_is_watched(session_id) and (answerers := chat_answerers()) is not None:
        answerer = answerers.of(session_id)
    if answerer is None:
        yield
        return
    with app_functions_shown(answerer.offer, answerer.entries):
        yield


class _AuthorityLink(LauncherLink):
    """A turn's link to a declared answerer that may be gone without a word, or replaced while the turn runs: Eternia
    connected again, or another window of it opened the chat. The turn's later calls then go to the newest."""

    __slots__ = ()

    def request(self, method, args):
        newest = self.sink
        while newest.successor is not None:
            newest = newest.successor
        if newest is not self.sink:
            # MUTATION: ask the replaced one and test_a_turn_goes_on_with_the_eternia_that_took_over is refused.
            return _AuthorityLink(newest, self.origin).request(method, args)
        if method != LIST_METHOD:
            try:
                super().request(LIST_METHOD, {})
            except ClientRequestFailed as exc:
                if exc.timed_out:
                    forget_launcher_connection(self.sink)
                    raise ClientRequestFailed(exc.code, "Eternia is not open on this chat",
                                              {"refusal": "no_launcher"}) from exc
        return super().request(method, args)


class AuthorityAnswerers:
    """Per plugin registration: session id -> its declared answerer."""

    def __init__(self, ctx, lent_turn_token, lent_local_model) -> None:
        #: What the serve lends a turn, for the policy door: it sits below the serve and cannot import it.
        self._ctx, self.lent_turn_token, self.lent_local_model = ctx, lent_turn_token, lent_local_model
        self._lock, self._answerers = threading.Lock(), {}

    def of(self, session_id: str) -> _Answerer | None:
        with self._lock:
            return self._answerers.get(session_id)

    def declare(self, params, *, session_id=None, **_):
        """RPC: the calling connection answers this session's app functions (``tools``) from now on; its token."""
        if not session_id:
            raise ValueError("app_functions.declare names the session it answers for")
        answerer = _Answerer(self._ctx, session_id, params.get("tools"))
        with self._lock:
            earlier, self._answerers[session_id] = self._answerers.get(session_id), answerer
            if earlier is not None:
                earlier.successor = answerer
            in_use = earlier is not None and earlier.turns > 0
        if in_use:  # its list stays while a turn that was offered it runs
            # MUTATION: forget it here and that turn's next call is an "Unknown tool".
            CLIENT_REQUESTS.abandon(earlier)
        elif earlier is not None:
            forget_launcher_connection(earlier)  # its open requests fail now and its catalog goes
        return {"token": answerer.token}

    def answer(self, params, *, session_id=None, **_):
        """RPC: settle one request, from the connection holding the session's current token only."""
        with self._lock:
            answerer = self._answerers.get(session_id)
        token = params.get("token")
        if answerer is None or not isinstance(token, str) or not hmac.compare_digest(token, answerer.token):
            logger.warning("app function answer refused for session %s: not its declared answerer", session_id)
            raise PermissionError("Only the connection that declared it answers this chat's app functions may answer.")
        frame = params.get("frame")
        if not is_response_frame(frame):
            raise ValueError("app_functions.answer carries a JSON-RPC response frame")
        return {"settled": CLIENT_REQUESTS.resolve(frame, answerer)}

    @contextmanager
    def turn_link(self, session_id: str, origin: str):
        """This turn's Launcher link: the session's declared answerer with the turn's origin, offering what it told; no
        link (no app function offered) when nobody declared."""
        with self._lock:
            answerer = self._answerers.get(session_id)
            if answerer is not None:
                answerer.turns += 1
        link = None if answerer is None else _AuthorityLink(answerer, origin)
        token = bind_launcher_link(link)
        try:
            if link is not None:
                # MUTATION: ask the connection here and test_ready_agent's silent window costs its person 3 s.
                hold_app_functions(answerer, answerer.entries)
            yield link
        finally:
            reset_launcher_link(token)
            if answerer is not None:
                with self._lock:
                    answerer.turns -= 1
                    left = answerer.successor is not None and not answerer.turns
                if left:
                    forget_launcher_connection(answerer)
