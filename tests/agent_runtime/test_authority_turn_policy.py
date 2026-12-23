"""A persona's turn on upstream's session authority runs under the fork's turn policy, and is refused when a rule
cannot hold (``agent_runtime.chat_turn.authority_turn``, entered by the seam in ``TurnRunner.run_sync``).

Every case is a REAL authority turn: a sessions-only gateway started in this process at the install root, a
``prompt.submit`` on the persona profile's authority, the gateway's own turn runner and a real ``AIAgent`` against a
loopback OpenAI-compatible model whose replies the test scripts.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import threading
import time
import types
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

pytestmark = pytest.mark.timeout(180)  # each test cold-starts a real gateway


class _Model:
    """Scripted chat-completions endpoint: each request pops one reply (text, a tool call; ``held``: an event it
    waits for; ``sleep``: seconds)."""

    def __init__(self):
        self.script, self.requests = [], []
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
                        model.requests.append(body)
                        step = model.script.pop(0) if model.script else {"text": "done"}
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
            return init(runner, *a, **k)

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
                return types.SimpleNamespace(session_id=session_id, outcome=receipt.get("outcome"),
                                             events=[(e.get("params") or {}) for e in transport.events])
        raise AssertionError("the turn did not settle")

    def run(self, coroutine):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(60)

    def turn(self, text="hi", *, submission_id=None, session_id=None, before=None, **submit):
        return asyncio.run_coroutine_threadsafe(self._turn(text, submission_id, session_id, before, submit), self.loop).result(90)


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
def persona_turns(tmp_path, monkeypatch, request):
    """``(authority, model, persona)``: persona ``neko`` owns profile ``neko``, served by a real authority of this test's
    own; an indirect parameter is more of the profile's config. ``one_owner`` has the one a file shares."""
    _install(tmp_path, monkeypatch)
    model = _Model()
    home, persona = _neko(model, getattr(request, "param", ""))
    authority = _Authority(home)
    yield authority, model, persona
    authority.close()
    model.close()


def test_a_persona_turn_runs_under_its_persona_and_profile(persona_turns):
    authority, model, _persona = persona_turns

    first = authority.turn("hello")
    assert first.outcome == "completed"

    assert "Neko" in model.requests[0]["messages"][0]["content"]  # the persona's system prompt, not the gateway's
    assert model.requests[0]["reasoning_effort"] == "high"  # the persona profile's effort reaches the model
    assert authority.turn("again", session_id=first.session_id).outcome == "completed"
    # The provider reads the last turn from its cache only where this one repeats it to the letter.
    # MUTATION: put the chat's ids on native_persistence's message and "hello" is no longer what was sent.
    assert model.requests[1]["messages"][:2] == model.requests[0]["messages"]


