"""Fork-owned half of ``tests/bots/conftest.py``: the environment-gap fence for the files v0.23.6 moved here.

Upstream v0.23.6 moved these test files out of ``tests/tools/`` (``tests/bots/`` now), so the rows
``tests/_downstream/tools_conftest.py`` held for them reached nothing: a registry owns only its own
directory (``tests/_env_gap_fence.py``, the ownership block). The rows moved here unchanged, with
the probes they already used (read from the tools fence, which keeps them). Attached by the root
``conftest.py`` when pytest registers ``tests/bots/conftest.py``; ``tests/test_env_gap_registry.py``
judges this registry like the others.
"""

from __future__ import annotations

import pathlib

from tests._env_gap_fence import EnvGapSkipRegistry, apply_skips, bare_bash_is_not_posix

_ENV_GAP_SKIPS: EnvGapSkipRegistry = {
    'test_bot_desktop_placement.py': [
        (
            bare_bash_is_not_posix,
            'replays the ssh remote-shell reparse locally as argv ["bash", "-c", ...], '
            'which reaches the System32 WSL launcher (class U4 remainder)',
            {
                'test_remote_command_survives_the_ssh_remote_shell_reparse',
            },
        ),
    ],
}

#: The directory this registry owns (the hook below is global; see tests/_env_gap_fence.py).
_OWNER_DIR = pathlib.Path(__file__).resolve().parents[1] / "bots"


def pytest_collection_modifyitems(items):  # pytest hook
    """Skip every registered node whose probe reports its gap on this host."""
    apply_skips(items, _ENV_GAP_SKIPS, owner_dir=_OWNER_DIR)


__all__ = ["_ENV_GAP_SKIPS", "_OWNER_DIR"]
