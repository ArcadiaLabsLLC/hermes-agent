from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from agent_runtime.install_roots import (
    resolve_runtime,
    runtime_resolution_scope,
)
from agent_runtime.store import clear_parse_cache


def test_resolve_runtime_env_layer_wins(tmp_path):
    root = tmp_path / "runtime-env"
    home = tmp_path / "home"

    resolution = resolve_runtime({"HERMES_AGENT_RUNTIME_ROOT": str(root), "HERMES_HOME": str(home)})

    assert resolution.store_root == root
    assert resolution.layer == "env"
    assert resolution.trace == (
        f"env HERMES_AGENT_RUNTIME_ROOT won: {root}",
        f"config {home / 'config.yaml'} skipped: env won",
        "default skipped: env won",
    )


def test_resolve_runtime_config_layer_wins(tmp_path):
    home = tmp_path / "home"
    root = tmp_path / "runtime-config"
    home.mkdir()
    (home / "config.yaml").write_text(f"agent_runtime:\n  store_root: '{root}'\n", encoding="utf-8")
    clear_parse_cache()

    resolution = resolve_runtime({"HERMES_HOME": str(home)})

    assert resolution.store_root == root
    assert resolution.layer == "config"
    assert resolution.trace[0] == "env HERMES_AGENT_RUNTIME_ROOT skipped: unset"
    assert resolution.trace[1] == f"config agent_runtime.store_root won: {root}"
    assert resolution.trace[2] == "default skipped: config won"


def test_a_home_the_config_names_that_is_gone_leaves_the_start_in_its_own_place(tmp_path, monkeypatch, caplog):
    from agent_runtime.chats import declared_chat_head_home

    home, gone = tmp_path / "home", tmp_path / "old-run" / "root"
    home.mkdir()
    (home / "config.yaml").write_text(
        f"agent_runtime:\n  store_root: '{gone / 'agent-runtime'}'\n  head_home: '{gone}'\n", encoding="utf-8")
    clear_parse_cache()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.delenv("HERMES_AGENT_RUNTIME_ROOT", raising=False)

    for _ in range(2):
        # MUTATION: let the config's store_root win unasked and this start is empty, in a folder made again.
        assert resolve_runtime().store_root == home / "agent-runtime"
        assert declared_chat_head_home() is None

    assert [record.args for record in caplog.records if "is gone" in record.getMessage()] == [
        ("store_root", str(gone / "agent-runtime")), ("head_home", str(gone))]


def test_resolve_runtime_default_layer_wins(tmp_path):
    home = tmp_path / "home"

    resolution = resolve_runtime({"HERMES_HOME": str(home)})

    assert resolution.store_root == home / "agent-runtime"
    assert resolution.layer == "default"
    assert resolution.trace == (
        "env HERMES_AGENT_RUNTIME_ROOT skipped: unset",
        f"config agent_runtime.store_root skipped: unset ({home / 'config.yaml'})",
        f"default won: {home / 'agent-runtime'}",
    )


def test_runtime_resolution_scope_is_nested_and_environment_sensitive(monkeypatch, tmp_path):
    first = tmp_path / "runtime-a"
    second = tmp_path / "runtime-b"
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(first))

    with runtime_resolution_scope() as outer:
        monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(second))
        assert resolve_runtime() is outer
        assert resolve_runtime({"HERMES_AGENT_RUNTIME_ROOT": str(second)}).store_root == second
        with runtime_resolution_scope() as inner:
            assert inner is outer
            assert resolve_runtime() is outer

    assert resolve_runtime().store_root == second


def test_runtime_resolution_scope_is_thread_local(tmp_path):
    roots = [tmp_path / "thread-a", tmp_path / "thread-b"]

    def resolve_in_scope(root):
        explicit = resolve_runtime({"HERMES_AGENT_RUNTIME_ROOT": str(root)})
        with runtime_resolution_scope(explicit):
            return resolve_runtime().store_root

    with ThreadPoolExecutor(max_workers=2) as pool:
        resolved = list(pool.map(resolve_in_scope, roots))

    assert resolved == roots


def test_a_bound_worker_config_answers_store_root_without_opening_the_file(tmp_path, monkeypatch):
    """A managed worker's frozen config is the only config it reads (FH-W1108C-WAVE-END-REDS:
    a bypass worker's plugin load opened the user's config.yaml through ``store_root``)."""
    from agent import safe_worker_policy

    home, frozen, on_disk = tmp_path / "home", tmp_path / "frozen-root", tmp_path / "file-root"
    home.mkdir()
    (home / "config.yaml").write_text(f"agent_runtime:\n  store_root: '{on_disk}'\n", encoding="utf-8")
    clear_parse_cache()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.delenv("HERMES_AGENT_RUNTIME_ROOT", raising=False)
    monkeypatch.setattr(safe_worker_policy, "worker_config_snapshot",
                        lambda: {"agent_runtime": {"store_root": str(frozen)}})

    resolution = resolve_runtime()

    assert (resolution.layer, resolution.store_root) == ("config", frozen)
    # Positive control: a caller-supplied env resolves that home from its own file.
    assert resolve_runtime({"HERMES_HOME": str(home)}).store_root == on_disk
