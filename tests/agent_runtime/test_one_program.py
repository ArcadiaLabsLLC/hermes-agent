"""The serve that Eternia starts runs the chats itself, as a desktop starts it: in one agent's home under the root. What a
terminal's ``hermes`` finds there, whose keys an agent and a program it starts are given, and that a start another Hermes
keeps from the chats says why. One serve for the file; made-up keys only."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.agent_runtime._no_window import no_window
from tests.agent_runtime.session_owner import _Model, in_memory

REPO = Path(__file__).resolve().parents[2]
BASE_KEY, NEKO_KEY, FROM_OUTSIDE = "made-up-base", "made-up-neko", "made-up-outside"
AGENTS = {"base": BASE_KEY, "neko": NEKO_KEY}


def _profile(root: Path, name: str, url: str) -> Path:
    home = root / "profiles" / name
    home.mkdir(parents=True)
    (home / "config.yaml").write_text(json.dumps({
        "model": {"default": f"{name}-model", "provider": "custom:planted"},
        "providers": {"planted": {"api": url, "key_env": "PLANTED_KEY"}},
        "approvals": {"mode": "off"}, "agent": {"max_turns": 4}, "mcp_servers": {}}), encoding="utf-8")
    (home / ".env").write_text(f"PLANTED_KEY={AGENTS[name]}\n{name.upper()}_ONLY={AGENTS[name]}\n", encoding="utf-8")
    return home


class _Desktop:
    def __init__(self, box: Path):
        self.model, self.root = _Model(), box / "hermes"
        for name in AGENTS:
            _profile(self.root, name, self.model.base_url)
        (box / "home").mkdir()
        self.env = {
            **os.environ, "HOME": str(box / "home"), "USERPROFILE": str(box / "home"), "LOCALAPPDATA": str(box / "home"),
            "HERMES_HOME": str(self.root / "profiles" / "base"), "HERMES_HEAD_HOME": str(self.root / "profiles" / "base"),
            "HERMES_AGENT_RUNTIME_ROOT": str(self.root / "agent-runtime"), "HERMES_SESSION_OWNER_CHATS": "1",
            "HERMES_LAUNCHER_SPAWNED": "1", "HERMES_DISABLE_LAZY_INSTALLS": "1", "NO_PROXY": "127.0.0.1,localhost",
            "INVOCATION_ID": "a unit that started Eternia", "ANTHROPIC_API_KEY": FROM_OUTSIDE}
        self.frames, self.log = [], box / "serve.err"
        self.process = subprocess.Popen(
            [sys.executable, "-m", "hermes_cli.main", "harness", "serve", "--ndjson"], cwd=REPO, env=self.env,
            creationflags=no_window(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log.open("wb"), text=True)
        self._heard = threading.Condition()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            with self._heard:
                self.frames.append(json.loads(line))
                self._heard.notify_all()

    def frame(self, wanted, within=60):
        with self._heard:
            assert self._heard.wait_for(lambda: any(map(wanted, self.frames)), within), (
                self.log.read_text(encoding="utf-8")[-3000:], self.frames[-5:])
            return next(filter(wanted, self.frames))

    def ask(self, method, **params):
        name = f"{method}-{len(self.frames)}-{time.monotonic()}"
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": name, "method": method, "params": params}) + "\n")
        self.process.stdin.flush()
        return self.frame(lambda frame: frame.get("id") == name and ("result" in frame or "error" in frame))

    def terminal(self, code):
        """What a program of a terminal in the root gets: upstream's own client."""
        env = {**self.env, "HERMES_HOME": str(self.root)}
        done = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-3000:]
        return json.loads(done.stdout.splitlines()[-1])


@pytest.fixture(scope="module")
def desktop():
    made = _Desktop(in_memory())
    yield made
    made.process.stdin.close()
    made.process.wait(40)
    made.model.close()


@pytest.mark.timeout(90)
def test_a_terminal_finds_the_one_owner_in_the_root(desktop):
    desktop.frame(lambda frame: frame.get("event") == "ready")
    attached = desktop.ask("runtime.gateway.attach")["result"]
    found = desktop.terminal(
        "import json\nfrom pathlib import Path\nfrom gateway.status import live_gateway_pid_for_home\n"
        "from hermes_cli.gateway_runtime import ensure_gateway_runtime\nfrom hermes_constants import get_hermes_home\n"
        "home = get_hermes_home(); found = ensure_gateway_runtime(home, idle_exit=True)\n"
        "print(json.dumps([found.state, found.endpoint.instance_id, found.endpoint.supervisor, live_gateway_pid_for_home(home)]))")
    # MUTATION: leave upstream's records in the process's home and the terminal starts an owner of its own.
    assert found == ["ready", attached["endpoint"]["instance_id"], "none", desktop.process.pid]
    assert [path.parent.name for path in desktop.root.rglob("gateway.pid")] == [desktop.root.name]
    assert not (desktop.root / "profiles" / "base" / "gateway_state.json").exists()
