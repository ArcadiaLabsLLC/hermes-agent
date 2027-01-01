"""Where an agent's turn stands back while a person waits (``vocabulary.stand_back``): at each word it writes out, each
text whose secrets are hidden and each plugin's hook, which together come every few milliseconds of a turn's computing.
Upstream's files stay as they are; a place it renames is one place less."""

from __future__ import annotations

import functools
import logging
from typing import Any

from agent_runtime.vocabulary import function_in, give_way, when_whole

__layer__ = "lanes"
__all__ = ["turns_stand_back"]

_PLACES = (
    ("agent.stream_delivery", "StreamDeliveryMixin._fire_stream_delta"),
    ("agent.redact", "redact_credential_shapes"),
    ("hermes_cli.plugins_dispatch", "PluginDispatchMixin._invoke_hook_callback"),
)
_HERE = "_stands_back"


def turns_stand_back() -> None:
    """Called at each profile's registration; takes hold once a process."""
    for module, name in _PLACES:
        when_whole(module, ("stands back", name), functools.partial(_put_it_there, name))


def _put_it_there(name: str, module: Any) -> None:
    try:
        owner, last, function, wrapper = function_in(module, name)
    except LookupError:
        logging.getLogger(__name__).warning("turns do not stand back at %s: it is gone", name)
        return
    if hasattr(function, _HERE):
        return

    @functools.wraps(function)
    def standing_back(*args: Any, **kwargs: Any) -> Any:
        give_way()
        return function(*args, **kwargs)

    setattr(standing_back, _HERE, True)
    # A class method stays one. MUTATION: put the function there alone and test_each_place_still_does_its_work has no tool.
    setattr(owner, last, wrapper(standing_back) if wrapper else standing_back)
