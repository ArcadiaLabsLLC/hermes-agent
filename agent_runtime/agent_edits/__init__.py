"""Applies a reviewed change to an agent: its name, guidance, settings, art, files or bound profile.

The door of the fork feature ``agent-edits``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import one another, never this door. The edit vocabulary, the
operator guidance, the signed receipts and the placement check are read through the door of ``agents``. Its modules:

- ``admission``: reviews a proposed agent edit (profile, settings, art, avatar, files, copy, place, delete)
  and issues the signed review (``runtime.agent.edit.preview``).
- ``apply``: the one checked write boundary: applies a reviewed edit section by section and replays a settled one.
- ``copy``: applies a reviewed edit to a new named duplicate of the agent, leaving the source seat in place.
- ``settings``: writes an agent's model and skill settings to the exact persona or instance after admission.
- ``persona_profile_binding``: the persona to Hermes-profile binding, the one door that moves it.
- ``profile_rebind_report``: what a binding resolves to: its files and the realm artifacts a rebind moves.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it.
_LAZY_EXPORTS: dict[str, str] = {
    "apply_agent_edit": "agent_runtime.agent_edits.apply",
    "authorize_definition_file": "agent_runtime.agent_edits.apply",
    "binding_files": "agent_runtime.agent_edits.profile_rebind_report",
    "exact_persona_settings_target": "agent_runtime.agent_edits.settings",
    "PersonaProfileRebindError": "agent_runtime.agent_edits.persona_profile_binding",
    "preview_agent_edit": "agent_runtime.agent_edits.admission",
    "REBIND_EVENT_TYPE": "agent_runtime.agent_edits.persona_profile_binding",
    "rebind_persona_profile": "agent_runtime.agent_edits.persona_profile_binding",
    "write_model_settings": "agent_runtime.agent_edits.settings",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
