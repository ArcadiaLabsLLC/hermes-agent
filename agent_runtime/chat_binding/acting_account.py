"""The account Eternia acts for on one connection to the session owner, which holds that connection to its own chats.

This computer's Eternia connects as the machine's owner, whoever is signed in to it. So each connection says once, for
good, whose it is (:data:`ACTS`), and from then on it may send what Eternia sends (:data:`_SENDS`) and nothing else, on
that account's chats alone by the one owner rule (``ChatRecord.require_owner``). A verb, and each of its parameters,
joins only by an edit here, as for a paired device (``serve_process.gateway_verbs``), whose connection is held by its own
gate. One that never names an account, or names none, keeps the operator's reach.

Whoever is connected, a guest's chat takes nothing from here but what reads, stops or tidies it (:data:`_QUIET`): what is
written there goes to the agent with the guest's next message, and the agent answers them.
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.chat_binding.authority_chat_owner import named_account
from agent_runtime.chat_binding.first_message import first_message_for
from agent_runtime.chat_binding.opened_outside import with_a_guest
from agent_runtime.chat_binding.whose_chat import require_its_own
from agent_runtime.chats import ChatNotFound, open_chat
from agent_runtime.chats import ConversationOwnerError
from agent_runtime.observability import first_reached
from agent_runtime.store import a_message_begins
from agent_runtime.vocabulary import message_reached_its_model, message_sent, somebody_waits

__layer__ = "lanes"
__all__ = ["hold_connections_to_their_account"]

logger = logging.getLogger(__name__)

_PLUGIN = "plugin.eternia-harness."
#: ``{client_scope}`` -> the same: the account's digest, or null when nobody is signed in. With ``first_message`` where it is told.
ACTS = _PLUGIN + "chat_owner.acting"
_READABLE = _PLUGIN + "chat_owner.readable"
_ADOPT = _PLUGIN + "chat_owner.adopt"
_ANSWERS = _PLUGIN + "app_functions.declare"
_ACCOUNT, _MADE = "_eternia_account", "_eternia_made"
#: The verb under way when its connection named an account, null for nobody signed in too; else None.
_FOR_ETERNIA: contextvars.ContextVar[Any] = contextvars.ContextVar("for_eternia", default=None)
_LOOKS: set[asyncio.Task] = set()

_MESSAGE = "attachments interrupted model_override submission_id text turn_author voice_turn"
#: They name no chat, or several (``session_ids``).
_NO_CHAT = {
    # No title: it answers whatever chat holds it, as a title or ``latest`` does in ``session.resume``.
    "session.create": "cwd follow_profile_config model request_id source",
    "session.list": "cursor picker scope",
    _READABLE: "client_scope session_ids",
    _PLUGIN + "chat_owner.archived": "client_scope cursor",
    _ADOPT: "limit session_ids",
}
_ONE_CHAT = {
    "session.resume": "omit_messages", _PLUGIN + "chat_page": "cursor limit", "session.info": "", "session.context_breakdown": "", "model.options": "",
    "session.events.since": "last_sequence replay_epoch", "session.transcript": "cursor limit order subagent_id",
    "session.mutate": "expected_generation expected_revision operation payload request_id",
    "session.interrupt": "execution_generation hold_queue", "session.steer": "execution_generation text",
    "prompt.submit": _MESSAGE, "prompt.replace_queued": _MESSAGE + " admission_id", "prompt.cancel": "admission_id",
    "prompt.resume_queue": "", "prompt.resolve_unknown": "admission_id execution_generation",
    "approval.respond": "choice execution_generation prompt_id", "clarify.respond": "answer execution_generation prompt_id",
    "file.attach": "data_url name path", "image.attach_bytes": "content_base64 filename",
    "media.attach_bytes": "content_base64 filename",
    "subagent.list": "", "subagent.tail": "subagent_id", "subagent.steer": "subagent_id text",
    "subagent.interrupt": "subagent_id", "delegation.status": "", "delegation.pause": "paused",
    _PLUGIN + "turn_facts": "submission_ids", _PLUGIN + "suggestion.request": "",
    _PLUGIN + "question.skip": "submission_id",
    _PLUGIN + "submission.lend": "course_credential model_text skills submission_id",
    _ANSWERS: "tools", _PLUGIN + "app_functions.answer": "frame token",
    _PLUGIN + "chat_owner.stamp": "client_scope persona_instance_id",
    _PLUGIN + "chat_owner.move": "client_scope persona_instance_id",
    _PLUGIN + "chat_owner.waited": "client_scope", _PLUGIN + "chat_owner.waited_shown": "client_scope ids",
}
_SENDS = {verb: frozenset(f"{fields} profile".split()) for verb, fields in _NO_CHAT.items()} | {
    verb: frozenset(f"{fields} profile session_id".split()) for verb, fields in _ONE_CHAT.items()}
#: What a connection may still ask of a chat with somebody on a messaging app who is not the owner.
_QUIET = frozenset({
    "session.resume", "session.detach", "session.info", "session.context_breakdown", "model.options", "session.events.since",
    "session.transcript", "session.history", "session.status", "session.usage", "session.stats", "session.control.read",
    "session.mutate", "session.interrupt", "prompt.receipt", "prompt.cancel", "prompt.resolve_unknown", "prompt.resume_queue",
    "approval.respond", "approval.pending", "subagent.list", "subagent.tail", "subagent.interrupt", "delegation.status"})
#: A person's press, which the agents' computing stands back for.
_PRESSES = frozenset({"approval.respond", "clarify.respond", "session.interrupt"})
#: After the first of these a person can send: Insights' record of the start says when.
_OPENS = frozenset({"session.create", "session.resume"})
_CHANGES = frozenset({"rename", "archive", "delete", "model", "reasoning", "rewind"})


def hold_connections_to_their_account(make_agent_ready: Callable[[Any, str, Any], Any]) -> None:
    """``make_agent_ready(authority, chat, sender)`` builds a new chat's agent ahead (``turn_run.ready_agent``). Called by the eternia-harness plugin's registration in a session owner, a phone's too. Once a process."""
    from gateway.session_controls import AuthorityConnection

    dispatch = AuthorityConnection.dispatch
    if hasattr(dispatch, "__wrapped__"):
        return

    settles = {**_SETTLES, _ANSWERS: functools.partial(_ready_its_agent, make_agent_ready)}

    @functools.wraps(dispatch)
    async def held(self, request):
        if request.get("method") == "prompt.submit":
            return await _ahead_of_what_is_shown(held_to_it, self, request)
        # MUTATION: leave it out and test_a_press_is_waited_for finds nobody waiting.
        if request.get("method") not in _PRESSES:
            return await held_to_it(self, request)
        with somebody_waits():
            return await held_to_it(self, request)

    async def held_to_it(self, request):
        account, verb = getattr(self, _ACCOUNT, None), request.get("method")
        params = request.get("params") or {}
        # A frame without a method answers what the owner asked this connection.
        if "method" not in request:
            return await dispatch(self, request)
        try:
            if account is None and verb != ACTS:
                await _leave_guests_alone(self, verb, params)
                return await _dispatched(dispatch, self, request)
            if verb == ACTS:
                return _answer(request, _name_account(self, params))
            await _allowed(self, account, verb, params)
            await _leave_guests_alone(self, verb, params)
            if verb == "delegation.status":  # upstream's names every chat's helpers, and this verb no chat
                return _answer(request, _spawning())
            answer = await _dispatched(dispatch, self, request)
            if verb in settles and "result" in answer:
                await settles[verb](self, dispatch, account, params, answer["result"])
            return answer
        except ConversationOwnerError as refused:
            # Never upstream's "unknown method": that one goes on to the dispatcher of before the session owner.
            return {"jsonrpc": "2.0", "id": request.get("id"), "error": {
                "code": 4001, "message": refused.reason, "data": {"reason": refused.reason}}}

    AuthorityConnection.dispatch = held
    _leave_the_banner_out_for_eternia()


