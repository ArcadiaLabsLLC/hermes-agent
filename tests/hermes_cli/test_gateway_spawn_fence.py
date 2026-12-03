"""The gateway fence holds — including in the window a fixture cannot reach.

Measured escape this pins (2026-08-31, this Windows workstation)::

    test_update_autostash.py::test_cmd_update_skips_stash_restore_when_reset_fails  (removed since, 32d7745648)
      -> cmd_update -> _cmd_update_impl
           atexit.register(_resume_windows_gateways_after_update,
                           {"cold_start_if_installed": True, ...})
    -- interpreter exit, every monkeypatch undone --
      -> _cold_start_windows_gateway_after_update -> _spawn_detached
      -> Popen: python.exe -m hermes_cli.main --profile alice gateway run

Each layer gets its own claim, and each claim is red when only that layer is
reverted (proof recorded in
``docs/agent-runtime-harness/archive/dcw-h2-field-notes-2026-08-31.md``):

* L1 — ``_cmd_update_impl`` never registers the atexit handler.
* L2 — ``gateway_windows._spawn_detached`` refuses for the whole session.
* L3 — the spawn primitives refuse a backend argv *outside* any fixture
  window, which is what the atexit escape needed.
"""

from __future__ import annotations

import atexit
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.hermes_cli import _gateway_fence
from tests.hermes_cli._gateway_fence import GatewayFenceViolation


# ── L3: the classifier ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "cmd",
    [
        # The exact argv measured leaving this suite.
        [sys.executable, "-m", "hermes_cli.main", "--profile", "alice", "gateway", "run"],
        # Entry-point spellings.
        ["hermes", "gateway", "run"],
        ["hermes.exe", "serve"],
        # An interpreter option before -m does not hide the module.
        [sys.executable, "-u", "-X", "utf8", "-m", "hermes_cli.main", "serve"],
        ["/opt/hermes/.venv/bin/hermes", "dashboard"],
        # Wrapped in a shell: the subcommand lives inside one argv element.
        ["bash", "-c", "hermes gateway run"],
        "hermes serve",
        # The Windows persistence artifacts.
        [r"C:\Windows\System32\wscript.exe", r"C:\Users\x\.hermes\gateway.vbs"],
        [r"C:\Users\x\.hermes\gateway.cmd"],
        # A mutating schtasks verb against the real Task Scheduler.
        ["schtasks", "/Create", "/TN", "Hermes_Gateway_alice", "/TR", "x"],
        ["schtasks.EXE", "/Run", "/TN", "Hermes_Gateway_alice"],
    ],
)
def test_classifier_refuses_live_gateway_commands(cmd):
    assert _gateway_fence.classify(cmd) is not None


@pytest.mark.parametrize(
    "cmd",
    [
        ["git", "status"],
        ["node", "--version"],
        ["hermes", "profile", "list"],
        ["hermes", "--profile", "alice", "config", "get", "model"],
        # /Query is read-only: reading a task cannot start one, and the
        # install-detection branch stays testable.
        ["schtasks", "/Query", "/TN", "Hermes_Gateway_alice"],
        # "gateway" as a NOUN in a path is not a subcommand of a hermes entry.
        ["cat", "/var/log/gateway/run.log"],
        # ``python -c CODE ARGS``: ARGS are CODE's sys.argv, never an entry point
        # (the live venv-holder E2Es spawn this sleeper for psutil to classify).
        [sys.executable, "-c", "import time; time.sleep(300)", "-m", "hermes_cli.main", "serve"],
        [sys.executable, "-X", "utf8", "-c", "pass", "hermes", "dashboard"],
    ],
)
def test_classifier_allows_ordinary_commands(cmd):
    assert _gateway_fence.classify(cmd) is None


def test_classifier_refuses_a_hermes_run_pointed_at_the_real_store():
    """The second half of the escape: not just *a* gateway, the operator's."""
    real_root = _gateway_fence.real_root()
    if real_root is None:
        pytest.skip("no default hermes root resolvable on this host")
    reason = _gateway_fence.classify(
        ["hermes", "config", "get", "model"],
        env={"HERMES_HOME": str(real_root / "profiles" / "alice")},
    )
    assert reason is not None
    assert "REAL store" in reason


