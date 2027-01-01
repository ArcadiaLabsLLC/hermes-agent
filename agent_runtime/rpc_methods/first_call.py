"""A feature's function named to a verb family and loaded when it is first called.

The serve's greeting lists every call, so it registers them all; a family that imported its feature at the top would
load the whole feature for a name in that list.
"""

from __future__ import annotations

from collections.abc import Callable
from types import ModuleType
from typing import Any

__layer__ = "lanes"
__all__ = ["first_call"]


def first_call(door: ModuleType, name: str) -> Callable[..., Any]:
    """*door*'s *name*, loaded at the first call, on the thread that makes it. A name the door does not publish fails
    here, when the family registers."""
    if name not in door.__all__:
        raise ImportError(f"{door.__name__} publishes no {name}")

    def call(*args: Any, **kwargs: Any) -> Any:
        return getattr(door, name)(*args, **kwargs)

    return call
