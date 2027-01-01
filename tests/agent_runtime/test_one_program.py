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
import uuid
from pathlib import Path

import pytest

from tests.agent_runtime._no_window import no_window
from tests.agent_runtime.session_owner import _Model, in_memory

REPO = Path(__file__).resolve().parents[2]
BASE_KEY, NEKO_KEY, FROM_OUTSIDE = "made-up-base", "made-up-neko", "made-up-outside"
AGENTS = {"base": BASE_KEY, "neko": NEKO_KEY}


_PLACE_THEM = """
import json
from hermes_cli.harness_parts.init_commands import init_harness_store
from tests.agent_runtime.persona_instance_mint import mint_instance
init_harness_store()
print(json.dumps({"base": mint_instance("base").id, "neko": mint_instance("neko_supervisor").id}))  # both shipped
"""


class _Desktop:
    def __init__(self, box: Path):
        self.model, self.root, self.bearers = _Model(), box / "hermes", []
        handler, bearers = self.model.server.RequestHandlerClass, self.bearers

        class Heard(handler):
            def do_POST(self):
                bearers.append(self.headers.get("Authorization"))
                super().do_POST()

        self.model.server.RequestHandlerClass = Heard
        (self.root / "profiles" / "base").mkdir(parents=True)
        (box / "home").mkdir()
        self.env = {
            **os.environ, "HOME": str(box / "home"), "USERPROFILE": str(box / "home"), "LOCALAPPDATA": str(box / "home"),
            "HERMES_HOME": str(self.root / "profiles" / "base"), "HERMES_HEAD_HOME": str(self.root / "profiles" / "base"),
            "HERMES_AGENT_RUNTIME_ROOT": str(self.root / "agent-runtime"), "HERMES_SESSION_OWNER_CHATS": "1",
            "HERMES_LAUNCHER_SPAWNED": "1", "HERMES_DISABLE_LAZY_INSTALLS": "1", "NO_PROXY": "127.0.0.1,localhost",
            "INVOCATION_ID": "a unit that started Eternia", "ANTHROPIC_API_KEY": FROM_OUTSIDE}
        self.seats = self.terminal(_PLACE_THEM, HERMES_HOME=self.env["HERMES_HOME"])
        for name, key in AGENTS.items():
            home = self.root / "profiles" / name
            (home / "config.yaml").write_text(json.dumps({
                "_config_version": 999, "model": {"default": f"{name}-model", "provider": "custom:planted", "context_length": 128000},
                "providers": {"planted": {"api": self.model.base_url, "key_env": "PLANTED_KEY"}},
                "approvals": {"mode": "off"}, "mcp_servers": {},
                # Upstream's gateway copies this one into its surroundings as it loads.
                "auxiliary": {"vision": {"api_key": key}}}), encoding="utf-8")
            (home / ".env").write_text(f"PLANTED_KEY={key}\n{name.upper()}_ONLY_TOKEN={key}\n", encoding="utf-8")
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

    def turn(self, agent, *script):
        """One message to a new chat of *agent*, over the line Eternia dials; what its tools answered."""
        async def sent():
            import websockets
            from hermes_cli.gateway_client import GATEWAY_WS_TICKET_PREFIX

            to = self.ask("runtime.gateway.attach")["result"]
            async with websockets.connect(to["url"], subprotocols=[to["protocol"], GATEWAY_WS_TICKET_PREFIX + to["ticket"]],
                                          max_size=None) as line:
                async def rpc(method, **params):
                    await line.send(json.dumps({"jsonrpc": "2.0", "id": method, "method": method,
                                                "params": {"profile": agent, **params}}))
                    while (said := json.loads(await line.recv())).get("id") != method:
                        pass
                    assert "result" in said, said
                    return said["result"]

                chat = (await rpc("session.create", source="gui", follow_profile_config=True,
                                  request_id=uuid.uuid4().hex))["session_id"]
                await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=chat, persona_instance_id=self.seats[agent],
                          client_scope="a" * 64)
                sent = await rpc("prompt.submit", session_id=chat, text="go", submission_id=uuid.uuid4().hex)
                while (await rpc("prompt.receipt", session_id=chat, admission_id=sent["admission_id"]))["status"] not in (
                        "terminal", "unknown"):
                    await asyncio.sleep(0.1)

        self.model.script[:], self.model.requests[:], self.bearers[:] = [*script, {"text": "done"}], [], []
        asyncio.run(asyncio.wait_for(sent(), 60))
        return "\n".join(dict.fromkeys(map(str, self.model.tool_results())))

    def terminal(self, code, **env):
        """What a program of a terminal in the root gets."""
        env = {**self.env, "HERMES_HOME": str(self.root), **env}
        done = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-3000:]
        return json.loads(done.stdout.splitlines()[-1])