def test_the_real_store_root_comes_from_the_runners_env_var_first(monkeypatch):
    """The arm has to learn the root from somewhere the RUNNER can tell it.

    Resolving it from ``hermes_constants`` alone was blind under
    ``scripts/run_tests.sh``: that script execs ``env -i`` without
    ``HERMES_HOME`` on purpose, ``tests/conftest.py`` then mints a throwaway
    session home, this module imports after that, and the resolver answered
    with the TEMPDIR. Measured on this workstation 2026-09-03::

        run_tests.sh : C:\\...\\Temp\\hermes-test-home-g_quyxlh  -> ALLOWED
        bare pytest  : X:\\Eternia\\.hermes                      -> REFUSED

    A directory minted milliseconds earlier appears in no argv, so the arm
    could not fire and the test above was asserting against it. The runner now
    hands the root over explicitly, and EXPLICIT MUST WIN: under the runner the
    fallback names the session's hermetic home, and treating that as the
    forbidden root would refuse tests for using the sandbox they were given.
    """
    handed_over = "/opt/store"
    monkeypatch.setenv(_gateway_fence.REAL_ROOT_ENV, handed_over)
    assert _gateway_fence._real_hermes_root() == Path(handed_over).resolve()

    # Absent, it falls back to the production resolver rather than to None.
    monkeypatch.delenv(_gateway_fence.REAL_ROOT_ENV, raising=False)
    assert _gateway_fence._real_hermes_root() is not None

    # And the name is NOT the production ``HERMES_REAL_HOME`` (the OS-user home
    # an ACP child inherits, which tests/conftest.py blanks per test).
    assert _gateway_fence.REAL_ROOT_ENV == "HERMES_TEST_REAL_ROOT"


def test_the_fallback_root_never_names_the_session_home_the_suite_minted(monkeypatch, tmp_path):
    """A bare run from a shell with no HERMES_HOME took the SANDBOX for the store.

    ``tests/conftest.py`` mints ``hermes-test-home-*`` before this module
    imports, so the production resolver answered with it, and the fence then
    refused a fixture's ``git init`` inside the sandbox it had been handed (22
    errors in ``test_plugins_cmd_catalog.py`` under bare pytest, nekwo-ubuntu24
    2026-10-27). The minted home is never the operator's store.
    """
    from persistence.sqlite._state.guard import _real_platform_state_root

    minted = tmp_path / "hermes-test-home-abc"
    minted.mkdir()
    monkeypatch.delenv(_gateway_fence.REAL_ROOT_ENV, raising=False)
    monkeypatch.setenv("HERMES_HOME", str(minted))
    monkeypatch.setenv(_gateway_fence.SANDBOX_ENV, str(minted))

    assert _gateway_fence._real_hermes_root() == _real_platform_state_root()

    # Positive control: the same HERMES_HOME, NOT minted by the suite (an
    # operator's custom store), is still admitted as the root to refuse.
    monkeypatch.delenv(_gateway_fence.SANDBOX_ENV)
    assert _gateway_fence._real_hermes_root() == minted.resolve()


def test_this_sessions_real_root_is_not_its_own_sandbox():
    """Whatever runner started this session, the fence guards a store, not the sandbox."""
    import os

    sandbox = os.environ.get(_gateway_fence.SANDBOX_ENV, "").strip()
    if not sandbox:
        pytest.skip("no session home minted in this process")
    assert _gateway_fence.real_root() != Path(sandbox).resolve()


def test_the_agent_browser_capability_probe_is_refused_like_anything_else():
    """The exemption is GONE (2026-09-04), and the real-store arm is whole again.

    From 2026-08-31 the arm let one argv shape through: an
    ``agent-browser[.cmd|.exe|...] --version`` capability probe naming the
    operator's live store. It was not a safe-by-nature carve-out -- it was a
    hole held open for three production call sites that had no test seam, so
    the suite exec'd whatever ``shutil.which("agent-browser")`` found on the
    operator's PATH (which ``run_tests.sh`` forwards verbatim, and no profile
    redirection can touch).

    All three now have a seam -- ``doctor`` (2026-09-03; since 2026-09-24 the
    conftest stubs ``doctor_tools.agent_browser_runnable``), ``cmd_postinstall`` ->
    ``dep_ensure``, and
    ``nous_subscription``'s ``_has_agent_browser`` chain (both 2026-09-04) --
    so a test that does not care what is installed injects a stub, and an argv
    naming the real root is refused whatever it was going to do there.
    """
    real_root = _gateway_fence.real_root()
    if real_root is None:
        pytest.skip("no default hermes root resolvable on this host")
    probe = str(real_root / "profiles" / "alice" / "node" / "agent-browser.CMD")

    reason = _gateway_fence.classify([probe, "--version"])

    assert reason is not None
    assert "REAL store" in reason


