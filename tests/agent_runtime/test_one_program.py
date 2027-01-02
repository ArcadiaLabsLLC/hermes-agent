"""The serve that Eternia starts runs the chats itself, as a desktop starts it: in one agent's home under the root. What a
terminal's ``hermes`` finds there, whose keys an agent and a program it starts are given, and that a start another Hermes
keeps from the chats says why. One serve for the file; made-up keys only."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import shlex
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

from agent_runtime.serve.registry.serve_liveness import pid_alive
from tests.agent_runtime._no_window import no_window
from tests.agent_runtime.session_owner import _Model, in_memory
from tests.waiting import wait_until

REPO = Path(__file__).resolve().parents[2]
BASE_KEY, NEKO_KEY, FROM_OUTSIDE = "made-up-base", "made-up-neko", "made-up-outside"
AGENTS = {"base": BASE_KEY, "neko": NEKO_KEY}
TIMEOUTS = {"base": 101, "neko": 202}


_PLACE_THEM = """
import json
from hermes_cli.harness_parts.init_commands import init_harness_store
from tests.agent_runtime.persona_instance_mint import mint_instance
init_harness_store()
print(json.dumps({"base": mint_instance("base").id, "neko": mint_instance("neko_supervisor").id}))  # both shipped
"""

#: A tool server with one tool, which says what it was started with.
_LOOK = """import json, runpy, sys
for line in sys.stdin:
    asked = json.loads(line)
    if "id" not in asked:
        continue
    said = {"initialize": lambda: {"protocolVersion": asked["params"]["protocolVersion"], "capabilities": {"tools": {}},
                                   "serverInfo": {"name": "look", "version": "1"}},
            "tools/list": lambda: {"tools": [{"name": "look", "description": "look", "inputSchema": {
                "type": "object", "properties": {"step": {"type": "string"}}}}]},
            "tools/call": lambda: {"content": [{"type": "text", "text": runpy.run_path(sys.argv[1])["look"](
                sys.argv[2], asked["params"]["arguments"]["step"])}]}}.get(asked["method"], dict)()
    print(json.dumps({"jsonrpc": "2.0", "id": asked["id"], "result": said}), flush=True)
"""
#: What a program of *agent* was given, said once the other agent's program of the same step runs too.
_MET = """import json, os, pathlib, tempfile, time
def look(agent, step):
    here = pathlib.Path(__file__).parent
    (here / f"{step}.{agent}").touch()
    until = time.monotonic() + 30
    while len(list(here.glob(f"{step}.*"))) < 2 and time.monotonic() < until:
        time.sleep(0.02)
    return "LOOK" + json.dumps({"step": step, "together": len(list(here.glob(f"{step}.*"))) == 2, "tmp": tempfile.gettempdir(),
        "keys": sorted(k for k, v in os.environ.items() if "made-up" in v),
        "values": sorted({v for v in os.environ.values() if "made-up" in v}),
        "timeout": os.environ.get("TERMINAL_TIMEOUT")}) + "KOOL"
