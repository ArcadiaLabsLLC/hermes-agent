"""The messaging door: what upstream's lines and the other features get through ``agent_runtime.messaging``.

Both bundles switch the bridge part (``agent_runtime.messaging.platforms``) off, while upstream's ``hermes gateway``
command, device pairing and the serve's dispatch still import the upstream-gateway names through this door
(RT-PKG-MESSAGING-PLATFORMS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Killing mutations (each watched red):
- point ``explicit_profile_arg`` (or any upstream-gateway name) at a bridge module in ``_LAZY_EXPORTS``, or import the
  bridge part eagerly in the door -> ``test_a_bundle_without_the_bridge_still_gets_the_gateway_names`` red;
- leave a door entry naming a module or attribute that is gone -> ``test_every_door_name_resolves`` red.
"""

from __future__ import annotations

import importlib.abc
import sys

import pytest

import agent_runtime.messaging as door

BRIDGE = "agent_runtime.messaging.platforms"


class _SwitchedOff(importlib.abc.MetaPathFinder):
    """A bundle's view: the bridge part is not shipped."""

    def find_spec(self, name, path=None, target=None):
        if name == BRIDGE or name.startswith(BRIDGE + "."):
            raise ImportError(f"{name} is switched off in this bundle")
        return None


@pytest.fixture
def bundle_without_the_bridge(monkeypatch):
    """The door is imported afresh under the bundle's view; every module is put back afterwards."""
    import agent_runtime

    monkeypatch.setattr(agent_runtime, "messaging", door)
    for name in [n for n in sys.modules if n == door.__name__ or n.startswith(BRIDGE)]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "meta_path", [_SwitchedOff(), *sys.meta_path])


def test_a_bundle_without_the_bridge_still_gets_the_gateway_names(bundle_without_the_bridge):
    from agent_runtime.messaging import (
        ManagedPythonUnavailable,
        answer_queue_status,
        channel_target_refusal,
        clean_bound_instances,
        emit_gateway_home_receipt,
        explicit_profile_arg,
        resolve_managed_python,
    )

    assert explicit_profile_arg(profile="default") == "--profile default"
    assert clean_bound_instances(["a", "a", "b c", "b"]) == ("a", "b")
    assert channel_target_refusal(object(), "runtime.chat.message", {}) is None  # not a channel caller
    assert issubclass(ManagedPythonUnavailable, RuntimeError)
    assert all(callable(f) for f in (answer_queue_status, emit_gateway_home_receipt, resolve_managed_python))
    with pytest.raises(ImportError):
        from agent_runtime.messaging import run_messaging_verb  # noqa: F401  (the bridge's verbs are not shipped)


@pytest.mark.parametrize("name", door.__all__)
def test_every_door_name_resolves(name):
    assert getattr(door, name) is not None
