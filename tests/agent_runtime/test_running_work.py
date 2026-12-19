"""The ``running_work`` projection's honesty contract.

Every test here pins a rule that, if relaxed, turns the Activity HUD into a
confident liar: a source that failed silently reads as "nothing running", a
recycled PID reads as a live process, a wedged delegation reads as healthy, and
an unbounded preview floods the frame. The projection's whole value is that an
operator can trust what it says, so these are contract tests, not smoke tests.
"""

from __future__ import annotations

import json
import os
import time
import sqlite3
from datetime import datetime, timedelta, timezone, UTC
from pathlib import Path

from types import SimpleNamespace

import pytest

import agent_runtime.running_work as running_work_door
from agent_runtime.running_work.running import cancel, peek
from agent_runtime.running_work.running.lanes_delegation import _delegation_status
from agent_runtime.running_work.running.lanes_process import _cron_owned_here
from agent_runtime.running_work.running.ownership import _head_home, _owner_of
from agent_runtime.running_work.running.rows import _iso_from_naive_local, _module, _preview, _stale_thresholds
from agent_runtime.running_work.running.surface import _COLLECTORS
from agent_runtime.running_work.running.vocabulary import _MAX_ROWS_PER_SOURCE, LANE_DURABLE, PEEK_TAIL_LIMIT, STATUS_ERROR
from agent_runtime.vocabulary import ProcessIdentity, ProjectionAccountant, same_process
from agent_runtime.running_work import (
    KIND_CHAT_TURN,
    KIND_CRON_JOB,
    KIND_DELEGATION,
    KIND_TERMINAL,
    RUNNING_WORK_SOURCES,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    STATUS_RUNNING,
    STATUS_STALLED,
    STATUS_UNKNOWN,
    TAIL_PREVIEW_LIMIT,
    build_running_work,
    cancel_work,
    peek_work,
    running_work_store_paths,
    split_work_id,
)
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy


def _patch_bound(monkeypatch, name, value):
    """Stub ``name`` in every ``running_work`` module that BINDS it.

    The package re-exports ``_head_home`` / ``_module``, but each lane module
    bound them by import, so a stub on the package attribute reaches no caller.
    """

    hits = [
        module
        for module in (
            running_work_door.rows,
            running_work_door.ownership,
            running_work_door.lanes_process,
            running_work_door.lanes_cron_ledger,
            running_work_door.lanes_chat_turn,
            running_work_door.lanes_delegation,
            running_work_door.lanes_dispatch,
            running_work_door.lanes_build,
            running_work_door.surface,
            peek,
            cancel,
        )
        if name in vars(module)
    ]
    assert hits, f"no running_work module binds {name}"
    for module in hits:
        monkeypatch.setattr(module, name, value)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """An isolated HERMES home that the head-home resolver will land on."""

    head = tmp_path / "home"
    head.mkdir(parents=True, exist_ok=True)
    _patch_bound(monkeypatch, "_head_home", lambda: (head, "test_home"))
    return head


@pytest.fixture
def real_home(tmp_path, monkeypatch):
    """A real env-driven home, exercising the ACTUAL resolver rather than a stub.

    The ``home`` fixture stubs ``_head_home`` so lane tests can be about lanes.
    Convergence tests must not: the whole class of bug they cover is the reader
    and the writer disagreeing about which directory they mean, and a stubbed
    reader cannot disagree with anything.
    """

    profile = tmp_path / "profiles" / "neko"
    head = tmp_path / "profiles" / "base"
    profile.mkdir(parents=True, exist_ok=True)
    head.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(profile))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    return profile, head


def _self_start_time() -> int | None:
    from gateway.status import get_process_start_time

    return get_process_start_time(os.getpid())


def _write_checkpoint(home, entries) -> None:
    (home / "processes.json").write_text(json.dumps(entries), encoding="utf-8")


def _seed_delegation_db(home, rows) -> None:
    """A minimal ``async_delegations`` store, written the way the real one is.

    Deliberately hand-built rather than driven through ``dispatch_async_delegation``:
    that helper spawns a worker thread and an executor, which a projection test
    has no business starting. Only the columns the projection reads are seeded.
    """

    conn = sqlite3.connect(home / "state.db")
    conn.execute(
        """CREATE TABLE async_delegations (
            delegation_id TEXT PRIMARY KEY,
            origin_session TEXT NOT NULL DEFAULT '',
            parent_session_id TEXT,
            state TEXT NOT NULL,
            dispatched_at REAL NOT NULL,
            owner_pid INTEGER,
            owner_started_at INTEGER,
            task_json TEXT
        )"""
    )
    conn.executemany(
        """INSERT INTO async_delegations
           (delegation_id, origin_session, parent_session_id, state,
            dispatched_at, owner_pid, owner_started_at, task_json)
           VALUES (?,?,?,?,?,?,?,?)""",
        rows,
    )
    conn.commit()
    conn.close()


def _delegation_store_path():
    """The file the delegation ledger writes: its store scope, resolved the way the writer resolves it."""
    from agent.subagents.background import _scope
    from persistence_assembly import store_location

    return store_location(_scope())


def _rows_of_kind(payload, kind):
    return [row for row in payload["rows"] if row["kind"] == kind]


# --- writer / reader convergence --------------------------------------------
#
# The projection reads two stores that OTHER processes write. If the two sides
# resolve different directories the failure is silent and total: every source
# reports `ok`, the row list is empty, and an operator watching a 20-minute
# build is told nothing is running. These tests pin the agreement itself.


def test_the_writers_and_the_reader_resolve_the_same_directory(real_home):
    """Under the launcher's own layout: HERMES_HOME=profile, HEAD_HOME=base."""

    from terminal_backends import process_registry

    profile, head = real_home
    paths = running_work_store_paths()

    assert process_registry._checkpoint_path() == paths[0]
    assert _delegation_store_path() == paths[-1]
    from agent_runtime.chat_tools import mcp_job_wake
    assert mcp_job_wake._checkpoint_path() == str(paths[1])
    # ...and that shared directory is the operator's head, not the profile the
    # ambient env var happens to point at.
    assert paths[0].parent == head
    assert paths[0].parent != profile


def test_a_checkpoint_written_by_the_writer_is_seen_by_the_reader(real_home):
    """End-to-end: the writer's own path, read back through the projection."""

    from terminal_backends import process_registry

    _write_checkpoint(
        process_registry._checkpoint_path().parent,
        [
            {
                "session_id": "sess-converged",
                "command": "npm run build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_700_000_000.0,
            }
        ],
    )

    rows = _rows_of_kind(build_running_work(), KIND_TERMINAL)

    assert [row["work_id"] for row in rows] == ["terminal:sess-converged"]


def test_with_no_explicit_head_both_sides_fall_back_to_the_ambient_home(
    tmp_path, monkeypatch
):
    """Gateway / TUI / plain CLI set no head — behaviour must be unchanged."""

    from terminal_backends import process_registry

    ambient = tmp_path / "ambient"
    ambient.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(ambient))
    monkeypatch.delenv("HERMES_HEAD_HOME", raising=False)

    assert process_registry._checkpoint_path() == ambient / "processes.json"
    assert _delegation_store_path() == ambient / "state.db"
    assert running_work_store_paths() == (
        ambient / "processes.json",
        ambient / "mcp_jobs.json",
        ambient / "tool_calls.json",
        ambient / "builds",
        ambient / "state.db",
    )
    assert _head_home_provenance() == "ambient_home"


def test_an_explicit_head_is_reported_as_such_in_the_ambient_context(real_home):
    assert _head_home_provenance() == "head_home"
    assert build_running_work()["ambient"]["home_provenance"] == "head_home"


def _head_home_provenance() -> str:
    return _head_home()[1]


def test_the_checkpoint_path_is_resolved_per_call_not_frozen_at_import(
    tmp_path, monkeypatch
):
    """An import-time bind depended on WHEN the module was first imported.

    ``persona_profile_context`` flips HERMES_HOME process-globally mid-turn, so
    a frozen path silently followed whichever profile happened to be active at
    first import.
    """

    from terminal_backends import process_registry

    first = tmp_path / "one"
    second = tmp_path / "two"
    first.mkdir()
    second.mkdir()

    monkeypatch.setenv("HERMES_HOME", str(first))
    monkeypatch.delenv("HERMES_HEAD_HOME", raising=False)
    assert process_registry._checkpoint_path().parent == first

    monkeypatch.setenv("HERMES_HOME", str(second))
    assert process_registry._checkpoint_path().parent == second


def test_a_recorded_head_survives_a_persona_profile_flip(tmp_path, monkeypatch):
    """The case the contextvar exists for: a turn running under a profile home.

    ``persona_profile_context`` records the operator home BEFORE diverting the
    ambient one, so background work spawned inside a persona turn still lands
    where the operator's projection reads it.
    """

    from agent_runtime.install_roots import record_hermes_head_home_if_unset, reset_hermes_head_home
    from terminal_backends import process_registry

    operator = tmp_path / "operator"
    persona = tmp_path / "persona"
    operator.mkdir()
    persona.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(operator))
    monkeypatch.delenv("HERMES_HEAD_HOME", raising=False)

    token = record_hermes_head_home_if_unset(operator)
    try:
        # The flip persona_profile_context performs.
        monkeypatch.setenv("HERMES_HOME", str(persona))
        assert process_registry._checkpoint_path().parent == operator
        assert running_work_store_paths()[0].parent == operator
    finally:
        reset_hermes_head_home(token)


# --- contract vs ambient ----------------------------------------------------
#
# The projection used to concatenate CONTRACT (a lane's health) with AMBIENT
# machine-local state (which home it resolved, what files sit under it) into one
# `detail` prose string. That is not a tidiness complaint: one half of the
# ambient state — whether `state.db` exists — was CREATED by this projection's
# own lazy `from . import mission_chat_turns`, which reaches
# `terminal_backends.process_registry`'s module-scope singleton — whose constructor, at the
# time, ran `async_delegation.restore_undelivered_completions()` (it still does
# since 2026-09-27; the projection no longer imports that chain). The chat-turn lane runs AFTER the delegation
# lane, so the first build in a process said "; no state.db" and every later
# build did not, for identical work. Under pytest, which answer you got
# depended on whether some other test module had already dragged that chain in.
#
# So these are not shape tests. They pin that the producer's output is a
# function of the WORK, and of nothing else.

_DETERMINISM_PROBE = """
import json, os, sys

home = sys.argv[1]
os.environ["HERMES_HOME"] = home
os.environ["HERMES_HEAD_HOME"] = home
if "--preimport" in sys.argv:
    # The exact chain the chat-turn lane imports lazily, forced to fire BEFORE
    # the first build instead of during it. This is the import-order axis.
    import terminal_backends.process_registry  # noqa: F401

from agent_runtime.running_work import build_running_work

frames = [build_running_work() for _ in range(2)]
print(
    "@@" + json.dumps(
        [
            {"sources": f["sources"], "counts": f["counts"], "ambient": f["ambient"]}
            for f in frames
        ],
        sort_keys=True,
    )
)
"""


def _probe_frames(tmp_path, *, preimport: bool) -> list[dict]:
    """Two consecutive builds from a FRESH interpreter and a fresh home.

    A subprocess is not ceremony here, it is the whole test. Inside this pytest
    process `agent_runtime.chat_turn.engine.mission_chat_turns` is imported before the first
    assertion runs, so the divergence being pinned — build 1 vs build 2 of a cold
    process — is unreachable in-process. Reproducing it requires a cold
    interpreter, which is precisely why the defect survived to be found on a
    fixture instead of by a unit test.
    """

    import subprocess
    import sys

    root = str(Path(__file__).resolve().parents[2])
    home = tmp_path / ("pre" if preimport else "cold")
    home.mkdir()
    env = dict(os.environ)
    env["PYTHONPATH"] = root
    env.pop("HERMES_HOME", None)
    env.pop("HERMES_HEAD_HOME", None)
    argv = [sys.executable, "-c", _DETERMINISM_PROBE, str(home)]
    if preimport:
        argv.append("--preimport")
    result = subprocess.run(
        argv, cwd=root, env=env, capture_output=True, text=True, timeout=600, check=False
    )
    assert result.returncode == 0, result.stderr[-4000:]
    payload = [line for line in result.stdout.splitlines() if line.startswith("@@")]
    assert len(payload) == 1, result.stdout[-4000:]
    return json.loads(payload[0][2:])


