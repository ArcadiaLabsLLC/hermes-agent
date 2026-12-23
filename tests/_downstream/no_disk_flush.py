"""Nothing waits for the disk under test: ``os.fsync`` only checks its file. A flush decides what survives a power loss,
which no test can cause (a killed process loses nothing it wrote); beside other writers one takes up to 10 s, and the
flushes of one owner test file took longer than all its tests. A test of a flush puts its own ``os.fsync`` here.

``conftest_plugin`` imports this for the tests' process. Every child that a test spawns gets it, and for its stores what
``state_db_no_fsync`` does here, by ``child_site/sitecustomize.py``.
"""

import os


def _checked(fd):
    os.fstat(fd if isinstance(fd, int) else fd.fileno())  # a closed one is still refused


for _name in ("fsync", "fdatasync"):
    if hasattr(os, _name):
        setattr(os, _name, _checked)