async def _ahead_of_what_is_shown(held_to_it: Any, connection: Any, request: dict[str, Any]) -> Any:
    """The message goes before what a page only shows, until its model is asked (the plugin's ``llm_execution``)."""
    chat = str((request.get("params") or {}).get("session_id"))
    message_sent(chat)
    a_message_begins()
    answer: Any = None
    try:
        answer = await held_to_it(connection, request)
        return answer
    finally:
        if not isinstance(answer, dict) or "result" not in answer:
            message_reached_its_model(chat)


async def _dispatched(dispatch: Any, connection: Any, request: dict[str, Any]) -> Any:
    # The owner's warm-up may be loading this package. Its registry reads as loaded, and is empty, until the last of it.
    # MUTATION: leave it out and test_a_request_during_the_warm_up_finds_every_method_declared finds none.
    import tui_gateway.contracts  # noqa: F401

    # A chat of an agent's own profile goes on over a second connection upstream makes for it, which names no account.
    # MUTATION: answer None there and test_an_agents_own_chat_opens_without_the_banner builds it for every agent.
    mark = _FOR_ETERNIA.set(request.get("method") if hasattr(connection, _ACCOUNT) else _FOR_ETERNIA.get())
    try:
        answer = await dispatch(connection, request)
        if request.get("method") in _OPENS and isinstance(answer, dict) and "result" in answer:
            first_reached("can send")
        return answer
    finally:
        _FOR_ETERNIA.reset(mark)