@pytest.mark.timeout(180)
def test_two_builds_in_one_cold_process_emit_the_same_frame(tmp_path):
    """THE headline pin: the producer is not perturbed by its own side effects.

    Build 1 and build 2 differ in exactly one respect — build 1 ran the import
    that creates `state.db`. If any ambient observation of that file reaches the
    wire, these two frames stop being equal.
    """

    first, second = _probe_frames(tmp_path, preimport=False)

    assert first == second


@pytest.mark.timeout(300)
def test_import_order_cannot_change_what_the_producer_says(tmp_path):
    """The finding, stated directly: same work, same contract, same bytes.

    One interpreter forces the chat-turn lane's import chain BEFORE the first
    build; the other lets the lane fire it mid-build. Historically that decided
    whether `detail` carried "; no state.db". Nothing on the wire may depend on
    it now.
    """

    cold = _probe_frames(tmp_path, preimport=False)
    preimported = _probe_frames(tmp_path, preimport=True)

    # `ambient.home_name` differs by construction (each run gets its own home),
    # so compare it separately and require only that BOTH name their own home.
    assert cold[0]["ambient"]["home_provenance"] == "head_home"
    assert preimported[0]["ambient"]["home_provenance"] == "head_home"
    assert cold[0]["ambient"]["home_name"] == "cold"
    assert preimported[0]["ambient"]["home_name"] == "pre"

    assert [frame["sources"] for frame in cold] == [
        frame["sources"] for frame in preimported
    ]
    assert [frame["counts"] for frame in cold] == [
        frame["counts"] for frame in preimported
    ]


def test_no_source_health_entry_carries_machine_local_state(home):
    """Health entries are contract-only, and the home is what must not be in them.

    Keyed on the resolved home's NAME rather than on a fixed phrase: a producer
    that reintroduced the mixing under different wording ("home: X", "read from
    X") would still fail, which a substring pin on "head_home=" would not.
    """

    payload = build_running_work()
    home_name = payload["ambient"]["home_name"]

    assert home_name == home.name
    for name, entry in payload["sources"].items():
        assert set(entry) <= {
            "status",
            "lane",
            "reason",
            "detail",
            "live_enrichment_error",
            # The build source's three sub-healths (build plan §1) — contract, held below.
            "sub",
        }, name
        assert home_name not in entry.get("detail", ""), name
        for sub_name, sub in (entry.get("sub") or {}).items():
            assert set(sub) <= {"status", "reason", "detail", "scan_ms", "processes_examined",
                                "candidates", "budget_ms", "unknowns"}, (name, sub_name)
            assert home_name not in str(sub.get("detail", "")), (name, sub_name)


def test_the_resolved_home_is_published_as_ambient_context_not_lost(home):
    """The diagnostic survives the split — it moves, it is not deleted.

    "Nothing is running" and "nothing is running *in the directory I resolved*"
    are different answers, and the writer/reader divergence that
    `get_hermes_background_work_home` exists to retire is invisible without this.
    """

    ambient = build_running_work()["ambient"]

    assert ambient == {"home_provenance": "test_home", "home_name": home.name}
    # A basename, never a path: the error contract forbids absolute paths in
    # operator-visible messages, and these bytes are mirrored into the Launcher.
    assert os.sep not in ambient["home_name"]


def test_the_ambient_block_names_an_unresolvable_home_rather_than_lying(monkeypatch):
    _patch_bound(monkeypatch, "_head_home", lambda: (None, "unresolved"))

    assert build_running_work()["ambient"] == {
        "home_provenance": "unresolved",
        "home_name": "",
    }


def test_a_failed_live_enrichment_is_a_typed_field_not_prose(home, monkeypatch):
    """The durable answer stands, and the reader can SEE that live failed.

    This used to be `"; live enrichment failed: TypeError"` appended to the same
    string as the home — a fact a consumer could only recover by sentence
    matching, which is exactly what the typed key exists to prevent.
    """

    class _BrokenRegistry:
        class process_registry:  # mirrors the real module attribute
            @staticmethod
            def list_sessions():
                raise TypeError("registry exploded")

    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _BrokenRegistry if name == "terminal_backends.process_registry" else None,
    )

    terminal = build_running_work()["sources"][KIND_TERMINAL]

    # `ok`, because the durable checkpoint answered — the live lane is enrichment.
    assert terminal["status"] == SOURCE_OK
    assert terminal["live_enrichment_error"] == "TypeError"
    assert "detail" not in terminal


def test_a_healthy_lane_says_nothing_about_live_enrichment(home):
    """Absence is the honest encoding here: it did not raise.

    Emitting `live_enrichment_error: ""` would put an always-present empty
    string on the wire for four of five lanes to mean "fine".
    """

    for entry in build_running_work()["sources"].values():
        assert "live_enrichment_error" not in entry


# --- per-source fail-closed -------------------------------------------------


def test_every_declared_source_reports_health_on_every_build(home):
    payload = build_running_work()
    assert set(payload["sources"]) == set(RUNNING_WORK_SOURCES)
    for name, entry in payload["sources"].items():
        assert entry["status"] in {SOURCE_OK, SOURCE_UNAVAILABLE}, name


def test_an_unreadable_checkpoint_is_reported_unavailable_never_silently_empty(home):
    (home / "processes.json").write_text("{not json", encoding="utf-8")

    payload = build_running_work()

    terminal = payload["sources"][KIND_TERMINAL]
    assert terminal["status"] == SOURCE_UNAVAILABLE
    assert terminal["reason"] == "checkpoint_unreadable"
    assert _rows_of_kind(payload, KIND_TERMINAL) == []
    assert payload["counts"]["unavailable_sources"] >= 1


def test_a_checkpoint_that_is_not_a_list_is_reported_rather_than_coerced(home):
    (home / "processes.json").write_text('{"session_id": "s1"}', encoding="utf-8")

    terminal = build_running_work()["sources"][KIND_TERMINAL]

    assert terminal["status"] == SOURCE_UNAVAILABLE
    assert terminal["reason"] == "checkpoint_malformed"


def test_an_unresolvable_home_is_reported_not_treated_as_no_work(monkeypatch):
    _patch_bound(monkeypatch, "_head_home", lambda: (None, "unresolved"))

    payload = build_running_work()

    for name in (KIND_TERMINAL, KIND_DELEGATION):
        assert payload["sources"][name]["status"] == SOURCE_UNAVAILABLE
        assert payload["sources"][name]["reason"] == "home_unresolved"


def test_an_absent_checkpoint_is_ok_not_unavailable(home):
    """A home with no checkpoint PROVES zero processes; that is readable, not blind.

    And it says so with health alone. "The file is missing" and "the file lists
    nothing" are the same runtime fact — zero background processes, proven — so
    the lane must not spend a contract field distinguishing storage layouts.
    """

    payload = build_running_work()
    terminal = payload["sources"][KIND_TERMINAL]

    assert terminal["status"] == SOURCE_OK
    assert terminal["lane"] == LANE_DURABLE
    assert _rows_of_kind(payload, KIND_TERMINAL) == []
    assert "detail" not in terminal


def test_an_absent_checkpoint_and_an_empty_one_are_indistinguishable(home):
    """Same fact, same bytes — the pin that keeps layout off the wire.

    This is the shape of the original defect: a filesystem observation on a
    contract field. It is stated as an EQUALITY between two homes rather than as
    "no such substring", so a producer that reintroduced the distinction under
    any wording at all fails here.
    """

    absent = build_running_work()["sources"][KIND_TERMINAL]
    _write_checkpoint(home, [])
    empty = build_running_work()["sources"][KIND_TERMINAL]

    assert absent == empty


def test_a_lane_that_explodes_cannot_break_the_frame(home, monkeypatch):
    def _boom(**_kwargs):
        raise RuntimeError("lane exploded")

    monkeypatch.setattr(running_work_door.lanes_chat_turn, "_collect_chat_turns", _boom)
    monkeypatch.setattr(
        running_work_door.surface,
        "_COLLECTORS",
        tuple(
            (name, _boom if name == KIND_CHAT_TURN else fn, takes_now)
            for name, fn, takes_now in _COLLECTORS
        ),
    )

    payload = build_running_work()

    assert payload["sources"][KIND_CHAT_TURN]["status"] == SOURCE_UNAVAILABLE
    assert payload["sources"][KIND_CHAT_TURN]["reason"] == "collector_failed"


# --- PID identity -----------------------------------------------------------


def test_a_verified_pid_reports_running(home):
    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-live",
                "command": "npm run dev",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
            }
        ],
    )

    rows = _rows_of_kind(build_running_work(), KIND_TERMINAL)

    assert [row["work_id"] for row in rows] == ["terminal:sess-live"]
    assert rows[0]["status"] == STATUS_RUNNING
    assert rows[0]["pid_verified"] is True
    assert rows[0]["cancellable"] is True


def test_an_unprovable_identity_reports_unknown_never_running(home):
    """No baseline captured — alive, but we cannot prove it is OUR process."""

    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-legacy",
                "command": "sleep 999",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": None,
                "started_at": 1_800_000_000.0,
            }
        ],
    )

    rows = _rows_of_kind(build_running_work(), KIND_TERMINAL)

    assert rows[0]["status"] == STATUS_UNKNOWN
    assert rows[0]["pid_verified"] is False


def test_a_recycled_pid_is_refused_and_accounted_never_reported_running(home):
    """Alive, but a DIFFERENT process holds the number: our work is gone."""

    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-recycled",
                "command": "old build",
                "pid": os.getpid(),
                "pid_scope": "host",
                # A start time that cannot be ours.
                "host_start_time": 1,
                "started_at": 1_800_000_000.0,
            }
        ],
    )
    accountant = ProjectionAccountant("running_work")

    rows = _rows_of_kind(build_running_work(accountant), KIND_TERMINAL)

    assert rows == []
    summary = accountant.summary()
    assert summary["reasons"]["pid_recycled"] == 1
    assert "pid_recycled" in summary["by_design"]
    assert summary["considered"] == 1


def test_a_dead_pid_is_dropped_through_the_accountant_not_in_silence(home):
    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-dead",
                "command": "finished build",
                # A PID that cannot exist.
                "pid": 2 ** 31 - 1,
                "pid_scope": "host",
                "host_start_time": 99,
                "started_at": 1_800_000_000.0,
            }
        ],
    )
    accountant = ProjectionAccountant("running_work")

    rows = _rows_of_kind(build_running_work(accountant), KIND_TERMINAL)

    assert rows == []
    assert accountant.summary()["reasons"]["process_exited"] == 1


def test_an_unreadable_start_time_is_unknown_not_recycled(home, monkeypatch):
    """Absence of proof is not proof of absence.

    ``get_process_start_time`` returns None on a permissions failure or an
    unsupported platform. Comparing that against a real baseline yields False,
    so an unreadable probe used to be indistinguishable from a recycled PID —
    and silently DELETED a running build from the HUD, filed under "recycled".
    """

    import gateway.status

    monkeypatch.setattr(gateway.status, "get_process_start_time", lambda _pid: None)
    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-unreadable",
                "command": "npm run build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": 12345,
                "started_at": 1_700_000_000.0,
            }
        ],
    )
    accountant = ProjectionAccountant("running_work")

    rows = _rows_of_kind(build_running_work(accountant), KIND_TERMINAL)

    assert [row["work_id"] for row in rows] == ["terminal:sess-unreadable"]
    assert rows[0]["status"] == STATUS_UNKNOWN
    assert rows[0]["pid_verified"] is False
    assert accountant.summary()["reasons"] == {}


def test_a_raising_start_time_probe_is_also_unknown_not_recycled(home, monkeypatch):
    import gateway.status

    def _boom(_pid):
        raise PermissionError("access denied")

    monkeypatch.setattr(gateway.status, "get_process_start_time", _boom)
    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-denied",
                "command": "npm run build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": 12345,
                "started_at": 1_700_000_000.0,
            }
        ],
    )

    rows = _rows_of_kind(build_running_work(), KIND_TERMINAL)

    assert [row["status"] for row in rows] == [STATUS_UNKNOWN]


