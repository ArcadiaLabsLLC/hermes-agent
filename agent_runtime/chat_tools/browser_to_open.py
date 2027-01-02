"""Whether ``browser_exec`` has a browser it can open: upstream's own check asks only whether its harness is installed.

Asked in the order upstream's call looks for one. Nothing is started, downloaded or dialled. The answer is kept and
dropped by the registry with every other tool's, so a list asks again only when that answer has expired.
"""

from __future__ import annotations

import functools
import logging
import os
import platform

__layer__ = "stores"
__all__ = ["BROWSER_TOOL", "a_browser_is_installed", "ask_for_a_browser_to_open", "has_a_browser_to_open"]

logger = logging.getLogger(__name__)

BROWSER_TOOL = "browser_exec"


def ask_for_a_browser_to_open() -> None:
    """Makes the registered tool ready only with a browser to open. Safe to repeat: a tool registered anew is asked
    again. Any check but upstream's own stands."""
    from tools.registry import registry

    entry = registry.get_entry(BROWSER_TOOL)
    installed = entry.check_fn if entry else None
    if getattr(installed, "__qualname__", "") != "browser_exec_available" or hasattr(installed, "__wrapped__"):
        return

    @functools.wraps(installed)
    def ready() -> bool:
        return bool(installed()) and has_a_browser_to_open()

    entry.check_fn = ready


def a_browser_is_installed() -> bool:
    """Whether this computer has a browser Hermes can drive. Upstream's list answers it too, but on Windows looks for
    each in every folder of PATH first: tens of thousands of looks at a start. So its usual folders are asked first."""

    from agent_runtime.upstream_doors import known_browsers
    from hermes_cli.browser_connect import get_chrome_debug_candidates

    system = platform.system()
    if system == "Windows":
        # MUTATION: leave this out and test_an_installed_browser_is_found_without_a_search reddens.
        bases = [base for base in map(os.environ.get, ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")) if base]
        if any(os.path.isfile(os.path.join(base, *parts))
               for browser in known_browsers() for parts in browser.win_install for base in bases):
            return True
    return bool(get_chrome_debug_candidates(system))


def _address_is_set() -> bool:
    """A Chrome already runs: this chat's own, or one whose address a person set."""
    from browser.session_cdp import get_cdp_override_raw

    return bool(os.environ.get("BU_CDP_WS") or os.environ.get("BU_CDP_URL") or get_cdp_override_raw())


def has_a_browser_to_open() -> bool:
    try:
        return _address_is_set() or _in_the_cloud() or _local_engine() or _may_be_downloaded()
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

    if use_real_profile() and a_browser_is_installed():
        return True
    if using_lightpanda_engine():
        return find_lightpanda_binary() is not None
    program = chromium_executable()
    return bool(program) and (os.path.isfile(program) or bool(locate_command(program).command))


def _may_be_downloaded() -> bool:
    """Where Hermes may install things on demand, the first call gets its own Chromium."""
    from browser.launcher import running_in_docker
    from browser.lightpanda import using_lightpanda_engine
    from hermes_cli.browser_runtime import chromium_executable
    from hermes_constants import is_termux
    from pm import lazy_installs_allowed

    named_by_hand = chromium_executable() != chromium_executable(allow_override=False)
    return (lazy_installs_allowed() and not using_lightpanda_engine() and not named_by_hand
            and not running_in_docker() and not is_termux())
