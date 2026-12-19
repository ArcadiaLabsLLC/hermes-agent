"""The running-work and work doors as their consumers get them (lane w1127m-hmdoors-work close-out).

Each check names the mutation it was watched red under."""

from __future__ import annotations

import agent_runtime.running_work as running_work
import agent_runtime.work as work
from agent_runtime.vocabulary import reset_all_process_state


def test_both_doors_serve_public_names_only_and_every_name_resolves():
    # MUTATION: put "_source" back on the running-work door's table -> the private-name assert reddens.
    for door in (running_work, work):
        assert not [name for name in door.__all__ if name.startswith("_")]
        for name in door.__all__:
            getattr(door, name)


def test_a_stop_aimed_at_nothing_running_is_refused_not_found(monkeypatch):
    from agent_runtime.running_work.running import stop_restart

    monkeypatch.setattr(stop_restart, "find_work_row", lambda work_id: None)
    # MUTATION: drop target_work_row's `if row is None` -> stop_running raises instead of refusing.
    assert running_work.stop_running("terminal:gone", issued_at="") == {
        "status": "refused", "code": running_work.TARGET_NOT_FOUND, "work_id": "terminal:gone", "started_at": None,
    }


def test_the_process_state_reset_forgets_every_supervised_dispatch():
    from agent_runtime.running_work.dispatch.dispatch_store import supervision

    supervision._mark_supervised("dispatch-a")
    # MUTATION: delete supervision's register_process_state line -> the id survives the reset.
    reset_all_process_state()
    assert supervision.supervised_dispatch_ids() == set()