@pytest.mark.parametrize(
    "observed, baseline, expected",
    [
        (999, 999, ProcessIdentity.VERIFIED),
        (1000, 999, ProcessIdentity.RECYCLED),
        (None, 999, ProcessIdentity.START_TIME_UNREADABLE),
        (999, None, ProcessIdentity.NO_BASELINE),
    ],
)
def test_same_process_reports_a_distinct_verdict_per_case(
    monkeypatch, observed, baseline, expected
):
    import gateway.status

    monkeypatch.setattr(gateway.status, "_pid_exists", lambda _pid: True)
    monkeypatch.setattr(gateway.status, "get_process_start_time", lambda _pid: observed)

    verdict = same_process(4242, baseline)

    assert verdict is expected
    assert verdict.verified is (expected is ProcessIdentity.VERIFIED)
    assert verdict.gone is (expected is ProcessIdentity.RECYCLED)


def test_a_dead_pid_reports_the_dead_verdict(monkeypatch):
    import gateway.status

    monkeypatch.setattr(gateway.status, "_pid_exists", lambda _pid: False)

    assert same_process(4242, 999) is ProcessIdentity.DEAD


def test_a_delegation_whose_owner_is_gone_is_not_reported_running(home):
    _seed_delegation_db(
        home,
        [("del-1", "sess", "sess", "running", 1_800_000_000.0, 2 ** 31 - 1, 99, "{}")],
    )
    accountant = ProjectionAccountant("running_work")

    payload = build_running_work(accountant)

    assert _rows_of_kind(payload, KIND_DELEGATION) == []
    assert payload["sources"][KIND_DELEGATION]["status"] == SOURCE_OK
    assert accountant.summary()["reasons"]["owner_exited"] == 1


# --- delegation lane --------------------------------------------------------


def test_durable_delegation_rows_declare_progress_unavailable(home):
    """No progress token survives a process boundary — say so, never emit zeros.

    A ``seconds_since_progress: 0`` here would read as "made progress just now",
    which is the opposite of what the durable lane actually knows.
    """

    _seed_delegation_db(
        home,
        [
            (
                "del-live",
                "origin-sess",
                "parent-sess",
                "running",
                1_800_000_000.0,
                os.getpid(),
                _self_start_time(),
                json.dumps({"goal": "refactor the widget"}),
            )
        ],
    )

    rows = _rows_of_kind(build_running_work(), KIND_DELEGATION)

    assert [row["work_id"] for row in rows] == ["delegation:del-live"]
    assert rows[0]["label"] == "refactor the widget"
    assert rows[0]["owner"]["session_id"] == "parent-sess"
    assert rows[0]["progress"] == {
        "api_calls": None,
        "in_tool": None,
        "seconds_since_progress": None,
        "source": SOURCE_UNAVAILABLE,
    }


def test_a_state_db_without_the_table_is_a_store_with_no_delegations(home):
    """A store predating the table holds zero delegations — `ok`, not blind.

    Pinned as an EQUALITY against the no-store case for the same reason as the
    checkpoint above: both are zero delegations, and which schema the file
    happens to carry is layout, not lane health.
    """

    no_store = build_running_work()["sources"][KIND_DELEGATION]

    conn = sqlite3.connect(home / "state.db")
    conn.execute("CREATE TABLE unrelated (id TEXT)")
    conn.commit()
    conn.close()

    source = build_running_work()["sources"][KIND_DELEGATION]

    assert source["status"] == SOURCE_OK
    assert _rows_of_kind(build_running_work(), KIND_DELEGATION) == []
    assert source == no_store


def test_the_projection_never_creates_the_state_db_it_reads(home):
    """The projection's DIRECT reads never create the store they read.

    Scope, honestly stated (eager-tool-discovery audit, 2026-08-09): this pins
    only ``_collect_delegations``'s own open path — the ``mode=ro`` URI connect
    guarded by ``db_path.exists()``. It CANNOT see the import-time side effect
    the module docstring files against ``model_tools``: ``_collect_chat_turns``'s
    import chain constructs the ``process_registry`` singleton, whose
    constructor creates a ``state.db`` under the AMBIENT home
    (``async_delegation._db_path()``), not under this fixture's stubbed
    ``_head_home`` — so asserting on ``home`` was green regardless. That
    whole-process claim needs a fresh interpreter and lives in
    ``test_a_cold_process_asked_a_read_only_question_creates_no_state_db``
    below; it cannot be pinned in-process because whichever earlier test first
    dragged the chain already spent the once-per-process side effect.
    """

    build_running_work()

    assert not (home / "state.db").exists()


