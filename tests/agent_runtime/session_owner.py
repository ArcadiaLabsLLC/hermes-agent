"""A real session owner in the tests' own process, and an agent whose turns run on it: a sessions-only gateway started
at the install root, a ``prompt.submit`` on the agent profile's authority, the gateway's own turn runner and a real
``AIAgent`` against a loopback OpenAI-compatible model whose replies the test scripts. ``persona_turns`` here is an owner
per test; ``one_owner`` has the one a file shares, for a file with more than one test."""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import json
import os
import shutil
import tempfile
import threading
import time
import types
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


class _Model:
    """Scripted chat-completions endpoint: each request pops one reply (text, a tool call; ``held``: an event it
    waits for; ``sleep``: seconds)."""

    def __init__(self):
        self.script, self.requests, self.asking = [], [], threading.Lock()  # a script may answer by the last request
        self.without_tools = []  # the streamed ones that name no tool: a turn of a chat that has none, a summary
        model = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not body.get("tools") and not body.get("stream"):  # the gateway's side calls (title): not the turn
                    return self._send("application/json", json.dumps({"choices": [{"index": 0, "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "title"}}], "id": "c", "model": "m"}).encode())
                else:
                    step = {"text": "title"}  # a streamed side call (a compression's summary)
                    if body.get("tools"):
                        with model.asking:
                            model.requests.append(body)
                            step = model.script.pop(0) if model.script else {"text": "done"}
                    else:
                        model.without_tools.append(body)
                    if "held" in step:  # until the test has seen what it wants while the answer is awaited
                        step["held"].wait(60)
                    time.sleep(step.get("sleep", 0))
                    if "until" in step:  # an event of the test's
                        step["until"].wait(60)
                    if "status" in step:  # the provider refuses the request
                        return self._send("application/json", json.dumps({"error": {"message": step["text"]}}).encode(),
                                          step["status"])
                    reply, finish = {"role": "assistant", "content": step.get("text", "")}, "stop"
                    if "tool" in step:
                        reply["tool_calls"] = [{"index": 0, "id": f"call_{len(model.requests)}", "type": "function",
                                                "function": {"name": step["tool"], "arguments": json.dumps(step["args"])}}]
                        finish = "tool_calls"
                asked = step.get("prompt_tokens", 10)
                usage = {"prompt_tokens": asked, "completion_tokens": 4, "total_tokens": asked + 4,
                         "completion_tokens_details": {"reasoning_tokens": step.get("thought", 0)}}
                if not body.get("stream"):  # upstream's closing call, when a turn runs out of iterations
                    return self._send("application/json", json.dumps({"id": "c", "model": "m", "usage": usage, "choices": [
                        {"index": 0, "message": reply, "finish_reason": finish}]}).encode())
                chunks = [{"choices": [{"index": 0, "delta": reply, "finish_reason": None}]},
                          {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}], "usage": usage}]
                payload = ("".join("data: " + json.dumps({"id": "c", "object": "chat.completion.chunk", "created": 1,
                                                          "model": "m", **c}) + "\n\n" for c in chunks)
                           + "data: [DONE]\n\n").encode()
                self._send("text/event-stream", payload)

            def _send(self, mime, payload, status=200):
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                with contextlib.suppress(ConnectionError):  # whoever asked was stopped meanwhile
                    self.wfile.write(payload)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def close(self):
        """Refuses from now on: only shut down, it still takes connections, and a late title waits 30 s on one."""
        self.server.shutdown()
        self.server.server_close()

    def tools(self, index=0):
        return {tool["function"]["name"] for tool in self.requests[index].get("tools") or ()}

    def tool_results(self):
        return [m["content"] for body in self.requests for m in body["messages"] if m.get("role") == "tool"]


class _Transport:
    auth_identity = client_identity = skin_home = None
    desktop_local = host_scoped = False
    has_session_authority, skin_etag, live = True, "", True

    def __init__(self):
        self.events = []

    def write(self, frame):
        self.events.append(frame)
        return self.live

    async def write_async(self, frame):
        return self.write(frame)

    def close(self):
        pass


class _Authority:
    """A sessions-only gateway at the install root, on its own loop thread; ``turn`` runs one prompt.submit."""

    running = None  # the owner a file shares (``one_owner``): two in one process are never up at once

    def __init__(self, home):
        if self.running is not None and self.running.thread.is_alive():
            self.running.close()
        self.home, self.loop, self.held, self.ready = home, asyncio.new_event_loop(), {}, threading.Event()
        self.identity = {"user_id": "test"}
        self.thread = threading.Thread(target=self.loop.run_until_complete, args=(self._main(),), daemon=True)
        self.thread.start()
        assert self.ready.wait(90) and "authority" in self.held, self.held.get("error")

    async def _main(self):
        import gateway.run as gateway_run
        import gateway.run_api as run_api
        from gateway.run_bootstrap import start_gateway

        async def no_api(runner, **_):
            run_api._ACTIVE_RUNNER = runner  # as the real listener does: plugin events find their session through it
            return run_api.GatewayAPIHandle("http://127.0.0.1:1", types.SimpleNamespace(should_exit=False, started=True),
                                            asyncio.create_task(asyncio.sleep(3600)), None, None)

        async def no_stop(*_a, **_k):
            run_api._ACTIVE_RUNNER = None

        self.real_api = run_api.start_gateway_api, run_api.stop_gateway_api
        run_api.start_gateway_api, run_api.stop_gateway_api = no_api, no_stop
        self.loop.add_signal_handler = lambda *a, **k: None
        init = gateway_run.GatewayRunner.__init__

        def held_init(runner, *a, **k):
            self.held["runner"] = runner
            init(runner, *a, **k)
            arm = runner.arm_process_watcher  # upstream asks a background command every 5 s whether it ended
            runner.arm_process_watcher = lambda watcher: arm({**watcher, "check_interval": 0.3})

        gateway_run.GatewayRunner.__init__ = held_init
        task = asyncio.ensure_future(start_gateway(sessions_only=True))
        try:
            for _ in range(1200):
                await asyncio.sleep(0.05)
                runner = self.held.get("runner")
                if task.done():
                    self.held["error"] = task.exception() if not task.cancelled() else "cancelled"
                    break
                if (getattr(runner, "session_runtime_descriptor", None) or {}).get("state") == "ready":
                    self.held["authority"] = next(a for a in runner.session_authorities
                                                  if str(a.profile_id) == str(self.home))
                    break
        finally:
            gateway_run.GatewayRunner.__init__ = init
            self.ready.set()
        self.stop = asyncio.Event()
        await self.stop.wait()
        await asyncio.wait_for(self.held["runner"].stop(), 15)

    def close(self):
        import gateway.run_api as run_api

        self.loop.call_soon_threadsafe(self.stop.set)
        self.thread.join(30)
        run_api.start_gateway_api, run_api.stop_gateway_api = self.real_api

    async def client(self, transport=None):
        """``(rpc, transport)``: one more connection to the persona profile's authority."""
        from gateway.session_controls import AuthorityConnection

        authority, transport, calls = self.held["authority"], transport or _Transport(), iter(range(1, 1000))
        connection = AuthorityConnection(authority, transport, {**self.identity, "instance_id": authority.instance_id,
                                                                "profile_id": authority.profile_id,
                                                                "native_bootstrap": True}, operator=True)

        async def rpc(method, *, refused=False, **params):
            reply = await connection.dispatch({"jsonrpc": "2.0", "id": next(calls), "method": method, "params": params})
            assert ("error" in reply) is refused, reply
            return reply.get("result", reply.get("error"))

        return rpc, transport

    async def _turn(self, text, submission_id, session_id, before, submit):
        rpc, transport = await self.client()
        if session_id is None:
            session_id = (await rpc("session.create", request_id=uuid.uuid4().hex, cwd=str(self.home),
                                    source="gui", follow_profile_config=True))["session_id"]
        else:
            session_id = (await rpc("session.resume", session_id=session_id))["session_id"]  # a compressed chat's last part
        if before is not None and asyncio.iscoroutine(prepared := before(session_id)):
            await prepared
        admitted = await rpc("prompt.submit", session_id=session_id, text=text,
                             submission_id=submission_id or uuid.uuid4().hex, **submit)
        for _ in range(1200):
            await asyncio.sleep(0.05)
            receipt = await rpc("prompt.receipt", session_id=session_id, admission_id=admitted["admission_id"])
            if receipt["status"] in ("terminal", "unknown"):
                return types.SimpleNamespace(session_id=session_id, message_id=admitted["admission_id"], outcome=receipt.get("outcome"),
                                             events=[(e.get("params") or {}) for e in transport.events])
        raise AssertionError("the turn did not settle")

    def run(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(60)

    def turn(self, text="hi", *, submission_id=None, session_id=None, before=None, **submit):
        return asyncio.run_coroutine_threadsafe(self._turn(text, submission_id, session_id, before, submit), self.loop).result(90)


def in_memory():
    """A new folder in memory, where there is room, for an owner's install and stores; it goes with this process (an
    owner's threads write to the end). An owner makes its databases statement by statement: two thirds of its start was
    waiting for a disk others write to."""
    memory = Path("/dev/shm")
    roomy = memory.is_dir() and os.access(memory, os.W_OK) and shutil.disk_usage(memory).free > 4 << 30
    if roomy:
        for left in memory.glob("hermes-owner-*"):  # by a run that was killed
            if not Path("/proc", left.name.split("-")[2]).exists():
                shutil.rmtree(left, ignore_errors=True)
    folder = tempfile.mkdtemp(prefix=f"hermes-owner-{os.getpid()}-", dir=memory if roomy else None)
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return Path(folder)


def _install(tmp_path, monkeypatch):
    """An empty install root this process serves."""
    root = tmp_path / "install"
    root.mkdir()
    _environment(monkeypatch, root, tmp_path / "store")
    return root


def _environment(monkeypatch, root, store):
    for key, value in {"HERMES_HOME": root, "HERMES_AGENT_RUNTIME_ROOT": store,
                       "NO_PROXY": "127.0.0.1,localhost", "HERMES_DISABLE_LAZY_INSTALLS": "1",
                       "HERMES_KANBAN_DISPATCH_IN_GATEWAY": "0"}.items():
        monkeypatch.setenv(key, str(value))
    monkeypatch.delenv("HERMES_LAUNCHER_SPAWNED", raising=False)
    _asks_again_at_once(monkeypatch)


def _asks_again_at_once(monkeypatch):
    """A turn whose reply was empty or refused asks the model again without upstream's 5 to 60 s in between; a Stop is
    still heard there."""
    from agent import turn_api_error, turn_empty_response, turn_interrupt_exit

    waits = turn_interrupt_exit.interruptible_backoff_sleep
    for module in (turn_api_error, turn_empty_response, turn_interrupt_exit):
        monkeypatch.setattr(module, "interruptible_backoff_sleep", lambda agent, _seconds, *a, **k: waits(agent, 0, *a, **k))


def _signed_in(model) -> str:
    return (f"model:\n  provider: custom\n  base_url: {model.base_url}\n  default: test-model\n  api_key: k\n"
            "  context_length: 128000\n")


_before_start = []  # what a file's fixture makes before the owner takes the agent in: each called with neko's home


def home_of(persona_id):
    """The home of a persona's profile, whatever this test's profile is named."""
    from hermes_cli.profiles import get_profile_dir

    from agent_runtime.agents import AgentStore

    return get_profile_dir(AgentStore().get(persona_id).hermes_profile)


def _neko(model, more="", profile="neko"):
    """``(home, persona)``: persona ``neko`` with its profile, signed in at ``model``; ``more`` of the profile's config."""
    from hermes_cli.profiles import create_profile, get_profile_dir

    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona

    create_profile(profile, no_alias=True, no_skills=True)
    home = get_profile_dir(profile)
    (home / "config.yaml").write_text(
        # No review of upstream's own (every ten messages or tool rounds): it would take an answer scripted for a turn.
        _signed_in(model) + "agent:\n  reasoning_effort: high\nmemory:\n  nudge_interval: 0\nskills:\n"
        "  creation_nudge_interval: 0\n" + more, encoding="utf-8")
    persona = AgentPersona(id="neko", display_name="Neko", role="agent", hermes_profile=profile)
    AgentStore().save(persona)
    for make in _before_start:
        make(home)
    return home, persona


@pytest.fixture
def persona_turns(monkeypatch, request):
    """``(authority, model, persona)``: persona ``neko`` owns profile ``neko``, served by a real authority of this test's
    own; an indirect parameter is more of the profile's config. ``one_owner`` has the one a file shares."""
    _install(in_memory(), monkeypatch)
    model = _Model()
    home, persona = _neko(model, getattr(request, "param", ""))
    authority = _Authority(home)
    yield authority, model, persona
    authority.close()
    model.close()
