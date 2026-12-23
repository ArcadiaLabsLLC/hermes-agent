"""The installed skill catalog's reads."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve_methods import RpcContext
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.read_frames import (
    list_read, one_item,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_skills_installed_get",
    "_runtime_skills_installed_list",
]


@method("runtime.skills.installed.list", tier=TIER_READ, takes_client_scope=False)
def _runtime_skills_installed_list(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """Every installed skill as a lean row, by name (install-wide, so unscoped)."""

    def read() -> dict:
        from agent_runtime.prompt_observability import read_installed_skill_list

        return {"skills": read_installed_skill_list()}

    return list_read(rid, params, context, "runtime.skills.installed.list", read)


@method("runtime.skills.installed.get", tier=TIER_READ)
def _runtime_skills_installed_get(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One installed skill's detail: the catalog row an agent's ``available_skills`` carries for it."""

    def read(skill: str) -> dict | None:
        from agent_runtime.prompt_observability import read_installed_skill

        return read_installed_skill(skill)

    return one_item(rid, params, context, "runtime.skills.installed.get", "skill", "skill", read)
