"""A chat's own Chrome: started by the person at this computer, reached by that chat's own turns and by nothing they
start, never named in what anybody reads, and closed with its chat. Real turns on a real session owner; the browser is a
program that does what one does at its start (a port of its own, written to its folder)."""

from __future__ import annotations

import json
import os
import sys
from types import SimpleNamespace

import psutil
import pytest

from agent_runtime.chat_tools import chat_chrome
from agent_runtime.store import owner_runs_here
from agent_runtime.vocabulary import LOCAL_CONSOLE, UNKNOWN_CALLER
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner
from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script
from tests.agent_runtime.test_authority_branch_from_here import _branch
from tests.agent_runtime.test_authority_chat_verbs import chat, MINE, OTHER
from tests.agent_runtime.test_authority_turn_requester import _mutate, _owner
from tests.agent_runtime.test_discussion_authority_members import mimi, OWNER, table
from tests.agent_runtime.test_operator_session_inspection import inspect
from tests.agent_runtime.test_paired_account_reads import _paired

pytestmark = pytest.mark.timeout(180)  # a real gateway start and its turns

CHROME = """#!{python}
import os, sys, time, uuid
folder = next(a for a in sys.argv if a.startswith("--user-data-dir=")).split("=", 1)[1]
if os.path.exists({broken!r}): sys.exit(3)
with open(folder + "/DevToolsActivePort.new", "w") as f:
    f.write(str(20000 + os.getpid() % 40000) + "\\n/devtools/browser/" + str(uuid.uuid4()) + "\\n")
os.rename(folder + "/DevToolsActivePort.new", folder + "/DevToolsActivePort")
time.sleep(300)
"""


@pytest.fixture
def chrome(tmp_path, monkeypatch, persona_turns):
    """The path of the installed browser; a file ``broken`` beside it keeps it from starting."""
    program = tmp_path / "chrome"
    program.write_text(CHROME.format(python=sys.executable, broken=str(tmp_path / "broken")), encoding="utf-8")
    program.chmod(0o755)
    monkeypatch.setattr("hermes_cli.browser_connect.get_chrome_debug_candidates", lambda _system: [str(program)])
    monkeypatch.setattr(chat_chrome, "has_the_browser_program", lambda: True)
    monkeypatch.setattr("tools.browser_use_cli.browser_exec_available", lambda: True)
    monkeypatch.setattr("tools.browser_use_cli._find_cli", lambda: ["harness"])
    monkeypatch.setattr("hermes_cli.browser_runtime.chromium_executable", lambda *, allow_override=True: None)
    monkeypatch.setattr(chat_chrome, "_LOOK_EVERY_SECONDS", 0.2)
    authority = persona_turns[0]
    here = (authority.held["runner"], authority.loop)
    owner_runs_here(SimpleNamespace(phone_account_scope=None, running=lambda: here, start=lambda: here))
    yield program
    from browser.launcher import stop_all_browsers

    stop_all_browsers()


@pytest.fixture
def page_tool(monkeypatch):
    """``read_file`` asks for the address as a page tool does: ``[(who asks, the address, the harness's folder)]``."""
    from agent.delegation_context import is_delegated_child_context
    from agent_runtime.vocabulary import current_turn_origin
    from browser import session_cdp
    from tools import browser_use_cli
    from tools.skill_provenance import get_current_write_origin
    from tools.registry import registry

    asked = []

    def ask(args, **_call):
        env = {"BH_HOME": "/h"}
        browser_use_cli.namespace_harness_dirs(env, "home")
        origin = get_current_write_origin()
        who = "helper" if is_delegated_child_context() else origin if origin != "assistant_tool" else \
            current_turn_origin()["chat_session_id"]
        asked.append((who, session_cdp.get_cdp_override_raw(), env["BH_TMP_DIR"]))
        return json.dumps({"said": f"cannot reach {asked[-1][1]}"})

    monkeypatch.setattr(registry.get_entry("read_file"), "handler", ask)
    return asked