def _leave_the_banner_out_for_eternia() -> None:
    """A terminal's banner lists every tool, skill, tool server and the git branch. Eternia shows none of it, and
    building it held up each chat it opened or made by a second or more. Of it, a new chat's first turn uses which
    tools answer: that is asked beside the answer, and the turn, a moment later, joins it or finds it asked."""
    from agent_runtime.upstream_doors import replace_the_banner

    def for_eternia(banner: Any) -> Any:
        @functools.wraps(banner)
        async def built(authority: Any, policy: Any, *args: Any, **kwargs: Any) -> tuple[dict[str, Any], bool]:
            # MUTATION: build it for all and test_a_connection_that_names_its_account's create and resume carry the tools.
            if (verb := _FOR_ETERNIA.get()) is None:
                return await banner(authority, policy, *args, **kwargs)
            if verb == "session.create" and policy is not None:
                look = asyncio.create_task(asyncio.to_thread(_ask_which_tools_answer, authority, policy))
                _LOOKS.add(look)
                look.add_done_callback(_LOOKS.discard)
            return {}, False

        return built

    replace_the_banner(for_eternia)


def _ask_which_tools_answer(authority: Any, policy: Any) -> None:
    from agent_runtime.upstream_doors import ask_which_tools_answer

    try:
        ask_which_tools_answer(authority, policy)
    except Exception:  # the turn asks for itself, and says what is wrong
        logger.debug("the tools of a new chat were not asked ahead", exc_info=True)


def _home_asked(connection: Any, params: Any) -> Path | None:
    """The home of the profile a call names, else the connection's own: where its chat most likely is."""
    from hermes_cli.profiles import get_profile_dir

    try:
        if name := params.get("profile"):
            return get_profile_dir(name)
        return Path(connection.authority.profile_id)
    except (AttributeError, TypeError, ValueError):
        return None


def _answer(request: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request.get("id"), "result": result}


def _name_account(connection: Any, params: Any) -> dict[str, Any]:
    account = named_account(params if isinstance(params, dict) else {})
    # MUTATION: let it change and test_a_connection_that_names_its_account's open window goes over to the other account.
    if getattr(connection, _ACCOUNT, account) != account:
        raise ConversationOwnerError("account_already_named")
    setattr(connection, _ACCOUNT, account)
    return {"client_scope": account, **first_message_for(connection.transport)}


async def _allowed(connection: Any, account: str, verb: Any, params: Any) -> None:
    fields = _SENDS.get(verb) if isinstance(verb, str) else None
    # MUTATION: pass an unlisted verb on and test_a_connection_that_names_its_account prunes the other's chat.
    if fields is None or verb == "session.mutate" and isinstance(params, dict) and params.get("operation") not in _CHANGES:
        raise ConversationOwnerError("method_not_allowed")
    # MUTATION: pass an unlisted field on and the same test opens the other account's chat by its title.
    if not isinstance(params, dict) or not set(params) <= fields:
        raise ConversationOwnerError("invalid_params")
    # MUTATION: leave the account named in a call to the caller and the same test reads the other's list.
    if "client_scope" in fields and named_account(params) != account:
        raise ConversationOwnerError("conversation_owner_changed")
    named = [params.get("session_id")] if "session_id" in fields else []
    if verb == _ADOPT and params.get("session_ids") is not None:
        named = params["session_ids"]
    if not isinstance(named, list) or not all(isinstance(chat, str) and chat for chat in named):
        raise ConversationOwnerError("invalid_params")
    for chat in named:
        # MUTATION: skip it and test_a_connection_that_names_its_account writes in the other account's chat.
        await _require_its_own(connection, chat, account, params, made=chat in getattr(connection, _MADE, ()))


