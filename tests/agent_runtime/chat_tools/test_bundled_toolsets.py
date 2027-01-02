"""The bundled edition's toolset refusal and the per-agent approval record (RT-NAMESPACE-SHARED-CONFIG-SHELL-FAMILY B1).

Plan ``docs/agent-runtime-harness/archive/bundled-shell-family-opt-in-2026-10-21.md``. The edition is
faked by patching ``hermes_cli.steward.is_bundled_payload`` (the build-stamp predicate).

Killing mutation: return the profile's list on the Developer Edition too -> the Developer test reds.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.chat_tools import bundled_toolsets as bt

SHELL = {"terminal", "code_execution", "browser", "browser-use"}


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(bt, "profile_name", lambda: bt.DESKTOP_PROFILE)
    return tmp_path


def _edition(monkeypatch, bundled: bool) -> None:
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: bundled)


def _persona(memory=True):
    return SimpleNamespace(id="p1", hermes_profile=None, include_profile_memory=memory)


def test_the_developer_edition_disables_nothing(home, monkeypatch):
    _edition(monkeypatch, False)
    assert bt.bundled_disabled_toolsets(_persona()) == ()


def test_an_agent_with_memory_off_is_offered_no_memory_tool(home, monkeypatch):
    """Nor is it written down as switched off: with memory on again, and another switch used meanwhile, it is back."""
    _edition(monkeypatch, False)
    assert bt.bundled_disabled_toolsets(_persona(memory=False)) == ("memory",)
    record = bt.write_approval(home, "terminal", mode="revoke")
    assert [row["toolset"] for row in record["switched_off"]] == ["terminal"]
    assert bt.bundled_disabled_toolsets(_persona(memory=False)) == ("terminal", "memory")
    assert bt.bundled_disabled_toolsets(_persona()) == ("terminal",)


def test_the_bundled_edition_with_no_record_disables_the_profile_list(home, monkeypatch):
    _edition(monkeypatch, True)
    disabled = bt.bundled_disabled_toolsets(_persona())
    assert disabled == bt.bundled_profile().disabled_toolsets
    assert SHELL <= set(disabled)


def test_a_granted_toolset_leaves_the_list_and_a_revoke_restores_it(home, monkeypatch):
    _edition(monkeypatch, True)
    record = bt.write_approval(home, "terminal", mode="grant", reason="build the site", granted_by="operator")
    row = record["approvals"][0]
    assert record["schema_version"] == 2
    assert {k: row[k] for k in ("toolset", "granted_by", "edition", "reason")} == {
        "toolset": "terminal", "granted_by": "operator", "edition": "bundled", "reason": "build the site"}
    on_disk = json.loads((home / "approvals" / "toolsets.json").read_text(encoding="utf-8"))
    assert on_disk == record
    disabled = bt.bundled_disabled_toolsets(_persona())
    assert "terminal" not in disabled and (SHELL - {"terminal"}) <= set(disabled)
    bt.write_approval(home, "terminal", mode="revoke")
    assert "terminal" in bt.bundled_disabled_toolsets(_persona())


def test_a_toolset_with_no_platform_here_is_refused(home, monkeypatch):
    _edition(monkeypatch, True)
    with pytest.raises(bt.ToolsetApprovalRefused) as refused:
        bt.write_approval(home, "discord", mode="grant")
    assert refused.value.reason is bt.Reason.TOOLSET_NO_PLATFORM
    assert not (home / "approvals" / "toolsets.json").exists()


def test_a_toolset_whose_modules_do_not_ship_is_refused(home, monkeypatch):
    _edition(monkeypatch, True)
    monkeypatch.setattr(bt, "_toolset_ships", lambda name: name != "computer_use")
    with pytest.raises(bt.ToolsetApprovalRefused) as refused:
        bt.write_approval(home, "computer_use", mode="grant")
    assert refused.value.reason is bt.Reason.TOOLSET_NOT_SHIPPED


def test_a_toolset_that_cannot_run_here_is_not_granted(home, monkeypatch):
    """The browser's tool registers in the bundle, its program does not ship: a grant would change nothing.
    Mutation: ask the registry only whether a tool is registered."""
    from tools.registry import registry

    _edition(monkeypatch, True)
    monkeypatch.setattr(registry, "is_toolset_available", lambda name: name in ("terminal", "code_execution"))
    monkeypatch.setattr(registry, "get_tool_names_for_toolset", lambda _name: ["browser_exec"])
    with pytest.raises(bt.ToolsetApprovalRefused) as refused:
        bt.write_approval(home, "browser-use", mode="grant")
    assert refused.value.reason is bt.Reason.TOOLSET_NOT_SHIPPED


def test_what_the_bundled_edition_was_granted_is_not_the_developer_editions_to_change(home, monkeypatch):
    _edition(monkeypatch, True)
    bt.write_approval(home, "terminal", mode="grant")
    _edition(monkeypatch, False)
    bt.write_approval(home, "terminal", mode="revoke")
    assert bt.bundled_disabled_toolsets(_persona()) == ("terminal",)
    bt.write_approval(home, "terminal", mode="grant")
    assert bt.bundled_disabled_toolsets(_persona()) == ()
    _edition(monkeypatch, True)
    assert "terminal" not in bt.bundled_disabled_toolsets(_persona())


def test_a_hand_edited_row_outside_the_family_is_not_honoured(home, monkeypatch):
    _edition(monkeypatch, True)
    (home / "approvals").mkdir()
    (home / "approvals" / "toolsets.json").write_text(json.dumps(
        {"schema_version": 2, "approvals": [{"toolset": "discord"}, {"toolset": "browser"}]}), encoding="utf-8")
    disabled = set(bt.bundled_disabled_toolsets(_persona()))
    assert "discord" in disabled and "browser" not in disabled
