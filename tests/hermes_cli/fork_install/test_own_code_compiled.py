"""An install and an update end by compiling Hermes' own code; the next start then finds it."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from hermes_cli.fork_install import compile_ahead


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    for name in (".git/HEAD", "start.py", "pkg/__init__.py", "pkg/deep/part.py", "tests/__init__.py", "docs/read.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr("pm.environments.project_python", lambda root: Path(sys.executable))
    monkeypatch.setattr(sys, "pycache_prefix", None)
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    return tmp_path


def _compiled(root: Path) -> set[str]:
    return {name for name in ("start.py", "pkg/__init__.py", "pkg/deep/part.py", "tests/__init__.py", "docs/read.py")
            if Path(importlib.util.cache_from_source(str(root / name))).is_file()}


# MUTATION: refuse "win32" as upstream does, and the second case reddens.
@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_all_that_a_start_loads_is_compiled_on_windows_too(checkout, capsys, monkeypatch, platform):
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr("hermes_cli._subprocess_compat.windows_hide_flags", lambda: 0)
    assert compile_ahead(checkout)
    assert _compiled(checkout) == {"start.py", "pkg/__init__.py", "pkg/deep/part.py"}
    assert "Preparing" in capsys.readouterr().out
    part = checkout / "pkg/deep/part.py"
    seen = subprocess.run([sys.executable, "-v", "-I", "-c", f"import sys; sys.path.insert(0, {str(checkout)!r}); import pkg.deep.part"],
                          capture_output=True, text=True, check=True).stderr
    assert f"matches {part}" in seen and "wrote" not in seen


def test_the_bundled_edition_is_never_written_to(checkout):
    (checkout / ".git/HEAD").unlink()
    (checkout / ".git").rmdir()
    assert not compile_ahead(checkout)
    assert _compiled(checkout) == set()


def test_a_failure_leaves_the_install_standing(checkout, capsys, monkeypatch):
    monkeypatch.setattr("pm.environments.project_python", lambda root: root / "no-python")
    assert not compile_ahead(checkout)
    assert "takes longer" in capsys.readouterr().out
