"""The install-roots door (``agent_runtime/install_roots/__init__.py``): what its consumers get through it.

Upstream lines, the serve's RPC methods and other fork features reach install-roots only by its
names; these pin the end effect they rely on.
"""

from __future__ import annotations

import re


def test_the_serve_frame_reads_a_build_stamp_through_the_door():
    """MUTATION: make the door's ``__getattr__`` return the module for every name and this reddens."""

    from agent_runtime.install_roots import build_stamp

    block = build_stamp().frame_payload()

    assert {"commit", "dirty", "source", "code_tree", "uv_lock_sha256"} <= set(block)


def test_the_execution_id_through_the_door_is_a_stable_digest():
    """MUTATION: make the door's ``__getattr__`` return the module for every name and this reddens."""

    from agent_runtime.install_roots import execution_identity

    first, second = execution_identity(), execution_identity()

    assert first == second
    assert first["version"] == 1 and re.fullmatch(r"[0-9a-f]{64}", first["execution_id"])


def test_a_bundle_walk_follows_the_door_to_the_bundle_profiles_module():
    """An import of a bundle-profiles name from the door ships the module that defines it.

    MUTATION: drop ``agent_runtime.install_roots`` from ``FACADE_TABLES`` and this reddens."""

    from scripts.bundle_profile_closure import facade_exports, module_index, resolve_owner

    owner = resolve_owner("agent_runtime.install_roots.validate_manifest", module_index(), facade_exports())

    assert owner == "agent_runtime.install_roots.bundle_profiles.manifest"


def test_an_older_shape_roots_file_is_refused_with_a_re_set_hint_and_a_write_carries_no_mirror(tmp_path, monkeypatch):
    """MUTATION: read ``roots`` when ``config_roots`` is missing in ``_read_registry_file`` and this reddens;
    MUTATION: write a ``roots`` key beside ``config_roots`` in ``write_machine_roots`` and this reddens."""

    import json

    from agent_runtime.install_roots import (
        MACHINE_ROOTS_FILENAME,
        load_machine_roots,
        machine_roots_cache_clear,
        write_machine_roots,
    )

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    registry = tmp_path / MACHINE_ROOTS_FILENAME
    registry.write_text(json.dumps({"schema_version": 2, "roots": {"brain": str(tmp_path)},
                                    "workspace_roots": {"ws_one": {"brain": str(tmp_path)}}}), encoding="utf-8")
    machine_roots_cache_clear()

    loaded = load_machine_roots(refresh=True)
    assert loaded.roots == {} and loaded.workspace_roots == {}
    assert [issue.code for issue in loaded.issues] == ["invalid_registry"]
    assert "roots set" in loaded.issues[0].fix_hint

    write_machine_roots({"brain": str(tmp_path)}, workspace_roots={"ws_one": {"brain": str(tmp_path)}}, dry_run=False)
    assert set(json.loads(registry.read_text(encoding="utf-8"))) == {"schema_version", "config_roots", "slot_folders"}
