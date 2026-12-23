"""You can undo an action Lens took (row ``RT-LENS-UNDO-ACTION``, ``agent_runtime/lens/undo.py``).

The act harness (``test_lens_act.py``): each call goes through the real eternia-harness hooks, and the
"tool" itself is the test writing the file between the gate and ``post_tool_call``.

Killing mutations (each red recorded in the row's commit):

* the gate takes no before image (``capture`` answers None) -> every write is "cannot be undone", a proposal;
* ``undo`` restores nothing (the image is never written back) -> the edited file keeps Lens's text;
* ``undo`` keeps a file the action created -> it stays on disk;
* ``_as_the_action_left_it`` answers True -> an undo writes over what a person wrote since;
* the ``undone_by`` check dropped -> a second undo is not refused.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from test_lens_act import _act, _actions, hooks
from test_lens_exit_door import _armed, _forge, _rpc, door


def _writes(door, hooks, monkeypatch, *writes):
    """During the turn, each ``(tool, path, text)`` passes the gate, is written, then finishes ok."""

    seen = []

    def during(args):
        import agent_runtime.vocabulary as binding

        agent = SimpleNamespace(_persona_chat_client_message_id=args.client_message_id)
        monkeypatch.setattr(binding, "current_persona_turn_agent", lambda: agent)
        for i, (tool, path, text) in enumerate(writes):
            tool_args = {"path": str(path), "content": text}
            verdict = hooks.refuse_tool_call(tool_name=tool, args=tool_args, tool_call_id=f"call_{i}")
            seen.append(None if verdict is None else verdict["message"])
            if verdict is None:
                Path(path).write_text(text, encoding="utf-8")
                hooks.record_turn_outcome(tool_name=tool, args=tool_args, tool_call_id=f"call_{i}", status="ok")

    door.during = during
    return seen


def test_an_edited_file_and_a_created_file_are_both_undone(door, hooks, guardian, monkeypatch, tmp_path):
    edited, created = tmp_path / "cpu.md", tmp_path / "new.md"
    edited.write_text("before\n", encoding="utf-8")
    _armed(_act())
    seen = _writes(door, hooks, monkeypatch, ("write_file", edited, "lens wrote this\n"),
                   ("write_file", created, "a new note\n"))
    assert _forge(door).tick() == ["forged"] and seen == [None, None]
    first, second = _actions()
    assert first["undo_handle"] == {"kind": "file", "path": str(edited), "existed": True} and first["undoable"]
    assert second["undo_handle"] == {"kind": "file", "path": str(created), "existed": False}

    answer = _rpc("runtime.lens.undo", {"action_id": first["action_id"]})["result"]
    assert edited.read_text(encoding="utf-8") == "before\n"
    assert answer["action"]["undone_by"] == answer["receipt"]["action_id"]
    receipt = answer["receipt"]
    assert (receipt["tool"], receipt["decided_by"], receipt["result"], receipt["why"], receipt["undoable"]) == (
        "undo", "owner", "ran", "undo", False)

    _rpc("runtime.lens.undo", {"action_id": second["action_id"]})
    assert not created.exists()
    again = _rpc("runtime.lens.undo", {"action_id": first["action_id"]})["error"]
    assert again["data"]["reason"] == "action_already_undone"


def test_an_undo_never_takes_back_what_was_written_since(door, hooks, guardian, monkeypatch, tmp_path):
    edited, created = tmp_path / "cpu.md", tmp_path / "new.md"
    edited.write_text("before\n", encoding="utf-8")
    _armed(_act())
    _writes(door, hooks, monkeypatch, ("write_file", edited, "lens wrote this\n"),
            ("write_file", created, "a new note\n"))
    _forge(door).tick()
    for path in (edited, created):
        path.write_text("a person wrote this\n", encoding="utf-8")
    ids = [found["action_id"] for found in _actions()]
    refused = [_rpc("runtime.lens.undo", {"action_id": one})["error"]["data"]["reason"] for one in ids]
    assert refused == ["action_file_changed"] * 2
    assert [path.read_text(encoding="utf-8") for path in (edited, created)] == ["a person wrote this\n"] * 2
    # Once the file is as Lens left it, the same undo runs.
    edited.write_text("lens wrote this\n", encoding="utf-8")
    assert _rpc("runtime.lens.undo", {"action_id": ids[0]})["result"]["receipt"]["result"] == "ran"
    assert edited.read_text(encoding="utf-8") == "before\n"


def test_what_cannot_be_undone_says_so(door, hooks, guardian, monkeypatch, tmp_path):
    _armed(_act(("write_file", "apply_patch")))
    seen = _writes(door, hooks, monkeypatch, ("write_file", tmp_path, "a directory"))  # no image of a directory
    _forge(door).tick()

    [proposed] = _actions()
    assert (proposed["result"], proposed["why"], proposed["undo_handle"]) == ("proposed", "cannot_be_undone", None)
    assert seen[0].startswith("Sent to the owner")
    refused = _rpc("runtime.lens.undo", {"action_id": proposed["action_id"]})["error"]
    assert refused["data"]["reason"] == "action_cannot_be_undone"
    missing = _rpc("runtime.lens.undo", {"action_id": "lens-action-unknown"})["error"]
    assert missing["data"]["reason"] == "action_not_found"


def test_competing_undo_refused_before_a_second_restore(monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from agent_runtime.lens import undo
    from agent_runtime.lens.store import LensStore
    from agent_runtime.lens.store_actions import record_action, set_after_digest

    store = LensStore()
    target = tmp_path / "note"
    target.write_bytes(b"after")
    image = undo.BeforeImage(str(target), True, b"before")
    original = record_action(store, episode_id="episode", monitor_id="monitor", turn_id="turn",
                             tool="write_file", arguments={}, verdict=None, decided_by="rules", result="ran",
                             why=None, undoable=True, created_ms=100, undo_handle=image.handle())
    undo.keep_image(store, original["action_id"], image)
    set_after_digest(store, original["action_id"], undo.file_digest(target))
    params = {"action_id": original["action_id"]}
    entered, release = Event(), Event()
    restore = undo.os.replace
    attempts = []

    def observe_replace(src, dest):
        if dest == target:
            attempts.append(dest)
            if len(attempts) == 1:
                entered.set()
                assert release.wait(10)
        return restore(src, dest)

    monkeypatch.setattr(undo.os, "replace", observe_replace)
    with ThreadPoolExecutor(max_workers=1) as pool:
        winner = pool.submit(_rpc, "runtime.lens.undo", params)
        try:
            assert entered.wait(10)
            loser = _rpc("runtime.lens.undo", params)
        finally:
            release.set()
        result = winner.result()
    assert attempts == [target]
    assert loser["error"]["data"]["reason"] == "action_already_undone"
    assert result["result"]["action"]["undone_by"] == result["result"]["receipt"]["action_id"]
    assert target.read_bytes() == b"before"



def test_failed_restore_keeps_a_receipt_and_can_be_retried(monkeypatch, tmp_path):
    from agent_runtime.lens import undo
    from agent_runtime.lens.store import LensStore
    from agent_runtime.lens.store_actions import record_action, set_after_digest

    store = LensStore()
    target = tmp_path / "note"
    target.write_bytes(b"after")
    image = undo.BeforeImage(str(target), True, b"before")
    original = record_action(store, episode_id="episode", monitor_id="monitor", turn_id="turn",
                             tool="write_file", arguments={}, verdict=None, decided_by="rules", result="ran",
                             why=None, undoable=True, created_ms=100, undo_handle=image.handle())
    undo.keep_image(store, original["action_id"], image)
    set_after_digest(store, original["action_id"], undo.file_digest(target))
    params = {"action_id": original["action_id"]}
    restore = undo.os.replace

    def full_disk(src, dest):
        if dest == target:
            raise OSError("no space left")
        return restore(src, dest)

    monkeypatch.setattr(undo.os, "replace", full_disk)
    failed = _rpc("runtime.lens.undo", params)["result"]
    assert failed["action"]["undone_by"] is None
    assert failed["receipt"]["result"] == "failed"
    monkeypatch.setattr(undo.os, "replace", restore)
    retried = _rpc("runtime.lens.undo", params)["result"]
    assert retried["receipt"]["result"] == "ran"
    assert retried["action"]["undone_by"] == retried["receipt"]["action_id"]
    assert target.read_bytes() == b"before"
