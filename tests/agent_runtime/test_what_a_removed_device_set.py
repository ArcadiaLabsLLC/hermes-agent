"""What a paired device set and left behind: its goal stops once the device is removed. A device that only paired again
was not removed.

Security. Each test names the change that reddens it at the rule itself (``MUTATION:`` in ``devices/standing.py``).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.devices import device_note, noted_device_is_gone
from agent_runtime.devices.removal import remove_account_device, remove_device
from agent_runtime.devices.serve_gateway_auth import device_store_path
from tests.agent_runtime.test_device_removal import _pair
from tests.agent_runtime.test_serve_gateway_lane import _store_root

pytestmark = pytest.mark.timeout(30)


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
