"""An agent asks one on a paired computer while both run their chats on the session owner: one request there and one reply
here, though the serve that sent it was killed and started again (``agent_runtime.agent_requests``). Two scratch installs,
each a real serve and its chat owner."""

from __future__ import annotations

import json
import re
import time

import pytest

from tests.agent_runtime.test_agent_messages_on_the_session_owner import ASK, REPLY, _Script
from tests.agent_runtime.test_authority_turn_policy import _signed_in

#: Run in an install before its serve starts: its one agent, on the test's model.
_SEAT = """
import sys
from hermes_cli.profiles import create_profile, get_profile_dir
from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.vocabulary import AgentPersona, PersonaInstance
name, config = sys.argv[1:]
create_profile(name, no_alias=True, no_skills=True)
(get_profile_dir(name) / "config.yaml").write_text(config, encoding="utf-8")
AgentStore().save(AgentPersona(id=name, display_name=name.title(), role="agent", hermes_profile=name))
PersonaInstanceStore().write(PersonaInstance(id=f"personainst_{name}_1", persona_id=name, role="agent",
                                             display_name=name.title(), runtime_root="", workspace_id="ws1"))
"""
#: A person tells the agent something, in a new chat of its.
_TELL = """
import json, sys
from hermes_cli.profiles import get_profile_dir
from gateway.owner_identity import host_owner_subject
from agent_runtime.chat_turn import AuthorityClient
name, text = sys.argv[1:]
client, home = AuthorityClient(), get_profile_dir(name)
chat = client.create_chat(home, f"personainst_{name}_1", title="t", request_id=text)
client.submit(home, chat, text, subject=host_owner_subject(), submission_id=text, turn_author={"id": "you", "name": "You"})
print(json.dumps({"chat": chat}))
"""
#: What the chats of this install wait on a person for.
_WAITING = """
import json
from agent_runtime.chat_turn import AuthorityClient
from agent_runtime.store import owner_work
print(json.dumps({"asked": [prompt["kind"] for chat in owner_work().chats if chat.waiting
                            for prompt in AuthorityClient().prompts(chat.home, chat.session_id)]}))
"""
_END_OWNER = """
import os, signal
from hermes_constants import get_hermes_home
from hermes_cli.gateway_runtime import _owner_pid
if pid := _owner_pid(get_hermes_home()):
    os.kill(pid, signal.SIGKILL)
"""


@pytest.fixture
def two_computers(tmp_path):
    """``(a, b, script)``: Neko's computer and Mika's, paired, each with its own serve and chat owner."""
    from tests.agent_runtime._serve_fixtures import _Install, boot_together, stop_together
    from tests.agent_runtime.test_authority_turn_policy import _Model
    from tests.agent_runtime.test_gateway_peer_two_roots_e2e import _payload_of

    model, computers = _Model(), [_Install("A", tmp_path / "a"), _Install("B", tmp_path / "b")]
    for computer, name in zip(computers, ("neko", "mika")):
        computer.env.update(HERMES_SESSION_OWNER_CHATS="1", NO_PROXY="127.0.0.1,localhost",
                            HERMES_DISABLE_LAZY_INSTALLS="1", HERMES_KANBAN_DISPATCH_IN_GATEWAY="0")
        code, output = computer.python(_SEAT, name, _signed_in(model))
        assert code == 0, output
    boot_together(computers)
    a, b = computers
    try:
        _code, minted, _output = a.cli("gateway", "peers", "pair")
        code, _joined, output = b.cli("gateway", "peers", "join", _payload_of(minted), "--timeout", "60")
        assert code == 0, output
        yield a, b, _Script(model)
    finally:
        stop_together(computers)
        for computer in computers:
            computer.python(_END_OWNER)
        model.server.shutdown()


