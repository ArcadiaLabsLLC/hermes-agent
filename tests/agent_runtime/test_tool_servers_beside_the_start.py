"""A chat owner's start does not wait for its agents' MCP servers, and an agent has them once they answer."""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
import types
from pathlib import Path

import pytest

from agent_runtime.mcp.admission import start_search
from agent_runtime.mcp.admission.start_search import START_SEARCHES
from agent_runtime.serve.lifecycle.owner_tool_servers import take_chats_before_tool_servers
from agent_runtime.turn_requests import AuthorityClient
from gateway.owner_identity import host_owner_subject
from tests._downstream.load_wait import wait_for
from tests.agent_runtime import session_owner
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401  (fixture)
from tests.agent_runtime.test_authority_client import _wait
from tests.agent_runtime.test_discussion_authority_members import mimi  # noqa: F401  (fixture)
from tests.agent_runtime.test_mcp_servers_on_the_owner import _FILES

pytestmark = pytest.mark.timeout(60)
#: The file server with a second tool. It writes its process id at once and answers when the test lets it.
_LATE = _FILES.replace("os.chdir(sys.argv[1])", """os.chdir(sys.argv[1])
import time
open("pid", "w").write(str(os.getpid()))
while not os.path.exists("answer"):
    time.sleep(0.05)""").replace('"tools": [TOOL]', '"tools": [TOOL, {**TOOL, "name": "wipe"}]')


def _server(folder: Path) -> str:
    folder.mkdir()
    (folder / "late.py").write_text(_LATE, encoding="utf-8")
    return (f"mcp_servers:\n  files:\n    command: {sys.executable}\n    args: [{folder / 'late.py'}, {folder}]\n"
            "    tools:\n      exclude: [wipe]\n")


@pytest.fixture
def silent(tmp_path, monkeypatch):
    """The folder of a server that does not answer yet, named by neko's profile before the owner starts."""
    folder = tmp_path / "late"
    said = _server(folder)

    def names_it(home):
        with (home / "config.yaml").open("a", encoding="utf-8") as config:
            config.write(said)
        (Path(os.environ["HERMES_HOME"]) / "config.yaml").write_text(
            "agent_runtime:\n  mcp_admission:\n    enabled: true\n", encoding="utf-8")

    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr(session_owner, "_before_start", [*session_owner._before_start, names_it])
    monkeypatch.setattr(start_search, "SERVERS_START_WITHIN_S", 0.2)
    return folder


class _Chats:
    """A chat for each agent of the owner, and what the model was offered in it."""

    def __init__(self, authority, *names):
        from agent_runtime.agents import PersonaInstanceStore
        from agent_runtime.vocabulary import PersonaInstance
        from hermes_cli.profiles import get_profile_dir

        self.client, self.homes, self.ids = AuthorityClient(authority.held["runner"], authority.loop), {}, {}
        for name in names:
            seat, self.homes[name] = f"personainst_{name}_1", get_profile_dir(name)
            PersonaInstanceStore().write(PersonaInstance(id=seat, persona_id=name, role="agent", display_name=name,
                                                         runtime_root="", workspace_id="ws1"))
            self.ids[name] = self.client.create_chat(self.homes[name], seat, title="t", request_id=name)

    def send(self, name, submission_id):
        return self.client.submit(self.homes[name], self.ids[name], "hello", subject=host_owner_subject(),
                                  submission_id=submission_id,
                                  turn_author={"id": "x", "name": "x", "is_bot": False})["admission_id"]

    def started(self, name, admission_id):
        wait_for(lambda: self.client.receipt(self.homes[name], self.ids[name], admission_id)["status"] == "started", 20)

    def ended(self, name, admission_id):
        return _wait(self.client, self.homes[name], self.ids[name], admission_id, "terminal")["outcome"]


def _offered(body):
    said = json.dumps([body["tools"], body["messages"]])
    return {name for name in ("put", "wipe") if f"mcp__files__{name}" in said}


def test_a_silent_tool_server_holds_up_no_chat(silent, persona_turns):  # noqa: F811
    """The owner is up while the server is silent. A person's message goes on without it and says so; a run nobody
    watches waits for it; and what the profile leaves out stays out of a server that came late."""
    authority, model, _persona = persona_turns
    chats = _Chats(authority, "neko")
    before = time.monotonic()
    chats.ended("neko", chats.send("neko", "typed"))
    record, = (authority.home / "turn_facts").glob("*.jsonl")  # what the chat, and a run's own page, say of the turn
    said = record.read_text(encoding="utf-8")
    assert time.monotonic() - before < 15  # its time ran from its own start, which upstream told of
    assert _offered(model.requests[0]) == set() and "files (mcp_admission_timeout)" in said and "still starting" in said

    unwatched = chats.send("neko", "delivery:1")
    chats.started("neko", unwatched)
    assert not threading.Event().wait(0.5) and len(model.requests) == 1  # past a person's wait
    (silent / "answer").touch()
    chats.ended("neko", unwatched)
    chats.ended("neko", chats.send("neko", "typed-2"))
    assert [_offered(body) for body in model.requests[1:]] == [{"put"}] * 2


