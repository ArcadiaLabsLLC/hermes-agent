"""The Mission Control runtime strip, draft suggestions and one-shot text summaries.

The door of the fork feature ``console``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders so far:

- ``hud/``: the Mission Control runtime strip (the situational HUD, capability and ambient blocks).
- ``drafts/``: Agent Console draft suggestions (the optional next-message draft, its settings, store and notices) and
  one-shot text summaries through the user's own model.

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
    "ambient": "agent_runtime.console.hud.ambient",
    "capability_account": "agent_runtime.console.hud.capability_account",
    "capability_block_for_persona": "agent_runtime.console.hud.capability_account",
    "CAPABILITY_HUD_KEY": "agent_runtime.console.hud.fields",
    "CHAT_PREFIX": "agent_runtime.console.drafts.service",
    "clean_suggestion": "agent_runtime.console.drafts.next_message",
    "ConsoleSuggestions": "agent_runtime.console.drafts.service",
    "erase_suggestion_session": "agent_runtime.console.drafts.store:erase_session",
    "generate_suggestion": "agent_runtime.console.drafts.generation",
    "generation": "agent_runtime.console.drafts.generation",
    "HUD_FIELDS": "agent_runtime.console.hud.fields",
    "installs_block": "agent_runtime.console.hud.ambient",
    "is_volatile_hud_key": "agent_runtime.console.hud.fields",
    "lane_workspace_for_instance": "agent_runtime.console.hud.ambient",
    "next_message": "agent_runtime.console.drafts.next_message",
    "plugin_context": "agent_runtime.console.drafts.plugin_llm",
    "register_suggestion_task": "agent_runtime.console.drafts.generation",
    "register_summary_tasks": "agent_runtime.console.drafts.text_summary",
    "render_capability_block": "agent_runtime.console.hud.capability",
    "render_situational_hud_block": "agent_runtime.console.hud.hud",
    "resolve_capability_block": "agent_runtime.console.hud.capability",
    "resolve_situational_hud": "agent_runtime.console.hud.hud",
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
