"""``hermes namespace seed`` is Developer Edition only (owner 2026-10-19). Temp roots only.

``probe``, ``list``, ``reset`` and ``delete`` ship on the bundled edition (the launcher's spawn path
calls ``probe``, its account removal ``delete``); the verb that carries data between namespaces
refuses ``namespace_dev_only`` there, before its implementation is imported, and touches nothing.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from hermes_cli import steward
from agent_runtime.install_roots import namespace_layout as ns
from agent_runtime.install_roots import ensure_manifest
from hermes_cli import namespace_cmd

QA = "stagec-smoke"


@pytest.fixture
def base(tmp_path: Path, monkeypatch) -> Path:
    root = tmp_path / ".hermes"
    (root / "agent-runtime").mkdir(parents=True)
    (root / "config.yaml").write_text("model: x\n", encoding="utf-8")
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)
    monkeypatch.setenv("HERMES_DEPENDENCY_ROOT", str(root))
    monkeypatch.setenv("HERMES_NAMESPACES_DIR", str(tmp_path / "hermes-namespaces"))
    for name in ("HERMES_NAMESPACE", "HERMES_LAUNCHER_SPAWNED"):
        monkeypatch.delenv(name, raising=False)
    return root


def _run(capsys, *argv: str) -> tuple[int, dict]:
    code = namespace_cmd.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


@pytest.fixture
def bundled(monkeypatch):
    monkeypatch.setattr(steward, "is_bundled_payload", lambda root: True)


def test_seed_refuses_on_the_bundled_edition_and_touches_nothing(base: Path, bundled, capsys, tmp_path: Path):
    """Red when the edition check is gone: the bundled seed would create and fill the namespace."""
    for argv in (("seed", QA, "--from", "base"), ("seed", QA, "--from", "base", "--dry-run")):
        code, out = _run(capsys, *argv)
        assert (code, out["reason"]) == (2, "namespace_dev_only"), argv
    assert not (tmp_path / "hermes-namespaces").exists()


def test_probe_list_reset_and_delete_still_run_on_the_bundled_edition(base: Path, bundled, capsys, tmp_path: Path):
    """Red when the edition gate spreads to the verbs the launcher's spawn and account-removal paths call."""
    ensure_manifest(ns.layout(QA, dict(os.environ)))
    assert _run(capsys, "probe", QA)[0] == 0
    code, listed = _run(capsys, "list")
    assert code == 0 and [row["id"] for row in listed["namespaces"]] == [QA]
    assert _run(capsys, "reset", QA)[0] == 0
    assert _run(capsys, "delete", QA)[0] == 0
    assert not (tmp_path / "hermes-namespaces" / QA).exists()


def test_a_build_without_the_seed_modules_refuses_typed(base: Path, capsys, monkeypatch):
    """Red when the dispatcher's import is unguarded: a bundle that omits the module would crash, not refuse."""
    monkeypatch.setitem(sys.modules, "agent_runtime.namespace_admin.namespace_seed", None)
    from agent_runtime import namespace_admin

    monkeypatch.delitem(vars(namespace_admin), "namespace_seed", raising=False)  # delattr would import it through the lazy door
    code, out = _run(capsys, "seed", QA, "--from", "base")
    assert (code, out["reason"]) == (2, "namespace_dev_only")


class _MissingPackage:
    """A meta-path finder: importing ``target`` fails the way a Python without ``package`` fails."""

    def __init__(self, target: str, package: str) -> None:
        self.target, self.package = target, package

    def find_spec(self, name, path=None, target=None):
        if name == self.target:
            raise ModuleNotFoundError(f"No module named {self.package!r}", name=self.package)


def test_a_seed_missing_a_package_names_the_package_not_the_build(base: Path, capsys, monkeypatch):
    """RT-NAMESPACE-SEED-SAYS-DEV-ONLY-WHEN-A-PACKAGE-IS-MISSING. Red when ``_absent`` blames the build for
    every ImportError (the machine seed said "not in this build (ruamel)"): the reason code stays, the
    message names the missing package; the verb's own module missing still says "not in this build"."""
    from agent_runtime import namespace_admin

    monkeypatch.delitem(sys.modules, "agent_runtime.namespace_admin.namespace_seed", raising=False)
    monkeypatch.delitem(vars(namespace_admin), "namespace_seed", raising=False)  # delattr would import it through the lazy door
    monkeypatch.setattr(sys, "meta_path", [_MissingPackage("agent_runtime.namespace_admin.namespace_seed", "ruamel"), *sys.meta_path])
    code, out = _run(capsys, "seed", QA, "--from", "base")
    assert (code, out["reason"]) == (2, "namespace_dev_only")
    assert "the package 'ruamel' is missing" in out["detail"] and "not in this build" not in out["detail"]

    own = namespace_cmd._absent("seed", ModuleNotFoundError("gone", name="agent_runtime.namespace_admin.namespace_seed"))
    assert "not in this build" in str(own) and own.reason is ns.Reason.DEV_ONLY
