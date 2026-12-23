"""``hermes harness init`` and ``install-harness-skills``: the store and skill bootstrap verbs.

Separate from ``runtime_commands`` so that module stays under the ceiling; both
verbs write the harness store or the skill roots once, at setup.
"""

from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import asdict
import sys
from typing import Any

from agent_runtime.agents import seed_all_persona_profiles, shipped_agent, sync_shipped_agents
from agent_runtime.vocabulary import emit_json
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.agents import ensure_persisted_personas
from agent_runtime.workspaces import ensure_default_scope
from agent_runtime.agent_lifecycle import seed_fresh_install_persona
from agent_runtime.skills import sync_harness_skills
from hermes_cli.fork_postinstall import ensure_base_profile_runtime_config
from hermes_cli.harness_parts.errors import emit_harness_error

__layer__ = "lanes"
__all__ = [
    "_cmd_init",
    "init_harness_store",
    "_cmd_install_harness_skills",
]


def init_harness_store() -> tuple[list[str], Any]:
    """``hermes harness init`` in this process: the base profile's runtime section, the shipped agents this root
    lacks, the shipped definitions refreshed, the default scope. Idempotent; the phone's entry calls it at boot
    (a phone runs no CLI), so a phone holds the same agents a desktop install does. Answers the persona ids and
    the default scope. Raises ``OSError`` or
    ``RuntimeError`` when the base profile cannot be provisioned."""
    # Profile provisioning can print progress; stdout carries the init result.
    with redirect_stdout(sys.stderr):
        ensure_base_profile_runtime_config()
    cfg = load_agent_runtime_config()
    # Every root gets the shipped agents it lacks (a user's own `neko` profile keeps Neko out).
    seed_fresh_install_persona(cfg)
    # A reference written under an older build takes this build's definition (owner
    # 2026-11-19: shipped agents always update; a local change is reset by the update).
    sync_shipped_agents()
    personas = ensure_persisted_personas(cfg)
    # The shipped ones' seed keys: the process-start sweep ran before a fresh root had them, and a phone runs none.
    seed_all_persona_profiles([p for p in personas if shipped_agent(p.id)])
    persona_ids = [p.id for p in personas]
    return persona_ids, ensure_default_scope(agent_ids=persona_ids)


def _cmd_init(args) -> int:
    try:
        persona_ids, scope = init_harness_store()
    except (OSError, RuntimeError) as exc:
        return emit_harness_error(exc, args=args, code="base_profile_config_unavailable")
    data = {"personas": persona_ids, "default_realm_id": scope.realm.id, "default_workspace_id": scope.workspace.id}
    if args.json:
        print(emit_json(data))
    else:
        # Personas are data: init places only the shipped agents a root lacks, so the
        # list is never empty after it; the old unconditional line rendered a
        # dangling "personas: " with nothing after it.
        print(
            f"Initialized harness personas: {', '.join(data['personas'])}"
            if data["personas"]
            else "Initialized harness: no personas provisioned (personas are data — add them with `harness persona`)"
        )
        print(f"Default scope: {scope.realm.name} / {scope.workspace.name}")
    return 0


def _cmd_install_harness_skills(args) -> int:
    from agent_runtime.agents import ensure_persisted_personas

    results = sync_harness_skills(personas=ensure_persisted_personas,
                                  active_profile_only=bool(getattr(args, "active_profile_only", False)))
    data = {"installed": [asdict(result) for result in results], "ok": all(result.ok for result in results)}
    if args.json:
        print(emit_json(data))
    else:
        for result in results:
            state = "updated" if result.changed else "ok"
            print(f"{result.skill}: {state}")
    return 0 if data["ok"] else 1
