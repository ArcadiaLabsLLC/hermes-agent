"""``runtime.persona.list`` and ``runtime.persona.instance.list`` read each fact once per question and keep nothing.

Who asks before whom changes no answer, and a change by anybody, a right taken away too, shows at the next question.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import nullcontext
from itertools import permutations
from pathlib import Path

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agents.locations import persona_instance_path
from agent_runtime.agent_views import template_listing
from agent_runtime.rpc_methods import agent_reads
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.vocabulary import one_reading
from tests import home_io_guard
from tests.agent_runtime.test_read_accounts import MEMBER, STRANGER, TEAM, _install, call, result, world  # noqa: F401 - fixture
from tests.agent_runtime.test_serve_rpc_agent_create import _call as create, _params, _seed_workspace
from tests.agent_runtime.test_serve_rpc_agent_create import dev_persona, qa_persona  # noqa: F401 - fixtures

LISTS = ("runtime.persona.list", "runtime.persona.instance.list")


def _all(order=(None, MEMBER, STRANGER)):
    return {(account, method): result(account, method) for account in order for method in LISTS}


def test_each_account_is_told_the_same_whoever_asked_before_it(world, monkeypatch):  # noqa: F811
    with monkeypatch.context() as read_every_time:
        for module in (agent_reads, template_listing):
            read_every_time.setattr(module, "one_reading", nullcontext)
        told = _all()
    assert world["team"] in json.dumps(told[MEMBER, LISTS[0]]) and TEAM not in json.dumps(told[STRANGER, LISTS[0]])
    for order in permutations((None, MEMBER, STRANGER)):
        assert _all(order) == told


@pytest.mark.parametrize("method", LISTS)
def test_what_changed_shows_at_the_next_question(world, method):  # noqa: F811
    """MUTATION: keep ``question_scope``'s answers past their block and both changes stay unseen."""
    told = lambda account: json.dumps(result(account, method))
    assert world["team"] in told(MEMBER) and "personainst_teamalias" in told(None)
    world["backend"]["up"] = False  # nobody can say any more that the account may read the team's workspace
    assert world["team"] not in told(MEMBER) and world["team"] in told(None)
    # A hand edit that keeps the file's size and time.
    path = persona_instance_path(world["local"])
    before, text = path.stat(), path.read_text(encoding="utf-8")
    stored = PersonaInstanceStore().get(world["local"]).workspace_id
    other = stored[:-1] + ("x" if stored[-1] != "x" else "y")
    path.write_text(text.replace(stored, other), encoding="utf-8")
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size and other in told(None)


@pytest.mark.parametrize("method", LISTS)
def test_a_device_removed_while_its_answer_is_built_gets_none(world, monkeypatch, method):  # noqa: F811
    scan = PersonaInstanceStore.scan_all

    def removed_meanwhile(self):
        monkeypatch.setattr(caller_scope, "device_identity", lambda device: (device, None))
        return scan(self)

    monkeypatch.setattr(PersonaInstanceStore, "scan_all", removed_meanwhile)
    frame = call(MEMBER, method)
    assert "result" not in frame and world["team"] not in json.dumps(frame)


def test_a_reading_ends_with_its_question():
    from agent_runtime.vocabulary import read_once

    asked = []
    for _ in range(2):
        with one_reading():
            read_once("fact", lambda: asked.append(1))
            with one_reading():
                read_once("fact", lambda: asked.append(1))
    assert len(asked) == 2


@pytest.mark.skipif(os.name == "nt", reason="a link needs a right there")
def test_a_profile_whose_skills_are_the_shared_ones_says_so_beside_one_that_has_its_own(isolate_agent_runtime_root):
    """MUTATION: leave out of ``resolve_skill_names``' key whether they are and the second profile repeats the first."""
    from hermes_constants import get_default_hermes_root, reset_hermes_home_override, set_hermes_home_override

    from agent_runtime.agent_readiness.skill_readiness import resolve_skill_names
    from agent_runtime.install_roots import get_shared_skills_dir
    from agent_runtime.skills import HARNESS_SKILLS, install_harness_skill

    skill = sorted(HARNESS_SKILLS)[0]
    install_harness_skill(skill)
    kinds = []
    with one_reading():
        for name in ("own", "linked"):
            home = get_default_hermes_root() / "profiles" / name
            home.mkdir(parents=True)
            if name == "linked":
                (home / "skills").symlink_to(get_shared_skills_dir())
            token = set_hermes_home_override(home)
            try:
                kinds += [row["source_kind"] for row in resolve_skill_names([f"local/{skill}"])]
            finally:
                reset_hermes_home_override(token)
    assert kinds == ["shared_core", "profile_local"]


