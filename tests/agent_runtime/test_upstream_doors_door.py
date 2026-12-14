"""The upstream-doors door: every private upstream name the fork reads still exists, and the door hands out every door.

The consumer is a release merge: when upstream renames a private name, the red here names the door file and the
name, instead of a call site failing somewhere in the fork at run time.
"""

import importlib
import json
from pathlib import Path

import pytest

import agent_runtime.upstream_doors as door
from scripts import god_file_update_door

pytestmark = pytest.mark.gate

ROOT = Path(__file__).resolve().parents[2]
HOME = "agent_runtime/upstream_doors/"


def _reaches() -> list[tuple[str, str, str]]:
    """``(door file, upstream target, private name)`` for grandfathered doors and the checked update contract."""
    fixture = json.loads((ROOT / "tests/fixtures/import_layers_grandfathered.json").read_text(encoding="utf-8"))
    rows = fixture["private_upstream_imports"] + fixture["private_upstream_attributes"]
    sites = {tuple(row.split("|")) for row in rows if row.startswith(HOME)}
    return sorted(sites | god_file_update_door.declared_reaches())


def _resolve(target: str):
    """The module, or the class inside one, a dotted target names."""
    parts = target.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:cut]))
        except ImportError:
            continue
        for attr in parts[cut:]:
            obj = getattr(obj, attr)
        return obj
    raise ImportError(target)


@pytest.mark.parametrize("path,target,name", _reaches(), ids=lambda part: part)
def test_every_private_upstream_name_a_door_reads_still_exists(path, target, name):
    """Mutation: rename ``_should_stream`` in ``agent/turn_api_call.py`` (or the door's target) -> red here,
    naming ``agent_loop.py`` and the name."""
    assert hasattr(_resolve(target), name), f"{path} reads {target}.{name}, which upstream no longer has"


def test_the_door_hands_out_every_door_of_every_module():
    """Mutation: drop ``"dispatch_streams"`` from ``_LAZY_EXPORTS`` -> red (a door no caller can reach)."""
    modules = {value for value in door._LAZY_EXPORTS.values()}
    published = {name for module in modules for name in importlib.import_module(module).__all__}
    assert published == set(door.__all__)
    assert all(getattr(door, name) is getattr(importlib.import_module(door._LAZY_EXPORTS[name]), name)
               for name in door.__all__)
