"""What a tool that cannot run here needs, as a code and as what a person does about it."""

from __future__ import annotations

__layer__ = "stores"
__all__ = ["cannot_run", "has_the_browser_program", "tool_needs"]

#: They drive a Chrome that somebody started; one an agent starts itself has no such address.
_DRIVES_A_CHROME = frozenset({"browser_cdp", "browser_dialog"})


def cannot_run(name: str) -> bool:
    """Whether the tool's own check says no now."""
    from tools.registry import registry

    return not registry.get_definitions({name}, quiet=True)


def tool_needs(name: str) -> dict[str, str]:
    """``code``, ``text`` and, where one setting gives it, ``restorable_via``."""
    from agent_runtime.app_functions import APP_FUNCTIONS_TOOLSET, why_not_offered
    from agent_runtime.chat_tools.browser_to_open import BROWSER_TOOL
    from tools.registry import registry

    if name in _DRIVES_A_CHROME and has_the_browser_program():
        return {"code": "running_chrome", "restorable_via": "browser.cdp_url",
                "text": "Connect Chrome to this chat, or set the address of a running one in browser.cdp_url."}
    if name == BROWSER_TOOL and has_the_browser_program() and cannot_run(name):  # not for want of the terminal
        from browser.session_cloud import executable_path

        # Hermes downloads none over a program somebody named.
        other = "correct browser.executable_path" if executable_path() else "run hermes pm install chromium"
        return {"code": "no_browser", "text": f"There is no browser to open. Connect Chrome to this chat, or {other}."}
    entry = registry.get_entry(name)
    if entry is not None and entry.toolset == APP_FUNCTIONS_TOOLSET:
        # MUTATION: drop it and test_an_app_function_reaches_only_the_eternia_that_declared_it is sent to hermes tools.
        # MUTATION: say only the second and a chat that is open is told to be opened.
        return {"code": "setup", "text": why_not_offered(name) or "Open this chat in Eternia: the app does this itself."}
    keys = [str(key) for key in (entry.requires_env if entry else None) or ()]
    if len(keys) == 1:
        return {"code": "setup", "text": f"Set {keys[0]} for this agent's profile."}
    return {"code": "setup", "text": f"Set up {entry.toolset if entry else name} for this agent's profile: run hermes tools."}


def has_the_browser_program() -> bool:
    try:
        from tools.browser_use_cli import browser_exec_available

        return bool(browser_exec_available())
    except ImportError:  # an edition that ships none
        return False
