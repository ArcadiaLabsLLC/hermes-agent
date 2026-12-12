"""The phone door's consumer effects that no other test pins (close-out, RT-PKG-HERMES-ON-A-PHONE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: each stand-in's answers (``test_spawn_stand_ins.py``, ``test_psutil_stand_in.py``,
``test_terminal_ui_stand_in.py``, ``test_provider_sdk_shim.py``), the phone file tools (``test_phone_file_tools.py``)
and the embedded phone entry's start order (``test_embedded_phone_session.py``).
"""

from __future__ import annotations

import subprocess
import sys
import textwrap

from agent_runtime import phone
from agent_runtime.phone import spawn_stand_ins


def test_the_door_loads_none_of_its_modules_until_a_name_is_read():
    """The phone entry imports the door before it installs anything, so the door itself must load nothing.
    Killing mutation: an eager ``from agent_runtime.phone.spawn_stand_ins import SPAWN_STAND_INS`` in the
    door -> the child sees ``spawn_stand_ins`` loaded at import, red."""
    child = textwrap.dedent("""
        import sys
        import agent_runtime.phone as door
        loaded = sorted(m for m in sys.modules if m.startswith("agent_runtime.phone."))
        assert loaded == [], loaded
        door.ensure_phone_tls_trust
        assert "agent_runtime.phone.tls_trust" in sys.modules
        assert "agent_runtime.phone.spawn_stand_ins" not in sys.modules
    """)
    done = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


def test_removing_the_last_stand_in_leaves_no_import_hook_behind(tmp_path, monkeypatch):
    """Killing mutation: drop ``sys.meta_path.remove(finder)`` in ``remove_spawn_stand_ins`` -> the hook
    stays on the import path with no rows, red."""
    (tmp_path / "door_spawner.py").write_text("def spawn():\n    return 'real'\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop("door_spawner", None)
    table = (phone.StandIn("door_spawner", "spawn", returns="phone"),)
    hooks_before = [f for f in sys.meta_path if type(f).__name__ == "_RebindOnImport"]
    try:
        phone.install_spawn_stand_ins(table)
        import door_spawner

        assert door_spawner.spawn() == "phone"
    finally:
        spawn_stand_ins.remove_spawn_stand_ins(table)
        sys.modules.pop("door_spawner", None)
    assert [f for f in sys.meta_path if type(f).__name__ == "_RebindOnImport"] == hooks_before == []
    import door_spawner

    assert door_spawner.spawn() == "real"
    sys.modules.pop("door_spawner", None)


def test_a_box_the_install_profile_makes_a_phone_gets_the_phones_tls_trust(tmp_path, monkeypatch):
    """One phone-platform set (``install_roots.installed_profile.PHONE_PLATFORMS``) answers every reader.
    Killing mutation: ``tls_trust`` reading its own ``frozenset({"android", "ios"})`` again -> this box is
    not a phone there and no anchors are exported, red."""
    from agent_runtime.install_roots import installed_profile

    bundle = tmp_path / "cacert.pem"
    bundle.write_text("certs", encoding="utf-8")
    environ: dict[str, str] = {}
    assert phone.ensure_phone_tls_trust(environ=environ, bundle=lambda: str(bundle)) is None  # positive control
    monkeypatch.setattr(installed_profile, "PHONE_PLATFORMS", frozenset({*installed_profile.PHONE_PLATFORMS, sys.platform}))
    assert phone.ensure_phone_tls_trust(environ=environ, bundle=lambda: str(bundle)) == str(bundle)
    assert environ["SSL_CERT_FILE"] == str(bundle)
