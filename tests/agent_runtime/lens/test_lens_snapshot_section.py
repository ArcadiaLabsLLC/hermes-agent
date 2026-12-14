"""The Lens fold rides the push lane: the snapshot's top-level ``lens`` section.

Owner ruling 2026-10-18: one top-level
``lens`` section, the method lane's ``runtime.lens.fold`` answer, landed with the
launcher's fold painter.

Gates and their killing mutations:

* the built frame carries ``lens`` equal to the fold — killed by dropping the
  ``("lens", ...)`` phase from ``SECTIONS`` (AttributeError on ``lens_section``)
  or the ``"lens"`` key from ``frame``;
* a worker build carries the SERVE's watcher — killed by making
  ``watcher_state`` ignore ``_RECORDED_WATCHER``;
* a Lens write moves the core-cache key, so a cached core is never served with
  a stale fold — killed by dropping ``lens_store`` from ``INPUT_CLASSES``.
"""

from __future__ import annotations

from agent_runtime.lens.poller import WATCHER
from agent_runtime.lens.snapshot_fold import lens_fold, recorded_watcher


def test_a_worker_build_folds_the_serve_watcher():
    serve = {"running": True, "since_ms": 1_000, "last_tick_ms": 2_000}

    with recorded_watcher(serve):
        assert lens_fold()["watcher"] == serve
    with recorded_watcher({"running": True}):
        assert lens_fold()["watcher"] == WATCHER.to_json()