LOOKS = {"stat", "lstat", "open", "scandir", "listdir", "readlink", "access", "connect", "kill", "flock"}


def _looks(method) -> int:
    """How often one answer looks at the disk or the system: at each look a working chat may take over, and the answer
    waits for its turn again."""
    count = 0

    def see(frame, event, asked):
        nonlocal count
        if event == "c_call" and getattr(asked, "__name__", "") in LOOKS:
            guard = frame  # the tests' own guard of the real home looks beside each of them
            while guard is not None and guard.f_code is not home_io_guard.HomeIOGuard.check.__code__:
                guard = guard.f_back
            count += guard is None

    before = sys.getprofile()
    sys.setprofile(see)
    try:
        result(None, method)
    finally:
        sys.setprofile(before)
    return count


def _add(agent: str) -> dict:
    return create(_params(placement_id=agent, idempotency_key=agent))


def test_a_list_looks_a_few_times_at_the_disk_and_a_few_more_for_each_agent(qa_persona):  # noqa: F811
    """Measured 1 Jan 2027: 100 and 31 more per agent, 33 and 12 more (138 and 71, 81 and 25 before each fact was read once).
    MUTATION: let ``real_path`` ask the system each time and the figures pass their room."""
    _seed_workspace()
    _install()
    looks = {}
    for agents in (1, 5):
        for number in range(1 if agents == 1 else 4):
            assert "result" in _add(f"qa_agent_{agents}{number}")
        for method in LISTS:
            result(None, method)  # what is kept by a file's stamp is there already
            looks[method, agents] = _looks(method)
    for method, one, each in ((LISTS[0], 115, 38), (LISTS[1], 45, 17)):
        assert looks[method, 1] <= one and (looks[method, 5] - looks[method, 1]) / 4 <= each, looks


def test_a_list_asks_the_owner_once_whatever_it_shows(qa_persona, monkeypatch):  # noqa: F811
    from hermes_constants import get_default_hermes_root

    _seed_workspace()
    _install()
    for number in range(3):
        assert "result" in _add(f"qa_agent_{number}")
    asked = []
    (get_default_hermes_root() / "gateway.lock").touch()
    monkeypatch.setattr("gateway.control_socket.query_gateway_control_checked",
                        lambda _root, verb, **_how: (asked.append(verb), ({"active_work": []}, True))[1])
    for method in LISTS:
        asked.clear()
        result(None, method)
        assert asked == ["active-work"]


@pytest.mark.skipif(os.name == "nt", reason="a link needs a right there")
def test_a_real_path_is_the_systems_own(tmp_path):
    from agent_runtime.vocabulary import real_path

    (tmp_path / "a" / "deep").mkdir(parents=True)
    (tmp_path / "link").symlink_to("a/deep")
    (tmp_path / "round").symlink_to("round")
    asked = [tmp_path / name for name in ("a", "a/deep/none/at/all", "link", "link/x", "round/x", "a/deep")]
    asked = [*map(str, asked), f"{tmp_path}/link/../y", f"{tmp_path}//a/", ".", "", "/", "//", "a/b"]
    with one_reading():
        assert [real_path(each) for each in asked] == [os.path.realpath(each) for each in asked]
    (tmp_path / "link").unlink()
    with one_reading():
        assert real_path(tmp_path / "link" / "x") == str(Path(os.path.realpath(tmp_path)) / "link" / "x")


@pytest.mark.skipif(os.name == "nt", reason="a link needs a right there")
def test_the_originals_own_answers_hold_for_one_question(tmp_path):
    """MUTATION: keep ``asked_once``'s answers past the question and the moved link is not seen."""
    from agent_runtime.agent_views.asked_once import ask_once_per_question
    from gateway import runtime_ownership, status

    ask_once_per_question()
    ways = (status._canonical_hermes_home, runtime_ownership.canonical_home)
    for home in ("one", "two"):
        (tmp_path / home).mkdir()
    (tmp_path / "home").symlink_to("one")
    with one_reading():
        assert [way(tmp_path / "home") for way in ways] == [(tmp_path / "one").resolve()] * 2
        assert ways[0](tmp_path / "home") is ways[0](tmp_path / "home")
    (tmp_path / "home").unlink()
    (tmp_path / "home").symlink_to("two")
    with one_reading():
        assert [way(str(tmp_path / "home")) for way in ways] == [way(tmp_path / "two") for way in ways]
    assert ways[0](tmp_path / "home") == (tmp_path / "two").resolve()


