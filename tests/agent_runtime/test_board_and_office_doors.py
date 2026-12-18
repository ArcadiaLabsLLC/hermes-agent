"""What a consumer gets through ``agent_runtime.board`` and ``agent_runtime.office``, each feature's one door.

Each test reads the doors only (a workspace is made through the store door, as the CLI makes one). Each
carries the mutation that turns it red (``tests/mutation_claims.json``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _run_fresh(script: str, tmp_path: Path) -> dict:
    """``script`` in a fresh interpreter at the repo root; its last stdout line is JSON."""

    env = {**os.environ, "HERMES_HOME": str(tmp_path / "home"), "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-c", textwrap.dedent(script)], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


# MUTATION: the board door imports its rows module eagerly (``import agent_runtime.board.rows`` at its end)
# -> the bare import already holds a module of the feature.
def test_each_door_loads_a_module_only_when_its_name_is_read(tmp_path):
    seen = _run_fresh("""
        import json, sys
        import agent_runtime.board as board
        import agent_runtime.office as office
        mine = lambda: sorted(m for m in sys.modules if m.startswith(("agent_runtime.board.", "agent_runtime.office.")))
        at_import = mine()
        board.card_row
        office.PrefabStore
        print(json.dumps({"at_import": at_import, "after_read": mine()}))
    """, tmp_path)

    assert seen["at_import"] == []
    assert "agent_runtime.board.rows" in seen["after_read"]
    assert "agent_runtime.office.prefabs" in seen["after_read"]


# MUTATION: ``card_row`` drops the card's title (its ``"title": summary["title"],`` line deleted in board/rows.py)
# -> the CLI and runtime.board rows lose the title the caller wrote.
def test_a_card_added_through_the_board_door_reads_back_as_its_row():
    from agent_runtime.board import BoardStore, card_row, read_board
    from agent_runtime.store import WorkspaceStore

    workspace = WorkspaceStore().create(name="Door")
    card = BoardStore().add_card(workspace_id=workspace.id, title="Wire the door", priority="p1")

    row = card_row(card, full=True)
    assert (row["id"], row["title"], row["priority"]) == (card.card_id, "Wire the door", "p1")
    board = read_board(card.board_id)
    assert [c["card_id"] for c in board["cards"]] == [card.card_id]


def _prefab(label: str) -> bytes:
    return json.dumps({"v": 1, "label": label, "document": {"version": 9}}).encode()


# MUTATION: ``PrefabStore.save`` skips its ``label_holder`` check -> a second prefab takes a label the
# shelf already holds, and the shelf shows two prefabs with one name.
def test_the_prefab_shelf_refuses_a_label_another_prefab_holds():
    from agent_runtime.office import PrefabLabelTaken, PrefabStore

    shelf = PrefabStore("door-profile")
    shelf.save("first", _prefab("Desk cluster"))

    with pytest.raises(PrefabLabelTaken) as taken:
        shelf.save("second", _prefab("desk CLUSTER"))
    assert taken.value.held_by == "first"
    assert shelf.read("second") is None


# MUTATION: ``PrefabStore.save`` omits the expectation at the document store -> a write based on a stale sha overwrites the
# newer prefab.
def test_a_prefab_write_based_on_a_stale_sha_is_refused_and_names_the_current_one():
    import hashlib

    from agent_runtime.office import PrefabShaMismatch, PrefabStore

    shelf = PrefabStore("door-profile")
    first = _prefab("Lounge")
    shelf.save("lounge", first)
    newer = _prefab("Lounge v2")
    shelf.save("lounge", newer, expect_sha256=hashlib.sha256(first).hexdigest(), expect_provided=True)

    with pytest.raises(PrefabShaMismatch) as stale:
        shelf.save("lounge", _prefab("Lounge v3"), expect_sha256=hashlib.sha256(first).hexdigest(),
                   expect_provided=True)
    assert stale.value.current_sha256 == hashlib.sha256(newer).hexdigest()
    assert shelf.read("lounge") == newer