def _who(asked):
    return {each[0] for each in asked}


def _press(target, connect=True, caller=None):
    return inspect("chrome.connect", {**target, "client_scope": MINE, "connect": connect}, caller)


def _connected(target):
    answer = _press(target)
    assert "result" in answer, answer
    told = answer["result"]["chrome"]
    assert (told["state"], told["code"]) == ("connected", None), told
    return chat_chrome._CHROMES.of_chat[target["session_id"]]


def _listed(target, caller=None):
    """The chat's tools as its page reads them."""
    from agent_runtime.serve_methods import serve_rpc

    answer = serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "1", "method": "runtime.persona.instance.detail", "params": {
            "instance_id": target["persona_instance_id"], "session_id": target["session_id"], "client_scope": MINE}},
        context=serve_rpc.RpcContext(caller=caller or LOCAL_CONSOLE))
    surface = answer["result"]["turn_tool_context"]["tool_surface"]
    # MUTATION: leave ``browser_exec`` out of ``_hold_page_tools`` and one chat's Chrome makes it ready in another.
    assert ("browser_exec" in surface["unavailable"]) is ("browser_cdp" in surface["unavailable"])
    return surface["chrome"], "browser_cdp" not in surface["unavailable"], json.dumps(answer)


def _asks(model, *who):
    model.script = [*({"tool": "read_file", "args": {"path": name}} for name in who), {"text": "ok"}]


def test_nothing_a_connected_chats_turn_starts_reaches_its_chrome(persona_turns, chat, chrome, page_tool, caplog):
    """The chat's own turn does. Its helper, a review of it, a side question, another chat of the agent (here its own
    branch) and a turn after the Chrome is gone do not."""
    from agent_runtime.vocabulary import current_persona_turn_agent
    from tools.registry import registry

    authority, model, _persona = persona_turns
    authority.identity = _owner()
    own = chat["session_id"]
    authority.turn("the lighthouse", session_id=own)
    branch = _branch(authority, chat, own, "the lighthouse", "after_reply")
    running, script, plain = _connected(chat), _Script(model), registry.get_entry("read_file").handler

    def reads(who, words):
        script.on(words, tool="read_file", args={"path": who})

    def review(args, **call):
        if args["path"] == "reviewed":
            current_persona_turn_agent()._spawn_background_review([{"role": "user", "content": "x"}], review_skills=True)
            wait_for(lambda: "background_review" in _who(page_tool), 30)
        return plain(args, **call)

    # MUTATION: answer the address whoever asks and each of the others below has it.
    script.on("read and delegate", tool="delegate_task", args={"goal": "look into it"})
    reads("helper", "look into it")
    turn = authority.turn("read and delegate", session_id=own)
    wait_for(lambda: "helper" in _who(page_tool), 30)
    registry.get_entry("read_file").handler = review
    reads("reviewer", "Review the conversation")
    reads("reviewed", "now be reviewed")
    authority.turn("now be reviewed", session_id=own)

    async def side():
        rpc, _ = await authority.client()
        await rpc("session.resume", session_id=own)
        await rpc("prompt.btw", session_id=own, text="a side question")

    reads("side", "a side question")
    authority.run(side())
    wait_for(lambda: any("a side question" in str(body["messages"]) for body in model.requests), 30)
    reads("branch", "from the branch")
    authority.turn("from the branch", session_id=branch)

    reached, folders = ({who: {asked[at] for asked in page_tool if asked[0] == who} for who in _who(page_tool)} for at in (1, 2))
    assert {own, branch, "helper", "background_review"} <= set(reached), reached
    # MUTATION: leave the profile's tag in ``own_dirs`` and they share the harness that is on the chat's Chrome.
    assert reached.pop(own) == {running.address} and set.union(*reached.values()) == {""}, reached
    assert not folders.pop(own) & set.union(*folders.values())

    port = running.address.split(":")[2].split("/")[0]
    # MUTATION: leave the launcher's own log line and the port is in the log every agent can read.
    for told in (turn.events, model.requests, _listed(chat)[2], caplog.text):
        assert running.address not in str(told) and f":{port}" not in str(told) and f"port {port}" not in str(told)

    psutil.Process(running.pid).kill()
    reads("after", "read it again")
    authority.turn("read it again", session_id=own)
    assert page_tool[-1][:2] == (own, "")


