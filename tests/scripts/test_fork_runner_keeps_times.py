"""``scripts/_fork_runner.py`` (``keep_times``): every ordinary run keeps its files' times in one shared record."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import _fork_runner as record


@pytest.fixture
def tree(tmp_path: Path, monkeypatch) -> Path:
    """A worktree of a clone: its ``.git`` is a file that names the clone's shared directory."""

    own = tmp_path / "clone" / ".git" / "worktrees" / "lane"
    own.mkdir(parents=True)
    (own / "commondir").write_text("../..\n")
    root = tmp_path / "lane"
    root.mkdir()
    (root / ".git").write_text(f"gitdir: {own}\n")
    monkeypatch.setattr(record, "_started", set())
    monkeypatch.setattr(record.atexit, "register", lambda *call: None)
    return root


def test_a_runs_clean_files_reach_the_clones_record_and_an_old_time_does_not(tree: Path):
    before = {"tests/a/test_red.py": 9.0, "tests/a/test_clean.py": 4.0, "tests/a/test_other.py": 1.0}
    for name in ("tests/a/test_red.py", "tests/a/test_clean.py", "tests/a/test_new.py"):
        record.note_time(tree / name, tree)
    record.note_time(tree.parent / "probe" / "test_probe.py", tree)  # outside the checkout: not a file of the repo
    # test_red.py failed, so the runner left its old entry; test_other.py was not in this run.
    after = {**before, "tests/a/test_clean.py": 3.5, "tests/a/test_new.py": 0.7, "/x/probe/test_probe.py": 0.1}
    (tree / "test_durations.json").write_text(json.dumps(after))

    # MUTATION: drop the comparison with `before` in keep_times() and test_red.py's old 9.0 s is kept as new.
    assert record.keep_times(tree, before) == 2

    lines = (tree.parent / "clone" / ".git" / record.TIMES_RECORD).read_text().splitlines()
    kept = [json.loads(line) for line in lines]
    assert [(k["f"], k["s"]) for k in kept] == [("tests/a/test_clean.py", 3.5), ("tests/a/test_new.py", 0.7)]
    assert all(k["t"] > 0 and k["run"] for k in kept)


def test_a_run_without_times_or_without_git_writes_nothing_and_fails_nothing(tree: Path):
    record.note_time(tree / "tests/a/test_clean.py", tree)
    assert record.keep_times(tree, {}) == 0
    (tree / ".git").unlink()
    (tree / "test_durations.json").write_text('{"tests/a/test_clean.py": 1.0}')
    assert record.keep_times(tree, {}) == 0