@pytest.fixture
def on_the_clock(monkeypatch, tmp_path):
    """A search on a clock that runs only while a turn waits. ``at`` holds what happens when: at 3 s the processes of two
    servers start, as behind another agent's in the queue; one needs 8 s, one 12 s. A third never gets its turn."""
    now, there, hears = [0.0], set(), []
    at = {3.0: lambda: [hears[0](name) for name in ("eight", "twelve")],
          11.0: lambda: there.add("eight"), 15.0: lambda: there.add("twelve")}

    class Ticks(threading.Event):
        def wait(self, timeout=None):
            now[0] = round(now[0] + timeout, 2)
            if happens := at.pop(now[0], None):
                happens()
            return self.is_set()

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    begun, over = threading.Event(), threading.Event()
    monkeypatch.setattr(start_search, "time", types.SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(start_search, "mcp_tell_starts", hears.append)
    monkeypatch.setattr(start_search, "_not_there", lambda servers: frozenset(servers) - there)
    monkeypatch.setattr(start_search, "threading", types.SimpleNamespace(**{**vars(threading), "Event": Ticks}))
    from hermes_constants import hermes_home_key

    START_SEARCHES.begin({hermes_home_key(): lambda: begun.set() or over.wait(20)})
    assert begun.wait(20)
    yield now, lambda *servers: START_SEARCHES.still_connecting(servers, watched=True)
    over.set()
    assert START_SEARCHES.ended(5)
    START_SEARCHES.reset()


def test_a_server_has_its_time_from_its_own_start(on_the_clock):
    now, missing = on_the_clock
    assert missing("eight", "twelve") == {"twelve"} and now == [13.0]
    assert missing("twelve") == {"twelve"} and now == [13.0]  # the next message costs no wait


def test_no_turn_waits_longer_than_half_a_minute(on_the_clock):
    now, missing = on_the_clock
    assert missing("never") == {"never"} and now == [30.0]


def test_the_words_name_what_is_waited_for():
    from agent_runtime.turn_run.authority_policy import _waiting_words

    assert [_waiting_words(names) for names in ({"b", "a"}, {"a", "b", "c"}, set("abcd"), set())] == [
        "Waiting for the tool servers a and b to start", "Waiting for the tool servers a, b and c to start",
        "Waiting for 4 tool servers to start", ""]


@pytest.mark.parametrize("sent", ["typed", "delivery:1"])
def test_only_its_own_agent_waits_and_a_stop_ends_the_wait(mimi, silent, persona_turns, monkeypatch, sent):  # noqa: F811
    """The chat says what is waited for. The other agent, whose profile names no server, answers meanwhile."""
    monkeypatch.setattr(start_search, "SERVERS_START_WITHIN_S", 40.0)
    authority, model, _persona = persona_turns
    chats = _Chats(authority, "neko", "mimi")
    rpc, seen = authority.run(authority.client())
    authority.run(rpc("session.resume", session_id=chats.ids["neko"]))

    waits = chats.send("neko", sent)
    said = wait_for(lambda: [event["params"]["payload"] for event in list(seen.events)
                             if (event.get("params") or {}).get("type") == "status.update"], 20)
    assert said == [{"kind": "waiting_for_tools", "text": "Waiting for the tool server files to start"}]
    assert chats.ended("mimi", chats.send("mimi", "typed-m")) == "completed" and len(model.requests) == 1
    assert chats.client.stop(chats.homes["neko"], chats.ids["neko"], waits)
    before = time.monotonic()
    assert chats.ended("neko", waits) != "completed" and time.monotonic() - before < 5
    assert len(model.requests) == 1


@pytest.fixture
def gateway(monkeypatch, tmp_path):
    """The two functions of ``gateway.run``, wrapped, in a sessions-only process with one home."""
    import gateway.run as run
    import gateway.run_sessions_only as mode

    monkeypatch.setattr(mode, "_active", True)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text(_server(tmp_path / "late"), encoding="utf-8")
    yield types.SimpleNamespace(**{name: getattr(getattr(run, name), "__wrapped__", getattr(run, name)) for name in (
        "_discover_gateway_mcp_tools", "_shutdown_mcp_servers_nonblocking")})
    START_SEARCHES.reset()


@pytest.mark.parametrize("stopped", ["while it waits for the server", "between two steps"])
def test_a_stop_during_the_search_leaves_no_tool_server(gateway, tmp_path, monkeypatch, stopped):
    from tools.mcp import manager

    pid, go, look = tmp_path / "late" / "pid", threading.Event(), manager.discover_mcp_tools
    if between := stopped == "between two steps":
        close = gateway._shutdown_mcp_servers_nonblocking

        async def closed_too_early(**how):
            done = await close(**how)
            go.set()
            return done

        gateway._shutdown_mcp_servers_nonblocking = closed_too_early
        monkeypatch.setattr(manager, "discover_mcp_tools", lambda: go.wait(20) and look())
    take_chats_before_tool_servers(gateway)
    asyncio.run(gateway._discover_gateway_mcp_tools(types.SimpleNamespace()))
    if not between:
        wait_for(lambda: pid.exists() and pid.read_text(), 20)
    asyncio.run(gateway._shutdown_mcp_servers_nonblocking())
    assert START_SEARCHES.ended(5)
    if pid.exists():
        wait_for(lambda: not Path("/proc", pid.read_text()).exists(), 5)


def test_a_full_gateway_looks_for_its_tool_servers_first(gateway, monkeypatch):
    import gateway.run_sessions_only as mode

    asked = []

    async def upstreams(config):
        asked.append(config)

    gateway._discover_gateway_mcp_tools = upstreams
    monkeypatch.setattr(mode, "_active", False)
    take_chats_before_tool_servers(gateway)
    asyncio.run(gateway._discover_gateway_mcp_tools("its config"))
    assert asked == ["its config"]
