"""Fork-owned half of ``tests/speech/conftest.py``: the environment-gap fence for the files v0.23.6 moved here.

Upstream v0.23.6 moved these test files out of ``tests/tools/`` (``tests/speech/`` now), so the rows
``tests/_downstream/tools_conftest.py`` held for them reached nothing: a registry owns only its own
directory (``tests/_env_gap_fence.py``, the ownership block). The rows moved here unchanged, with
the probes they already used (read from the tools fence, which keeps them). Attached by the root
``conftest.py`` when pytest registers ``tests/speech/conftest.py``; ``tests/test_env_gap_registry.py``
judges this registry like the others.
"""

from __future__ import annotations

import pathlib

from tests._env_gap_fence import EnvGapSkipRegistry, apply_skips
from tests._downstream.tools_conftest import _no_af_unix

_ENV_GAP_SKIPS: EnvGapSkipRegistry = {
    'test_voice_mode.py': [
        (
            _no_af_unix,
            'socket.AF_UNIX does not exist on this platform, so the PulseAudio '
            'unix-socket reachability path cannot be exercised at all. NB the '
            'three WSL/PowerShell rows that used to sit beside these were NOT '
            'gaps — the test simply under-mocked and found the real '
            'powershell.exe; they now pass',
            {
                'TestPulseSocketReachable::test_stale_socket_file_not_reachable',
                'TestPulseSocketReachable::test_listening_socket_reachable_via_xdg_runtime',
            },
        ),
    ],
}

#: The directory this registry owns (the hook below is global; see tests/_env_gap_fence.py).
_OWNER_DIR = pathlib.Path(__file__).resolve().parents[1] / "speech"


def pytest_collection_modifyitems(items):  # pytest hook
    """Skip every registered node whose probe reports its gap on this host."""
    apply_skips(items, _ENV_GAP_SKIPS, owner_dir=_OWNER_DIR)


__all__ = ["_ENV_GAP_SKIPS", "_OWNER_DIR"]
