"""An account's folder moves twice, and what was in it goes on: its chats, its agent's files and prompt, its board."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from agent_runtime.install_roots import namespace_layout as ns, stamped_manifest, write_manifest
from hermes_cli import namespace_cmd
from tests.agent_runtime import session_owner as rig

ACCOUNT, ANOTHER = "acct-0123456789abcdef", "acct-fedcba9876543210"
AGENT = "personainst_neko_agent_1"


#: What still names the first folder after two moves, and why it may.
MAY_NAME_IT = {
    "namespace.json": "the list of former folders itself",
    f"agent-runtime/persona_instances/{AGENT}.json": "runtime_root, chat_head_home: read through path_here, home_in_this_root",
    "agent-runtime/work/<workspace>/default_brain.json": "path: read through path_here",
    "gateway_state.json": "what the last owner wrote of itself; the next one writes its own",
    "logs/agent.log": "a log",
    "logs/gateway.log": "a log",
    "profiles/neko/logs/agent.log": "a log",
    "profiles/neko/state.db: messages.content": "what a tool answered then",
    "profiles/neko/state.db: messages_fts.content": "the search index of it",
    "profiles/neko/state.db: state_meta.value": "a finished turn's result: what a tool answered then",
    "profiles/neko/state.db: state_meta.value gateway.local_policy.v1": "profile_id: the home the chat was made in, part of "
                                                                        "its id; and the planted reference",
    "profiles/neko/state.db: session_admissions.payload_json": "the same profile_id, of a turn that is over",
    "state.db: gateway_routing.scope": "routes of the folder the owner kept sessions in; it reads those of its own alone",
    "state.db: gateway_routing.entry_json": "in those routes",
}


class _Answers:
    """What the model says, by what it was asked last: each life has its turns in its own order."""

    def __init__(self, model, first_row):
        self.model, self.first_row = model, first_row

    def pop(self, _index):
        last = self.model.requests[-1]["messages"][-1]
        text = last["content"] if isinstance(last["content"], str) else json.dumps(last["content"])
        if last["role"] == "user" and (name := re.match(r"write (\S+)", text)):
            return {"tool": "write_file", "args": {"path": name[1], "content": "x"}}
        if last["role"] == "user" and text.startswith("where"):
            return {"tool": "terminal", "args": {"command": "pwd"}}
        return {"text": "done", **({"held": self.first_row} if "water bed 1" in text else {})}


def _live(root, verb, *told):
    """What one life of the account at *root* answers (``moved_account_life``)."""
    env = {**os.environ, "HERMES_HOME": str(root), "HERMES_AGENT_RUNTIME_ROOT": str(root / "agent-runtime")}
    done = subprocess.run([sys.executable, "-m", "tests.agent_runtime.moved_account_life", verb, json.dumps(told)],
                          env=env, cwd=Path(__file__).parents[2], capture_output=True, text=True, timeout=60, check=False)
    lines = [line for line in done.stdout.splitlines() if line.startswith("LIFE ")]
    assert lines, (done.stdout + done.stderr)[-4000:]
    return json.loads(lines[-1][5:])


def _bytes(root):
    """Every file but the two kinds the move itself holds the folder by."""
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in root.rglob("*")
            if path.is_file() and not path.is_symlink()
            and path.name not in ("gateway.lock", ".hermes-update-in-progress.lock")}


def _plant(home, session_id, change):
    """The chat's stored reference with *change* made to it."""
    with contextlib.closing(sqlite3.connect(home / "state.db")) as db, db:
        key = f"gateway.local_policy.v1:{session_id}"
        receipt = json.loads(db.execute("SELECT value FROM state_meta WHERE key = ?", (key,)).fetchone()[0])
        prefix, _, body = receipt["policy"]["config_secret_ref"].partition(":")
        receipt["policy"]["config_secret_ref"] = f"{prefix}:{json.dumps({**json.loads(body), **change(json.loads(body))})}"
        db.execute("UPDATE state_meta SET value = ? WHERE key = ?", (json.dumps(receipt), key))


