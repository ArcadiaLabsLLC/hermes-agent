"""The install door serves the boot's namespace pre-parse, and the namespace rules it applies are the install-roots
door's (rows RT-PKG-THE-STORE-MCP-AND-INSTALL-FEATURES-HAVE-NO-FILES-LEFT-OUTSIDE-THEIR-HOMES,
RT-PKG-WHERE-THIS-INSTALL-KEEPS-ITS-FILES-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR)."""

from __future__ import annotations

from pathlib import Path

import pytest

import agent_runtime.install_roots as roots_door
import hermes_cli.fork_install as door
from agent_runtime.install_roots import namespace_layout


def test_the_boots_pre_parse_through_the_door_homes_a_named_launch_inside_its_namespace(tmp_path: Path, monkeypatch):
    # MUTATION: point the door's "apply_cli_namespace" at another module and this reddens.
    monkeypatch.setattr(namespace_layout, "long_paths_enabled", lambda: True)
    base = tmp_path / "install" / ".hermes"
    base.mkdir(parents=True)
    env = {"HERMES_HOME": str(base), "LOCALAPPDATA": str(tmp_path / "appdata"), "HERMES_LAUNCHER_SPAWNED": "1"}
    argv = ["hermes", "chat", "--namespace", "qa"]

    res = door.apply_cli_namespace(argv, env)

    assert argv == ["hermes", "chat"]
    assert Path(env["HERMES_HOME"]).is_relative_to(base.parent / "hermes-namespaces" / "qa")
    assert res.layout.manifest_path.is_file()
    with pytest.raises(roots_door.NamespaceRefused):
        roots_door.validate_id("Not An Id")


def test_the_install_door_serves_only_the_pre_parse_and_no_namespace_rule():
    # MUTATION: add "read_active_record": "namespace_bootstrap" back to the install door's table and this reddens.
    served = {name for name, module in door._EXPORTS.items() if module == "namespace_bootstrap"}
    assert served == {"apply_cli_namespace", "env_updates", "resolve_cli"}
    assert not set(door.__all__) & {"read_active_record", "layout", "NamespaceRefused", "validate_id"}
