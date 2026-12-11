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