@pytest.mark.parametrize(
    "argv",
    [
        ["npm", "--prefix", "{root}", "install"],
        ["node", "{root}/profiles/alice/node/whatever.js"],
        ["{root}/profiles/alice/node/agent-browser.CMD", "install"],
        ["{root}/profiles/alice/node/agent-browser.CMD", "--version", "--json"],
    ],
    ids=["npm-prefix", "node-script", "agent-browser-install", "probe-plus-a-flag"],
)
def test_no_argv_naming_the_real_store_gets_through(argv):
    _assert_real_store_refusal(argv)


@pytest.mark.parametrize(
    "argv",
    [
        ["{root}/installs/abc/test-environment/gen-1/venv/Scripts/python.exe", "-c", "pass"],
        ["{root}/installs/abc/venv/bin/python3.12", "-m", "pytest", "-q"],
        ["{root}/tools/node-26.7.0-win32-x64/node.EXE", "--input-type=module", "-e", "x", "C:/tmp/a"],
        ["bash", "-lic", "set +m; '{root}/installs/abc/venv/Scripts/python.exe' -c 'pass' 'C:/tmp/a'"],
    ],
    ids=["gate-venv-python-c", "install-python-m", "provisioned-node", "bash-quoted-python"],
)
def test_an_interpreter_under_the_store_root_is_not_the_store(argv):
    """The gate venv lives under ``<root>/installs``; its interpreter is code, not state.

    Killing mutation: drop the interpreter filter in ``classify`` and every id reds
    with "REAL store" (the 2026-10-07 gate refused every ``sys.executable`` spawn;
    the v0.21.6 merge added the provisioned Node and the bash-quoted interpreter).
    """
    real_root = _gateway_fence.real_root()
    if real_root is None:
        pytest.skip("no default hermes root resolvable on this host")
    root = str(real_root).replace("\\", "/")
    assert _gateway_fence.classify([tok.replace("{root}", root) for tok in argv]) is None


@pytest.mark.parametrize(
    "argv",
    [
        ["{root}/installs/abc/venv/Scripts/python.exe", "{root}/profiles/alice/x.py"],
        ["{root}/installs/abc/venv/Scripts/python.exe", "-m", "pip", "--prefix", "{root}/profiles/alice"],
        ["{root}/tools/node/node.exe", "{root}/profiles/alice/x.js"],
        ["bash", "-lic", "'{root}/installs/abc/venv/Scripts/python.exe' '{root}/profiles/alice/x.py'"],
    ],
    ids=["interpreter-plus-store-script", "interpreter-plus-store-arg", "node-plus-store-script", "bash-quoted-plus-store-script"],
)
def test_an_interpreter_does_not_launder_an_argument_naming_the_store(argv):
    _assert_real_store_refusal(argv)


@pytest.mark.parametrize(
    "argv",
    [
        ["{root}/tools/uv-0.12.3-win32-x64/uv.EXE", "lock"],
        ["{root}/tools/uv-0.12.3-win32-x64/uv.EXE", "lock", "--python",
         "{root}/installs/abc/test-environment/gen-1/venv/Scripts/python.exe"],
    ],
    ids=["pm-uv-lock", "pm-uv-lock-with-gate-python"],
)
def test_a_pm_provisioned_tool_as_argv0_is_not_the_store(argv):
    """Hosted Windows run 38426498916: 264 refusals of PM's own ``uv lock``.

    Killing mutation: drop the ``_is_provisioned_tool`` term in ``classify`` ->
    both ids red with "REAL store".
    """
    real_root = _gateway_fence.real_root()
    if real_root is None:
        pytest.skip("no default hermes root resolvable on this host")
    root = str(real_root).replace("\\", "/")
    assert _gateway_fence.classify([tok.replace("{root}", root) for tok in argv]) is None


