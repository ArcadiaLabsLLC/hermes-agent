"""What the INSTALLED bundle profile switches off — the one owner of that list, read below every gate.

A bundled install is a phone (CPython's mobile platforms run only the embedded phone profile) or a desktop
whose build stamp says ``bundled``; a developer install switches nothing off. Its profile's
``packaging.switched_off_modules`` is a profile fact, never a presence probe: a switched-off module kept
code imports unguarded still ships (pinned), so ``module_presence.shipped`` answers True for it
(``agent_runtime.work.boards.service`` on the phone). ``module_presence.runs_here`` asks both.

``models``, so a host or model gate (``host_tools``, ``module_presence``) can ask it: it reads the profile's
YAML itself rather than through ``bundle_profiles.manifest`` (``policy``), which parses and validates the
whole manifest for the packager. ``bundled_toolsets`` delegates to it (RT-FU-A-PHONE-RUNS-A-FEATURE-ONLY-WHEN-ITS-PROFILE-SWITCHES-IT-ON).
"""

from __future__ import annotations

import functools
import sys
from pathlib import Path

__layer__ = "models"  # a pure read of a shipped file: host and model gates ask it
__all__ = ["DESKTOP_PROFILE", "PHONE_PLATFORMS", "PHONE_PROFILE", "edition_bundled", "install_is_bundled",
           "installed_profile_name", "installed_switched_off", "own_hermes_argv", "switched_off_modules",
           "toolsets_withheld"]

#: ``sys.platform`` of CPython's mobile builds: the embedded entry runs the phone profile there.
PHONE_PLATFORMS = frozenset({"android", "ios"})
PHONE_PROFILE = "bundled-phone"
DESKTOP_PROFILE = "bundled-desktop"
#: Where ``<profile>.yaml`` ships (``bundle_profiles.manifest.PROFILES_DIR``).
PROFILES_DIR = Path(__file__).resolve().parent / "bundle_profiles"


def edition_bundled() -> bool:
    """The build stamp's answer (``namespace.install_stamp``), never a config value."""
    from .namespace import install_stamp

    from agent_runtime.vocabulary import read_once

    return read_once("edition", lambda: install_stamp().get("edition")) == "bundled"


def toolsets_withheld(root: Path | None = None) -> bool:
    """Whether this install holds back its profile's switched-off toolsets: the bundled edition, a phone (its bundle
    carries no stamp), and a desktop tree that cannot say what it is (its stamp does not read, or it has none and
    carries the commit only a packaged tree does). A plain copy of the source has neither and is the Developer
    Edition."""
    from pm.paths import install_stamp_path

    if install_is_bundled():
        return True
    root = root or Path(__file__).resolve().parents[2]
    stamp = install_stamp_path(root)
    if not stamp.exists():
        return (root / ".hermes_build_sha").exists() and not (root / ".git").exists()
    from hermes_cli.steward import read_install_stamp

    # MUTATION: answer False and test_a_tree_that_cannot_say_what_it_is_withholds_them reddens.
    return not read_install_stamp(root)


def own_hermes_argv() -> list[str] | None:
    """What starts this very install in Eternia's built-in edition, which has no file called ``hermes``: the way
    ``gateway.run`` starts itself again. None in a developer's install, and where Python runs inside an app and names
    no program (a phone). Eternia's place for bytecode is in the environment (``PYTHONPYCACHEPREFIX``)."""

    return [sys.executable, "-m", "hermes_cli.main"] if sys.executable and toolsets_withheld() else None


def install_is_bundled() -> bool:
    """A phone, or a desktop whose build stamp says ``bundled``: an install a bundle profile governs."""
    return sys.platform in PHONE_PLATFORMS or edition_bundled()


def installed_profile_name() -> str:
    return PHONE_PROFILE if sys.platform in PHONE_PLATFORMS else DESKTOP_PROFILE


@functools.lru_cache(maxsize=4)
def switched_off_modules(profile: str) -> tuple[str, ...]:
    """``packaging.switched_off_modules`` of ``<profile>.yaml``; ``()`` when it names none."""
    from agent_runtime.vocabulary import yaml_io

    document = yaml_io.load((PROFILES_DIR / f"{profile}.yaml").read_text(encoding="utf-8")) or {}
    modules = (document.get("packaging") or {}).get("switched_off_modules") or ()
    return tuple(str(module) for module in modules)


def installed_switched_off(module: str) -> bool:
    """True when the INSTALLED bundle profile switches ``module`` (or a package holding it) off."""
    if not install_is_bundled():
        return False
    return any(module == off or module.startswith(off + ".")
               for off in switched_off_modules(installed_profile_name()))
