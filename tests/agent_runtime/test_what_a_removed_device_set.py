"""What a paired device set and left behind: its goal and its schedule stop once the device is removed, and a schedule
says why and goes on when a person resumes it. A device that only paired again was not removed.

Security. Each test names the change that reddens it at the rule itself (``MUTATION:`` in ``devices/standing.py`` and
``work_schedules/serve_scheduler.py``).
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from agent_runtime.devices import device_note, noted_device_is_gone
from agent_runtime.devices.removal import remove_account_device, remove_device
from agent_runtime.devices.serve_gateway_auth import device_store_path
from agent_runtime.vocabulary import CALLER_DEVICE, LOCAL_CONSOLE, RpcCaller
from agent_runtime.work_schedules import schedule_store
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.agent_runtime.test_device_removal import _pair
from tests.agent_runtime.test_serve_gateway_lane import _store_root
from tests.agent_runtime.work_store.test_serve_tick_scheduler import PROMPT, _scheduler, sent  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(30)

HOURLY = {"kind": "every", "minutes": 60}


def test_what_a_removed_device_set():
    root = _store_root()
    first, by_code = _pair("acct_phone"), _pair(None)
    note, unnamed = device_note(root, first.device_id), device_note(root, by_code.device_id)
    again = _pair("acct_phone")
    assert again.device_id != first.device_id
    assert not noted_device_is_gone(root, note) and not noted_device_is_gone(root, unnamed)
    path = device_store_path(root)
    kept = path.read_bytes()
    path.write_bytes(b"{ not a store")
    assert not noted_device_is_gone(root, note) and not noted_device_is_gone(root, unnamed)
    path.write_bytes(kept)
    remove_account_device(root, "acct_phone")
    assert noted_device_is_gone(root, note) and not noted_device_is_gone(root, unnamed)
    remove_device(root, by_code.device_id, only="code")
    assert noted_device_is_gone(root, unnamed)


def test_a_goal_goes_on_when_its_device_pairs_again_and_stops_when_it_is_removed():
    from agent_runtime.devices import device_goals

    goal = SimpleNamespace(created_at=1.5, round=0)
    device_goals.note_a_devices_goal(_pair("acct_phone").device_id, goal)
    _pair("acct_phone")
    # MUTATION: note the row's id alone and the goal stops here.
    assert not device_goals._its_device_is_gone(goal)
    remove_account_device(_store_root(), "acct_phone")
    assert device_goals._its_device_is_gone(goal)


def test_a_removed_devices_schedule_pauses(sent, monkeypatch):  # noqa: F811
    from agent_runtime.rpc_methods import schedule
    from agent_runtime.serve_methods import RpcContext

    monkeypatch.setattr(schedule, "on_this_account", lambda context: True)
    phone = RpcCaller(kind=CALLER_DEVICE, device_id=_pair("acct_phone").device_id, device_tier="console")
    arm = {"trigger": HOURLY, "action": schedule_store.action_wire(PROMPT)}

    def ask(caller, op, **params):
        return schedule._schedule_reply(1, op, params, RpcContext(caller=caller))["result"]

    ask(phone, "arm", key="phones", **arm)
    ask(LOCAL_CONSOLE, "arm", key="mine", **arm)
    ask(phone, "arm", key="taken_over", **arm)
    ask(phone, "pause", key="taken_over")
    ask(LOCAL_CONSOLE, "resume", key="taken_over")
    ticker, clock = _scheduler(machine=schedule_store.load_one("mine").owner_machine.__str__)
    _pair("acct_phone")
    ticker.tick(schedule_store.load_one("phones").armed_at)
    assert schedule_store.load_one("phones").enabled, "it only paired again"
    remove_account_device(_store_root(), "acct_phone")

    clock.now = schedule_store.load_one("phones").next_fire + timedelta(minutes=1)
    ticker.tick()
    assert len(sent) == 2, "the schedules of this computer go on"
    listed = {one["key"]: one for one in ask(LOCAL_CONSOLE, "list")["schedules"]}
    assert {key: one["enabled"] for key, one in listed.items()} == {"mine": True, "phones": False, "taken_over": True}
    told = listed["phones"]["last_result"]
    assert (told["verdict"], told["detail"]) == ("paused", "the device that set it was removed")

    resumed = ask(LOCAL_CONSOLE, "resume", key="phones")["schedule"]
    assert resumed["enabled"] and resumed["last_result"] is None and "device" not in resumed
    ticker.tick()
    assert schedule_store.load_one("phones").enabled
