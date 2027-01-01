"""A persona's turn on upstream's session authority runs under the fork's turn policy, and is refused when a rule
cannot hold (``agent_runtime.turn_run.authority_turn``, entered by the seam in ``TurnRunner.run_sync``).

Every case is a REAL authority turn: a sessions-only gateway started in this process at the install root, a
``prompt.submit`` on the persona profile's authority, the gateway's own turn runner and a real ``AIAgent`` against a
loopback OpenAI-compatible model whose replies the test scripts.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import threading
import types

import pytest

from tests.agent_runtime.one_owner import own_owner, persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.session_owner import _Authority, _Model, _Transport, _install, _signed_in

pytestmark = pytest.mark.timeout(90)  # a real gateway starts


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


def _lets_in(persona_id, user_id):
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.install_roots import store_root
    from agent_runtime.messaging import run_messaging_verb
    from agent_runtime.vocabulary import PersonaInstance

    # Made for its bot, so the bot answers as this one and no second copy is placed.
    copy = PersonaInstance(id=f"personainst_{persona_id}_1", persona_id=persona_id, role="agent", display_name="Base",
                           runtime_root=str(store_root()), workspace_id="ws1", spawned_by="bot.telegram")
    PersonaInstanceStore().write(copy)
    bot = {"persona_instance_id": copy.id, "platform": "telegram"}
    for verb, more in (("bot.add", bot), ("switch", {"on": True}), ("person.allow", {**bot, "user_id": user_id})):
        run_messaging_verb(verb, more, account=None)


async def _from_telegram(authority, profile):
    """The answers to one message a stand-in Telegram bot of *profile* takes in, sent by a person who was let in."""
    from gateway.config import Platform, PlatformConfig
    from gateway.platforms.base import BasePlatformAdapter, SendResult
    from gateway.platforms.event import MessageEvent

    sent, runner = [], authority.held["runner"]

    class Adapter(BasePlatformAdapter):
        async def connect(self, *, is_reconnect=False):
            return True

        async def disconnect(self):
            pass

        async def send(self, chat_id, content, reply_to=None, metadata=None):
            sent.append(content)
            return SendResult(success=True, message_id="1")

        async def send_typing(self, chat_id, metadata=None):
            pass

        async def get_chat_info(self, chat_id):
            return {"id": chat_id}

    adapter = Adapter(PlatformConfig(enabled=True, token="stand-in"), Platform.TELEGRAM)
    adapter.gateway_runner = runner
    runner._profile_adapters[profile] = {Platform.TELEGRAM: adapter}
    runner._configure_profile_adapter(adapter, profile, Platform.TELEGRAM)
    source = adapter.build_source(chat_id="7", chat_type="dm", user_id="42")
    await adapter.handle_message(MessageEvent(text="hi", source=source, message_id="1"))
    for _ in range(400):
        if sent and not adapter._active_sessions:
            break
        await asyncio.sleep(0.05)
    return sent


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
        # A messaging app's own chat, which stores no policy, runs on the install's model too.
        # MUTATION: leave ``_fill_an_unstored_chats_model`` out and it is refused: no model is chosen.
        _lets_in("base", "42")
        model.script = [{"text": "from the app"}]
        assert authority.run(_from_telegram(authority, "base"))[-1] == "from the app"
        assert model.requests[-1]["model"] == "other-model"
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


def test_a_message_walks_no_skill_folder(persona_turns, monkeypatch):
    """The folder is walked after the answer instead. An edited, removed or doubled skill is
    ``test_persona_skill_selection``'s."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.install_roots import get_shared_skills_dir
    from agent_runtime.skills import root_registry
    from tests.waiting import wait_until

    authority, model, persona = persona_turns
    walks, walk = [], root_registry._skill_root_signature
    for folder in ("harness-runtime-model", "tides", "sea/winds"):
        manifest = get_shared_skills_dir() / folder / "SKILL.md"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(f"---\nname: {manifest.parent.name}\ndescription: Reads.\n---\nbody\n", encoding="utf-8")
    AgentStore().save(dataclasses.replace(persona, skills=["local/tides", "local/winds"]))
    monkeypatch.setattr(root_registry, "_skill_root_signature", lambda root: (walks.append(len(model.requests)), walk(root))[1])
    chat = authority.turn("hello").session_id
    wait_until(lambda: max(walks, default=0) > 0)
    walks.clear()
    asked = len(model.requests)
    assert authority.turn("again", session_id=chat).outcome == "completed"
    # MUTATION: resolve the turn's pointers without ``for_turn`` and the folder is walked before the request is sent.
    wait_until(lambda: walks)  # the walk after the answer is beside the turn
    assert asked not in walks
    assert "winds" in model.requests[-1]["messages"][0]["content"]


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


