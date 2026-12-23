"""The plugin's stream observer is registered only while an agent's turn runs: one registered at load would
make every agent in the process a streaming consumer (upstream's ``_has_stream_consumers``)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.observability import stream_observer
from agent_runtime.observability import stream_observer_armed

NAME = "on_stream_delta"


@pytest.fixture
def hooks(monkeypatch):
    """What ``plugins/eternia-harness`` has registered right now, by hook name, after its real load."""
    import hermes_cli.harness_parts.mission_chat_door_binding as door

    stream_observer.reset_for_tests()
    path = Path(__file__).resolve().parents[2] / "plugins" / "eternia-harness" / "__init__.py"
    spec = importlib.util.spec_from_file_location("_eternia_harness_stream_observer", path)
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    held: dict[str, list] = {}

    class Ctx:
        def register_hook(self, name, callback):
            held.setdefault(name, []).append(callback)
            return SimpleNamespace(dispose=lambda: held[name].remove(callback))

        def __getattr__(self, _name):
            return lambda *a, **k: None

    monkeypatch.setattr(door, "bind_mission_chat_door", lambda: None)
    plugin.register(Ctx())
    yield held
    stream_observer.reset_for_tests()


def test_the_load_registers_none_and_armed_turns_share_one_until_the_last_is_out(hooks):
    assert not [name for name in hooks if name.startswith("on_stream_") and hooks[name]]
    with stream_observer_armed():
        with stream_observer_armed():
            assert len(hooks[NAME]) == 1
        assert len(hooks[NAME]) == 1
    assert hooks[NAME] == []


def test_an_agents_turn_runs_with_the_observer_armed(hooks):
    from agent_runtime.chat_turn.engine.operator_turn_runtime import _run_conversation_with_usage_ledger

    seen = []
    agent = SimpleNamespace(session_id="s1", provider="", model="", base_url="",
                            run_conversation=lambda **_k: seen.append(len(hooks[NAME])) or {})
    _run_conversation_with_usage_ledger(agent, {})
    assert seen == [1] and hooks[NAME] == []
