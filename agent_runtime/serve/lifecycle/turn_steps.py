"""What a turn computes as it begins and ends, as named steps of an Insights recording, and what of it is asked once.

A turn's model request and its tools are steps already. These are the rest: upstream's own parts, each at the one
function that does it, so a recording says which of them a first and a later turn spend their time on. Nobody records:
each costs a look at one name."""

from __future__ import annotations

from collections.abc import Callable
import functools
import logging
from typing import Any

from agent_runtime.observability import work_step
from agent_runtime.store import its_turn_is_over
from agent_runtime.vocabulary import function_in, one_reading, read_once, when_whole

__layer__ = "lanes"
__all__ = ["name_a_turns_steps"]

_STEPS = (
    ("gateway.run_turn", "GatewayTurnMixin._run_agent_display_settings", "turn settings"),
    ("gateway.run_turn_prepare", "GatewayTurnPrepareMixin._resolve_session_agent_runtime", "model and key"),
    ("gateway.session_execution", "GatewaySessionAgentMixin._resolve_turn_agent", "agent made or kept"),
    ("agent.conversation_loop", "build_turn_context", "message made ready"),
    ("agent.conversation_loop", "_run_conversation_turn", "conversation"),
    ("hermes_cli.plugins_dispatch", "PluginDispatchMixin._invoke_hook_callback", "plugin hook"),
    ("gateway.session_local_inventory", "publish_settled_info", "chat page told"),
    ("gateway.session_settlement_recovery", "commit_and_publish", "answer saved"),
)
#: Settings that are resolved for one question, several times over: who asks within it shares the folders and sign-ins read.
_ASKED_ONCE = frozenset({"GatewayTurnMixin._run_agent_display_settings", "GatewayTurnPrepareMixin._resolve_session_agent_runtime"})
#: The last of them: what the first turn of a process loaded is known then (``first_turn_loads``).
_A_TURNS_END = "commit_and_publish"
_HERE = "_a_named_step"


def name_a_turns_steps() -> None:
    """Called at each profile's registration; takes hold once a process."""
    for module, name, step in _STEPS:
        when_whole(module, ("a turn's step", name), functools.partial(_wrap, name, functools.partial(_step, name, step)))
    when_whole("tools.toolsets", "one-look-at-a-sign-in", functools.partial(_wrap, "_xai_credentials_present", _once))


def _wrap(name: str, around: Callable[[Any], Any], module: Any) -> None:
    try:
        owner, last, function, wrapper = function_in(module, name)
    except LookupError:
        logging.getLogger(__name__).warning("a turn's step has no name in a recording: %s is gone", name)
        return
    if hasattr(function, _HERE):
        return
    wrapped = around(function)
    setattr(wrapped, _HERE, True)
    setattr(owner, last, wrapper(wrapped) if wrapper else wrapped)


def _step(name: str, step: str, function: Any) -> Any:
    @functools.wraps(function)
    def in_its_step(*args: Any, **kwargs: Any) -> Any:
        with work_step(step):
            if name not in _ASKED_ONCE:
                answer = function(*args, **kwargs)
                if name == _A_TURNS_END:
                    its_turn_is_over()
                return answer
            with one_reading():
                return function(*args, **kwargs)

    return in_its_step


def _once(present: Any) -> Any:
    """Whether this home has a sign-in or a key for xAI. Outside one question it is asked anew, and the three files that
    takes are then one question of their own: where they lie is worked out once."""
    from hermes_constants import hermes_home_key

    @functools.wraps(present)
    def asked() -> bool:
        # MUTATION: leave the block out and the test counts the folders worked out for each file.
        with one_reading():
            return read_once(("xai sign-in", hermes_home_key()), present)

    return asked
