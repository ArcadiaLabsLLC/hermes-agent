"""A run's blocked tools, enforced through upstream's plugin surface instead of core edits.

The runtime blocks tools per run (the persona blocklist, the chat lane's cost cuts,
the registry hygiene set, an MCP admission's denied mutators). Upstream has no
per-agent tool block, so the block reaches upstream's code through three doors:

* **construction** — :func:`prune_agent_tools` drops the names from the constructed
  agent's ``tools`` / ``valid_tool_names`` once, so upstream's tool-conditional prompt
  guidance, memory/skill review nudges and invalid-tool-name handling see the same
  set the model does (``operator_agent_build.build_agent``);
* **the wire** — the eternia-harness ``llm_request`` middleware drops a blocked
  definition from the provider payload (a tool set refreshed after construction
  cannot bring one back);
* **the call** — the eternia-harness ``pre_tool_call`` hook refuses a blocked name,
  including one unwrapped from the ``tool_call`` bridge, whose deferred catalog is
  not filtered (plugin-fit §4 Q2).

The hooks see a ``session_id``, so the run binds its block to its agent's session id
(:func:`bound_tool_block`). The run's own context carries the same block as the
fallback for a session id the run did not know when it bound — compression rotates
the agent onto a child session mid-turn.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Iterator

from agent_runtime.tool_guards import ended_grant
from agent_runtime.vocabulary import register_process_state

__layer__ = "policy"


class AllToolsBut(frozenset):
    """A block that holds every tool but the few named, so one that comes later is blocked by itself. As a set it has
    one member, that says so, for whoever compares or lists blocks."""

    def __new__(cls, allowed: Iterable[str]) -> "AllToolsBut":
        allowed = frozenset(allowed)
        block = super().__new__(cls, (f"every tool but {', '.join(sorted(allowed))}",))
        block.allowed = allowed
        return block

    def __contains__(self, name: object) -> bool:
        return name not in self.allowed

    def __or__(self, more: Any) -> "AllToolsBut":
        return AllToolsBut(name for name in self.allowed if name not in more)

    __ror__ = __or__


def as_block(names: Iterable[Any] | None) -> frozenset[str]:
    """``names`` as the set a run's block is asked by; an :class:`AllToolsBut` stays one."""

    if isinstance(names, AllToolsBut):
        return names
    return frozenset(str(name) for name in (names or ()) if name)


@dataclass(frozen=True)
class BlockToken:
    """What :meth:`ToolBlockStore.reset` needs to undo one :meth:`ToolBlockStore.bind`."""

    block: frozenset[str]
    previous: dict[str, frozenset[str] | None]
    context: Token


class ToolBlockStore:
    """Every live run's block: one per session id it bound, and the binding run's own context as the fallback.

    The store owns its lock, its session map and its context variable; nothing else writes them.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_session: dict[str, frozenset[str]] = {}
        self._run_block: ContextVar[frozenset[str]] = ContextVar("eternia_run_tool_block", default=frozenset())

    def bind(self, names: Iterable[Any] | None, *, session_ids: Iterable[Any] = ()) -> BlockToken:
        """Bind ``names`` as the block for ``session_ids`` and for this context, until :meth:`reset`.

        The one write path: :func:`bound_tool_block` goes through it.
        """

        block = as_block(names)
        ids = tuple(dict.fromkeys(str(sid) for sid in session_ids if sid))
        context = self._run_block.set(block)
        with self._lock:
            previous = {sid: self._by_session.get(sid) for sid in ids}
            self._by_session.update(dict.fromkeys(ids, block))
        return BlockToken(block, previous, context)

    def reset(self, token: BlockToken) -> None:
        """Restore each session's previous binding, so an overlapping run's block survives."""

        with self._lock:
            for sid, before in token.previous.items():
                if before is None:
                    self._by_session.pop(sid, None)
                else:
                    self._by_session[sid] = before
        self._run_block.reset(token.context)

    def blocked_for(self, session_id: Any = None) -> frozenset[str]:
        if session_id:
            with self._lock:
                found = self._by_session.get(str(session_id))
            if found is not None:
                return found
        return self._run_block.get()

    def clear(self) -> None:
        """Forget every session's binding (a fresh import's state; a context's own binding ends with it)."""

        with self._lock:
            self._by_session.clear()


#: The process's one store: the hooks see only a session id, so every run binds here.
RUN_TOOL_BLOCKS = ToolBlockStore()
register_process_state(__name__, RUN_TOOL_BLOCKS.clear, holds=("RUN_TOOL_BLOCKS",))


@contextmanager
def bound_tool_block(names: Iterable[Any] | None, *, session_ids: Iterable[Any] = ()) -> Iterator[frozenset[str]]:
    """Bind ``names`` as the block for ``session_ids`` and for this context, for the ``with`` body.

    A session's previous binding is restored on exit, so a nested or overlapping run on
    the same session never leaves the other's block behind.
    """

    token = RUN_TOOL_BLOCKS.bind(names, session_ids=session_ids)
    try:
        yield token.block
    finally:
        RUN_TOOL_BLOCKS.reset(token)


