from pathlib import Path

from agent_runtime.install_roots import roots
from agent_runtime.agents import agents_dir, agent_path
from agent_runtime.store import events_path, lock_dir


def test_store_root_uses_runtime_override(isolate_agent_runtime_root):
    assert roots.store_root() == Path(isolate_agent_runtime_root)
    assert not hasattr(roots, "goals_dir")
    assert agents_dir() == Path(isolate_agent_runtime_root) / "agents"
    assert events_path() == Path(isolate_agent_runtime_root) / "events.jsonl"
    assert lock_dir() == Path(isolate_agent_runtime_root) / "locks"


def test_entity_paths_are_sharded_under_store_root(isolate_agent_runtime_root):
    assert not hasattr(roots, "task_path")
    assert not hasattr(roots, "goal_path")
    assert agent_path("pm") == Path(isolate_agent_runtime_root) / "agents" / "pm.json"
