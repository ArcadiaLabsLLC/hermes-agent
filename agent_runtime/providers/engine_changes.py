"""Says, once for each change, that ``runtime.engines.in_use`` answers something else.

An engine is checked at its first use, which may be long after Eternia asked, and works for the first time later still; and
the chats' process may leave and another start on other copies. That process is another one than the serve that Eternia
listens to, so each writes the change on the event log and the serve's follower sends it on (``list_changes``, kind
``engines``). A serve's own start is told only when it leaves an engine out: who subscribes there asks anyway.

It also hears from upstream's provider code when an engine worked (``engine_door.did_work``), with no line of ours in it.
"""

from __future__ import annotations

import functools
import logging
import types
from collections.abc import Callable
from typing import Any

from hermes_time import now

from agent_runtime.install_roots import engine_door
from agent_runtime.vocabulary import function_in, when_whole

__layer__ = "stores"
__all__ = ["ENGINES_CHANGED", "tell_engine_changes", "tell_engines_at_the_start"]

logger = logging.getLogger(__name__)

ENGINES_CHANGED = "engines.changed"


def tell_engine_changes(*, start_is_told: bool = False) -> None:
    """Have this process log it each time an engine it was handed is left out, for another reason, or used after all. One
    that is left out already is told at once, unless ``start_is_told``: :func:`tell_engines_at_the_start` follows."""

    _hear_the_providers()
    if _log_change not in engine_door.listeners:
        engine_door.listeners.append(_log_change)
        if engine_door.problems() and not start_is_told:  # found as it started, which nobody could hear
            _log_change()


def tell_engines_at_the_start() -> None:
    """For the chats' process, once it can be asked: it took another one's place, so what is in use has changed even when
    each engine is fit. One that was handed none has nothing to tell."""

    # MUTATION: ask for problems alone and test_a_new_chat_process_tells_once_that_it_can_be_asked hears nothing.
    if engine_door.folders() or engine_door.problems():
        _log_change()


def _hear_the_providers() -> None:
    """Put the word :func:`engine_door.did_work` where upstream's provider code has its result: a token given out, a reply
    received. A function upstream moved raises as its module is imported (``RebindStale``)."""

    def after(name: str, heard: Callable[[Any], Any]) -> Callable[[types.ModuleType], None]:
        def put(module: types.ModuleType) -> None:
            owner, attribute, function, _wrapper = function_in(module, name)
            if hasattr(function, "says_the_engine_worked"):
                return

            @functools.wraps(function)
            def with_the_word(*args: Any, **kwargs: Any) -> Any:
                return heard(function(*args, **kwargs))

            with_the_word.says_the_engine_worked = True
            setattr(owner, attribute, with_the_word)

        return put

    def token_and_project(given: tuple[Any, Any]) -> tuple[Any, Any]:
        if given[0]:
            engine_door.did_work("provider-vertex")
        return given

    def minting(mint: Callable[[], Any]) -> Callable[[], Any]:
        @functools.wraps(mint)  # with the source it is tagged with
        def minted() -> Any:
            if given := mint():
                engine_door.did_work("provider-azure-identity")
            return given

        return minted

    def claude(client: Any) -> Any:
        _replying(client._client)
        return client

    for module, name, heard in (
        ("agent.vertex_adapter", "get_vertex_credentials", token_and_project),
        ("agent.azure_identity_adapter", "build_token_provider", minting),
        ("agent.bedrock_adapter", "_get_bedrock_runtime_client", _hear_amazons_client),
        ("agent.bedrock_adapter", "build_bedrock_openai_http_client", _replying),
        # Its clones too: the warmer builds one, with a new ``httpx`` client.
        ("agent.anthropic_adapter", "_pin_bedrock_auth", claude),
    ):
        when_whole(module, f"engine-worked:{name}", after(name, heard))


def _replying(client: Any) -> Any:
    """``client`` (``httpx``), saying at each reply that is no refusal that Amazon's engine, which signed it, worked."""

    hooks = client.event_hooks
    client.event_hooks = {**hooks, "response": [*hooks["response"], lambda reply: _amazon_said(reply.status_code)]}
    return client


def _hear_amazons_client(client: Any) -> Any:
    """The same for one of botocore's, which upstream keeps and hands out again."""

    client.meta.events.register("after-call", _amazon_answered, unique_id="eternia-engine-worked")
    return client


def _amazon_answered(http_response: Any, **_call: Any) -> None:
    _amazon_said(http_response.status_code)


def _amazon_said(status: int) -> None:
    # MUTATION: count every answer and test_an_engine_ran_only_once_it_finished_real_work_here takes a refusal for work.
    if status < 300:
        engine_door.did_work("provider-bedrock")


def _log_change() -> None:
    from agent_runtime.store import EventLog
    from agent_runtime.vocabulary import Event

    try:
        EventLog().append(Event(type=ENGINES_CHANGED, task_id=None, run_id=None, persona_id=None, ts=now(), payload={}))
    except Exception:  # health: allow BLE001 -- it is told from inside an import, which must go on
        logger.warning("a changed engine was not told", exc_info=True)
