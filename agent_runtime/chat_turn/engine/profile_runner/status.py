"""The profile a run is bound to, looked up by name."""

from __future__ import annotations

from hermes_cli.profiles import get_profile_dir, normalize_profile_name, profile_exists
from agent_runtime.install_roots import PersonaProfileBinding

__layer__ = "policy"

__all__ = ["_binding_for_profile"]


def _binding_for_profile(profile: str | None) -> PersonaProfileBinding:
    if not profile:
        return PersonaProfileBinding(
            persona_id="profile_runner",
            hermes_profile=None,
            profile_home=None,
            readiness="ready",
            summary="inherits active Hermes profile",
        )
    name = normalize_profile_name(profile)
    if not profile_exists(name):
        return PersonaProfileBinding(
            persona_id="profile_runner",
            hermes_profile=name,
            profile_home=None,
            readiness="missing_profile",
            summary=f"Hermes profile '{name}' does not exist",
        )
    return PersonaProfileBinding(
        persona_id="profile_runner",
        hermes_profile=name,
        profile_home=get_profile_dir(name),
        readiness="ready",
        summary="profile exists",
    )
