"""What stands around upstream's functions is met by every caller: no table or import holds the bare one."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_CHILD = """
import gc, importlib, sys, types
from hermes_cli.fork_install.around_upstream import HELD
from agent_runtime.vocabulary import function_in

for name in (*{row[0] for row in HELD}, "agent.credential_pool", "agent.credential_sources",
             "hermes_cli.backup", "hermes_cli.left_core_migration", "hermes_cli.setup"):
    importlib.import_module(name)
import hermes_bootstrap  # last: what a module took by name as it loaded is the bare function
for module, qualname, _around in HELD:
    held = function_in(importlib.import_module(module), qualname)[2]
    bare = held.__wrapped__
    for holder in gc.get_referrers(bare):
        if holder is held.__dict__ or holder is globals() or isinstance(holder, (types.CellType, types.FrameType)):
            continue
        # A function that comes from another module is held under this module's name alone.
        if isinstance(holder, dict) and "__spec__" in holder and bare.__module__ != module:
            continue
        sys.exit(f"{module} {qualname} is held bare by {type(holder).__name__} {holder!r}"[:300])
"""


def test_nobody_holds_the_bare_function(tmp_path):
    # MUTATION: put a function there that upstream keeps in a table, ("agent.credential_sources", "_remove_auth_store_oauth"),
    # and its two steps are named; ("hermes_cli.config", "remove_env_value"), and hermes_cli.setup is.
    said = subprocess.run([sys.executable, "-c", _CHILD], cwd=ROOT, capture_output=True, text=True, timeout=30, check=False, env={
        **os.environ, "PYTHONPATH": str(ROOT), "HERMES_HOME": str(tmp_path), "HOME": str(tmp_path)})
    assert said.returncode == 0, said.stderr[-2000:]


def test_eternias_programs_start_without_the_updater(tmp_path):
    """A terminal's start still hears of an update that restarted nobody, and in all of them a paused gateway goes on."""
    ask = """
import hermes_bootstrap, sys
from hermes_cli import main_install_repair, update_pause_record
resumed = []; update_pause_record.recover = lambda: resumed.append(1)
main_install_repair._recover_update_debts_on_startup()
print(resumed, "hermes_cli.update_cmd" in sys.modules)
"""
    for argv, loaded in ((["harness", "serve", "--ndjson"], False), (["gateway", "run", "--idle-exit", "--sessions-only"], False), (["chat"], True)):
        said = subprocess.run([sys.executable, "-c", ask, *argv], cwd=ROOT, capture_output=True, text=True, timeout=30, check=True, env={
            **os.environ, "PYTHONPATH": str(ROOT), "HERMES_HOME": str(tmp_path), "HOME": str(tmp_path)})
        assert said.stdout.split("\n")[-2] == f"[1] {loaded}", argv


def test_eternias_service_is_a_server_too(tmp_path):
    """The C library's memory pools are capped in it as in upstream's servers, before a second thread runs."""
    ask = ("import hermes_bootstrap; from hermes_cli.resource_limits import server_process_argv as s; "
           "print([s(a.split()) for a in ('harness serve --ndjson', '--profile x harness serve', 'gateway run', 'harness providers', 'chat')])")
    said = subprocess.run([sys.executable, "-c", ask], cwd=ROOT, capture_output=True, text=True, timeout=30, check=True, env={
        **os.environ, "PYTHONPATH": str(ROOT), "HERMES_HOME": str(tmp_path), "HOME": str(tmp_path)})
    assert said.stdout.split("\n")[-2] == "[True, True, True, False, False]"


def test_eternias_stores_keep_few_pages(tmp_path):
    """In its programs alone, and a person's own setting stands."""
    ask = """
import hermes_bootstrap, sys
from pathlib import Path
from hermes_constants import get_hermes_home
from persistence.sqlite._holder import StoreHolder
home = Path(get_hermes_home()); said = []
for own in ("", "database:\\n  cache_size: -900\\n"):
    (home / "config.yaml").write_text(own)
    with StoreHolder(home / "state.db") as store:
        said.append(store._conn.execute("PRAGMA cache_size").fetchone()[0])
        with store._read_ctx() as conn:
            said.append(conn.execute("PRAGMA cache_size").fetchone()[0])
print(said)
"""
    for argv, kept in ((["harness", "serve", "--ndjson"], -512), (["chat"], -2000)):
        said = subprocess.run([sys.executable, "-c", ask, *argv], cwd=ROOT, capture_output=True, text=True, timeout=30, check=False, env={
            **os.environ, "PYTHONPATH": str(ROOT), "HERMES_HOME": str(tmp_path), "HOME": str(tmp_path)})
        assert said.stdout.split("\n")[-2:-1] == [str([kept, kept, -900, -900])], said.stderr[-1500:]


def test_a_new_store_is_made_in_one_go(tmp_path):
    """Only while it is empty: what follows, and every later start, is on the disk before it is answered for."""
    ask = """
import hermes_bootstrap
from pathlib import Path
from hermes_constants import get_hermes_home
from persistence.sqlite import _schema
from persistence.sqlite._holder import StoreHolder
said, level, columns = [], lambda conn: conn.execute("PRAGMA synchronous").fetchone()[0], _schema._reconcile_columns
def looked(cursor, home):
    said.append(level(cursor.connection))
    return columns(cursor, home)
_schema._reconcile_columns = looked
import sqlite3
with sqlite3.connect(Path(get_hermes_home()) / "state.db") as discussions:
    discussions.execute("CREATE TABLE rooms (id)")
discussions.close()
for _ in range(2):
    with StoreHolder(Path(get_hermes_home()) / "state.db") as store:
        said.append(level(store._conn))
print(said)
"""
    said = subprocess.run([sys.executable, "-c", ask], cwd=ROOT, capture_output=True, text=True, timeout=30, check=False, env={
        **os.environ, "PYTHONPATH": str(ROOT), "HERMES_HOME": str(tmp_path), "HOME": str(tmp_path)})
    assert said.stdout.split("\n")[-2:-1] == ["[1, 2, 2, 2]"], said.stdout + said.stderr[-1500:]
