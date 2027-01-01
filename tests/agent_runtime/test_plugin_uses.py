"""The serve loads only the plugins the readied agents use (owner 2026-11-22), and each says itself what that is.

The serve that first loads a plugin writes down what it registers (``<home>/state/plugin_uses.json``); from then on it is
held back when that proves no readied agent needs it. The record must never forget a registration: ``eternia-harness``
registers ``skill_search`` into the builtin ``skills`` toolset, which no manifest names.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from agent_runtime.chat_tools import plugin_uses


@pytest.fixture(autouse=True)
def _no_filter():
    from hermes_cli import plugins as plugin_mod

    plugin_uses._reset()
    plugin_mod.set_plugin_load_filter(None)
    yield
    plugin_uses._reset()
    plugin_mod.set_plugin_load_filter(None)


_RECORD = {
    "web/a": {"tools": {}, "registers": ("register_web_search_provider",)},
    "lens": {"tools": {"lens": ["look"]}, "registers": ()},
    "hooks": {"tools": {"lens": ["look"]}, "registers": ("register_hook",)},
    "stateful": {"tools": {}, "registers": ("state:_portable_mcp_servers",)},
    "quiet": {"tools": {}, "registers": ()},
    "platform": {"tools": {"home": ["ring"]}, "registers": ("register_platform",)},
    "dashboard_auth/a": {"tools": {}, "registers": ()},
}


def test_a_plugin_that_registers_anything_else_is_admitted():
    def needed(key, toolsets, record):
        return plugin_uses._needed(key, record.get(key), toolsets)

    toolsets = frozenset({"file"})
    assert needed("web/a", toolsets, _RECORD) is False, "a web backend for an agent with no web tools"
    assert needed("web/a", frozenset({"web"}), _RECORD) is True
    assert needed("lens", toolsets, _RECORD) is False
    assert needed("lens", frozenset({"lens"}), _RECORD) is True
    assert needed("platform", toolsets, _RECORD) is True, "a messaging platform"
    assert needed("hooks", toolsets, _RECORD) is True, "a hook reaches every turn"
    assert needed("stateful", toolsets, _RECORD) is True, "state the record cannot name"
    assert needed("quiet", toolsets, _RECORD) is True, "registered nothing where recorded"
    assert needed("not-recorded", toolsets, _RECORD) is True, "unknown to the record"
    assert needed("dashboard_auth/a", toolsets, _RECORD) is False, "signs people in to a dashboard no serve is"


def test_hermes_own_plugins_are_recorded_once_for_all_agents_and_forget_nothing(tmp_path, monkeypatch):
    """Every agent is a home of its own; the second one loads none of them again."""
    from agent_runtime.chat_tools import plugin_tools
    from hermes_cli import plugins as plugin_mod
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr(plugin_mod, "_plugin_managers_by_home", {})
    monkeypatch.setattr(plugin_mod, "_plugin_manager", None)
    (tmp_path / "config.yaml").write_text("plugins:\n  enabled: [eternia-harness, eternia-lens]\n", encoding="utf-8")
    agent = tmp_path / "profiles" / "neko"
    agent.mkdir(parents=True)
    (agent / "config.yaml").write_bytes((tmp_path / "config.yaml").read_bytes())
    plugin_uses.enable_selective_load()
    try:
        first = plugin_tools()
        rows = json.loads(plugin_uses.record_path(tmp_path).read_text(encoding="utf-8"))["plugins"]
        assert "skill_search" in rows["eternia-harness"]["tools"]["skills"] and len(rows) > 20
        unloaded = {key for key, plugin in plugin_mod.get_plugin_manager()._plugins.items()
                    if plugin.deferred and plugin.manifest.key in rows}
        token = set_hermes_home_override(agent)
        try:
            second = plugin_tools()
            loaded = plugin_mod.get_plugin_manager()._plugins
        finally:
            reset_hermes_home_override(token)
        assert second == first and {"lens_read", "skill_search"} <= set(first)
        assert "eternia-harness" in loaded and "eternia-lens" not in loaded
        assert unloaded and not plugin_uses.record_path(agent).exists()
    finally:
        for manager in list(plugin_mod._plugin_managers_by_home.values()):
            manager.unload()


class _Manifest:
    def __init__(self, key: str) -> None:
        self.key = key


def test_a_held_plugin_is_not_loaded(monkeypatch):
    from hermes_cli import plugins as plugin_mod

    manager = plugin_mod.PluginManager.__new__(plugin_mod.PluginManager)
    monkeypatch.setattr(plugin_mod, "gate_manifest", lambda *a: (_ for _ in ()).throw(AssertionError("gated")))
    plugin_mod.set_plugin_load_filter(lambda manifest: False)
    assert manager._gate_manifest(_Manifest("x"), set(), None) is False
    plugin_mod.set_plugin_load_filter(lambda manifest: True)
    with pytest.raises(AssertionError, match="gated"):
        manager._gate_manifest(_Manifest("x"), set(), None)


def test_the_filter_is_installed_only_where_selective_load_is_on(monkeypatch):
    from hermes_cli import plugins as plugin_mod

    plugin_uses.admit_for_toolsets(["file"])
    assert plugin_mod._plugin_load_filter is None, "a process that never asked keeps every plugin"
    plugin_uses.enable_selective_load()
    plugin_uses.admit_for_toolsets(["file"])
    assert plugin_mod._plugin_load_filter is not None


# ── recorded, then held ──────────────────────────────────────────────────────


def _plugin(home, name, body, version="1.0.0"):
    plugin = home / "plugins" / name
    plugin.mkdir(parents=True)
    (plugin / "plugin.yaml").write_text(f'name: {name}\nversion: "{version}"\n', encoding="utf-8")
    lines = [
        "from pathlib import Path",
        "def _h(args, **kw):",
        "    return '{}'",
        "def register(ctx):",
        f"    with open(Path(__file__).parent.parent / 'loads.txt', 'a') as f: f.write('{name} ')",
        *(f"    {line}" for line in body),
    ]
    (plugin / "__init__.py").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _tool(name, toolset):
    schema = {"name": name, "description": "x", "parameters": {"type": "object", "properties": {}}}
    return f"ctx.register_tool(name={name!r}, toolset={toolset!r}, handler=_h, schema={schema!r})"


@pytest.fixture
def plugin_home(tmp_path, monkeypatch):
    from hermes_cli import plugins as plugin_mod

    home = tmp_path / "home"
    (tmp_path / "bundled").mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_BUNDLED_PLUGINS", str(tmp_path / "bundled"))
    _plugin(home, "p-hook", ["ctx.register_hook('pre_tool_call', lambda **kw: None)"])
    _plugin(home, "p-lens", [_tool("p_lens_look", "p_lens")])
    _plugin(home, "p-ha", [_tool("p_ha_state", "p_ha")], version="2.0.1")
    (home / "config.yaml").write_text(
        "plugins:\n  enabled: [p-hook, p-lens, p-ha]\n  disabled: []\n", encoding="utf-8")
    monkeypatch.setattr(plugin_mod, "_plugin_managers_by_home", {})
    monkeypatch.setattr(plugin_mod, "_plugin_manager", None)
    yield home
    for manager in list(plugin_mod._plugin_managers_by_home.values()):
        manager.unload()


def _loads(home):
    path = home / "plugins" / "loads.txt"
    return path.read_text(encoding="utf-8").split() if path.exists() else []


def _new_process():
    """A fresh serve process: no plugin_uses state, no plugin managers."""

    from hermes_cli import plugins as plugin_mod

    for manager in list(plugin_mod._plugin_managers_by_home.values()):
        manager.unload()
    plugin_mod._plugin_managers_by_home.clear()
    plugin_mod._plugin_manager = None
    plugin_uses._reset()


def test_a_plugin_is_recorded_on_first_load_then_held(plugin_home, caplog):
    from hermes_cli import plugins as plugin_mod

    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    assert sorted(_loads(plugin_home)) == ["p-ha", "p-hook", "p-lens"], "not written down: loaded"
    local = json.loads(plugin_uses.record_path(plugin_home).read_text(encoding="utf-8"))["plugins"]
    assert local["p-ha"].pop("of") and local["p-ha"] == {"tools": {"p_ha": ["p_ha_state"]}, "registers": []}
    assert "register_hook" in local["p-hook"]["registers"]

    _new_process()
    caplog.set_level("INFO", logger="agent_runtime.chat_tools.plugin_uses")
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    assert sorted(_loads(plugin_home)) == ["p-ha", "p-hook", "p-hook", "p-lens"], \
        "recorded: held when no readied agent uses its toolset; the hook still loads"
    assert "p-ha" not in plugin_mod.get_plugin_manager()._plugins
    assert "op=recorded" not in caplog.text, "a recorded plugin is not recorded again"

    # Edited under the same version: its record is no longer of it.
    with (plugin_home / "plugins" / "p-ha" / "__init__.py").open("a", encoding="utf-8") as code:
        code.write("# one line more\n")
    _new_process()
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    assert _loads(plugin_home).count("p-ha") == 2


def test_a_held_plugins_tools_are_known_by_name(plugin_home):
    """The serve answers which tools an agent has without loading them. A switched-off plugin's are not there."""
    from agent_runtime.chat_tools import plugin_tools
    from agent_runtime.chat_tools.tool_names import cached_tool_names_for_toolsets
    from hermes_cli import plugins as plugin_mod

    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()  # records all three
    config = plugin_home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("disabled: []", "disabled: [p-ha]"), encoding="utf-8")
    _new_process()
    before = _loads(plugin_home)
    plugin_uses.enable_selective_load()
    known = plugin_tools()
    assert known["p_lens_look"] == "p_lens" and "p_ha_state" not in known
    cached_tool_names_for_toolsets.cache_clear()
    assert cached_tool_names_for_toolsets(("p_lens",), ()) == ("p_lens_look",)
    assert set(_loads(plugin_home)[len(before):]) <= {"p-hook"}, "no name question loaded it"


