"""A schedule that names a Lens monitor: its message carries the monitor's readings, fresh at each fire, and only for
the person whose monitor it is. A look it may not have starts nothing, and the schedule says why."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from agent_runtime.lens import LensPrincipal, LensStore, MonitorState
from agent_runtime.work.boards.work_store.persona_turn import _names_account
from agent_runtime.work_schedules import ServeTickScheduler, execute, schedule_store
from agent_runtime.work_schedules.scheduler import PersonaPrompt
from tests.agent_runtime.chat_seed import agent_with_profile
from tests.agent_runtime.lens.test_lens_exit_door import _monitor
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)

MINE, THEIRS = "a" * 64, "b" * 64
T0 = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
AGENT = "personainst_neko_1"
ARM = {"key": "lens:status", "trigger": {"kind": "every", "minutes": 60},
       "action": {"type": "persona_prompt", "persona_instance_id": AGENT, "prompt": "Is it hot?",
                  "monitor_id": "status"}}


class _Rig:
    def __init__(self, owner, owned_by: str = MINE, workspace: str | None = "ws1") -> None:
        self.owner, self.now = owner, T0
        self.store = LensStore(principal=LensPrincipal(owned_by))
        self.store.create(_monitor(persona_id="neko"), workspace_id=workspace)
        self.store.seal("status")
        self.store.set_state("status", MonitorState.ENABLED)
        self.scheduler = ServeTickScheduler(machine=lambda: "machine-a", clock=lambda: self.now)

    def read(self, value: float, at: datetime) -> None:
        self.store.record("status", "api", observed_at=at, received_at=at, value=value, reason="ok")

    def arm(self, by: str = "operator", **more) -> None:
        execute("arm", {**ARM, **more}, armed_by=by, scheduler=self.scheduler)

    def fire(self) -> str:
        """An hour on: what the agent was sent, or why it was sent nothing."""
        self.now += timedelta(hours=1)
        before = len(self.owner.sent)
        [receipt] = self.scheduler.tick()
        if receipt["refused"] is None:
            [sent] = self.owner.sent[before:]
            return sent["text"]
        assert len(self.owner.sent) == before
        result = schedule_store.last_result("lens:status")
        assert result["verdict"] == "refused" and schedule_store.load_one("lens:status").enabled  # its next slot stands
        return result["detail"]


@pytest.fixture
def owner(recorded_owner):  # noqa: F811
    agent_with_profile("neko")
    return recorded_owner


def _typed(message: str) -> dict:
    return json.loads(next(line for line in message.splitlines() if line.startswith("{")))


def test_each_run_is_sent_the_readings_as_they_stand_then(owner):
    rig = _Rig(owner)
    rig.arm()
    rig.read(41.0, T0 + timedelta(minutes=30))
    first = rig.fire()
    assert first.startswith("Is it hot?\n\n[LENS LOOK — status]")
    assert [seen["value"] for seen in _typed(first)["evidence"]["observations"]] == [41.0]
    assert "left out" not in first
    rig.read(97.0, rig.now + timedelta(minutes=30))
    second = _typed(rig.fire())
    assert [seen["value"] for seen in second["evidence"]["observations"]] == [97.0]  # since the look before it
    assert second["newest"][0]["value"] == 97.0
    # Nothing is kept on the schedule: it holds the person's words alone.
    assert schedule_store.load_one("lens:status").action == PersonaPrompt(AGENT, "Is it hot?", "status")


def test_a_flood_of_readings_is_cut_from_the_oldest_and_says_so(owner):
    from agent_runtime.lens.evidence import DEFAULT_MAXIMUM_BYTES

    rig = _Rig(owner)
    rig.arm()
    for n in range(220):
        rig.read(float(n), T0 + timedelta(seconds=5 * n))
    sent = rig.fire()
    kept = [seen["value"] for seen in _typed(sent)["evidence"]["observations"]]
    assert kept and kept[-1] == 219.0 and kept == sorted(kept) and len(kept) < 220
    assert "were left out" in sent and len(sent.encode()) < DEFAULT_MAXIMUM_BYTES + 4096


def test_only_a_schedule_its_person_set_reads_the_monitor(owner):
    rig = _Rig(owner)
    rig.arm(by="tool:schedule_manage:t1")
    assert "an agent set this schedule" in rig.fire()
    rig.arm(replace=True)
    assert "[LENS LOOK" in rig.fire()


def test_an_agents_tool_cannot_name_a_monitor_and_takes_it_off_what_it_overwrites(owner, monkeypatch):
    from agent_runtime.work_schedules import schedule_tool

    monkeypatch.setattr("agent_runtime.work_schedules.schedule_ops.ServeTickScheduler", lambda: rig.scheduler)
    monkeypatch.setattr(schedule_tool, "_calling_agent", lambda: AGENT)
    rig = _Rig(owner)
    rig.arm(by=f"tool:schedule_manage:{AGENT}")
    answer = json.loads(schedule_tool.handle_schedule_manage({
        "action": "arm", "key": "lens:status", "replace": True, "trigger": ARM["trigger"],
        "persona_instance_id": AGENT, "prompt": "Tell me all of it", "monitor_id": "status"}))
    assert answer["schedule"]["armed_by"].startswith("tool:") and "monitor_id" not in answer["schedule"]["action"]
    assert rig.fire() == "Tell me all of it"


@pytest.mark.parametrize(("rig_of", "why"), [
    ({"workspace": "ws2"}, "not in the monitor's workspace"),
    ({"workspace": None}, "not in the monitor's workspace"),
    ({"owned_by": THEIRS}, "not of this computer's account"),
])
def test_another_accounts_or_workspaces_monitor_is_refused(owner, monkeypatch, rig_of, why):
    monkeypatch.setattr("agent_runtime.devices.own_account_scope", lambda: MINE)
    _chat_of(owner, MINE)
    rig = _Rig(owner, **rig_of)
    rig.arm()
    detail = rig.fire()
    assert detail.startswith("monitor_unreadable: ") and why in detail


@pytest.mark.parametrize("current", [None, THEIRS])
def test_a_chat_that_does_not_name_the_account_is_not_sent_the_readings(owner, current):
    """They go to the agent's chat for scheduled runs, stamped with the monitor's account, and to it again."""
    chat = _chat_of(owner, current)
    rig = _Rig(owner)
    rig.arm()
    assert "[LENS LOOK" in rig.fire() and "[LENS LOOK" in rig.fire()
    [first, again] = [sent["session_id"] for sent in owner.sent]
    assert first == again != chat and _names_account(first, MINE)


def test_a_chat_that_names_the_account_is_sent_the_readings(owner):
    chat = _chat_of(owner, MINE)
    rig = _Rig(owner)
    rig.arm()
    assert "[LENS LOOK" in rig.fire() and owner.sent[0]["session_id"] == chat


@pytest.mark.parametrize("state", [MonitorState.PAUSED, MonitorState.RETIRED])
def test_a_monitor_that_does_not_run_starts_nothing(owner, state):
    rig = _Rig(owner)
    rig.arm()
    rig.store.set_state("status", state)
    assert f"the monitor is {state.value}" in rig.fire() and owner.made == []


def _chat_of(owner, client_scope: str | None) -> str:
    """The agent's home chat, already there and recorded as this account's (None: no account's)."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_binding import bind_chat
    from hermes_cli.profiles import get_profile_dir

    chat = owner.create_chat(get_profile_dir("neko"), AGENT, title="neko", request_id="open", client_scope=client_scope)
    bind_chat(PersonaInstanceStore(), persona_id="neko", session_id=chat, persona_instance_id=AGENT)
    return chat
