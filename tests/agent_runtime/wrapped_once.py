"""What lies around one of the original's functions, outermost first. By name: a wrapper copies the marks of the one below."""

from __future__ import annotations

from types import ModuleType

from agent_runtime.vocabulary import function_in


def layers(module: ModuleType, name: str) -> list[str]:
    function, found = function_in(module, name)[2], []
    while function is not None:
        found.append(function.__code__.co_name)
        function = getattr(function, "__wrapped__", None)
    return found