def test_the_root_of_each_home_is_worked_out_once(tmp_path, monkeypatch):
    """The lists and the chats of other agents ask in one program, each about another home than the one before."""
    import types
    from agent_runtime.agent_views.asked_once import _keep_a_root_for_each_home

    asked = []
    constants = types.SimpleNamespace(_hermes_root_of=lambda native, env: asked.append(env) or native)
    _keep_a_root_for_each_home(constants)
    for _ in range(3):
        for home in (tmp_path / "one", tmp_path / "two"):
            assert constants._hermes_root_of(tmp_path, home) == tmp_path
    assert asked == [tmp_path / "one", tmp_path / "two"]


def test_a_busy_chats_agent_is_read_once_for_many_lists_and_each_time_for_a_guard(tmp_path, monkeypatch):
    from agent_runtime.agents.identity.persona_assignments import in_turn
    from agent_runtime.store import OwnerChat, OwnerWork
    from agent_runtime.vocabulary import PersonaInstance

    read, chat = [], OwnerChat("default", tmp_path, "a-chat")
    agents = [PersonaInstance(id=f"personainst_neko_{name}", persona_id="neko", role="agent", display_name=name,
                              runtime_root="", workspace_id="ws1") for name in ("one", "two")]
    monkeypatch.setattr(in_turn, "_named_agent", lambda chat: read.append(chat) or agents[0].id)
    monkeypatch.setattr(in_turn, "shown_work", lambda: OwnerWork((chat,)))
    monkeypatch.setattr(in_turn, "owner_work", lambda: OwnerWork((chat,)))
    for _ in range(3):
        assert in_turn.agents_in_turn(agents) == {agents[0].id}
    assert len(read) == 1
    # MUTATION: let the guard go by what a list remembers and it counts one here.
    assert [in_turn.agent_in_turn(agents[0]) for _ in range(2)] == [True, True] and len(read) == 3
    # MUTATION: let an offer ask as the guard does and ten busy chats are ten stores opened for each list.
    offers = lambda: [in_turn.agent_in_turn(agent, offered=True) for agent in agents]
    assert offers() == [True, False] and len(read) == 3
    monkeypatch.setattr(in_turn, "owner_work", lambda: OwnerWork())  # the turn ended: no second old
    assert offers() == [False, False]
    monkeypatch.setattr(in_turn, "owner_work", lambda: OwnerWork((chat,)))

    def moved_while_it_is_read(chat):
        in_turn.chats_agent_changed()
        return agents[0].id

    in_turn.chats_agent_changed()
    monkeypatch.setattr(in_turn, "_named_agent", moved_while_it_is_read)
    offers()
    monkeypatch.setattr(in_turn, "_named_agent", lambda chat: agents[1].id)
    assert offers() == [False, True]


def test_a_profile_whose_chats_run_here_is_running_without_a_look(tmp_path, monkeypatch):
    import types
    from agent_runtime.agent_views import template_listing
    from agent_runtime.store import owner_runs_here

    here, looked = tmp_path / "here", []
    monkeypatch.setattr(template_listing, "resolve_persona_profile",
                        lambda owner: types.SimpleNamespace(readiness="ready", profile_home=owner))
    monkeypatch.setattr("gateway.status.resolve_gateway_liveness",
                        lambda **how: looked.append(how["profile_dir"]) or types.SimpleNamespace(running=False))
    gateway = types.SimpleNamespace(session_authorities=types.SimpleNamespace(
        for_home=lambda home: gateway if home == here else None))
    try:
        for running, said in (((gateway, None), True), (None, False)):
            owner_runs_here(types.SimpleNamespace(running=lambda running=running: running))
            assert template_listing._gateway_running(here, {}) is said
        owner_runs_here(types.SimpleNamespace(running=lambda: (gateway, None)))
        assert template_listing._gateway_running(tmp_path / "other", {}) is False
    finally:
        owner_runs_here(None)
    assert looked == [here, tmp_path / "other"]