@pytest.fixture(scope="module")
def desktop():
    made = _Desktop(in_memory())
    yield made
    made.process.stdin.close()
    # MUTATION: leave its chats out of the serve's end and the root still names an owner.
    assert made.process.wait(40) == 0 and not (made.root / "gateway.pid").exists()
    made.model.close()


@pytest.mark.timeout(90)
def test_a_terminal_finds_the_one_owner_in_the_root(desktop):
    desktop.frame(lambda frame: frame.get("event") == "ready")
    attached = desktop.ask("runtime.gateway.attach")["result"]
    found = desktop.terminal(
        "import json\nfrom gateway.runtime_ownership import live_runtime_owner\n"
        "from hermes_cli.gateway_runtime import ensure_gateway_runtime\nfrom hermes_constants import get_hermes_home\n"
        "home = get_hermes_home(); found = ensure_gateway_runtime(home, idle_exit=True)\n"
        "print(json.dumps([found.state, found.endpoint.instance_id, found.endpoint.supervisor, live_runtime_owner(home)]))")
    # MUTATION: leave upstream's records in the process's home and the terminal starts an owner of its own.
    assert found == ["ready", attached["endpoint"]["instance_id"], "none", desktop.process.pid]
    assert [path.parent.name for path in desktop.root.rglob("gateway.pid")] == [desktop.root.name]
    assert not (desktop.root / "profiles" / "base" / "gateway_state.json").exists()


@pytest.mark.timeout(90)
@pytest.mark.parametrize("agent", sorted(AGENTS))
def test_an_agent_and_its_programs_get_no_key_of_the_serves_surroundings(desktop, agent):
    """The serve's surroundings hold the keys of the agent whose home it was started in, and what Eternia was started with."""
    own = f"'{agent.upper()}_ONLY_TOKEN={AGENTS[agent][:6]}"
    python = "import os; print('ENV', [f'{k}={v}' for k, v in os.environ.items() if 'made-up' in v])"
    told = desktop.turn(agent, {"tool": "terminal", "args": {"command": f'{sys.executable} -c "{python}"'}},
                        {"tool": "execute_code", "args": {"code": python}})
    # MUTATION: make the root the process's own home and the first agent's keys are everybody's surroundings.
    assert told.count("ENV [") == 2 and own in told, told
    assert told.count("made-u") == 1 and "PLANTED" not in told and "ANTHROPIC" not in told, told
    assert set(desktop.bearers) == {f"Bearer {AGENTS[agent]}"}


@pytest.mark.timeout(90)
def test_a_new_agent_answers_its_first_message(desktop):
    """MUTATION: skip ``_serve_every_profile`` and the chats know the new agent only at their own next look, half a minute on."""
    place = desktop.ask("runtime.workspace.create", name="Team", idempotency_key=uuid.uuid4().hex)["result"]["id"]
    made = desktop.ask("runtime.agent.create", persona_id="base", workspace_id=place, display_name="Mochi", client_scope="a" * 64,
                       install_id=desktop.ask("runtime.agent.directory")["result"]["install_id"],
                       request_id=str(uuid.uuid4()))["result"]
    profile = made["persona_id"].replace("_", "-")
    desktop.seats[profile] = made["persona_instance_id"]
    desktop.turn(profile)
    assert desktop.model.requests and desktop.model.requests[0]["model"] == "base-model"


def test_a_command_is_answered_once_the_chats_run(desktop):
    """As Eternia sends one, and as a terminal hands it to the running serve."""
    desktop.turn("base")
    desktop.process.stdin.write(json.dumps({"id": "told", "argv": ["harness", "gateway", "peers", "list", "--json"]}) + "\n")
    desktop.process.stdin.flush()
    desktop.frame(lambda frame: frame.get("id") == "told" and frame.get("event") == "exit")
    lines = [frame["line"] for frame in desktop.frames if frame.get("id") == "told" and frame.get("event") == "line"]
    assert json.loads("\n".join(lines))["schema_version"] == 1
