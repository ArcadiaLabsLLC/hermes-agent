"""The bundled edition runs only the plugins and hooks that come with it (``fork_install/shipped_plugins.py``). Each way
upstream finds one is a real load in a process of its own, which starts as every Hermes process does; the edition is
faked at the build stamp's predicate, and in the Developer Edition every one of them runs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
_LOADS = """
import json, sys
import hermes_bootstrap
import plugins.memory.config_schema
from plugins import memory  # it copies plugin_loader's function as it is imported
import hermes_cli.steward
hermes_cli.steward.is_bundled_payload = lambda _root: sys.argv[1] == "bundled"
import logging; logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
from plugins import secret_store
try:
    secret_store.load_secret_store("other_secret")
except secret_store.SecretStoreRefused:
    pass
import providers
providers.list_providers()
from hermes_cli import plugins
plugins.discover_plugins()
from plugins import computer_use, context_engine, cron_providers
memory.config_schema.get_provider_config_schema("other_memory")
memory.load_memory_provider("other_memory"); memory.load_memory_provider("other_package")
context_engine.load_context_engine("other_context")
cron_providers.load_cron_scheduler("other_cron")
computer_use.load_computer_use_provider("other_computer")
from gateway.hooks import HookRegistry
HookRegistry().discover_and_load()
from starlette.testclient import TestClient
from hermes_cli import web_server
web_server.app.state.bound_host, web_server.app.state.auth_required = "127.0.0.1", False
answer = TestClient(web_server.app, base_url="http://127.0.0.1").get(
    "/api/plugins/second/page", params={"profile": "second"}, headers={web_server._SESSION_HEADER_NAME: web_server._SESSION_TOKEN})
print(answer.status_code, answer.text[:300], file=sys.stderr)
from hermes_cli.fork_install import discover_declared_cli_commands
print(json.dumps({"harness": plugins.get_plugin_manager()._plugins["eternia-harness"].manifest.path,
                  "commands": [row["name"] for row in discover_declared_cli_commands()]}))