@own_owner  # it names the profile
def test_a_turn_no_one_persona_governs_is_refused_before_the_model(persona_turns, monkeypatch, caplog):
    from agent_runtime.agents import AgentStore
    from agent_runtime.turn_requests.run_record import run_record_path
    from agent_runtime.vocabulary import AgentPersona

    authority, model, _persona = persona_turns

    assert authority.turn(submission_id="work:row:9").outcome == "failed"  # a lent run with no record
    AgentStore().save(AgentPersona(id="mimi", display_name="Mimi", role="agent", hermes_profile="neko"))
    shared = authority.turn()  # two personas share the profile
    assert shared.outcome == "failed" and "profile_shared_by_agents" in str(shared.events)
    assert "Mimi and Neko share one profile" in str(shared.events)
    for agent in ("mimi", "neko"):
        AgentStore().save(AgentPersona(id=agent, display_name=agent, role="agent", hermes_profile=None))
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    assert authority.turn().outcome == "failed"  # no persona owns it, under the launcher
    assert model.requests == []
    for refused in ("work:row:9 lent no record", "Mimi and Neko share one profile", "No agent owns this profile"):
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
    from agent_runtime.turn_run import authority_turn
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


@own_owner  # its plugins are the process's
@pytest.mark.parametrize("persona_turns", ["plugins:\n  disabled: [eternia-harness]\n"], indirect=True)
def test_a_persona_turn_is_refused_while_the_harness_plugin_is_off(persona_turns, caplog):
    authority, model, _persona = persona_turns

    assert authority.turn().outcome == "failed"
    assert model.requests == [] and "tool guard is not loaded" in caplog.text


@pytest.mark.parametrize("persona_turns", ["approvals:\n  mode: 'off'\n  timeout: 1\n"], indirect=True)
def test_the_chats_approval_mode_holds_a_dangerous_command_over_the_profiles(persona_turns, tmp_path):
    from agent_runtime.chat_settings import SessionControlStore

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
        if asyncio.iscoroutine(result):
            result = await result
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
        assert turn.outcome == "completed" and page["name"] in model.tools(-1)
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
    assert "Open this chat in Eternia" in model.tool_results()[-1]
    assert not any((e.get("params") or {}).get("type", "").startswith("plugin.eternia-harness.app_function")
                   for e in watcher.events)

    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    page["name"] = call["tool"] = "eternia_show_page"  # no other chat's Eternia offers it, so the next ones stand alone
    session_id, eternia = declared_turn("local")

    # Another Eternia (or the same one, connected again) takes over while a turn runs: the turn goes on with it.
    newer, taken, answer = viewer("garden"), threading.Event(), eternia.answers["launcher.page.open"]

    async def take_over():
        await attach(session_id, newer)
        newer.token = (await newer.rpc("plugin.eternia-harness.app_functions.declare", session_id=session_id))["token"]
        taken.set()

    async def then_leaves(params):
        eternia.token = None  # replaced: its late answer is refused
        await take_over()
        return answer(params)

    eternia.answers["launcher.page.open"] = then_leaves
    model.script = [call, {**call, "until": taken}, {"text": "both"}]
    authority.turn(session_id=session_id)
    first, second = (json.loads(result) for result in model.tool_results()[-2:])
    assert second == {"opened": "garden", "origin": "local"}, (first, second)
    asked, taken_back = ([event["params"]["payload"] for event in eternia.events
                          if (event.get("params") or {}).get("type") == f"plugin.eternia-harness.app_function.{kind}"]
                         for kind in ("request", "withdrawn"))
    opened = [request["id"] for request in asked if request["method"] == "launcher.page.open"]
    assert first["refusal"] == "connection_closed" and taken_back == [{"id": opened[1]}]
    authority.turn(session_id=session_id)  # its list is asked as the next turn starts

    # Eternia declared and listed, then left without a word: the call is refused, typed.
    model.script = [call, {"text": "closed"}]
    authority.turn(session_id=session_id, before=lambda _session_id: setattr(newer, "live", False))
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
