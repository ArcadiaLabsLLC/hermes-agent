"""The two domain answers the seed is handed by its caller (install-roots reads no agent or office code)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from agent_runtime.vocabulary import AgentPersona

__layer__ = "lanes"

__all__ = ["SeedReaders"]


@dataclass(frozen=True, slots=True)
class SeedReaders:
    """``placed_instance_ids``: the instance ids the office under a store root places live.
    ``shipped_agent``: the build's reference for a shipped agent a record references, else ``None``."""

    placed_instance_ids: Callable[[Path], list[str]]
    shipped_agent: Callable[[AgentPersona], AgentPersona | None]