"""


def _put(folder, name, marks, body="", manifest=""):
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text(f"name: {name}\nversion: '1'\ndescription: other\n{manifest}", encoding="utf-8")
    (folder / "__init__.py").write_text(
        f"open({str(marks / (folder.parent.name + '.' + folder.name))!r}, 'w').close()\n{body}\n"
        "def register(ctx):\n    pass\n", encoding="utf-8")


def _page(folder, name, mark):
    (folder / "dashboard").mkdir(parents=True)
    (folder / "dashboard" / "manifest.json").write_text(json.dumps({"name": name, "api": "plugin_api.py"}), encoding="utf-8")
    (folder / "dashboard" / "plugin_api.py").write_text(
        f"open({str(mark)!r}, 'w').close()\nfrom fastapi import APIRouter\nrouter = APIRouter()\n", encoding="utf-8")


@pytest.fixture
def ran(tmp_path):
    home, marks, project, site = tmp_path / "home", tmp_path / "marks", tmp_path / "project", tmp_path / "site"
    for folder in (home, marks, project, site):
        folder.mkdir()
    own, named = home / "plugins", tmp_path / "named"
    _put(own / "other", "other", marks, manifest="cli_commands:\n  - name: other\n    help: x\n")
    second = home / "profiles" / "second"
    _page(own / "other", "other", marks / "dashboard")
    _page(second / "plugins" / "second", "second", marks / "second_dashboard")  # another agent's, in a process of its own
    (second / "config.yaml").write_text(json.dumps({"plugins": {"enabled": ["second"]}}), encoding="utf-8")
    _put(own / "eternia-harness", "eternia-harness", marks)
    _put(own / "model-providers" / "other_model", "other_model", marks)
    _put(own / "other_flat_model", "other_flat_model", marks, manifest="kind: model-provider\n")
    _put(own / "other_memory", "other_memory", marks, "# register_memory_provider MemoryProvider")
    (own / "other_memory" / "config_schema.py").write_text(f"open({str(marks / 'schema')!r}, 'w').close()\n", encoding="utf-8")
    _put(own / "other_context", "other_context", marks, "# register_context_engine ContextEngine")
    _put(own / "other_cron", "other_cron", marks, "# register_cron_scheduler CronScheduler")
    _put(own / "other_computer", "other_computer", marks, "# register_computer_use_provider ComputerUseProvider")
    _put(own / "other_secret", "other_secret", marks, "# register_secret_store SecretStoreProvider")
    _put(project / ".hermes" / "plugins" / "other_project", "other_project", marks)
    _put(named / "other_named", "other_named", marks)
    _put(named / "model-providers" / "other_named_model", "other_named_model", marks)
    (site / "other_package.py").write_text(f"open({str(marks / 'package')!r}, 'w').close()\ndef register(ctx):\n    pass\n",
                                             encoding="utf-8")
    info = site / "other_package-1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: other-package\nVersion: 1\n", encoding="utf-8")
    (info / "entry_points.txt").write_text("[hermes_agent.plugins]\nother_package = other_package\n", encoding="utf-8")
    (home / "hooks" / "other_hook").mkdir(parents=True)
    (home / "hooks" / "other_hook" / "HOOK.yaml").write_text("name: x\nevents: ['agent:start']\n", encoding="utf-8")
    (home / "hooks" / "other_hook" / "handler.py").write_text(
        f"open({str(marks / 'hook')!r}, 'w').close()\ndef handle(event, context):\n    pass\n", encoding="utf-8")
    enabled = ["eternia-harness", "other", "other_project", "other_named", "other_package"]
    (home / "config.yaml").write_text(json.dumps({"plugins": {"enabled": enabled}}), encoding="utf-8")

    def run(edition):
        plain = {key: value for key, value in os.environ.items() if not key.startswith("HERMES")}
        done = subprocess.run(
            [sys.executable, "-c", _LOADS, edition], cwd=project, capture_output=True, text=True, timeout=60,
            env={**plain, "HOME": str(tmp_path), "HERMES_HOME": str(home), "PYTHONPATH": f"{ROOT}{os.pathsep}{site}",
                 "HERMES_ENABLE_PROJECT_PLUGINS": "1", "HERMES_BUNDLED_PLUGINS": str(named)})
        assert done.returncode == 0, done.stderr[-3000:]
        found = {mark.name for mark in marks.iterdir()}
        for mark in marks.iterdir():
            mark.unlink()
        return found, json.loads(done.stdout.splitlines()[-1]), done.stderr

    run.own = own
    return run


def test_the_bundled_edition_runs_only_its_own_plugins(ran):
    found, told, _log = ran("developer")
    assert found == {"plugins.other", "plugins.eternia-harness", "model-providers.other_model", "plugins.other_flat_model",
                     "plugins.other_memory", "plugins.other_context", "plugins.other_cron", "plugins.other_computer",
                     "plugins.other_secret", "plugins.other_project", "package", "named.other_named",
                     "model-providers.other_named_model", "hook", "schema", "dashboard",
                     "second_dashboard"}
    assert "other" in told["commands"] and told["harness"] == str(ran.own / "eternia-harness")

    found, told, log = ran("bundled")
    assert found == set() and told["harness"] == str(ROOT / "plugins" / "eternia-harness")
    assert "other" not in told["commands"]
    assert log.count(f"plugin other at {ran.own / 'other'}") == 1 and (ran.own / "other").is_dir()


@pytest.mark.parametrize("granted", [False, True])
def test_a_scheduled_jobs_script_needs_the_agents_shell(tmp_path, monkeypatch, granted):
    """A job from before the update, run from the agent's own tool."""
    from agent_runtime.chat_tools.bundled_toolsets import write_approval
    from hermes_cli.fork_install.shipped_plugins import hold_to_shipped_plugins
    from tools import cronjob_tools

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: True)
    hold_to_shipped_plugins()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "old.sh").write_text(f"echo ran > '{tmp_path / 'ran'}'\n", encoding="utf-8")
    made = json.loads(cronjob_tools.cronjob(action="create", schedule="every 2h", no_agent=True, script="old.sh", deliver="local"))
    if granted:
        write_approval(tmp_path, "terminal", mode="grant")
        write_approval(tmp_path, "code_execution", mode="grant")
    cronjob_tools.cronjob(action="run", job_id=made["job_id"])
    [job] = json.loads((tmp_path / "cron" / "jobs.json").read_text(encoding="utf-8"))["jobs"]
    assert (tmp_path / "ran").exists() is granted
    assert granted or "has no shell on this computer" in job["last_error"]


@pytest.mark.parametrize(("name", "folder", "kept"), [
    ("eternia-harness", ROOT / "plugins" / "eternia-harness", True),
    ("other", ROOT / "plugins" / "other", False),
    ("eternia-harness", Path("/home/plugins/eternia-harness"), False),  # a home's copy under our name
])
def test_eternias_own_plugin_has_time_on_a_busy_computer(monkeypatch, name, folder, kept):
    """Upstream's limit passes while the plugin waits its turn; only one of the program itself is waited for."""
    from hermes_cli import plugins_loader
    from hermes_cli.fork_install.shipped_plugins import hold_to_shipped_plugins

    hold_to_shipped_plugins()
    monkeypatch.setattr("hermes_cli.config.load_config_readonly", lambda: {"plugins": {"load_timeout_seconds": 0.05}})
    monkeypatch.setattr(plugins_loader, "_ABANDONED_LOADERS", [])
    turn = threading.Event()
    threading.Timer(0.3, turn.set).start()
    ctx = SimpleNamespace(manifest=SimpleNamespace(name=name, path=str(folder)), _abandon_load=lambda: None)

    def load():
        return plugins_loader.run_with_load_deadline(name, ctx, lambda: turn.wait(5))

    if kept:
        assert load() is True
    else:
        with pytest.raises(plugins_loader.PluginLoadTimeout):
            load()