def blocked_tools_for(session_id: Any = None) -> frozenset[str]:
    """The block bound for ``session_id``, else the current run's, else nothing."""

    ended = ended_grant()  # a helper that outlived the turn its wider right was for
    return RUN_TOOL_BLOCKS.blocked_for(session_id) | (ended.block_after if ended else frozenset())


#: What the look back after the turn of this context asks of each call: whether it may no longer run.
_LOOK_BACK: ContextVar[Callable[[str], bool] | None] = ContextVar("eternia_look_back_refuses", default=None)


@contextmanager
def look_back_asks(refuses: Callable[[str], bool]) -> Iterator[None]:
    """The look back copies its turn's context and runs when the turn is over, maybe much later. ``refuses(name)`` is
    asked at each of its calls: what the person changed since then counts."""

    token = _LOOK_BACK.set(refuses)
    try:
        yield
    finally:
        _LOOK_BACK.reset(token)


def look_back_refuses(name: str) -> bool:
    """Whether the call is the look back's and what the person set since its turn no longer allows it."""
    from tools.skill_provenance import is_background_review

    return (asks := _LOOK_BACK.get()) is not None and is_background_review() and asks(name)


def tool_definition_name(entry: Any) -> str:
    """A tool definition's name in the chat, Responses or Anthropic payload shape."""

    if not isinstance(entry, dict):
        return ""
    inner = entry.get("function")
    target = inner if isinstance(inner, dict) else entry
    return str(target.get("name") or "")


def own_tool_name(entry: Any) -> str:
    """The name Hermes knows a built request's tool by. The wire may spell it otherwise: a Claude sign-in sends
    ``mcp__tool_search`` (and ``session_search`` as ``chat_history_lookup``), OpenAI and xAI ``hermes_tool_search``."""

    name = tool_definition_name(entry)
    if name.startswith("mcp__"):
        from agent_runtime.upstream_doors import claude_own_tool_name
        from tools.tool_labels import BRIDGE_TOOL_NAMES

        return claude_own_tool_name(name, BRIDGE_TOOL_NAMES)
    if name.startswith("hermes_"):
        from agent_runtime.upstream_doors import openai_tool_aliases

        return openai_tool_aliases().get(name, name)
    return name


def drop_blocked_request_tools(request: Any, *, session_id: Any = None) -> dict[str, Any] | None:
    """The provider kwargs without the session's blocked tool definitions, or None if unchanged. With none left, what is
    said about tools goes too: a strict provider refuses an empty list."""

    if not isinstance(request, dict) or not isinstance(request.get("tools"), list):
        return None
    block = blocked_tools_for(session_id)
    if not block:
        return None
    tools = [entry for entry in request["tools"] if own_tool_name(entry) not in block]
    if len(tools) == len(request["tools"]):
        return None
    kept = {**request, "tools": tools} if tools else {
        key: value for key, value in request.items() if key not in ("tools", "tool_choice", "parallel_tool_calls")}
    if not any(isinstance(entry, dict) and entry.get("type") == "clock" for entry in tools):
        from agent_runtime.upstream_doors import fixed_effort_without_the_clock

        # OpenAI refuses an effort that lasts over turns where its clock is not offered.
        # MUTATION: leave it out and test_an_effort_that_needs_the_clock_goes_with_it reddens.
        fixed_effort_without_the_clock(kept)
    return kept


def prune_agent_tools(agent: Any, names: Iterable[Any] | None) -> None:
    """Drop ``names`` from a constructed agent's tool list and valid-name set, once."""

    block = as_block(names)
    tools = getattr(agent, "tools", None)
    if not block or not isinstance(tools, list):
        return
    kept = [entry for entry in tools if tool_definition_name(entry) not in block]
    if len(kept) != len(tools):
        agent.tools = kept
    valid = getattr(agent, "valid_tool_names", None)
    if isinstance(valid, (set, frozenset)):
        agent.valid_tool_names = {name for name in valid if name not in block}
    # Resolved at construction from the unpruned set (agent_init._load_tools).
    if "kanban_show" in block and hasattr(agent, "_kanban_worker_guidance"):
        agent._kanban_worker_guidance = ""


def reprune_turn_agent(session_id: Any = None) -> None:
    """Re-apply the run's block to the turn's bound agent before a provider request.

    A mid-session registry refresh (``tools/mcp_tool_agent.py`` re-derives ``agent.tools``
    and ``valid_tool_names`` through ``get_tool_definitions``) brings blocked names back; the
    wire filter and ``pre_tool_call`` still hold, but upstream's guidance and review nudges
    read the agent's own set. Pruning again at every request keeps that set blocked.
    """

    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    if agent is None:
        return
    prune_agent_tools(agent, blocked_tools_for(session_id or getattr(agent, "session_id", None)))


__all__ = [
    "AllToolsBut",
    "BlockToken",
    "RUN_TOOL_BLOCKS",
    "ToolBlockStore",
    "as_block",
    "blocked_call_message",
    "blocked_tools_for",
    "bound_tool_block",
    "drop_blocked_request_tools",
    "look_back_asks",
    "look_back_refuses",
    "own_tool_name",
    "prune_agent_tools",
    "reprune_turn_agent",
    "tool_definition_name",
]
