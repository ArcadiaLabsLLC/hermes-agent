"""The console door's consumer effects that no other test pins (close-out, RT-PKG-THE-CONSOLE-HELPERS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: the serve's choice of the drafts' process probe
(``test_console_suggestions_phone_liveness.py``), the mode as the one stored setting
(``test_console_suggestions.py::test_manual_mode_persists_as_the_one_stored_fact``) and a suggestion call naming
another installation (``test_console_suggestions_native.py``).
"""

from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import agent_runtime.console as console


def test_the_door_loads_none_of_its_modules_until_a_name_is_read():
    """Upstream ``tools/schemas.py`` and the harness plugin's door import the console door at load, so it must load
    nothing. Killing mutation: an eager ``from agent_runtime.console.drafts.store import SuggestionStore`` in the
    door -> the child sees a console module loaded at import, red."""
    child = textwrap.dedent("""
        import sys
        import agent_runtime.console as door
        loaded = sorted(m for m in sys.modules if m.startswith("agent_runtime.console."))
        assert loaded == [], loaded
        door.erase_suggestion_session
        assert "agent_runtime.console.drafts.store" in sys.modules
        assert "agent_runtime.console.hud.hud" not in sys.modules
    """)
    done = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


def test_every_name_the_door_serves_is_defined_in_a_console_module():
    """Another feature's name read through the console door hides where it lives. Killing mutation: serve
    ``DEFAULT_WORKTREE_MIN_AGE_SECONDS`` (install_roots', re-imported by ``doctor/model.py``) from the door
    again -> its row's module only imports it, red."""
    for name, target in console._LAZY_EXPORTS.items():
        module_name, _, attr = target.partition(":")
        assert module_name.startswith("agent_runtime.console."), (name, module_name)
        attr = attr or name
        if module_name.rpartition(".")[2] == attr:
            continue  # the module itself
        tree = ast.parse(Path(importlib.util.find_spec(module_name).origin).read_text(encoding="utf-8"))
        defined = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined.add(node.name)
            elif isinstance(node, ast.Assign):
                defined.update(t.id for t in node.targets if isinstance(t, ast.Name))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                defined.add(node.target.id)
        assert attr in defined, (name, module_name)


def test_drafts_and_summaries_read_one_plugin_context(monkeypatch):
    """The harness plugin registers its suggestion task and its summary tasks from one ``register``; both must read
    the context back from one holder. Killing mutation: ``register_suggestion_task`` keeping its own dict again
    instead of ``hold_plugin_context`` -> a summary sees no context after only the suggestion task registered, red."""
    import hermes_cli.plugins as plugins

    monkeypatch.setattr(plugins, "get_plugin_manager", lambda: SimpleNamespace(discover_and_load=lambda: None))
    unloads = []
    ctx = SimpleNamespace(register_auxiliary_task=lambda *a, **k: None, on_unload=unloads.append, llm=object())
    console.register_suggestion_task(ctx)
    try:
        assert console.plugin_context() is ctx
    finally:
        for unload in unloads:
            unload()
    assert console.plugin_context() is None
