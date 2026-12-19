"""This machine's persona config reads for realm sync: the raw ``config.yaml`` overrides and the resolved persona records."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent_runtime.vocabulary import yaml_io

from hermes_constants import get_config_path

__layer__ = "stores"

__all__ = [
    "load_raw_config",
    "raw_persona_overrides",
    "resolved_persona_records",
]


def raw_persona_overrides(config: Any) -> dict[str, Any]:
    """``agent_runtime.personas`` out of a parsed ``config.yaml`` mapping."""

    if not isinstance(config, dict):
        return {}
    runtime = config.get("agent_runtime")
    if not isinstance(runtime, dict):
        return {}
    personas = runtime.get("personas")
    return dict(personas) if isinstance(personas, dict) else {}


def load_raw_config(config_path: Path | None = None) -> dict[str, Any]:
    path = Path(config_path) if config_path is not None else get_config_path()
    try:
        loaded = yaml_io.load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml_io.YAMLError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def resolved_persona_records(config_path: Path | None = None) -> dict[str, Any]:
    """The resolved persona records — ``config.ensure_persisted_personas``, the
    same roster the publish projects — keyed by id."""

    from agent_runtime.store import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas

    return {
        persona.id: persona
        for persona in ensure_persisted_personas(load_agent_runtime_config(config_path))
    }