def _cold_build_subprocess(cold_home):
    """One ``build_running_work()`` in a FRESH interpreter against *cold_home*.

    A fresh interpreter is the only place the once-per-process import side
    effect this pin guards against is observable: the module-scope
    ``process_registry`` singleton is constructed exactly once, so any
    in-process assertion runs after some earlier test already spent it.
    """

    import subprocess
    import sys

    repo_root = Path(__file__).resolve().parents[2]

    env = dict(os.environ)
    env["HERMES_HOME"] = str(cold_home)
    env.pop("HERMES_HEAD_HOME", None)
    env["PYTHONPATH"] = str(repo_root)

    return subprocess.run(
        [
            sys.executable,
            "-c",
            "from agent_runtime import running_work; running_work.build_running_work()",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=25,
        cwd=str(repo_root),
        check=False,
    )


def test_a_cold_process_asked_a_read_only_question_creates_no_state_db(tmp_path):
    """Behavioural whole-process pin: a read-only verb against an empty home.

    An empty ``HERMES_HOME``, no ``HERMES_HEAD_HOME``, one
    ``build_running_work()`` in a fresh interpreter. A projection that is
    read-only with respect to the stores it reads must leave no ``state.db``
    behind. Asserted as behaviour in a subprocess — never as a source grep —
    per the no-source-grep-assertions gate.

    History: landed as ``xfail(strict=True)`` against the filed defect
    (docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/eager-tool-discovery-audit-2026-08-09.md —
    ``ProcessRegistry.__init__`` ran delegation recovery, creating ``state.db``
    as an import side effect of the ``model_tools`` discovery chain), and
    promoted to an always-on invariant in the same wave that moved the restore
    to the drain-owning entry points. It must stay green from here.
    """

    cold_home = tmp_path / "cold_home"
    cold_home.mkdir()

    proc = _cold_build_subprocess(cold_home)

    assert proc.returncode == 0, proc.stderr[-2000:]
    assert not (cold_home / "state.db").exists()
    # The whole-home claim, achievable since the read paths stopped calling
    # ensure_hermes_home(): no scaffold (11 dirs), no SOUL.md. The one
    # declared residual is the tool-discovery verdict cache — eager discovery
    # itself is the audit's open Fix A. Asserted as a subset so retiring that
    # write later tightens the pin for free instead of breaking it.
    created = {p.name for p in cold_home.iterdir()}
    assert created <= {"cache"}, (
        "a read-only question materialized home entries beyond the declared "
        f"discovery-cache residual: {sorted(created - {'cache'})}"
    )


def test_a_read_only_question_does_not_run_delegation_recovery(tmp_path):
    """The projection must not RECLASSIFY delegations — recovery has teeth.

    ``recover_abandoned_delegations()`` UPDATEs any ``running`` row whose
    owner PID cannot be proven alive to ``state='unknown',
    delivery_state='pending'`` — which re-queues an "outcome unknown" delivery
    into the owning chat. That is a mutation only a process that OWNS a
    completion drain may perform (gateway, interactive CLI, TUI, harness
    serve — upstream's ``ProcessRegistry`` constructor restores). A
    read-only verb reaching it was the projection-with-teeth half of the
    eager-tool-discovery audit.

    Seeded through the store's OWN schema initializer (so if recovery does
    run, its UPDATE genuinely succeeds — a hand-rolled partial schema would
    make recovery crash and this pin pass for the wrong reason), with an
    ownerless ``running`` row: exactly the shape recovery exists to
    reclassify. After a cold-process ``build_running_work()``, the row must
    be byte-identically untouched.
    """

    cold_home = tmp_path / "cold_home"
    cold_home.mkdir()

    # Production schema, produced by the production initializer, on an
    # explicit path (no home resolution involved — a recorded head-home
    # contextvar in this long-lived test process must not be able to divert
    # the seed away from the home the subprocess will resolve).
    from persistence_assembly import open_persistence, profile_scope

    with open_persistence(profile_scope(home=cold_home), eager=True):
        pass  # the production store, schema included, created by its own door
    conn = sqlite3.connect(cold_home / "state.db")
    try:
        with conn:
            conn.execute(
                """INSERT INTO async_delegations
                   (delegation_id, origin_session, state, dispatched_at,
                    updated_at, owner_pid, task_json)
                   VALUES ('del-ownerless', 'sess', 'running',
                           1800000000.0, 1800000000.0, NULL, '{}')"""
            )
    finally:
        conn.close()

    proc = _cold_build_subprocess(cold_home)
    assert proc.returncode == 0, proc.stderr[-2000:]

    verify = sqlite3.connect(f"file:{cold_home / 'state.db'}?mode=ro", uri=True)
    try:
        state, delivery_state, completed_at = verify.execute(
            """SELECT state, delivery_state, completed_at
               FROM async_delegations WHERE delegation_id='del-ownerless'"""
        ).fetchone()
    finally:
        verify.close()

    assert (state, delivery_state, completed_at) == ("running", "pending", None), (
        "delegation recovery executed during a read-only projection: the "
        f"ownerless row was reclassified to state={state!r}, "
        f"delivery_state={delivery_state!r}, completed_at={completed_at!r}"
    )


@pytest.mark.parametrize(
    "record, expected",
    [
        ({"status": "running", "seconds_since_progress": 1.0}, STATUS_RUNNING),
        # Frozen past the idle threshold: the 30s monitor sweep may not have
        # tripped yet, but the projection must not report this as healthy.
        ({"status": "running", "seconds_since_progress": 900.0}, STATUS_STALLED),
        # In-tool gets the far longer budget — a slow build is not a stall.
        (
            {"status": "running", "seconds_since_progress": 900.0, "in_tool": True},
            STATUS_RUNNING,
        ),
        (
            {"status": "running", "seconds_since_progress": 5000.0, "in_tool": True},
            STATUS_STALLED,
        ),
        ({"status": "stalling"}, "stalling"),
        ({"status": "stalled"}, STATUS_STALLED),
        ({"status": "finalizing"}, "finalizing"),
        ({"status": "error"}, "error"),
        # Every record word the delegation store may write, one row each, so a
        # table standing in for the ladder cannot drop or swap a key unseen.
        ({"status": "completed"}, "completed"),
        ({"status": "ok"}, "completed"),
        ({"status": "success"}, "completed"),
        ({"status": "failed"}, "error"),
        ({"status": "interrupted"}, "error"),
        ({"state": " Running ", "seconds_since_progress": 900.0}, STATUS_STALLED),
        ({"status": "who-knows"}, STATUS_UNKNOWN),
    ],
)
def test_staleness_maps_a_frozen_progress_token_to_stalled(record, expected):
    idle, in_tool = _stale_thresholds()
    assert (idle, in_tool) == (450.0, 1200.0)

    assert (
        _delegation_status(record, idle_stale=idle, in_tool_stale=in_tool)
        == expected
    )


# --- chat-turn lane ---------------------------------------------------------


def test_inflight_chat_turns_are_listed_with_their_owner(home, isolate_agent_runtime_root):
    from agent_runtime.chat_turn import persist_mission_chat_turn

    persist_mission_chat_turn(
        session_id="chat-sess-1",
        client_message_id="cmid-1",
        turn_id="turn-1",
        elements=None,
        state="executing",
        write_ahead=True,
        metadata={
            "persona_instance_id": "personainst_neko",
            "root_chat_session_id": "chat-sess-1",
        },
    )

    rows = _rows_of_kind(build_running_work(), KIND_CHAT_TURN)

    assert [row["work_id"] for row in rows] == ["chat_turn:turn-1"]
    assert rows[0]["status"] == STATUS_RUNNING
    assert rows[0]["owner"]["persona_instance_id"] == "personainst_neko"
    assert rows[0]["owner"]["session_id"] == "chat-sess-1"
    assert rows[0]["started_at"]
    # No reply this process can reach: the row must not advertise a Stop it cannot honestly perform.
    assert rows[0]["cancellable"] is False
    # RT-STOP-REACHES-EVERY-RUNNING-REPLY-THROUGH-ONE-SEAM: while the reply's stop handle is here, the
    # row offers the conversation's Stop. Mutation: the row's cancellable reads ``bool(run_pass)`` alone
    # (the projection as it was) -> red.
    from types import SimpleNamespace

    from agent_runtime.chat_turn import turn_stop_handle

    with turn_stop_handle(SimpleNamespace(client_message_id="turn-1", session_id="chat-sess-1")):
        [live] = _rows_of_kind(build_running_work(), KIND_CHAT_TURN)
    assert live["cancellable"] is True


def test_a_settled_chat_turn_is_not_running_work(home, isolate_agent_runtime_root):
    from agent_runtime.chat_turn import persist_mission_chat_turn

    persist_mission_chat_turn(
        session_id="chat-sess-2",
        client_message_id="cmid-2",
        turn_id="turn-2",
        elements=None,
        state="pending",
        write_ahead=True,
    )
    persist_mission_chat_turn(
        session_id="chat-sess-2",
        client_message_id="cmid-2",
        turn_id="turn-2",
        elements=None,
        state="interrupted",
    )

    # Kept for a while as ENDED work (RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE), never running.
    rows = _rows_of_kind(build_running_work(), KIND_CHAT_TURN)
    assert [(row["status"], row["outcome"], row["cancellable"]) for row in rows] == [("error", "stopped", False)]


def test_a_turn_that_may_have_run_is_not_running_work(home, isolate_agent_runtime_root):
    # Its executor is gone: ``interrupted`` is settled whatever its facts say (RPC revision 22).
    from agent_runtime.chat_turn import transition_mission_chat_turn

    for state in ("pending", "executing", "interrupted"):
        transition_mission_chat_turn(session_id="chat-sess-3", client_message_id="cmid-3", turn_id="turn-3",
                                     state=state, metadata={"provider_submitted": True} if state == "executing" else None)

    rows = _rows_of_kind(build_running_work(), KIND_CHAT_TURN)

    assert STATUS_RUNNING not in [row["status"] for row in rows]


def test_a_chat_turn_ages_from_its_journal_stamp(home, monkeypatch):
    """The journal's ``Z`` stamp is parsed (``clock.parse_iso_utc``) and aged.

    Positive control for the fold: a turn started 90 s ago must say so. A
    freshly persisted turn ages ~0 s either way, so it cannot tell a parsed
    stamp from a dropped one.
    """

    started = (datetime.now(UTC) - timedelta(seconds=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
    monkeypatch.setattr(
        "agent_runtime.chat_turn.engine.mission_chat_turns.reads.running_work_turn_rows",
        lambda **_kw: ([{"turn_id": "turn-aged", "state": "executing", "started_at": started}], []),
    )

    rows = _rows_of_kind(build_running_work(), KIND_CHAT_TURN)

    assert [row["work_id"] for row in rows] == ["chat_turn:turn-aged"]
    assert 85 <= rows[0]["elapsed_seconds"] <= 600


def test_a_lane_ships_its_rows_oldest_first(home):
    """Every lane ends in ``LanePass.finish``, which orders by ``started_at``.

    Positive control: the checkpoint lists the newer process first.
    """

    _write_checkpoint(
        home,
        [
            {"session_id": "sess-newer", "command": "b", "pid": os.getpid(), "started_at": 2_000_000_000.0},
            {"session_id": "sess-older", "command": "a", "pid": os.getpid(), "started_at": 1_900_000_000.0},
        ],
    )

    rows = _rows_of_kind(build_running_work(), KIND_TERMINAL)

    assert [row["work_id"] for row in rows] == ["terminal:sess-older", "terminal:sess-newer"]


def test_chat_turn_rows_never_carry_message_content(home, isolate_agent_runtime_root):
    """The HUD needs identity + timing; chat text has no reader on this wire."""

    from agent_runtime.chat_turn import persist_mission_chat_turn

    persist_mission_chat_turn(
        session_id="chat-sess-4",
        client_message_id="cmid-4",
        turn_id="turn-4",
        elements=[{"kind": "text", "text": "a secret plan"}],
        state="executing",
        write_ahead=True,
    )

    rows = _rows_of_kind(build_running_work(), KIND_CHAT_TURN)

    assert rows
    assert "a secret plan" not in json.dumps(rows)


# --- live-only lanes --------------------------------------------------------


@pytest.fixture
def cron_homes(home, tmp_path, monkeypatch):
    """The head home plus a default home with one ``profiles/neko``: every store the gateway ticks."""

    from agent_runtime import upstream_doors

    default = tmp_path / "default"
    (default / "profiles" / "neko").mkdir(parents=True)
    monkeypatch.setattr(upstream_doors, "default_hermes_home", lambda: default)
    monkeypatch.setattr(upstream_doors, "profiles_root", lambda: default / "profiles")
    return home, default, default / "profiles" / "neko"


def _cron_ledger(home, attempts, jobs=()):
    """A real ``cron/executions.db`` (upstream's own schema) holding ``attempts``."""

    from cron.executions import _initialize_schema

    (home / "cron").mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(home / "cron" / "executions.db")
    conn.row_factory = sqlite3.Row
    _initialize_schema(conn)
    for index, (job_id, pid, started, status) in enumerate(attempts):
        conn.execute(
            "INSERT INTO executions (id, job_id, source, process_id, pid, process_started_at, status, claimed_at, started_at)"
            " VALUES (?, ?, 'tick', 'p', ?, ?, ?, ?, ?)",
            (f"exec-{index}", job_id, pid, started, status, "2026-11-12T10:00:00+01:00", "2026-11-12T10:00:05+01:00"),
        )
    conn.commit()
    conn.close()
    (home / "cron" / "jobs.json").write_text(json.dumps({"jobs": [dict(job) for job in jobs]}), encoding="utf-8")


def test_a_serve_reads_running_cron_jobs_from_the_schedulers_ledger(cron_homes):
    """The scheduler runs in the gateway, so the serve reads its durable ledger, not its memory.

    *Killing mutations:* ``_collect_cron`` returns ``unavailable / not_in_process`` again when the
    scheduler is not here -> the source is not ok; the owner-liveness check is skipped -> the dead
    owner's attempt shows; only the head home is read -> the profile's run is missing.
    """

    from gateway.status import get_process_start_time

    head, _default, neko = cron_homes
    me = os.getpid()
    _cron_ledger(neko, [("nightly", me, get_process_start_time(me), "running"),
                        ("orphan", 999_999, 12345, "claimed"),
                        ("done", me, get_process_start_time(me), "completed")],
                 jobs=[{"id": "nightly", "name": "Nightly digest"}])
    _cron_ledger(head, [("unproven", me, None, "claimed")])
    accountant = ProjectionAccountant("running_work")

    payload = build_running_work(accountant)

    assert payload["sources"][KIND_CRON_JOB] == {"status": SOURCE_OK, "lane": "durable"}
    cron = {row["label"]: row for row in payload["rows"] if row["kind"] == KIND_CRON_JOB}
    assert sorted(cron) == ["Nightly digest", "unproven"]
    assert (cron["Nightly digest"]["status"], cron["Nightly digest"]["pid_verified"]) == (STATUS_RUNNING, True)
    assert cron["Nightly digest"]["started_at"].startswith("2026-11-12T09:00:05")
    assert cron["unproven"]["status"] == STATUS_UNKNOWN  # a live pid with no baseline is unproven, not running
    assert "cron_owner_exited" in accountant.summary()["by_design"]
    assert KIND_CRON_JOB not in [name for name, entry in payload["sources"].items() if entry["status"] != SOURCE_OK]


class _NotTheScheduler:
    """``cron.scheduler`` imported (``mission_chat_turns`` pulls it in) but never ticked here."""

    @staticmethod
    def get_running_job_ids():
        return frozenset()


@pytest.mark.parametrize("scheduler", [None, _NotTheScheduler()], ids=["scheduler-absent", "scheduler-resident-not-owner"])
def test_a_process_that_is_not_the_scheduler_answers_from_the_ledger(cron_homes, monkeypatch, scheduler):
    """Both "not the scheduler" arms read the ledger: neither is ``unavailable / not_in_process`` any more.

    *Killing mutation:* either arm returns the old ``unavailable / not_in_process`` source.
    """

    original_module = _module
    _patch_bound(monkeypatch, "_module",
                 lambda name: scheduler if name == "cron.scheduler" else original_module(name))
    head, _default, _neko = cron_homes
    me = os.getpid()
    _cron_ledger(head, [("hourly", me, None, "running")])

    payload = build_running_work()

    assert payload["sources"][KIND_CRON_JOB] == {"status": SOURCE_OK, "lane": "durable"}
    assert [row["label"] for row in payload["rows"] if row["kind"] == KIND_CRON_JOB] == ["hourly"]


def test_no_ledger_is_nothing_running_and_reading_creates_nothing(cron_homes):
    head, default, neko = cron_homes

    source = build_running_work()["sources"][KIND_CRON_JOB]

    assert source == {"status": SOURCE_OK, "lane": "durable"}
    assert not any((home / "cron").exists() for home in (head, default, neko))


def test_an_unreadable_cron_ledger_is_unavailable_not_empty(cron_homes):
    head, _default, _neko = cron_homes
    (head / "cron").mkdir()
    (head / "cron" / "executions.db").write_bytes(b"not a database at all" * 64)

    source = build_running_work()["sources"][KIND_CRON_JOB]

    assert (source["status"], source["reason"], source["detail"]) == (SOURCE_UNAVAILABLE, "ledger_unreadable", "DatabaseError")


def test_connected_mcp_transports_are_capabilities_not_running_work(home, monkeypatch):
    """A warm shared transport must not make an idle agent look busy."""

    class _ConnectedMcp:
        _servers = {"launcher_qa": object()}

        @staticmethod
        def get_mcp_status():
            return [
                {
                    "name": "launcher_qa",
                    "transport": "stdio",
                    "connected": True,
                    "status": "connected",
                }
            ]

    original_module = _module
    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _ConnectedMcp() if name == "tools.mcp.client" else original_module(name),
    )

    payload = build_running_work()

    assert "mcp_server" not in payload["sources"]
    assert all(row["kind"] != "mcp_server" for row in payload["rows"])


def test_cron_ownership_requires_more_than_module_residency():
    """``mission_chat_turns`` imports the scheduler transitively — residency lies."""

    class _Bare:
        pass

    class _Owner:
        _parallel_pools = {"home": object()}

    assert _cron_owned_here(_Bare(), set()) is False
    assert _cron_owned_here(_Owner(), set()) is True
    # A live running id proves ownership even before any pool is inspected.
    assert _cron_owned_here(_Bare(), {"job-1"}) is True


def test_cron_ownership_reads_the_real_schedulers_pools(monkeypatch):
    """The door against the REAL ``cron.scheduler``, not a stand-in shaped like
    what the door expects: the stand-in above stayed green the whole time the
    door read ``_parallel_pool``, a name the scheduler no longer has.

    *Killing mutation:* the door reads ``_parallel_pool`` again -> the owner arm
    answers False. *Positive control:* the same module with no pool is False.
    """

    from cron import scheduler

    monkeypatch.setattr(scheduler, "_parallel_pools", {})
    monkeypatch.setattr(scheduler, "_parallel_pool_max_workers", {})
    monkeypatch.setattr(scheduler, "_inflight_home_paths", {})
    assert _cron_owned_here(scheduler, set()) is False
    pool = scheduler._get_parallel_pool(1)
    try:
        assert _cron_owned_here(scheduler, set()) is True
    finally:
        pool.shutdown(wait=False)


def test_a_broken_scheduler_is_unreadable_not_someone_elses_process(home, monkeypatch):
    """"The scheduler broke" and "I am not the scheduler" are different facts.

    Only the first is actionable, and swallowing the exception into the
    ownership predicate reported it as the second.
    """

    class _Broken:
        def get_running_job_ids(self):
            raise RuntimeError("scheduler exploded")

    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _Broken() if name == "cron.scheduler" else None,
    )

    source = build_running_work()["sources"][KIND_CRON_JOB]

    assert source["status"] == SOURCE_UNAVAILABLE
    assert source["reason"] == "scheduler_unreadable"
    assert source["detail"] == "RuntimeError"


# --- bounded previews -------------------------------------------------------


def test_the_tail_preview_is_bounded_and_the_bound_is_declared_by_design():
    accountant = ProjectionAccountant("running_work")

    preview = _preview("x" * 5000, accountant)

    assert len(preview) <= TAIL_PREVIEW_LIMIT
    summary = accountant.summary()
    assert summary["reasons"]["tail_truncated"] == 1
    # An undeclared drop trips the amber "lost data" pill; a deliberate bound
    # must not.
    assert "tail_truncated" in summary["by_design"]
    assert (
        sum(summary["reasons"][code] for code in summary["by_design"])
        == summary["dropped"]
    )


def test_a_short_preview_records_no_drop():
    accountant = ProjectionAccountant("running_work")

    assert _preview("all done", accountant) == "all done"
    assert accountant.summary()["reasons"] == {}


def test_previews_mask_secret_assignments():
    assert "hunter2" not in _preview("export API_KEY=hunter2", None)


def test_a_lane_that_floods_is_capped_and_the_cap_is_accounted(home):
    _write_checkpoint(
        home,
        [
            {
                "session_id": f"sess-{index}",
                "command": "sleep 1",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0 + index,
            }
            for index in range(_MAX_ROWS_PER_SOURCE + 25)
        ],
    )
    accountant = ProjectionAccountant("running_work")

    rows = _rows_of_kind(build_running_work(accountant), KIND_TERMINAL)

    assert len(rows) == _MAX_ROWS_PER_SOURCE
    summary = accountant.summary()
    assert summary["reasons"]["lane_capped"] == 25
    assert summary["truncated"] is True


# --- row shape / ids --------------------------------------------------------


def test_every_row_carries_the_full_wire_shape(home):
    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-shape",
                "command": "npm test",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
                "session_key": "gateway-sess",
            }
        ],
    )

    row = _rows_of_kind(build_running_work(), KIND_TERMINAL)[0]

    assert set(row) == {
        "work_id",
        "kind",
        "label",
        "command",
        "pid",
        "pid_verified",
        "owner",
        "status",
        "started_at",
        "elapsed_seconds",
        "progress",
        "tail_preview",
        "source_lane",
        "cancellable",
    }
    assert set(row["owner"]) == {"persona_id", "persona_instance_id", "session_id"}
    assert row["started_at"].startswith("2027-")
    assert row["elapsed_seconds"] >= 0


