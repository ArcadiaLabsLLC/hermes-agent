"""A plugin's manifest is parsed once a process, not once more for each agent, and a start looks through the plugins that
come with the program once for all its agents.

Upstream looks for its plugins again for every profile and every profile's chat store, and parses each manifest twice at
that. What is kept goes by the text, so a changed file is read anew. ``shipped_plugins`` puts it in place.
"""

from __future__ import annotations

import copy
import functools
import os
import pickle
import sys
import time
from pathlib import Path

#: Texts kept: every bundled plugin's manifest and as many again of the agents' own.
_MANIFESTS = 256


@functools.cache
def _kept(parse):
    """One for each parser, whichever module asks."""
    return functools.lru_cache(maxsize=_MANIFESTS)(parse)


def _parsed_once(parse):
    kept = _kept(parse)

    def parsed(text):
        # MUTATION: hand out the kept one and test_each_agents_plugins_are_found_with_one_parse_a_manifest sees the
        # other agent's change.
        return copy.deepcopy(kept(text))

    return parsed


def _by_the_quick_reader(read):
    """A manifest's version is read by parsing its whole text again, each value as it is written: in Python 150 ms of each
    start for the plugins that come with the program, a third of that in C. What C refuses is upstream's to say."""

    def text_load(stream):
        from ruamel.yaml import YAML
        from ruamel.yaml.error import YAMLError

        if not isinstance(stream, str):
            return read(stream)
        yaml = YAML(typ="base", pure=False)
        try:
            return yaml.load(stream)
        except YAMLError:
            # MUTATION: raise it and test_a_version_reads_as_upstream_reads_it loses a manifest that upstream takes.
            return read(stream)
        finally:
            getattr(sys.modules[read.__module__], "_release_loader", lambda _yaml: None)(yaml)

    return text_load


_SHIPPED = str(Path(__file__).resolve().parents[2] / "plugins")
#: A start asks for each agent within seconds. Later the folder is looked through again: a file may be another one by then.
_LOOKED_THROUGH_FOR_S = 30.0


def _shipped_looked_through_once(scan):
    """40 ms an agent, at a start on which a person waits. A home's own plugins are looked for each time."""
    kept: dict[frozenset, tuple[float, bytes]] = {}

    def scanned(path, source, *, skip_names=None, **names):
        if source != "bundled" or names or os.fspath(path) != _SHIPPED:
            return scan(path, source, skip_names=skip_names, **names)
        key, now = frozenset(skip_names or ()), time.monotonic()
        at, found = kept.get(key, (0.0, b""))
        # MUTATION: never look again and test_the_shipped_plugins_are_looked_through_once_a_start misses the new one.
        if not found or now - at > _LOOKED_THROUGH_FOR_S:
            manifests = scan(path, source, skip_names=skip_names)
            kept[key] = now, pickle.dumps(manifests)
            return manifests
        return pickle.loads(found)  # each agent's are its own

    return scanned


#: Module, function, and what holds it. ``plugins_manifest`` and ``gateway.config`` parse nothing but manifests.
HELD = (
    ("hermes_yaml", "text_load", _by_the_quick_reader),
    ("hermes_cli.plugins_discovery", "scan_directory", _shipped_looked_through_once),
    ("hermes_cli.plugins_manifest", "fast_safe_load", _parsed_once),
    ("hermes_cli.plugins_manifest", "declared_version", _parsed_once),
    ("gateway.config", "fast_safe_load", _parsed_once),
)