def _still_named(root, old):
    """Where the files and stores of *root* say *old*: a file's name, or a store's table and column (and kind of key)."""
    found = set()
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file() or old.encode() not in path.read_bytes():
            continue
        name = path.relative_to(root).as_posix()
        if path.suffix != ".db":
            found.add(name)
            continue
        with contextlib.closing(sqlite3.connect(path)) as db:
            db.row_factory = sqlite3.Row
            for table, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                for row in db.execute(f'SELECT * FROM "{table}"'):
                    kind = row["key"].rpartition(":")[0] if table == "state_meta" else ""
                    found |= {f"{name}: {table}.{column} {kind}".strip() for column in row.keys() if old in str(row[column])}
    return found


@pytest.mark.timeout(120)
def test_a_moved_account_goes_on_and_the_first_folder_stays_as_it_was(monkeypatch, capsys):
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)
    base = rig.in_memory()
    project = base / "person" / "project"
    project.mkdir(parents=True)
    for name, value in {"HOME": base / "person", "HERMES_DEPENDENCY_ROOT": base / ".hermes", "NO_PROXY": "127.0.0.1",
                        "HERMES_DISABLE_LAZY_INSTALLS": "1", "HERMES_KANBAN_DISPATCH_IN_GATEWAY": "0"}.items():
        monkeypatch.setenv(name, str(value))
    first = ns.layout(ACCOUNT, os.environ)
    first.root.mkdir(parents=True)
    write_manifest(first.manifest_path, stamped_manifest({"schema": 1, "id": ACCOUNT}))
    model, first_row = rig._Model(), threading.Event()
    model.script = _Answers(model, first_row)
    told = _live(first.root, "begin", model.base_url, str(project))
    assert told["runs"] == {"RT-1": "running", "RT-2": "queued"}
    first_row.set()
    home = first.root / "profiles" / "neko"
    for session_id, change in zip(told["others"], (
            lambda ref: {name: ref[name].replace(ACCOUNT, ANOTHER) for name in ("home", "profile")},
            lambda ref: dict.fromkeys(("home", "profile"), str(first.root)),
            lambda ref: {"bound": [[path, "sha256:0000000000000000"] for path, _ in ref["bound"]]}), strict=True):
        _plant(home, session_id, change)

    root, former, before = first.root, [], _bytes(first.root)
    for number in (1, 2):
        former.append(root)
        monkeypatch.setenv("HERMES_NAMESPACES_DIR", str(root.parent))
        assert namespace_cmd.main(["move", ACCOUNT, "--to", str(base / f"disk{number}"), "--keep"]) == 0
        root = Path(json.loads(capsys.readouterr().out)["root"])
        model.requests.clear()
        said = _live(root, "go_on", f"made{number}.txt", f"RT-{number + 2}", told)
        assert (said["chat"], said["abroad"], said["refused"]) == ("completed", "completed", ["failed"] * 3)
        made, = base.rglob(f"made{number}.txt")
        assert made.is_relative_to(root / "agent-runtime" / "chat_folders" / AGENT / told["chat"])
        assert Path(said["board"]).is_relative_to(root)
        asked = [request["messages"][-1]["content"] for request in model.requests]
        # Waiting when its owner died: it goes on here, once. Running then: told as broken off, never begun again.
        assert [sum(f"water bed {row}" in str(text) for text in asked) for row in (1, 2)] == [0, int(number == 1)]
        prompts = "".join(request["messages"][0]["content"] for request in model.requests)
        assert [str(place / "profiles" / "neko") in prompts for place in (*former, root)] == [False] * number + [True]
    model.close()
    assert _bytes(first.root) == before
    named = {hit.replace(told["workspace"], "<workspace>") for hit in _still_named(root, str(first.root))}
    # A new place is red here: read it through ``install_roots.path_here``; only if upstream reads it by itself, give the
    # move a step for it (``upstream_doors.moved_home``).
    assert named - set(MAY_NAME_IT) == set()
