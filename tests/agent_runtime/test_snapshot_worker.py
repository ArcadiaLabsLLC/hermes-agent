"""The build accounting: the turn-overlap watch, and ``observe snapshot-builds``'s census
of the build receipts in the log.
"""

from __future__ import annotations

import json
import time
from argparse import Namespace

import pytest

from agent_runtime.chat_turn import turn_activity
from agent_runtime.observability import census_builds, parse_duration


# ── the real worker ───────────────────────────────────────────────────────────


# ── fallback through the coalescer (fake peers) ──────────────────────────────


# ── the receipts ──────────────────────────────────────────────────────────────


def test_turn_watch_caps_ids_and_counts_the_rest():
    entries = [turn_activity.admitted_turn(turn_id=f"t{i}") for i in range(turn_activity.TURN_IDS_SHOWN + 2)]
    for entry in entries:
        entry.__enter__()
    try:
        with turn_activity.turn_overlap_watch() as watch:
            pass
    finally:
        for entry in reversed(entries):
            entry.__exit__(None, None, None)
    assert watch.receipt_value().endswith(",+2")
    with turn_activity.turn_overlap_watch() as quiet:
        pass
    assert quiet.receipt_value() == "-"


# ── the summary verb ──────────────────────────────────────────────────────────

_FIXTURE_LOG = """\
2026-10-06 09:00:00,001 INFO agent_runtime.snapshot.context: snapshot_build_core role=led caller=prewarm generation=1 build_ms=15000 offset=10 sections_top=a:1 pid=7
2026-10-06 10:00:00,001 INFO agent_runtime.snapshot.context: snapshot_build_core role=led caller=prewarm generation=1 build_ms=16000 offset=10 sections_top=a:1 reason=boot executor=worker turns=- worker_pid=9 pid=7
2026-10-06 10:00:05,001 INFO agent_runtime.snapshot.context: snapshot_build_shadow caller=hub reason=shadow build_ms=6000 offset=11 sections_top=a:1 executor=worker turns=- worker_pid=9 pid=7
2026-10-06 10:01:00,001 INFO agent_runtime.snapshot.context: snapshot_build_core role=led caller=hub generation=2 build_ms=3000 offset=12 sections_top=a:1 reason=demote executor=worker turns=t1,t2 worker_pid=9 pid=7
2026-10-06 10:01:01,001 INFO agent_runtime.stream: snapshot_build reason=demote waited_ms=3000 role=shared_next caller=cli pid=7
2026-10-06 10:02:00,001 WARNING agent_runtime.snapshot_worker.executor: snapshot_worker op=lost reason=timeout fallback=in_process worker_pid=9 respawns=0 pid=7
2026-10-06 10:02:00,002 INFO agent_runtime.snapshot.context: snapshot_build_core role=led caller=cli generation=3 build_ms=4000 offset=13 sections_top=a:1 reason=demote executor=in_process turns=t2,? worker_pid=- pid=7
"""


def test_census_numbers_from_a_fixture_log():
    from datetime import datetime

    report = census_builds(_FIXTURE_LOG.splitlines(), since=datetime(2026, 10, 6, 9, 30))
    assert (report["builds"], report["led"], report["shadow"]) == (4, 3, 1)
    assert (report["total_build_ms"], report["max_build_ms"]) == (29000, 16000)
    assert report["by_executor"] == {"in_process": 1, "worker": 3}
    assert report["by_trigger"]["hub/demote"] == {"builds": 1, "total_ms": 3000, "max_ms": 3000}
    assert report["by_trigger"]["prewarm/boot"]["builds"] == 1
    assert report["worker_fallbacks"] == 1
    assert report["turns_affected"] == {"builds_with_turns": 2, "builds_turns_unknown": 0,
                                        "distinct_turns": 2, "turn_ids": ["t1", "t2"]}
    older = census_builds(_FIXTURE_LOG.splitlines())
    assert older["by_executor"]["unknown"] == 1 and older["turns_affected"]["builds_turns_unknown"] == 1


def test_observe_snapshot_builds_verb_reads_the_log_and_its_rotations(tmp_path, capsys):
    from hermes_cli.harness_parts.observe_commands import _cmd_observe_snapshot_builds

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    log = tmp_path / "agent.log"
    rotated = tmp_path / "agent.log.1"
    line = (f"{now},000 INFO x: snapshot_build_core role=led caller=hub generation=1 build_ms=%d offset=1 "
            "sections_top=a:1 reason=demote executor=worker turns=t9 worker_pid=3 pid=2\n")
    rotated.write_text(line % 100, encoding="utf-8")
    log.write_text(line % 200, encoding="utf-8")
    assert _cmd_observe_snapshot_builds(Namespace(since="1h", log=str(log), json=True)) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["builds"] == 2 and report["total_build_ms"] == 300
    assert report["window"]["files"] == [str(rotated), str(log)]
    assert _cmd_observe_snapshot_builds(Namespace(since="soon", log=str(log), json=True)) == 2


def test_parse_duration():
    assert parse_duration("90s").total_seconds() == 90
    assert parse_duration("2h").total_seconds() == 7200
    with pytest.raises(ValueError):
        parse_duration("2 hours")


