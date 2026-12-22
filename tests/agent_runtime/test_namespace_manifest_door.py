"""The store shape guard behind the install-roots door: an older build refuses a namespace a newer one shaped."""

from __future__ import annotations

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


def test_a_same_or_newer_build_opens_and_records_its_shape(env):
    """MUTATION: drop ``"epoch"`` from ``stamped`` and this reddens."""
    manifest = _manifest(env, 0)

    assert nm.refuse_newer_store(lambda _frame: None, {**env, "HERMES_STORE_EPOCH_CONSENT": "9"}) is None

    assert json.loads(manifest.read_text(encoding="utf-8"))["epoch"] == {"value": nm.STORE_EPOCH}


def test_the_release_receipt_reads_the_shape_version():
    """MUTATION: delete the module's ``__main__`` block and this reddens."""
    run = subprocess.run([sys.executable, "-m", "agent_runtime.install_roots.namespace_manifest"],
                         capture_output=True, text=True, check=True)

    assert json.loads(run.stdout) == {"schema": 1, "store_epoch": nm.STORE_EPOCH}