def test_every_started_at_on_the_wire_carries_a_utc_offset(home, monkeypatch):
    """The live registry emits naive LOCAL stamps; the wire must not.

    Two rows built on different lanes would otherwise carry stamps in different
    frames of reference with nothing marking which is which.
    """

    class _Registry:
        def list_sessions(self):
            return [
                {
                    "session_id": "sess-live",
                    "command": "npm run dev",
                    "pid": 4242,
                    # Exactly what `time.strftime(..., time.localtime(...))`
                    # produces: no offset, local clock.
                    "started_at": "2026-08-03T10:00:00",
                    "uptime_seconds": 30,
                    "status": "running",
                    "output_preview": "",
                }
            ]

    class _Module:
        process_registry = _Registry()

    real_module = _module
    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _Module() if name == "terminal_backends.process_registry" else real_module(name),
    )

    row = _rows_of_kind(build_running_work(), KIND_TERMINAL)[0]

    parsed = datetime.fromisoformat(row["started_at"])
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == timedelta(0)
    # ...and it is the SAME instant the registry meant, not a relabelled one.
    assert parsed == datetime(2026, 8, 3, 10, 0, 0).astimezone(UTC)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", ""),
        ("not a stamp", ""),
        # Already anchored: passed through, not re-interpreted.
        ("2026-08-03T10:00:00+00:00", "2026-08-03T10:00:00+00:00"),
        ("2026-08-03T10:00:00Z", "2026-08-03T10:00:00+00:00"),
    ],
)
def test_anchored_and_unusable_stamps_are_left_alone(raw, expected):
    assert _iso_from_naive_local(raw) == expected


@pytest.mark.parametrize(
    "work_id, expected",
    [
        ("terminal:sess-1", ("terminal", "sess-1")),
        # Ids may contain colons; only the FIRST one delimits the kind.
        ("chat_turn:root:abc:1", ("chat_turn", "root:abc:1")),
        ("nonsense:x", ("", "")),
        ("terminal:", ("", "")),
        ("terminal", ("", "")),
        ("", ("", "")),
    ],
)
def test_work_ids_split_on_the_first_colon_only(work_id, expected):
    assert split_work_id(work_id) == expected


def test_store_paths_are_the_single_authority_the_serve_cache_fingerprints(home):
    assert running_work_store_paths() == (
        home / "processes.json",
        home / "mcp_jobs.json",
        home / "tool_calls.json",
        home / "builds",
        home / "state.db",
    )


def test_a_process_starting_invalidates_the_serve_poll_response_cache(
    home, isolate_agent_runtime_root
):
    """Neither store emits an EventLog event, so only a stat can catch them.

    Without this the serve's 20s poll response cache would keep replaying a HUD
    that says "nothing running" for twenty seconds after an agent kicked off a
    long build — and "3 running" for twenty seconds after they all exited.
    """

    from hermes_cli.harness_parts import serve

    before = serve.boot._runtime_state_fingerprint()
    _write_checkpoint(home, [{"session_id": "sess-new", "pid": os.getpid()}])
    after = serve.boot._runtime_state_fingerprint()

    assert before is not None
    assert after != before


# --- peek / cancel ----------------------------------------------------------


def test_peek_refuses_a_malformed_id_rather_than_guessing():
    payload = peek_work("not-a-work-id")

    assert payload["found"] is False
    assert payload["error"] == "malformed_work_id"


def test_peek_reports_a_missing_row_as_not_found(home):
    assert peek_work("terminal:nope")["found"] is False


def test_peek_never_marks_output_consumed(home):
    """``read_log`` semantics here would suppress notify_on_complete turns."""

    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-peek",
                "command": "long build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
            }
        ],
    )

    payload = peek_work("terminal:sess-peek")

    assert payload["found"] is True
    assert payload["consumed"] is False
    assert payload["tail_limit"] == PEEK_TAIL_LIMIT
    # This process does not own the registry, so there is no buffer to read —
    # and the honest answer is "unavailable", not an empty tail that would read
    # as "produced no output".
    assert payload["tail_available"] is False
    assert payload["tail_reason"] in {"not_in_process", "session_not_in_registry"}


def _until_done_pass(turn_id="turn-goal", cmid="work-run-1"):
    from agent_runtime.chat_turn import chat_goal
    from agent_runtime.chat_turn import persist_mission_chat_turn

    persist_mission_chat_turn(session_id="chat-sess-goal", client_message_id=cmid, turn_id=turn_id, elements=None,
                              state="executing", write_ahead=True,
                              metadata={"persona_instance_id": "personainst_neko",
                                        "root_chat_session_id": "chat-sess-goal"})
    chat_goal.bind(chat_goal.GoalBinding("chat-sess-goal", "run-1", (), {}, "work-run-1", turns=2))


def test_a_pass_of_an_until_done_run_says_its_pass_and_can_be_stopped(home, isolate_agent_runtime_root):
    """RT-WORK-CLAIM-RUNS-UNTIL-DONE: the run's row carries ``goal: {pass, max_passes}`` and is cancellable.
    Killing mutation: ``turn_row`` drops ``**run_pass`` → no ``goal`` on the row, red."""

    _until_done_pass()
    [row] = _rows_of_kind(build_running_work(), KIND_CHAT_TURN)
    assert row["goal"] == {"pass": 3, "max_passes": 250} and row["work_request"] == "run-1"  # upstream DEFAULT_MAX_TURNS
    assert row["cancellable"] is True


def test_stop_on_an_until_done_pass_marks_the_whole_run_stopping_and_interrupts_the_turn(
        home, isolate_agent_runtime_root):
    """Killing mutation: ``goal_turns.stop_from_conversation`` never binds ``stopping`` → the pass's settle asks
    the judge and the run goes on, red."""

    from agent_runtime.chat_turn import chat_goal
    from agent_runtime.chat_turn import live_turn

    _until_done_pass()
    elsewhere = cancel_work("chat_turn:turn-goal")
    assert elsewhere["status"] == "cancel_requested" and elsewhere["ends"] == "after_pass"
    assert elsewhere["stopped"] == "work_run" and elsewhere["work_request"] == "run-1"
    assert chat_goal.binding("chat-sess-goal").stopping is True
    interrupts = []
    agent = SimpleNamespace(interrupt=lambda: interrupts.append(1))
    with live_turn(turn_id="turn-goal", session_id="chat-sess-goal", persona_instance_id="personainst_neko",
                   agent=agent):
        here = cancel_work("chat_turn:turn-goal")
    assert here["status"] == "cancelled" and here["ends"] == "now" and interrupts == [1]


def test_cancel_of_a_reply_this_process_does_not_run_is_refused_as_owned_elsewhere(home, isolate_agent_runtime_root):
    """RT-STOP-REACHES-EVERY-RUNNING-REPLY-THROUGH-ONE-SEAM: a chat turn's cancel is the conversation's Stop,
    so a reply with no stop handle here answers ``cancel_unavailable`` (owned elsewhere), not ``cancel_unsupported``."""

    from agent_runtime.chat_turn import persist_mission_chat_turn

    persist_mission_chat_turn(
        session_id="chat-sess-cancel",
        client_message_id="cmid-c",
        turn_id="turn-c",
        elements=None,
        state="executing",
        write_ahead=True,
    )

    result = cancel_work("chat_turn:turn-c")

    assert result["status"] == "error"
    assert result["code"] == "cancel_unavailable"


def test_cancel_reports_not_found_for_unknown_work(home):
    assert cancel_work("terminal:ghost")["code"] == "not_found"


def test_cancel_refuses_a_malformed_id(home):
    assert cancel_work("garbage")["code"] == "invalid_request"


def test_cancel_never_reaches_for_a_bare_pid(home, monkeypatch):
    """The kill must route through the identity-guarded registry seam.

    A projection that shelled out to ``kill <pid>`` would bypass the
    ``host_start_time`` guard that exists precisely because a recycled number
    once got a desktop browser SIGTERMed.
    """

    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-kill",
                "command": "long build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
            }
        ],
    )
    _patch_bound(monkeypatch, "_module", lambda name: None)

    result = cancel_work("terminal:sess-kill")

    assert result["status"] == "error"
    assert result["code"] == "cancel_unavailable"
    assert result["detail"] == "not_in_process"


def test_cancel_routes_terminal_work_through_the_registry_kill_seam(home, monkeypatch):
    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-kill",
                "command": "long build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
            }
        ],
    )
    seen = {}

    class _Registry:
        def get(self, session_id):
            return object() if session_id == "sess-kill" else None

        def kill_process(self, session_id, *, source, consume_output):
            seen.update(
                session_id=session_id, source=source, consume_output=consume_output
            )
            return {"status": "killed"}

    class _Module:
        process_registry = _Registry()

    real_module = _module
    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _Module() if name == "terminal_backends.process_registry" else real_module(name),
    )

    result = cancel_work("terminal:sess-kill")

    assert result["status"] == "cancelled"
    assert seen["session_id"] == "sess-kill"
    # A cancel is not the agent reading its output: consuming here would
    # suppress the completion notification the agent is waiting on.
    assert seen["consume_output"] is False


def _live_registry_session(status: str) -> list[dict]:
    """One registry row for ``sess-live``, shaped as ``list_sessions`` emits it."""
    return [
        {
            "session_id": "sess-live",
            "command": "npm run dev",
            "pid": os.getpid(),
            "started_at": "2026-08-03T10:00:00",
            "uptime_seconds": 30,
            "status": status,
            "output_preview": "",
        }
    ]


@pytest.mark.parametrize("live_status", ["running", "exited"])
def test_the_registry_exited_word_is_the_one_the_live_registry_writes(
    home, monkeypatch, live_status
):
    """``REGISTRY_EXITED`` pinned by what the surface DOES with the registry's word.

    ``terminal_backends.process_registry.ProcessRegistry.list_sessions`` writes the literal
    ``"exited" if s.exited else "running"``; the test feeds that literal, not the
    constant, so a re-spelt constant stops matching the registry. POSITIVE
    CONTROL: the same durable row with the registry saying ``running`` survives.
    KILLING MUTATION: ``REGISTRY_EXITED = "finished"`` — the exited arm keeps the
    row and records no drop.
    """

    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-live",
                "command": "npm run dev",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
            }
        ],
    )

    class _Registry:
        def list_sessions(self):
            return _live_registry_session(live_status)

    class _Module:
        process_registry = _Registry()

    real_module = _module
    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _Module() if name == "terminal_backends.process_registry" else real_module(name),
    )
    accountant = ProjectionAccountant("running_work")

    rows = _rows_of_kind(build_running_work(accountant), KIND_TERMINAL)

    if live_status == "running":
        assert [row["work_id"] for row in rows] == ["terminal:sess-live"]
        assert "process_exited" not in accountant.summary()["reasons"]
    else:
        assert rows == []
        assert accountant.summary()["reasons"]["process_exited"] == 1


