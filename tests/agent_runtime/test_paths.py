from pathlib import Path

from agent_runtime.install_roots import paths
from agent_runtime.agents import agents_dir, agent_path
from agent_runtime.store import events_path, incident_path, incidents_dir, lock_dir, run_path, runs_dir


def test_store_root_uses_runtime_override(isolate_agent_runtime_root):
    assert paths.store_root() == Path(isolate_agent_runtime_root)
    assert not hasattr(paths, "goals_dir")
    assert runs_dir() == Path(isolate_agent_runtime_root) / "runs"
    assert agents_dir() == Path(isolate_agent_runtime_root) / "agents"
    assert incidents_dir() == Path(isolate_agent_runtime_root) / "incidents"
    assert events_path() == Path(isolate_agent_runtime_root) / "events.jsonl"
    assert lock_dir() == Path(isolate_agent_runtime_root) / "locks"
    assert paths.snapshot_path() == Path(isolate_agent_runtime_root) / "snapshot.json"


def test_entity_paths_are_sharded_under_store_root(isolate_agent_runtime_root):
    assert not hasattr(paths, "task_path")
    assert not hasattr(paths, "goal_path")
    assert run_path("run_1") == Path(isolate_agent_runtime_root) / "runs" / "run_1.json"
    assert agent_path("pm") == Path(isolate_agent_runtime_root) / "agents" / "pm.json"
    assert incident_path("inc_1") == Path(isolate_agent_runtime_root) / "incidents" / "inc_1.json"