@pytest.mark.parametrize(
    "argv, env_key",
    [
        (["{root}/tools/uv-0.12.3-win32-x64/uv.EXE", "sync", "--directory", "{root}/profiles/alice"], None),
        (["bash", "-c", "{root}/tools/uv-0.12.3-win32-x64/uv.EXE lock"], None),
        (["{root}/tools/uv-0.12.3-win32-x64/nested/uv.EXE", "lock"], None),
        (["{root}/tools/uv-0.12.3-win32-x64/uv.EXE", "lock"], "UV_CACHE_DIR"),
        (["{root}/tools/uv-0.12.3-win32-x64/uv.EXE", "sync"], "UV_PROJECT_ENVIRONMENT"),
    ],
    ids=["tool-plus-store-arg", "tool-not-argv0", "tool-not-directly-provisioned",
         "uv-cache-on-store", "uv-project-env-on-store"],
)
def test_a_pm_tool_still_cannot_write_the_store(argv, env_key):
    """The argv[0] exemption is the binary only: an argument, a wrapper, or a uv cache /
    project venv on the store is still refused. Killing mutation: drop ``UV_CACHE_DIR`` and
    ``UV_PROJECT_ENVIRONMENT`` from ``_STORE_ENV_KEYS`` -> the two env ids red."""
    real_root = _gateway_fence.real_root()
    if real_root is None:
        pytest.skip("no default hermes root resolvable on this host")
    root = str(real_root).replace("\\", "/")
    env = {env_key: str(real_root / "cache" / "uv")} if env_key else None
    reason = _gateway_fence.classify([tok.replace("{root}", root) for tok in argv], env)
    assert reason is not None and "REAL store" in reason


def _assert_real_store_refusal(argv):
    """ANTI-VACUITY for the row above, and the older regression it replaced.

    Before 2026-08-31 the arm's escape was spelled "argv without a hermes entry
    point", and every one of these reached the operator's store unremarked -- an
    ``npm install`` into a real profile is exactly the class of write this fence
    exists to stop, and it was allowed for the sake of one read-only
    ``--version``. Both spellings of the escape are gone now; these stay red-on-
    regression for either of them coming back.
    """
    real_root = _gateway_fence.real_root()
    if real_root is None:
        pytest.skip("no default hermes root resolvable on this host")
    root = str(real_root).replace("\\", "/")
    reason = _gateway_fence.classify([tok.replace("{root}", root) for tok in argv])
    assert reason is not None
    assert "REAL store" in reason


# ── L3: the primitives actually refuse ─────────────────────────────────────
#
# Every test below carries ``live_system_guard_bypass``, and the mark is the
# claim rather than a convenience. Inside an ordinary test body the root
# conftest's autouse ``_live_system_guard`` sits IN FRONT of this fence and
# raises first — so an unmarked test would prove that guard, not this one, and
# would keep passing if this fence were deleted. The mark switches that
# fixture off for the test, reproducing the condition of the window the escape
# actually used (atexit: no fixture wrappers left anywhere) while everything
# else stays normal. What survives to refuse the spawn is this fence alone.


@pytest.mark.live_system_guard_bypass
def test_popen_refuses_the_measured_argv():
    with pytest.raises(GatewayFenceViolation) as excinfo:
        subprocess.Popen(
            [sys.executable, "-m", "hermes_cli.main", "--profile", "alice", "gateway", "run"]
        )
    assert "START a live hermes backend" in str(excinfo.value)


@pytest.mark.live_system_guard_bypass
def test_subprocess_run_refuses_the_measured_argv():
    with pytest.raises(GatewayFenceViolation):
        subprocess.run([sys.executable, "-m", "hermes_cli.main", "gateway", "run"], check=False)


@pytest.mark.live_system_guard_bypass
def test_fence_survives_a_teardown_of_every_monkeypatch():
    """The property that separates a process fence from a fixture guard.

    A fixture guard captures whatever ``subprocess.Popen`` is at setup and
    puts it back at teardown. A teardown here must therefore land on the
    FENCE's wrapper, not on the raw ``Popen`` — otherwise every teardown in
    the run reopens the hole for a moment, and the last teardown of the
    session reopens it for good.

    Scoped context rather than the shared ``monkeypatch`` fixture: ``undo()``
    takes no argument and would unwind every autouse guard in the tree (the
    ``_shared_monkeypatch_pin_tripwire`` in tests/conftest.py catches exactly
    that, and is right to).
    """
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(subprocess, "Popen", lambda *a, **k: "not the real thing")
        assert subprocess.Popen("anything") == "not the real thing"
    with pytest.raises(GatewayFenceViolation):
        subprocess.Popen([sys.executable, "-m", "hermes_cli.main", "gateway", "run"])


