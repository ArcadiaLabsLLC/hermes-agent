"""An engine pack is held from a process's start, and imported only when it is, file for file, what this Hermes shipped."""

from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agent_runtime.install_roots import engine_door
from tests.agent_runtime._no_window import no_window
from tests.agent_runtime.engine_packs import alone, can_be_changed, engines  # noqa: F401  (fixture)

pytestmark = pytest.mark.timeout(30)


def _hand_in(monkeypatch, *sites: Path) -> None:
    monkeypatch.setenv(engine_door.ENGINE_PACKS_ENV, os.pathsep.join(map(str, sites)))
    engine_door.open_door()


@pytest.mark.parametrize("what, word", [
    ("as shipped", None),
    ("a changed file", "damaged"),
    ("a file too many", "damaged"),
    ("a file too few", "damaged"),
    ("a link for a file", "damaged"),
    ("another build's catalog", "unverified"),
    ("no catalog", "unverified"),
    ("no lock file", "unverified"),
])
def test_a_pack_is_left_out_when(engines, monkeypatch, what, word):  # noqa: F811
    site = engines.install("speech", {"w_engine.py": "ANSWER = 42\n", "w_more/data.bin": b"1234"})
    if what == "a changed file":
        (site / "w_more" / "data.bin").write_bytes(b"1235")
    elif what == "a file too many":
        (site.parent / "note.txt").touch()
    elif what == "a file too few":
        (site / "w_more" / "data.bin").unlink()
    elif what == "a link for a file":
        if os.name == "nt":
            pytest.skip("a link needs a right there")
        (site / "w_engine.py").rename(engines.root / "w_engine.py")
        (site / "w_engine.py").symlink_to(engines.root / "w_engine.py")
    elif what == "another build's catalog":
        engines.catalog["hermes_commit"] = "0" * 40
        engines.ship()
    elif what == "no catalog":
        (engines.root / "engine-packs.json").unlink()
    elif what == "no lock file":
        os.unlink(engine_door.lock_path(str(site.parent)))
    _hand_in(monkeypatch, site)
    if word is None:
        assert importlib.import_module("w_engine").ANSWER == 42 and engine_door.problems() == {}
        assert not can_be_changed(site)
        return
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("w_engine")
    assert engine_door.problems() == {"speech": word} and str(site) not in sys.path
    assert what == "no lock file" or can_be_changed(site)  # nothing of it was loaded: it can be repaired


def test_an_engine_that_is_being_changed_is_left_out_and_asked_again(engines, monkeypatch):  # noqa: F811
    site = engines.install("speech", {"w_engine.py": "ANSWER = 42\n"})
    answer, other = alone(site)
    assert answer == "alone"
    _hand_in(monkeypatch, site)
    # MUTATION: count it as held and this import runs an engine that is being changed.
    assert (engine_door.problems(), engine_door.there("w_engine")) == ({"speech": "held"}, False)
    assert engine_door.refusal("w_engine") == (
        "held", "The speech engine is being changed right now. Try again in a moment.")
    other.communicate("")
    assert engine_door.there("w_engine") and importlib.import_module("w_engine").ANSWER == 42


def test_a_list_never_starts_a_check(engines, monkeypatch):  # noqa: F811
    site = engines.install("provider-vertex", {"w_shared/auth.py": "", "w_shared/__init__.py": ""})
    (site / "w_shared" / "auth.py").write_text("changed", encoding="utf-8")
    _hand_in(monkeypatch, site)
    assert engine_door.there("w_shared.auth") and engine_door.holder_of("w_shared.other") is None
    assert engine_door.problems() == {} and str(site) not in sys.path
    assert engine_door.refusal("w_shared.auth")[0] == "damaged"
    assert not engine_door.there("w_shared.auth")


def test_a_pack_runs_on_its_own_checked_bytecode(engines, monkeypatch, tmp_path):  # noqa: F811
    """A sealed app gives Python a bytecode cache outside the packs (``pycache_prefix``), which nothing checks."""
    def bytecode(said: str) -> bytes:
        import py_compile

        (tmp_path / "m.py").write_text(said, encoding="utf-8")
        return Path(py_compile.compile(str(tmp_path / "m.py"), cfile=str(tmp_path / "m.pyc"), dfile="site-packages/w_engine.py",
                                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)).read_bytes()

    site = engines.install("speech", {
        "w_engine.py": "def f():\n    return 'source'\n",
        f"__pycache__/w_engine.{sys.implementation.cache_tag}.pyc": bytecode("def f():\n    return 'pack'\n")})
    monkeypatch.setattr(sys, "pycache_prefix", str(tmp_path / "cache"))
    outside = Path(importlib.util.cache_from_source(str(site / "w_engine.py")))
    outside.parent.mkdir(parents=True)
    outside.write_bytes(bytecode("def f():\n    return 'outside'\n"))
    _hand_in(monkeypatch, site)
    module = importlib.import_module("w_engine")
    assert (module.f(), module.f.__code__.co_filename) == ("pack", str(site / "w_engine.py"))


