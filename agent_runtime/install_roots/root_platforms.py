"""The platform words a config entry's ``platforms`` declares, and whether this machine is one of them."""

from __future__ import annotations

import sys
from collections.abc import Iterable
from typing import Any

__layer__ = "models"

__all__ = [
    "PLATFORM_LINUX",
    "PLATFORM_MACOS",
    "PLATFORM_WINDOWS",
    "current_platform_key",
    "exe_suffix",
    "normalize_platforms",
    "platform_supported",
]


PLATFORM_WINDOWS = "windows"
PLATFORM_MACOS = "macos"
PLATFORM_LINUX = "linux"

_PLATFORM_ALIASES = {
    "windows": PLATFORM_WINDOWS,
    "win": PLATFORM_WINDOWS,
    "win32": PLATFORM_WINDOWS,
    "nt": PLATFORM_WINDOWS,
    "macos": PLATFORM_MACOS,
    "mac": PLATFORM_MACOS,
    "osx": PLATFORM_MACOS,
    "darwin": PLATFORM_MACOS,
    "linux": PLATFORM_LINUX,
    "posix": PLATFORM_LINUX,
}


def current_platform_key() -> str:
    """This process's platform, normalized to the config vocabulary."""

    platform = sys.platform
    if platform.startswith("win"):
        return PLATFORM_WINDOWS
    if platform == "darwin":
        return PLATFORM_MACOS
    return PLATFORM_LINUX


def exe_suffix() -> str:
    """Executable suffix for this platform (``.exe`` on Windows, else empty)."""

    return ".exe" if current_platform_key() == PLATFORM_WINDOWS else ""


def normalize_platforms(platforms: Any) -> list[str]:
    if platforms is None:
        return []
    if isinstance(platforms, str):
        raw: Iterable[Any] = [platforms]
    elif isinstance(platforms, (list, tuple, set, frozenset)):
        raw = platforms
    else:
        return []
    normalized: list[str] = []
    for item in raw:
        key = _PLATFORM_ALIASES.get(str(item or "").strip().lower())
        if key and key not in normalized:
            normalized.append(key)
    return normalized


def platform_supported(platforms: Any) -> bool:
    """True when an entry declaring ``platforms`` may run on this machine.

    An entry with no declaration is platform-agnostic and always supported —
    that keeps every config written before this feature working unchanged.
    """

    declared = normalize_platforms(platforms)
    if not declared:
        return True
    return current_platform_key() in declared
