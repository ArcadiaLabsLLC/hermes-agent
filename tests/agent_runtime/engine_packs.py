"""A made-up installed Hermes with engine packs, as Eternia puts it on disk, and this process's door to them."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

from agent_runtime.install_roots import engine_door

COMMIT = "c0ffee" * 6 + "abcd"
BUILD = {"target": "linux-x64", "python_version": "3.14.7"}
PACKS = {"speech": ["speech-tts", "stt-onnx"], "provider-bedrock": ["bedrock"], "provider-vertex": ["vertex"]}


class Engines:
    def __init__(self, root: Path):
        self.root, self.app = root, root / "bundle" / "app"
        self.catalog = {"schema": 1, "hermes_commit": COMMIT, **BUILD, "packs": {}}
        self.app.mkdir(parents=True)
        self.bundled(PACKS)

    def bundled(self, packs: dict) -> None:
        (self.app.parent / "bundle-manifest.json").write_text(
            json.dumps({"schema": 1, "commit": COMMIT, **BUILD, "packs": packs}), encoding="utf-8")

    def install(self, name: str, files: dict[str, str | bytes], attempt: str = "1-ab", *, shipped: bool = True) -> Path:
        """The pack ``name`` holding ``files``, with its lock file; its ``site-packages``. ``shipped``: the catalog of
        this Hermes lists exactly these files."""
        root = self.root / "engines" / f"{name}-{attempt}"
        files = {f"site-packages/{path}": said for path, said in files.items()}
        files["engine-pack.json"] = json.dumps({"schema": 1, "pack": name}, indent=2)
        rows = {}
        for path, said in files.items():
            said = said.encode() if isinstance(said, str) else said
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(said)
            rows[path] = {"size_bytes": len(said), "sha256": hashlib.sha256(said).hexdigest()}
        Path(engine_door.lock_path(str(root))).touch()
        if shipped:
            self.catalog["packs"][name] = {"size_bytes": 7, "files": rows}
        self.ship()
        return root / "site-packages"

    def ship(self) -> None:
        (self.root / "engine-packs.json").write_text(json.dumps(self.catalog), encoding="utf-8")


@pytest.fixture
def engines(tmp_path, monkeypatch):
    """This process belongs to that Hermes and was handed no pack yet."""
    installed = Engines(tmp_path / "hermes")
    monkeypatch.setattr(engine_door, "_APP", str(installed.app))
    monkeypatch.setattr(engine_door, "_packs", {})
    monkeypatch.setattr(engine_door, "_holds", {})
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(sys, "meta_path", list(sys.meta_path))
    monkeypatch.setattr(sys, "path_hooks", list(sys.path_hooks))
    monkeypatch.setenv(engine_door.ENGINE_PACKS_ENV, "")
    before = set(sys.modules)
    yield installed
    for name in set(sys.modules) - before:
        if str(installed.root) in str(getattr(sys.modules[name], "__file__", "")):
            del sys.modules[name]
    for handle in engine_door._holds.values():
        handle.close()


#: Holds a lock file alone, as Eternia does to change or remove an install, until its input ends.
ALONE = """
import os, sys
handle = open(sys.argv[1], "r+b")
try:
    if os.name == "nt":
        import msvcrt; msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl; fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("alone", flush=True)
except OSError:
    print("refused", flush=True)
sys.stdin.read()
"""


def alone(site: Path):
    """``(answer, process)``: whether another program can hold the install of ``site`` alone right now."""
    import subprocess

    from tests.agent_runtime._no_window import no_window

    process = subprocess.Popen([sys.executable, "-I", "-S", "-c", ALONE, engine_door.lock_path(str(site.parent))],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, creationflags=no_window(),
                               env={k: v for k, v in os.environ.items() if k != engine_door.ENGINE_PACKS_ENV})
    return process.stdout.readline().strip(), process


def can_be_changed(site: Path) -> bool:
    answer, process = alone(site)
    process.communicate("")
    return answer == "alone"
