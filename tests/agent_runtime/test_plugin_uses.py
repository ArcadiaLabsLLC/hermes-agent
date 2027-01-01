"""Eternia's Hermes loads each plugin once for each agent, and a provider's when somebody asks for one (owner 2026-11-22)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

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


_PICTURES = """
import time
from pathlib import Path
from agent.image_gen_provider import ImageGenProvider

class Pictures(ImageGenProvider):
    name = "p-pictures"
    def generate(self, *args, **kwargs): return {}

def register(ctx):
    with open(Path(__file__).with_name("loads.txt"), "a") as file: file.write("x")
    time.sleep(0.3)
    ctx.register_image_gen_provider(Pictures())
"""


def _plugin(parent, code):
    folder = parent / "image_gen" / "p-pictures"
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text("name: p-pictures\nversion: 1.0.0\nkind: backend\n", encoding="utf-8")
    (folder / "__init__.py").write_text(code, encoding="utf-8")
    return folder


def test_only_hermes_own_providers_wait(tmp_path):
    """What a load registers may hang on an agent's keys and settings; what the code names does not."""
    def brings(code, source="bundled"):
        folder = _plugin(tmp_path / str(len(list(tmp_path.iterdir()))), code)
        return plugin_uses.brings(SimpleNamespace(path=str(folder), source=source))

    assert brings(_PICTURES) == {"Image gen"}
    for more in ("ctx.register_tool(name='draw')", "ctx.register_hook('x', f)", "ctx.subscribe('x', f)",
                 "getattr(ctx, 'register_' + kind)()"):
        assert brings(f"{_PICTURES}    if os.environ.get('SOME_KEY'): {more}\n") is None, more
    assert brings("def register(ctx): helper(ctx)\n") is None, "adds nothing that it names"
    assert brings(_PICTURES, source="user") is None, "a person's own"


def test_what_waits_of_hermes_own_plugins():
    root = Path(plugin_uses.__file__).resolve().parents[2] / "plugins"
    folders = [file.parent for file in root.glob("*/*/plugin.yaml")]
    waits = {f"{folder.parent.name}/{folder.name}": found for folder in folders
             if (found := plugin_uses.brings(SimpleNamespace(path=str(folder), source="bundled"))) is not None}
    assert {key.split("/")[0] for key in waits} == {"browser", "dashboard_auth", "delegation", "image_gen", "video_gen", "web"}
    assert not {"web/xai", "video_gen/xai"} & set(waits), "they bring tools as well"
    assert len(waits) >= 25


def test_two_chats_of_one_agent_at_once_both_get_its_providers(tmp_path, monkeypatch):
    from agent import image_gen_registry  # before the program holds anything back
    from hermes_cli import plugins as plugin_mod

    folder = _plugin(tmp_path / "bundled", _PICTURES)
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_BUNDLED_PLUGINS", str(tmp_path / "bundled"))
    monkeypatch.setattr(plugin_mod, "_plugin_managers_by_home", {})
    monkeypatch.setattr(plugin_mod, "_plugin_manager", None)
    plugin_uses.enable_selective_load()
    plugin_mod.discover_plugins()
    assert not (folder / "loads.txt").exists(), "nobody asked"
    together, found = threading.Barrier(2, timeout=10), []

    def chat():
        together.wait()
        found.append(image_gen_registry.get_provider("p-pictures") is not None)

    chats = [threading.Thread(target=chat) for _ in range(2)]
    for one in chats:
        one.start()
    for one in chats:
        one.join(10)
    assert found == [True, True] and (folder / "loads.txt").read_text() == "x"
    plugin_mod.get_plugin_manager().unload()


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


@pytest.fixture
def two_agents(tmp_path):
    """A root and one more agent."""
    config = ("plugins:\n  enabled: [eternia-harness, eternia-lens]\n"
              "dashboard:\n  basic_auth:\n    username: owner\n    password: of-this-test\n")
    for home in (tmp_path, tmp_path / "profiles" / "neko"):
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.yaml").write_text(config, encoding="utf-8")
    return tmp_path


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
load = plugin_uses._bring
def fails(kind): raise RuntimeError("no sign-in")
if plugin_uses._state["enabled"]:
    plugin_uses._bring = fails
    try: import hermes_cli.web_server
    except RuntimeError as why: out["refused"] = [str(why), "hermes_cli.web_server" in sys.modules]
    plugin_uses._bring = load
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