@pytest.mark.live_system_guard_bypass
def test_fence_holds_on_a_background_thread():
    """A thread outlives the test body; the fence is not thread-local."""
    caught: list[BaseException] = []

    def _spawn():
        try:
            subprocess.Popen(["hermes", "gateway", "run"])
        except BaseException as exc:  # recording, then re-asserted
            caught.append(exc)

    worker = threading.Thread(target=_spawn)
    worker.start()
    worker.join(timeout=10)
    assert not worker.is_alive()
    assert caught and isinstance(caught[0], GatewayFenceViolation)


# ── L2: the product chokepoint ─────────────────────────────────────────────


def test_spawn_detached_is_fenced_for_the_whole_session():
    gateway_windows = pytest.importorskip("hermes_cli.gateway_windows")
    with pytest.raises(GatewayFenceViolation) as excinfo:
        gateway_windows._spawn_detached()
    assert "single chokepoint" in str(excinfo.value)


def test_cold_start_helper_cannot_reach_a_live_spawn(monkeypatch):
    """Drive the exact function the atexit handler called.

    Cold-start now surfaces failures. The fence must be the cause of that
    refusal: it prints no PID and reaches the fenced spawn chokepoint.
    """
    from hermes_cli import gateway_windows, update_cmd

    monkeypatch.setattr(update_cmd, "_m", lambda: SimpleNamespace(
        _is_windows=lambda: True, _detect_venv_python_processes=list))
    monkeypatch.setattr("hermes_cli.gateway.find_gateway_pids", lambda **_k: [])
    calls: list[object] = []
    real_fenced = gateway_windows._spawn_detached

    def _recording(script_path=None):
        calls.append(script_path)
        return real_fenced(script_path)

    monkeypatch.setattr(gateway_windows, "_spawn_detached", _recording)

    with pytest.raises(RuntimeError, match="Could not cold-start Windows gateway"):
        update_cmd._cold_start_windows_gateway_after_update({"attested_generation": None})

    assert calls == [None], "the cold-start path did not reach _spawn_detached"


# ── L1: the atexit registration never happens ──────────────────────────────


def test_update_never_parks_a_gateway_resume_on_atexit(monkeypatch):
    """The root cause: no token, so nothing is parked for interpreter exit.

    Asserting on ``atexit.register`` rather than on the return value is
    deliberate — the escape was not that a token existed, it was that a
    callable holding it survived into a window with no guards left.
    """
    from hermes_cli import main as cli_main

    registered: list[object] = []
    monkeypatch.setattr(
        atexit, "register", lambda func, *a, **k: registered.append((func, a)) or func
    )

    monkeypatch.setattr(cli_main, "_is_windows", lambda: True)
    assert cli_main._pause_windows_gateways_for_update() is None
    assert registered == []


def test_the_pause_seam_is_defaulted_for_every_test_in_this_directory():
    """The seam itself, not just its answer on this host.

    Checking the RETURN VALUE alone is not a fence test, and measuring proved
    it: with the conftest default reverted, the production function still
    answered ``None`` here, because under a hermetic HERMES_HOME
    ``_profile_suffix()`` is empty, the task name resolves to the default
    ``Hermes_Gateway``, and this operator has only ``Hermes_Gateway_alice``
    registered. The escape depends on which task name the process happens to
    resolve — which is exactly the host-shaped fact a test must not rest on.
    (Reverted, ``test_update_autostash.py`` DOES bring the atexit registration
    and a real ``schtasks /Query /TN Hermes_Gateway_alice`` straight back;
    proof recorded in the field notes.)

    So the claim is the seam: for every test in this directory, the callable
    bound at ``hermes_cli.main`` is the conftest's default and not
    production's. That is red the moment the default is removed, on any host.
    """
    from hermes_cli import main as cli_main
    from hermes_cli import update_cmd

    bound = cli_main._pause_windows_gateways_for_update
    assert bound is not update_cmd._pause_windows_gateways_for_update, (
        "the autouse _no_windows_gateway_pause_token default is not installed — "
        "_cmd_update_impl would read this machine's live gateway table and "
        "Scheduled Task, and park a resume on atexit"
    )
    assert bound() is None


# ── Scoping: armed here, transparent everywhere else ───────────────────────
#
# The fence's first shape installed and refused in one act, and that reds
# another directory's honest work: importing this conftest at COLLECTION time
# armed a process-global refusal, and tests/agent_runtime's e2e tests spawn
# real `python -m hermes_cli.main harness serve` children on purpose. Measured
# 2026-08-31 on 671ae4f9a7 —
#
#   pytest tests/hermes_cli/test_env_export_prefix.py \
#          tests/agent_runtime/test_serve_socket_child_e2e.py -q
#   -> 2 failed, GatewayFenceViolation on a legitimate serve child
#
# — and 6 failed / 5 errors in the wave-close combined run. The claims below
# pin both halves of the fix: still refusing in here, transparent out there.


