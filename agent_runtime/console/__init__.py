"""The suggestion setting and one-shot text summaries.

The door of the fork feature ``console``: upstream code, the serve's RPC methods and every other fork feature import
only the names in ``__all__``; the modules here import one another, never this door. Its part folders so far:

- ``drafts/``: the suggestion setting with its notices, and one-shot text summaries through the user's own model.

The surface is served lazily (PEP 562, ``lazy_door``): the modules here import upstream code and other features'
doors, so eager submodule imports would close an import cycle; the door loads nothing until a name is read.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it (the single source of truth for __all__ and __getattr__). A name equal to its module's
# last segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "ConsoleSuggestions": "agent_runtime.console.drafts.service",
    "plugin_context": "agent_runtime.console.drafts.plugin_llm",
    "register_summary_tasks": "agent_runtime.console.drafts.text_summary",
    "service": "agent_runtime.console.drafts.service",
    "SETTINGS_PREFIX": "agent_runtime.console.drafts.service",
    "suggestion_home": "agent_runtime.console.drafts.settings",
    "SUGGESTION_OPERATIONS": "agent_runtime.console.drafts.service:OPERATIONS",
    "SuggestionRefused": "agent_runtime.console.drafts.settings",
    "SuggestionSettings": "agent_runtime.console.drafts.settings",
    "suggestion_failure_reason": "agent_runtime.console.drafts.settings",
    "summarize": "agent_runtime.console.drafts.text_summary",
    "SummaryRefused": "agent_runtime.console.drafts.text_summary",
    "text_summary": "agent_runtime.console.drafts.text_summary",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
