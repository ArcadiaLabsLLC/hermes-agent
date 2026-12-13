"""The install door serves the namespace bootstrap: the boot's pre-parse and the runtime's namespace
reads reach it as ``hermes_cli.fork_install`` names (row
RT-PKG-THE-STORE-MCP-AND-INSTALL-FEATURES-HAVE-NO-FILES-LEFT-OUTSIDE-THEIR-HOMES)."""

from __future__ import annotations

from pathlib import Path

import pytest

import hermes_cli.fork_install as door
from hermes_cli.fork_install import namespace_bootstrap


def test_the_boots_pre_parse_through_the_door_homes_a_named_launch_inside_its_namespace(tmp_path: Path, monkeypatch):
    # MUTATION: point the door's "apply_cli_namespace" at another module and this reddens.
    monkeypatch.setattr(namespace_bootstrap, "long_paths_enabled", lambda: True)
    base = tmp_path / "install" / ".hermes"
    base.mkdir(parents=True)
    env = {"HERMES_HOME": str(base), "LOCALAPPDATA": str(tmp_path / "appdata"), "HERMES_LAUNCHER_SPAWNED": "1"}
    argv = ["hermes", "chat", "--namespace", "qa"]

    res = door.apply_cli_namespace(argv, env)

    assert argv == ["hermes", "chat"]
    assert Path(env["HERMES_HOME"]).is_relative_to(base.parent / "hermes-namespaces" / "qa")
    assert res.layout.manifest_path.is_file()
    with pytest.raises(door.NamespaceRefused):
        door.validate_id("Not An Id")


def test_every_bootstrap_name_the_door_serves_is_the_bootstraps_own():
    # MUTATION: drop "read_active_record" from the door's table and this reddens.
    served = [name for name, module in door._EXPORTS.items() if module == "namespace_bootstrap"]
    assert "read_active_record" in served and "apply_cli_namespace" in served
    assert all(getattr(door, name) is getattr(namespace_bootstrap, name) for name in served)
