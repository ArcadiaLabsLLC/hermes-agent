"""The store shape guard behind the install-roots door: an older build refuses a namespace a newer one shaped."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.install_roots import namespace_manifest as nm
from agent_runtime.install_roots import namespace_layout as ns
from agent_runtime.namespace_admin import probe_namespace

NS = "stagec-smoke"


@pytest.fixture
def env(tmp_path: Path, monkeypatch) -> dict[str, str]:
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)
    (tmp_path / ".hermes").mkdir()
    return {"HERMES_DEPENDENCY_ROOT": str(tmp_path / ".hermes"), "HERMES_NAMESPACE": NS,
            "HERMES_NAMESPACES_DIR": str(tmp_path / "hermes-namespaces")}


def _manifest(env: dict[str, str], epoch: int) -> Path:
    item = ns.layout(NS, env)
    item.root.mkdir(parents=True)
    item.manifest_path.write_text(json.dumps({"schema": 1, "id": NS, "epoch": {"value": epoch}}), encoding="utf-8")
    return item.manifest_path


def test_an_older_build_refuses_a_newer_namespace_with_the_update_message_and_writes_nothing(env):
    """MUTATION: compare ``stored > STORE_EPOCH + 1`` in ``guard`` and this reddens."""
    manifest = _manifest(env, nm.STORE_EPOCH + 1)
    before, frames = manifest.read_bytes(), []

    assert nm.refuse_newer_store(frames.append, env) == nm.EXIT_REFUSED
    probed = probe_namespace(env, NS)

    assert frames[0]["reason"] == probed["refusal"]["reason"] == "namespace_epoch_newer"
    assert nm.UPDATE_MESSAGE in frames[0]["detail"] and nm.UPDATE_MESSAGE in probed["refusal"]["detail"]
    assert manifest.read_bytes() == before


def test_a_serve_on_a_newer_store_leaves_every_file_as_it_was(env, monkeypatch):
    """The whole verb, its start-time setup included. MUTATIONS: capture the homes before the refusal in
    ``_run_in_scope`` (a chat head appears); drop ``store_is_newer`` from ``_seed_once_per_stores`` (the agent's
    config is filled in)."""
    from agent_runtime.serve_process import serve_loop
    from hermes_cli.harness_parts import start_time_setup
    from hermes_cli.harness_parts.entry import _harness_entry
    from tests.agent_runtime.chat_seed import agent_with_profile

    item = ns.layout(NS, env)
    home = item.root / "profiles" / "base"
    home.mkdir(parents=True)
    for name, value in {**env, "HERMES_HOME": str(home), "HERMES_HEAD_HOME": str(home),
                        "HERMES_AGENT_RUNTIME_ROOT": str(item.root / "agent-runtime")}.items():
        monkeypatch.setenv(name, value)
    config = agent_with_profile("neko")[0] / "config.yaml"
    assert config.is_relative_to(item.root)
    config.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(start_time_setup, "install_harness_globals", lambda: None)
    monkeypatch.setattr(start_time_setup, "_MIGRATED", set())
    item.manifest_path.write_text(json.dumps({"id": NS, "epoch": {"value": nm.STORE_EPOCH + 1}}), encoding="utf-8")

    def files():
        return {path: path.read_bytes() for path in item.root.rglob("*") if path.is_file()}

    before, out = files(), io.StringIO()
    assert _harness_entry(lambda _args: serve_loop(iter(()), out, socket_lane=False))(None) == nm.EXIT_REFUSED

    assert [json.loads(line)["event"] for line in out.getvalue().splitlines()] == ["booting", "namespace_refused"]
    assert files() == before


def test_a_same_or_newer_build_opens_and_records_its_shape(env):
    """MUTATION: drop ``"epoch"`` from ``stamped`` and this reddens."""
    manifest = _manifest(env, 0)

    assert nm.refuse_newer_store(lambda _frame: None, {**env, "HERMES_STORE_EPOCH_CONSENT": "9"}) is None

    assert json.loads(manifest.read_text(encoding="utf-8"))["epoch"] == {"value": 1}, "an older build goes on"
    # MUTATION: stamp the plain shape whatever the stores hold and an older build misreads the notes.
    assert nm.stamped({"secure_store": nm.KEPT_FILES})["epoch"] == {"value": nm.STORE_EPOCH}


def test_the_release_receipt_reads_the_shape_version():
    """MUTATION: delete the module's ``__main__`` block and this reddens."""
    run = subprocess.run([sys.executable, "-m", "agent_runtime.install_roots.namespace_manifest"],
                         capture_output=True, text=True, check=True)

    assert json.loads(run.stdout) == {"schema": 1, "store_epoch": nm.STORE_EPOCH}