def _python_starts(engines, *sites: Path, app: Path) -> subprocess.Popen:  # noqa: F811
    """A Python of the bundle: its two ``.pth`` files, no other code of ours."""
    from scripts.bundles.bundle_files import ENGINE_PACKS_PTH, ENGINE_PACKS_PTH_LINE

    core = engines.root / "python"
    core.mkdir()
    (core / "hermes-agent.pth").write_text(f"{app}\n", encoding="utf-8")
    (core / ENGINE_PACKS_PTH).write_text(ENGINE_PACKS_PTH_LINE, encoding="utf-8")
    # Twice, as ``pm.environments.activate_dependencies`` does. MUTATION: load the door again and there are two of them.
    code = (f"import site, sys; site.addsitedir({str(core)!r}); site.addsitedir({str(core)!r}); "
            "print([f.__module__ for f in sys.meta_path if f.__module__.startswith('agent_runtime')], "
            "[m for m in sys.modules if m.startswith('agent_runtime')], [p for p in sys.path if 'engines' in p], flush=True); "
            "sys.stdin.read()")
    return subprocess.Popen(
        [sys.executable, "-I", "-S", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, creationflags=no_window(),
        env={**os.environ, engine_door.ENGINE_PACKS_ENV: os.pathsep.join(map(str, sites))})


def test_a_started_process_holds_each_engine_it_was_handed(engines):  # noqa: F811
    sites = [engines.install(name, {f"w_{at}.py": ""}) for at, name in enumerate(("speech", "provider-vertex"))]
    process = _python_starts(engines, engines.root / "gone" / "site-packages", *sites,
                             app=Path(__file__).resolve().parents[2])
    # Its door and nothing else of ours; no engine on the path yet.
    assert process.stdout.readline().strip() == f"{['agent_runtime.install_roots.engine_door']} " * 2 + "[]"
    assert [can_be_changed(site) for site in sites] == [False, False]
    process.kill()
    assert process.communicate()[1] == ""
    assert [can_be_changed(site) for site in sites] == [True, True]


def test_an_error_in_the_door_never_stops_python(engines, tmp_path):  # noqa: F811
    broken = tmp_path / "app" / "agent_runtime" / "providers"
    broken.mkdir(parents=True)
    (broken / "engine_door.py").write_text("raise RuntimeError('broken')\n", encoding="utf-8")
    process = _python_starts(engines, engines.install("speech", {"w_engine.py": ""}), app=tmp_path / "app")
    # MUTATION: let the line raise and Python prints it into every program's errors.
    assert process.communicate("") == ("[] [] []\n", "") and process.returncode == 0


def test_a_subscriber_hears_once_that_an_engine_was_left_out(engines, monkeypatch):  # noqa: F811
    """At its first use, whichever process found it; and once more when Eternia has let go of one."""
    import threading

    from agent_runtime.serve.socket import list_changes
    from agent_runtime.store import event_rotation

    monkeypatch.setattr(engine_door, "listeners", [])
    list_changes.tell_engine_changes()
    published, start = [], event_rotation.log_end_offset()
    bedrock = engines.install("provider-bedrock", {"boto3/__init__.py": ""})
    speech = engines.install("speech", {"piper.py": ""})
    (bedrock / "boto3" / "__init__.py").write_text("changed", encoding="utf-8")
    _alone, eternia = alone(speech)
    _hand_in(monkeypatch, bedrock, speech)
    for _ in range(2):
        assert (engine_door.check("provider-bedrock"), engine_door.check("speech")) == ("damaged", "held")
    eternia.communicate("")
    assert engine_door.there("piper") and engine_door.check("speech") is None
    monkeypatch.setattr(list_changes, "publish_list_change", lambda kind, facts, **kw: published.append((kind, facts)))
    monkeypatch.setattr(list_changes.LIST_SUBSCRIPTIONS, "has_subscribers", lambda: False)
    monkeypatch.setattr(list_changes, "_follower", threading.Thread())
    list_changes._follow(start)
    assert published == [("engines", {})] * 2
