"""An account's folder moved: what is stored by its old path names the same place in the new one, and nothing else does."""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import namespace_layout as ns, path_here, place_in
from agent_runtime.install_roots import stamped_manifest, write_manifest
from agent_runtime.namespace_admin import namespace_admin as admin

ACCOUNT = "acct-0123456789abcdef"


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