async def _require_its_own(connection: Any, chat: str, account: str, params: Any, *, made: bool) -> None:
    serving = connection.serving_connection(params)
    await require_its_own(chat, account, made=made, home=_home_asked(connection, params),
                          authority=None if serving is None else serving.authority)


async def _leave_guests_alone(connection: Any, verb: Any, params: Any) -> None:
    chat = params.get("session_id") if isinstance(params, dict) else None
    # A verb of this plugin's asks for itself, and none of them writes in a chat.
    branches = verb == "session.mutate" and isinstance(params, dict) and params.get("operation") == "branch"
    if verb in _QUIET and not branches or not isinstance(chat, str) or not chat or str(verb).startswith(_PLUGIN):
        return
    # MUTATION: pass and test_a_guests_chat_takes_only_the_guests_words puts the owner's question before Ana's next answer.
    if await asyncio.to_thread(_is_a_guests, chat, _home_asked(connection, params)):
        raise ConversationOwnerError("chat_of_a_guest")


def _is_a_guests(session_id: str, home: Path | None = None) -> bool:
    try:
        with open_chat(session_id, likely_home=home) as (chat, _db):
            return with_a_guest(chat.scope.head_home, chat.root)
    except ChatNotFound as missing:
        if missing.reason == "session_not_found":  # not written yet: one an app opened is, before anybody can name it
            return False
        raise ConversationOwnerError("conversation_owner_unreadable") from missing


async def _made(connection: Any, _dispatch: Any, account: str, params: Any, created: dict[str, Any]) -> None:
    """A request id asked again answers the chat it made, which may be stamped by now."""
    chat = created["session_id"]
    await _require_its_own(connection, chat, account, params, made=True)
    setattr(connection, _MADE, {*getattr(connection, _MADE, ()), chat})


async def _keep_its_own(connection: Any, dispatch: Any, account: str, params: dict[str, Any], listed: dict[str, Any]) -> None:
    asked = {"session_ids": [row["session_id"] for row in listed["sessions"]], "client_scope": account,
             **({"profile": params["profile"]} if params.get("profile") else {})}
    readable = await dispatch(connection, {"jsonrpc": "2.0", "id": 0, "method": _READABLE, "params": asked})
    if "result" not in readable:
        raise ConversationOwnerError("conversation_owner_unreadable")
    kept = set(readable["result"]["session_ids"])
    listed["sessions"] = [row for row in listed["sessions"] if row["session_id"] in kept]


async def _ready_its_agent(make_agent_ready: Any, connection: Any, _dispatch: Any, _account: str, params: Any, _declared: Any) -> None:
    """Eternia opened the chat and answers its app functions, which are among its agent's tools: the last thing it does
    before a message, so a new chat's agent is built now."""
    from agent_runtime.chat_turn import principal_caller
    from agent_runtime.vocabulary import CALLER_UNKNOWN

    sender = principal_caller(connection.actor.subject)
    serving = connection.serving_connection(params)
    if sender.kind == CALLER_UNKNOWN or serving is None:
        return
    ready = asyncio.create_task(make_agent_ready(serving.authority, params["session_id"], sender),
                                context=contextvars.Context())
    _LOOKS.add(ready)
    ready.add_done_callback(_LOOKS.discard)


#: What a verb's answer settles here before it is given.
# MUTATION: leave ``session.list`` out and test_a_connection_that_names_its_account is told the other account's chat.
_SETTLES = {"session.create": _made, "session.list": _keep_its_own}


def _spawning() -> dict[str, Any]:
    from agent.subagents.registry import is_spawn_paused

    return {"active": [], "paused": is_spawn_paused()}