def test_a_shipped_agent_that_names_no_model_answers_on_the_installs(tmp_path, monkeypatch):
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import get_profile_dir

    root, model = _install(tmp_path, monkeypatch), _Model()
    provider = f"providers:\n  {{}}:\n    base_url: {model.base_url}\n    api_key: {{}}\n"
    (root / "config.yaml").write_text(_signed_in(model) + provider.format("shared", "install-key"), encoding="utf-8")
    init_harness_store()
    (get_profile_dir("neko") / "config.yaml").write_text(
        _signed_in(model).replace("test-model", "nekos-model") + provider.format("nekos", "nekos-key"), encoding="utf-8")
    home = get_profile_dir("base")
    authority = _Authority(home)

    async def pick(session_id, provider, **refused):
        rpc, _ = await authority.client()
        chat = await rpc("session.resume", session_id=session_id)
        return await rpc("session.mutate", session_id=session_id, request_id=provider, operation="model",
                         expected_revision=chat["revision"], expected_generation=chat["execution_generation"],
                         payload={"model": "picked", "provider": provider}, **refused)

    try:
        first = authority.turn("hello")
        assert (first.outcome, model.requests[0]["model"]) == ("completed", "test-model")
        config = (root / "config.yaml").read_text(encoding="utf-8")
        (root / "config.yaml").write_text(config.replace("test-model", "other-model"), encoding="utf-8")
        assert authority.turn("again", session_id=first.session_id).outcome == "completed"
        assert model.requests[-1]["model"] == "other-model"  # the chat follows a later change, as today
        # Another agent's sign-in is no choice here; the install's is, and its key stays out of the agent's store.
        assert authority.run(pick(first.session_id, "nekos", refused=True))["message"] == "model_resolution_failed"
        authority.run(pick(first.session_id, "shared"))
        assert authority.turn("on the picked one", session_id=first.session_id).outcome == "completed"
        assert model.requests[-1]["model"] == "picked"
        assert not [path for path in home.glob("state.db*") if b"install-key" in path.read_bytes()]
        asked = len(model.requests)

        async def frozen():  # a client that does not ask the chat to follow its agent
            rpc, _ = await authority.client()
            return (await rpc("session.create", request_id="frozen", cwd=str(authority.home), source="gui"))["session_id"]

        refused = authority.turn("hello", session_id=authority.run(frozen()))
        assert "No model is chosen for this chat" in str(refused.events) and len(model.requests) == asked
    finally:
        authority.close()
        model.close()


def test_a_plain_profile_takes_nothing_from_the_install(tmp_path, monkeypatch):
    from agent_runtime.agents import agent_profile_config
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import create_profile, get_profile_dir

    root = _install(tmp_path, monkeypatch)
    (root / "config.yaml").write_text("model: {default: installs}\nproviders: {shared: {api_key: k}}\n", encoding="utf-8")
    init_harness_store()
    create_profile("mine", no_alias=True, no_skills=True)
    monkeypatch.setenv("HERMES_HOME", str(get_profile_dir("base")))  # a terminal's `hermes -p base` owner
    assert agent_profile_config(root / "profiles" / "base", {})["model"] == {"default": "installs"}
    assert agent_profile_config(root / "profiles" / "mine", {}) == {} == agent_profile_config(root, {})


def test_a_read_only_chat_is_offered_and_runs_no_writing_tool(persona_turns, tmp_path):
    from agent_runtime.chat_tools import ChatToolPermissionStore

    authority, model, _persona = persona_turns
    model.script = [{"tool": "write_file", "args": {"path": str(tmp_path / "made.txt"), "content": "x"}},
                    {"tool": "terminal", "args": {"command": f"touch {tmp_path / 'made.txt'}"}}]

    authority.turn(before=lambda sid: ChatToolPermissionStore().set(persona_id="neko", session_id=sid,
                                                                     mode="read_only", reason="test"))

    assert not {"write_file", "terminal", "patch"} & model.tools()
    assert not (tmp_path / "made.txt").exists()


def test_a_persona_turn_past_its_budget_or_wall_fails_and_a_lent_run_keeps_its_folder(persona_turns, tmp_path, caplog,
                                                                                      monkeypatch):
    from agent_runtime.agents import AgentStore
    from agent_runtime.install_roots import roots
    from gateway.run_turn import GatewayTurnMixin

    cut_off, waited = [], GatewayTurnMixin._await_stream_task

    async def noted(stream):
        cut_off.append(not (await asyncio.wait({stream}, timeout=5))[0])  # nobody closed it: upstream ends it then
        await waited(stream)

    monkeypatch.setattr(GatewayTurnMixin, "_await_stream_task", staticmethod(noted))

    authority, model, persona = persona_turns
    records = roots.store_root() / "run_records"
    records.mkdir(parents=True)

    def lend(submission_id, **record):
        path = records / (hashlib.sha256(submission_id.encode()).hexdigest() + ".json")
        path.write_text(json.dumps({"submission_id": submission_id, **record}), encoding="utf-8")
        return path

    AgentStore().save(dataclasses.replace(persona, max_api_calls=1))  # the post-run budget: one API call
    model.script = [{"text": "I look first.", "tool": "read_file", "args": {"path": str(tmp_path / "none.txt")}},
                    {"text": "read it"}]
    failed = authority.turn()
    assert failed.outcome == "failed" and "I look first." in json.dumps(failed.events, default=str)
    AgentStore().save(persona)
    walled = lend("work:row:1", max_wall_seconds=2)
    model.script = [{"sleep": 5, "text": "late"}]
    assert authority.turn(submission_id="work:row:1").outcome == "failed"
    assert not walled.exists()  # read once
    (tmp_path / "wd").mkdir()
    (tmp_path / "wd" / "marker.txt").write_text("in the lent folder", encoding="utf-8")
    lend("work:row:2", workdir=str(tmp_path / "wd"))
    model.script = [{"tool": "read_file", "args": {"path": "marker.txt"}}]
    assert authority.turn(submission_id="work:row:2").outcome == "completed"
    assert "in the lent folder" in model.tool_results()[-1]
    assert cut_off and not any(cut_off)
    assert "api_calls=2/1" in caplog.text and "wall_seconds=2" in caplog.text


