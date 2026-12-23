"""An account's folder moved: what is stored by its old path names the same place in the new one, and nothing else does."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import NamespaceRefused, namespace_layout as ns, path_here, place_in
from agent_runtime.install_roots import stamped_manifest, write_manifest
from agent_runtime.namespace_admin import namespace_admin as admin
from hermes_cli.namespace_cmd import move_steps

ACCOUNT = "acct-0123456789abcdef"
WS = "ws_garden"


def test_only_what_lay_in_the_old_folder_moves():
    """KILLING MUTATION: compare the text's beginning in ``place_in`` -> ``/a/home2`` moves too."""
    here = PurePosixPath("/b/home")
    assert {path: place_in(path, ["/a/home"], here) for path in (
        "/a/home", "/a/home/x/y", "/a/home2", "/a/home2/x", "/a", "/A/home/x", "/a/home/../other", "x/y", "")} == {
        "/a/home": "/b/home", "/a/home/x/y": "/b/home/x/y", "/a/home2": None, "/a/home2/x": None, "/a": None,
        "/A/home/x": None, "/a/home/../other": None, "x/y": None, "": None}
    there = PureWindowsPath(r"D:\Eternia\home")
    assert {path: place_in(path, [r"C:\Users\Me\home"], there) for path in (
        r"C:\Users\Me\home\x", "c:/users/me/HOME/X", r"C:\Users\Me\home2\x", r"E:\Users\Me\home\x")} == {
        r"C:\Users\Me\home\x": r"D:\Eternia\home\x", "c:/users/me/HOME/X": r"D:\Eternia\home\X",
        r"C:\Users\Me\home2\x": None, r"E:\Users\Me\home\x": None}


@pytest.fixture
def account(tmp_path, monkeypatch):
    """``root``: where the account is; ``move(folder)``: it moves there, and this process is the account's there."""
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)
    env = {"HERMES_DEPENDENCY_ROOT": str(tmp_path / ".hermes")}
    item = ns.layout(ACCOUNT, env)
    (item.root / "profiles" / "neko").mkdir(parents=True)
    write_manifest(item.manifest_path, stamped_manifest({"schema": 1, "id": ACCOUNT}))
    box = SimpleNamespace(outside=tmp_path / "person")

    def live(root):
        box.root = root
        monkeypatch.setenv("HERMES_HOME", str(root))
        monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(root / "agent-runtime"))

    def move(folder, steps=(), keep=True):
        answer = admin.move(ACCOUNT, str(tmp_path / folder), {**env, "HERMES_NAMESPACES_DIR": str(box.root.parent)},
                            serve=admin.NO_SEPARATE_SERVE, keep=keep, steps=steps)
        live(Path(answer["root"]))

    box.move = move
    live(item.root)
    return box


def test_every_move_adds_where_the_account_lived(account):
    """KILLING MUTATION: ``former_roots_after_move`` answers *old* alone -> after the second move the first is unknown."""
    first = account.root
    assert path_here(str(first / "x")) == str(first / "x")
    account.move("one", keep=False)
    second = account.root
    account.move("two")
    assert {path_here(str(old / "x")) for old in (first, second, account.root)} == {str(account.root / "x")}
    assert path_here(str(first.with_name(first.name + "0") / "x")) == str(first.with_name(first.name + "0") / "x")
    account.move(first.parent.name)
    assert account.root == first
    assert path_here(str(first / "x")) == str(first / "x") == path_here(str(second / "x"))


