"""S28 finishes the S21 hollow-seam cut across the CLI boundary.

S21 (``c12e6850d``) removed every status/observe field that had become a
constant by construction, but stopped short of two cuts and said so in its
commit body under ``RETAINED ON PURPOSE``: ``build_status`` kept ``open_tasks``
and ``running_runs``, and ``build_observability`` kept its ``tasks`` /
``proofs`` / ``daemon_status`` parameters. Both were held for the same reason --
the only code still reading them lived in
``hermes_cli/harness_parts/runtime_commands.py``, a module another lane owned at
the time, and dropping the fields without that one-line edit would have broken
``harness status``. The reasoning was pinned in-code at ``status.py:64-71``.
That module is free now, so both halves land together.

What goes is not a cosmetic trim -- each of these is a literal wearing the shape
of a measurement:

* ``tasks`` was a ``[]`` literal in BOTH callers (``status.build_status`` line
  ``tasks = []`` since S8, and ``_cmd_observe``), so ``signals.open_tasks``, the
  repeated-context-request and issue-discovery counters, the three intervention
  families those tasks produced, and the task half of ``_self_heal_signals``
  could only ever report ``0`` / ``[]``.
* ``proofs`` was a ``[]`` literal in both callers and the body only measured its
  length: ``signals.proofs_total`` has read ``0`` since the ``proofs/`` store
  went in S6.
* ``daemon_status`` was ``None`` in both callers. The Mission Daemon was retired
  before this wave (``status.py`` hardcodes ``execution_mode = "manual"``), so
  every ``freshness.daemon_*`` row, the ``stale_daemon`` signal, and the three
  daemon interventions were derived from a ``{"state": "offline"}`` default.

``open_tasks`` / ``running_runs`` on the status payload are the same class: the
task list is a literal, and no production path constructs an ``AgentRun`` or
opens a run. S33 retired ``_attach_repo_baseline`` after ``a54e802cd`` proved it
had had zero callers since S5, leaving ``progress.RunProgressSink`` as the sole
production ``RunStore().update`` caller, so the RUNNING count can never move.

Three ``test_observability.py`` cases went with them (their subject was the
daemon lane, which no longer reaches observability at all).
**They were DELETED, not retargeted** -- this docstring used to list them as
live ids in that file, where none of the three has existed since this wave
(corrected MCF-78, 2026-08-20). Their names were
``test_non_offline_daemon_without_heartbeat_is_critical``,
``test_manual_mode_does_not_page_stale_idle_daemon_status`` and
``test_daemon_mode_treats_offline_daemon_as_critical``; what replaces them is
the removal contract below, not a renamed sibling.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


from hermes_cli.harness_parts.status.read import build_status


# --------------------------------------------------------------------------
# status.py — the last two fields computed over the empty task list
# --------------------------------------------------------------------------


def test_status_drops_the_two_fields_s21_could_not_reach(isolate_agent_runtime_root):
    data = build_status()

    assert "open_tasks" not in data
    assert "running_runs" not in data


def test_status_keeps_the_run_counters_a_reader_can_still_learn_from(isolate_agent_runtime_root):
    """Keep-side pin: only the RUNNING split went.

    ``active_runs`` / ``queued_runs`` / ``waiting_runs`` / ``stale_runs`` read
    the same persisted rows, and a historical row in any of those states is
    still information about the store. This cut is about the two names S21
    named, not about run accounting in general.
    """

    data = build_status()

    for key in ("active_runs", "queued_runs", "waiting_runs", "stale_runs", "open_incidents"):
        assert key in data, f"S28 dropped a live status field: {key}"