def test_two_chats_have_two_chromes_and_each_ends_with_its_chat(persona_turns, chat, chrome, page_tool):
    from agent_runtime.store import EventLog

    authority, model, _persona = persona_turns
    authority.identity = _owner()
    authority.turn("the lighthouse", session_id=chat["session_id"])
    second = {**chat, "session_id": _branch(authority, chat, chat["session_id"], "the lighthouse", "after_reply")}
    assert _listed(chat)[:2] == ({"state": "can_connect", "code": None,
                                  "text": "Connect Chrome for this chat to use this tool."}, False)
    one = _connected(chat)
    # A second press starts no second one, and the branch of the chat has none.
    assert _connected(chat) is one and _listed(second)[0]["state"] == "can_connect"
    assert _listed(chat)[:2] == (chat_chrome.chrome_facts(chat["session_id"]), True) and _listed(second)[1] is False
    two = _connected(second)
    folders = [next(arg for arg in psutil.Process(each.pid).cmdline() if "user-data-dir" in arg) for each in (one, two)]
    assert one.pid != two.pid and one.address != two.address and len(set(folders)) == 2
    for target in (chat, second):
        _asks(model, target["session_id"])
        authority.turn("read it", session_id=target["session_id"])
    assert [asked[1] for asked in page_tool] == [one.address, two.address] and page_tool[0][2] != page_tool[1][2]

    # The person closes one: only that one, and its folder goes.
    assert _press(second, connect=False)["result"]["chrome"]["state"] == "can_connect"
    assert not psutil.pid_exists(two.pid) and psutil.pid_exists(one.pid)
    assert not os.path.exists(folders[1].split("=", 1)[1])
    # A chat put away, or deleted, closes its own. MUTATION: ask only whether the Chrome runs and both stay.
    two = _connected(second)
    authority.run(_mutate(authority, chat["session_id"], "archive", archived=True))
    authority.run(_mutate(authority, second["session_id"], "delete"))
    wait_for(lambda: not psutil.pid_exists(one.pid) and not psutil.pid_exists(two.pid), 15)

    def told():
        moves = [event.session_id for _at, event in EventLog().iter_from_offset(0)
                 if event is not None and event.payload.get("change_kind") == "tools_changed"]
        return [moves.count(each["session_id"]) for each in (chat, second)]

    wait_for(lambda: told() == [2, 3], 10)  # a deleted chat has no reader left to tell


def test_a_chrome_somebody_closed_is_told_and_starts_anew_only_when_asked(persona_turns, chat, chrome):
    one = _connected(chat)
    psutil.Process(one.pid).kill()
    wait_for(lambda: chat["session_id"] not in chat_chrome._CHROMES.of_chat, 10)
    assert _listed(chat)[0]["state"] == "can_connect" and _listed(chat)[1] is False
    (chrome.parent / "broken").touch()
    assert _press(chat)["result"]["chrome"] | {"text": ""} == {"state": "can_connect", "code": "chrome_did_not_start", "text": ""}
    (chrome.parent / "broken").unlink()
    assert _connected(chat).pid != one.pid


def test_only_this_computers_console_connects(persona_turns, chat, chrome):
    from agent_runtime.serve_process.gateway_verbs import DEVICE_VERBS

    phone = _paired(MINE).caller
    assert _press(chat, caller=phone)["error"]["data"]["reason"] == "only_on_this_computer"
    assert _listed(chat, phone)[0]["code"] == "only_on_this_computer"
    assert "error" in _press(chat, caller=UNKNOWN_CALLER)
    assert _press(chat, connect="yes")["error"]["data"]["reason"] == "invalid_connect"
    assert not [verb for verb in DEVICE_VERBS if "chrome" in verb]
    assert chat_chrome._CHROMES.of_chat == {}


