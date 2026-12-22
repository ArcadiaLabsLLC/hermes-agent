"""A sender's turn through ``AuthorityClient`` on a real session authority: in the gateway's own process, and in an
owner process that upstream's client dials and the test kills."""

from __future__ import annotations

import asyncio
import contextvars
import os
import subprocess
import sys
import time
import types

import pytest

from agent_runtime.chat_turn import AuthorityClient
from gateway.owner_identity import host_owner_subject
from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError
from tests.agent_runtime import test_authority_turn_policy as policy
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 (the fixture)

pytestmark = pytest.mark.timeout(180)  # each test cold-starts a real gateway

WORK = {"id": "work:row", "name": "Row", "is_bot": True}
DAILY = {"id": "schedule:daily", "name": "Daily", "is_bot": True}


def _answered(call):
    """``call()``, repeated while a starting owner is too busy to take the connection (any call here is repeatable)."""
    for _ in range(20):
        try:
            return call()
        except GatewayRPCError:
            raise
        except GatewayClientError:
            time.sleep(1)
    return call()


def _wait(client, home, session_id, admission_id, *statuses):
    for _ in range(600):
        receipt = _answered(lambda: client.receipt(home, session_id, admission_id, include_result=True))
        if receipt["status"] in statuses:
            return receipt
        time.sleep(0.1)
    raise AssertionError(f"still {receipt['status']}")


def test_each_sender_gets_its_own_turn_once_and_only_the_owners_reach_is_local(persona_turns, monkeypatch):  # noqa: F811
    from agent_runtime.chat_turn.engine import authority_policy

    authority, model, _persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    session_id = authority.turn("hello").session_id
    reach, turn_origin = [], authority_policy._turn_origin
    monkeypatch.setattr(authority_policy, "_turn_origin", lambda owner: reach.append(turn_origin(owner)) or reach[-1])
    model.script = [{"sleep": 2, "text": "first"}]

    def submit(n, author=WORK, text=None, subject=host_owner_subject()):
        return client.submit(home, session_id, text or f"task {n}", subject=subject, submission_id=f"msg:{n}",
                             turn_author=author)

    running, queued = submit(1), submit(2)
    other = submit(3, DAILY, subject='auth:v1:["eternia-test","ns","daily"]')
    assert submit(2)["admission_id"] == queued["admission_id"]  # a repeat is the same admission
    with pytest.raises(GatewayRPCError, match="admission_conflict"):
        submit(2, text="something else")
    with pytest.raises(ValueError, match="acts for"):
        submit(4, subject="another-install")  # a bare name never passes as anyone

    assert _wait(client, home, session_id, running["admission_id"], "terminal")["result"]["final_response"] == "first"
    assert _wait(client, home, session_id, other["admission_id"], "terminal")["outcome"] == "completed"
    asked = [[m["content"] for m in body["messages"] if m["role"] == "user"][-1] for body in model.requests]
    assert asked == ["hello", "task 1", "task 2", "task 3"]  # two senders waiting together: never one turn
    assert reach == ["local", "local", "paired_device"]


@pytest.fixture
def start_owner(tmp_path, monkeypatch):
    """``start_owner()`` runs the test root's gateway in a disposable child of its own (its Hermes home and its HOME
    are both under ``tmp_path``) and returns it once it answers; the child is killed at the end."""
    from hermes_cli.gateway_runtime import attachable, discover_gateway_endpoint
    from hermes_constants import get_hermes_home

    monkeypatch.setattr(policy, "_Authority", lambda home: types.SimpleNamespace(home=home, close=lambda: None))
    children = []

    def start():
        (tmp_path / "home").mkdir(exist_ok=True)
        with (tmp_path / "owner.log").open("ab") as log:
            children.append(subprocess.Popen([sys.executable, "-m", "gateway.run"], stdout=log, stderr=log,
                                             env={**os.environ, "HOME": str(tmp_path / "home")}))
        for _ in range(600):
            if attachable(discover_gateway_endpoint(get_hermes_home())):
                return children[-1]
            assert children[-1].poll() is None, (tmp_path / "owner.log").read_text(encoding="utf-8")[-3000:]
            time.sleep(0.1)
        raise AssertionError("the owner never answered")

    yield start
    for child in children:
        child.kill()
        child.wait()


