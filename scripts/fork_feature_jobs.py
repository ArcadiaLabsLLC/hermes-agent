"""Each fork module's job, read from its package's docstring, and the modules that have none.

Row ``RT-PKG-EVERY-FORK-MODULE-HAS-ITS-JOB-WRITTEN-ON-THE-FEATURE-MAP`` (task
``TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES``; owner 2026-12-19: every fork module's job is written on the
feature map, "thats a good way to check for dupes to delete"). A feature's door names each module's job
(``fork-features.yaml``, ``door``); a part folder's ``__init__.py`` names the jobs of the modules inside it.
The grammar, one module per bullet, a continuation indented two spaces::

    - ``name``: what the module does, in plain words.

``name`` is a module in the package's folder (``seal`` or ``seal.py``; a data file by its name), a part folder with its own ``__init__.py``
(``sources/``), a module in a folder that has none (``docs/render``), or, in a feature's door only, a file
of the feature outside its home by its repo path (``tools/board_tool.py``). A feature whose home is one
file has its ``does`` line as that file's job.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from scripts.fork_feature_map import Feature, Owner

BULLET = re.compile(r"^- ``([^`]+)``: (.*)$")


def job_lines(doc: str) -> list[tuple[str, str]]:
    """The ``(name, job)`` bullets of one docstring, in order."""
    out: list[tuple[str, str]] = []
    current: list[str] | None = None
    for line in doc.splitlines():
        hit = BULLET.match(line)
        if hit:
            current = [hit.group(1), hit.group(2).strip()]
            out.append(current)  # type: ignore[arg-type]
        elif current is not None and line.startswith("  ") and line.strip():
            current[1] = f"{current[1]} {line.strip()}".strip()
        else:
            current = None
    return [(name, job) for name, job in out]


def _docstring(source: str) -> str:
    try:
        return ast.get_docstring(ast.parse(source)) or ""
    except SyntaxError:
        return ""


def read_jobs(features: list[Feature], owner: dict[str, Owner], read: Callable[[str], str | None],
              tracked: set[str]) -> tuple[dict[str, str], list[str]]:
    """Each fork module's job (a part folder's under ``<folder>/``) and the problems: a module or part folder
    of a feature with no job line, a job line naming no file, a module named twice."""
    jobs: dict[str, str] = {}
    problems: list[str] = []
    mine: dict[str, list[str]] = {}
    for path, o in owner.items():
        if path.endswith(".py") and not path.endswith("__init__.py"):
            mine.setdefault(o.feature, []).append(path)
    dirs = {str(Path(p).parent) + "/" for p in tracked}
    for feature in features:
        home = feature.home
        if not home.endswith("/"):
            for path in mine.get(feature.id, []):
                jobs[path] = feature.does
            continue
        packages = sorted(p[: -len("__init__.py")] for p in tracked if p.startswith(home) and p.endswith("/__init__.py"))
        for package in packages:
            init = f"{package}__init__.py"
            for name, job in job_lines(_docstring(read(init) or "")):
                if name.endswith("/"):
                    target = package + name
                elif package + name in tracked or f"{package}{name}.py" in tracked:
                    target = package + name if package + name in tracked else f"{package}{name}.py"
                else:
                    target = name if init == feature.door and "/" in name else ""
                if not target or not (target in tracked or (target.endswith("/") and target in dirs)):
                    problems.append(f"{init}: job line ``{name}`` names no file of its folder")
                    continue
                if target in jobs:
                    problems.append(f"{target}: two job lines name it")
                jobs[target] = job
        for package in packages:
            if package != home and package not in jobs:
                problems.append(f"{package}: a part folder its parent's docstring gives no job line")
        # MUTATION: drop this loop and test_fork_feature_map's "a module with no job line is a problem" reddens.
        for path in mine.get(feature.id, []):
            if path not in jobs:
                where = feature.door if not path.startswith(home) else _nearest_init(path, home, tracked)
                problems.append(f"{path}: no job line (write it in {where})")
    return jobs, problems


def _nearest_init(path: str, home: str, tracked: set[str]) -> str:
    folder = Path(path).parent
    while str(folder) + "/" != home and f"{folder}/__init__.py" not in tracked:
        folder = folder.parent
    return f"{folder}/__init__.py"
