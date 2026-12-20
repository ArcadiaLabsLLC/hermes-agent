"""A helper's background job keeps running after its turn, and its lead is told so.

RT-FU-A-HELPERS-BACKGROUND-JOB-DIES-WHEN-ITS-TURN-ENDS (seen 2026-11-21 07:21Z: a helper's background
``git bisect`` died with the child Hermes its dispatched turn ran in, about two hours short). A dispatched
turn now runs natively in the serve, so the job stays in the serve's process registry and its completion
comes back to the helper as a turn of its own (read live 2026-11-21, lane w1118a-onepath-hm). The request's
settle names the jobs the turn left running in its reply, so the lead is told.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from agent_runtime.running_work.dispatch.agent_chat_dispatch import local
from tests.agent_runtime.dispatch_turn_stub import StubTurn, bind_stub_turn, replies_on, request_policy, run_queue, the_sender_is

HELPER_ROOT = "persona_chat_personainst_dev_agent_8b319ebf_b48258a95ca8"


@pytest.fixture
def store_home(tmp_path, monkeypatch):
    home = tmp_path / "bg-home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    return home


class _Registry:
    def __init__(self, rows):
        self.rows = rows
        self.asked: list[str | None] = []

    def list_sessions(self, task_id=None, session_key=None, **kw):
        self.asked.append(session_key)
        return list(self.rows)


@pytest.fixture
def registry(monkeypatch):
    import terminal_backends.process_registry as module

    fake = _Registry([
        {"session_id": "proc_bisect", "command": "git bisect run ./check.sh", "status": "running", "uptime_seconds": 0},
        {"session_id": "proc_old", "command": "npm run dev", "status": "running", "uptime_seconds": 9_000},
        {"session_id": "proc_done", "command": "ls", "status": "exited", "uptime_seconds": 1},
    ])
    monkeypatch.setattr(module, "process_registry", fake)
    return fake


def test_only_the_jobs_this_turn_started_and_left_running_are_named(registry):
    """*Killing mutation:* drop the ``uptime_seconds <= age`` test -> the helper's hours-old dev server
    is reported as this turn's job."""

    jobs = local.jobs_left_running({"session_id": HELPER_ROOT}, time.time() - 5)

    assert jobs == [{"session_id": "proc_bisect", "command": "git bisect run ./check.sh"}]
    assert registry.asked == [HELPER_ROOT]
    assert local.jobs_left_running({}, time.time()) == []


def test_the_lead_is_told_the_job_goes_on(store_home, registry, monkeypatch):
    """*Killing mutation:* drop ``background_jobs=`` from ``local.result_of`` -> the reply says nothing."""

    sender_root = "persona_chat_personainst_neko_aaaaaaaaaaaa"
    the_sender_is(monkeypatch, sender_root, ("neko_supervisor", "personainst_neko"))
    bind_stub_turn(monkeypatch, StubTurn({"ok": True, "reply": "Started the bisect.", "session_id": HELPER_ROOT}))
    local.queue_request(
        dispatch_id=local.mint_dispatch_id(), target=SimpleNamespace(persona="dev", instance_id="", default_session=None),
        root=HELPER_ROOT, message="bisect the red test", title=None, max_seconds=5.0, sender_root=sender_root,
        chain=[], parent_turn_id="", notify_operator=False, clarify_token=None,
    )

    run_queue(request_policy(idle=lambda root: root == HELPER_ROOT))

    (reply,) = replies_on(sender_root)
    text = reply.args["message"]
    assert "Still running after their turn ended (1):" in text
    assert "proc_bisect" in text and "keeps running" in text
    assert "npm run dev" not in text
