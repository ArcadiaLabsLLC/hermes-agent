"""The workspaces door (``agent_runtime.workspaces``), read the way its consumers read it.

Killing mutations, each watched red:
* a door entry naming a module that no longer defines the name (``"bound_path"`` mapped back to
  ``workspace_slots``) -> ``test_every_door_name_resolves`` red;
* ``workspace_slot_show.show`` ignoring the loader it is passed (``default_context_files(record, path,
  lambda *a, **k: None)``) -> ``test_show_reads_default_context_files_through_the_callers_loader`` red.
"""

from __future__ import annotations

import types

import agent_runtime.workspaces as door
from agent_runtime.install_roots import write_machine_roots
from agent_runtime.store import WorkspaceStore
from agent_runtime.workspace_admin.workspace_slot_declare import declare
from agent_runtime.workspace_admin.workspace_slot_show import show


def test_every_door_name_resolves():
    """Every name the door lists is served by the module it names (upstream lines, serve_rpc and other
    features import only the door, so a stale entry is a broken import for all of them)."""

    missing = []
    for name in door.__all__:
        try:
            getattr(door, name)
        except (AttributeError, ImportError) as exc:
            missing.append(f"{name}: {exc}")
    assert missing == []


def test_show_reads_default_context_files_through_the_callers_loader(tmp_path):
    """The slots show answers which context file loads with no pick, read through the loader its
    caller passes (the turn's prompt-observability loader in production), never one it imports."""

    workspace = WorkspaceStore().create(name="Door").id
    checkout = tmp_path / "launcher"
    checkout.mkdir()
    (checkout / "AGENTS.md").write_text("agents rules", encoding="utf-8")
    (checkout / "CLAUDE.md").write_text("claude rules", encoding="utf-8")
    declare(workspace, [{"name": "launcher", "repo": {"clone_url": "https://x/launcher.git"}}],
                 issued_at="2026-10-04T12:00:00+00:00", machine="mach_test")
    write_machine_roots({}, workspace_roots={workspace: {"launcher": str(checkout)}}, dry_run=False)
    read = []

    def loader(path, *, allowed_names=None):
        read.append(path)
        content = "claude rules" if path.endswith("CLAUDE.md") else None  # AGENTS.md reads as empty
        return types.SimpleNamespace(content=content, receipt={})

    row = show(workspace, load=loader)["here"]["launcher"]
    assert row["default_context_files"] == ["CLAUDE.md"]
    assert read and all(path.startswith(str(checkout)) for path in read)