def test_a_newly_needed_plugin_is_loaded_once_beside_the_ones_already_loaded(plugin_home):
    from hermes_cli import plugins as plugin_mod
    from tools.registry import registry

    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()  # records all three
    _new_process()
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    before = _loads(plugin_home)
    plugin_uses.admit_for_toolsets(["file"])
    assert _loads(plugin_home) == before, "no held plugin is needed by this widening"
    plugin_uses.admit_for_toolsets(["p_lens"])
    added = _loads(plugin_home)[len(before):]
    assert added == ["p-lens"], f"only the newly admitted plugin loads, once: {added}"
    assert registry.get_toolset_for_tool("p_lens_look") == "p_lens"
    plugin_uses.admit_for_toolsets(None)
    assert _loads(plugin_home)[len(before) + 1:] == ["p-ha"], "every toolset: the rest, once"


def test_a_tool_list_admits_the_plugins_of_the_toolsets_it_asks_for(monkeypatch):
    from agent_runtime.chat_tools import tool_defs_observability

    asked: list = []
    monkeypatch.setattr(plugin_uses, "admit_for_toolsets", lambda toolsets: asked.append(toolsets))
    monkeypatch.setattr("hermes_cli.plugins.discover_plugins", lambda: None)
    tool_defs_observability.ensure_plugin_tools_discovered(["web"])
    tool_defs_observability.ensure_plugin_tools_discovered()
    assert asked == [["web"], None]