def test_a_killed_owners_turn_is_unknown_and_never_run_again(start_owner, persona_turns):  # noqa: F811
    from hermes_cli.gateway_client import connect_gateway
    from hermes_constants import set_hermes_home_override

    held, model, _persona = persona_turns
    client, home, owner = AuthorityClient(), held.home, start_owner()

    async def new_chat():
        set_hermes_home_override(home)
        async with connect_gateway() as viewer:
            return (await viewer.rpc("session.create", request_id="chat", cwd=str(home), source="gui"))["session_id"]

    session_id = _answered(lambda: contextvars.copy_context().run(asyncio.run, new_chat()))
    model.script = [{"sleep": 30, "text": "late"}]

    def submit():
        return client.submit(home, session_id, "task", subject=host_owner_subject(), submission_id="msg:1",
                             turn_author=WORK)

    sent = _answered(submit)
    for _ in range(300):
        if model.requests:
            break
        time.sleep(0.1)
    owner.kill()
    owner.wait()
    start_owner()

    lost = _wait(client, home, session_id, sent["admission_id"], "unknown", "terminal")
    assert lost["status"] == "unknown"
    again = _answered(submit)
    assert (again["admission_id"], again["status"]) == (sent["admission_id"], "unknown")
    settled = client.resolve_unknown(home, session_id, sent["admission_id"], lost["execution_generation"])
    assert settled["status"] == "terminal" and settled["outcome"] != "completed"
    time.sleep(1)
    assert len(model.requests) == 1  # asked once, before the kill, whatever was sent again


def test_a_lent_run_gets_its_folder_and_skills_once_and_a_refused_one_leaves_no_record(persona_turns, tmp_path):  # noqa: F811
    from agent_runtime.chat_turn import lent_skills_prompt, submit_lent_run
    from agent_runtime.install_roots import roots

    authority, model, _persona = persona_turns
    client, home = AuthorityClient(authority.held["runner"], authority.loop), authority.home
    authority.identity = {"user_id": host_owner_subject(), "provider": "local", "capabilities": [
        "session:read", "session:submit", "session:control", "session:create"]}
    session_id = authority.turn("hello").session_id
    records = roots.store_root() / "run_records"
    skill = home / "skills" / "greeter"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: greeter\ndescription: greets\n---\nBow before you speak.\n",
                                    encoding="utf-8")
    (tmp_path / "wd").mkdir()
    (tmp_path / "wd" / "marker.txt").write_text("in the lent folder", encoding="utf-8")
    model.script = [{"tool": "read_file", "args": {"path": "marker.txt"}}, {"text": "done"}]

    def lend(session, submission_id):
        return submit_lent_run(client, home, session, "Tidy up.", subject=host_owner_subject(),
                               submission_id=submission_id, turn_author=WORK, workdir=str(tmp_path / "wd"),
                               skill_prompt=lent_skills_prompt(home, session, ["greeter"]))

    sent = lend(session_id, "work:row:1")
    assert _wait(client, home, session_id, sent["admission_id"], "terminal")["outcome"] == "completed"
    asked = [m["content"] for m in model.requests[1]["messages"] if m["role"] == "user"][-1]
    assert asked.startswith("Tidy up.") and "Bow before you speak." in asked
    assert "in the lent folder" in model.tool_results()[-1]
    assert lend(session_id, "work:row:1")["status"] == "terminal"  # sent again after it ended: nothing runs
    with pytest.raises(GatewayRPCError):
        lend("no-such-chat", "work:row:2")
    with pytest.raises(ValueError, match="not loadable"):
        lent_skills_prompt(home, session_id, ["no-such-skill"])
    assert list(records.iterdir()) == [] and len(model.requests) == 3
