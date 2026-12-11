"""The fork feature map's inputs hold: every fork file has one owner, every sort verdict names its why.

Generator: ``scripts/fork_feature_map.py``; source ``docs/agent-runtime-harness/reference/fork-features.yaml``;
row ``RT-PKG-ONE-MAP-SAYS-WHAT-EACH-FORK-FEATURE-DOES-WHERE-IT-WILL-LIVE-AND-WHICH-FILES-IT-OWNS``.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from scripts import fork_feature_map as fmap

pytestmark = pytest.mark.gate


def _owner(oid: str, *paths: str) -> fmap.Owner:
    return fmap.Owner(oid, oid, "", oid.split(".")[0], list(paths), [], [])


def test_two_globs_naming_one_file_is_owned_twice():
    owners = [_owner("a", "pkg/chat_*.py"), _owner("b", "pkg/*_turn.py")]

    _taken, problems, _used = fmap.assign(["pkg/chat_turn.py"], owners)

    assert problems == ["pkg/chat_turn.py: owned twice, by a (pkg/chat_*.py) and b (pkg/*_turn.py)"]


def test_an_exact_path_beats_a_glob_and_a_glob_beats_a_folder():
    owners = [_owner("folder", "pkg/"), _owner("glob", "pkg/chat_*.py"), _owner("exact", "pkg/chat_turn.py")]

    taken, problems, _used = fmap.assign(["pkg/chat_turn.py", "pkg/chat_list.py", "pkg/other.py"], owners)

    assert problems == []
    assert {p: o.id for p, o in taken.items()} == {
        "pkg/chat_turn.py": "exact", "pkg/chat_list.py": "glob", "pkg/other.py": "folder"}


def test_the_worse_kind_wins_and_dead_says_why():
    entries, problems = fmap.load_sort(
        "sorts:\n"
        "  - {paths: [pkg/], kind: good, why: fine}\n"
        "  - {paths: [pkg/old.py], kind: dead, dead: legacy, into: pkg/new.py, why: old way}\n"
        "  - {paths: [pkg/gone.py], kind: dead, why: nothing reaches it}\n")
    verdict, _ = fmap.apply_sort(["pkg/old.py", "pkg/new.py"], entries)

    assert problems == ["sort ['pkg/gone.py']: a dead entry says why with dead: unreached or legacy"]
    assert verdict["pkg/old.py"].action == "delete-dead: legacy → pkg/new.py"
    assert verdict["pkg/new.py"].action == "move whole"


def test_the_map_inputs_check_clean():
    assert fmap.draw().problems == []


def test_every_upstream_file_has_one_area():
    areas, shape = fmap.load_areas(
        "areas:\n"
        "  - {id: agent, name: Agent, does: runs turns, door: agent/__init__.py, paths: [agent/, run_agent.py]}\n"
        "  - {id: tools, name: Tools, does: model tools, door: tools/__init__.py, paths: [tools/, toolsets.py]}\n")

    area_of, problems = fmap.assign_areas(["agent/loop.py", "run_agent.py", "tools/x.py", "cli.py"], areas)

    assert shape == []
    assert {p: o.id for p, o in area_of.items()} == {"agent/loop.py": "agent", "run_agent.py": "agent",
                                                      "tools/x.py": "tools"}
    assert problems == ["tools: path 'toolsets.py' owns no upstream file", "cli.py: an upstream file no area owns"]


def test_a_same_job_group_names_only_real_hermes_losers():
    groups, problems = fmap.load_same_jobs(
        "groups:\n"
        "  - id: g\n    side: fork\n    sort: twice\n    job: j\n    keeps: pkg/a.py\n    rec: r\n"
        "    goes: ['pkg/b.py: f', 'pkg/gone.py: f', pkg/dir/, 'EterniaLauncher/lib/x.dart']\n"
        "  - {id: h, side: elsewhere, sort: twice, job: j, keeps: k, rec: r}\n",
        ["pkg/a.py", "pkg/b.py", "pkg/dir/c.py"])

    assert [g["id"] for g in groups] == ["g", "h"]
    assert problems == ["same job g: 'pkg/gone.py' names no tracked file",
                        "same job h: side 'elsewhere' is not one of fork, upstream, eternia"]


def _callers(calls: dict, prefixes: dict | None = None) -> fmap.Callers:
    text = json.dumps({"calls": calls, "prefixes": prefixes or {}})
    callers, problems = fmap.load_callers(text)
    assert problems == []
    return callers


def test_an_unserved_eternia_call_is_listed():
    served = fmap.Owner("chats", "Chats", "", "chats", [], ["runtime.chat.*"], [])
    m = SimpleNamespace(
        registered=["runtime.chat.send", "runtime.map.set", "runtime.lonely"],
        calls={"runtime.chat.send": served},
        tree=SimpleNamespace(text={"agent_runtime/x.py": 'EVENT = "runtime.chat.changed"\n'}),
        callers=_callers({"runtime.chat.send": ["agent-chat"], "runtime.chat.changed": ["agent-chat"],
                          "runtime.gone": ["realms"], "runtime.map": ["scenes"]}))

    text = "\n".join(fmap._caller_sections(m))

    unserved = text.split("## Calls Eternia uses that no feature serves")[1].split("## Calls served")[0]
    unused = text.split("## Calls served that Eternia never uses")[1]
    assert "- `runtime.chat.changed` (named in Hermes): agent-chat" in unserved
    assert "- `runtime.gone` (named nowhere): realms" in unserved
    assert "runtime.map" not in unserved  # a head Eternia builds on, served as runtime.map.set
    assert "- `runtime.lonely` (no feature)" in unused
    assert "runtime.map.set" not in unused and "runtime.chat.send" not in unused


def test_a_malformed_eternia_callers_copy_is_a_problem():
    callers, problems = fmap.load_callers('{"calls": {"runtime.x": []}, "prefixes": {"runtime.y": ["a"]}}')

    assert callers is None
    assert problems == [f"{fmap.CALLERS}: 'runtime.x' lists no Eternia entry ids",
                        f"{fmap.CALLERS}: prefixes names 'runtime.y', not a runtime.* / peer.* head ending .*"]


def test_check_flags_a_stale_eternia_callers_copy(tmp_path, monkeypatch, capsys):
    copy = {"calls": {"runtime.chat.send": ["agent-chat"]}, "prefixes": {}}
    (tmp_path / fmap.CALLERS).parent.mkdir(parents=True)
    (tmp_path / fmap.CALLERS).write_text(json.dumps(copy))
    eternia = tmp_path / "eternia"
    (eternia / fmap.ETERNIA_EXPORT).parent.mkdir(parents=True)
    (eternia / fmap.ETERNIA_EXPORT).write_text(json.dumps(copy))
    monkeypatch.setattr(fmap, "ROOT", tmp_path)
    monkeypatch.setattr(fmap, "draw", lambda root: SimpleNamespace(problems=[]))

    assert fmap.main(["--check", "--eternia", str(eternia)]) == 0
    assert fmap.main(["--check"]) == 0
    copy["calls"]["runtime.chat.stop"] = ["agent-chat"]
    (eternia / fmap.ETERNIA_EXPORT).write_text(json.dumps(copy))

    assert fmap.main(["--check"]) == 0  # no Eternia checkout named: Hermes passes without one
    assert fmap.main(["--check", "--eternia", str(eternia)]) == 1
    assert "stale against the Eternia checkout" in capsys.readouterr().out