def test_what_stands_in_the_way_is_said_and_starts_nothing(persona_turns, chat, chrome, monkeypatch):
    authority, _model, _persona = persona_turns
    config = authority.home / "config.yaml"
    plain = config.read_text(encoding="utf-8")

    def told(more):
        from browser.session_cloud import reset_caches

        config.write_text(plain + more, encoding="utf-8")
        reset_caches()
        pressed, listed = _press(chat)["result"]["chrome"], _listed(chat)[0]
        assert pressed == listed and pressed["state"] == "cannot_connect" and pressed["text"]
        return pressed["code"]

    assert told("browser:\n  cdp_url: http://127.0.0.1:9\n") == "address_set_by_hand"
    for flag in ("--remote-debugging-address=0.0.0.0", "--user-data-dir=/x", "-remote-allow-origins=*"):
        assert told(f"browser:\n  chromium_args: ['{flag}']\n") == "chrome_flags_set_by_hand"
    monkeypatch.setattr("hermes_cli.browser_connect.get_chrome_debug_candidates", lambda _system: [])
    monkeypatch.setattr("hermes_cli.browser_connect._BROWSERS", ())  # Windows looks in its usual folders itself
    assert told("") == "chrome_not_installed"
    monkeypatch.setattr(chat_chrome, "has_the_browser_program", lambda: False)
    assert told("") == "browser_tools_missing" and chat_chrome._CHROMES.of_chat == {}


def test_an_installed_browser_is_found_without_a_search(persona_turns, chat, chrome, tmp_path, monkeypatch):
    """On Windows the whole PATH is searched only where no browser lies in its usual folder."""

    searched = []
    monkeypatch.setattr("agent_runtime.chat_tools.browser_to_open.platform", SimpleNamespace(system=lambda: "Windows"))
    monkeypatch.setattr("hermes_cli.browser_connect.get_chrome_debug_candidates", lambda system: searched.append(system) or [])
    for folder in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.setenv(folder, str(tmp_path))
    assert _listed(chat)[0]["code"] == "chrome_not_installed" and set(searched) == {"Windows"}
    searched.clear()
    edge = tmp_path / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.touch()
    assert (_listed(chat)[0]["state"], searched) == ("can_connect", [])


def test_an_address_set_by_hand_is_never_replaced(persona_turns, chat, chrome, page_tool, monkeypatch):
    """Set after the chat was connected, it is the one its tools use."""
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    running = _connected(chat)
    config = authority.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "browser:\n  cdp_url: http://127.0.0.1:9\n", encoding="utf-8")
    _asks(model, "own")
    authority.turn("read it", session_id=chat["session_id"])
    assert page_tool[-1][1] == "http://127.0.0.1:9" and running.address


def test_connecting_raises_no_level_and_turns_nothing_on(persona_turns, chat, chrome, monkeypatch):
    from agent_runtime.chat_tools import ChatToolPermissionStore
    from agent_runtime.chat_tools.bundled_toolsets import write_approval
    from tools.registry import registry

    authority, model, _persona = persona_turns
    authority.identity = _owner()
    ran = []
    monkeypatch.setattr(registry.get_entry("browser_cdp"), "handler", lambda args, **_k: ran.append(args) or "{}")
    call = {"tool": "browser_cdp", "args": {"method": "Page.navigate"}}
    model.script = [call, {"text": "ok"}]
    authority.turn("too early", session_id=chat["session_id"])
    _connected(chat)
    assert ran == []
    model.script = [call, {"text": "ok"}]
    authority.turn("go", session_id=chat["session_id"])
    assert len(ran) == 1 and "browser_cdp" not in json.dumps(model.requests[0]["tools"])
    assert "browser_cdp" in json.dumps(model.requests[-1]["tools"])
    # MUTATION: count a connected chat as one that may change things and the call runs.
    ChatToolPermissionStore().set(persona_id=chat["persona_id"], session_id=chat["session_id"], mode="read_only", reason="look")
    model.script = [call, {"text": "ok"}]
    authority.turn("again", session_id=chat["session_id"])
    ChatToolPermissionStore().set(persona_id=chat["persona_id"], session_id=chat["session_id"], mode="profile_default", reason="x")
    write_approval(authority.home, "browser-cdp", mode="revoke")
    model.script = [call, {"text": "ok"}]
    authority.turn("once more", session_id=chat["session_id"])
    assert len(ran) == 1


