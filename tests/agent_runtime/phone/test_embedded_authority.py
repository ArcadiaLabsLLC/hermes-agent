"""A phone's chats run on upstream's session authority inside the app (``agent_runtime.serve_process.embedded_authority``).

One child process is one life of the app: it writes ``{"gw": <frame>}`` lines to the embedded pipe and reads them back,
as Eternia does, against a loopback model. The second life opens the first one's store after a kill mid-turn.
"""

from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from agent_runtime.install_roots import apply_to_config, load_profile
from agent_runtime.serve_process.in_memory import configure_app_folder
from hermes_yaml import safe_dump
from tests.agent_runtime.session_owner import _Model
from tests.waiting import wait_until

pytestmark = [pytest.mark.timeout(120), pytest.mark.e2e_child]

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
    from agent_runtime.install_roots import installed_profile
    installed_profile.PHONE_PLATFORMS |= {sys.platform}
    from agent_runtime.serve_process.in_memory import prepare_embedded_process
    from agent_runtime.serve_process.in_memory import fit_the_phone
    from agent_runtime.serve_process.embedded_authority import EmbeddedAuthority

    prepare_embedded_process()
    lines, frames, arrived = [], [], threading.Condition()

    def write(line):
        assert line.startswith('{"gw": ') or sys.argv[1] == "first"
        with arrived:
            lines.append(json.loads(line))
            frames.append(lines[-1].get("gw", {}))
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

    app = EmbeddedAuthority(write, fit_the_phone)

    def call(method, **params):
        key = uuid.uuid4().hex
        app.send(json.dumps({"gw": {"jsonrpc": "2.0", "id": key, "method": method, "params": params}}))
        reply = wait(lambda f: f.get("id") == key)
        assert "result" in reply, (reply, params)
        return reply["result"]

    seats = json.loads(os.environ["SEATS"])

    def chat(agent="base", scope=None):
        made = call("session.create", request_id=uuid.uuid4().hex, source="gui", profile=agent,
                    follow_profile_config=True)["session_id"]
        call("plugin.eternia-harness.chat_owner.stamp", profile=agent, session_id=made, client_scope=scope,
             persona_instance_id=seats[agent])  # as Eternia does: a chat nobody stamped runs no turn
        return made

    def submit(session_id, text, submission_id, agent="base"):
        return call("prompt.submit", profile=agent, session_id=session_id, text=text, submission_id=submission_id)["admission_id"]

    def completed(session_id, admission_id):
        return wait(lambda f: (f.get("params") or {}).get("type") == "message.complete"
                    and f["params"].get("session_id") == session_id
                    and f["params"].get("admission_id") == admission_id)["params"]["payload"]

    def rows(session_id):
        return {row["input_id"]: row["status"] for row in
                call("session.resume", profile="base", session_id=session_id)["pending"]}

    if sys.argv[1] == "first":
        from pathlib import Path

        from agent_runtime.install_roots import ensure_install_identity, store_root
        from agent_runtime.serve import ServeSocketClient
        from agent_runtime.serve_process.in_memory import EmbeddedServe
        from agent_runtime.store import owner_work
        from agent_runtime.turn_requests import AuthorityClient, submit_lent_run
        from gateway.owner_identity import host_owner_subject
        from hermes_cli.config import save_env_value
        from hermes_cli.harness_parts.chat_turn_argv import serve_harness
        from hermes_cli.profiles import get_profile_dir
        from persistence_assembly import open_persistence_reader
        from agent.secret_scope import UnscopedSecretError, get_secret
        from agent_runtime.serve_process.shell import EmbeddedShell
        from agent_runtime.vocabulary import ServeScope, serve_scope_bound
        from hermes_constants import get_hermes_home, reset_hermes_home_override, set_hermes_home_override
        from tests.agent_runtime.host_store_fake import FakeHostSecureStore
        from tests.agent_runtime.peer_calls.test_pair_call import ROOT_TOKEN, _Engine
        from tests.agent_runtime.serve_hellos import lane_hello
        from tests.agent_runtime.test_phone_listener import _grant, _way
        from tests.waiting import wait_until

        here, account = Path(os.environ["HOME"]), ["d" * 64]
        FakeHostSecureStore().bind(profile="base", store_root=here)
        for agent in seats:
            at = set_hermes_home_override(get_profile_dir(agent))
            save_env_value("AGENT_KEY", agent + "-key")
            reset_hermes_home_override(at)
        os.environ.pop("AGENT_KEY")  # each agent's is in its own store alone
        phone = EmbeddedServe(write, harness=serve_harness(), phone_account_scope=lambda: account[0])
        phone.start()

        def asked(method, answer="result", **params):
            key = uuid.uuid4().hex
            phone.send(json.dumps({"jsonrpc": "2.0", "id": key, "method": method, "params": params}))
            return wait_until(lambda: next((f for f in lines if f.get("id") == key), None), what=method)[answer]

        app = phone  # the person at the phone
        assert "gateway.run" not in sys.modules  # nothing runs until a chat line arrives
        said = {"idle": owner_work()._asdict(), "chats": {}, "texts": {}, "running": {}}
        for agent in seats:
            one = said["chats"][agent] = chat(agent, scope=account[0])
            said["texts"][agent] = completed(one, submit(one, "hello", "u-hello", agent))["text"]
        call("plugin.eternia-harness.turn_facts", profile="base", session_id=said["chats"]["base"])  # the fork's own verbs too
        said["old"] = {}
        for agent in ("base", "neko"):  # from before the update: it goes on where it was, whichever agent's
            one = f"persona_chat_{seats[agent]}_0123456789ab"
            seen = call("session.resume", profile=agent, session_id=one)["messages"]
            said["old"][agent] = [str(seen).count("the lighthouse"), completed(one, submit(one, "go on", "u-old", agent))["text"]]
        for agent, one in said["chats"].items():
            submit(one, "SLOW", "u-slow", agent)
        wait_until(lambda: len(owner_work().chats) == len(seats), interval=0.1, what="every agent's turn")
        for agent, seat in seats.items():
            said["running"][agent] = asked("runtime.work.running.scoped", persona_instance_id=seat)
        live = {agent: next(row["work_id"] for row in told["rows"] if not row.get("finished_at"))
                for agent, told in said["running"].items()}
        said["shared"] = asked("runtime.work.cancel", "error", work_id="chat_turn:u-slow")["data"]["reason"]
        asked("runtime.work.cancel", work_id=live["neko"])
        wait_until(lambda: len(owner_work().chats) < len(seats), interval=0.1, what="the stop")
        said["left"] = sorted(at.session_id for at in owner_work().chats)
        # What the owner runs in is its own: the rest of the app stays in the first agent's home, with its secrets.
        said["home"], said["secret"] = str(get_hermes_home()), []

        def reads(scope):
            try:
                with serve_scope_bound(scope):
                    said["secret"].append(get_secret("AGENT_KEY"))
            except UnscopedSecretError:
                said["secret"].append("refused")

        for scope in (ServeScope(around=EmbeddedShell().around), None):
            thread = threading.Thread(target=reads, args=(scope,))
            thread.start()
            thread.join()
        said["others"] = chat("neko", scope="f" * 64)
        said["automated"], said["typed"] = chat(scope=account[0]), chat(scope=account[0])  # what the kill finds
        submit_lent_run(AuthorityClient(), get_profile_dir("base"), said["automated"], "SLOW", subject=host_owner_subject(),
                        submission_id="dispatch:d-1", turn_author={"id": "agent:a", "name": "A", "is_bot": True})
        submit(said["typed"], "SLOW", "u-slow")
        for one in (said["automated"], said["typed"]):
            submit(one, "after the kill", "after-" + one)
            wait(lambda f: (f.get("params") or {}).get("type") == "agent.step" and f["params"].get("session_id") == one)
        early = call("session.create", request_id="r", source="gui", profile="neko", follow_profile_config=True)["session_id"]

        computer = _Engine(here / "computer", "computer")
        door = asked("runtime.gateway.call.listen", host="127.0.0.1")
        granted, install = _grant(store_root(), computer), ensure_install_identity(store_root()).install_id
        computer.calls.dial(_way(granted.computer_id, granted.token, install=install, port=door["port"],
                                 fingerprint=door["cert_fingerprint"]))
        wait_until(lambda: computer.calls.registry.get(install), what="the call")
        link = ServeSocketClient("127.0.0.1", computer.loopback_port, timeout_seconds=120)
        link.connect()
        lane = link.hello(token=ROOT_TOKEN, client="eternia", call_attach=install)["lane_id"]
        said["greeted"] = lane_hello(link, computer_id=granted.computer_id, token=granted.token, lane_id=lane,
                                     client="eternia").get("gateway_frames")
        ended = []

        def heard():
            while (frame := link.read_frame()) is not None:
                ended.extend([frame["gw_end"]] if "gw_end" in frame else [])
                write(json.dumps(frame))

        threading.Thread(target=heard, daemon=True).start()
        app = type("Link", (), {"send": staticmethod(lambda line: link.send(json.loads(line)))})  # Eternia's, on the computer

        def refused(verb, **params):
            key = uuid.uuid4().hex
            app.send(json.dumps({"gw": {"jsonrpc": "2.0", "id": key, "method": verb, "params": params}}))
            return wait(lambda f: f.get("id") == key).get("error", {}).get("data", {}).get("reason")

        far = said["far"] = {agent: chat(agent) for agent in seats}
        said["listed"] = {agent: [row["session_id"] for row in call("session.list", profile=agent)["sessions"]] for agent in seats}
        said["ran"] = {agent: completed(one, submit(one, "from the computer", "u-far", agent))["text"] for agent, one in far.items()}
        # MUTATION: leave ``AuthorityClient`` to dial and it starts a second program, which no phone can.
        said["started"] = []
        sys.addaudithook(lambda event, args: event == "subprocess.Popen" and said["started"].append(str(args[1])))
        said["stored"] = call("session.list", profile="base", scope="stored")["sessions"]
        said["refused"] = [refused("session.resume", profile="neko", session_id=said["others"]),
                           refused("prompt.submit", profile="neko", session_id=early, text="x", submission_id="s"),
                           refused("session.list", profile="ghost"), refused("session.list", profile="default")]
        with open_persistence_reader(get_profile_dir(agent)) as db:
            said["for"] = db.admissions.get(admission_id=submit(far[agent], "last", "u-last", agent)).principal_id
        submit(far["base"], "BRIEF", "u-brief")
        wait_until(lambda: any(at.session_id == far["base"] for at in owner_work().chats), what="the computer's turn")
        submit(far["base"], "left waiting", "u-left")
        account[0] = "e" * 64  # another person signs in on the phone
        app.send(json.dumps({"gw": {"jsonrpc": "2.0", "id": "late", "method": "session.list", "params": {"profile": "base"}}}))
        wait_until(lambda: ended, what="the end")
        said["ended"], said["late"] = ended, [f for f in frames if f.get("id") == "late"]
        app = phone
        Path(os.environ["BRIEF_OVER"]).touch()
        left = wait_until(lambda: not (now := call("session.resume", profile="base", session_id=far["base"]))["running"] and now,
                          what="the end of the computer's turn")
        said["left_waiting"] = [left["queue_held"], [row["status"] for row in left["pending"]]]
        os.write(1, json.dumps({**said, "bound": bound}, default=str).encode())
        os._exit(9)  # the OS kills the app: nothing is stopped or flushed

    from tui_gateway import ws  # the second life, whose first connections all close

    served, opened = ws.handle_ws, []

    async def closes(socket, **_):
        opened.append(time.monotonic())

    ws.handle_ws = closes
    app.send(json.dumps({"gw": {"jsonrpc": "2.0", "id": "waiting", "method": "profiles.list", "params": {}}}))
    closed = wait(lambda f: f.get("id") == "waiting")["error"]
    app.thread.join(60)
    ws.handle_ws = served
    automated, typed, lent = sys.argv[2:]
    end = time.monotonic() + 60
    while (left := rows(automated)) and time.monotonic() < end:  # it may have run before this connection opened
        time.sleep(0.5)
    said = {"automated": left, "typed": rows(typed), "lent": call("session.resume", profile="base", session_id=lent)["queue_held"],
            "closed": closed, "waits": [b - a for a, b in zip(opened, opened[1:])]}
    app.close()
    app.thread.join(60)
    assert not app.thread.is_alive()
    app.send(json.dumps({"gw": {"jsonrpc": "2.0", "id": "late", "method": "profiles.list", "params": {}}}))
    said["late"] = wait(lambda f: f.get("id") == "late").get("error", {}).get("data")
    try:
        app.start()
        said["dialled"] = True
    except Exception as refused:
        said["dialled"] = str(refused)
    os.write(1, json.dumps(said).encode())
    app.close()
    app.thread.join(60)
