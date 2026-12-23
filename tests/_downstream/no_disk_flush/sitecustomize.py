"""Nothing waits for the disk under test: ``os.fsync`` only checks its file. A flush decides what survives a power loss,
which no test can cause (a killed process loses nothing it wrote); beside other writers one takes up to 10 s, and the
flushes of one owner test file took longer than all its tests. A test of a flush puts its own ``os.fsync`` here.

``conftest_plugin`` imports this for the tests' process. A child gets it, and for its databases what
``state_db_no_fsync`` does here, by this file's folder on its ``PYTHONPATH`` (``CHILD_PATH``): Python then imports it at
the start under this name.
"""

import contextlib
import os
import sqlite3

CHILD_PATH = os.path.dirname(os.path.abspath(__file__))


def _checked(fd):
    os.fstat(fd if isinstance(fd, int) else fd.fileno())  # a closed one is still refused


for _name in ("fsync", "fdatasync"):
    if hasattr(os, _name):
        setattr(os, _name, _checked)


def _connect(*args, _real=sqlite3.connect, **kwargs):
    connection = _real(*args, **kwargs)
    if not (kwargs.get("uri") and "mode=ro" in str(args[0] if args else kwargs.get("database"))):
        with contextlib.suppress(sqlite3.Error):  # whoever opened it meets the same error
            connection.execute("PRAGMA synchronous=OFF")
    return connection


if __name__ == "sitecustomize":
    sqlite3.connect = _connect