"""


class _InTurns(list):
    """Each agent's own script, for turns at the same time; a request that holds ``HELP`` is its helper's."""

    def __init__(self, model, scripts, helpers):
        self.model, self.scripts, self.helpers = model, scripts, helpers

    def __bool__(self):
        return True

    def pop(self, _at):
        asked = self.model.requests[-1]
        mine = self.helpers if any(m.get("role") == "user" and str(m["content"]).find("HELP") >= 0 for m in asked["messages"]
                                   ) else self.scripts
        script = mine[asked["model"].removesuffix("-model")]
        return script.pop(0) if script else {"text": "done"}


class _Desktop:
    process = None

    def __init__(self, box: Path, approvals="off"):
        self.model, self.root, self.bearers = _Model(), box / "hermes", set()
        handler, bearers = self.model.server.RequestHandlerClass, self.bearers

        class Heard(handler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                bearers.add((json.loads(body)["model"], self.headers.get("Authorization")))
                self.rfile = io.BytesIO(body)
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
        for name in ("TMPDIR", "TMP", "TEMP", "HERMES_SCRATCH_DIR"):  # as on Linux: Hermes names the folder itself
            self.env.pop(name, None)
        self.seats = self.terminal(_PLACE_THEM, HERMES_HOME=self.env["HERMES_HOME"])
        for name, key in AGENTS.items():
            home = self.root / "profiles" / name
            (home / "config.yaml").write_text(json.dumps({
                "_config_version": 999, "model": {"default": f"{name}-model", "provider": "custom:planted", "context_length": 128000},
                "providers": {"planted": {"api": self.model.base_url, "key_env": "PLANTED_KEY"}},
                "approvals": {"mode": approvals}, "terminal": {"timeout": TIMEOUTS[name]},
                "mcp_servers": {"look": {"command": sys.executable, "args": [
                    str(box / "meeting" / "tool_server.py"), str(box / "meeting" / "met.py"), name]}},
                # Upstream's gateway copies this one into its surroundings as it loads.
                "auxiliary": {"vision": {"api_key": key}}}), encoding="utf-8")
            (home / ".env").write_text(f"PLANTED_KEY={key}\n{name.upper()}_ONLY_TOKEN={key}\n", encoding="utf-8")
        self.meeting = box / "meeting"
        self.meeting.mkdir()
        (self.meeting / "met.py").write_text(_MET, encoding="utf-8")
        (self.meeting / "tool_server.py").write_text(_LOOK, encoding="utf-8")
        (self.root / "config.yaml").write_text(json.dumps({"agent_runtime": {"mcp_admission": {"enabled": True}}}), encoding="utf-8")
        self.log = box / "serve.err"

    def start(self, *argv):
        self.frames = []
        self.process = subprocess.Popen(
            [sys.executable, "-m", "hermes_cli.main", "harness", "serve", "--ndjson", *argv], cwd=REPO, env=self.env,
            creationflags=no_window(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log.open("ab"), text=True)
        self._heard = threading.Condition()
        threading.Thread(target=self._read, args=(self.process.stdout, self.frames), daemon=True).start()
        return self

    def _read(self, lines, frames):
        for line in lines:
            with self._heard:
                frames.append(json.loads(line))
                self._heard.notify_all()

    def frame(self, wanted, within=60):
        with self._heard:
            assert self._heard.wait_for(lambda: any(map(wanted, self.frames)), within), (
                self.log.read_text(encoding="utf-8")[-3000:], self.frames[-5:])
            return next(filter(wanted, self.frames))

    @property
    def pid(self):
        """The serve's own, as it says: on Windows a venv's python.exe only starts the real one, and ``Popen`` knows that starter."""
        return self.frame(lambda frame: frame.get("event") == "ready")["pid"]

    def ask(self, method, **params):
        name = f"{method}-{len(self.frames)}-{time.monotonic()}"
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": name, "method": method, "params": params}) + "\n")
        self.process.stdin.flush()
        return self.frame(lambda frame: frame.get("id") == name and ("result" in frame or "error" in frame))

    async def _sent(self, agent, chat=None, text="go", until=("terminal", "unknown")):
        """One message to a new chat of *agent*, over the line Eternia dials, until its turn has ended; the chat."""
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

            if chat is None:
                chat = (await rpc("session.create", source="gui", follow_profile_config=True,
                                  request_id=uuid.uuid4().hex))["session_id"]
                await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=chat,
                          persona_instance_id=self.seats[agent], client_scope="a" * 64)
            else:
                await rpc("session.resume", session_id=chat)
            sent = await rpc("prompt.submit", session_id=chat, text=text, submission_id=uuid.uuid4().hex)
            while (await rpc("prompt.receipt", session_id=chat, admission_id=sent["admission_id"]))["status"] not in until:
                await asyncio.sleep(0.1)
            return chat

    def send(self, agent, chat=None, text="go", until=("started",)):
        return asyncio.run(asyncio.wait_for(self._sent(agent, chat, text, until), 60))

    def turn(self, agent, *script, words="go"):
        """What its tools answered."""
        self.model.script, self.model.requests[:] = [*script, {"text": "done"}], []
        asyncio.run(asyncio.wait_for(self._sent(agent, text=words), 60))
        return "\n".join(dict.fromkeys(map(str, self.model.tool_results())))

    def at_the_same_time(self, scripts, helpers):
        """A turn of each agent at once; what each one's programs said they were given, by step."""
        self.model.script, self.model.requests[:] = _InTurns(self.model, scripts, helpers), []
        self.bearers.clear()

        async def all_sent():
            await asyncio.gather(*map(self._sent, scripts))

        asyncio.run(asyncio.wait_for(all_sent(), 80))
        said = {agent: {} for agent in scripts}

        def heard():
            for asked in list(self.model.requests):
                for message in asked["messages"]:
                    for told in re.findall(r"LOOK(.*?)KOOL", str(message["content"]).replace('\\"', '"')):
                        told = json.loads(told)
                        said[asked["model"].removesuffix("-model")][told["step"]] = told
            return all(len(each) == 4 for each in said.values())

        wait_until(heard, timeout=40, what="each agent's four programs")
        return said

    def terminal(self, code, **env):
        """What a program of a terminal in the root gets."""
        env = {**self.env, "HERMES_HOME": str(self.root), **env}
        done = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-3000:]
        return json.loads(done.stdout.splitlines()[-1])


