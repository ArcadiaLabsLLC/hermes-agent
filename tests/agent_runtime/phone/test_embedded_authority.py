"""A phone's chats run on upstream's session authority inside the app (``agent_runtime.serve_process.embedded_authority``).

One child process is one life of the app: it writes ``{"gw": <frame>}`` lines to the embedded pipe and reads them back,
as Eternia does, against a loopback model. The second life opens the first one's store after a kill mid-turn.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap

import pytest

from agent_runtime.install_roots import apply_to_config, load_profile
from hermes_yaml import safe_dump, safe_load
from tests.agent_runtime.test_authority_turn_policy import _Model

pytestmark = [pytest.mark.timeout(240), pytest.mark.e2e_child]

_LIFE = textwrap.dedent('''
    import json, os, sys, threading, time, uuid  # answers go to fd 1: the gateway points sys.stdout at stderr

    omitted = frozenset(json.loads(os.environ["OMITTED"]))

    class Hidden:  # a library the phone does not ship is not found, whatever this machine has installed
        def __init__(self, finder):
            self.finder = finder

        def find_spec(self, name, path=None, target=None):
            return None if name.partition(".")[0] in omitted else self.finder.find_spec(name, path, target)

    sys.meta_path[:] = [Hidden(finder) for finder in sys.meta_path]
    assert not omitted & set(sys.modules)
    bound = []
    sys.addaudithook(lambda event, args: event == "socket.bind" and bound.append(str(args[1])))
    from agent_runtime.serve_process.in_memory import prepare_embedded_process
    from agent_runtime.serve_process.embedded_authority import EmbeddedAuthority

    prepare_embedded_process()
    frames, arrived = [], threading.Condition()

    def write(line):
        assert line.startswith('{"gw": ')
        with arrived:
            frames.append(json.loads(line)["gw"])
            arrived.notify_all()

    def wait(match, seconds=90):
        end = time.monotonic() + seconds
        with arrived:
            while True:
                for frame in frames:
                    if match(frame):
                        return frame
                assert time.monotonic() < end, frames[-4:]
                arrived.wait(1)

    app = EmbeddedAuthority(write)

    def call(method, **params):
        key = uuid.uuid4().hex
        app.send(json.dumps({"gw": {"jsonrpc": "2.0", "id": key, "method": method, "params": params}}))
        reply = wait(lambda f: f.get("id") == key)
        assert "result" in reply, reply
        return reply["result"]

    def chat():
        made = call("session.create", request_id=uuid.uuid4().hex, source="gui", profile="base",
                    follow_profile_config=True)["session_id"]
        call("plugin.eternia-harness.chat_owner.stamp", profile="base", session_id=made, client_scope=None,
             persona_instance_id=os.environ["SEAT"])  # as Eternia does: a chat nobody stamped runs no turn
        return made

    def submit(session_id, text, submission_id):
        return call("prompt.submit", profile="base", session_id=session_id, text=text, submission_id=submission_id)["admission_id"]

    def completed(session_id, admission_id):
        return wait(lambda f: (f.get("params") or {}).get("type") == "message.complete"
                    and f["params"].get("session_id") == session_id
                    and f["params"].get("admission_id") == admission_id)["params"]["payload"]

    def rows(session_id):
        return {row["input_id"]: row["status"] for row in
                call("session.resume", profile="base", session_id=session_id)["pending"]}

    if sys.argv[1] == "closing":
        from tui_gateway import ws

        served, opened = ws.handle_ws, []

        async def closes(socket, **_):
            opened.append(time.monotonic())

        ws.handle_ws = closes
        app.send(json.dumps({"gw": {"jsonrpc": "2.0", "id": "waiting", "method": "profiles.list", "params": {}}}))
        refused = wait(lambda f: f.get("id") == "waiting")["error"]
        app.thread.join(60)
        ws.handle_ws = served
        os.write(1, json.dumps({"refused": refused, "waits": [b - a for a, b in zip(opened, opened[1:])],
                                "fresh": sorted(call("profiles.list"))}).encode())
        os._exit(0)

    if sys.argv[1] == "first":
        assert app.thread is None and "gateway.run" not in sys.modules  # nothing runs until a chat line arrives
        one = chat()
        done = completed(one, submit(one, "hello", "u-hello"))
        call("plugin.eternia-harness.turn_facts", profile="base", session_id=one)  # the fork's own verbs answer there too
        automated, typed = chat(), chat()
        submit(automated, "SLOW automated", "dispatch:d-1")
        submit(typed, "SLOW typed", "u-slow")
        for session_id in (automated, typed):
            submit(session_id, "after the kill", "after-" + session_id)
            wait(lambda f: (f.get("params") or {}).get("type") == "message.start" and f["params"].get("session_id") == session_id)
        os.write(1, json.dumps({"text": done["text"], "automated": automated, "typed": typed,
                                "bound": bound}).encode())
        os._exit(9)  # the OS kills the app: nothing is stopped or flushed

    automated, typed = sys.argv[2:]
    end = time.monotonic() + 60
    while (left := rows(automated)) and time.monotonic() < end:  # it may have run before this connection opened
        time.sleep(0.5)
    os.write(1, json.dumps({"automated": left, "typed": rows(typed)}).encode())
    app.close()
    app.thread.join(60)
    assert not app.thread.is_alive()
''')


@pytest.fixture
def phone_home(tmp_path):
    """``(env, model)``: an install as a phone's first start leaves it. Its shipped agent ``base`` names no model of its own,
    so it follows the one signed in at the root."""
    # As deep as a signed-in account's: a socket path there is too long, and upstream turns to /tmp.
    model, root = _Model(), tmp_path / ("account-" + "a" * 64) / "install"
    root.mkdir(parents=True)
    env = {**os.environ, "HERMES_HOME": str(root), "HERMES_AGENT_RUNTIME_ROOT": str(tmp_path / "store"),
           "HOME": str(tmp_path), "NO_PROXY": "127.0.0.1,localhost", "HERMES_DISABLE_LAZY_INSTALLS": "1",
           "HERMES_KANBAN_DISPATCH_IN_GATEWAY": "0", "HERMES_LAUNCHER_SPAWNED": "1", "HERMES_SESSION_OWNER_CHATS": "1"}
    phone = load_profile("bundled-phone")
    env["OMITTED"] = json.dumps([top for row in phone.omitted_distributions for top in row["imports"]])
    config = (f"model:\n  provider: custom\n  base_url: {model.base_url}\n  default: test-model\n  api_key: k\n"
              "  context_length: 128000\n")
    (root / "config.yaml").write_text(safe_dump(apply_to_config(phone, safe_load(config))), encoding="utf-8")
    seed = ("from hermes_cli.harness_parts.init_commands import init_harness_store; init_harness_store()\n"  # as the embedded serve's start does
            "from tests.agent_runtime.persona_instance_mint import mint_instance; print(mint_instance('base').id)")
    seeded = subprocess.run([sys.executable, "-c", seed], env=env, check=True, timeout=120, stdout=subprocess.PIPE, text=True)
    env["SEAT"] = seeded.stdout.split()[-1]
    yield env, model
    model.server.shutdown()


def _life(env, *args) -> tuple[int, dict]:
    done = subprocess.run([sys.executable, "-c", _LIFE, *args], env=env, capture_output=True, text=True, timeout=200)
    print(done.stderr[-6000:])  # shown when the case fails
    answers = [line for line in done.stdout.splitlines() if line.startswith("{")]
    assert answers
    return done.returncode, json.loads(answers[-1])


def test_a_chat_runs_on_the_pipe_and_a_kill_settles_only_what_no_person_sent(phone_home):
    env, model = phone_home
    model.script = [{"text": "hi there"}, {"text": "late", "sleep": 60}, {"text": "late", "sleep": 60}]
    code, first = _life(env, "first")
    assert (code, first["text"]) == (9, "hi there")
    assert not [address for address in first["bound"] if "control" in address]  # an app may have no place for it
    model.script = [{"text": "ran after the kill"}]
    code, second = _life(env, "second", first["automated"], first["typed"])
    assert second["automated"] == {}  # the lost automated message is over, so the one behind it ran
    assert "after the kill" in str(model.requests[-1]["messages"][-1]["content"])
    assert second["typed"] == {"u-slow": "unknown", "after-" + first["typed"]: "queued"}  # a person is asked first
    assert code == 0


def test_a_connection_that_keeps_closing_ends_with_its_reason_and_the_next_line_starts_afresh(phone_home):
    env, _model = phone_home
    _code, said = _life(env, "closing")
    assert said["refused"]["data"] == {"reason": "authority_unavailable"} and "kept closing" in said["refused"]["message"]
    assert len(said["waits"]) == 3 and said["waits"] == sorted(said["waits"]) and said["waits"][0] >= 0.5  # never a hot loop
    assert said["fresh"]  # answered
