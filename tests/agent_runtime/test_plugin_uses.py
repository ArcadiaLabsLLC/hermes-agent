"""Eternia's Hermes loads each plugin once for each agent, and a provider's when somebody asks for one (owner 2026-11-22).

The program that first loads a plugin writes down what it registers (``<home>/state/plugin_uses.json``); from then on it
is held back when that proves it brings nothing but providers.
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


def test_only_providers_wait():
    def needed(*registers, key="p", asked=()):
        return plugin_uses._needed(key, {"registers": list(registers)}, set(asked))

    assert needed("register_web_search_provider") is False
    assert needed("register_web_search_provider", asked={"Browser"}) is False
    assert needed("register_web_search_provider", "register_tts_provider", asked={"TTS"}) is True
    for other in ("register_tool", "register_hook", "register_platform", "state:_portable_mcp_servers"):
        assert needed("register_web_search_provider", other) is True, other
    assert needed() is True, "registered nothing where recorded"
    assert plugin_uses._needed("p", None, set()) is True, "unknown to the record"
    assert needed(key="dashboard_auth/a") is False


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
        assert "register_tool" in rows["eternia-harness"]["registers"] and len(rows) > 20
        token = set_hermes_home_override(agent)
        try:
            second = plugin_tools()
            loaded = plugin_mod.get_plugin_manager()._plugins
        finally:
            reset_hermes_home_override(token)
        assert second == first and {"lens_read", "skill_search"} <= set(first)
        assert {"eternia-harness", "eternia-lens", "web/xai"} <= set(loaded) and "web/tavily" not in loaded
        assert not plugin_uses.record_path(agent).exists()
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


_PICTURES = """
    from agent.image_gen_provider import ImageGenProvider
    class Pictures(ImageGenProvider):
        name = 'p-ha'
        def generate(self, *args, **kwargs): return {}
    ctx.register_image_gen_provider(Pictures())"""


@pytest.fixture
def plugin_home(tmp_path, monkeypatch):
    from hermes_cli import plugins as plugin_mod

    home = tmp_path / "home"
    (tmp_path / "bundled").mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_BUNDLED_PLUGINS", str(tmp_path / "bundled"))
    _plugin(home, "p-hook", ["ctx.register_hook('pre_tool_call', lambda **kw: None)"])
    _plugin(home, "p-lens", [_tool("p_lens_look", "p_lens")])
    _plugin(home, "p-ha", [_PICTURES], version="2.0.1")
    (home / "config.yaml").write_text(
        "plugins:\n  enabled: [p-hook, p-lens, p-ha]\n  disabled: []\n", encoding="utf-8")
    monkeypatch.setattr(plugin_mod, "_plugin_managers_by_home", {})
    monkeypatch.setattr(plugin_mod, "_plugin_manager", None)
    yield home
    for manager in list(plugin_mod._plugin_managers_by_home.values()):
        manager.unload()


def _discover():
    from hermes_cli import plugins as plugin_mod

    plugin_mod.discover_plugins()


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
    assert local["p-ha"].pop("of") and local["p-ha"] == {"registers": ["register_image_gen_provider"]}
    assert "register_hook" in local["p-hook"]["registers"]

    _new_process()
    caplog.set_level("INFO", logger="agent_runtime.chat_tools.plugin_uses")
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    assert sorted(_loads(plugin_home)) == ["p-ha", "p-hook", "p-hook", "p-lens", "p-lens"], \
        "recorded: held while nobody asks for a picture service; the hook and the tool still load"
    assert "p-ha" not in plugin_mod.get_plugin_manager()._plugins
    assert "op=recorded" not in caplog.text, "a recorded plugin is not recorded again"

    # Edited under the same version: its record is no longer of it.
    with (plugin_home / "plugins" / "p-ha" / "__init__.py").open("a", encoding="utf-8") as code:
        code.write("# one line more\n")
    _new_process()
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    assert _loads(plugin_home).count("p-ha") == 2


def test_an_older_record_holds_nothing_back(plugin_home):
    """It named a plugin's tools apart from its providers."""
    plugin_uses.enable_selective_load()
    _discover()
    path = plugin_uses.record_path(plugin_home)
    record = json.loads(path.read_text(encoding="utf-8"))
    record["schema_version"] -= 1
    path.write_text(json.dumps(record), encoding="utf-8")
    _new_process()
    plugin_uses.enable_selective_load()
    _discover()
    assert _loads(plugin_home).count("p-ha") == 2


