"""What the desktop bundle leaves out is judged by name (``scripts/bundles/judged_absences.py``): the pure decisions.
The real profile over the real tree is held by ``test_desktop_bundle_runs_a_chat_owner.py``."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import ProfileManifestError
from agent_runtime.install_roots.bundle_profiles.manifest import parse_manifest
from scripts.bundle_profile_closure import module_index, walking_for
from scripts.bundles.judged_absences import absence_problems

FILES = {
    "app/__init__.py": "",
    "app/spawn.py": "def run():\n    from app import note\n",
    "app/note.py": "",
    "app/guarded.py": "def f():\n    try:\n        from app import extra\n    except ImportError:\n        pass\n",
    "app/extra.py": "",
    "app/table.py": "import importlib\nTOOLS = ('app.tool:Tool',)\n\n\ndef load(n):\n    return importlib.import_module(n)\n",
    "app/tool.py": "",
    "app/doors.py": "from agent.lazy_forward import forward\nrun = forward('app.far', 'run')\n",
    "app/far.py": "",
    "app/words.py": "TEXT = 'app.unnamed'\n",
    "app/unnamed.py": "",
}
SHIPPED = {"app", "app.spawn", "app.guarded", "app.table", "app.doors", "app.words"}
TRACKED = ["plugins/__init__.py", "plugins/web/x.py", "plugins/delegation/default/plugin.yaml"]
ABSENT = {"app.note", "app.tool", "app.far", "plugins/delegation"}


def _problems(tmp_path, *, left_out=(), off=(), plugins=("web",), roots=(), files=FILES, shipped=SHIPPED, sibling=False):
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    manifest = SimpleNamespace(
        packaging_left_out=dict.fromkeys(left_out, "why"), switched_off_modules=off, packaging_plugins=plugins,
        packaging_roots=roots, packaging_forced_modules={}, packaging_forced_sibling_tree=sibling)
    return absence_problems(manifest, set(shipped), module_index(tmp_path), TRACKED)


def test_a_lazy_import_a_named_module_and_a_plugin_folder_left_out_are_each_refused(tmp_path):
    found = _problems(tmp_path)
    assert len(found) == len(ABSENT) and all(any(name in line for line in found) for name in ABSENT), found
    assert _problems(tmp_path, left_out=ABSENT) == []


def test_a_switch_judges_a_name_in_a_table_but_never_an_import_that_must_succeed(tmp_path):
    found = _problems(tmp_path, off=("app.tool", "app.note"), left_out={"app.far", "plugins/delegation"})
    assert [line.split()[3:5] for line in found] == [["imports", "app.note,"]]


def test_a_judgement_that_says_nothing_true_is_refused(tmp_path):
    found = _problems(tmp_path, left_out={*ABSENT, "app.gone", "plugins/gone", "app.spawn"}, roots=("app.spawn",))
    assert len(found) == 3 and all(name in " ".join(found) for name in ("app.gone", "plugins/gone", "app.spawn"))


def test_the_phones_own_counted_list_is_not_asked_twice(tmp_path):
    assert _problems(tmp_path, sibling=True) == []


def test_each_target_is_read_as_it_runs(tmp_path):
    """Mutation: read a Linux bundle as Windows runs it, and ``app.note`` below is judged present."""
    files = {**FILES, "app/spawn.py": "import sys\n\n\ndef run():\n    if sys.platform != 'win32':\n        from app import note\n"}
    seen = {}
    for name in ("win32", "linux"):
        env = {"os_name": "nt" if name == "win32" else "posix", "sys_platform": name,
               "platform_system": "Windows" if name == "win32" else "Linux"}
        with walking_for([name], {name: env}):
            seen[name] = any("app.note" in line for line in _problems(tmp_path, files=files))
    assert seen == {"win32": False, "linux": True}


def test_the_packager_plans_its_modules_for_its_target(tmp_path, monkeypatch):
    """Read as Windows for every target, a Linux or macOS bundle lacked the modules only POSIX code imports."""
    import scripts.bundles.plan as plan
    from scripts.bundle_profile_closure import TARGET_ENV

    seen = []
    monkeypatch.setattr(plan, "first_party_plan", lambda *_a: (seen.append(TARGET_ENV["sys_platform"]), (set(), set(), {}))[1])
    manifest = SimpleNamespace(profile="p", packaging_forced_sibling_tree=False)
    before = dict(TARGET_ENV)
    for target in ("linux-x64", "darwin-arm64", "win32-x64"):
        plan.make_plan(manifest, tmp_path, target, "3.14.7", distributions=(set(), []))
    assert seen == ["linux", "darwin", "win32"] and dict(TARGET_ENV) == before


def _manifest(left_out):
    return parse_manifest({"schema_version": 1, "profile": "p", "packaging": {"left_out": left_out}}, validate=False)


def test_left_out_groups_names_under_one_reason():
    assert _manifest([{"why": "off", "names": ["a.b", "plugins/c"]}]).packaging_left_out == {"a.b": "off", "plugins/c": "off"}


@pytest.mark.parametrize("bad", [{"a": "b"}, [{"names": ["a"]}], [{"why": "x"}],
                                 [{"why": "x", "names": ["a"]}, {"why": "y", "names": ["a"]}]])
def test_a_left_out_entry_without_its_reason_or_named_twice_is_refused(bad):
    with pytest.raises(ProfileManifestError):
        _manifest(bad)
