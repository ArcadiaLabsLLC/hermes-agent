"""Eternia's app functions offered to agents as tools, their answers, and who is calling.

The door of the fork feature ``app-functions``: ``chat_tools``, the serve and every other fork feature import only the
names in ``__all__``; the modules here import one another, never this door. Its modules:

- ``launcher_app_functions``: Eternia's app functions as agent tools (the catalog listed over the serve connection, one
  tool per entry, each call a request on that connection).
- ``launcher_app_function_answers``: what an app-function answer means to the model (a typed refusal or a result).
- ``authority_answerers``: on a session-authority turn, the one connection per chat that declared it answers app
  functions, and the turn's link to it.
- ``invocation``: runtime-owned placement identity (channel, session, turn) stamped on app-function requests. Not named
  after its function ``launcher_invocation``: a door name equal to its module's is rebound to the module on import.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "always_loaded_app_function_tools": "agent_runtime.app_functions.launcher_app_functions",
    "app_functions_of_chat": "agent_runtime.app_functions.authority_answerers",
    "chat_answerers": "agent_runtime.app_functions.authority_answerers",
    "answers_launcher_requests": "agent_runtime.app_functions.launcher_app_functions",
    "app_function_guidance_lines": "agent_runtime.app_functions.launcher_app_functions",
    "app_function_tool_scope": "agent_runtime.app_functions.launcher_app_functions",
    "app_function_tools_registered": "agent_runtime.app_functions.launcher_app_functions",
    "APP_FUNCTIONS_TOOLSET": "agent_runtime.app_functions.launcher_app_functions",
    "AppFunctionEntry": "agent_runtime.app_functions.launcher_app_functions",
    "AuthorityAnswerers": "agent_runtime.app_functions.authority_answerers",
    "bind_launcher_link": "agent_runtime.app_functions.launcher_app_functions",
    "current_invocation": "agent_runtime.app_functions.invocation",
    "current_launcher_link": "agent_runtime.app_functions.launcher_app_functions",
    "declare_answerer": "agent_runtime.app_functions.launcher_app_functions",
    "device_local_launcher_link": "agent_runtime.app_functions.launcher_app_functions",
    "FOLLOW_METHOD": "agent_runtime.app_functions.launcher_app_functions",
    "forget_launcher_connection": "agent_runtime.app_functions.launcher_app_functions",
    "latest_answerer": "agent_runtime.app_functions.launcher_app_functions",
    "launcher_app_function_answers": "agent_runtime.app_functions.launcher_app_function_answers",
    "launcher_app_functions": "agent_runtime.app_functions.launcher_app_functions",
    "launcher_invocation": "agent_runtime.app_functions.invocation",
    "LauncherLink": "agent_runtime.app_functions.launcher_app_functions",
    "METHOD_PREFIX": "agent_runtime.app_functions.launcher_app_functions",
    "offered_to_bound_link": "agent_runtime.app_functions.launcher_app_functions",
    "why_not_offered": "agent_runtime.app_functions.launcher_app_functions",
    "ORIGIN_LOCAL": "agent_runtime.app_functions.launcher_app_functions",
    "ORIGIN_PAIRED_DEVICE": "agent_runtime.app_functions.launcher_app_functions",
    "reading_app_function_tools": "agent_runtime.app_functions.launcher_app_functions",
    "app_function_entries": "agent_runtime.app_functions.launcher_app_functions",
    "LIST_METHOD": "agent_runtime.app_functions.launcher_app_functions",
    "hold_app_functions": "agent_runtime.app_functions.launcher_app_functions",
    "reset_launcher_link": "agent_runtime.app_functions.launcher_app_functions",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