def test_the_kill_not_found_word_is_the_one_the_kill_seam_answers(home, monkeypatch):
    """``KILL_NOT_FOUND`` pinned against the kill seam's OWN answer.

    The registry below answers with ``terminal_backends.process_registry._not_found`` — the
    function ``kill_process`` returns for a session it does not hold — so the
    word is the upstream's, not a copy. POSITIVE CONTROL: the sibling
    ``test_cancel_routes_terminal_work_through_the_registry_kill_seam`` answers
    ``killed`` through the same fixture and reports ``cancelled``. KILLING
    MUTATION: ``KILL_NOT_FOUND = "missing"`` — a not-found kill reports
    ``cancelled``.
    """

    from terminal_backends.process_registry import _not_found

    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-kill",
                "command": "long build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
            }
        ],
    )

    class _Registry:
        def get(self, session_id):
            return object() if session_id == "sess-kill" else None

        def kill_process(self, session_id, *, source, consume_output):
            return _not_found(session_id)

    class _Module:
        process_registry = _Registry()

    real_module = _module
    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _Module() if name == "terminal_backends.process_registry" else real_module(name),
    )

    result = cancel_work("terminal:sess-kill")

    assert result["status"] == "error"
    assert result["code"] == "not_found"
    assert result["result"] == "not_found"


def test_cancelling_work_owned_by_another_process_says_so(home, monkeypatch):
    """A durable-visible row this process cannot kill is `cancel_unavailable`.

    Falling through to `kill_process` on a registry that never spawned it
    returns `not_found`, which would tell an operator "no such work" about work
    their own HUD is listing as running.
    """

    _write_checkpoint(
        home,
        [
            {
                "session_id": "sess-elsewhere",
                "command": "long build",
                "pid": os.getpid(),
                "pid_scope": "host",
                "host_start_time": _self_start_time(),
                "started_at": 1_700_000_000.0,
            }
        ],
    )

    class _EmptyRegistry:
        def get(self, session_id):
            return None

        def kill_process(self, *_args, **_kwargs):
            raise AssertionError("must not reach the kill seam for foreign work")

    class _Module:
        process_registry = _EmptyRegistry()

    real_module = _module
    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _Module() if name == "terminal_backends.process_registry" else real_module(name),
    )

    result = cancel_work("terminal:sess-elsewhere")

    assert result["status"] == "error"
    assert result["code"] == "cancel_unavailable"
    assert result["detail"] == "not_in_process"
    assert result["owning_lane"] == "serve"


def test_cancelling_a_delegation_this_process_does_not_hold_says_so(home, monkeypatch):
    _seed_delegation_db(
        home,
        [
            (
                "del-elsewhere",
                "origin",
                "parent",
                "running",
                1_700_000_000.0,
                os.getpid(),
                _self_start_time(),
                "{}",
            )
        ],
    )

    class _Module:
        @staticmethod
        def list_async_delegations():
            return []

        @staticmethod
        def interrupt_delegation(*_args, **_kwargs):
            raise AssertionError("must not reach the interrupt seam")

    real_module = _module
    _patch_bound(
        monkeypatch,
        "_module",
        lambda name: _Module if name == "agent.subagents.background" else real_module(name),
    )

    result = cancel_work("delegation:del-elsewhere")

    assert result["code"] == "cancel_unavailable"
    assert result["detail"] == "not_in_process"


def test_stopping_one_delegation_leaves_its_siblings_running(home, monkeypatch):
    """RT-STOP-ONE-DELEGATION-STOPS-SIBLINGS: Stop on a helper's row stops that helper only."""
    from unittest.mock import MagicMock

    from agent.subagents import background as async_delegation

    _seed_delegation_db(
        home,
        [
            (delegation_id, "origin", "parent", "running", 1_700_000_000.0, os.getpid(), _self_start_time(), "{}")
            for delegation_id in ("del-stop-me", "del-sibling")
        ],
    )
    stops = {delegation_id: MagicMock() for delegation_id in ("del-stop-me", "del-sibling")}
    async_delegation._reset_for_tests()
    with async_delegation._records_lock:
        for delegation_id, stop in stops.items():
            async_delegation._records[delegation_id] = {
                "delegation_id": delegation_id, "status": "running", "parent_session_id": "parent",
                "session_key": "", "origin_ui_session_id": "", "interrupt_fn": stop,
            }
    try:
        result = cancel_work("delegation:del-stop-me", reason="operator_cancel")

        assert (result["status"], result["interrupted"]) == ("cancelled", 1)
        stops["del-stop-me"].assert_called_once()
        stops["del-sibling"].assert_not_called()

        # A helper that already finished is a typed refusal, never a stop of the others.
        with async_delegation._records_lock:
            async_delegation._records["del-stop-me"]["status"] = "completed"
        again = cancel_work("delegation:del-stop-me")
        assert (again["status"], again["code"]) == ("error", "not_found")
        stops["del-sibling"].assert_not_called()
    finally:
        async_delegation._reset_for_tests()


# --------------------------------------------------------------------------
# lane: detached dispatches (WP-H2)
# --------------------------------------------------------------------------


@pytest.fixture
def dispatch_home(tmp_path, monkeypatch):
    """A real background-work home the dispatch store and the lane BOTH resolve.

    Not a stub: the class of bug this lane can have is the projection reading a
    different directory than the store wrote, and a stubbed resolver cannot
    disagree with anything.
    """

    home = tmp_path / "dispatch-home"
    home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    return home


def _record_dispatch(**overrides):
    from agent_runtime.running_work import mint_dispatch_id, record_dispatch

    payload = {
        "dispatch_id": mint_dispatch_id(),
        "sender_session_id": "persona_chat_personainst_neko_aaaaaaaaaaaa",
        "target_persona": "dev",
        "title": "Run the suite",
        "ask": "Run the full launcher suite and report failures.",
    }
    payload.update(overrides)
    record_dispatch(**payload)
    return payload["dispatch_id"]


def test_the_dispatch_lane_is_declared_on_every_frame(dispatch_home):
    """A lane with a producer MUST report health, even with nothing running.

    "Nothing is running" and "I could not look" are different facts; the sources
    block is the only place a consumer can tell them apart.
    """

    frame = build_running_work()

    assert "dispatch" in RUNNING_WORK_SOURCES
    assert frame["sources"]["dispatch"]["status"] == SOURCE_OK
    assert [row for row in frame["rows"] if row["kind"] == "dispatch"] == []


def test_an_in_flight_dispatch_surfaces_as_a_row(dispatch_home):
    dispatch_id = _record_dispatch()

    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]

    assert len(rows) == 1
    row = rows[0]
    assert row["work_id"] == f"dispatch:{dispatch_id}"
    assert row["status"] == STATUS_RUNNING
    assert row["pid_verified"] is True
    assert row["owner"]["persona_id"] == "dev"
    # The SENDER's root: the thread the answer is owed to.
    assert row["owner"]["session_id"] == "persona_chat_personainst_neko_aaaaaaaaaaaa"
    # Stop routes through ``request_cancel`` (cancel._cancel_dispatch), which
    # answers for every running row, so the HUD offers it (killing mutation:
    # ``cancellable=False`` in DispatchLane.running_row).
    assert row["cancellable"] is True


def test_a_settled_dispatch_stops_being_running_work(dispatch_home):
    from agent_runtime.running_work import STATE_COMPLETED, record_completion

    dispatch_id = _record_dispatch()
    record_completion(dispatch_id, state=STATE_COMPLETED, reply="done")

    # Kept for a while as ENDED work (RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE), never running.
    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]
    assert [(row["status"], row["outcome"], row["cancellable"]) for row in rows] == [("completed", "succeeded", False)]


def test_an_ABANDONED_delivery_stays_visible_with_its_reason(dispatch_home):
    """The worst outcome this lane has must not also be the quietest one.

    Three paths give up on a finished dispatch without ever forging a delivery
    turn — no sender session, an unresolvable sender, and the attempt cap. Each
    means an agent asked for work, the work ran, an answer came back, and the
    answer was then discarded. Before this the only trace was an EventLog row no
    consumer reads: no delivery, no notification, and a HUD that said everything
    was fine.
    """

    from agent_runtime.running_work import (
        STATE_COMPLETED,
        drop_delivery,
        record_completion,
    )

    dispatch_id = _record_dispatch()
    record_completion(dispatch_id, state=STATE_COMPLETED, reply="the answer nobody got")
    drop_delivery(dispatch_id, reason="sender_session_unresolvable")

    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]

    assert len(rows) == 1
    row = rows[0]
    assert row["work_id"] == f"dispatch:{dispatch_id}"
    # `error`, not `unknown`: nothing here is uncertain. The dispatch settled,
    # and its answer will never be delivered.
    assert row["status"] == STATUS_ERROR
    assert "undelivered" in row["label"]
    # The reason is the whole point — "could not be delivered" is useless
    # without "because".
    assert "sender_session_unresolvable" in row["tail_preview"]
    assert row["cancellable"] is False


def _named_instance():
    """A real instance row named the way an operator names it."""

    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import PersonaInstanceStore

    return mint_hidden_copy(store=PersonaInstanceStore(), persona=
        AgentPersona(
            id="neko_supervisor_agent",
            display_name="Neko Mission Lead",
            role="supervisor",
            model=None,
            provider=None,
            api_mode=None,
            system_prompt_path="",
        )
    )


def test_a_dispatch_row_is_labelled_with_the_agents_NAME_not_its_handle(
    dispatch_home,
):
    """The label is the only part of this row an operator reads.

    It named the target by persona id while the agent that owns the row is
    called something else entirely (operator ruling, 2026-08-24). ``persona_id``
    keeps the machine identity — two fields, two audiences, and a display name
    in ``persona_id`` would be a lie a consumer could route on.
    """

    instance = _named_instance()
    _record_dispatch(
        target_persona=instance.persona_id,
        target_instance_id=instance.id,
        title="",
    )

    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]

    assert rows[0]["label"].startswith("Neko Mission Lead: Run the full launcher suite")
    assert rows[0]["owner"]["persona_id"] == "neko_supervisor_agent"
    assert rows[0]["owner"]["persona_instance_id"] == instance.id


def test_an_undelivered_reply_names_the_agent_it_came_from(dispatch_home):
    from agent_runtime.running_work import (
        STATE_COMPLETED,
        drop_delivery,
        record_completion,
    )

    instance = _named_instance()
    dispatch_id = _record_dispatch(
        target_persona=instance.persona_id, target_instance_id=instance.id
    )
    record_completion(dispatch_id, state=STATE_COMPLETED, reply="the answer nobody got")
    drop_delivery(dispatch_id, reason="attempt_cap")

    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]

    assert rows[0]["label"] == "undelivered reply from Neko Mission Lead"


def test_an_unnameable_target_keeps_the_persona_id_label(dispatch_home, monkeypatch):
    """The projection must never raise over a nicety.

    An exception here does not degrade a label — it blanks the whole Activity
    lane, and "I could not look" then reads to the operator as "nothing is
    running".
    """

    from agent_runtime.agents import persona_assignments

    def _unreadable(self, persona_instance_id):
        raise RuntimeError("instance store unreadable")

    monkeypatch.setattr(persona_assignments.PersonaInstanceStore, "get", _unreadable)
    _record_dispatch(target_instance_id="personainst_dev_cccccccccccc", title="")

    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]

    assert rows[0]["label"].startswith("dev: Run the full launcher suite")