def test_what_hermes_stored_by_path_is_read_where_it_is_now(account):
    """Two moves, nothing rewritten: each reader finds its own in the new folder, and what lies outside stays."""
    from agent_runtime.chat_media import artifact_for, media_declarations
    from agent_runtime.install_roots.machine_roots import load_machine_roots, write_machine_roots
    from agent_runtime.lens import undo
    from agent_runtime.lens.store import LensStore
    from agent_runtime.lens.store_actions import record_action, set_after_digest
    from agent_runtime.local_llm.config import ConfigStore, default_config
    from agent_runtime.messaging.platforms.models import Platform
    from agent_runtime.messaging.platforms.owner_turns import OwnerTurns
    from agent_runtime.turn_requests import note_run, run_record_path, sent_runs
    from agent_runtime.turn_run.authority_policy import _run_record
    from agent_runtime.workspaces.slots.workspace_slot_env import set_slot_fill, slot_fill

    first, outside = account.root, str(account.outside / "project")
    clone, home = first / "repos" / "garden" / "app", first / "profiles" / "neko"
    picture, given = first / "images" / "cat.png", first / "agent-runtime" / "operator_files" / "plan.pdf"
    for path in (picture, given):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"bytes")
    write_machine_roots({"tools": outside}, workspace_roots={WS: {"app": str(clone), "site": outside}}, dry_run=False)
    set_slot_fill(WS, "app", env={"DATA": str(clone / "data"), "MODE": "test"}, tool_paths={"flutter": outside},
                  path_prepend=[str(clone / "bin")], dotenv=".env", venv=str(clone / ".venv"))
    note_run("work:r", "chat", {"rows": ["RT-1"]}, home=str(home))
    run_record_path("work:r").write_text(json.dumps({"workdir": str(clone)}), encoding="utf-8")
    llama = default_config() | {"model_roots": [str(first / "models"), outside]}
    ConfigStore(first / "config.yaml").write(llama)
    lens = LensStore()
    lens_wrote = clone / "note.md"
    lens_wrote.parent.mkdir(parents=True)
    lens_wrote.write_text("after", encoding="utf-8")
    before = undo.BeforeImage(str(lens_wrote), True, b"before")
    acted = record_action(lens, episode_id="e", monitor_id="m", turn_id="t", tool="write_file", arguments={}, verdict=None,
                          decided_by="rules", result="ran", why=None, undoable=True, created_ms=1, undo_handle=before.handle())
    undo.keep_image(lens, acted["action_id"], before)
    set_after_digest(lens, acted["action_id"], undo.file_digest(lens_wrote))
    turns = OwnerTurns(None, None, None, platform=Platform.TELEGRAM, scope=None)
    turns._dir().mkdir(parents=True)
    (turns._dir() / "1.json").write_text(json.dumps({"state": "sent", "at": 1, "home": str(home)}), encoding="utf-8")

    account.move("one")
    account.move("two", keep=False)

    clone, home = (account.root / path.relative_to(first) for path in (clone, home))
    roots = load_machine_roots()
    assert (roots.get("tools"), roots.workspace_roots) == (Path(outside), {WS: {"app": str(clone), "site": outside}})
    fill = slot_fill(WS, "app")
    assert (fill.env, fill.tool_paths, fill.path_prepend, fill.dotenv, fill.venv) == (
        {"DATA": str(clone / "data"), "MODE": "test"}, {"flutter": outside}, (str(clone / "bin"),), ".env",
        str(clone / ".venv"))
    assert [note["home"] for note in sent_runs("rows")] == [str(home)]
    assert _run_record("work:r", AssertionError)[0]["workdir"] == str(clone)
    assert [note["home"] for _path, note in turns.notes()] == [str(home)]
    assert ConfigStore(account.root / "config.yaml").read()["model_roots"] == [str(account.root / "models"), outside]
    undo.undo(LensStore(), acted["action_id"], now_ms=2)
    assert (clone / "note.md").read_text(encoding="utf-8") == "before"
    assert lens_wrote.read_text(encoding="utf-8") == "after"
    said = f"Here:\nMEDIA:{picture}\nFILE:{given}"
    assert media_declarations(said) == [str(picture), str(given)]
    assert [artifact_for(name).path for name in media_declarations(said)] == [
        account.root / path.relative_to(first) for path in (picture, given)]


def test_a_step_that_fails_undoes_the_move(account):
    """A chat store that is none can not be put right: no copy stays, and the account is where it was."""
    (account.root / "profiles" / "neko" / "state.db").write_text("not a store, and longer than its header" * 9, encoding="utf-8")
    before = {path: path.read_bytes() for path in account.root.rglob("*") if path.is_file()}
    with pytest.raises(NamespaceRefused) as refused:
        account.move("one", move_steps(), keep=False)
    assert refused.value.reason.value == "namespace_move_failed" and not (account.outside.parent / "one" / ACCOUNT).exists()
    assert {path: path.read_bytes() for path in account.root.rglob("*") if path.is_file()} == before


def test_a_scheduled_job_works_in_its_folder(account):
    """In the root and each profile; a profile that is a link to a home of the person's own keeps every byte."""
    jobs = [{"id": "in", "workdir": str(account.root / "repos" / "a")}, {"id": "out", "workdir": str(account.outside)},
            {"id": "none", "workdir": None}]
    for home in (account.root, account.root / "profiles" / "neko"):
        (home / "cron").mkdir()
        (home / "cron" / "jobs.json").write_text(json.dumps({"jobs": jobs, "updated_at": "then"}), encoding="utf-8")
    linked = account.outside / "home" / "cron" / "jobs.json"
    linked.parent.mkdir(parents=True)
    linked.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    (account.root / "profiles" / "mika").symlink_to(account.outside / "home", target_is_directory=True)
    account.move("one", move_steps())
    assert json.loads(linked.read_text(encoding="utf-8")) == {"jobs": jobs}
    jobs[0]["workdir"] = str(account.root / "repos" / "a")
    for home in (account.root, account.root / "profiles" / "neko"):
        assert json.loads((home / "cron" / "jobs.json").read_text(encoding="utf-8")) == {"jobs": jobs, "updated_at": "then"}


def _git(folder, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=folder,
                          capture_output=True, text=True, timeout=20, check=True)
    return done.stdout.strip()


def test_a_worktree_stays_with_its_clone(account):
    """The kept old folder is a clone with its worktree too: neither learns of the other pair."""
    clone, lane = account.root / "repos" / "garden" / "app", account.root / "repos" / "garden" / ".worktrees" / "lane"
    clone.mkdir(parents=True)
    _git(clone, "init", "-q")
    _git(clone, "commit", "-q", "--allow-empty", "-m", "one")
    abroad = account.outside / "abroad"
    _git(clone, "worktree", "add", "-q", str(lane))
    _git(clone, "worktree", "add", "-q", str(abroad))
    (lane / "draft.txt").write_text("mine", encoding="utf-8")
    old, links = account.root, {path: path.read_bytes() for tree in (clone / ".git" / "worktrees", lane, abroad)
                                for path in tree.rglob("*") if path.is_file()}

    account.move("one", move_steps())

    now, tree = (account.root / path.relative_to(old) for path in (clone, lane))
    _git(now, "worktree", "prune")
    assert f"worktree {tree.as_posix()}" in _git(now, "worktree", "list", "--porcelain").splitlines()
    assert Path(_git(tree, "rev-parse", "--path-format=absolute", "--git-common-dir")) == now / ".git"
    assert _git(tree, "status", "--porcelain") == "?? draft.txt"
    assert {path: path.read_bytes() for path in links} == links
