"""The toolsets an agent goes without: those a person switched off for it, on every edition, and those this install
switches off, minus the ones a person granted to it.

Every agent, whoever builds it (a chat's, a helper's, a scheduled job's, a room member's), is built and refreshed
through ``tools.toolsets.session_disabled_toolsets``, whose one fork line adds :func:`with_withheld_toolsets`: the list
for the profile home the agent runs in. What cannot be read counts as switched off. The record is written by
``agent_runtime.chat_tools.bundled_toolsets``, beside the typed refusals and the verbs.
"""

from __future__ import annotations

import functools
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import installed_profile
from agent_runtime.vocabulary import cached_by_mtime

__layer__ = "policy"  # reads the shipped bundle profile manifest (policy)
__all__ = ["TOOLSET_RECORD_PARTS", "TOOLSET_RECORD_VERSION", "ALWAYS_ON", "approved_toolsets", "installed_toolset_profile", "no_platform", "read_approvals",
           "read_switched_off", "when_an_agent_has_no_shell", "withheld_by_the_install",
           "toolsets_withheld_from", "with_withheld_toolsets"]

logger = logging.getLogger(__name__)

#: The record's place under a profile home.
TOOLSET_RECORD_PARTS = ("approvals", "toolsets.json")
#: The record's form. Another one grants nothing; the person's next grant writes this one.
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


#: Either of them runs programs.
SHELL = frozenset({"terminal", "code_execution"})
#: Kept on whatever the record says: an agent can always ask its person a question.
ALWAYS_ON = frozenset({"clarify"})


def _record_rows(path: Path) -> dict[str, tuple[dict, ...]] | None:
    """The record's ``approvals`` and ``switched_off`` rows; None for a record that does not read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        # MUTATION: take any version and test_what_cannot_be_read_is_off reddens.
        if data.get("schema_version") != TOOLSET_RECORD_VERSION:
            logger.warning("bundled_toolsets_record_of_another_version path=%s grants nothing", path)
            return {}
        return {key: tuple(row for row in data.get(key) or () if isinstance(row, dict) and row.get("toolset"))
                for key in ("approvals", "switched_off")}
    except (OSError, ValueError, AttributeError, TypeError):
        logger.warning("bundled_toolsets_record_unreadable path=%s", path)
        return None


def _record(home: Path) -> dict[str, tuple[dict, ...]] | None:
    """Through the shared stamp-keyed file memo (a write replaces the file, so the next read misses)."""
    return cached_by_mtime(Path(home).joinpath(*TOOLSET_RECORD_PARTS), _record_rows, default={})


def read_approvals(home: Path) -> tuple[dict, ...]:
    """The record's approval rows (``()`` when absent or unreadable)."""
    return (_record(home) or {}).get("approvals", ())


def read_switched_off(home: Path) -> tuple[dict, ...]:
    """The toolsets a person switched off for the agent of profile *home*, on every edition. A record that does not read
    cannot say which: the shell family is held then."""
    record = _record(home)
    # MUTATION: answer () for None and test_what_cannot_be_read_is_off's Developer Edition has its shell back.
    rows = [{"toolset": name} for name in SHELL_FAMILY] if record is None else record.get("switched_off", ())
    return tuple(row for row in rows if row["toolset"] not in ALWAYS_ON)


def approved_toolsets(home: Path, profile: Any) -> tuple[str, ...]:
    """Granted toolsets the profile still lets an agent opt into (a hand-edited row is not trusted)."""
    names = dict.fromkeys(str(row["toolset"]) for row in read_approvals(home))
    return tuple(name for name in names if name in profile.disabled_toolsets and not no_platform(name, profile))


def toolsets_withheld_from(home: Path) -> tuple[str, ...]:
    """The toolsets the agent of profile *home* goes without: switched off for it, or by this install and not granted."""
    off = tuple(dict.fromkeys(str(row["toolset"]) for row in read_switched_off(home)))
    return off + tuple(name for name in withheld_by_the_install(home) if name not in off)


def withheld_by_the_install(home: Path) -> tuple[str, ...]:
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


#: Told when an agent is built that goes without the shell; each tells itself apart from a second time.
_without_a_shell: list[Callable[[], None]] = []


def when_an_agent_has_no_shell(then: Callable[[], None]) -> None:
    """*then* runs before such an agent does: a higher layer holds what else brings one a shell."""
    if then not in _without_a_shell:
        _without_a_shell.append(then)


def with_withheld_toolsets(disabled: list[str] | None) -> list[str] | None:
    """*disabled* plus what this install withholds from the agent running in the active profile home."""
    from hermes_constants import get_hermes_home

    withheld = toolsets_withheld_from(get_hermes_home())
    if SHELL & set(withheld):
        for then in _without_a_shell:
            then()
    withheld = [name for name in withheld if name not in (disabled or ())]
    return [*(disabled or ()), *withheld] if withheld else disabled
