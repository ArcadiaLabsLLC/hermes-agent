"""The one builder of an operator chat's agent: upstream's ``AIAgent`` under the operator lane's construction policy.

Holds :func:`build_agent` and its transport check, :func:`refuse_an_unshipped_transport`.
"""

from __future__ import annotations

from typing import Any

__layer__ = "lanes"
__all__ = ["build_agent", "refuse_an_unshipped_transport"]


def build_agent(factory: Any = None, **kwargs: Any) -> Any:
    """An operator chat's agent: upstream's ``AIAgent`` with the operator lane's construction policy.

    The engine's agent build for an operator session reaches here (``operator_gateway_turn.construct`` ->
    :meth:`OperatorTurn.construct_agent`). ``factory`` is an injected stand-in (a test's fake), which
    receives the lane's keyword arguments as they are; None is upstream's ``AIAgent``.
    """

    if factory is not None:
        return factory(**kwargs)
    from run_agent import AIAgent
    from agent_runtime.chats import checkpoint_constructor_kwargs

    # ``cache_scope_id`` is a fork-runtime, header-only codex cache-scope hint —
    # NOT part of the upstream AIAgent constructor. Pop it before construction so
    # the upstream signature is untouched, then apply it as an attribute the
    # codex build seam reads via ``getattr(agent, "cache_scope_id", None)``. It
    # never participates in session/transcript loading.
    cache_scope_id = kwargs.pop("cache_scope_id", None)
    # The run's blocked tools are not an upstream constructor parameter either: the
    # agent is pruned once here, and the wire and the call are guarded by the
    # eternia-harness plugin against the block the run binds (agent_runtime.chat_tools).
    blocked_tool_names = kwargs.pop("blocked_tool_names", None)
    # The chat lane's per-persona defer (agent_runtime.chat_tools.chat_lane_defer) is not one either:
    # the eager list is re-assembled with the persona's names deferred, BEFORE the block is
    # pruned, since the re-assembly starts from the lane's unpruned definitions.
    chat_lane_defer_tools = kwargs.pop("chat_lane_defer_tools", None)
    # The native writer is the agent's persistence interface. The agent supplies
    # its own session_db binding from this handle, without opening a second one.
    from persistence_assembly import Persistence

    writer = kwargs.get("session_db")
    if isinstance(writer, Persistence):
        if writer.read_only:
            raise ValueError("an operator turn requires a writable chat store")
        kwargs.pop("session_db")
        kwargs["persistence"] = writer
    agent = AIAgent(**{**checkpoint_constructor_kwargs(), **kwargs})
    if cache_scope_id:
        agent.cache_scope_id = cache_scope_id
    # The tool form has one owner (agent_runtime.chat_tools.chat_lane_tool_form, settled in the
    # eternia-harness pre_llm_call hook): upstream's between-turns MCP refresh is switched off
    # through its own per-agent door; the owner lands this run's admitted MCP scope instead.
    agent._skip_mcp_refresh = True
    from agent_runtime.chat_tools import apply_chat_lane_defer

    apply_chat_lane_defer(agent, chat_lane_defer_tools, blocked=blocked_tool_names)
    return agent


#: The api_modes whose requests an in-tree transport builds (``agent.transports._TRANSPORT_MODULES``).
_TRANSPORT_BACKED_MODES = frozenset({"anthropic_messages", "codex_responses", "chat_completions", "bedrock_converse"})


def refuse_an_unshipped_transport(agent: Any) -> None:
    """Refuse, typed and before any token, an agent whose api_mode has no transport in this build.

    The registry answers None for a mode whose module did not import (``agent.transports.get_transport``),
    and agent construction accepts the mode unchecked, so the turn died later on ``None.build_kwargs`` and
    was retried three times as an unknown failure (RT-FU-A-PHONE-BUNDLE-SHIPS-EVERY-PROVIDER-TRANSPORT,
    every Claude turn on the owner's phone). The bundle now ships every transport a phone serves; this is
    the guard for a build that does not, read by the console as ``runtime_dependency_missing``.
    MUTATION: return at the top and test_operator_gateway_turn's "an agent whose transport this build
    lacks is refused before a token" reddens.
    """

    mode = str(getattr(agent, "api_mode", "") or "")
    if mode not in _TRANSPORT_BACKED_MODES:
        return
    from agent.transports import get_transport

    if get_transport(mode) is not None:
        return
    from agent_runtime.providers import ProviderDependencyError
    from agent_runtime.vocabulary import ModelChoice

    provider = str(getattr(agent, "provider", "") or "")
    summary = (f"This build of the agent engine cannot send {mode} requests (no transport for it is "
               f"installed), so {provider or 'this provider'}'s models cannot run here. Choose a model from "
               f"another provider, or update Eternia.")
    raise ProviderDependencyError(
        f"Harness provider dependency preflight failed before token spend: no transport for {mode}",
        choice=ModelChoice(provider=provider or None, model=getattr(agent, "model", None), api_mode=mode),
        issues=[{"kind": "runtime_dependency_missing", "package": f"agent.transports ({mode})", "summary": summary}],
    )