def test_two_chats_of_one_agent_at_once_both_get_its_providers(plugin_home):
    from agent import image_gen_registry  # before the program holds anything back

    code = plugin_home / "plugins" / "p-ha" / "__init__.py"
    code.write_text("import time; time.sleep(0.3)\n" + code.read_text(encoding="utf-8"), encoding="utf-8")
    plugin_uses.enable_selective_load()
    _discover()  # records all three
    _new_process()
    plugin_uses.enable_selective_load()
    _discover()
    together, found = threading.Barrier(2, timeout=10), []

    def chat():
        together.wait()
        found.append(image_gen_registry.get_provider("p-ha") is not None)

    chats = [threading.Thread(target=chat) for _ in range(2)]
    for one in chats:
        one.start()
    for one in chats:
        one.join(10)
    assert found == [True, True] and _loads(plugin_home).count("p-ha") == 2


# ── the one program ───────────────────────────────────────────────────────

_SAY = """
import hermes_bootstrap, json, os, sys
from pathlib import Path
from hermes_cli.fork_install.shipped_plugins import hold_to_shipped_plugins
hold_to_shipped_plugins()
if sys.argv[1] == "held":
    from agent_runtime.chat_tools import enable_selective_load
    enable_selective_load()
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


def _say(tmp_path, script, how):
    """What a process of its own says that holds back what nobody asked for (``held``), or nothing (``whole``)."""
    env = {**os.environ, "HERMES_HOME": str(tmp_path), "TAVILY_API_KEY": "x", "FAL_KEY": "x", "XAI_API_KEY": "x"}
    done = subprocess.run([sys.executable, "-c", _SAY + script + "\nprint('SAID' + json.dumps(out))", how], env=env,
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
    _say(root, "", "held")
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
    whole = _say(two_agents, _TOOLS, "whole")
    held = _say(two_agents, _TOOLS, "held")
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
from agent import browser_registry, web_search_registry
def web_then_look(): web_search_registry.list_providers(); return loaded()
def nothing_then_look(): return loaded()
def at(home, ask):
    token = set_hermes_home_override(home)
    try: return ask()
    finally: reset_hermes_home_override(token)
late = root / "profiles" / "late"; late.mkdir(); (late / "config.yaml").write_text((root / "config.yaml").read_text())
out["asked"] = at(root, web_then_look); out["there"] = at(root / "profiles" / "neko", nothing_then_look); out["late"] = at(late, nothing_then_look)
"""
    said = _say(two_agents, ask, "held")
    assert "web/tavily" in said["asked"]
    assert said["there"] == said["late"] == said["start"][1]


@pytest.mark.timeout(60)
def test_whoever_asks_for_a_provider_finds_all_of_its_kind(two_agents):
    ask = """
from agent import browser_registry, image_gen_registry, video_gen_registry, web_search_registry
out["found"] = both(lambda: [[p.name for p in r.list_providers()] for r in (browser_registry, image_gen_registry, video_gen_registry, web_search_registry)])
"""
    assert _say(two_agents, ask, "held")["found"] == _say(two_agents, ask, "whole")["found"]


_DASHBOARD = """
from hermes_cli.dashboard_auth import list_providers
from agent_runtime.chat_tools import plugin_uses
out["before"] = [p.name for p in list_providers()]
load = plugin_uses._load_what_is_needed_now
def fails(): raise RuntimeError("no sign-in")
if plugin_uses._state["enabled"]:
    plugin_uses._load_what_is_needed_now = fails
    try: import hermes_cli.web_server
    except RuntimeError as why: out["refused"] = [str(why), "hermes_cli.web_server" in sys.modules]
    plugin_uses._load_what_is_needed_now = load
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
    whole = _say(two_agents, _DASHBOARD, "whole")
    held = _say(two_agents, _DASHBOARD, "held")
    assert held["before"] == [] and not any("dashboard_auth/" in key for keys in held["start"] for key in keys)
    assert held["refused"] == ["no sign-in", False], "no sign-in, no dashboard"
    assert whole["before"] == ["basic"] and whole["gate"] == [True, 401, 401]
    for what in ("after", "in each home", "gate"):
        assert held[what] == whole[what], what