def test_a_composite_or_every_toolset_admits_its_members(monkeypatch, tmp_path):
    monkeypatch.setattr("hermes_constants.get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr(plugin_uses, "_sync_active_manager", lambda: None)
    plugin_uses.enable_selective_load()
    plugin_uses.admit_for_toolsets(["safe"])
    assert {"safe", "web", "image_gen"} <= plugin_uses._asked[str(tmp_path.resolve())]
    assert not plugin_uses._needed("p", {"tools": {"p_own": ["p_look"]}, "registers": []}, plugin_uses._asked[str(tmp_path.resolve())])
    plugin_uses.admit_for_toolsets(["all"])
    assert plugin_uses._needed("p", {"tools": {"p_own": ["p_look"]}, "registers": []}, plugin_uses._asked[str(tmp_path.resolve())])


def test_two_chats_of_one_agent_at_once_both_get_its_tools(plugin_home):
    from hermes_cli import plugins as plugin_mod
    from tools.registry import registry

    _plugin(plugin_home, "p-slow", ["import time; time.sleep(0.3)", _tool("p_slow_look", "p_slow")])
    config = plugin_home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("p-ha]", "p-ha, p-slow]"), encoding="utf-8")
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()  # records all four
    _new_process()
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    together, found = threading.Barrier(2, timeout=10), []

    def chat():
        together.wait()
        plugin_uses.admit_for_toolsets(["p_slow"])
        found.append(registry.get_toolset_for_tool("p_slow_look"))

    chats = [threading.Thread(target=chat) for _ in range(2)]
    for one in chats:
        one.start()
    for one in chats:
        one.join(10)
    assert found == ["p_slow", "p_slow"] and _loads(plugin_home).count("p-slow") == 2


