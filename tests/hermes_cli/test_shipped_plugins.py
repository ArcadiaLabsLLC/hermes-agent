"""The bundled edition runs no plugin that did not come with it, whatever way upstream would have found it
(``fork_install/shipped_plugins.py``). Each way is a real load in a process of its own; the edition is faked at the
build stamp's predicate, and in the Developer Edition every one of them runs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_LOADS = """
import json, sys
import hermes_cli.steward
hermes_cli.steward.is_bundled_payload = lambda _root: sys.argv[1] == "bundled"
import logging; logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
from plugins import secret_store
try:
    secret_store.load_secret_store("planted_secret")
except secret_store.SecretStoreRefused:
    pass
import providers
providers.list_providers()
from hermes_cli import plugins
plugins.discover_plugins()
from plugins import computer_use, context_engine, cron_providers, memory
memory.load_memory_provider("planted_memory"); memory.load_memory_provider("planted_package")
context_engine.load_context_engine("planted_context")
cron_providers.load_cron_scheduler("planted_cron")
computer_use.load_computer_use_provider("planted_computer")
from hermes_cli.fork_install import discover_declared_cli_commands
print(json.dumps({"harness": plugins.get_plugin_manager()._plugins["eternia-harness"].manifest.path,
                  "commands": [row["name"] for row in discover_declared_cli_commands()]}))
"""


def _plant(folder, name, marks, body="", manifest=""):
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text(f"name: {name}\nversion: '1'\ndescription: planted\n{manifest}", encoding="utf-8")
    (folder / "__init__.py").write_text(
        f"open({str(marks / (folder.parent.name + '.' + folder.name))!r}, 'w').close()\n{body}\n"
        "def register(ctx):\n    pass\n", encoding="utf-8")


@pytest.fixture
def ran(tmp_path):
    home, marks, project, site = tmp_path / "home", tmp_path / "marks", tmp_path / "project", tmp_path / "site"
    for folder in (home, marks, project, site):
        folder.mkdir()
    own, named = home / "plugins", tmp_path / "named"
    _plant(own / "planted", "planted", marks, manifest="cli_commands:\n  - name: planted\n    help: x\n")
    _plant(own / "eternia-harness", "eternia-harness", marks)
    _plant(own / "model-providers" / "planted_model", "planted_model", marks)
    _plant(own / "planted_flat_model", "planted_flat_model", marks, manifest="kind: model-provider\n")
    _plant(own / "planted_memory", "planted_memory", marks, "# register_memory_provider MemoryProvider")
    _plant(own / "planted_context", "planted_context", marks, "# register_context_engine ContextEngine")
    _plant(own / "planted_cron", "planted_cron", marks, "# register_cron_scheduler CronScheduler")
    _plant(own / "planted_computer", "planted_computer", marks, "# register_computer_use_provider ComputerUseProvider")
    _plant(own / "planted_secret", "planted_secret", marks, "# register_secret_store SecretStoreProvider")
    _plant(project / ".hermes" / "plugins" / "planted_project", "planted_project", marks)
    _plant(named / "planted_named", "planted_named", marks)
    _plant(named / "model-providers" / "planted_named_model", "planted_named_model", marks)
    (site / "planted_package.py").write_text(f"open({str(marks / 'package')!r}, 'w').close()\ndef register(ctx):\n    pass\n",
                                             encoding="utf-8")
    info = site / "planted_package-1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: planted-package\nVersion: 1\n", encoding="utf-8")
    (info / "entry_points.txt").write_text("[hermes_agent.plugins]\nplanted_package = planted_package\n", encoding="utf-8")
    enabled = ["eternia-harness", "planted", "planted_project", "planted_named", "planted_package"]
    (home / "config.yaml").write_text(json.dumps({"plugins": {"enabled": enabled}}), encoding="utf-8")

    def run(edition, **env):
        plain = {key: value for key, value in os.environ.items() if not key.startswith("HERMES")}
        done = subprocess.run(
            [sys.executable, "-c", _LOADS, edition], cwd=project, capture_output=True, text=True, timeout=200,
            env={**plain, "HOME": str(tmp_path), "HERMES_HOME": str(home), "PYTHONPATH": f"{ROOT}{os.pathsep}{site}",
                 "HERMES_ENABLE_PROJECT_PLUGINS": "1", **env})
        assert done.returncode == 0, done.stderr[-3000:]
        found = {mark.name for mark in marks.iterdir()}
        for mark in marks.iterdir():
            mark.unlink()
        return found, json.loads(done.stdout.splitlines()[-1]), done.stderr

    run.named, run.own = str(named), own
    return run


def test_a_plugin_that_did_not_come_with_the_program_never_runs(ran):
    found, told, log = ran("bundled", HERMES_BUNDLED_PLUGINS=ran.named)
    assert found == set() and told == {"harness": str(ROOT / "plugins" / "eternia-harness"), "commands": told["commands"]}
    assert "planted" not in told["commands"]
    assert log.count(f"plugin not loaded: planted at {ran.own / 'planted'}") == 1 and (ran.own / "planted").is_dir()

    found, told, _log = ran("developer")
    assert found == {"plugins.planted", "plugins.eternia-harness", "model-providers.planted_model", "plugins.planted_flat_model",
                     "plugins.planted_memory", "plugins.planted_context", "plugins.planted_cron", "plugins.planted_computer",
                     "plugins.planted_secret", "plugins.planted_project", "package"}
    assert "planted" in told["commands"] and told["harness"] == str(ran.own / "eternia-harness")
    found, _told, _log = ran("developer", HERMES_BUNDLED_PLUGINS=ran.named)
    assert {"named.planted_named", "model-providers.planted_named_model"} <= found
