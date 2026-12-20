"""Fresh-SessionDB census (design sweep D3.11, suite-speed Stage 4F).

A ``SessionDB`` writer-opened on a path that does not exist yet runs the whole
schema and FTS script: 0.8-1.0 s on the workstation, against ~0.02 s to copy a
finished file (``tests/_downstream/session_db_template.py``). Which test
files pay that, and how often, is a RUN fact, not a reading: production paths
open stores the test never names. This plugin writes it down.

``HERMES_TEST_COUNT_FRESH_DBS=1`` registers it (``conftest_plugin`` does, at
session start; the bundled runner sets the variable, so the landing gate pays the
census). Registering this module registers one :class:`FreshDbCensus` for the
session (its ``pytest_configure``), which holds the session's rows and wraps ``persistence.sqlite._holder.StoreHolder._open_writer`` (the store
behind upstream's ``persistence_assembly`` door since v0.23.6) once that module is imported, and counts, per test FILE, the writer opens of a path that did not
exist when the open began, with the seconds spent inside them. A READ open is
never counted, and neither is a writer open of an existing file (the template
fixture's copy lands first, so a seeded open reads as not-fresh). At session
end it appends one JSON line per file that ran a test to
``<rootdir>/.pytest_cache/hermes_fresh_dbs.jsonl`` (git-ignored, the home of
``hermes_bundled_runs.jsonl``): ``{file, fresh_dbs, fresh_seconds, seconds}``,
``seconds`` being the file's setup+call+teardown wall in this process.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

ENV = "HERMES_TEST_COUNT_FRESH_DBS"
RECEIPT = Path(".pytest_cache") / "hermes_fresh_dbs.jsonl"

_HOLDER_MODULE = "persistence.sqlite._holder"


def enabled(environ=os.environ) -> bool:
    return (environ.get(ENV) or "").strip() not in ("", "0")


class FreshDbCensus:
    """One session's census: the test file running now, the rows per file, and the wrap it installed."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._current: str | None = None
        self._files: dict[str, dict[str, float]] = {}
        self.wrapped = None  # the holder module this census wrapped, once it has

    def _row(self, file: str) -> dict[str, float]:
        return self._files.setdefault(file, {"fresh_dbs": 0, "fresh_seconds": 0.0, "seconds": 0.0})

    def install(self) -> bool:
        """Wrap ``StoreHolder._open_writer`` if ``persistence.sqlite._holder`` is imported; idempotent.

        Not ``__init__``: it names the frame above it as the handle's opener, and a wrapper
        there would be that frame. ``_open_writer`` is the writer half of the open and holds
        the schema run, so a read-only open never reaches it.
        """

        module = sys.modules.get(_HOLDER_MODULE)
        if module is None or self.wrapped is module:
            return False
        if getattr(getattr(module, "__spec__", None), "_initializing", False):
            # Another thread (a serve's settle worker, say) is still executing the module: it is in
            # ``sys.modules`` before ``StoreHolder`` is bound. The next test's protocol installs. A module
            # that FINISHED importing without ``StoreHolder`` still raises: that is a real break.
            return False
        original = module.StoreHolder._open_writer
        census = self

        def counted_open_writer(self, *args, **kwargs):
            try:
                fresh = not Path(self.db_path).exists()
            except Exception:  # the census never decides an open
                fresh = False
            started = time.perf_counter()
            try:
                return original(self, *args, **kwargs)
            finally:
                if fresh:
                    with census._lock:
                        row = census._row(census._current or "<outside a test>")
                        row["fresh_dbs"] += 1
                        row["fresh_seconds"] += time.perf_counter() - started

        module.StoreHolder._open_writer = counted_open_writer
        self.wrapped = module
        return True

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.install()
        file = item.nodeid.split("::", 1)[0]
        self._current = file
        started = time.perf_counter()
        try:
            return (yield)
        finally:
            with self._lock:
                self._row(file)["seconds"] += time.perf_counter() - started

    def write_receipt(self, rootdir: Path) -> Path | None:
        with self._lock:
            rows = [
                {
                    "file": file,
                    "fresh_dbs": int(row["fresh_dbs"]),
                    "fresh_seconds": round(row["fresh_seconds"], 3),
                    "seconds": round(row["seconds"], 3),
                }
                for file, row in sorted(self._files.items())
            ]
        if not rows:
            return None
        path = Path(rootdir) / RECEIPT
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as handle:
                handle.writelines(json.dumps(row, sort_keys=True) + "\n" for row in rows)
        except OSError:
            return None
        return path

    def pytest_sessionfinish(self, session, exitstatus):
        self.write_receipt(session.config.rootpath)


def pytest_configure(config):  # pytest hook (historic: also when registered at session start)
    """Register this session's census."""
    config.pluginmanager.register(FreshDbCensus(), "hermes_fresh_db_census_run")
