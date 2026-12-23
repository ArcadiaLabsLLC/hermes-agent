"""The console door's consumer effects that no other test pins (close-out, RT-PKG-THE-CONSOLE-HELPERS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: the mode as the one stored setting
(``test_console_suggestions.py::test_manual_mode_persists_as_the_one_stored_fact``) and a suggestion call naming
another installation (``test_console_suggestions.py``).
"""

from __future__ import annotations

import subprocess
import sys
import textwrap



def test_the_door_loads_none_of_its_modules_until_a_name_is_read():
    """Upstream ``tools/schemas.py`` and the harness plugin's door import the console door at load, so it must load
    nothing. Killing mutation: an eager ``from agent_runtime.console.drafts.settings import SuggestionSettings`` in the
    door -> the child sees a console module loaded at import, red."""
    child = textwrap.dedent("""
        import sys
        import agent_runtime.console as door
        loaded = sorted(m for m in sys.modules if m.startswith("agent_runtime.console."))
        assert loaded == [], loaded
        door.SuggestionSettings
        assert "agent_runtime.console.drafts.settings" in sys.modules
        assert "agent_runtime.turn_context.hud.hud" not in sys.modules
    """)
    done = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