def test_a_DELIVERED_dispatch_does_not_linger_on_the_hud(dispatch_home):
    """Only the abandoned ones stay as incidents. A delivered answer is ended work: listed done for the
    retention window (RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE), never as undelivered."""

    from agent_runtime.running_work import (
        STATE_COMPLETED,
        mark_delivered,
        record_completion,
    )

    dispatch_id = _record_dispatch()
    record_completion(dispatch_id, state=STATE_COMPLETED, reply="done")
    mark_delivered(dispatch_id)

    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]
    assert [(row["status"], row["outcome"]) for row in rows] == [("completed", "succeeded")]
    assert "undelivered" not in rows[0]["label"]


def test_a_dispatch_whose_owner_died_is_SHOWN_as_unknown_not_hidden(
    dispatch_home, monkeypatch
):
    """The one lane that reports a dead owner instead of dropping it.

    A dead PID on a terminal or delegation row means the work is over and nobody
    is owed anything. A dead PID on a DISPATCH row means the child process died
    while a sender is still waiting for its answer — so hiding it would make the
    single dispatch most worth looking at the only invisible one, and to an
    operator the disappearance would read as "it finished". It surfaces as
    unknown/unverified until the periodic sweep settles it into a deliverable
    ``unknown`` completion, at which point it leaves the projection because it
    genuinely is not running work any more.
    """

    _record_dispatch()
    monkeypatch.setattr("gateway.status._pid_exists", lambda pid: False)
    accountant = ProjectionAccountant("running_work")

    rows = [row for row in build_running_work(accountant)["rows"] if row["kind"] == "dispatch"]

    assert len(rows) == 1
    assert rows[0]["status"] == STATUS_UNKNOWN
    assert rows[0]["pid_verified"] is False
    assert accountant.summary()["reasons"] == {}
    # Shown AND stoppable: a Stop on it clears it (the next test).
    assert rows[0]["cancellable"] is True


def test_stopping_a_dispatch_whose_process_ended_settles_it_at_once(dispatch_home, monkeypatch):
    """MC-RUNNING-NOW-LISTS-LANE-WORK-WHOSE-PROCESS-HAS-ENDED-AND-CANNOT-STOP-IT.

    A started row no process here supervises, whose child is provably gone, has
    nothing left to stop: the Stop settles it ``unknown`` now (the sweep's own
    settle) and it leaves the next frame, instead of a ``cancel_requested`` that
    waits on a sweep. Killing mutation: drop the ``settle_if_orphaned`` arm in
    ``_request_cancel_elsewhere`` — the answer is ``cancel_requested`` and the
    row stays ``running``.
    """
    import agent_runtime.running_work.dispatch.agent_chat_dispatch
    from agent_runtime.running_work import get_dispatch, set_dispatch_owner

    dispatch_id = _record_dispatch()
    assert set_dispatch_owner(dispatch_id, owner_pid=424242, owner_started_at=None)
    monkeypatch.setattr("gateway.status._pid_exists", lambda pid: False)

    result = cancel_work(f"dispatch:{dispatch_id}", reason="operator_stop")

    assert (result["status"], result["outcome"]) == ("ok", "settled")
    assert "already ended" in result["detail"]
    assert get_dispatch(dispatch_id)["state"] == "unknown"
    # Ended, not running: listed for the retention window with its outcome and no Stop.
    rows = [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"]
    assert [(row["status"], row["outcome"], row["cancellable"]) for row in rows] == [("error", "lost", False)]


def test_stopping_a_live_dispatch_nobody_here_supervises_still_only_requests(dispatch_home, monkeypatch):
    """The settle needs PROOF the process is gone: a live owner keeps the durable request."""
    import agent_runtime.running_work.dispatch.agent_chat_dispatch
    from agent_runtime.running_work import get_dispatch, set_dispatch_owner

    dispatch_id = _record_dispatch()
    assert set_dispatch_owner(dispatch_id, owner_pid=os.getpid(), owner_started_at=None)
    monkeypatch.setattr("gateway.status._pid_exists", lambda pid: True)

    result = cancel_work(f"dispatch:{dispatch_id}", reason="operator_stop")

    assert result["outcome"] == "cancel_requested"
    assert get_dispatch(dispatch_id)["state"] == "running"


def test_the_dispatch_lane_reports_unavailable_when_the_store_cannot_be_read(
    dispatch_home, monkeypatch
):
    monkeypatch.setattr(
        "agent_runtime.running_work.dispatch.dispatch_store.running_dispatches",
        lambda **kw: (_ for _ in ()).throw(RuntimeError("locked")),
    )

    entry = build_running_work()["sources"]["dispatch"]

    assert entry["status"] == SOURCE_UNAVAILABLE
    assert entry["reason"] == "store_unreadable"


def test_cancelling_a_dispatch_nobody_here_supervises_goes_through_the_row(dispatch_home):
    """Recorded is not supervised: no process here holds its child, so the cancel
    is a durable request (D1.07, owner ruling a) — never a kill from here. A row
    that never started is settled by it; a started one answers ``cancel_requested``."""
    import agent_runtime.running_work.dispatch.agent_chat_dispatch  # the lane must be resident for the seam to answer
    from agent_runtime.running_work import get_dispatch, set_dispatch_owner

    queued = _record_dispatch()
    result = cancel_work(f"dispatch:{queued}")
    assert (result["status"], result["outcome"]) == ("ok", "cancelled")
    assert get_dispatch(queued)["state"] == "cancelled"

    started = _record_dispatch()
    assert set_dispatch_owner(started, owner_pid=os.getpid(), owner_started_at=None)
    result = cancel_work(f"dispatch:{started}", reason="operator_stop")
    assert (result["status"], result["outcome"]) == ("ok", "cancel_requested")
    row = get_dispatch(started)
    assert (row["state"], row["cancel_requested"]) == ("running", "operator_stop")


def test_cancelling_a_queued_dispatch_this_process_supervises_settles_it(dispatch_home):
    from agent_runtime.running_work import agent_chat_dispatch as lane
    from agent_runtime.running_work import get_dispatch

    dispatch_id = _record_dispatch()
    lane._mark_supervised(dispatch_id)

    result = cancel_work(f"dispatch:{dispatch_id}", reason="operator_stop")

    assert result["status"] == "ok"
    assert result["outcome"] == "cancelled"
    assert get_dispatch(dispatch_id)["state"] == "cancelled"


# --- owner attribution ------------------------------------------------------
#
# Mission Control's Activity surface GROUPS BY owner. A lane that ships
# `owner: {persona_id: null, persona_instance_id: null}` therefore does not make
# its work late — it makes it permanently invisible, which is what a background
# `delegate_task` was for as long as this projection has existed. The tests
# below pin both halves of the correction: a resolvable owner is named, and an
# unresolvable one is left EMPTY on a row that still ships.


_FIXTURE_INSTANCE = "personainst_owner_test_a1b2c3d4"
_FIXTURE_PERSONA = "owner_test_persona"
_OWNED_ROOT = f"persona_chat_{_FIXTURE_INSTANCE}_0123456789ab"


def _seed_persona_instance(instance_id=_FIXTURE_INSTANCE, persona_id=_FIXTURE_PERSONA):
    """Write one persona instance through the real store."""

    from agent_runtime.install_roots import roots
    from agent_runtime.vocabulary import PersonaInstance, WorkerSessionState
    from agent_runtime.agents import PersonaInstanceStore

    PersonaInstanceStore()._write(
        PersonaInstance(
            id=instance_id,
            persona_id=persona_id,
            role="specialist",
            display_name="Owner Test",
            profile_id=None,
            runtime_root=str(roots.store_root()),
            state=WorkerSessionState.IDLE,
        )
    )


def _delegation_row(delegation_id, session):
    return (
        delegation_id,
        session,
        session,
        "running",
        1_800_000_000.0,
        os.getpid(),
        _self_start_time(),
        json.dumps({"goal": f"goal for {delegation_id}"}),
    )


def test_a_delegation_spawned_in_a_persona_chat_names_its_owning_agent(home):
    """The defect, stated as a contract.

    Without this the row shipped a null owner and Activity — which buckets rows
    by owner — dropped it before rendering. Not late: never.
    """

    _seed_persona_instance()
    _seed_delegation_db(home, [_delegation_row("del-owned", _OWNED_ROOT)])

    (row,) = _rows_of_kind(build_running_work(), KIND_DELEGATION)

    assert row["owner"] == {
        "persona_id": _FIXTURE_PERSONA,
        "persona_instance_id": _FIXTURE_INSTANCE,
        "session_id": _OWNED_ROOT,
    }


def test_an_unresolvable_owner_stays_empty_and_the_row_still_ships(home):
    """Two ways to be ownerless, one answer: blank, and never dropped here.

    Fabricating an owner would be strictly worse than the original bug — an
    operator can read "no owning agent", but cannot un-believe a name — and
    dropping the row producer-side would just move the disappearance upstream of
    the consumer that was told to stop disappearing rows.
    """

    # Deliberately NO persona instance for the second row's chat root: a
    # well-formed session id whose instance the store does not have must not
    # resolve to a half-answer (instance id but no persona).
    _seed_delegation_db(
        home,
        [
            _delegation_row("del-cli", "cli-session-key"),
            _delegation_row(
                "del-orphan", "persona_chat_personainst_absent_ffffffff_0123456789ab"
            ),
        ],
    )

    rows = {row["work_id"]: row for row in _rows_of_kind(build_running_work(), KIND_DELEGATION)}

    assert set(rows) == {"delegation:del-cli", "delegation:del-orphan"}
    for row in rows.values():
        assert row["owner"]["persona_id"] is None
        assert row["owner"]["persona_instance_id"] is None
        assert row["owner"]["session_id"]


def test_a_terminal_process_started_in_a_persona_chat_names_the_same_owner(home):
    """The terminal lane had the identical omission and takes the identical fix."""

    _seed_persona_instance()
    _write_checkpoint(
        home,
        [
            {
                "session_id": "proc-owned",
                "session_key": _OWNED_ROOT,
                "command": "npm run build",
                "pid": os.getpid(),
                "host_start_time": _self_start_time(),
                "started_at": 1_800_000_000.0,
            }
        ],
    )

    (row,) = _rows_of_kind(build_running_work(), KIND_TERMINAL)

    assert row["owner"]["persona_id"] == _FIXTURE_PERSONA
    assert row["owner"]["persona_instance_id"] == _FIXTURE_INSTANCE


def test_the_projection_and_the_delivery_lane_share_one_owner_resolver(monkeypatch):
    """No second answer to "whose work is this".

    Driven by REDIRECTING the shared authority rather than by comparing two
    outputs: if either caller ever grows its own derivation, it keeps answering
    the real value here and this fails. Two independent implementations that
    merely agree today would pass a comparison test forever.
    """

    from agent_runtime.running_work import dispatch_delivery
    from agent_runtime import agents as agents_door

    monkeypatch.setattr(
        agents_door,
        "chat_session_owner_persona",
        lambda session_id: ("redirected_persona", "redirected_instance"),
    )

    assert dispatch_delivery.sender_persona(_OWNED_ROOT) == (
        "redirected_persona",
        "redirected_instance",
    )
    assert _owner_of(_OWNED_ROOT) == (
        "redirected_persona",
        "redirected_instance",
    )


def test_the_owner_lookup_is_memoized_per_build_not_per_process(home, monkeypatch):
    """Siblings from one conversation cost one store read, and none is cached
    across builds — a process-lifetime cache would keep naming a retired
    instance, which is the stale claim this projection exists to prevent."""

    calls: list[str] = []

    def _counted(session_id):
        calls.append(session_id)
        return _FIXTURE_PERSONA, _FIXTURE_INSTANCE

    from agent_runtime import agents as agents_door

    monkeypatch.setattr(agents_door, "chat_session_owner_persona", _counted)
    _seed_delegation_db(
        home,
        [
            _delegation_row("del-a", _OWNED_ROOT),
            _delegation_row("del-b", _OWNED_ROOT),
        ],
    )

    assert len(_rows_of_kind(build_running_work(), KIND_DELEGATION)) == 2
    assert calls == [_OWNED_ROOT]

    build_running_work()

    assert calls == [_OWNED_ROOT, _OWNED_ROOT]


# --- the build lane (build plan §1, §8 — row H4) ------------------------------


def test_a_terminal_build_is_reclassified_in_place_and_counted_once(home):
    """One producer step: the build row REPLACES the terminal row, so counts never double,
    and the replacement is accounted ``reclassified_build`` (by design) with the books
    reconciling — considered minus dropped equals included."""

    from agent_runtime.vocabulary import ProjectionAccountant

    started = _self_start_time()
    _write_checkpoint(home, [
        {"session_id": "sess_build", "command": "flutter build windows --release", "cwd": str(home),
         "pid": os.getpid(), "host_start_time": started, "started_at": time.time() - 30},
        {"session_id": "sess_git", "command": "git status", "cwd": str(home),
         "pid": os.getpid(), "host_start_time": started, "started_at": time.time() - 5},
    ])
    accountant = ProjectionAccountant("running_work")
    payload = build_running_work(accountant)
    by_id = {row["work_id"]: row for row in payload["rows"]}
    assert "terminal:sess_build" not in by_id
    build = by_id["build:agent:sess_build"]
    assert (build["kind"], build["origin_work_id"], build["target"], build["mode"]) == (
        "build", "terminal:sess_build", "windows", "release")
    assert by_id["terminal:sess_git"]["kind"] == "terminal"  # positive control: not a build, untouched
    assert payload["counts"]["total"] == 2
    summary = accountant.summary()
    assert "reclassified_build" in summary["by_design"]
    assert summary["considered"] - summary["dropped"] == summary["included"]


def test_an_announced_build_folds_its_mcp_job_row(home):
    from tests.agent_runtime._build_rows_fixture import new_record, write_record

    started = _self_start_time()
    now = time.time()
    job = {"server": "launcher_qa", "job_id": "qb-1", "status": "running", "pid": os.getpid(),
           "host_start_time": started, "started_at": now - 10, "expires_at": now + 600, "label": "QA build",
           "job_kind": "qa_build", "session_key": ""}
    (home / "mcp_jobs.json").write_text(json.dumps([job]), encoding="utf-8")
    assert [row["work_id"] for row in _rows_of_kind(build_running_work(), "mcp_job")] == ["mcp_job:launcher_qa:qb-1"]
    write_record(home / "builds", new_record(job_id="qb-1", started_at=now - 10, heartbeat_at=now,
                                             writer={"pid": os.getpid(), "host_start_time": started},
                                             mcp_job={"server": "launcher_qa", "job_id": "qb-1"}))
    payload = build_running_work()
    assert _rows_of_kind(payload, "mcp_job") == []
    [build] = _rows_of_kind(payload, "build")
    assert build["work_id"] == "build:announced:qb-1" and build["mcp_job"]["job_id"] == "qb-1"


def test_the_build_source_reports_three_sub_healths_and_the_detect_cost(home):
    source = build_running_work()["sources"]["build"]
    assert source["status"] == "ok" and set(source["sub"]) == {"agent", "announced", "detected"}
    assert {"scan_ms", "processes_examined", "candidates", "budget_ms"} <= set(source["sub"]["detected"])


def test_background_work_homes_walks_head_and_every_profile(tmp_path, monkeypatch):
    """The long-call boot sweep's one authority (RT-LONG-CALL-WAKE-LOST-ON-RESTART): the head home
    first, then every profile home, each once; a profile that cannot resolve is skipped."""

    from hermes_cli import profiles

    from agent_runtime.running_work import background_work_homes

    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(root))
    monkeypatch.delenv("HERMES_HEAD_HOME", raising=False)
    dirs = {"default": root, "alice": root / "profiles" / "alice", "bob": root / "profiles" / "bob"}

    def profile_dir(name):
        if name not in dirs:
            raise ValueError(name)
        return dirs[name]

    monkeypatch.setattr(profiles, "list_profile_names", lambda: ["default", "alice", "broken", "bob"])
    monkeypatch.setattr(profiles, "get_profile_dir", profile_dir)

    assert background_work_homes() == [root, dirs["alice"], dirs["bob"]]