# ── the chats' program ───────────────────────────────────────────────────────

_AS_ETERNIA_STARTS_IT = ["hermes", "gateway", "run", "--idle-exit", "--sessions-only"]
_SAY = """
import hermes_bootstrap, json, os, sys
from pathlib import Path
from hermes_cli.fork_install.shipped_plugins import hold_to_shipped_plugins
hold_to_shipped_plugins()
from hermes_cli import plugins
from hermes_constants import reset_hermes_home_override, set_hermes_home_override
root = Path(os.environ["HERMES_HOME"])
def both(ask):
    said = []
    for home in (root, root / "profiles" / "neko"):
        token = set_hermes_home_override(home)
        try: said.append(ask())
        finally: reset_hermes_home_override(token)
    return said
def loaded(): plugins.discover_plugins(); return sorted(k for k, p in plugins.get_plugin_manager()._plugins.items() if p.enabled and not p.deferred)
out = {"start": both(loaded)}
"""


def _say(tmp_path, script, *argv):
    """What a process of its own says that is started as *argv*."""
    env = {**os.environ, "HERMES_HOME": str(tmp_path), "TAVILY_API_KEY": "x", "FAL_KEY": "x", "XAI_API_KEY": "x"}
    done = subprocess.run([sys.executable, "-c", _SAY + script + "\nprint('SAID' + json.dumps(out))", *argv], env=env,
                          cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=60, check=False)
    assert "SAID" in done.stdout, done.stderr[-3000:]
    return json.loads(done.stdout.rpartition("SAID")[2])


@pytest.fixture(scope="module")
def written_down(tmp_path_factory):
    """A root and one more agent, whose start has written down what each plugin registers."""
    root = tmp_path_factory.mktemp("written_down")
    (root / "profiles" / "neko").mkdir(parents=True)
    config = ("plugins:\n  enabled: [eternia-harness, eternia-lens]\n"
              "dashboard:\n  basic_auth:\n    username: owner\n    password: of-this-test\n")
    for home in (root, root / "profiles" / "neko"):
        (home / "config.yaml").write_text(config, encoding="utf-8")
    _say(root, "", *_AS_ETERNIA_STARTS_IT[1:])
    return root


@pytest.fixture
def two_agents(written_down, tmp_path):
    return shutil.copytree(written_down, tmp_path / "root")


_TOOLS = """
from tools.schemas import get_tool_definitions
def names(toolsets): return [t["function"]["name"] for t in get_tool_definitions(toolsets, quiet_mode=True, skip_tool_search_assembly=True)]
def toolsets():
    from hermes_cli.config import load_config
    from tools.toolsets import _get_platform_tools
    return sorted(_get_platform_tools(load_config(), "cli"))
out["toolsets"] = both(toolsets)
out["tools"] = both(lambda: names(toolsets()))
out["later"] = both(lambda: names([*toolsets(), "video_gen"]))
from agent import image_gen_registry, video_gen_registry, web_search_registry
"""


@pytest.mark.timeout(90)
def test_an_agent_has_the_same_tools_in_the_same_order(two_agents):
    whole = _say(two_agents, _TOOLS, "gateway", "run")
    held = _say(two_agents, _TOOLS, *_AS_ETERNIA_STARTS_IT[1:])
    for what in ("toolsets", "tools", "later"):
        assert held[what] == whole[what], what
    assert "video_generate" in held["later"][1] and "web_search" in held["tools"][1]
    for before, after in zip(whole["start"], held["start"]):
        gone = {key.split("/")[0] for key in set(before) - set(after)}
        assert gone == {"browser", "dashboard_auth", "delegation", "image_gen", "video_gen", "web"}
        assert {"eternia-harness", "eternia-lens", "web/xai"} <= set(after)