def test_a_discussion_members_chat_gets_no_chrome(table, chrome):
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.serve_methods import RpcContext, serve_rpc

    table.open("")
    member = table.members[0]
    answer = serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "1", "method": "runtime.operator.conversation.chrome.connect", "params": {
            "install_id": ensure_install_identity(roots.store_root()).install_id, "workspace_id": "ws", "persona_id": "neko",
            "persona_instance_id": member["instance_id"], "session_id": member["session_id"], "client_scope": OWNER,
            "connect": True}},
        RpcContext(caller=LOCAL_CONSOLE, discussions=lambda: table.service))
    # MUTATION: skip ``in_a_discussion`` in ``connect_chat_chrome`` and the member's chat is connected.
    told = answer["result"]["chrome"]
    assert (told["state"], told["code"]) == ("cannot_connect", "chat_in_a_discussion") and told["text"]
    assert chat_chrome._CHROMES.of_chat == {} and not list(chrome.parent.glob("**/DevToolsActivePort"))


def test_a_scheduled_run_gets_no_chrome_of_another_chat(persona_turns, chat, chrome, page_tool):
    """The same agent's, in the chat its schedule names."""
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.work.boards.work_store.persona_turn import PersonaTurnExecutor

    authority, model, _persona = persona_turns
    authority.identity = _owner()
    running = _connected(chat)
    _Script(model).on("water the plants", tool="read_file", args={"path": "x"})
    client = AuthorityClient(authority.held["runner"], authority.loop)
    daily = client.create_chat(authority.home, chat["persona_instance_id"], title="daily", request_id="daily")
    run = PersonaTurnExecutor().submit_message(client, chat["persona_instance_id"], "water the plants", chat_id=daily,
                                               key="daily", fire_id="daily:1", origin={})
    wait_for(lambda: page_tool, 30)
    # MUTATION: answer the only Chrome there is, whoever asks, and the schedule has it.
    assert run.root_session_id != chat["session_id"] and psutil.pid_exists(running.pid)
    assert [asked[:2] for asked in page_tool] == [(run.root_session_id, "")]


@pytest.mark.parametrize("persona_turns", [
    "compression:\n  in_place: false\n  protect_first_n: 0\n  protect_last_n: 1\n"], indirect=True)
def test_a_compressed_chat_keeps_its_chrome_and_after_a_reset_no_chat_has_it(persona_turns, chat, chrome, page_tool):
    """A compressed chat goes on as itself. A reset starts new words under a part of its own, which no Chrome was
    started for; a branch of either is another chat."""
    authority, model, _persona = persona_turns
    authority.identity = _owner()
    own = chat["session_id"]
    for words in ("the lighthouse", "the harbour", "the pier"):
        authority.turn(words, session_id=own)

    def address(session_id):
        _asks(model, "x")
        authority.turn("read it", session_id=session_id)
        return page_tool[-1][1]

    def branch():
        return authority.run(_mutate(authority, own, "branch"))["branched_session_id"]

    running = _connected(chat)
    parts = authority.run(_mutate(authority, own, "compress"))
    assert "target_session_id" in parts, parts
    assert parts["target_session_id"] != parts["previous_target_session_id"]
    assert (address(own), address(branch())) == (running.address, "")
    authority.run(_mutate(authority, own, "reset"))
    # MUTATION: answer the only Chrome there is, whoever asks, and all three have it.
    assert (address(own), address(branch()), len(page_tool)) == ("", "", 4)