''')


#: Beside the shipped ``base``: another agent of the person's, and one in a workspace of a shared realm.
_SEED = textwrap.dedent('''
    import json
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.harness_parts.init_commands import init_harness_store
    from hermes_cli.profiles import create_profile
    from hermes_constants import get_hermes_home
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance, mint_placed_instance
    from tests.fixtures.storage_seed import seed_messages, seed_session

    init_harness_store()  # as the embedded serve's start does
    realm = RealmStore().create(name="Team", server_id="server")
    team = WorkspaceStore().create(name="Team", realm_id=realm.id)
    create_profile("mochi", no_alias=True, no_skills=True)
    AgentStore().save(AgentPersona(id="mochi", display_name="Mochi", role="agent", hermes_profile="mochi"))
    seats = {"base": mint_instance("base").id, "neko": mint_instance("neko_supervisor").id}  # both shipped
    seats["mochi"] = mint_placed_instance("mochi", workspace_id=team.id).id
    # An app updated from the old engine: both agents' chats lie in the first agent's store, the chat head's.
    with open_persistence(profile_scope(home=get_hermes_home())) as db:
        for name in ("base", "neko"):
            old = f"persona_chat_{seats[name]}_0123456789ab"
            seed_session(db, old, "agent_runtime_persona_chat", model_config={
                "client_scope": "d" * 64, "persona_id": PersonaInstanceStore().get(seats[name]).persona_id,
                "persona_instance_id": seats[name], "mission_chat_root_id": old})
            seed_messages(db, old, {"role": "user", "content": "the lighthouse"}, {"role": "assistant", "content": "yes"})
    print(json.dumps(seats))
