"""A cut-down checkout an upstream fixture copies carries the fork files its copies need.

Upstream's PM, bundle and runner tests build a small checkout in ``tmp_path`` by copying a
named list out of the repo (``pm/``, ``hermes_cli/__init__.py``, ``scripts/run_tests.sh`` ...).
The fork's lines in those copied files reach fork-owned files the list never names:

- ``pm/``'s fork lines import ``hermes_cli.fork_install`` and ``hermes_cli.fork_postinstall`` (the doors of
  command-start and hermes-install, where c994c87d26 moved the ``pm/_fork_*`` modules), so a copied
  ``hermes_cli/__init__.py`` takes both folders with it;
- the fork's ``hermes_cli`` imports ``agent_runtime`` (``fork_install/namespace_bootstrap.py`` reads
  ``agent_runtime.install_roots``), so a copied ``hermes_cli/`` tree takes ``agent_runtime/``, and
  so does a copied ``pm/`` (its ``environment.py`` fork line imports ``agent_runtime.vocabulary``
  since f47c28079a);
- ``scripts/run_tests.sh`` sources the fork's ``scripts/_fork_test_env.sh``, which sources
  ``scripts/_managed_node_path.sh``; both travel with it;
- ``scripts/run_tests_parallel.py`` imports the fork's ``scripts/_fork_runner.py``, which travels with it.

For a marked test (applied by id from ``tests/_downstream/id_markers/fork_marks.py``) a copy the
test module (or a support module the mark's args name) makes whose source is exactly one of those
repo paths also lays its companions beside the copy, at the same relative place, unless the
fixture put them there itself. Upstream's files keep their bytes and their copy lists; every
other copy, production's included, runs unchanged.
"""

from __future__ import annotations

import importlib
import shutil
from pathlib import Path

import pytest

from tests._downstream.id_markers.reasons import FORK_FILES_TRAVEL_MARK as _MARK

_REPO = Path(__file__).resolve().parents[2]

#: A repo path an upstream fixture copies -> the fork paths its fork lines need beside it.
COMPANIONS: dict[str, tuple[str, ...]] = {
    "hermes_cli/__init__.py": ("hermes_cli/fork_install", "hermes_cli/fork_postinstall"),
    "hermes_cli": ("agent_runtime",),
    "pm": ("agent_runtime",),
    "scripts/run_tests.sh": ("scripts/_fork_test_env.sh", "scripts/_managed_node_path.sh"),
    "scripts/run_tests_parallel.py": ("scripts/_fork_runner.py",),
}

_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")


def _companions_for(src, dst) -> list[tuple[Path, Path]]:
    """(repo source, destination) for each companion of a copy of ``src`` to ``dst``."""
    try:
        relative = Path(src).resolve().relative_to(_REPO).as_posix()
    except (OSError, ValueError):
        return []
    needed = COMPANIONS.get(relative)
    if not needed:
        return []
    target = Path(dst)
    if target.is_dir() and not Path(src).is_dir():
        target = target / Path(src).name
    root = target
    for _ in Path(relative).parts:
        root = root.parent
    return [(_REPO / companion, root / companion) for companion in needed]


def _lay(pairs) -> None:
    for source, destination in pairs:
        if destination.exists() or destination.is_symlink():
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, destination, ignore=_IGNORE)
        else:
            shutil.copy2(source, destination)


class _TravellingShutil:
    """``shutil`` as one upstream test module sees it: its own copy calls carry companions.

    Only the test module's (and the support modules its mark names) ``shutil`` name is
    swapped; the ``shutil`` module itself, its recursion and production code stay untouched.
    """

    def __getattr__(self, name):
        return getattr(shutil, name)

    @staticmethod
    def copy2(src, dst, *args, **kwargs):
        result = shutil.copy2(src, dst, *args, **kwargs)
        _lay(_companions_for(src, dst))
        return result

    @staticmethod
    def copytree(src, dst, *args, **kwargs):
        result = shutil.copytree(src, dst, *args, **kwargs)
        _lay(_companions_for(src, dst))
        return result


@pytest.fixture(autouse=True)
def _fork_files_travel(request, monkeypatch):
    marker = request.node.get_closest_marker(_MARK)
    if marker is None:
        return
    travelling = _TravellingShutil()
    modules = [importlib.import_module(name) for name in marker.args]
    if not marker.args or hasattr(request.module, "shutil"):
        modules.append(request.module)
    for module in modules:
        monkeypatch.setattr(module, "shutil", travelling)


@pytest.hookimpl(specname="pytest_configure")
def pytest_configure_fork_files_travel(config):  # pytest hook
    config.addinivalue_line(
        "markers",
        f"{_MARK}: a copy of a repo path the fork's lines reach past (hermes_cli/__init__.py, "
        "hermes_cli/, scripts/run_tests.sh) lays its fork companions beside it (applied by id "
        "from tests/_downstream/id_markers/).",
    )
