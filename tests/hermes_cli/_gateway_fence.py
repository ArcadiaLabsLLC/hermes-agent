"""Suite-wide fence: nothing under ``tests/hermes_cli`` starts a live gateway.

The hole this closes, measured on this Windows workstation 2026-08-31
(``tests/hermes_cli/test_update_autostash.py`` alone reproduces it in 7s)::

    test_update_autostash.py:187 test_cmd_update_skips_stash_restore_when_reset_fails
      -> hermes_cli/main.py:9482            cmd_update
      -> hermes_cli/update_cmd.py:3234      _cmd_update_impl
           atexit.register(_resume_windows_gateways_after_update,
                           {... "cold_start_if_installed": True})
    -- pytest process exit: EVERY fixture has torn down, every monkeypatch
       has been undone, HERMES_HOME is back to the operator's real value --
      -> update_cmd.py:2990 _refresh_windows_gateway_launchers
           schtasks /Query /TN Hermes_Gateway_alice        (the REAL task)
      -> update_cmd.py:2851 _cold_start_windows_gateway_after_update
      -> gateway_windows.py:990 _spawn_detached
           Popen: C:\\Python312\\python.exe -m hermes_cli.main
                  --profile alice gateway run              (LIVE, outlives us)

Three things make that escape invisible to the guards that already exist:

1. ``tests/conftest.py::_live_system_guard`` is an autouse **fixture**. Its
   subprocess wrappers are installed at test setup and removed at test
   teardown, so a callable parked on ``atexit`` runs in a window the fixture
   provably cannot cover. Every arm of that guard -- the backend-spawn
   classifier included -- is simply absent at interpreter exit.
2. ``_hermetic_environment`` redirects ``HERMES_HOME`` with ``monkeypatch``,
   which restores the *pre-test* value on teardown. On this host that value is
   the operator's real store (``X:\\Eternia\\.hermes``), and importing
   ``hermes_cli.main`` resolves it one step further to the real
   ``profiles/alice`` via the ``active_profile`` marker. So the exit-time
   spawn does not merely start a gateway -- it starts the operator's gateway.
3. Nothing in the chain fails. ``_cold_start_windows_gateway_after_update``
   is best-effort by design and swallows its own exceptions, so even a
   crashing spawn would have printed nothing a suite reader would read.

The fence therefore has three layers, and each one is placed at the level the
escape actually used:

* **L1 root cause** (``_no_windows_gateway_pause_token``, an autouse fixture):
  no test in this directory drives the REAL
  ``_pause_windows_gateways_for_update``. It returns ``None`` -- "no gateway
  to pause" -- so the atexit handler is never registered in the first place
  and no test ever reads the operator's live gateway process table or
  Scheduled Task. Tests that are *about* that path opt out with
  ``@pytest.mark.real_windows_gateway_pause`` and bring their own mocks.
* **L2 chokepoint** (``_install_process_fence``): ``gateway_windows
  ._spawn_detached`` -- the single function every Windows gateway start goes
  through -- is replaced for the whole session and never restored. Session
  scope, not fixture scope, is the entire point: it holds during collection,
  during teardown, on background threads, and at ``atexit``.
* **L3 backstop** (same installer): the subprocess spawn primitives are
  wrapped once, process-wide, and refuse a hermes-backend argv, the Windows
  gateway launcher scripts, a mutating ``schtasks`` verb, and any spawn whose
  argv or ``HERMES_HOME`` names the operator's real store root. This is the
  layer that catches a *future* path -- one that does not go through
  ``_spawn_detached`` and does not exist yet.

L3 deliberately duplicates part of the root conftest's classifier rather than
importing it: the root's version is built inside a fixture body and is not
callable from module scope, and the two answer different questions anyway
(the root guard asks "is this test misbehaving", this one asks "is this
PROCESS about to touch the operator's machine, whoever is on the stack").

Refusals raise ``GatewayFenceViolation``. That is a hard error on purpose --
the failure mode this replaces was silent.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path

from tests._downstream.live_guard_classify import (
    _without_python_c_argv,
    backend_spawn_subcommand,
)

#: Marker letting a test drive the real Windows gateway pause/resume path.
REAL_PAUSE_MARK = "real_windows_gateway_pause"

#: Subcommands that BOOT a backend when they follow a hermes entry point.

#: The persistence artifacts a Windows install launches the gateway through.
_LAUNCHER_BASENAMES = ("gateway.vbs", "gateway.cmd")

#: ``schtasks`` verbs that CHANGE the operator's registered task. ``/Query``
#: is read-only and stays allowed: it is how a test can still assert on the
#: install-detection branch, and reading a task cannot start one.
_SCHTASKS_MUTATING_VERBS = ("/create", "/delete", "/change", "/run", "/end")

class GatewayFenceViolation(RuntimeError):
    """A test (or something it left running) tried to touch the live gateway."""


#: Env var by which the canonical runner hands this module the operator's real
#: store root. TEST-ONLY, and deliberately not ``HERMES_REAL_HOME``: that name
#: is a production variable (``hermes_constants.py`` ``_iter_real_home_candidates``
#: — the OS-user home an ACP child inherits, not a store root) and
#: ``tests/conftest.py`` blanks it per test on purpose.
REAL_ROOT_ENV = "HERMES_TEST_REAL_ROOT"


def _real_hermes_root() -> Path | None:
    """The operator's real store root — the one this fence must never spawn at.

    Two sources, explicit first:

    1. ``HERMES_TEST_REAL_ROOT``, set by ``scripts/run_tests.sh`` from the
       production resolver BEFORE it drops the environment.
    2. ``hermes_constants.get_default_hermes_root()``, for a bare-pytest run
       from an operator shell — read from ``hermes_constants`` rather than
       ``os.environ`` so a suite started with ``HERMES_HOME`` already pointing
       somewhere hermetic still learns the path it must never spawn against.

    The explicit source exists because source 2 is BLIND under the canonical
    runner, and that was the whole arm's coverage. ``run_tests.sh`` execs
    ``env -i`` without HERMES_HOME (on purpose — ``tests/conftest.py`` installs
    a hermetic session home instead), this module imports after that home is
    already in the environment, and the resolver therefore answered with the
    throwaway TEMPDIR. Measured on this workstation 2026-09-03::

        run_tests.sh : C:\\...\\Temp\\hermes-test-home-g_quyxlh   (useless)
        bare pytest  : X:\\Eternia\\.hermes                       (correct)

    A temp directory minted milliseconds earlier appears in no argv, so
    :func:`_names_real_root` could never fire and the three tests in
    ``test_gateway_spawn_fence.py`` that drive this arm were asserting against
    it. The defence existed only on the path nobody is told to use.

    Order matters and explicit must win: under the runner the fallback names
    the session's hermetic home, and treating THAT as the forbidden root would
    refuse tests for using the sandbox they were given.
    """
    explicit = (os.environ.get(REAL_ROOT_ENV) or "").strip()
    if explicit:
        try:
            return Path(explicit).resolve()
        except Exception:
            return None
    try:
        from hermes_constants import get_default_hermes_root

        fallback = Path(get_default_hermes_root()).resolve()
    except Exception:
        return None
    # A bare run from a shell with no HERMES_HOME arrives with the session
    # home ``tests/conftest.py`` minted already in the environment, so the
    # resolver answers with THAT -- and the fence then refused every spawn whose
    # cwd or env sat in the sandbox it was handed (a fixture's ``git init``:
    # 22 errors in test_plugins_cmd_catalog.py, nekwo-ubuntu24 2026-10-27). A
    # path the suite minted is never the operator's store; the platform default
    # the conftest itself guards is.
    if _is_session_minted(fallback):
        from persistence.sqlite._state.guard import _real_platform_state_root

        return _real_platform_state_root()
    return fallback


#: Exported by ``tests/conftest.py`` (and ``tests/_downstream/session_home.py``)
#: alongside the session home it mints.
SANDBOX_ENV = "HERMES_TEST_SANDBOX_HOME"


def _is_session_minted(path: Path) -> bool:
    """True when *path* is (inside) the session home this test process minted."""
    sandbox = (os.environ.get(SANDBOX_ENV) or "").strip()
    if not sandbox:
        return False
    try:
        minted = Path(sandbox).resolve()
    except Exception:
        return False
    return path == minted or minted in path.parents


_REAL_ROOT = _real_hermes_root()


_INTERPRETER_BASENAME_RE = re.compile(r"^(pythonw?(\d+(\.\d+)*)?|node)(\.exe)?$")


def _is_interpreter_token(token: str) -> bool:
    """True when *token* (shell quotes stripped) names a Python or Node interpreter."""
    return bool(_INTERPRETER_BASENAME_RE.match(_basename(str(token).strip("'\""))))


def _tokens(cmd) -> list[str]:
    """Flatten a command into tokens without eating Windows backslashes."""
    if isinstance(cmd, (list, tuple)):
        raw = [str(token) for token in cmd]
    elif isinstance(cmd, (bytes, bytearray)):
        raw = [bytes(cmd).decode(errors="replace")]
    else:
        text = "" if cmd is None else str(cmd)
        try:
            raw = shlex.split(text)
        except ValueError:
            raw = text.split()
    raw = _without_python_c_argv(raw)
    # A wrapper's argument is itself a whole command (``bash -c "hermes
    # gateway run"``), so split on whitespace too. shlex would eat the
    # backslashes in a Windows path; a plain split cannot invent an entry
    # point, because a path containing spaces still ends in its own basename.
    tokens: list[str] = []
    for token in raw:
        tokens.extend(str(token).split())
    return tokens


def _basename(token: str) -> str:
    return str(token).replace("\\", "/").rsplit("/", 1)[-1].lower()


#: child-environment keys whose directory is where the child WRITES: the hermes
#: home, and the two a PM-run ``uv`` writes through (its cache, the project venv)
_STORE_ENV_KEYS = ("HERMES_HOME", "UV_CACHE_DIR", "UV_PROJECT_ENVIRONMENT")


def _names_real_root(text: str, env) -> bool:
    if _REAL_ROOT is None:
        return False
    needle = str(_REAL_ROOT).replace("\\", "/").lower()
    if needle in text.replace("\\", "/").lower():
        return True
    if not env:
        return False
    for key in _STORE_ENV_KEYS:
        value = env.get(key)
        if not value:
            continue
        # Lexical, never ``resolve()``: resolving a path under the real root
        # stats it, which ``tests/home_io_guard.py`` refuses with an
        # AssertionError -- swallowed here, so on a host whose real root is
        # the guarded ``~/.hermes`` (Linux) the env arm answered "not the store"
        # for the store itself (3 reds in test_gateway_spawn_fence.py under
        # scripts/run_tests.sh, nekwo-ubuntu24 2026-10-27).
        try:
            candidate = Path(os.path.abspath(os.path.expanduser(value)))
        except Exception:
            continue
        if candidate == _REAL_ROOT or _REAL_ROOT in candidate.parents:
            return True
    return False


def _is_provisioned_tool(token: str) -> bool:
    """True when *token* is a binary PM provisioned under ``<root>/tools/<tool>/``.

    Like an interpreter, the provisioned ``uv`` names a code install, not state:
    hosted Windows run 38426498916 refused 264 ``<root>/tools/uv-*/uv.EXE lock``
    spawns from the PM dependency tests. Only argv[0] qualifies, and only while
    the child's cache, project venv and home stay off the store
    (``_STORE_ENV_KEYS``); an argument naming the store is still refused.
    """
    if _REAL_ROOT is None:
        return False
    tools = str(_REAL_ROOT / "tools").replace("\\", "/").lower() + "/"
    path = str(token).strip("'\"").replace("\\", "/").lower()
    return path.startswith(tools) and path[len(tools):].count("/") == 1


def classify(cmd, env=None, executable=None) -> str | None:
    """Return why this spawn is refused, or ``None`` when it is allowed."""
    tokens = _tokens(cmd)
    if not tokens:
        return None
    " ".join(tokens)

    # The backend arm is the live guard's own classifier (one owner: the inert
    # ``python -c`` rule and the code-word split live there, nowhere else).
    spawned = bytes(cmd).decode(errors="replace") if isinstance(cmd, (bytes, bytearray)) else cmd
    backend = backend_spawn_subcommand(spawned, lambda c: "" if c is None else str(c),
                                       {"executable": executable})
    if backend is not None:
        return (
            f"it would START a live hermes backend (`{backend}`). A real boot "
            "resolves its own runtime root, binds a port and OUTLIVES the "
            "test process"
        )

    for token in tokens:
        if _basename(token) in _LAUNCHER_BASENAMES:
            return (
                "it runs an installed Windows gateway launcher script "
                f"({_basename(token)}), which starts the real gateway"
            )

    if any(_basename(token) in ("schtasks", "schtasks.exe") for token in tokens):
        lowered = [str(token).lower() for token in tokens]
        for verb in _SCHTASKS_MUTATING_VERBS:
            if verb in lowered:
                return (
                    f"it would run `schtasks {verb}` against this machine's real "
                    "Task Scheduler"
                )

    # The real-store arm refuses any argv that names the operator's store. What
    # it must catch is a hermes process coming up ON that store: the second half
    # of the measured escape.
    #
    # It carried ONE exemption from 2026-08-31 to 2026-09-04 -- the read-only
    # ``agent-browser --version`` capability probe that
    # ``hermes_constants.agent_browser_runnable`` spawns to tell a working
    # binary from a dangling npm symlink (#48521). The probe is harmless in
    # itself; what made it reach the fence at all was that it resolves through
    # ``shutil.which("agent-browser")`` -- the operator's PATH, which
    # ``run_tests.sh`` forwards verbatim and no profile redirection can touch.
    # The exemption was therefore a hole in the real-store rule kept open for
    # production call sites that had no test seam.
    #
    # All three now have one, each the same shape (``None`` on every production
    # call site, so behavior is unchanged):
    #   * ``doctor`` (2026-09-03; since 2026-09-24 upstream's own
    #     ``doctor_tools.agent_browser_runnable``, stubbed by the directory conftest)
    #   * ``dep_ensure._browser_available`` / ``dependency_status`` /
    #     ``ensure_dependency``, threaded from
    #     ``main.cmd_postinstall(agent_browser_runnable_override=...)``  (2026-09-04)
    #   * ``nous_subscription._has_agent_browser`` /
    #     ``_local_browser_runnable`` / ``get_nous_subscription_features`` /
    #     ``apply_nous_managed_defaults``  (2026-09-04)
    # so the exemption is deleted and the real-store arm is unconditional again.
    #
    # A Python INTERPRETER token is not evidence of the store: an interpreter
    # names a code install, and the gate's own venv lives under
    # ``<root>/installs/.../test-environment`` -- matched as text, every
    # ``sys.executable`` spawn in this directory was refused (2026-10-07: 80
    # refusals, ~15 reds on main). The store is reached through HERMES_HOME or
    # through an argument that names it; both stay refused.
    #
    # The same holds for the provisioned Node (``<root>/tools/node-*/node.exe``,
    # spawned by upstream's desktop build-freshness recorder) and for an
    # interpreter quoted inside a ``bash -lic '...'`` wrapper string, where the
    # token arrives as ``'<path>/python.exe'`` (v0.21.6 merge, 2026-10-10: 11
    # refusals across test_desktop_update_verify / test_completion_backlog).
    store_text = " ".join(
        token for position, token in enumerate(tokens)
        if not _is_interpreter_token(token) and not (position == 0 and _is_provisioned_tool(token))
    )
    if _names_real_root(store_text, env):
        return (
            f"it would run hermes against the operator's REAL store ({_REAL_ROOT}). "
            "Tests run against the hermetic home that tests/conftest.py's "
            "_hermetic_environment fixture provides"
        )

    return None


# ── Arming: the wrappers are permanent, the REFUSAL is scoped ──────────────
#
# The wrappers below are installed once and never removed — that is what makes
# the atexit window reachable at all, and it must not change. But "installed"
# and "refusing" have to be two different things, because this module is
# imported the moment pytest COLLECTS anything under tests/hermes_cli, and in a
# combined run that is the same process that later runs tests/agent_runtime.
# Those tests spawn real ``hermes_cli.main harness serve`` children ON PURPOSE
# (test_serve_socket_child_e2e, test_gateway_peer_cross_install_chat_e2e,
# test_gateway_peer_two_roots_e2e) against their own sandboxed roots, and a
# process-global refusal reds them: measured 2026-08-31, 6 failed / 5 errors in
# the wave-close run, every one of them green in isolation.
#
# So the refusal is ARMED:
#   * for the duration of each test that lives under tests/hermes_cli — the
#     autouse fixture in this directory's conftest is exactly that scope, since
#     a directory conftest's fixtures run for its own items and nothing else;
#   * permanently from ``pytest_sessionfinish`` onward, which is the window the
#     escape actually used. Arming is a FLAG, not an atexit handler, so it does
#     not have to win a LIFO race against the handler ``_cmd_update_impl``
#     registered mid-test: the wrapper reads the flag when the spawn is
#     attempted, and by then the latch is down.
#
# Everywhere else — collection, tests outside this directory, their fixtures
# and their children — the wrappers pass straight through.

_ARMED = False
_LATCHED = False


def arm() -> None:
    """Refuse gateway/backend spawns from now until :func:`disarm`."""
    global _ARMED
    _ARMED = True


def disarm() -> None:
    """Stop refusing — unless the session-finish latch is already down."""
    global _ARMED
    _ARMED = _LATCHED


def arm_permanently() -> None:
    """Latch the refusal on for the rest of the process (the atexit window)."""
    global _ARMED, _LATCHED
    _LATCHED = True
    _ARMED = True


def is_armed() -> bool:
    return _ARMED


def _refuse(primitive: str, cmd, reason: str):
    raise GatewayFenceViolation(
        f"tests/hermes_cli gateway fence: blocked {primitive}({cmd!r}) — "
        f"{reason}.\n"
        "The wrappers are process-wide and are never removed, so this fence "
        "still covers background threads and atexit handlers — the window the "
        "measured escape actually used. The REFUSAL is armed only for tests "
        "under tests/hermes_cli and from session finish onward, so it is not "
        "what you are seeing if you are outside that directory (see "
        "tests/hermes_cli/_gateway_fence.py).\n"
        "Drive the code in-process (build the parser, call the handler, fake "
        "the transport) instead of spawning, or — if the test is ABOUT the "
        "Windows gateway pause/resume path — mark it "
        f"@pytest.mark.{REAL_PAUSE_MARK} and mock the spawn yourself."
    )


_INSTALLED = False


def _install_spawn_wrappers() -> None:
    """Wrap the spawn primitives once, for the life of the process."""
    real_popen = subprocess.Popen

    class _FencedPopen(real_popen):  # type: ignore[misc, valid-type]
        def __init__(self, cmd, *args, **kwargs):
            if _ARMED:
                reason = classify(cmd, kwargs.get("env"), kwargs.get("executable"))
                if reason:
                    _refuse("subprocess.Popen", cmd, reason)
            super().__init__(cmd, *args, **kwargs)

    _FencedPopen.__name__ = "Popen"
    _FencedPopen.__qualname__ = "Popen"
    subprocess.Popen = _FencedPopen

    for name in ("run", "call", "check_call", "check_output"):
        real = getattr(subprocess, name)

        def _make(primitive, func):
            def _fenced(cmd, *args, **kwargs):
                if _ARMED:
                    reason = classify(cmd, kwargs.get("env"), kwargs.get("executable"))
                    if reason:
                        _refuse(f"subprocess.{primitive}", cmd, reason)
                return func(cmd, *args, **kwargs)

            _fenced.__name__ = f"_fenced_{primitive}"
            if hasattr(func, "__class_getitem__"):
                _fenced.__class_getitem__ = func.__class_getitem__
            return _fenced

        setattr(subprocess, name, _make(name, real))

    real_system = os.system
    real_os_popen = os.popen

    def _fenced_system(command):
        if _ARMED:
            reason = classify(command)
            if reason:
                _refuse("os.system", command, reason)
        return real_system(command)

    def _fenced_os_popen(cmd, *args, **kwargs):
        if _ARMED:
            reason = classify(cmd)
            if reason:
                _refuse("os.popen", cmd, reason)
        return real_os_popen(cmd, *args, **kwargs)

    os.system = _fenced_system
    os.popen = _fenced_os_popen


def _install_spawn_detached_stub() -> None:
    """Replace the Windows gateway's single spawn chokepoint for the session.

    Importing ``gateway_windows`` is safe on every platform (it only *raises*
    when a Windows-only function is called), so the stub is installed
    unconditionally: a POSIX run that ever reaches this call site should red
    the same way a Windows one does.
    """
    try:
        from hermes_cli import gateway_windows
    except Exception:
        return

    real_spawn_detached = gateway_windows._spawn_detached

    def _fenced_spawn_detached(script_path=None, home=None):
        if not _ARMED:
            # Outside this directory's tests the chokepoint is not ours to
            # close; hand the call back to production unchanged.
            return real_spawn_detached(script_path, home=home)
        _refuse(
            "gateway_windows._spawn_detached",
            script_path,
            "it is the single chokepoint every Windows gateway start goes "
            "through, and a spawned gateway outlives the suite",
        )

    gateway_windows._spawn_detached = _fenced_spawn_detached


def install() -> None:
    """Install every layer. Idempotent; never uninstalled."""
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    _install_spawn_wrappers()
    _install_spawn_detached_stub()


def is_installed() -> bool:
    return _INSTALLED


def real_root() -> Path | None:
    return _REAL_ROOT


__all__ = [
    "REAL_PAUSE_MARK",
    "REAL_ROOT_ENV",
    "GatewayFenceViolation",
    "arm",
    "arm_permanently",
    "classify",
    "disarm",
    "install",
    "is_armed",
    "is_installed",
    "real_root",
]
