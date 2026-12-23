"""The fork feature map's inputs hold: every fork file has one owner, every sort verdict names its why.

Generator: ``scripts/fork_feature_map.py``; source ``docs/agent-runtime-harness/reference/fork-features.yaml``;
row ``RT-PKG-ONE-MAP-SAYS-WHAT-EACH-FORK-FEATURE-DOES-WHERE-IT-WILL-LIVE-AND-WHICH-FILES-IT-OWNS``.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from scripts import fork_feature_callers as fcallers
from scripts import fork_feature_commands as fcommands
from scripts import fork_feature_deps as fdeps
from scripts import fork_feature_facts as ffacts
from scripts import fork_feature_homes as fhomes
from scripts import fork_feature_map as fmap
from scripts import fork_feature_render as frender
from scripts import god_file_feature_order as forder
from scripts import kept_facts

pytestmark = pytest.mark.gate


def _owner(oid: str, *paths: str) -> fmap.Owner:
    return fmap.Owner(oid, oid, "", oid.split(".")[0], list(paths), [], [])


def test_two_globs_naming_one_file_is_owned_twice():
    owners = [_owner("a", "pkg/chat_*.py"), _owner("b", "pkg/*_turn.py")]

    _taken, problems, _used = fmap.assign(["pkg/chat_turn.py"], owners)

    assert problems == ["pkg/chat_turn.py: owned twice, by a (pkg/chat_*.py) and b (pkg/*_turn.py)"]


def test_a_fork_file_no_part_owns_is_a_problem():
    taken, _problems, _used = fmap.assign(["pkg/a.py", "new/b.py"], [_owner("a", "pkg/")])

    assert fmap.unowned(["pkg/a.py", "new/b.py"], taken) == ["new/b.py: a fork file no feature or part owns"]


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


def test_a_kept_answer_is_never_given_for_an_edited_file(tmp_path, monkeypatch):
    path = "pkg/a.py"
    old = 'from . import b\n\n@method("runtime.x")\ndef x():\n    import pkg.c\n    return "pkg.d:run"\n'
    def kept():
        return kept_facts.Kept(tmp_path, "facts", ffacts.read_facts, [ffacts.__file__])

    first = kept()
    held = [[["pkg.c", 5], ["pkg.b", 1]], ["pkg.d", "runtime.x"], ["runtime.x"]]
    assert json.loads(json.dumps(first(path, old))) == held
    first.save()

    again = kept()
    assert (again(path, old), again.fresh) == (held, 0)
    assert again(path, old.replace("pkg.c", "pkg.e"))[0] == [("pkg.e", 5), ("pkg.b", 1)]
    assert again("top.py", old)[0][1] == (".b", 1)  # the same text elsewhere names another module
    assert again(path, "def broken(") is None

    monkeypatch.setattr(kept_facts.sys, "version", "another Python")
    other = kept()
    assert other(path, old) and other.fresh == 1
    for store in tmp_path.glob("facts-*.json"):
        store.write_text("{", encoding="utf-8")
    assert kept()(path, old)


@pytest.mark.timeout(300)  # draws the whole map: 3 s, but ~30 s when no file has been read before (a fresh clone)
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


def _callers(calls: dict, prefixes: dict | None = None) -> fcallers.Callers:
    text = json.dumps({"calls": calls, "prefixes": prefixes or {}})
    callers, problems = fcallers.load_callers(text)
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

    text = "\n".join(frender._caller_sections(m))

    unserved = text.split("## Calls Eternia uses that no feature serves")[1].split("## Calls served")[0]
    unused = text.split("## Calls served that Eternia never uses")[1]
    assert "- `runtime.chat.changed` (named in Hermes): agent-chat" in unserved
    assert "- `runtime.gone` (named nowhere): realms" in unserved
    assert "runtime.map" not in unserved  # a head Eternia builds on, served as runtime.map.set
    assert "- `runtime.lonely` (no feature)" in unused
    assert "runtime.map.set" not in unused and "runtime.chat.send" not in unused


def test_an_unowned_call_or_command_is_a_problem():
    realm = fmap.Owner("realms", "", "", "realms", [], ["runtime.realm.*"], [], ["harness realm *"])
    sync = fmap.Owner("realms.sync", "", "", "realms", [], [], [], ["harness realm sync *", "harness gone"])

    calls, call_problems = fmap.claim_calls(["runtime.realm.list", "runtime.lonely"], [realm, sync])
    commands, command_problems = fcommands.claim_commands(
        ["harness realm list", "harness realm sync pull", "postinstall"], [realm, sync])

    assert {k: o.id for k, o in calls.items()} == {"runtime.realm.list": "realms"}
    assert call_problems == ["runtime.lonely: no feature's calls: claims it"]
    assert {k: o.id for k, o in commands.items()} == {"harness realm list": "realms",
                                                      "harness realm sync pull": "realms.sync"}
    assert command_problems == ["command 'postinstall': no feature's commands: claims it",
                                "realms.sync: command pattern 'harness gone' matches no fork command"]
    assert {"harness", "harness init", "harness realm sync pull", "namespace delete",
            "postinstall"} <= set(fcommands.registered_commands())


def test_the_links_export_names_each_features_package_module_calls_and_commands():
    feature = SimpleNamespace(id="realms", home="agent_runtime/realms/", door="agent_runtime/realms/__init__.py")
    owner = fmap.Owner("realms.sync", "", "", "realms", [], [], [])
    callers = fcallers.load_callers(json.dumps({"calls": {}, "prefixes": {},
                                                "commands": {"harness realm sync pull": ["realms"]}}))[0]

    links = json.loads(fcommands.links([feature], {"runtime.realm.list": owner},
                                       {"harness realm sync pull": owner}, {"realms": {"runtime.realm.changed"}}))

    assert links["features"] == {"realms": {
        "package": "agent_runtime", "module": "agent_runtime.realms", "door": "agent_runtime/realms/__init__.py",
        "calls": ["runtime.realm.list"], "commands": ["harness realm sync pull"],
        "pushes": ["runtime.realm.changed"]}}
    assert callers.of_command("harness realm sync pull") == ["realms"]


def test_a_malformed_eternia_callers_copy_is_a_problem():
    callers, problems = fcallers.load_callers('{"calls": {"runtime.x": []}, "prefixes": {"runtime.y": ["a"]}}')

    assert callers is None
    assert problems == [f"{fcallers.CALLERS}: 'runtime.x' lists no Eternia entry ids",
                        f"{fcallers.CALLERS}: prefixes names 'runtime.y', not a runtime.* / peer.* head ending .*"]


def test_check_flags_a_stale_eternia_callers_copy(tmp_path, monkeypatch, capsys):
    copy = {"calls": {"runtime.chat.send": ["agent-chat"]}, "prefixes": {}}
    (tmp_path / fcallers.CALLERS).parent.mkdir(parents=True)
    (tmp_path / fcallers.CALLERS).write_text(json.dumps(copy))
    eternia = tmp_path / "eternia"
    (eternia / fcallers.ETERNIA_EXPORT).parent.mkdir(parents=True)
    (eternia / fcallers.ETERNIA_EXPORT).write_text(json.dumps(copy))
    monkeypatch.setattr(fmap, "ROOT", tmp_path)
    monkeypatch.setattr(fmap, "draw", lambda root: SimpleNamespace(problems=[]))

    assert fmap.main(["--check", "--eternia", str(eternia)]) == 0
    assert fmap.main(["--check"]) == 0
    copy["calls"]["runtime.chat.stop"] = ["agent-chat"]
    (eternia / fcallers.ETERNIA_EXPORT).write_text(json.dumps(copy))

    assert fmap.main(["--check"]) == 0  # no Eternia checkout named: Hermes passes without one
    assert fmap.main(["--check", "--eternia", str(eternia)]) == 1
    assert "stale against the Eternia checkout" in capsys.readouterr().out


def test_the_written_order_lists_each_feature_once_and_never_goes_down_a_layer():
    """The source's ``order:`` lists every feature once and never goes down a layer; the map cuts exactly the edges
    against it (W0-G6's ``against_order``), so the waves order the rest. Killing mutation: drop the down-a-layer check
    in ``fork_feature_deps.order_problems``."""
    layers = {"a": "L1", "b": "L1", "c": "L2", "d": "L0"}
    assert fdeps.order_problems(["d", "b", "a", "c"], layers) == []
    assert fdeps.order_problems(["d", "c", "a", "a", "x"], layers) == [
        "order: a is listed 2 times", "order: x is not a feature", "order: feature b is not listed",
        "order: a (L1) comes after c (L2), down a layer"]
    assert fdeps.order_problems(None, layers) == ["order: a list of every feature, lowest first"]

    edges = {("a", "b"): [("a.py", 1)] * 3, ("b", "a"): [("b.py", 1)], ("c", "a"): [("c.py", 1)],
             ("a", "c"): [("a.py", 2)], ("b", "d"): [("b.py", 2)]}
    assert fdeps.strong_components(sorted(layers), edges) == [["a", "b", "c"]]
    cuts = forder.against(edges, ["d", "b", "a", "c"])
    assert cuts == [("a", "c"), ("b", "a")]
    assert fdeps.waves_of(sorted(layers), [p for p in edges if p not in cuts]) == [["d"], ["b"], ["a"], ["c"]]


def test_extraction_state_reads_the_door_the_home_and_the_open_row(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    feature = fmap.Feature("f", "F", "", "L2", "pkg/", "pkg/__init__.py", "none", [], extraction="ROW-F")

    assert fhomes.extraction_state(feature, ["pkg/__init__.py", "pkg/a.py"], set(), tmp_path) == "done"
    assert fhomes.extraction_state(feature, ["pkg/a.py", "flat_a.py"], {"ROW-F"}, tmp_path) == "in progress"
    assert fhomes.extraction_state(feature, ["pkg/a.py", "flat_a.py"], set(), tmp_path) == "not started"
    assert fhomes.extraction_state(feature, ["pkg/a.py", "flat_a.py"], set(), tmp_path, frozenset({"ROW-F"})) == (
        "held: row closed, 1 files outside its home")


def test_a_file_with_no_fixed_home_still_holds_its_feature(tmp_path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    feature = fmap.Feature("f", "F", "", "L2", "pkg/", "pkg/__init__.py", "none", [], extraction="ROW-F",
                           fixed_homes={"crate/": "native crate"})
    closed = frozenset({"ROW-F"})

    assert fhomes.extraction_state(feature, ["pkg/a.py", "crate/lib.rs"], set(), tmp_path, closed) == "done"
    assert fhomes.extraction_state(feature, ["pkg/a.py", "crate/lib.rs", "flat_a.py"], set(), tmp_path, closed) == (
        "held: row closed, 1 files outside its home")


def test_a_door_naming_another_features_file_is_a_problem():
    doors = fmap.Feature("plugin-doors", "", "", "L5", "plugins/", "plugins/__init__.py", "none", [],
                         doors=["plugins/lens.py", "agent_runtime/chat.py", "gone.py"])
    owner = {"plugins/lens.py": _owner("plugin-doors", "plugins/"), "agent_runtime/chat.py": _owner("chat")}

    assert fhomes.door_list_problems([doors], owner) == [
        "plugin-doors: doors lists 'agent_runtime/chat.py', which is not a file of the feature",
        "plugin-doors: doors lists 'gone.py', which is not a file of the feature"]


def test_a_module_with_no_job_line_is_a_problem():
    """Row RT-PKG-EVERY-FORK-MODULE-HAS-ITS-JOB-WRITTEN-ON-THE-FEATURE-MAP: the door and a part folder's docstring
    name each module's job; a module or part folder named nowhere and a line naming no file are refused."""
    from scripts import fork_feature_jobs as fjobs

    feature = fmap.Feature("f", "F", "", "L2", "pkg/", "pkg/__init__.py", "none", [])
    docs = {
        "pkg/__init__.py": '"""Door.\n\n- ``seal``: seals a manifest,\n  then digests it.\n- ``gone``: was moved.\n'
                           '- ``tools/f_tool.py``: the tool.\n"""\n',
        "pkg/part/__init__.py": '"""Part.\n\n- ``reader.py``: reads one feed.\n"""\n',
    }
    files = ["pkg/seal.py", "pkg/loose.py", "pkg/part/reader.py", "tools/f_tool.py"]
    owner = {p: _owner("f", "pkg/") for p in files}

    jobs, problems = fjobs.read_jobs([feature], owner, docs.get, {*files, *docs})

    assert jobs["pkg/seal.py"] == "seals a manifest, then digests it."
    assert jobs["tools/f_tool.py"] == "the tool."
    assert sorted(problems) == [
        "pkg/__init__.py: job line ``gone`` names no file of its folder",
        "pkg/loose.py: no job line (write it in pkg/__init__.py)",
        "pkg/part/: a part folder its parent's docstring gives no job line",
    ]