# --- ended agent work stays listed for a while (RT-FU-RUNNING-WORK-KEEPS-ENDED-AGENT-WORK-FOR-A-WHILE) ---
#
# Seen live 2026-11-20 (w1118a-mcact): a stopped terminal, a request that ended and a stopped request each
# left Eternia's Running now on the next frame and never reached Finished, while an ended build did. Review
# w1118a.58 D2: hermes keeps each settled agent row for one retention window (the finished-build window),
# with its outcome and ``finished_at`` and no Stop, then lets it go.


def _past_the_window(monkeypatch):
    """Every ended row is older than the window: the cutoff moves past ``now``."""

    from agent_runtime.running_work import ended

    monkeypatch.setattr(ended, "ENDED_RETENTION_SECONDS", -60)


def _ended_shape(row):
    return (row["status"], row["outcome"], bool(row["finished_at"]), row["cancellable"])


def test_a_settled_turn_stays_listed_with_its_outcome_then_leaves(home, isolate_agent_runtime_root, monkeypatch):
    """KILLING MUTATIONS (run 2026-11-20): ``ChatTurnLane.collect`` skipping the settled records -> no
    row, red; ``mark_ended`` writing ``completed`` for every outcome -> the stopped turn reads done, red;
    ``running_work_turn_rows`` ignoring ``settled_since`` -> the row outlives the window, red."""

    from agent_runtime.chat_turn import persist_mission_chat_turn
    from agent_runtime.chat_turn import stop_mission_chat_turn

    for cmid, final in (("cmid-done", "projected"), ("cmid-stop", "interrupted"), ("cmid-fail", "provider_refused")):
        persist_mission_chat_turn(session_id="chat-sess-e", client_message_id=cmid, turn_id=cmid, elements=None,
                                  state="pending", write_ahead=True,
                                  metadata={"persona_instance_id": "personainst_neko",
                                            "root_chat_session_id": "chat-sess-e"})
        persist_mission_chat_turn(session_id="chat-sess-e", client_message_id=cmid, turn_id=cmid, elements=None,
                                  state="executing")
        if final == "projected":
            persist_mission_chat_turn(session_id="chat-sess-e", client_message_id=cmid, turn_id=cmid,
                                      elements=None, state="native_committed")
        if final == "interrupted":  # an operator Stop's own settle (a journal write cannot reach it)
            stop_mission_chat_turn(session_id="chat-sess-e", client_message_id=cmid, turn_id=cmid)
        else:
            persist_mission_chat_turn(session_id="chat-sess-e", client_message_id=cmid, turn_id=cmid,
                                      elements=None, state=final)

    rows = {row["work_id"]: row for row in _rows_of_kind(build_running_work(), KIND_CHAT_TURN)}

    assert _ended_shape(rows["chat_turn:cmid-done"]) == ("completed", "succeeded", True, False)
    assert _ended_shape(rows["chat_turn:cmid-stop"]) == ("error", "stopped", True, False)
    assert _ended_shape(rows["chat_turn:cmid-fail"]) == ("error", "failed", True, False)
    assert rows["chat_turn:cmid-stop"]["owner"]["persona_instance_id"] == "personainst_neko"
    assert rows["chat_turn:cmid-stop"]["steerable"] is False

    _past_the_window(monkeypatch)
    assert _rows_of_kind(build_running_work(), KIND_CHAT_TURN) == []


def test_an_ended_request_stays_listed_with_how_it_ended_then_leaves(dispatch_home, monkeypatch):
    """KILLING MUTATION (run 2026-11-20): ``DispatchLane.collect`` without ``ended_rows`` -> no row, red."""

    from agent_runtime.running_work import STATE_CANCELLED, STATE_ERROR, record_completion

    stopped = _record_dispatch()
    record_completion(stopped, state=STATE_CANCELLED, reply="")
    failed = _record_dispatch()
    record_completion(failed, state=STATE_ERROR, error="the tool timed out")

    rows = {row["work_id"]: row for row in build_running_work()["rows"] if row["kind"] == "dispatch"}

    assert _ended_shape(rows[f"dispatch:{stopped}"]) == ("error", "stopped", True, False)
    assert _ended_shape(rows[f"dispatch:{failed}"]) == ("error", "failed", True, False)
    assert cancel_work(f"dispatch:{stopped}")["code"] == "already_ended"

    _past_the_window(monkeypatch)
    assert [row for row in build_running_work()["rows"] if row["kind"] == "dispatch"] == []


def test_a_finished_terminal_stays_listed_from_its_receipt_then_leaves(home, monkeypatch):
    """KILLING MUTATION (run 2026-11-20): ``TerminalLane.collect`` without ``ended_rows`` -> no row, red."""

    results = home / "logs" / "process-results"
    results.mkdir(parents=True)
    started = time.time() - 30
    for proc, reason, code in (("proc_killed1", "killed", -9), ("proc_ok1", "exited", 0), ("proc_bad1", "exited", 2)):
        (results / f"{proc}.json").write_text(json.dumps({
            "id": proc, "command": f"run {proc}", "cwd": "/tmp", "task_id": "t", "owner_task_id": "t",
            "session_key": "", "parent_session_id": None, "started_at": started, "exit_code": code,
            "completion_reason": reason, "termination_source": "", "notify_on_complete": False,
            "output": "tail of the output"}), encoding="utf-8")

    rows = {row["work_id"]: row for row in _rows_of_kind(build_running_work(), KIND_TERMINAL)}

    assert _ended_shape(rows["terminal:proc_killed1"]) == ("error", "stopped", True, False)
    assert _ended_shape(rows["terminal:proc_ok1"]) == ("completed", "succeeded", True, False)
    assert _ended_shape(rows["terminal:proc_bad1"]) == ("error", "failed", True, False)
    assert rows["terminal:proc_ok1"]["label"] == "run proc_ok1"

    _past_the_window(monkeypatch)
    assert _rows_of_kind(build_running_work(), KIND_TERMINAL) == []


def test_a_settled_delegation_stays_listed_with_its_outcome(home, monkeypatch):
    """KILLING MUTATION (run 2026-11-20): ``DelegationLane.collect`` without the ended read -> no row, red."""

    conn = sqlite3.connect(home / "state.db")
    conn.execute("""CREATE TABLE async_delegations (delegation_id TEXT PRIMARY KEY, origin_session TEXT NOT NULL
        DEFAULT '', parent_session_id TEXT, state TEXT NOT NULL, dispatched_at REAL NOT NULL, completed_at REAL,
        owner_pid INTEGER, owner_started_at INTEGER, task_json TEXT)""")
    now = time.time()
    conn.execute("INSERT INTO async_delegations VALUES (?,?,?,?,?,?,?,?,?)",
                 ("deleg-1", "s", "s", "interrupted", now - 20, now - 5, 1, 1, json.dumps({"goal": "Index docs"})))
    conn.commit()
    conn.close()

    rows = _rows_of_kind(build_running_work(), KIND_DELEGATION)

    assert [(row["work_id"], row["label"]) for row in rows] == [("delegation:deleg-1", "Index docs")]
    assert _ended_shape(rows[0]) == ("error", "stopped", True, False)
    assert rows[0]["elapsed_seconds"] == 15

    _past_the_window(monkeypatch)
    assert _rows_of_kind(build_running_work(), KIND_DELEGATION) == []


# --- RT-FU-AN-AGENT-REQUESTS-OWN-TURN-NAMES-ITS-REQUEST (review w1118a.58 D3) ---


def test_the_turn_an_agent_runs_for_a_request_names_that_request(home, isolate_agent_runtime_root):
    """Seen live 2026-11-20 (w1118a-mcact): Base asking Neko drew two Neko rows, the request and Neko's turn
    for it, and the header counted two agents. The turn now names its request through the link field a
    tool call already carries to its turn.

    KILLING MUTATION (run 2026-11-20): ``_dispatch_parent`` returning ``{}`` -> no ``parent_work_id``, red.
    """

    from agent_runtime.running_work import dispatch_turn_request_id
    from agent_runtime.chat_turn import persist_mission_chat_turn

    request_turn = dispatch_turn_request_id("dispatch-2b1a0ea3f539")
    for cmid in (request_turn, "cmid-operator"):
        persist_mission_chat_turn(session_id="chat-sess-r", client_message_id=cmid, turn_id=cmid, elements=None,
                                  state="executing", write_ahead=True,
                                  metadata={"root_chat_session_id": "chat-sess-r"})

    rows = {row["work_id"]: row for row in _rows_of_kind(build_running_work(), KIND_CHAT_TURN)}

    assert rows[f"chat_turn:{request_turn}"]["parent_work_id"] == "dispatch:dispatch-2b1a0ea3f539"
    assert "parent_work_id" not in rows["chat_turn:cmid-operator"]
