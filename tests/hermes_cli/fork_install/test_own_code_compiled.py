"""An install and an update end by compiling Hermes' own code; a start after a pull by hand keeps what did not change."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hermes_cli import main, main_web_build
from hermes_cli.fork_install import compile_ahead

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    for name in (".git/HEAD", "start.py", "pkg/__init__.py", "pkg/deep/part.py", "tests/__init__.py", "docs/read.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr("pm.environments.project_python", lambda root: Path(sys.executable))
    monkeypatch.delenv("PYTHONPYCACHEPREFIX", raising=False)
    return tmp_path


def _compiled(root: Path) -> set[str]:
    return {name for name in ("start.py", "pkg/__init__.py", "pkg/deep/part.py", "tests/__init__.py", "docs/read.py")
            if Path(importlib.util.cache_from_source(str(root / name))).is_file()}


def test_all_that_a_start_loads_is_compiled(checkout, capsys):
    assert compile_ahead(checkout)
    assert _compiled(checkout) == {"start.py", "pkg/__init__.py", "pkg/deep/part.py"}
    assert "Preparing" in capsys.readouterr().out
    part = checkout / "pkg/deep/part.py"
    seen = subprocess.run([sys.executable, "-v", "-I", "-c", f"import sys; sys.path.insert(0, {str(checkout)!r}); import pkg.deep.part"],
                          capture_output=True, text=True, check=True).stderr
    assert f"matches {part}" in seen and "wrote" not in seen


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_an_update_ends_with_everything_compiled(checkout, tmp_path_factory, platform):
    """In a process of its own, as an update's last part runs, with its own compiled files elsewhere."""
    (checkout / ".git/HEAD").write_text("a" * 40, encoding="utf-8")
    home = str(tmp_path_factory.mktemp("home"))
    ends = f"""
import sys
from pathlib import Path
from hermes_cli import _subprocess_compat, main, update_cmd_maint
import pm.environments
main.PROJECT_ROOT = Path({str(checkout)!r})
main._refresh_bootstrap_cache_scripts = lambda branch: None
pm.environments.project_python = lambda root: Path(sys.executable)
_subprocess_compat.windows_hide_flags = lambda: 0
sys.platform = {platform!r}
update_cmd_maint._sweep_bytecode_after_update("main")
"""
    said = subprocess.run([sys.executable, "-X", f"pycache_prefix={home}/own", "-c", ends], cwd=ROOT, capture_output=True,
                          text=True, timeout=60, check=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT), "HERMES_HOME": home, "HOME": home})
    assert _compiled(checkout) == {"start.py", "pkg/__init__.py", "pkg/deep/part.py"}, said.stdout + said.stderr
    assert (checkout / main_web_build._BYTECODE_FINGERPRINT_FILE).read_text(encoding="utf-8").endswith("a" * 40)
    assert ("Preparing" if platform == "win32" else "Precompiled") in said.stdout


def test_a_pull_by_hand_keeps_what_did_not_change(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.email=t@e.invalid", "-c", "user.name=T", *args], cwd=tmp_path, check=True, capture_output=True)

    monkeypatch.setattr("pm.environments.project_python", lambda root: Path(sys.executable))
    monkeypatch.setattr(main, "PROJECT_ROOT", tmp_path)
    for name in ("pkg/__init__.py", "pkg/same.py", "pkg/other.py", "left/__init__.py", "left/gone.py"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("VALUE = 1\n", encoding="utf-8")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "one")
    main._sweep_stale_bytecode_if_checkout_changed()
    assert compile_ahead(tmp_path)
    other = tmp_path / "pkg/other.py"
    written = other.stat().st_mtime_ns
    other.write_text("VALUE = 2\n", encoding="utf-8")
    os.utime(other, ns=(written, written))  # of the same size and the same second: Python alone would run the old code
    git("rm", "-qr", "left")
    git("add", ".")
    git("commit", "-qm", "two")

    main._sweep_stale_bytecode_if_checkout_changed()

    assert {path.name.split(".")[0] for path in tmp_path.rglob("*.pyc")} == {"__init__", "same"}
    assert not (tmp_path / "left").exists()
    runs = subprocess.run([sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(tmp_path)!r}); from pkg.other import VALUE; print(VALUE)"],
                          capture_output=True, text=True, check=True)
    assert runs.stdout == "2\n"


def test_the_bundled_edition_is_never_written_to(checkout):
    (checkout / ".git/HEAD").unlink()
    (checkout / ".git").rmdir()
    assert not compile_ahead(checkout)
    assert _compiled(checkout) == set()


def test_a_failure_leaves_the_install_standing(checkout, capsys, monkeypatch):
    monkeypatch.setattr("pm.environments.project_python", lambda root: root / "no-python")
    assert not compile_ahead(checkout)
    assert "takes longer" in capsys.readouterr().out
