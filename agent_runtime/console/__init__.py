"""The Mission Control runtime strip, draft suggestions, one-shot text summaries, the diagnostics census (the harness doctor) and Eternia's app functions as agent tools.

The door of the fork feature ``console``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders so far:

- ``hud/``: the Mission Control runtime strip (the situational HUD, capability and ambient blocks).
- ``drafts/``: Agent Console draft suggestions (the optional next-message draft, its settings, store and notices) and
  one-shot text summaries through the user's own model.
- ``doctor/``: the harness doctor (the diagnostics census, its probes and runner) and the downstream checks upstream's
  ``hermes doctor`` runs.
- ``app_functions/``: Eternia's app functions offered to agents as tools, their answers, and who is calling (the
  invocation placement).
- ``supervision/``: the bundled Hermes supervising Eternia (its beats, the hang and crash policy, the relaunch and a
  handed-over game's watch and play sessions).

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
    "_write_game_record": "agent_runtime.console.supervision.game_watch",
    "ack": "agent_runtime.console.supervision.play_sessions",
    "always_loaded_app_function_tools": "agent_runtime.console.app_functions.launcher_app_functions",
    "ambient": "agent_runtime.console.hud.ambient",
    "answers_launcher_requests": "agent_runtime.console.app_functions.launcher_app_functions",
    "app_function_guidance_lines": "agent_runtime.console.app_functions.launcher_app_functions",
    "app_function_tool_scope": "agent_runtime.console.app_functions.launcher_app_functions",
    "app_function_tools_registered": "agent_runtime.console.app_functions.launcher_app_functions",
    "APP_FUNCTIONS_TOOLSET": "agent_runtime.console.app_functions.launcher_app_functions",
    "AppFunctionEntry": "agent_runtime.console.app_functions.launcher_app_functions",
    "BeatRefused": "agent_runtime.console.supervision.contract",
    "bind_launcher_link": "agent_runtime.console.app_functions.launcher_app_functions",
    "capability_account": "agent_runtime.console.hud.capability_account",
    "capability_block_for_persona": "agent_runtime.console.hud.capability_account",
    "CAPABILITY_HUD_KEY": "agent_runtime.console.hud.fields",
    "CENSUS_REMEDIATION": "agent_runtime.console.doctor.census",
    "CHAT_PREFIX": "agent_runtime.console.drafts.service",
    "check_gateway_launcher": "agent_runtime.console.doctor.doctor_extensions",
    "clean_suggestion": "agent_runtime.console.drafts.next_message",
    "ConsoleSuggestions": "agent_runtime.console.drafts.service",
    "current_invocation": "agent_runtime.console.app_functions.launcher_invocation",
    "current_launcher_link": "agent_runtime.console.app_functions.launcher_app_functions",
    "declare_answerer": "agent_runtime.console.app_functions.launcher_app_functions",
    "device_local_launcher_link": "agent_runtime.console.app_functions.launcher_app_functions",
    "doctor": "agent_runtime.console.doctor",
    "doctor_detail_sources": "agent_runtime.console.doctor.run",
    "DoctorSection": "agent_runtime.console.doctor.model",
    "erase_suggestion_session": "agent_runtime.console.drafts.store:erase_session",
    "forget_launcher_connection": "agent_runtime.console.app_functions.launcher_app_functions",
    "game_watch": "agent_runtime.console.supervision.game_watch",
    "GameRecord": "agent_runtime.console.supervision.game_watch",
    "GameWatcher": "agent_runtime.console.supervision.game_watch",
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
    "latest_answerer": "agent_runtime.console.app_functions.launcher_app_functions",
    "launcher_app_function_answers": "agent_runtime.console.app_functions.launcher_app_function_answers",
    "launcher_app_functions": "agent_runtime.console.app_functions.launcher_app_functions",
    "launcher_invocation": "agent_runtime.console.app_functions.launcher_invocation:launcher_invocation",
    "launcher_link_of": "agent_runtime.console.app_functions.launcher_app_functions",
    "launcher_supervision_games_dir": "agent_runtime.console.locations",
    "launcher_supervision_state_path": "agent_runtime.console.locations",
    "LauncherBeat": "agent_runtime.console.supervision.contract",
    "LauncherLink": "agent_runtime.console.app_functions.launcher_app_functions",
    "LauncherState": "agent_runtime.console.supervision.contract",
    "LauncherWatchdog": "agent_runtime.console.supervision.watchdog",
    "METHOD_PREFIX": "agent_runtime.console.app_functions.launcher_app_functions",
    "mutating_app_function_tools": "agent_runtime.console.app_functions.launcher_app_functions",
    "next_message": "agent_runtime.console.drafts.next_message",
    "offered_to_bound_link": "agent_runtime.console.app_functions.launcher_app_functions",
    "ORIGIN_LOCAL": "agent_runtime.console.app_functions.launcher_app_functions",
    "ORIGIN_PAIRED_DEVICE": "agent_runtime.console.app_functions.launcher_app_functions",
    "ORPHAN_ACTOR_INSTANCE_UNKNOWN": "agent_runtime.console.doctor.census",
    "Outcome": "agent_runtime.console.supervision.game_watch",
    "parse_beat": "agent_runtime.console.supervision.contract",
    "pending": "agent_runtime.console.supervision.play_sessions",
    "play_sessions": "agent_runtime.console.supervision.play_sessions",
    "plugin_context": "agent_runtime.console.drafts.plugin_llm",
    "policy": "agent_runtime.console.supervision.policy",
    "ProcessProbe": "agent_runtime.console.supervision.game_watch",
    "Record": "agent_runtime.console.supervision.policy",
    "refresh_app_function_tools": "agent_runtime.console.app_functions.launcher_app_functions",
    "register_suggestion_task": "agent_runtime.console.drafts.generation",
    "register_summary_tasks": "agent_runtime.console.drafts.text_summary",
    "relaunch": "agent_runtime.console.supervision.relaunch",
    "RelaunchReason": "agent_runtime.console.supervision.policy",
    "render_capability_block": "agent_runtime.console.hud.capability",
    "render_situational_hud_block": "agent_runtime.console.hud.hud",
    "reset_launcher_link": "agent_runtime.console.app_functions.launcher_app_functions",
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
    "SupervisionState": "agent_runtime.console.supervision.policy",
    "text_summary": "agent_runtime.console.drafts.text_summary",
    "with_tool_surface": "agent_runtime.console.hud.capability",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