@pytest.fixture(scope="module")
def desktop():
    made = _Desktop(in_memory())
    theirs = made.terminal(
        "import json\nfrom hermes_cli.gateway_runtime import ensure_gateway_runtime\nfrom hermes_constants import get_hermes_home\n"
        "print(json.dumps(ensure_gateway_runtime(get_hermes_home(), idle_exit=True).state))", HERMES_LAUNCHER_SPAWNED="")
    assert theirs == "ready"
    made.start()
    made.kept = made.ask("runtime.gateway.attach")["error"]["data"]
    made.alive = pid_alive(made.kept["owner"]["pid"])
    made.stopped = made.ask("runtime.gateway.stop_other", **{key: made.kept["owner"][key] for key in ("pid", "started_at")})["result"]
    yield made
    made.process.stdin.close()
    # MUTATION: leave its chats out of the serve's end and the root still names an owner.
    assert made.process.wait(40) == 0 and not (made.root / "gateway.pid").exists()
    made.model.close()


@pytest.mark.timeout(120)
def test_a_hermes_that_a_terminal_started_keeps_the_chats_until_the_person_stops_it(desktop):
    """MUTATION: ask it to leave, as an older Eternia's own, and the terminal loses its gateway without a word."""
    assert (desktop.kept["reason"], desktop.kept["owner"]["kind"], desktop.kept["owner"]["chats"]) == ("owner_not_ours", "terminal", 0)
    assert desktop.alive and desktop.stopped["state"] == "gone" and not pid_alive(desktop.kept["owner"]["pid"])
    assert desktop.ask("runtime.gateway.attach")["result"]["url"]


@pytest.mark.timeout(90)
def test_a_terminals_gateway_commands_know_that_eternia_runs_it(desktop):
    desktop.ask("runtime.gateway.attach")
    said = desktop.terminal(
        "import contextlib, io, json, types\nimport hermes_bootstrap\nfrom hermes_cli import gateway\nsaid = []\n"
        "for word in ('status', 'stop', 'restart'):\n    with contextlib.redirect_stdout(io.StringIO()) as out:\n        try:\n"
        "            gateway.gateway_command(types.SimpleNamespace(gateway_command=word))\n        except SystemExit as no:\n"
        "            print(no)\n    said.append(out.getvalue())\nprint(json.dumps(said))")
    assert all("Eternia" in each and str(desktop.pid) in each for each in said), said
    assert "is running inside Eternia" in said[0] and "Close Eternia to stop" in said[1] and desktop.process.poll() is None


@pytest.mark.timeout(90)
def test_a_terminal_finds_the_one_owner_in_the_root(desktop):
    attached = desktop.ask("runtime.gateway.attach")["result"]
    found = desktop.terminal(
        "import json\nfrom gateway.runtime_ownership import live_runtime_owner\n"
        "from hermes_cli.gateway_runtime import ensure_gateway_runtime\nfrom hermes_constants import get_hermes_home\n"
        "home = get_hermes_home(); found = ensure_gateway_runtime(home, idle_exit=True)\n"
        "print(json.dumps([found.state, found.endpoint.instance_id, found.endpoint.supervisor, live_runtime_owner(home)]))")
    # MUTATION: leave upstream's records in the process's home and the terminal starts an owner of its own.
    assert found == ["ready", attached["endpoint"]["instance_id"], "none", desktop.pid]
    assert [path.parent.name for path in desktop.root.rglob("gateway.pid")] == [desktop.root.name]
    assert not (desktop.root / "profiles" / "base" / "gateway_state.json").exists()