''')


class _Touched:
    """Set by the app's process: a file it writes."""

    def __init__(self, path):
        self.path = path

    def wait(self, seconds):
        wait_until(self.path.exists, timeout=seconds, what="the app")


class _Answers:
    """Each agent's answer by what it was last told, in whatever order they ask; to SLOW none, until the test is over."""

    def __init__(self, model):
        self.model, self.says, self.over, self.brief = model, {}, threading.Event(), None

    def __bool__(self):
        return True

    def pop(self, _at):
        asked = self.model.requests[-1]
        told = str(asked["messages"][-1]["content"])
        if "SLOW" in told or "BRIEF" in told:
            return {"held": self.brief if "BRIEF" in told else self.over, "text": "late"}
        answer = next((answer for words, answer in self.says.items() if words in told), "done")
        return {"text": answer.format(agent=asked["model"].removesuffix("-model"))}


@pytest.fixture(scope="module")
def kept():
    """The one app the file's tests look at: its first life takes 25 s."""
    lives = {}
    yield lives
    if lives:
        lives["model"].script.over.set()
        lives["model"].close()


@pytest.fixture
def first_life(kept, tmp_path_factory):
    """``(env, model, what the app's first life said)``, for whichever test asks first."""
    if "said" not in kept:
        env, model = _phone_home(tmp_path_factory.mktemp("phone"))
        kept.update(env=env, model=model)
        model.script.says.update({"hello": "hi from {agent}", "go on": "still here", "from the computer": "{agent} again",
                                  "after the kill": "ran after the kill"})
        code, kept["said"] = _life(env, "first")
        assert code == 9
    return kept["env"], kept["model"], kept["said"]


def _phone_home(tmp_path):
    """``(env, model)``: a signed-in account's folder as a phone lays it out, with three agents, each its own model and
    key. The process's home is the first agent's own; nothing is written in the account's root folder."""
    # Its homes are too deep for a socket path: upstream turns to /tmp.
    model, named = _Model(), configure_app_folder(tmp_path / "app", {}, namespace="acct-" + "a" * 16)
    home = Path(named["HERMES_HOME"])
    assert home.parent.name == "profiles"
    env = {**os.environ, **named, "HOME": str(tmp_path), "NO_PROXY": "127.0.0.1,localhost",
           "HERMES_KANBAN_DISPATCH_IN_GATEWAY": "0", "HERMES_SESSION_OWNER_CHATS": "1"}
    phone = load_profile("bundled-phone")
    env["OMITTED"] = json.dumps([top for row in phone.omitted_distributions for top in row["imports"]])
    seeded = subprocess.run([sys.executable, "-c", _SEED], env=env, check=True, timeout=120, stdout=subprocess.PIPE, text=True)
    env["SEATS"] = seeded.stdout.splitlines()[-1]
    for agent in json.loads(env["SEATS"]):
        config = {"model": {"provider": "custom", "base_url": model.base_url, "default": f"{agent}-model",
                            "api_key": "${AGENT_KEY}", "context_length": 128000}}
        (home.parent / agent / ".env").unlink(missing_ok=True)  # seeded with no host store bound
        if agent == home.name:  # the one config Eternia writes the phone's switches into
            config = apply_to_config(phone, config)
        (home.parent / agent / "config.yaml").write_text(safe_dump(config), encoding="utf-8")
    model.keys, handler = set(), model.server.RequestHandlerClass  # (the model asked, the key it was asked with)
    post = handler.do_POST

    def do_POST(request):
        body = request.rfile.read(int(request.headers["Content-Length"]))
        model.keys.add((json.loads(body)["model"], request.headers["Authorization"]))
        request.rfile = io.BytesIO(body)
        post(request)

    handler.do_POST, model.script = do_POST, _Answers(model)
    model.script.brief = _Touched(tmp_path / "brief_over")
    env["BRIEF_OVER"] = str(model.script.brief.path)
    return env, model


def _life(env, *args) -> tuple[int, dict]:
    done = subprocess.run([sys.executable, "-c", _LIFE, *args], env=env, capture_output=True, text=True, timeout=100, check=False)
    print(done.stderr[-6000:])  # shown when the case fails
    answers = [line for line in done.stdout.splitlines() if line.startswith("{")]
    assert answers, (done.returncode, done.stdout[-3000:])
    return done.returncode, json.loads(answers[-1])


def test_every_agent_of_the_account_chats_with_the_person_and_with_a_granted_computer(first_life):
    """The app's whole serve, its real call listener and a computer holding the phone's grant."""
    env, model, said = first_life
    agents = json.loads(env["SEATS"])
    assert said["idle"]["answered"] and not said["idle"]["chats"]  # nothing ran, with no socket to ask
    assert not [address for address in said["bound"] if "control" in address]  # an app may have no place for it
    assert said["texts"] == {agent: f"hi from {agent}" for agent in agents}
    for agent, seat in agents.items():  # the phone knows which agent works
        listed = said["running"][agent]["rows"]  # with the turns that ended a moment ago, whose ids are other agents' too
        assert {row["owner"]["persona_instance_id"] for row in listed} == {seat}, agent
        assert [row["status"] for row in listed if not row.get("finished_at")] == ["running"], agent
    # Every agent's message had the same id: a Stop by it reaches nobody's turn, one by the row's id its own alone.
    assert said["shared"] == "not_found" and said["left"] == sorted(said["chats"][agent] for agent in ("base", "mochi"))
    assert [request["model"] for request in model.requests][:3] == [f"{agent}-model" for agent in agents]
    # MUTATION: let only a stamp hold the switched-off tools, and every agent but the first is offered a terminal.
    for request in model.requests:
        offered = {tool["function"]["name"] for tool in request.get("tools") or ()}
        assert not offered & {"terminal", "execute_code", "delegate_task", "browser_exec"}, request["model"]
    assert said["old"] == {agent: [1, "still here"] for agent in ("base", "neko")}
    assert model.keys == {(f"{agent}-model", f"Bearer {agent}-key") for agent in agents}
    # The rest of the app stays in the first agent's home; a read that names nobody's secrets is refused.
    assert (said["home"], said["secret"]) == (env["HERMES_HOME"], ["base-key", "refused"])

    assert said["greeted"] == 1 and said["ran"] == {agent: f"{agent} again" for agent in agents}
    for agent in agents:  # one account's chats, whichever device made them; another's is not listed
        old = [f"persona_chat_{agents[agent]}_0123456789ab"] if agent in said["old"] else []
        old += [said["automated"], said["typed"]] if agent == "base" else []
        assert sorted(said["listed"][agent]) == sorted([said["chats"][agent], said["far"][agent], *old])
    assert said["refused"] == ["conversation_owner_changed"] * 2 + ["profile_not_available"] * 2
    assert said["stored"] == said["started"] == []
    # MUTATION: dial as the host owner, and a computer's turns reach the phone's app tools as the person holding it.
    assert json.loads(said["for"].removeprefix("auth:v1:"))[::2] == ["eternia-device", "d" * 64]
    assert said["ended"] == ["unpaired"] and not said["late"]  # another person signed in on the phone
    assert said["left_waiting"] == [True, ["queued"]]  # and what the computer had waiting does not start
    with sqlite3.connect(Path(env["HERMES_HOME"]).parents[1] / "state.db") as root:  # the owner's own, as on a desktop
        assert root.execute("SELECT count(*) FROM sessions").fetchone() == (0,)


def test_a_chat_runs_on_the_pipe_and_a_kill_settles_only_what_no_person_sent(first_life):
    """The second life's first connections keep closing: they end with their reason, and the next line starts afresh."""
    env, model, first = first_life
    code, second = _life(env, "second", first["automated"], first["typed"], first["far"]["base"])
    assert second["automated"] == {}  # the lost automated message is over, so the one behind it ran
    # Not by its place: an agent's afterwork asks the model too.
    assert any("after the kill" in str(asked["messages"][-1]["content"]) for asked in model.requests)
    assert second["typed"] == {"u-slow": "unknown", "after-" + first["typed"]: "queued"}  # a person is asked first
    # MUTATION: take an app that names no account for one that lends, and the computer's waiting message starts.
    assert second["lent"]
    assert second["late"] == {"reason": "authority_unavailable"} and "closed" in str(second["dialled"])  # signed out
    assert code == 0
    assert second["closed"]["data"] == {"reason": "authority_unavailable"} and "kept closing" in second["closed"]["message"]
    assert len(second["waits"]) == 3 and all(waited > least for waited, least in zip(second["waits"], (0.45, 0.95, 1.95)))
