"""Whether ``browser_exec`` has a browser it can open: upstream's own check asks only whether its harness is installed.

Asked in the order upstream's call looks for one. Nothing is started, downloaded or dialled. The answer is kept and
dropped by the registry with every other tool's, so a list asks again only when that answer has expired.
"""

from __future__ import annotations

import functools
import logging
import os

__layer__ = "stores"
__all__ = ["BROWSER_TOOL", "ask_for_a_browser_to_open", "has_a_browser_to_open"]

logger = logging.getLogger(__name__)

BROWSER_TOOL = "browser_exec"


def ask_for_a_browser_to_open() -> None:
    """Makes the registered tool ready only with a browser to open. Safe to repeat: a tool registered anew is asked
    again."""
    from tools.registry import no_cache_check_fn, registry

    entry = registry.get_entry(BROWSER_TOOL)
    if entry is None or entry.check_fn is None or hasattr(entry.check_fn, "__wrapped__"):
        return
    installed = entry.check_fn

    # Each chat is asked apart, for its own Chrome; what holds for all chats of a profile is remembered.
    @no_cache_check_fn
    @functools.wraps(installed)
    def ready() -> bool:
        from tools.registry import _check_fn_cached

        return bool(installed()) and (_address_is_set() or _check_fn_cached(has_a_browser_to_open))

    entry.check_fn = ready


def _address_is_set() -> bool:
    """A Chrome already runs: this chat's own, or one whose address a person set."""
    from browser.session_cdp import get_cdp_override_raw

    return bool(os.environ.get("BU_CDP_WS") or os.environ.get("BU_CDP_URL") or get_cdp_override_raw())


def has_a_browser_to_open() -> bool:
    try:
        return _in_the_cloud() or _local_engine() or _may_be_downloaded()
    except Exception:  # health: allow BLE001 -- not known is not "none": the call itself says what is wrong
        logger.debug("whether there is a browser to open was not read", exc_info=True)
        return True


def _in_the_cloud() -> bool:
    from browser.session_cloud import get_cloud_provider

    return get_cloud_provider() is not None


def _local_engine() -> bool:
    from browser.lightpanda import find_lightpanda_binary, using_lightpanda_engine
    from browser.session_cloud import use_real_profile
    from hermes_cli.browser_runtime import chromium_executable
    from hermes_platform.resolver import locate_command

    if use_real_profile():
        import platform

        from hermes_cli.browser_connect import get_chrome_debug_candidates

        if get_chrome_debug_candidates(platform.system()):
            return True
    if using_lightpanda_engine():
        return find_lightpanda_binary() is not None
    program = chromium_executable()
    return bool(program) and (os.path.isfile(program) or bool(locate_command(program).command))


def _may_be_downloaded() -> bool:
    """Where Hermes may install things on demand, the first call gets its own Chromium; once it failed to, none does."""
    from browser import launcher
    from browser.lightpanda import using_lightpanda_engine
    from hermes_cli.browser_runtime import chromium_executable
    from hermes_constants import is_termux
    from pm import lazy_installs_allowed

    named_by_hand = chromium_executable() != chromium_executable(allow_override=False)
    return (lazy_installs_allowed() and not launcher._autoinstall_attempted and not using_lightpanda_engine()
            and not named_by_hand and not launcher.running_in_docker() and not is_termux())
