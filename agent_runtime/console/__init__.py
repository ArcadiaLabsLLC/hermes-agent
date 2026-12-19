"""The Mission Control runtime strip, draft suggestions, one-shot text summaries and the diagnostics census (the harness doctor).

The door of the fork feature ``console``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders so far:

- ``hud/``: the Mission Control runtime strip (the situational HUD, capability and ambient blocks).
- ``drafts/``: Agent Console draft suggestions (the optional next-message draft, its settings, store and notices) and
  one-shot text summaries through the user's own model.
- ``doctor/``: the harness doctor (the diagnostics census, its probes and runner) and the downstream checks upstream's
  ``hermes doctor`` runs.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "_age_phrase": "agent_runtime.console.hud.hud",
    "_board_digest_for_workspace": "agent_runtime.console.hud.ambient",
    "_census_duplicate_placements": "agent_runtime.console.doctor.census",
    "_census_join_workspace": "agent_runtime.console.doctor.census",
    "_census_live_actor_bindings": "agent_runtime.console.doctor.census",
    "_check_gateway_launcher_interpreter": "agent_runtime.console.doctor.doctor_extensions",
    "_duplicate_placement_reason": "agent_runtime.console.doctor.census",
    "_persona_binding_report": "agent_runtime.console.doctor.probes",
    "_root_config_misplacement_report": "agent_runtime.console.doctor.probes",
    "ambient": "agent_runtime.console.hud.ambient",
    "capability_account": "agent_runtime.console.hud.capability_account",
    "capability_block_for_persona": "agent_runtime.console.hud.capability_account",
    "CAPABILITY_HUD_KEY": "agent_runtime.console.hud.fields",
    "CENSUS_REMEDIATION": "agent_runtime.console.doctor.census",
    "CHAT_PREFIX": "agent_runtime.console.drafts.service",
    "check_gateway_launcher": "agent_runtime.console.doctor.doctor_extensions",
    "clean_suggestion": "agent_runtime.console.drafts.next_message",
    "ConsoleSuggestions": "agent_runtime.console.drafts.service",
    "doctor": "agent_runtime.console.doctor",
    "doctor_detail_sources": "agent_runtime.console.doctor.run",
    "DoctorSection": "agent_runtime.console.doctor.model",
    "erase_suggestion_session": "agent_runtime.console.drafts.store:erase_session",
    "generate_suggestion": "agent_runtime.console.drafts.generation",
    "generation": "agent_runtime.console.drafts.generation",
    "HEALTH_DEFECT": "agent_runtime.console.doctor.model",
    "HEALTH_NOTICE": "agent_runtime.console.doctor.model",
    "HEALTH_OK": "agent_runtime.console.doctor.model",
    "HEALTH_UNKNOWN": "agent_runtime.console.doctor.model",
    "HUD_FIELDS": "agent_runtime.console.hud.fields",
    "installs_block": "agent_runtime.console.hud.ambient",
    "is_volatile_hud_key": "agent_runtime.console.hud.fields",
    "lane_workspace_for_instance": "agent_runtime.console.hud.ambient",
    "next_message": "agent_runtime.console.drafts.next_message",
    "ORPHAN_ACTOR_INSTANCE_UNKNOWN": "agent_runtime.console.doctor.census",
    "plugin_context": "agent_runtime.console.drafts.plugin_llm",
    "register_suggestion_task": "agent_runtime.console.drafts.generation",
    "register_summary_tasks": "agent_runtime.console.drafts.text_summary",
    "render_capability_block": "agent_runtime.console.hud.capability",
    "render_situational_hud_block": "agent_runtime.console.hud.hud",
    "resolve_capability_block": "agent_runtime.console.hud.capability",
    "resolve_situational_hud": "agent_runtime.console.hud.hud",
    "run_harness_doctor": "agent_runtime.console.doctor.run",
    "service": "agent_runtime.console.drafts.service",
    "SETTINGS_PREFIX": "agent_runtime.console.drafts.service",
    "single_process_probe": "agent_runtime.console.drafts.store",
    "SITUATIONAL_HUD_CAPABILITY_CAP": "agent_runtime.console.hud.fields",
    "situational_hud_for_instance": "agent_runtime.console.hud.ambient",
    "situational_hud_revision": "agent_runtime.console.hud.fields",
    "SITUATIONAL_HUD_ROSTER_CAP": "agent_runtime.console.hud.fields",
    "stable_hud_fields": "agent_runtime.console.hud.fields",
    "suggestion_home": "agent_runtime.console.drafts.settings",
    "SUGGESTION_OPERATIONS": "agent_runtime.console.drafts.service:OPERATIONS",
    "SuggestionRefused": "agent_runtime.console.drafts.settings",
    "suggestions_db": "agent_runtime.console.drafts.store",
    "SuggestionSettings": "agent_runtime.console.drafts.settings",
    "SuggestionStore": "agent_runtime.console.drafts.store",
    "summarize": "agent_runtime.console.drafts.text_summary",
    "SummaryRefused": "agent_runtime.console.drafts.text_summary",
    "text_summary": "agent_runtime.console.drafts.text_summary",
    "with_tool_surface": "agent_runtime.console.hud.capability",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
