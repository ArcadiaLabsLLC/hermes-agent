"""``runtime.persona.list`` and ``runtime.persona.instance.list`` read each fact once per question and keep nothing.

Who asks before whom changes no answer, and a change by anybody, a right taken away too, shows at the next question.
"""

from __future__ import annotations

import json
import os
from contextlib import nullcontext
from itertools import permutations

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agents.locations import persona_instance_path
from agent_runtime.agent_views import template_listing
from agent_runtime.rpc_methods import agent_reads
from agent_runtime.serve_methods.serve_rpc import caller_scope
from agent_runtime.vocabulary import one_reading
from tests.agent_runtime.test_read_accounts import MEMBER, STRANGER, TEAM, call, result, world  # noqa: F401 - fixture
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
