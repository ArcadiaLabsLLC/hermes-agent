"""``runtime.files.keys``: the files of a folder's next push that hold a password or a key, asked at the serve's door.

Every key is made up; the answer never carries one."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agent_runtime.project_files import push_keys
from agent_runtime.serve_methods import serve_rpc

KEY = "OPENAI_API_KEY=Zq7madeup0Value1For2Probe3xyz\n"


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main",
                    *args], cwd=folder, check=True, capture_output=True)


def _commit(folder: Path, files: dict[str, str | None]) -> None:
    for name, text in files.items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.unlink(missing_ok=True) if text is None else file.write_text(text, encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-q", "-m", "c")


def _asked(folder: Path) -> dict:
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": "runtime.files.keys",
                                      "params": {"root": str(folder)}})
    assert "Zq7" not in json.dumps(reply)
    return reply.get("result") or reply["error"]["data"]


@pytest.fixture
def pushed(tmp_path) -> Path:
    """A folder whose first commit, with a key in it, is on its remote."""
    folder, bare = tmp_path / "course", tmp_path / "bare.git"
    folder.mkdir()
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(folder, "init", "-q")
    _commit(folder, {"old.md": KEY})
    _git(folder, "remote", "add", "origin", str(bare))
    _git(folder, "push", "-q", "-u", "origin", "main")
    return folder


def test_a_key_taken_out_again_is_still_in_the_push(pushed):
    """KILLING MUTATIONS: read the last commit's files alone -> ``gone.md`` is missing; ask every commit, sent or not
    -> ``old.md`` is told, red."""
    _commit(pushed, {"gone.md": "a\nb\n" + KEY})
    _commit(pushed, {"gone.md": None, "a folder/här.md": "a\n" + KEY, "plain.md": "nothing\n"})
    assert _asked(pushed) == {"complete": True, "files": [
        {"path": "a folder/här.md", "line": 2, "now": True}, {"path": "gone.md", "line": 3, "now": False}]}


def test_a_folder_with_no_git_is_asked_for_what_its_first_commit_takes(tmp_path):
    """KILLING MUTATION: leave ``--exclude-standard`` out -> ``mine.md`` is told, red."""
    folder = tmp_path / "project"
    folder.mkdir()
    for name, text in {".gitignore": "mine.md\n", "mine.md": KEY, ".env": KEY, "src.py": KEY}.items():
        (folder / name).write_text(text, encoding="utf-8")
    assert _asked(folder) == {"complete": True, "files": [{"path": "src.py", "line": 1, "now": True}]}
    assert not (folder / ".git").exists()


def test_a_push_too_big_to_read_whole_says_so(pushed, monkeypatch):
    """KILLING MUTATIONS: never stop at the limit; pass over a file too big without a word -> complete, red."""
    _commit(pushed, {"a.md": KEY * 2, "big.bin": "x" * 5000})
    monkeypatch.setattr(push_keys, "MAX_FILE_BYTES", 4000)
    assert _asked(pushed) == {"complete": False, "files": [{"path": "a.md", "line": 1, "now": True}]}
    monkeypatch.setattr(push_keys, "MAX_FILE_BYTES", 1 << 20)
    monkeypatch.setattr(push_keys, "MAX_BYTES", 10)
    assert _asked(pushed)["complete"] is False


def test_a_path_that_is_no_folder_is_refused(tmp_path):
    assert _asked(tmp_path / "nowhere")["reason"]
