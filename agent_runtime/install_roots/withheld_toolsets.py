"""The toolsets this install switches off, minus those a person granted to one agent: what every agent it builds goes
without.

Every agent, whoever builds it (a chat's, a helper's, a scheduled job's, a room member's), is built and refreshed
through ``tools.toolsets.session_disabled_toolsets``, whose one fork line adds :func:`with_withheld_toolsets`: the list
for the profile home the agent runs in. What cannot be read counts as switched off. The grants are written by
``agent_runtime.chat_tools.bundled_toolsets``, beside the typed refusals and the verbs.
"""

from __future__ import annotations

import functools
import json
import logging
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import installed_profile
from agent_runtime.vocabulary import cached_by_mtime

__layer__ = "policy"  # reads the shipped bundle profile manifest (policy)
__all__ = ["TOOLSET_RECORD_PARTS", "TOOLSET_RECORD_VERSION", "approved_toolsets", "installed_toolset_profile", "no_platform", "read_approvals",
           "toolsets_withheld_from", "with_withheld_toolsets"]

logger = logging.getLogger(__name__)

#: The record's place under a profile home.
TOOLSET_RECORD_PARTS = ("approvals", "toolsets.json")
#: The record's form. An older one grants nothing: before 2026-12-22 an agent's file tools could write it, so its rows
#: are not known to be a person's. The person's next grant writes this form.
TOOLSET_RECORD_VERSION = 2
#: Messaging-platform toolsets: their tools need a platform adapter, and a profile whose config sets
#: ``gateway.platform_adapters: false`` starts none, so an opt-in would enable tools with no platform.
PLATFORM_TOOLSETS = frozenset({"discord", "discord_admin", "feishu_doc", "feishu_drive"})
#: ``bundled-desktop.yaml``'s ``toolsets.disabled``, held when that file does not read. Pinned equal by a test.
SHELL_FAMILY = ("terminal", "code_execution", "browser", "browser-cdp", "browser-use", "computer_use", "discord",
                "discord_admin")


@functools.lru_cache(maxsize=4)
def _profile(name: str):
    from .bundle_profiles.manifest import load_profile

    return load_profile(name, validate=False)


def installed_toolset_profile() -> Any:
    return _profile(installed_profile.installed_profile_name())


def no_platform(toolset: str, profile: Any) -> bool:
    return toolset in PLATFORM_TOOLSETS and profile.config.get("gateway.platform_adapters", True) is False


def _bundled_approval_rows(path: Path) -> tuple[dict, ...]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        # MUTATION: take any version and test_a_record_from_before_the_rule_grants_nothing reddens.
        if data.get("schema_version") != TOOLSET_RECORD_VERSION:
            logger.warning("bundled_toolsets_record_of_another_version path=%s grants nothing", path)
            return ()
        return tuple(row for row in data.get("approvals") or () if isinstance(row, dict) and row.get("toolset"))
    except (OSError, ValueError, AttributeError):
        logger.warning("bundled_toolsets_record_unreadable path=%s", path)
        return ()


def read_approvals(home: Path) -> tuple[dict, ...]:
    """The record's approval rows (``()`` when absent or unreadable), through the shared stamp-keyed file memo
    (a write replaces the file, so the next read misses)."""
    return cached_by_mtime(Path(home).joinpath(*TOOLSET_RECORD_PARTS), _bundled_approval_rows, default=())


def approved_toolsets(home: Path, profile: Any) -> tuple[str, ...]:
    """Granted toolsets the profile still lets an agent opt into (a hand-edited row is not trusted)."""
    names = dict.fromkeys(str(row["toolset"]) for row in read_approvals(home))
    return tuple(name for name in names if name in profile.disabled_toolsets and not no_platform(name, profile))


def toolsets_withheld_from(home: Path) -> tuple[str, ...]:
    """The toolsets this install switches off that nobody granted to the agent of profile *home*."""
    if not installed_profile.toolsets_withheld():
        return ()
    try:
        profile = installed_toolset_profile()
        granted = set(approved_toolsets(home, profile))
    except Exception:  # health: allow BLE001 -- a list that does not read is held whole, never lifted
        logger.error("the install's switched-off toolsets do not read; all of them are held", exc_info=True)
        return SHELL_FAMILY
    return tuple(name for name in profile.disabled_toolsets if name not in granted)


def with_withheld_toolsets(disabled: list[str] | None) -> list[str] | None:
    """*disabled* plus what this install withholds from the agent running in the active profile home."""
    from hermes_constants import get_hermes_home

    withheld = [name for name in toolsets_withheld_from(get_hermes_home()) if name not in (disabled or ())]
    return [*(disabled or ()), *withheld] if withheld else disabled
