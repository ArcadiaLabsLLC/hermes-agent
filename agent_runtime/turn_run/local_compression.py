"""Compressing a chat on a saved local model outside its turn: the gateway's own pass before a turn
(``gateway.run_turn_hygiene``) and a ``/compress`` by hand (``gateway.session_mutation_compress``).

Neither runs inside :func:`authority_turn`, so each borrows the model for its own call as a turn does. Without that
the first is refused by upstream's 64K floor, both may ask the server for the chat's saved id, which it does not know,
and a request can make the server load a model nobody loaded. Any other model takes upstream's own path untouched.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
from types import SimpleNamespace

__layer__ = "lanes"
__all__ = ["compress_local_chats_on_a_lent_model"]


def compress_local_chats_on_a_lent_model(lent_local_model) -> None:
    """Wrap both passes in this process, once. ``lent_local_model``: ``serve.lent_local_model``."""
    from agent_runtime.turn_run.operator_turn_runtime import _local_engine_shipped
    from agent_runtime.upstream_doors import hygiene_agent_build

    if not _local_engine_shipped():
        return
    from gateway import session_mutation_compress
    from gateway.run_turn_hygiene import GatewayTurnHygieneMixin

    if hasattr(session_mutation_compress.prepare_compress, "_upstream"):
        return
    build, prepare = hygiene_agent_build(), session_mutation_compress.prepare_compress

    @functools.wraps(build)
    async def build_agent(runner, model, runtime, entry):
        turn = _on_a_local_model(runtime.get("requested_provider"), model, entry.session_id)
        if turn is None:
            return await build(runner, model, runtime, entry)
        async with _lent(turn, lent_local_model) as route:
            agent, store = await build(runner, route["model"], _agent_kwargs(runtime, route), entry)
        compress = agent._compress_context

        def on_the_lent_model(*args, **kwargs):  # on a worker thread that may outlive the turn's wait for it
            from agent_runtime.local_llm import local_llama_turn_scope

            with local_llama_turn_scope(turn, lent_local_model):
                return compress(*args, **kwargs)

        agent._compress_context = on_the_lent_model
        return agent, store

    @functools.wraps(prepare)
    async def prepare_compress(authority, live, payload, prepared):
        from gateway.session_policy import restore_policy
        from persistence.core.errors import AuthorityRefusal

        from agent_runtime.chat_settings import reading_chat
        from agent_runtime.local_llm import LocalLlamaError

        snapshot = prepared["snapshot"]
        if not (policy := snapshot["receipt"]["policy"]):  # a chat with no policy of its own runs no saved model
            return await prepare(authority, live, payload, prepared)
        with reading_chat(snapshot["target"]):
            config, model = restore_policy(policy).effective(authority)
        turn = _on_a_local_model((config.get("model") or {}).get("provider"), model, snapshot["target"])
        if turn is None or payload.get("preview"):
            return await prepare(authority, live, payload, prepared)
        async with contextlib.AsyncExitStack() as held:
            try:
                await held.enter_async_context(_lent(turn, lent_local_model))
            except LocalLlamaError as exc:
                raise AuthorityRefusal(exc.reason, detail=str(exc)) from exc
            return await prepare(authority, live, payload, prepared)

    prepare_compress._upstream = prepare
    setattr(GatewayTurnHygieneMixin, build.__name__, build_agent)
    session_mutation_compress.prepare_compress = prepare_compress


def _on_a_local_model(provider, model, session_id):
    """What ``local_llama_turn_scope`` reads of a turn, for a chat on a saved local model; else None."""
    from agent_runtime.local_llm import is_local_llama_provider

    if not is_local_llama_provider(provider):
        return None
    return SimpleNamespace(provider=provider, model=model, runtime_root=None, turn_id=f"compress:{session_id}",
                           session_id=session_id, persona_instance_id=None)


@contextlib.asynccontextmanager
async def _lent(turn, lent_local_model):
    """The turn scope around awaited code: the serve is asked off the loop, the scope itself is this task's."""
    from agent_runtime.local_llm import local_llama_turn_scope, saved_model_id

    with contextlib.ExitStack() as held:
        route = await asyncio.to_thread(
            held.enter_context, lent_local_model(saved_model_id(turn.model), turn.turn_id, "compression"))
        with local_llama_turn_scope(turn, lambda *_turn: contextlib.nullcontext(route)):
            yield route


def _agent_kwargs(runtime, route):
    from agent_runtime.turn_run.authority_policy import LENT_ROUTE_KEYS
    from agent_runtime.local_llm import local_llama_construction_kwargs

    return {**runtime, **{key: route[key] for key in LENT_ROUTE_KEYS},
            **local_llama_construction_kwargs(route), "credential_pool": None, "command": None, "args": []}
