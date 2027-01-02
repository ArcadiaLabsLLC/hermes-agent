"""What a chat owner's start does once for all its agents, and what it leaves for later."""

from __future__ import annotations

import collections
import os
import subprocess
import sys
from pathlib import Path

import hermes_yaml
import pytest
from gateway.config import Platform
from hermes_cli.fork_install import hold_to_shipped_plugins
from hermes_cli.gateway_runtime_start import unmanaged_run_flags
from hermes_cli.plugins_discovery import collect_directory_manifests

ROOT = Path(__file__).resolve().parents[3]


def test_each_agents_plugins_are_found_with_one_parse_a_manifest(tmp_path, monkeypatch):
    hold_to_shipped_plugins()
    parses = collections.Counter()
    for reader in ("safe_load", "text_load"):
        def counted(text, read=getattr(hermes_yaml, reader), reader=reader):
            parses[reader, text] += 1
            return read(text)

        monkeypatch.setattr(hermes_yaml, reader, counted)
    homes = [tmp_path / f"agent{n}" for n in range(5)]

    def write(home, version):
        (home / "plugins" / "weather").mkdir(parents=True, exist_ok=True)
        (home / "plugins" / "weather" / "plugin.yaml").write_text(
            f"name: weather\nversion: {version}\nprovides_tools: [rain]\n", encoding="utf-8")

    def weather(home):
        Platform._scan_bundled_plugin_platforms()  # each agent's chat store asks for the platforms' names
        return next(each for each in collect_directory_manifests(home) if each.name == "weather")

    for home in homes:
        write(home, "1.10")
    first, *others = [weather(home) for home in homes]
    # MUTATION: leave a row out of manifests_parsed_once.HELD and its texts are parsed five times.
    assert set(parses.values()) == {1} and len([text for _, text in parses if "[rain]" in text]) == 2
    first.provides_tools.append("snow")
    assert [each.provides_tools for each in (*others, weather(homes[1]))] == [["rain"]] * 5
    write(homes[1], "1.11")
    assert (weather(homes[1]).version, weather(homes[2]).version) == ("1.11", "1.10")


@pytest.mark.parametrize("text", [
    "version: 1.10", "version: '010'", "version: 1.0\n  beta", "version: |\n  a\nb: 1", "{version: yes}", "x: &a 1.20\nversion: *a", "version: ~",
    "version: 1 # c", "version: 1\nversion: 2", "a: [{url: http://h}]\nversion: 2", "\tversion: 1", "[1]", "%YAML 1.1\n---\nversion: 2026-01-01",
    *(each.read_text("utf-8-sig") for each in sorted((ROOT / "plugins").rglob("plugin.yaml")))])
def test_a_version_reads_as_upstream_reads_it(text):
    hold_to_shipped_plugins()

    def said(read):
        try:
            return read(text)
        except hermes_yaml.YAMLError as error:
            return type(error)

    assert said(hermes_yaml.text_load) == said(hermes_yaml.text_load.__wrapped__)


def test_the_shipped_plugins_are_looked_through_once_a_start(tmp_path, monkeypatch):
    from hermes_cli.fork_install import manifests_parsed_once

    shipped, looks = str(tmp_path / "shipped"), []
    monkeypatch.setattr(manifests_parsed_once, "_SHIPPED", shipped)

    def scan(path, source, *, skip_names=None, **names):
        looks.append((str(path), source))
        return [[f"found {len(looks)}"]]

    look = manifests_parsed_once._shipped_looked_through_once(scan)
    first, second = (look(Path(shipped), "bundled", skip_names={"a"}) for _agent in range(2))
    first[0].append("its own")
    assert second == [["found 1"]] and len(looks) == 1
    look(Path(shipped), "bundled")  # another question
    look(tmp_path, "user")
    look(tmp_path, "user")
    assert len(looks) == 4
    monkeypatch.setattr(manifests_parsed_once, "_LOOKED_THROUGH_FOR_S", -1.0)
    assert look(Path(shipped), "bundled", skip_names={"a"}) == [["found 5"]]


_CHILD = """
import gc, time
from hermes_cli.fork_install import start_without_sweeps
start_without_sweeps.SWEEPS_BACK_AFTER_S = 0.2
import hermes_bootstrap
held, until = not gc.isenabled(), time.monotonic() + 5
while not gc.isenabled() and time.monotonic() < until:
    time.sleep(0.01)
print(held, gc.isenabled(), gc.get_freeze_count() > 10_000)
"""


@pytest.mark.parametrize(("argv", "held"), [
    (["gateway", "run", *unmanaged_run_flags(idle_exit=True, sessions_only=True, force=False)], True),
    (["harness", "serve", "--ndjson"], True),
    (["gateway", "run"], False),
])
def test_the_sweeps_come_back_by_themselves(argv, held):
    # MUTATION: do not call it in registry_write_fence.install and the first two start with sweeps.
    said = subprocess.run([sys.executable, "-c", _CHILD, *argv], cwd=ROOT, capture_output=True, text=True, timeout=20,
                          env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert said.stdout.split() == [str(held), "True", str(held)], said.stderr[-2000:]


@pytest.mark.parametrize("argv", [["harness", "serve"], ["gateway", "run"]])
def test_the_httpx_library_comes_without_its_command(argv):
    asked = "import hermes_bootstrap, httpx, sys; left = 'rich' not in sys.modules; import rich.console; print(left, callable(httpx.main))"
    said = subprocess.run([sys.executable, "-c", asked, *argv], cwd=ROOT, capture_output=True, text=True, timeout=20,
                          env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert said.stdout.split() == [str(argv[0] == "harness"), "True"], said.stderr[-2000:]


def test_the_stemmer_loads_the_language_asked_for():
    child = """
import sys
from hermes_cli.fork_install.start_without_sweeps import _one_language_of_the_stemmer
WORDS = "running agents quickly generalizations skies dying files settings".split()
if sys.argv[1] == "one": _one_language_of_the_stemmer()
import snowballstemmer
told = [sorted(snowballstemmer.algorithms()), [snowballstemmer.stemmer("english").stemWord(w) for w in WORDS]]
print("snowballstemmer.french_stemmer" in sys.modules)
told.append([snowballstemmer.stemmer("dutch_porter").stemWords(WORDS), snowballstemmer.stemmer("french").stemWord("continuellement")])
try: snowballstemmer.stemmer("klingon")
except KeyError as exc: told.append(str(exc))
print(told)
"""
    (one, its), (whole, as_built) = [
        subprocess.run([sys.executable, "-c", child, way], cwd=ROOT, capture_output=True, text=True, timeout=30, check=True,
                       env={**os.environ, "PYTHONPATH": str(ROOT)}).stdout.splitlines() for way in ("one", "all")]
    assert (one, whole) == ("False", "True") and its == as_built
