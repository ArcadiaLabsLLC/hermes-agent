"""Where a skill comes from and whether it may load here: a root's provenance, the turn's skill surface and
mode, and a manifest's declared surfaces, modes and load policy."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterator

from hermes_constants import get_skills_dir
from agent_runtime.install_roots import get_shared_skills_dir
from agent_runtime.skills.frontmatter import cached_skill_frontmatter
from agent_runtime.skills.scan import resolved_path

__layer__ = "stores"

_SKILL_RUNTIME_SURFACE: ContextVar[str | None] = ContextVar(
    "hermes_skill_runtime_surface", default=None
)

_SKILL_RUNTIME_ROOT_NODE_MODE: ContextVar[bool] = ContextVar(
    "hermes_skill_runtime_root_node_mode", default=False
)


@contextmanager
def skill_runtime_scope(
    *, surface: str | None, root_node_mode: bool = False
) -> Iterator[None]:
    """Bind the active skill surface/mode for prompt and tool enforcement."""

    surface_token = _SKILL_RUNTIME_SURFACE.set(surface)
    mode_token = _SKILL_RUNTIME_ROOT_NODE_MODE.set(bool(root_node_mode))
    try:
        yield
    finally:
        _SKILL_RUNTIME_ROOT_NODE_MODE.reset(mode_token)
        _SKILL_RUNTIME_SURFACE.reset(surface_token)


def current_skill_runtime_context() -> tuple[str | None, bool]:
    """Return the active surface/mode, or ``(None, False)`` outside a lane."""

    return _SKILL_RUNTIME_SURFACE.get(), _SKILL_RUNTIME_ROOT_NODE_MODE.get()


def resolve_skill_runtime_defaults(
    skill_surface: str | None, skill_root_node_mode: bool | None,
) -> tuple[str | None, bool]:
    """Fill only unset prompt arguments from the current skill scope."""
    ambient_surface, ambient_mode = current_skill_runtime_context()
    if skill_surface is None:
        skill_surface = ambient_surface
    if skill_root_node_mode is None:
        skill_root_node_mode = ambient_mode
    return skill_surface, skill_root_node_mode


def skill_source_kind(root: Path) -> str:
    """Classify a resolver root without exposing its absolute path on wire."""

    resolved = resolved_path(root)
    if resolved == resolved_path(get_skills_dir()):
        return "profile_local"
    if resolved == resolved_path(get_shared_skills_dir()):
        return "shared_core"
    return "external"


def _hermes_block(frontmatter: Any) -> dict[str, Any]:
    """``metadata.hermes`` of a manifest, or ``{}`` (a skill authored for another runtime degrades to defaults:
    this runs for every skill in the shared root on every prompt-observability build, so one foreign manifest
    must not take down the whole lane)."""
    metadata = frontmatter.get("metadata") if isinstance(frontmatter, dict) else {}
    hermes = metadata.get("hermes") if isinstance(metadata, dict) else {}
    return hermes if isinstance(hermes, dict) else {}


def _declared_list(value: Any) -> list[Any]:
    """A declared ``surfaces`` / ``modes`` value as a list (one string is one entry; anything else none)."""
    if isinstance(value, str):
        return [value]
    return list(value) if isinstance(value, (list, tuple, set)) else []


def skill_runtime_snapshot_metadata(frontmatter: dict) -> dict:
    """Project the fork runtime metadata into the upstream skill snapshot."""
    metadata = frontmatter.get("metadata") if isinstance(frontmatter, dict) else {}
    hermes = metadata.get("hermes") if isinstance(metadata, dict) else {}
    if not isinstance(hermes, dict):
        return {}
    return {
        "surfaces": _declared_list(hermes.get("surfaces") or []),
        "modes": _declared_list(hermes.get("modes") or []),
        "load_policy": str(hermes.get("load_policy") or "explicit"),
    }


def skill_frontmatter_runtime_compatibility(
    frontmatter: dict[str, Any] | None,
    *,
    surface: str,
    root_node_mode: bool = False,
) -> dict[str, Any]:
    """Evaluate surface/mode compatibility from parsed skill frontmatter."""

    hermes = _hermes_block(frontmatter)
    allowed_surfaces = {str(item) for item in _declared_list(hermes.get("surfaces"))}
    allowed_modes = {str(item) for item in _declared_list(hermes.get("modes"))}
    load_policy = str(hermes.get("load_policy") or "explicit")
    active_mode = "root_node" if root_node_mode else "standard"
    if allowed_surfaces and surface not in allowed_surfaces:
        return {"compatible": False, "reason": "surface_not_supported", "load_policy": load_policy}
    if allowed_modes and active_mode not in allowed_modes:
        return {"compatible": False, "reason": "mode_not_supported", "load_policy": load_policy}
    return {
        "compatible": True,
        "reason": "compatible",
        "surface": surface,
        "mode": active_mode,
        "load_policy": load_policy,
    }


def skill_manifest_compatibility(
    skill_md: Path, *, surface: str, root_node_mode: bool = False
) -> tuple[str, dict[str, Any]]:
    """``(name, verdict)`` for one ``SKILL.md`` on disk: the declared ``name`` (else
    its directory's), and :func:`skill_frontmatter_runtime_compatibility` over its
    cached frontmatter. The persona seed's line 5 asks this per skill."""

    frontmatter = cached_skill_frontmatter(skill_md)
    name = str(frontmatter.get("name") or "").strip() or skill_md.parent.name
    return name, skill_frontmatter_runtime_compatibility(
        frontmatter, surface=surface, root_node_mode=root_node_mode
    )


def skill_runtime_compatibility(
    candidate: Any,
    *,
    surface: str,
    root_node_mode: bool = False,
    preparation_epoch=None,
) -> dict[str, Any]:
    """Evaluate declared surface/mode compatibility for a resolved skill (a ``SkillResolutionCandidate``,
    or ``None`` when the name did not resolve)."""

    if candidate is None:
        return {"compatible": False, "reason": "unresolved"}
    frontmatter = (preparation_epoch.frontmatter(candidate.skill_md)
                   if preparation_epoch is not None else cached_skill_frontmatter(candidate.skill_md))
    return skill_frontmatter_runtime_compatibility(
        frontmatter,
        surface=surface,
        root_node_mode=root_node_mode,
    )


__all__ = [
    "current_skill_runtime_context", "resolve_skill_runtime_defaults", "skill_frontmatter_runtime_compatibility",
    "skill_manifest_compatibility", "skill_runtime_compatibility", "skill_runtime_scope", "skill_runtime_snapshot_metadata", "skill_source_kind",
]
