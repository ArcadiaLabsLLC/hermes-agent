"""Where a fork feature's files are at home: the path patterns the map matches, the fixed homes a feature
names outside its home folder, and the extraction state they give.

Read by ``scripts/fork_feature_map.py``; the source is ``fork-features.yaml`` (``paths``, ``home``, ``door``,
``extraction``, ``fixed_homes``). Row ``RT-PKG-THE-FEATURE-MAP-NAMES-FILES-THAT-MUST-LIVE-OUTSIDE-THEIR-FEATURES-FOLDER``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from functools import cache
from pathlib import Path
from typing import Any, Callable

#: Why a file of a feature lives outside its home for good: the package's root module, a path upstream
#: finds or recognises code by (a built-in tool's registrar in ``tools/``), an upstream data folder
#: upstream code reads, a native crate built and pinned by its own path.
FIXED_HOME_REASONS = ("package root", "upstream discovery path", "upstream data folder", "native crate")
FIXED_HOME_KEYS = {"path", "reason"}

#: A glob's tokens, and what each becomes in a regex: ``**`` any depth, ``*`` and ``?`` within one
#: segment, ``{a,b}`` either word; any other character stands for itself.
_GLOB_TOKEN = re.compile(r"\*\*|\*|\?|\{[^}]*\}|.", re.DOTALL)
_GLOB_REGEX = {
    "**": lambda t: ".*",
    "*": lambda t: "[^/]*",
    "?": lambda t: "[^/]",
    "{": lambda t: "(?:" + "|".join(re.escape(a) for a in t[1:-1].split(",")) + ")",
}


@cache
def _glob_regex(pattern: str) -> re.Pattern:
    parts = [_GLOB_REGEX.get(t[:1] if len(t) > 2 else t, re.escape)(t) for t in _GLOB_TOKEN.findall(pattern)]
    return re.compile("".join(parts) + r"\Z")


def specificity(pattern: str, path: str) -> tuple[int, int] | None:
    """How closely ``pattern`` names ``path``: exact (3) > glob (2) > folder (1, its length); None if not."""
    if pattern.endswith("/"):
        return (1, len(pattern)) if path.startswith(pattern) else None
    if any(c in pattern for c in "*?{"):
        return (2, 0) if _glob_regex(pattern).match(path) else None
    return (3, 0) if path == pattern else None


def naming(patterns: list[str]) -> Callable[[str], list[int]]:
    """``path -> the positions of the patterns that name it`` (:func:`specificity`), without asking every pattern."""
    spelled: dict[str, list[int]] = defaultdict(list)  # an exact path or a folder, by its own spelling
    globs = []
    for at, pattern in enumerate(patterns):
        if not pattern.endswith("/") and any(c in pattern for c in "*?{"):
            globs.append((at, _glob_regex(pattern)))
        else:
            spelled[pattern].append(at)

    def of(path: str) -> list[int]:
        folders = [path[:at + 1] for at, char in enumerate(path) if char == "/"]
        return sorted([at for name in {path, *folders} for at in spelled.get(name, ())]
                      + [at for at, glob in globs if glob.match(path)])

    return of


def load_fixed_homes(feature_id: str, entries: list[Any]) -> tuple[dict[str, str], list[str]]:
    """A feature's ``fixed_homes:`` as ``{path pattern: reason}``, and the problems with their shape."""
    homes: dict[str, str] = {}
    problems: list[str] = []
    for entry in entries:
        entry = entry if isinstance(entry, dict) else {}
        problems += [f"{feature_id}: fixed home has unknown key {k!r}" for k in entry if k not in FIXED_HOME_KEYS]
        path, reason = str(entry.get("path") or ""), str(entry.get("reason") or "")
        if not path:
            problems.append(f"{feature_id}: a fixed home names no path")
        elif reason not in FIXED_HOME_REASONS:
            problems.append(f"{feature_id}: fixed home {path!r} says reason {reason!r}, not one of "
                            f"{', '.join(FIXED_HOME_REASONS)}")
        else:
            homes[path] = reason
    return homes, problems


def at_home(feature: Any, path: str) -> bool:
    """The file lives in the feature's home, or at a fixed home the source names with its reason."""
    return path.startswith(feature.home) or any(specificity(p, path) for p in feature.fixed_homes)


def extraction_state(feature: Any, files: list[str], live: set[str], root: Path,
                     closed: frozenset[str] = frozenset()) -> str:
    """done: its door exists and every file of it lives in its home or at a named fixed home; in progress: its
    extraction row is open; held: the row closed with files still outside the home; else not started."""
    # MUTATION: drop the outside-home test and test_extraction_state_reads_the_door_the_home_and_the_open_row
    # reddens; read every file as at home and test_a_file_with_no_fixed_home_still_holds_its_feature reddens.
    if (root / feature.door).is_file() and files and all(at_home(feature, p) for p in files):
        return "done"
    if feature.extraction in live:
        return "in progress"
    if feature.extraction in closed:
        return f"held: row closed, {sum(1 for p in files if not at_home(feature, p))} files outside its home"
    return "not started"


def door_list_problems(features: list[Any], owner: dict[str, Any]) -> list[str]:
    """Each file a feature's ``doors:`` lists is a file that feature owns."""
    # MUTATION: return [] here and test_fork_feature_map's test_a_door_naming_another_features_file_is_a_problem
    # reddens.
    return [f"{f.id}: doors lists {d!r}, which is not a file of the feature"
            for f in features for d in f.doors if getattr(owner.get(d), "feature", None) != f.id]


def fixed_home_problems(features: list[Any], owner: dict[str, Any], verdict: dict[str, Any]) -> list[str]:
    """A fixed home names files of its own feature, none of them sorted dead: a dead file is deleted, not
    given a home."""
    problems = []
    for feature in features:
        for pattern in feature.fixed_homes:
            hit = [p for p, o in owner.items() if o.feature == feature.id and specificity(pattern, p)]
            if not hit:
                problems.append(f"{feature.id}: fixed home {pattern!r} names no file of the feature")
            problems += [f"{feature.id}: fixed home {pattern!r} names {p}, sorted dead" for p in hit
                         if p in verdict and verdict[p].kind == "dead"]
    return problems
