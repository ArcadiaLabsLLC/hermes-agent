"""Which profile home an agent's persona runs in, and the secrets an unscoped read in a run resolves from.

Both are facts about where this install keeps a profile, read by agents, the providers, MCP admission, the chat turn
and the serve; they moved down from ``agent_readiness.profile_context`` (lane w1220k-hmdevices) so those features read
them from below. Binding a run to a profile (``persona_profile_context``) stays with agents.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from hermes_cli.profiles import get_profile_dir, normalize_profile_name, profile_exists
from hermes_constants import get_default_hermes_root

from .profile_home import PersonaProfileBinding

__layer__ = "stores"

__all__ = ["profile_secret_fallback", "resolve_persona_profile"]


def resolve_persona_profile(persona) -> PersonaProfileBinding:
    """Which profile home a persona runs in: path arithmetic over the profiles folder, read now."""

    from agent_runtime.vocabulary import read_once

    # The profiles folder is the program's own, whatever profile is bound meanwhile (``get_default_hermes_root``).
    return read_once(("profile home", str(get_default_hermes_root()), persona.id, persona.hermes_profile),
                     lambda: _resolved_profile(persona))


def _resolved_profile(persona) -> PersonaProfileBinding:

    if not persona.hermes_profile:
        return PersonaProfileBinding(
            persona_id=persona.id,
            hermes_profile=None,
            profile_home=None,
            readiness="ready",
            summary="inherits active Harness profile",
        )
    name = normalize_profile_name(persona.hermes_profile)
    if not profile_exists(name):
        return PersonaProfileBinding(
            persona_id=persona.id,
            hermes_profile=name,
            profile_home=None,
            readiness="missing_profile",
            summary=f"Hermes profile '{name}' does not exist",
        )
    home = get_profile_dir(name)
    return PersonaProfileBinding(
        persona_id=persona.id,
        hermes_profile=name,
        profile_home=home,
        readiness="ready",
        summary="profile exists",
    )


@contextmanager
def profile_secret_fallback(profile_home: Path | str | None) -> Iterator[None]:
    """The secrets an unscoped read in this run resolves from once the serve multiplexes.

    The first session a gateway opens on another profile's store flips its process to fail-closed multi-profile
    hosting (``tui_gateway.server._profile_home`` -> ``activate_multi_profile_hosting``). From then on
    ``get_secret`` raises ``UnscopedSecretError`` on every read with no secret scope bound, and a run's
    work outside the engine's own turn (the runner's runtime resolve, provider refusal records) had none:
    the turn after an agent request's first turn on a second profile was refused "provider unavailable"
    (RT-FU-A-HELPERS-FIXTURE-TURN-AND-A-QUEUED-FOLLOW-UP-ARE-REFUSED-AS-PROVIDER-UNAVAILABLE).

    The run's profile owns its secrets, exactly as the engine binds them around its own turn
    (``tui_gateway.model_switch._profile_runtime_scope_tokens``): the launch profile's own mapping for the
    serve's home (``profile_home`` None), else that profile's own files (``owner_secret_scope``), never
    another profile's and never the ambient ``os.environ``. It rides upstream's fail-closed fallback
    (``agent.secret_scope.set_launch_body_scope``): consulted only while multiplexing is on and no scope is
    bound, so a single-profile serve reads exactly what it read before and a bound scope still wins.
    """

    from agent.secret_scope import reset_launch_body_scope, set_launch_body_scope
    from hermes_constants import get_process_hermes_home

    home = Path(profile_home) if profile_home else get_process_hermes_home()
    built: list[Any] = []

    def resolve() -> Any:
        if not built:
            from tui_gateway.launch_profile_policy import owner_secret_scope

            built.append(owner_secret_scope(home))
        return built[0]

    token = set_launch_body_scope(resolve)
    try:
        yield
    finally:
        reset_launch_body_scope(token)
