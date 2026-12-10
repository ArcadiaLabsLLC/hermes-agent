"""Work's batched history agrees with separate, native path-limited logs through a merge."""

import os
import subprocess

from agent_runtime.work_store import note_history


def test_merge_parent_choice_and_merge_only_edits_match_git(tmp_path, monkeypatch):
    # Build Git objects directly. A newline and tab are legal Git filename bytes even on hosts
    # whose filesystem cannot check them out. Distinct commit times identify the chosen ancestor.
    def git(*args, data=None, stamp=1_700_000_000):
        when = f"{stamp} +0000"
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=test", "-c", "user.email=t@t", *args],
                              input=data, capture_output=True, check=True,
                              env={**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}).stdout.strip()

    git("init", "-q", "--bare")
    blobs = [git("hash-object", "-w", "--stdin", data=str(i).encode()) for i in range(4)]
    odd = 'one\ntwo\t" —.md'
    original = {"left.md": 0, "right.md": 0, "both.md": 0, odd: 0, "removed.md": 0}

    def commit(files, stamp, *parents):
        entries = b"".join(b"100644 blob " + blobs[index] + b"\t" + name.encode() + b"\0"
                           for name, index in files.items())
        subtree = git("mktree", "-z", data=entries)
        root = git("mktree", "-z", data=b"040000 tree " + subtree + b"\tbrain\0")
        return git("commit-tree", root.decode(), *[arg for parent in parents for arg in ("-p", parent)],
                   "-m", "test", stamp=stamp).decode()

    seed = commit(original, 1_700_000_000)
    left_files = {**original, "left.md": 1, "both.md": 2}
    right_files = {**original, "right.md": 1, "both.md": 2}
    left = commit(left_files, 1_700_000_100, seed)
    right = commit(right_files, 1_700_000_900, seed)
    merged_files = {**left_files, "right.md": 1, odd: 3, "merge-only.md": 2}
    del merged_files["removed.md"]
    tip = commit(merged_files, 1_700_001_000, left, right)

    names = {"brain/" + name for name in (*original, "merge-only.md", "never.md")} | {"brain"}
    oracle = {path: int(raw) if (raw := git("log", "-1", "--format=%ct", tip, "--", path)) else None for path in names}
    assert oracle == {"brain/left.md": 1_700_000_100, "brain/right.md": 1_700_000_900,
                      "brain/both.md": 1_700_000_100, "brain/" + odd: 1_700_001_000,
                      "brain/merge-only.md": 1_700_001_000, "brain/removed.md": 1_700_001_000,
                      "brain/never.md": None, "brain": 1_700_001_000}
    # Force parent frontiers to survive page boundaries (including the shared seed).
    monkeypatch.setattr(note_history, "_HISTORY_PAGE", 1)

    def history_git(args, **kwargs):
        return subprocess.run(["git", "-C", str(tmp_path), *args], check=False, capture_output=True, **kwargs)

    assert note_history.batch_note_times(history_git, tip, "brain", names) == oracle

    # A clean automatic merge changes the directory against both parents even though every
    # individual file matches a parent. A path log of the directory sees the merge itself.
    clean = commit({**left_files, "right.md": 1}, 1_700_002_000, left, right)
    split = {"brain", "brain/left.md", "brain/right.md"}
    assert note_history.batch_note_times(history_git, clean, "brain", split) == {
        path: int(git("log", "-1", "--format=%ct", clean, "--", path)) for path in split
    } == {"brain": 1_700_002_000, "brain/left.md": 1_700_000_100, "brain/right.md": 1_700_000_900}
    assert note_history.batch_note_times(history_git, clean, ".", {".", "brain/left.md"}) == {
        ".": 1_700_002_000, "brain/left.md": 1_700_000_100}
