from pathlib import Path


def test_run_tests_hands_the_gateway_fence_the_real_store_root():
    """The runner must forward the real store root, and NOT ``HERMES_HOME``.

    ``tests/hermes_cli/_gateway_fence.py``'s real-store arm learns the root it
    must refuse from ``HERMES_TEST_REAL_ROOT``. Without this forwarding the
    fence resolved the root from ``HERMES_HOME``, which this script drops on
    purpose — so under the canonical runner it computed the throwaway session
    tempdir and the arm could never fire (measured 2026-09-03: a
    ``hermes config get`` argv aimed at ``X:\\Eternia\\.hermes`` classified
    ALLOWED under the runner, REFUSED under bare pytest).

    Forwarding ``HERMES_HOME`` itself would be the wrong fix and is asserted
    against: ``tests/conftest.py`` must keep installing the hermetic home.
    """
    script = Path("scripts/run_tests.sh").read_text(encoding="utf-8")
    assert '${REAL_HERMES_ROOT:+HERMES_TEST_REAL_ROOT="$REAL_HERMES_ROOT"}' in script
    assert "fork_real_root_fence" in script
    door = Path("scripts/_fork_test_env.sh").read_text(encoding="utf-8")
    assert "get_default_hermes_root" in door  # the probe moved into the sourced door (lane pb-a)
    # The hermetic env must not carry HERMES_HOME through.
    exec_block = script[script.index("exec env -i") :]
    assert 'HERMES_HOME="$HERMES_HOME"' not in exec_block
    assert "HERMES_HOME=" not in exec_block
