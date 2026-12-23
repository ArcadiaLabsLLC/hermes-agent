"""Neko's computer and Mika's, paired, each a real serve with its chat owner: ``two_computers``, and the snippets a test runs
in one of them. A file's tests share the pair: a boot, a pairing and two owner starts are 20 to 40 s. Each test gets a new
script on the one model, and both agents' settings as they were; the chats of the tests before it stay."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from tests.agent_runtime._serve_fixtures import _Install, boot_together, stop_together, together
from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script
from tests.agent_runtime.session_owner import _Model, _signed_in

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
from agent_runtime.turn_requests import AuthorityClient
name, text = sys.argv[1:]
client, home = AuthorityClient(), get_profile_dir(name)
chat = client.create_chat(home, f"personainst_{name}_1", title="t", request_id=text)
client.submit(home, chat, text, subject=host_owner_subject(), submission_id=text, turn_author={"id": "you", "name": "You"})
print(json.dumps({"chat": chat}))
"""
#: What the chats of this install wait on a person for.
_WAITING = """
import json
from agent_runtime.turn_requests import AuthorityClient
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
#: The owner that a computer's first chat would start.
_START_OWNER = """
from hermes_cli.gateway_runtime import ensure_gateway_runtime
from hermes_constants import get_hermes_home
ensure_gateway_runtime(get_hermes_home(), idle_exit=True, sessions_only=True)
"""


class _Pair:
    """The two computers, booted and paired, their owners starting. ``there`` is Mika's address for an agent of Neko's."""

    def __init__(self, folder):
        self.model, self.agents = _Model(), dict(neko=_Install("A", folder / "a"), mika=_Install("B", folder / "b"))
        self.answers, self.config = self.model.server.RequestHandlerClass, _signed_in(self.model)
        self.computers = a, b = list(self.agents.values())
        for computer in self.computers:
            computer.env.update(HERMES_SESSION_OWNER_CHATS="1", NO_PROXY="127.0.0.1,localhost",
                                HERMES_DISABLE_LAZY_INSTALLS="1", HERMES_KANBAN_DISPATCH_IN_GATEWAY="0")
        for code, output in together(*(lambda name=name, on=on: on.python(_SEAT, name, self.config)
                                       for name, on in self.agents.items())):
            assert code == 0, output
        boot_together(self.computers)
        self.owners = [ThreadPoolExecutor(1).submit(computer.python, _START_OWNER) for computer in self.computers]
        try:
            self.there = self._pair(a, b)
        except BaseException:
            self.end()
            raise

    @staticmethod
    def _pair(a, b):
        from tests.agent_runtime.test_gateway_peer_two_roots_e2e import _bound_machine, _join

        _acks, (code, output) = together(lambda: _join(a, b), lambda: a.python(
            "from agent_runtime.install_roots import here\nfrom agent_runtime.vocabulary import Kind\n"
            "print(here().get(Kind.NAMESPACE))"))
        assert code == 0, output
        return f"machine:{_bound_machine(a, b)}/namespace:{output.split()[-1]}/persona-instance:personainst_mika_1"

    def new_script(self):
        self.model.requests.clear()
        self.model.server.RequestHandlerClass = self.answers
        for name, computer in self.agents.items():
            config = computer.base / "home" / "profiles" / name / "config.yaml"
            if config.read_text(encoding="utf-8") != self.config:
                config.write_text(self.config, encoding="utf-8")
        return _Script(self.model)

    def end(self):
        for owner in self.owners:
            owner.result()
        stop_together(self.computers)
        together(*(lambda on=on: on.python(_END_OWNER) for on in self.computers))
        self.model.server.shutdown()

    def owner_logs(self) -> str:
        """The last lines each computer's chat owner wrote: an owner that died says why only there."""
        told = []
        for name, computer in self.agents.items():
            home = computer.base / "home"
            for log in sorted([*home.glob("logs/gateway*.log"), *home.glob("profiles/*/logs/gateway*.log")]):
                lines = log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
                told.append("\n".join([f"--- {name}: {log.relative_to(home)}", *lines]))
        return "\n".join(told) or "no owner wrote a log"


@pytest.fixture
def two_computers(request, tmp_path_factory):
    """``(a, b, script, there)``. The pair boots inside the first test that asks, whose environment holds no credential of
    this machine's, and ends with the file. The owners' last lines are printed after each test: pytest shows them
    only beside a failure."""

    file = request.node.getparent(pytest.Module)
    if (pair := getattr(file, "two_computers", None)) is None:
        pair = file.two_computers = _Pair(tmp_path_factory.mktemp("pair"))
        file.addfinalizer(pair.end)
    yield *pair.computers, pair.new_script(), pair.there
    print(pair.owner_logs())