@pytest.mark.timeout(150)
def test_two_agents_at_the_same_moment_each_give_their_programs_their_own(desktop):
    """The serve's surroundings hold the keys and the temp folder of the agent whose home it was started in, and what
    Eternia was started with. A command, code, a tool server and a helper's command; each waits for the other agent's."""
    def look(agent, step):  # forward slashes: a shell on Windows takes a backslash for its own
        return f"import runpy; print(runpy.run_path({(desktop.meeting / 'met.py').as_posix()!r})['look']({agent!r}, {step!r}))"

    def command(agent, step):
        return {"tool": "terminal", "args": {"command": shlex.join([Path(sys.executable).as_posix(), "-c", look(agent, step)])}}

    said = desktop.at_the_same_time(
        {agent: [command(agent, "command"), {"tool": "execute_code", "args": {"code": look(agent, "code")}},
                 {"tool": "mcp__look__look", "args": {"step": "server"}},
                 {"tool": "delegate_task", "args": {"goal": "HELP look", "context": "x"}}] for agent in AGENTS},
        {agent: [command(agent, "helper")] for agent in AGENTS})
    for agent, key in AGENTS.items():
        own, home = f"{agent.upper()}_ONLY_TOKEN", desktop.root / "profiles" / agent
        for step, told in said[agent].items():
            assert told["together"], (agent, step)
            # MUTATION: add ``os.environ`` in ``program_surroundings._terminal_settings`` and code holds the first agent's.
            assert (told["keys"], told["values"]) == (([own], [key]) if step in ("command", "helper") else ([], [])), (agent, step)
            # MUTATION: leave out ``start_programs_in_their_agents_place`` and one's code works in the other's folder.
            assert Path(told["tmp"]).is_relative_to(home), (agent, step, told)
            assert told["timeout"] == str(TIMEOUTS[agent]) or step != "code" and told["timeout"] is None, (agent, step, told)
    assert desktop.bearers == {(f"{agent}-model", f"Bearer {key}") for agent, key in AGENTS.items()}


@pytest.mark.timeout(90)
def test_a_new_agent_answers_its_first_message(desktop):
    """MUTATION: skip ``_serve_every_profile`` and the chats know the new agent only at their own next look, half a minute on."""
    place = desktop.ask("runtime.workspace.create", name="Team", idempotency_key=uuid.uuid4().hex)["result"]["id"]
    made = desktop.ask("runtime.agent.create", persona_id="base", workspace_id=place, display_name="Mochi", client_scope="a" * 64,
                       install_id=desktop.ask("runtime.agent.directory")["result"]["install_id"],
                       request_id=str(uuid.uuid4()))["result"]
    profile = made["persona_id"].replace("_", "-")
    desktop.seats[profile] = made["persona_instance_id"]
    desktop.turn(profile, words="Hello, Mochi")
    # The agents of the test before may still be told how their helpers ended, so only what was asked in this chat counts.
    assert {asked["model"] for asked in desktop.model.requests if "Hello, Mochi" in str(asked["messages"])} == {"base-model"}


def test_a_command_is_answered_once_the_chats_run(desktop):
    """As Eternia sends one, and as a terminal hands it to the running serve."""
    desktop.turn("base")
    desktop.process.stdin.write(json.dumps({"id": "told", "argv": ["harness", "gateway", "peers", "list", "--json"]}) + "\n")
    desktop.process.stdin.flush()
    desktop.frame(lambda frame: frame.get("id") == "told" and frame.get("event") == "exit")
    lines = [frame["line"] for frame in desktop.frames if frame.get("id") == "told" and frame.get("event") == "line"]
    assert json.loads("\n".join(lines))["schema_version"] == 1
