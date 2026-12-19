"""The prompt observability reads: an agent's prompt revision token and the installed skill catalog."""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_READ
from agent_runtime.serve.rpc.serve_rpc.protocol import RpcContext
from agent_runtime.serve.rpc.serve_rpc.registry import method
from agent_runtime.serve.rpc.serve_rpc.account_fence import InstancePlaces, access_check
from agent_runtime.serve.rpc.serve_rpc.read_frames import (
    fence, list_read, one_item,
)

__layer__ = "lanes"

__all__ = [
    "_runtime_prompt_observability_revision",
    "_runtime_skills_installed_get",
    "_runtime_skills_installed_list",
]


@method("runtime.prompt_observability.revision", tier=TIER_READ)
def _runtime_prompt_observability_revision(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """One agent's prompt revision: ``{revision: {persona_instance_id, session_id, context_id, system_prompt_hash,
    revision}}``; re-read ``runtime.prompt_observability.agent`` when ``revision`` moves."""

    def read(instance_id: str) -> dict | None:
        from agent_runtime.prompt_observability import read_prompt_revision

        from agent_runtime.serve.rpc.serve_rpc.chat_prompt_context import artifact_reader

        fence(rid, InstancePlaces(access_check(params, context)).answer(instance_id), "instance_id", instance_id,
               readable_missing=True)
        return read_prompt_revision(instance_id, reader=artifact_reader(params, context))

    return one_item(rid, params, context, "runtime.prompt_observability.revision", "revision", "instance_id", read)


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
