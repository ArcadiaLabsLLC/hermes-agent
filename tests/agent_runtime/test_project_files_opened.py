"""Project reads use the opened regular file and its revision."""

import os
from pathlib import Path

import pytest

from agent_runtime.project_files import reader
from agent_runtime.project_files import ProjectFileRefusal


@pytest.mark.skipif(os.name != "posix", reason="directory-relative POSIX open")
def test_a_moved_open_parent_does_not_serve_a_file(tmp_path, monkeypatch):
    root = tmp_path / "root"
    folder = root / "folder"
    folder.mkdir(parents=True)
    (folder / "note.txt").write_text("original")
    real_open = os.open

    def open_after_move(path, flags, *, dir_fd=None):
        if path == "note.txt" and dir_fd is not None:
            folder.rename(tmp_path / "moved")
        return real_open(path, flags, dir_fd=dir_fd)

    monkeypatch.setattr(reader.os, "open", open_after_move)
    with pytest.raises(ProjectFileRefusal, match="outside_root"):
        reader.read(str(root), "folder/note.txt")


@pytest.mark.skipif(os.name != "posix", reason="POSIX FIFO")
def test_read_and_ignore_probe_refuse_a_special_file(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    os.mkfifo(root / "pipe")
    os.mkfifo(root / ".gitignore")
    with pytest.raises(ProjectFileRefusal, match="not_a_file"):
        reader.read(str(root), "pipe")
    assert reader.tree(str(root))["entries"] == []


def test_a_symlink_cannot_supply_ignore_rules(tmp_path):
    (tmp_path / "visible.txt").write_text("visible")
    rules = tmp_path / "rules.txt"
    rules.write_text("visible.txt\n")
    try:
        (tmp_path / ".gitignore").symlink_to(Path("rules.txt"))
    except OSError:
        pytest.skip("symlinks unavailable")
    assert "visible.txt" in {entry["path"] for entry in reader.tree(str(tmp_path))["entries"]}
