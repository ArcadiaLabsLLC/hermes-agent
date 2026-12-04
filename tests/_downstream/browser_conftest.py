"""Fork-owned half of ``tests/browser/conftest.py``: the environment-gap fence for the files v0.23.6 moved here.

Upstream v0.23.6 moved these test files out of ``tests/tools/`` (``tests/browser/`` now), so the rows
``tests/_downstream/tools_conftest.py`` held for them reached nothing: a registry owns only its own
directory (``tests/_env_gap_fence.py``, the ownership block). The rows moved here unchanged, with
the probes they already used (read from the tools fence, which keeps them). Attached by the root
``conftest.py`` when pytest registers ``tests/browser/conftest.py``; ``tests/test_env_gap_registry.py``
judges this registry like the others.
"""

from __future__ import annotations

import pathlib

from tests._env_gap_fence import EnvGapSkipRegistry, apply_skips
from tests._downstream.tools_conftest import _no_posix_file_modes

_ENV_GAP_SKIPS: EnvGapSkipRegistry = {
    'test_browser_real_profile.py': [
        (
            _no_posix_file_modes,
            'asserts the real-profile snapshot is owner-only (0o700 dirs, 0o600 '
            'files) and that a lax one heals; chmod cannot express either mode '
            'on this filesystem (class X, red on pure upstream too)',
            {
                'TestSnapshotRealProfile::test_snapshot_files_are_owner_only',
                'TestSnapshotRealProfile::test_existing_lax_snapshot_heals_on_refresh',
            },
        ),
    ],
}

#: The directory this registry owns (the hook below is global; see tests/_env_gap_fence.py).
_OWNER_DIR = pathlib.Path(__file__).resolve().parents[1] / "browser"


def pytest_collection_modifyitems(items):  # pytest hook
    """Skip every registered node whose probe reports its gap on this host."""
    apply_skips(items, _ENV_GAP_SKIPS, owner_dir=_OWNER_DIR)


__all__ = ["_ENV_GAP_SKIPS", "_OWNER_DIR"]
