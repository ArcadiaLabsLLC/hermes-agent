"""On a shared namespace both editions read the OS secure store (row RT-NAMESPACE-SECURE-STORE-SHARED).

Launcher plan EDITION_SWITCH_NAMESPACE_STORE §6 R1, owner ruling Q3 (2026-10-20). The bundled edition
binds the secure store and keeps its sign-in there; without a shared rule the Developer Edition (switch
off) would read no store and be signed out. (The bind no longer moves an older plaintext ``auth.json`` in:
that migration went with the no-legacy ruling, 498c7bf012.) The first bind records
``secure_store: true`` in ``namespace.json`` and every edition honours it. Temp homes and an
in-memory store only — no real OS store, no real home.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_runtime.install_roots import apply_to_config, load_profile
from agent_runtime.secret_files import binding
from hermes_cli.fork_install import desktop_secure_store
from tests.agent_runtime.host_store_fake import FakeHostSecureStore
from agent_runtime.install_roots import namespace_layout as ns
from agent_runtime.install_roots import ensure_manifest

NS = "acct-0123456789abcdef"
SECRET = {"providers": {"nous": {"access_token": "shared-store-token-6c1a"}}}


@pytest.fixture(autouse=True)
def _unbound_after():
    binding.unbind_host_store()
    yield
    binding.unbind_host_store()


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(ns, "long_paths_enabled", lambda: True)
    env = {"HERMES_DEPENDENCY_ROOT": str(tmp_path / ".hermes"), "HERMES_NAMESPACES_DIR": str(tmp_path / "ns"),
           "HERMES_NAMESPACE": NS}
    item = ns.layout(NS, env)
    ensure_manifest(item)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("HERMES_HOME", str(item.home()))
    monkeypatch.setenv("HERMES_SHARED_AUTH_DIR", str(item.root / "shared"))
    item.home().mkdir(parents=True)
    return item.home()


def _edition(home: Path, *, bundled: bool) -> None:
    config = apply_to_config(load_profile("bundled-desktop"), {}) if bundled else {}
    (home / "config.yaml").write_text(json.dumps(config), encoding="utf-8")


def _manifest(home: Path) -> dict:
    return json.loads((home.parents[1] / ns.MANIFEST_NAME).read_text(encoding="utf-8"))


def test_the_developer_edition_reads_the_store_the_bundled_edition_signed_in_to(home: Path):
    store = FakeHostSecureStore()  # one OS store, as DPAPI is one per user
    factory = lambda _blob_dir: store
    _edition(home, bundled=False)
    assert desktop_secure_store.bind_desktop_host_store(store_factory=factory) is None  # nothing set it yet
    _edition(home, bundled=True)
    bundled = desktop_secure_store.bind_desktop_host_store(store_factory=factory)
    assert bundled is not None
    bundled.callbacks.write(bundled.slot(home / "auth.json"), json.dumps(SECRET).encode("utf-8"))  # its sign-in
    assert _manifest(home)[desktop_secure_store.NAMESPACE_FACT] is True
    binding.unbind_host_store()
    _edition(home, bundled=False)  # the Developer Edition: its own switch is off
    developer = desktop_secure_store.bind_desktop_host_store(store_factory=factory)
    assert developer is not None, "the Developer Edition is signed out of a shared namespace"
    assert json.loads(developer.callbacks.read(developer.slot(home / "auth.json"))) == SECRET


def test_the_base_root_has_no_namespace_fact(home: Path, monkeypatch):
    monkeypatch.delenv("HERMES_NAMESPACE")
    _edition(home, bundled=False)
    assert desktop_secure_store.namespace_secure_store() is False
    assert desktop_secure_store.record_namespace_secure_store() is False