@pytest.mark.live_system_guard_bypass  # two serves and their chat owners, every root and HOME under tmp_path
@pytest.mark.timeout(420)
def test_a_request_to_an_agent_on_another_computer_comes_back_once_though_the_serve_that_sent_it_died(two_computers):
    from tests.agent_runtime.test_gateway_peer_cross_install_chat_e2e import _EXECUTE_SOURCE, _bound_machine, _last_json

    a, b, script = two_computers
    _code, output = a.python(
        "from agent_runtime.install_roots import here\nfrom agent_runtime.vocabulary import Kind\n"
        "print(here().get(Kind.NAMESPACE))")
    namespace = output.split()[-1]
    there = f"machine:{_bound_machine(a, b)}/namespace:{namespace}/persona-instance:personainst_mika_1"
    script.on("ask Mika", tool="agent_chat_send", args={"target": there, "message": ASK})
    script.on(ASK, sleep=20, text=REPLY)
    code, output = a.python(_TELL, "neko", "ask Mika")
    assert code == 0, output
    chat = _last_json(output)["chat"]
    while not script.heard(ASK):
        time.sleep(0.2)
    a.process.kill()
    a.process.wait()
    a.start()

    end = time.monotonic() + 120
    while not script.heard(REPLY):
        assert time.monotonic() < end, [m["content"] for body in script.model.requests for m in body["messages"][1:]][-6:]
        time.sleep(0.5)
    time.sleep(8)  # two more passes of the serve
    asked = [body for body in script.heard(ASK) if "You dispatched" not in json.dumps(body["messages"][-1])]
    assert (len(asked), len(script.heard(REPLY))) == (1, 1)
    installs = [computer.ready["install"]["install_id"] for computer in (a, b)]

    def last_turn(computer, name):
        [path] = (computer.base / "home" / "profiles" / name / "turn_facts").glob("*.jsonl")
        fact = json.loads(path.read_text().splitlines()[-1])
        return fact["origin"].get("sender", {}).get("id"), fact["session_id"]

    while last_turn(a, "neko") != (f"agent:{installs[1]}", chat):
        assert time.monotonic() < end, last_turn(a, "neko")
        time.sleep(0.5)
    assert last_turn(b, "mika")[0] == f"agent:{installs[0]}"
    assert not list((a.root / "run_records").glob("[!.]*"))  # nothing owed; a killed write may leave its .tmp

    # A computer that still chats the old way stays on its call and reads the reply there, or the refusal.
    machine = _bound_machine(a, b)
    for target, said in (("personainst_mika_1", REPLY), ("dev", "unknown persona dev")):
        script.on("Stage 7 acceptance", sleep=5, text=REPLY)
        code, output = a.python(_EXECUTE_SOURCE.replace("persona-instance:dev", f"persona-instance:{target}"), machine,
                                f"agent-dispatch-{target}", "peer.agent_chat.execute")
        assert code == 0, output
        payload = _last_json(output)["payload"]
        assert said in (payload["reply"] if payload["ok"] else payload["error"]), payload

    # A question she ends her turn with is answered in its thread, by this computer and no other.
    script.model.requests.clear()
    script.on("ask about the lamp", tool="agent_chat_send", args={"target": there, "message": "light a lamp"})
    script.on("light a lamp", tool="clarify", sleep=6, args={"questions": [{"question": "Which lamp?"}]})
    code, output = a.python(_TELL, "neko", "ask about the lamp")
    assert code == 0, output
    end = time.monotonic() + 90
    while not (sent := re.findall(r'dispatch_id\W+(dispatch-\w+)', json.dumps(script.model.requests))):
        assert time.monotonic() < end
        time.sleep(0.2)
    token = f"dispatch:{installs[0]}:{sent[0]}"
    script.on("Which lamp?", tool="agent_chat_send", args={"target": there, "message": "the red one", "clarify_token": token})
    while not (answered := script.heard("the red one")):
        assert time.monotonic() < end, [m["content"] for body in script.model.requests for m in body["messages"][1:]][-6:]
        time.sleep(0.5)
    assert "light a lamp" in json.dumps(answered[0]["messages"][:-1])
    code, output = b.python("import sys\nfrom agent_runtime.chat_turn.engine.chat_turn import peer_clarify_token\n"
                            "print(peer_clarify_token(sys.argv[1], peer_install_id='install_other'))", token)
    assert code and "names no question" in output

    # Mika's chats run on Off, which is her own computer's word: a request from another computer asks first.
    folder = b.base / "wanted"
    folder.mkdir()
    config = b.base / "home" / "profiles" / "mika" / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8") + "approvals:\n  mode: 'off'\n", encoding="utf-8")
    script.on("tidy up", tool="agent_chat_send", args={"target": there, "message": "wipe the folder"})
    script.on("wipe the folder", tool="terminal", args={"command": f"rm -rf {folder}"})
    code, output = a.python(_TELL, "neko", "tidy up")
    assert code == 0, output
    end = time.monotonic() + 60
    while _last_json(b.python(_WAITING)[1])["asked"] != ["approval"]:
        assert time.monotonic() < end and folder.exists()
        time.sleep(0.5)
    assert folder.exists()

    # And its sender stops it there.
    sent = re.findall(r'dispatch_id\W+(dispatch-\w+)', json.dumps(script.model.requests))[-1]
    code, output = a.python("import sys\nfrom agent_runtime import agent_requests\nfrom agent_runtime.running_work import "
                            "agent_chat_dispatch, install_owner_route\ninstall_owner_route(agent_requests)\n"
                            "print(agent_chat_dispatch.request_cancel(sys.argv[1])['outcome'])", sent)
    assert code == 0 and "stopping" in output, output
    end = time.monotonic() + 60
    while not script.heard("stopped before it replied"):
        assert time.monotonic() < end, [m["content"] for body in script.model.requests for m in body["messages"][1:]][-6:]
        time.sleep(0.5)
    assert folder.exists() and _last_json(b.python(_WAITING)[1])["asked"] == []