def test_the_token_limit_is_one_turns_not_the_whole_chats(persona_turns, caplog):
    """Ten tokens in and four out a request here: five turns of a chat pass a limit no one of them does."""
    from agent_runtime.agents import AgentStore

    authority, model, persona = persona_turns
    AgentStore().save(dataclasses.replace(persona, max_total_tokens=40))
    chat = None
    for number in range(5):
        turn = authority.turn(f"message {number}", session_id=chat)
        chat = turn.session_id
        assert turn.outcome == "completed", caplog.text[-3000:]
    model.script = [{"tool": "read_file", "args": {"path": "/none"}, "prompt_tokens": 30}, {"text": "over"}]
    turn = authority.turn("a long one", session_id=chat)
    assert turn.outcome == "failed" and "total_tokens=48/40" in caplog.text
    assert "went past a limit set for its agent" in json.dumps(turn.events, default=str)
    assert authority.turn("and on", session_id=chat).outcome == "completed"


def test_a_turn_no_one_persona_governs_is_refused_before_the_model(persona_turns, monkeypatch, caplog):
    from agent_runtime.agents import AgentStore
    from agent_runtime.chat_turn.engine.run_record import run_record_path
    from agent_runtime.vocabulary import AgentPersona

    authority, model, _persona = persona_turns

    assert authority.turn(submission_id="work:row:9").outcome == "failed"  # a lent run with no record
    AgentStore().save(AgentPersona(id="mimi", display_name="Mimi", role="agent", hermes_profile="neko"))
    assert authority.turn().outcome == "failed"  # two personas share the profile
    for agent in ("mimi", "neko"):
        AgentStore().save(AgentPersona(id=agent, display_name=agent, role="agent", hermes_profile=None))
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    assert authority.turn().outcome == "failed"  # no persona owns it, under the launcher
    assert model.requests == []
    for refused in ("work:row:9 lent no record", "mimi, neko share this profile", "No agent owns this profile"):
        assert refused in caplog.text
    monkeypatch.delenv("HERMES_LAUNCHER_SPAWNED")
    lent = run_record_path("work:row:10")
    lent.parent.mkdir(parents=True, exist_ok=True)
    lent.write_text("{}", encoding="utf-8")
    refused = authority.turn(submission_id="work:row:10")  # nor a Work run or schedule's, whoever started the owner
    assert refused.outcome == "failed" and "No agent owns this profile" in str(refused.events)
    assert model.requests == [] and not lent.exists()
    assert authority.turn().outcome == "completed"  # plain hermes outside the launcher is unaffected