@pytest.mark.live_system_guard_bypass
def test_the_fence_is_armed_while_a_test_in_this_directory_runs():
    """The autouse arming fixture is what makes every L3 claim above true."""
    assert _gateway_fence.is_installed()
    assert _gateway_fence.is_armed()


@pytest.mark.live_system_guard_bypass
def test_a_disarmed_fence_passes_a_backend_argv_straight_through():
    """Out-of-directory spawns must reach production untouched.

    Disarming is what tests/agent_runtime gets for the whole of its run. The
    classifier still RECOGNISES the argv — that is deliberate, the fence has
    not forgotten what a backend looks like — but the wrapper must not act on
    it, or a real serve child never starts.

    Nothing is spawned here: the command is a hermes backend argv that would
    otherwise be refused, and it is only ever handed to the classifier and to
    a stand-in that records instead of executing.
    """
    argv = [sys.executable, "-m", "hermes_cli.main", "harness", "serve", "--ndjson"]
    assert _gateway_fence.classify(argv) is not None, (
        "the classifier should still recognise a backend argv while disarmed"
    )

    recorded: list[object] = []
    real_popen = subprocess.Popen
    try:
        _gateway_fence.disarm()
        assert not _gateway_fence.is_armed()
        # Stand in for the OS call so the pass-through is observable without
        # starting anything: if the fence still refused, this never runs.
        subprocess.Popen = lambda cmd, *a, **k: recorded.append(cmd)
        real_popen.__init__  # keep the reference obviously live
        subprocess.Popen(argv)
    finally:
        subprocess.Popen = real_popen
        _gateway_fence.arm()

    assert recorded == [argv], "a disarmed fence refused a spawn it should pass"
    assert _gateway_fence.is_armed(), "the fixture's arming must be restored"


@pytest.mark.live_system_guard_bypass
def test_disarming_cannot_lift_the_session_finish_latch():
    """Once latched, ``disarm()`` is a no-op — the atexit window stays covered.

    ``pytest_sessionfinish`` latches the refusal on for whatever the process
    does next. Nothing runs after that point that could legitimately want it
    off, and a stray ``disarm()`` from a lingering fixture teardown must not be
    able to reopen the window the escape used. Proven directly rather than
    trusted, then wound back so the rest of the run is unaffected.
    """
    from tests.hermes_cli import _gateway_fence as fence

    latched_before = fence._LATCHED
    try:
        fence.arm_permanently()
        fence.disarm()
        assert fence.is_armed()
    finally:
        fence._LATCHED = latched_before
        fence.arm()


def test_spawn_fence_forwards_profile_only_when_unarmed(monkeypatch, tmp_path):
    from hermes_cli import gateway_windows
    calls = []
    def fake_spawn(script_path=None, home=None):
        calls.append((script_path, home))
        return 123
    monkeypatch.setattr(gateway_windows, "_spawn_detached", fake_spawn)
    _gateway_fence._install_spawn_detached_stub()
    monkeypatch.setattr(_gateway_fence, "_ARMED", False)
    assert gateway_windows._spawn_detached(home=tmp_path) == 123
    assert calls == [(None, tmp_path)]
    monkeypatch.setattr(_gateway_fence, "_ARMED", True)
    with pytest.raises(GatewayFenceViolation):
        gateway_windows._spawn_detached(home=tmp_path)
    assert calls == [(None, tmp_path)]


def test_the_fence_and_the_live_guard_share_one_backend_classifier():
    """Fork-hygiene 2026-10-15: the fence's backend arm IS live_guard_classify's.

    A backend spawned from inside ``python -c`` code was invisible to the fence's own
    whitespace tokenizer; the shared classifier splits code words. Inert code naming
    the words stays allowed, as it does for the live guard.
    """
    from tests._downstream import live_guard_classify

    spawning = [sys.executable, "-c", "import subprocess; subprocess.run(['hermes', 'gateway', 'run'])"]
    inert = [sys.executable, "-c", "print('hermes gateway run')"]
    assert live_guard_classify.backend_spawn_subcommand(spawning, str) == "gateway"
    assert _gateway_fence.classify(spawning) is not None
    assert _gateway_fence.classify(inert) is None
