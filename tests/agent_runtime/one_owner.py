"""One running session owner for a whole test file: ``persona_turns`` as in ``session_owner``, but each test
gets a new agent (its own profile ``neko<N>``, store, model and sign-in) served by the owner the file's first test
started. A file takes it by importing both fixtures from here; ``home_of(persona_id)`` names a profile's home.

An owner takes 3 to 10 s to start, an agent on a running one 1 to 2 s. The new profile is served the way ``hermes profile
create`` has a running gateway take one in. A test that stops the owner, or starts one of its own (``_Authority(home)``),
may: the next test then gets a new one. Never delete a served agent's folder. The tests of a file share the install root
(its config is put back after each) and what the owner holds for every agent: mark a test ``@own_owner`` that reads all
of either (each chat in the chat head, every call the owner waits on), or needs its profile to be called ``neko``.
"""

from __future__ import annotations

import copy
import os
import subprocess
import sys
import time

import pytest

from tests.agent_runtime import session_owner as policy

_OWNER = policy._Authority
_SAVED = ("config.yaml", ".env", "auth.json")
_made = 0  # agents made in this process: a name is served once


def own_owner(test):
    """The next test after it shares the owner this one started."""
    test.own_owner = True
    return test


def _text(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


class _SharedOwner:
    def __init__(self, base):
        self.base, self.authority, self.settings, self.install, self.agent = base, None, {}, None, None

    @property
    def runs(self):
        return self.authority is not None and self.authority.thread.is_alive()

    def install_root(self):
        """The running owner's install, or a new one: a stopped owner leaves its lock behind."""
        if not self.runs:
            self.install, self.settings = self.base / f"install{_made}", {}
            self.install.mkdir()
        return self.install

    def serve(self, home):
        """The owner with ``home`` among the agents it serves: the running one, or a new one."""
        if not self.runs:
            self.settings = {name: _text(self.install / name) for name in _SAVED}
            self.authority = _OWNER.running = _OWNER(home)
            return self.authority
        running = copy.copy(self.authority)
        runner = running.held["runner"]
        running.run(runner.reconcile_served_profiles(reason="control-socket"))
        running.home, running.identity = home, {"user_id": "test"}
        running.held = {"runner": runner, "authority": next(
            a for a in runner.session_authorities if str(a.profile_id) == str(home))}
        return running

    def put_back(self):
        """The install's own settings as the owner found them."""
        for name, text in self.settings.items():
            held = self.install / name
            if text is None:
                held.unlink(missing_ok=True)
            elif _text(held) != text:
                held.write_text(text, encoding="utf-8")

    def keep_agent(self, authority, model, persona, config):
        """For the next test of a file that says ``ONE_AGENT``: its first turn takes a second less, its set-up one more."""
        self.agent = authority, model, persona, config, self.base / f"store{_made}"

    def agent_again(self, monkeypatch):
        import gateway.run_api as run_api

        authority, model, persona, config, store = self.agent
        policy._environment(monkeypatch, self.install, store)
        monkeypatch.setattr(run_api, "_ACTIVE_RUNNER", authority.held["runner"])
        authority.identity, model.script = {"user_id": "test"}, []
        model.requests.clear()
        yield authority, model, persona
        _runs_out(authority, model)
        (authority.home / "config.yaml").write_text(config, encoding="utf-8")
        self.put_back()

    def close(self):
        if self.agent:
            self.agent[1].close()
            self.agent = None
        if self.runs:
            self.authority.close()


@pytest.fixture(scope="module")
def shared_owner():
    owner = _SharedOwner(policy.in_memory())
    yield owner
    owner.close()


def _runs_out(authority, model, seconds=5):
    """What the test left running gets the model's plain answer and ends: with no model it asks again and again, half a
    minute long, in the process the next tests' turns run in."""
    from gateway.run_active_work_verb import active_work_verb

    if not authority.thread.is_alive():
        return
    model.script, work = [], active_work_verb(authority.held["runner"], authority.loop)
    end = time.monotonic() + seconds
    while work({"profile": authority.home.name})["active_work"] and time.monotonic() < end:
        time.sleep(0.1)


@pytest.fixture
def persona_turns(shared_owner, monkeypatch, request):
    """``(authority, model, persona)``: persona ``neko`` owns a profile of this test's own; an indirect parameter is more
    of the profile's config."""
    import gateway.run_api as run_api

    global _made
    more, alone = getattr(request, "param", ""), getattr(request.function, "own_owner", False)
    elsewhere = policy._Authority is not _OWNER  # ``start_owner``: the owner is a process of its own
    if alone or elsewhere:
        shared_owner.close()
    keeps = getattr(request.module, "ONE_AGENT", False) and not (more or alone or elsewhere)
    if keeps and shared_owner.runs and shared_owner.agent:
        yield from shared_owner.agent_again(monkeypatch)
        return
    _made += 1
    policy._environment(monkeypatch, shared_owner.install_root(), shared_owner.base / f"store{_made}")
    model = policy._Model()
    home, persona = policy._neko(model, more, "neko" if alone or elsewhere else f"neko{_made}")
    config = (home / "config.yaml").read_text(encoding="utf-8")
    if elsewhere:
        yield policy._Authority(home), model, persona
    else:
        authority = shared_owner.serve(home)
        monkeypatch.setattr(run_api, "_ACTIVE_RUNNER", authority.held["runner"])
        yield authority, model, persona
        _runs_out(authority, model)
        if keeps:
            shared_owner.keep_agent(authority, model, persona, config)
            shared_owner.put_back()
            return
    model.close()
    shared_owner.put_back()


def owner_process(base):
    """The gateway of this process's install root in a disposable child of its own, once it answers. Its Hermes home and
    its HOME are both under ``base``; whoever started it kills it."""
    from hermes_cli.gateway_runtime import attachable, discover_gateway_endpoint
    from hermes_constants import get_hermes_home

    (base / "home").mkdir(exist_ok=True)
    with (base / "owner.log").open("ab") as log:
        child = subprocess.Popen([sys.executable, "-m", "gateway.run"], stdout=log, stderr=log,
                                 env={**os.environ, "HOME": str(base / "home")})
    for _ in range(600):
        if attachable(discover_gateway_endpoint(get_hermes_home())):
            return child
        assert child.poll() is None, (base / "owner.log").read_text(encoding="utf-8")[-3000:]
        time.sleep(0.1)
    child.kill()
    raise AssertionError("the owner never answered")


class _World:
    """An install, its store and one model, with the owner of its chats in a process of its own."""

    def __init__(self, base):
        self.base, self.model, self.home, self.owner, self.tests = base, None, None, None, 0

    def enter(self, monkeypatch):
        """This test's process belongs to the install; True for the first test, which makes what must be there before
        ``start``."""
        (self.base / "install").mkdir(exist_ok=True)
        policy._environment(monkeypatch, self.base / "install", self.base / "store")
        monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
        self.tests += 1
        if self.model is None:
            self.model = policy._Model()
            self.home, _persona = policy._neko(self.model)
            return True
        self.model.script, _asked = [], self.model.requests.clear()
        return False

    def start(self):
        self.owner = owner_process(self.base)

    def kill(self):
        self.owner.kill()
        self.owner.wait()


@pytest.fixture(scope="module")
def world():
    """One owner process for a file: to start one takes 12 to 30 s, a turn about one. Agent ``neko`` is there; every
    test uses chats of its own and leaves nothing running."""
    held = _World(policy.in_memory())
    yield held
    if held.owner is not None:
        held.kill()
    if held.model is not None:
        held.model.close()
