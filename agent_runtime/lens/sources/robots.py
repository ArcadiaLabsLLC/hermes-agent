"""A site's robots rules (RFC 9309), read for Lens's own name before one of its pages is.

Only this reader's group is kept: the groups that name ``EterniaLens``, else the ``*`` groups. The
longest matching pattern decides and an allow wins a tie. Matching never backtracks, because the
patterns are the site's text.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

__layer__ = "models"

#: The name a site addresses this reader by: the transport's ``User-Agent`` without its version.
PRODUCT_TOKEN = "eternialens"
#: How long a site's rules are used before they are asked for again (RFC 9309 §2.4: at most a day).
KEPT_SECONDS = 24 * 60 * 60

_TOKEN = re.compile(r"[a-z_-]+")
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


@dataclass(slots=True)
class Robots:
    """The rules one site gives this reader. With no rules everything may be read."""

    site: str
    rules: list[tuple[str, bool]] = field(default_factory=list)
    crawl_delay_seconds: float | None = None
    read_at: float = field(default_factory=time.monotonic)

    def current(self, site: str) -> bool:
        return self.site == site and time.monotonic() - self.read_at < KEPT_SECONDS

    def allows(self, target: str) -> bool:
        """Whether ``target`` (path and query, as sent) may be read."""

        path = _normal(target)
        matching = [(len(pattern), allow) for pattern, allow in self.rules if _matches(pattern, path)]
        return max(matching)[1] if matching else True


def read_robots(site: str, text: str) -> Robots:
    groups: dict[bool, Robots] = {}  # True: the groups that name this reader; False: the ``*`` groups
    named: list[bool] = []  # which of the two the current lines are for
    in_names = False
    for line in text.splitlines():
        key, colon, value = line.partition("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon:
            continue
        if key == "user-agent":
            if not in_names:
                named = []
            in_names = True
            token = _TOKEN.match(value.lower())
            if value == "*" or (token is not None and token.group() == PRODUCT_TOKEN):
                named.append(value != "*")
                groups.setdefault(value != "*", Robots(site))
            continue
        if key not in ("allow", "disallow", "crawl-delay"):
            continue
        in_names = False
        for group in (groups[name] for name in set(named)):
            if key == "crawl-delay":
                group.crawl_delay_seconds = _seconds(value)
            elif value:
                group.rules.append((_normal(value), key == "allow"))
    return groups.get(True) or groups.get(False) or Robots(site)


def _seconds(value: str) -> float | None:
    return float(value) if re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,3})?", value) else None


def _normal(path: str) -> str:
    """One spelling of a path: an escaped plain character is unescaped, any other escape upper-cased."""

    def plain(escape: re.Match[str]) -> str:
        character = chr(int(escape.group(1), 16))
        return character if character in _UNRESERVED else escape.group().upper()

    ascii_path = "".join(c if c.isascii() else "".join(f"%{b:02X}" for b in c.encode("utf-8", "replace")) for c in path)
    return _ESCAPE.sub(plain, ascii_path)


def _matches(pattern: str, path: str) -> bool:
    ends = pattern.endswith("$")
    first, *rest = (pattern[:-1] if ends else pattern).split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    if not rest:
        return not ends or at == len(path)
    last = rest.pop() if ends else ""
    for part in rest:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    return not ends or (len(path) - len(last) >= at and path.endswith(last))