@pytest.mark.timeout(60)
def test_what_one_agent_uses_loads_nothing_for_another(two_agents):
    ask = """
from agent_runtime.chat_tools.plugin_uses import admit_for_toolsets
def web_then_look(): admit_for_toolsets(["web"]); return loaded()
def file_then_look(): admit_for_toolsets(["file"]); return loaded()
def at(home, ask):
    token = set_hermes_home_override(home)
    try: return ask()
    finally: reset_hermes_home_override(token)
late = root / "profiles" / "late"; late.mkdir(); (late / "config.yaml").write_text((root / "config.yaml").read_text())
out["asked"] = at(root, web_then_look); out["there"] = at(root / "profiles" / "neko", file_then_look); out["late"] = at(late, file_then_look)
"""
    said = _say(two_agents, ask, *_AS_ETERNIA_STARTS_IT[1:])
    assert "web/tavily" in said["asked"]
    assert said["there"] == said["late"] == said["start"][1]


@pytest.mark.timeout(90)
def test_what_is_switched_off_loads_when_it_is_switched_on(two_agents):
    ask = _TOOLS.partition("out[")[0] + """
from agent_runtime.chat_tools.bundled_toolsets import write_approval
from hermes_constants import get_hermes_home
from tools.toolsets import session_disabled_toolsets
def without(): return [t["function"]["name"] for t in get_tool_definitions(toolsets(), session_disabled_toolsets(None, "cli"), quiet_mode=True, skip_tool_search_assembly=True)]
def switch(mode): both(lambda: write_approval(get_hermes_home(), ["browser", "browser-cdp", "browser-use"], mode=mode))
switch("revoke"); out["off"] = both(without); out["loaded off"] = both(loaded)
switch("grant"); out["on"] = both(without); out["loaded on"] = both(loaded)
"""
    whole = _say(two_agents, ask, "gateway", "run")
    held = _say(two_agents, ask, *_AS_ETERNIA_STARTS_IT[1:])
    assert held["off"] == whole["off"] and held["on"] == whole["on"]
    for off, on in zip(held["loaded off"], held["loaded on"]):
        assert not any(key.startswith("browser/") for key in off) and "web/tavily" in off
        assert {key for key in on if key not in off} == {"browser/browser_use", "browser/browserbase", "browser/firecrawl"}


@pytest.mark.timeout(60)
def test_whoever_asks_for_a_provider_finds_all_of_its_kind(two_agents):
    ask = """
from agent import browser_registry, image_gen_registry, video_gen_registry, web_search_registry
out["found"] = both(lambda: [[p.name for p in r.list_providers()] for r in (browser_registry, image_gen_registry, video_gen_registry, web_search_registry)])
"""
    assert _say(two_agents, ask, *_AS_ETERNIA_STARTS_IT[1:])["found"] == _say(two_agents, ask, "gateway", "run")["found"]


_DASHBOARD = """
from hermes_cli.dashboard_auth import list_providers
from agent_runtime.chat_tools import plugin_uses
out["before"] = [p.name for p in list_providers()]
load = plugin_uses._sync_active_manager
def fails(): raise RuntimeError("no sign-in")
if plugin_uses._state["enabled"]:
    plugin_uses._sync_active_manager = fails
    try: import hermes_cli.web_server
    except RuntimeError as why: out["refused"] = [str(why), "hermes_cli.web_server" in sys.modules]
    plugin_uses._sync_active_manager = load
import hermes_cli.web_server as web
out["after"] = [p.name for p in list_providers()]
out["in each home"] = [[k for k in keys if k.startswith("dashboard_auth/")] for keys in both(loaded)]
web._configure_auth_gate("0.0.0.0", False, None, None)
web.app.state.bound_host = "0.0.0.0"
from starlette.testclient import TestClient
ask = TestClient(web.app, base_url="http://192.0.2.7", client=("192.0.2.8", 5000))
out["gate"] = [web.app.state.auth_required, ask.get("/api/sessions").status_code, ask.get("/api/config", headers={"Authorization": "Bearer x"}).status_code]
"""


@pytest.mark.timeout(90)
def test_the_dashboard_is_not_there_before_its_sign_ins(two_agents):
    whole = _say(two_agents, _DASHBOARD, "gateway", "run")
    held = _say(two_agents, _DASHBOARD, *_AS_ETERNIA_STARTS_IT[1:])
    assert held["before"] == [] and not any("dashboard_auth/" in key for keys in held["start"] for key in keys)
    assert held["refused"] == ["no sign-in", False], "no sign-in, no dashboard"
    assert whole["before"] == ["basic"] and whole["gate"] == [True, 401, 401]
    for what in ("after", "in each home", "gate"):
        assert held[what] == whole[what], what
