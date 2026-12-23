"""The hook callbacks the bundled harness plugin registers, for the tests that call them."""

from __future__ import annotations

from types import SimpleNamespace


def plugin_hooks():
    """The hook callbacks ``plugins/eternia-harness`` registers, by hook name."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "plugins" / "eternia-harness" / "__init__.py"
    spec = importlib.util.spec_from_file_location("_eternia_harness_stream_receipt", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    hooks: dict = {}

    class _Ctx:
        def register_hook(self, name, callback):
            hooks.setdefault(name, []).append(callback)
            return SimpleNamespace(dispose=lambda: hooks[name].remove(callback))

        def __getattr__(self, _name):
            return lambda *a, **k: None

    import hermes_cli.harness_parts.mission_chat_door_binding as door
    original = door.bind_mission_chat_door
    door.bind_mission_chat_door = lambda: None
    try:
        module.register(_Ctx())
    finally:
        door.bind_mission_chat_door = original
    return module, hooks
