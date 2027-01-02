"""Times what a chat owner's start does inside upstream's own functions, for the record of it that Insights reads
(``agent_runtime.observability.start_record``). Upstream's files stay as they are. Stdlib only.
"""

from __future__ import annotations

import functools
import importlib.abc
import inspect
import logging
import sys
import time

from agent_runtime.observability import first_reached, import_marks_from, loads_from, start_reached, start_step, start_was, step_ended, waits_from
from agent_runtime.vocabulary import function_in, on_import, when_whole
from hermes_cli.fork_install import boot_clock, spent


def _timed(name: str):
    def around(function):
        if inspect.iscoroutinefunction(function):
            @functools.wraps(function)
            async def timed(*args, **kwargs):
                with start_step(name):
                    return await function(*args, **kwargs)
        else:
            @functools.wraps(function)
            def timed(*args, **kwargs):
                with start_step(name):
                    return function(*args, **kwargs)
        return timed

    return around


def _timed_once_a_sweep(discover):
    """Every reader of the plugins asks for the sweep; only one that has not run yet takes time."""

    @functools.wraps(discover)
    def sweep(self, force: bool = False):
        if self._discovered and not force:
            return discover(self, force)
        with start_step("plugins"):
            return discover(self, force)

    return sweep


def _reached(name: str):
    def around(function):
        @functools.wraps(function)
        def reaching(*args, **kwargs):
            answer = function(*args, **kwargs)
            start_reached(name)
            return answer

        return reaching

    return around


#: Module, function, and what times it. Upstream's own, so one it renames loses its step and nothing else.
WATCHED = (
    ("hermes_cli.post_update", "run_steps", _timed("after an update")),
    ("hermes_cli.plugins", "PluginManager.discover_and_load", _timed_once_a_sweep),
    ("gateway.run", "load_gateway_config_for_runner", _timed("profiles")),
    ("gateway.run_bootstrap", "_start_gateway_reserve_profiles", _timed("profiles")),
    ("gateway.run_runtime", "pin_launch_store", _timed("stores")),
    ("gateway.run_runtime", "_prewarm_profile_stores", _timed("stores")),
    ("gateway.run_bootstrap", "_start_gateway_start_control_socket", _timed("control line")),
    ("gateway.run_bootstrap", "_start_gateway_listener_and_runner", _timed("listener")),
    ("gateway.run_startup", "GatewayStartupMixin._warm_turn_prerequisites", _timed("engine")),
    ("gateway.run_runtime", "publish_gateway_runtime_ready", _reached("chats ready")),
)
#: The two large imports of a chat owner after the program's own.
IMPORTS = {"gateway.run": "chat code", "tui_gateway.ws": "connection code"}


def _hear_the_first_word(module) -> None:
    """Around the function that hands on an answer, until it did so once: after that the original's own stands there again."""
    try:
        owner, name, function, _wrapper = function_in(module, "StreamDeliveryMixin._fire_stream_delta")
    except LookupError:
        logging.getLogger(__name__).warning("the start's record lacks the first word: who hands it on is gone")
        return

    @functools.wraps(function)
    def sent(self, text):
        answer = function(self, text)
        if text:
            if (loads := sys.modules.get("hermes_cli.fork_install.load_watch")) is not None:
                loads.note_first_word()
            first_reached("first word")
            # MUTATION: leave it there and test_the_first_word_is_heard_once_and_then_nobody_listens finds it around every word.
            if vars(owner).get(name) is sent:
                setattr(owner, name, function)
        return answer

    setattr(owner, name, sent)


class _SeesImportsBegin(importlib.abc.MetaPathFinder):
    """Finds nothing: it is asked before the module is looked for, and the step ends where the import does."""

    def __init__(self) -> None:
        self.open: dict[str, list] = {}

    def find_spec(self, name, path=None, target=None):
        if name in IMPORTS and name not in self.open:
            self.open[name] = start_was(IMPORTS[name], time.monotonic(), None)

    def ended(self, name: str) -> None:
        if (step := self.open.get(name)) is not None and step[2] is None:
            step_ended(step)


def watch_the_start() -> None:
    """Once a process, before any of these modules is imported."""

    import_marks_from(boot_clock.boot_marks, lambda: boot_clock.LOOKS, spent.look, spent.STEP_US)
    if any(isinstance(finder, _SeesImportsBegin) for finder in sys.meta_path):
        return
    if (loads := sys.modules.get("hermes_cli.fork_install.load_watch")) is not None:  # Eternia asked what loading costs
        loads_from(loads.what_loading_cost)
        if (waits := loads.waits) is not None:
            waits_from(waits.told, waits.columns, waits.reached)
            when_whole("asyncio.base_events", "waits", waits.around_asyncio)
            when_whole("sqlite3", "waits", waits.around_sqlite)
    on_import("agent.stream_delivery", "first word", _hear_the_first_word)
    for module, qualname, around in WATCHED:
        on_import(module, ("start", qualname), functools.partial(_watch, qualname, around))
    sees = _SeesImportsBegin()
    for module in IMPORTS:
        on_import(module, "start-import", lambda _module, name=module: sees.ended(name))
    sys.meta_path.insert(1, sees)  # behind the one that ``on_import`` put first


def _watch(qualname: str, around, module) -> None:
    try:
        owner, name, function, _wrapper = function_in(module, qualname)
    except LookupError:
        logging.getLogger(__name__).warning("the start's record lacks a step: %s is gone", qualname)
        return
    setattr(owner, name, around(function))
