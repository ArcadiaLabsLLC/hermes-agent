"""Eternia's app functions on a session-authority turn: which connection answers them, per session.

The authority has no serve connection to ask, so a connection DECLARES itself a session's app-functions
answerer (``plugin.eternia-harness.app_functions.declare``) and gets a fresh token in that reply, which no other
connection sees. A request goes out as the plugin event ``plugin.eternia-harness.app_function.request`` (a
JSON-RPC frame with its own id); an answer (``plugin.eternia-harness.app_functions.answer``) settles it only when it
carries the session's current token; every other answer is refused and logged. A later declaration replaces the
earlier one. A session nobody declared binds no link: the turn is offered no app function, and a call reaches no
client. No hook says that a declaring connection closed, so each call first asks it for its list: silence is the
typed ``no_launcher`` refusal within that short wait, never the call's own long one. The plugin makes ONE :class:`AuthorityAnswerers` per registration (its profile), so nothing is a process
global; the policy door (``agent_runtime.chat_turn``) reaches it through the registered RPC handler.
"""

from __future__ import annotations

import hmac
import logging
import secrets
import threading
from contextlib import contextmanager

from agent_runtime.chat_tools.app_functions.launcher_app_functions import (
    LIST_METHOD, LauncherLink, bind_launcher_link, forget_launcher_connection, refresh_app_function_tools,
    reset_launcher_link)
from agent_runtime.vocabulary import CLIENT_REQUESTS, ClientRequestFailed, is_response_frame

__layer__ = "stores"
__all__ = ["AuthorityAnswerers", "DECLARE_RPC", "ANSWER_RPC", "REQUEST_EVENT"]

logger = logging.getLogger(__name__)

DECLARE_RPC = "app_functions.declare"
ANSWER_RPC = "app_functions.answer"
REQUEST_EVENT = "app_function.request"


class _Answerer:
    """A session's declared answerer: the sink its requests are emitted on (``ClientRequests`` settles by sink)."""

    def __init__(self, ctx, session_id: str) -> None:
        self.ctx, self.session_id, self.token = ctx, session_id, secrets.token_urlsafe(32)

    def emit(self, frame: dict) -> None:
        if not self.ctx.emit_to_session(self.session_id, REQUEST_EVENT, frame):
            # No viewer took it: Eternia is not open on this chat. Settled now, as a typed no_launcher refusal.
            CLIENT_REQUESTS.abandon(self, reason="no_launcher")


class _AuthorityLink(LauncherLink):
    """A turn's link to a declared answerer that may be gone without a word."""

    __slots__ = ()

    def request(self, method, args):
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

    def declare(self, params, *, session_id=None, **_):
        """RPC: the calling connection answers this session's app functions from now on; its token."""
        if not session_id:
            raise ValueError("app_functions.declare names the session it answers for")
        answerer = _Answerer(self._ctx, session_id)
        with self._lock:
            earlier, self._answerers[session_id] = self._answerers.get(session_id), answerer
        if earlier is not None:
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
        """This turn's Launcher link: the session's declared answerer with the turn's origin, its catalog listed
        once; no link (no app function offered) when nobody declared."""
        with self._lock:
            answerer = self._answerers.get(session_id)
        link = None if answerer is None else _AuthorityLink(answerer, origin)
        token = bind_launcher_link(link)
        try:
            if link is not None:
                refresh_app_function_tools(link)
            yield link
        finally:
            reset_launcher_link(token)