def test_a_plain_profiles_turn_needs_no_session_owner(tmp_path, monkeypatch):
    """A gateway without one: a person's own profile runs, an agent's profile and any turn under the launcher do not."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.chat_turn import authority_turn
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.profiles import create_profile, get_profile_dir

    _install(tmp_path, monkeypatch)
    create_profile("neko", no_alias=True, no_skills=True)
    monkeypatch.setenv("HERMES_HOME", str(get_profile_dir("neko")))

    def ran():
        ctx = types.SimpleNamespace(persist_user_display_metadata=None, user_config={}, session_id="s", message="hi",
                                    inbound_message_id=None)
        with authority_turn(types.SimpleNamespace(_ctx=ctx, _runner=types.SimpleNamespace(), _approval_owner=None)):
            return True

    assert ran()
    with monkeypatch.context() as launcher:
        launcher.setenv("HERMES_LAUNCHER_SPAWNED", "1")
        with pytest.raises(Exception, match="No agent owns this profile"):
            ran()
    AgentStore().save(AgentPersona(id="neko", display_name="Neko", role="agent", hermes_profile="neko"))
    with pytest.raises(AttributeError):  # its agent's rules are read off the chat's store
        ran()


def test_a_chat_nobody_stamped_runs_no_turn_under_the_launcher(persona_turns, monkeypatch):
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    seat = mint_instance(persona).id

    refused = authority.turn()
    assert refused.outcome == "failed" and model.requests == []
    assert "chat_without_owner" in str(refused.events) and "records no agent or account" in str(refused.events)

    async def stamp(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=seat,
                  client_scope=None)

    assert authority.turn(before=stamp).outcome == "completed"


@pytest.mark.parametrize("persona_turns", ["plugins:\n  disabled: [eternia-harness]\n"], indirect=True)
def test_a_persona_turn_is_refused_while_the_harness_plugin_is_off(persona_turns, caplog):
    authority, model, _persona = persona_turns

    assert authority.turn().outcome == "failed"
    assert model.requests == [] and "tool guard is not loaded" in caplog.text


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: 'off'\n  timeout: 1\n"], indirect=True)
def test_the_chats_approval_mode_holds_a_dangerous_command_over_the_profiles(persona_turns, tmp_path):
    from agent_runtime.chats import SessionControlStore

    authority, model, _persona = persona_turns
    (tmp_path / "victim").mkdir()
    model.script = [{"tool": "terminal", "args": {"command": f"rm -rf {tmp_path / 'victim'}"}}]

    turn = authority.turn(before=lambda sid: SessionControlStore().update(sid, "approval_mode", "manual"))

    assert any(e.get("type") == "approval.request" for e in turn.events)  # asked, none answered: refused
    assert (tmp_path / "victim").is_dir()


class _Eternia(_Transport):
    """A viewer that answers each app-function request with ``answers[method](params)``, as its token allows."""

    def __init__(self, answers, token=None):
        super().__init__()
        self.answers, self.token, self.rpc, self.refusals, self.loop = answers, token, None, [], None

    def write(self, frame):
        params = frame.get("params") or {}
        if self.live and params.get("type") == "plugin.eternia-harness.app_function.request":
            asyncio.run_coroutine_threadsafe(self._answer(params["session_id"], params["payload"]), self.loop)
        return super().write(frame)

    async def _answer(self, session_id, request):
        result = self.answers[request["method"]](request["params"])
        reply = await self.rpc("plugin.eternia-harness.app_functions.answer", refused=self.token is None,
                               session_id=session_id, token=self.token or "guess",
                               frame={"jsonrpc": "2.0", "id": request["id"], "result": result})
        if self.token is None:
            self.refusals.append(reply)


def test_an_app_function_reaches_only_the_eternia_that_declared_it(persona_turns, caplog):
    from gateway.owner_identity import host_owner_subject

    authority, model, _persona = persona_turns
    page = {"name": "eternia_open_page", "method": "launcher.page.open", "description": "Open a page in Eternia.",
            "parameters": {"type": "object", "properties": {"page": {"type": "string"}}}, "reach": "pairedDevice",
            "always_loaded": True}
    call = {"tool": "eternia_open_page", "args": {"page": "library"}}

    def viewer(opened, token=None):
        return _Eternia({"launcher.app_functions.list": lambda _params: {"tools": [page]},
                         "launcher.page.open": lambda params: {"opened": opened, **params["_meta"]}}, token)

    async def attach(session_id, *viewers):
        for each in viewers:
            each.rpc, each.loop = (await authority.client(each))[0], asyncio.get_running_loop()
            await each.rpc("session.resume", session_id=session_id)

    def declared_turn(origin):
        eternia, intruder = viewer("library"), viewer("forged")

        async def declare(session_id):
            await attach(session_id, intruder, eternia)  # the intruder is asked, and answers, first
            eternia.token = (await eternia.rpc("plugin.eternia-harness.app_functions.declare",
                                               session_id=session_id))["token"]

        model.script = [call, {"text": "opened"}]
        turn = authority.turn(before=declare)
        assert turn.outcome == "completed" and "eternia_open_page" in model.tools(-1)
        assert intruder.refusals and "not its declared answerer" in caplog.text
        assert json.loads(model.tool_results()[-1]) == {"opened": "library", "origin": origin}
        return turn.session_id, eternia

    declared_turn("paired_device")  # any author but the machine's owner

    # A chat nobody declared for, while another's list is held: nothing is offered, run or asked of its viewer.
    watcher = viewer("forged")
    model.script = [{"tool": "tool_call", "args": {"name": "eternia_open_page", "arguments": {"page": "library"}}},
                    {"text": "none"}]
    assert authority.turn(before=lambda session_id: attach(session_id, watcher)).outcome == "completed"
    assert "eternia_open_page" not in model.tools(-1)
    assert "not available in this session" in model.tool_results()[-1]
    assert not any((e.get("params") or {}).get("type", "").startswith("plugin.eternia-harness.app_function")
                   for e in watcher.events)

    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    session_id, eternia = declared_turn("local")

    # Eternia declared and listed, then left without a word: the call is refused, typed.
    model.script = [call, {"text": "closed"}]
    authority.turn(session_id=session_id, before=lambda _session_id: setattr(eternia, "live", False))
    assert json.loads(model.tool_results()[-1])["refusal"] == "no_launcher"


def test_a_seeded_personas_question_waits_for_the_person_and_an_unattended_turns_does_not(persona_turns):
    """Owner 2026-12-22 (Q3). KILLING MUTATION: drop ``agent.clarify_timeout`` from
    ``persona_seed_defaults.seed_writes`` (the card then carries ``timeout_s: 90``)."""
    from agent_runtime.agents import seed_all_persona_profiles
    from agent_runtime.install_roots import roots

    authority, model, persona = persona_turns
    seed_all_persona_profiles([persona])
    ask = {"tool": "clarify", "args": {"questions": [{"question": "Which colour?"}]}}
    cards, replies = [], []

    async def answer(session_id):
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=session_id)

        async def reply():
            while not (prompts := (await rpc("session.resume", session_id=session_id))["prompts"]):
                await asyncio.sleep(0.05)
            cards.append(prompts[0])
            await rpc("clarify.respond", session_id=session_id, prompt_id=prompts[0]["prompt_id"],
                      execution_generation=prompts[0]["execution_generation"], answer="green")

        replies.append(asyncio.ensure_future(reply()))

    model.script = [ask, {"text": "ok"}]
    assert authority.turn(before=answer).outcome == "completed"
    assert cards[-1]["kind"] == "clarify" and not cards[-1].get("timeout_s")
    assert "green" in model.tool_results()[-1]

    record = roots.store_root() / "run_records" / (hashlib.sha256(b"work:row:1").hexdigest() + ".json")
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"submission_id": "work:row:1", "unattended": True}), encoding="utf-8")
    model.script = [ask, {"text": "ok"}]
    turn = authority.turn(submission_id="work:row:1")
    assert turn.outcome == "completed" and "routed" in model.tool_results()[-1]
    assert not any(e.get("type") == "clarify.request" for e in turn.events)
