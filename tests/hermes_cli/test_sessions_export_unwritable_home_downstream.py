"""RT-SESSIONS-EXPORT-HOME-WRITES: `hermes sessions export` reads a store whose directory it cannot write.

SQLite cannot attach ``mode=ro`` to a WAL store when its ``-shm``/``-wal`` cannot be created, so the
launcher's owner-chat import of another account's home failed "attempt to write a readonly
database". ``agent_runtime.secret_files.read_only_snapshot`` rebinds the store reader's ``read_only_db_uri``
(``persistence.sqlite._holder``) at the entry points' process-start call
(``bind_desktop_host_store_or_exit``, ``hermes_cli.main``'s fork seam); this drives UPSTREAM'S caller —
``cmd_sessions`` → ``open_persistence_reader`` → ``StoreHolder._connect_read_only`` — through the
rebound builder.
"""

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

import json
import os
import stat
import sys
from argparse import Namespace

import pytest

from hermes_cli.fork_install import bind_desktop_host_store_or_exit
from hermes_cli import sessions_cmd

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX directory permissions a non-root user cannot bypass",
)


@pytest.fixture(autouse=True)
def _process_started():
    bind_desktop_host_store_or_exit()  # what every `hermes` process runs at start


def _export_args(**over):
    base = dict(
        sessions_action="export", session_id=None, format="jsonl", output="-", redact=False,
        dry_run=False, only=None,
    )
    base.update({name: None for name in sessions_cmd._FILTER_ARGS})
    base.update(over)
    return Namespace(**base)


@pytest.fixture
def unwritable_home(tmp_path, monkeypatch):
    from tests._downstream.state_db_scope import open_test_store

    home = tmp_path / "home"
    home.mkdir()
    with open_test_store(db_path=home / "state.db") as seed:
        seed.sessions.create(NewSession(session_id="sess-ro-home", source="cli"))
        seed.messages.append("sess-ro-home", NewMessage(role="user", content="hello from a read-only home"))
    for leftover in home.iterdir():  # only the checkpointed store: no -wal/-shm, no lock files
        if leftover.name != "state.db":
            if leftover.is_dir():
                continue
            leftover.unlink()
    monkeypatch.setenv("HERMES_HOME", str(home))
    home.chmod(stat.S_IRUSR | stat.S_IXUSR)
    yield home
    home.chmod(stat.S_IRWXU)


def test_export_reads_a_store_in_an_unwritable_home(unwritable_home, capsys):
    rc = sessions_cmd.cmd_sessions(_export_args(session_id="sess-ro-home"))

    out = capsys.readouterr().out
    assert rc in (None, 0), out
    record = json.loads(out.splitlines()[0])
    assert record["id"] == "sess-ro-home"
    assert "hello from a read-only home" in out
    assert sorted(p.name for p in unwritable_home.iterdir() if p.is_file()) == ["state.db"]


def _reader_uri(db):
    from persistence.sqlite import _holder

    return _holder.read_only_db_uri(db)


def test_a_writable_home_keeps_upstreams_plain_read_only_uri(tmp_path):
    db = tmp_path / "state.db"
    db.touch()
    assert not _reader_uri(db).endswith("immutable=1")


def test_a_live_wal_keeps_the_plain_uri_even_when_unwritable(tmp_path):
    db = tmp_path / "state.db"
    db.touch()
    (tmp_path / "state.db-wal").touch()
    tmp_path.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert not _reader_uri(db).endswith("immutable=1")
    finally:
        tmp_path.chmod(stat.S_IRWXU)
    (tmp_path / "state.db-wal").unlink()  # positive control: the same store, only the -wal gone
    tmp_path.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        assert _reader_uri(db).endswith("immutable=1")
    finally:
        tmp_path.chmod(stat.S_IRWXU)


def test_a_reloaded_reader_keeps_the_immutable_snapshot_rebind(tmp_path, monkeypatch):
    """The install was already made when the reader module loaded; the module leaving ``sys.modules`` and
    loading again (a reload) must come back rebound, not as upstream's plain builder."""
    from agent_runtime.secret_files import read_only_snapshot

    (tmp_path / "fake_store_reader.py").write_text("def read_only_db_uri(db_path):\n    return 'file:x?mode=ro'\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(read_only_snapshot, "READER_MODULE", "fake_store_reader")
    monkeypatch.delitem(sys.modules, "fake_store_reader", raising=False)
    monkeypatch.setattr(sys, "meta_path", [f for f in sys.meta_path if f is not read_only_snapshot._FINDER])
    import fake_store_reader

    read_only_snapshot.install()
    assert fake_store_reader.read_only_db_uri.__wrapped_snapshot__
    del sys.modules["fake_store_reader"]
    import fake_store_reader as reloaded

    assert reloaded is not fake_store_reader
    assert getattr(reloaded.read_only_db_uri, "__wrapped_snapshot__", False)
    del sys.modules["fake_store_reader"]
