"""The upstream-doors door: every private upstream name the fork reads still exists, and the door hands out every door.

The consumer is a release merge: when upstream renames a private name, the red here names the door file and the
name, instead of a call site failing somewhere in the fork at run time.
"""

import importlib
import json
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import create_autospec

import pytest

import agent_runtime.upstream_doors as door
from scripts import god_file_door_operations as operations
from scripts import god_file_update_door

pytestmark = pytest.mark.gate

ROOT = Path(__file__).resolve().parents[2]
HOME = "agent_runtime/upstream_doors/"


def _reaches() -> list[tuple[str, str, str]]:
    """``(door file, upstream target, private name)`` for grandfathered doors and checked operations."""
    fixture = json.loads((ROOT / "tests/fixtures/import_layers_grandfathered.json").read_text(encoding="utf-8"))
    rows = fixture["private_upstream_imports"] + fixture["private_upstream_attributes"]
    sites = {tuple(row.split("|")) for row in rows if row.startswith(HOME)}
    return sorted(sites | god_file_update_door.declared_reaches() | operations.declared_reaches())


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
    modules = {f"{door.__name__}.{p.stem}" for p in (ROOT / HOME).glob("*.py") if p.stem != "__init__"}
    assert modules == set(door._LAZY_EXPORTS.values())
    published = {name for module in modules for name in importlib.import_module(module).__all__}
    assert published == set(door.__all__)
    assert all(getattr(door, name) is getattr(importlib.import_module(door._LAZY_EXPORTS[name]), name)
               for name in door.__all__)


# All callable dependencies take these positional arguments. Bind against the
# installed implementation even where running a real command would touch disk.
_ROOT = Path("checkout")
_CONFIG = {"plugins": {"enabled": ["a", "b"], "disabled": ["b"]}}
_CALLS = {
    "checkout_revision_fingerprint": (_ROOT,),
    "has_configured_provider": (),
    "is_serve_unit": ("hermes-serve.service",),
    "kept_launcher_interpreter": (_ROOT / "hermes.cmd",),
    "launcher_bootstrap_script": ("hermes", _ROOT),
    "disabled_plugins": (_CONFIG,),
    "enabled_plugins": (_CONFIG,),
    "evict_plugin_modules": ("example.plugin",),
    "effective_approval_mode": (),
    "scan_bundled_platform_names": (),
    "frame_is_blank": (object(),),
    "platform_default_hermes_home": (),
}


@pytest.mark.parametrize("operation", sorted(operations.OPERATIONS))
def test_operation_reaches_the_live_dependency_with_its_native_signature(operation, monkeypatch):
    """A frozen binding, changed receiver or incompatible signature must fail at the facade."""
    dependency = operations.OPERATIONS[operation]
    assert door._LAZY_EXPORTS[operation] == f"agent_runtime.upstream_doors.{dependency.area}"
    call = getattr(door, operation)
    _, target, name = dependency.reach
    owner = _resolve(target)
    if operation == "tool_registry_generation":
        assert isinstance(owner.generation, int)
        monkeypatch.setattr(type(owner), name, property(lambda self: 431))
        assert call() == 431
        return
    if operation == "valid_approval_modes":
        modes = ("test-mode",)
        monkeypatch.setattr(owner, name, modes)
        assert call() is modes
        return
    args = _CALLS[operation]
    native = create_autospec(getattr(owner, name))
    expected = object()
    if operation == "scan_bundled_platform_names":
        native.return_value = (expected, {"alias": "canonical"})
    elif operation == "evict_plugin_modules":
        native.return_value = expected = None
    else:
        native.return_value = expected
    monkeypatch.setattr(owner, name, native)
    assert call(*args) is expected
    forwarded = (*args, None) if operation == "launcher_bootstrap_script" else args
    native.assert_called_once_with(*forwarded)
    if operation in ("disabled_plugins", "enabled_plugins"):
        assert native.call_args.args[0] is _CONFIG


def test_plugin_filters_share_the_supplied_config_and_preserve_opt_in(monkeypatch):
    from hermes_cli import config

    def forbidden_read():
        pytest.fail("the caller already supplied its read-only configuration")

    monkeypatch.setattr(config, "load_config_readonly", forbidden_read)
    assert door.disabled_plugins(_CONFIG) == {"b"}
    assert door.enabled_plugins(_CONFIG) == {"a", "b"}
    assert door.enabled_plugins({}) is None
    assert door.enabled_plugins({"plugins": {"enabled": []}}) == set()


def test_evict_plugin_modules_removes_only_the_named_tree(monkeypatch):
    names = ("_door_probe", "_door_probe.tool", "_door_probe_extra")
    for name in names:
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    door.evict_plugin_modules(names[0])
    assert [name for name in names if name in sys.modules] == [names[2]]


def test_native_home_follows_late_overrides_in_both_callers(monkeypatch, tmp_path):
    import hermes_constants
    from hermes_cli import backup
    from scripts import verify_harness_skill_install as skills
    from tests._downstream.hermes_cli_conftest.isolation import _backup_native_home_follows_test_home

    _backup_native_home_follows_test_home.__wrapped__(monkeypatch, None)
    monkeypatch.setattr(hermes_constants, "_get_platform_default_hermes_home", lambda: tmp_path)
    assert backup._get_platform_default_hermes_home() == tmp_path
    monkeypatch.setattr("agent_runtime.chats.declared_chat_head_home", lambda: None)
    with pytest.raises(skills.HermesHomeUnresolved) as refused:
        skills.resolve_gate_hermes_home({})
    assert str(tmp_path / "shared" / "skills") in str(refused.value)


def test_platform_scan_adds_directory_names_to_the_store_without_aliases(monkeypatch):
    from gateway.config import Platform
    from agent_runtime.store.host_store import secret_files

    monkeypatch.setattr(Platform, "_scan_bundled_plugin_platforms",
                        lambda: ({"probe_plugin"}, {"probe_alias": "probe_plugin"}))
    names = secret_files._known_platform_names()
    assert "probe_plugin" in names
    assert "probe_alias" not in names


@pytest.mark.parametrize(("surface", "room", "routed"), [
    ("off", "manual", "manual"),
    ("manual", "smart", "manual"),
])
def test_chat_approval_follows_room_and_profile_scope(surface, room, routed):
    """A routed turn keeps the stricter rule. Leaving each scope restores its caller's rule."""
    from agent_runtime import chat_tools
    from gateway import hosted_room_execution_policy as policy

    mapping = policy.execution_policy_mapping(
        target_profile="reviewer",
        config={"approvals": {"mode": room}, "platform_toolsets": {"api_server": ["web"]}},
    )
    with chat_tools.scoped_approval_policy(surface):
        assert chat_tools.approval_policy_mode() == surface
        room_token = policy.bind_room_execution_policy(policy.RoomExecutionPolicy.from_mapping(mapping))
        try:
            assert chat_tools.approval_policy_mode() == room
            route_token = policy.bind_profile_routed()
            try:
                assert chat_tools.approval_policy_mode() == routed
            finally:
                policy.reset_profile_routed(route_token)
            assert chat_tools.approval_policy_mode() == room
        finally:
            policy.reset_room_execution_policy(room_token)
        assert chat_tools.approval_policy_mode() == surface
