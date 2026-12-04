"""Fork-owned half of ``tests/terminal_backends/conftest.py``: the environment-gap fence for the files v0.23.6 moved here.

Upstream v0.23.6 moved these test files out of ``tests/tools/`` (``tests/terminal_backends/`` now), so the rows
``tests/_downstream/tools_conftest.py`` held for them reached nothing: a registry owns only its own
directory (``tests/_env_gap_fence.py``, the ownership block). The rows moved here unchanged, with
the probes they already used (read from the tools fence, which keeps them). Attached by the root
``conftest.py`` when pytest registers ``tests/terminal_backends/conftest.py``; ``tests/test_env_gap_registry.py``
judges this registry like the others.
"""

from __future__ import annotations

import pathlib

from tests._env_gap_fence import EnvGapSkipRegistry, apply_skips, bare_bash_is_not_posix
from tests._downstream.tools_conftest import _no_posix_file_modes, _no_process_groups

_ENV_GAP_SKIPS: EnvGapSkipRegistry = {
    'test_base_environment.py': [
        (
            _no_posix_file_modes,
            'asserts the snapshot and cwd files are mode 0o600; this filesystem '
            'records only a read-only bit, so chmod(0o600) reads back as 0o666. '
            'The ATOMICITY guarantee of the same writer is pinned separately by '
            'TestAtomicSnapshotConcurrencyBehavioral, which runs here',
            {
                'TestSnapshotFileModes::test_snapshot_and_cwd_files_are_0600',
            },
        ),
    ],
    'test_terminal_compound_background.py': [
        (
            bare_bash_is_not_posix,
            'checks the rewrite with argv ["bash", "-n", "-c", ...]; CreateProcess '
            'resolves a bare bash in System32 (the WSL launcher) before PATH, so '
            'every parse answers E_UNEXPECTED even though Git Bash is installed',
            {
                'TestRewriteIsValidBash::test_rewrite_parses[echo hi && sleep 5 & echo done]',
                'TestRewriteIsValidBash::test_rewrite_parses[a && b & c && d]',
                'TestRewriteIsValidBash::test_rewrite_parses[echo hi && sleep 5 &>/dev/null & echo done]',
                'TestRewriteIsValidBash::test_rewrite_parses[echo a && sleep 5 & echo b & echo c]',
                'TestRewriteIsValidBash::test_rewrite_parses[A && B &]',
                'TestRewriteIsValidBash::test_rewrite_parses[A && B &; C]',
                'TestRewriteIsValidBash::test_rewrite_parses[A && B &\\nC]',
                'TestRewriteIsValidBash::test_rewrite_parses[cd /tmp && python3 -m http.server 0 &>/dev/null & curl localhost]',
                'TestRewriteIsValidBash::test_rewrite_parses[a && b & &>/dev/null c]',
                'TestRewriteIsValidBash::test_rewrite_parses[case $x in p) b && c & ;; esac]',
                'TestRewriteIsValidBash::test_rewrite_parses[A && B & echo x\\nC && D & echo y && E & echo z]',
                'TestRewriteIsValidBash::test_trailing_statement_actually_runs',
            },
        ),
    ],
    'test_docker_environment.py': [
        (
            bare_bash_is_not_posix,
            're-runs the wrapped docker exec script locally as argv '
            '["bash", "-c", ...], which reaches the System32 WSL launcher',
            {
                'test_wrapped_exec_scopes_explicit_forward_env_across_profiles',
            },
        ),
    ],
    'test_local_interrupt_cleanup.py': [
        (
            _no_process_groups,
            'os.getpgid does not exist on this platform; the KeyboardInterrupt '
            'path under test kills the child by PROCESS GROUP, which has no '
            'analogue here. Its sibling row (the cached-pgid case) was a stale '
            'test, not a gap, and now passes',
            {
                'test_wait_for_process_kills_subprocess_on_keyboardinterrupt',
            },
        ),
    ],
}

#: The directory this registry owns (the hook below is global; see tests/_env_gap_fence.py).
_OWNER_DIR = pathlib.Path(__file__).resolve().parents[1] / "terminal_backends"


def pytest_collection_modifyitems(items):  # pytest hook
    """Skip every registered node whose probe reports its gap on this host."""
    apply_skips(items, _ENV_GAP_SKIPS, owner_dir=_OWNER_DIR)


__all__ = ["_ENV_GAP_SKIPS", "_OWNER_DIR"]
