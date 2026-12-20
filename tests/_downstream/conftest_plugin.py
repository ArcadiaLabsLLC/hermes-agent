"""Fork-owned root test plugin (seam Stage 5), imported by the fork-only root
``conftest.py`` right after pytest registers ``tests/conftest.py`` (lane CARRY3;
that upstream file's ``pytest_plugins`` line is gone).

Every fixture, hook and constant here was fork-added to ``tests/conftest.py``;
moving them leaves that upstream file carrying none of them (only
the in-place edits of upstream names that the Stage 3 PR series owns). A plugin
imported by name registers its fixtures session-wide (node id
``""``), one level above the root conftest's ``tests`` scope, so the autouse
fixtures here set up before the conftest's and tear down after them. The two
that import production modules request ``_hermetic_environment`` so they still
run inside the sandbox, as they did when alphabetical order put them after it.
"""

from __future__ import annotations

import itertools
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

from tests._downstream.id_markers import (  # hook re-exports
    NO_LIVE_GATEWAY_MARK,
    pytest_collection_modifyitems,
    pytest_make_collect_report,
    pytest_runtest_setup,
)
# The mark NAMES the id table applies, spelled once (id_markers/reasons.py):
# registered below, read by the consumer fixtures.
from tests._downstream.real_browser_fence import _no_real_browser_spawn  # autouse fence
from tests._downstream.host_disk_room import (  # id-marked fixture + hook re-export
    _host_disk_has_room,
    pytest_configure_host_disk_room,
)
from tests._downstream.fork_files_travel import (  # id-marked fixture + hook re-export
    _fork_files_travel,
    pytest_configure_fork_files_travel,
)
from tests._downstream.upstream_test_steers import (  # id-marked fixtures + hook re-export
    _assistant_api_content_identity,
    _git_optional_locks_on,
    _managed_python_follows_get_python_path,
    _test_python_on_path,
    pytest_configure_upstream_test_steers,
)
from tests._downstream.store_pnpm_on_path import (  # id-marked fixture + hook re-export
    _store_pnpm_on_path,
    pytest_configure_store_pnpm_on_path,
)
from tests._downstream.state_db_scope import _state_db_resolves_through_scope, _test_store_lifetime
from tests._downstream.state_db_no_fsync import _state_db_no_fsync  # autouse (suite speed, r-state)
from tests._downstream.session_db_template import session_db_from_template  # autouse (D3.11, h1-setup)
from tests._downstream.home_config import _home_carries_a_config  # autouse (h1-setup)
from tests._downstream.bash_probe_memo import _bash_probe_memo  # autouse (suite speed, r-state)
from tests._downstream.bash_resolution_reset import _bash_resolution_reset  # autouse (q-pm)
from tests._downstream.terminal_pinned_hermes_off import _terminal_pinned_hermes_off  # autouse (RT-AGENT-TERMINAL)
from tests._downstream.tool_registry_scope import (  # autouse mark + teardown restore (plan S3)
    _tool_registry_scope,
    pytest_runtest_teardown_tool_registry,
)
from tests._downstream.plugin_discovery_cache import (  # autouse + reset fixture (ruling 2026-10-10)
    _plugin_discovery_cache,
    cold_plugin_discovery,
)
from tests._downstream.plugin_load_memo import _plugin_load_memo  # autouse (suite speed, h3-plugins)
from tests._downstream.parse_memo import _bundled_parse_memo  # autouse (suite speed, w2-speed-b)
from tests._downstream.plugin_module_keep import _plugin_module_keep  # autouse, opt-in env, OFF (h3-plugins)
from tests._downstream.teardown_plugin_delivery import (  # teardown hook (suite speed, h6-collect)
    pytest_runtest_teardown_plugin_delivery,
)
from tests._downstream.named_files_collect import (  # collect hooks (suite speed, h6-collect; FH-WORK-STORE-FIXTURE-LOST-IN-ONE-PROCESS)
    pytest_collection_contiguous_args,
    pytest_ignore_collect_named_files,
)
from tests._downstream.version_info_scope import _version_info_scope  # autouse (q-chain)
from tests._downstream.git_audit import (  # hook re-export (opt-in, design sweep D3.16)
    pytest_configure_git_audit,
)
from tests._downstream.doctor_live_home import (  # hook re-export (FH-FOOTPRINT-FORK-TEST-HUNKS-OUT)
    pytest_runtest_setup_doctor_live_home,
)
from tests._downstream.idle_box import (  # hook re-exports (owner ruling 2026-10-10)
    pytest_collection_modifyitems_idle_box,
    pytest_configure_idle_box,
    pytest_runtest_setup_idle_box,
)
from tests._downstream.install_sh_windows_bash import (  # hook + fixture re-exports (v0.23.1 merge)
    _install_sh_bare_bash_resolves_by_path,
    pytest_collection_modifyitems_install_sh,
)
from tests._downstream.child_job import (  # hook and fixture re-exports
    _children_die_with_the_test,
    pytest_configure_child_job,
)
from tests._downstream.body_patch_scope import (  # hook re-exports (p10 S-A1, FORK-PATCH-IN-TEARDOWN)
    BODY_PATCH_MARK as _BODY_PATCH_MARK,
    pytest_fixture_setup,
    pytest_pyfunc_call,
)
from tests._downstream.git_env_memo import _git_env_memo  # autouse (suite speed, p10-bar)
from tests._downstream import child_startup, registry_write_fence, server_shutdown_poll
from tests._downstream import seal  # the one test seal (FH-ONE-TEST-SEAL)
from tests._downstream.seal import (  # autouse fixture + hook re-exports
    _test_seal,
    pytest_fixture_setup_test_seal,
    pytest_runtest_setup_test_seal,
    pytest_runtest_teardown_test_seal,
    pytest_terminal_summary_test_seal,
)
from tests._downstream.fork_readonly_readers import file_reads_through
from tests._downstream.id_markers.reasons import (
    ALLOW_CLAUDE_CODE_CREDENTIALS_FILE_MARK as _ALLOW_CLAUDE_CODE_CREDENTIALS_FILE_MARK,
    CLAUDE_HOME_IS_TMP_PATH_MARK as _CLAUDE_HOME_IS_TMP_PATH_MARK,
    COLD_PLUGIN_DISCOVERY_MARK as _COLD_PLUGIN_DISCOVERY_MARK,
    PLATFORM_HOME_IS_TMP_PATH_MARK as _PLATFORM_HOME_IS_TMP_PATH_MARK,
    NO_REAL_ORPHAN_REAP_MARK as _NO_REAL_ORPHAN_REAP_MARK,
    REAL_PROCESS_TABLE_MARK as _REAL_PROCESS_TABLE_MARK,
    SCOPED_MONKEYPATCH_UNDO_MARK as _SCOPED_MONKEYPATCH_UNDO_MARK,
    SHUTDOWN_CRON_DRAIN_PINNED_MARK as _SHUTDOWN_CRON_DRAIN_PINNED_MARK,
    STATE_DB_RESOLVES_THROUGH_SCOPE_MARK as _STATE_DB_RESOLVES_THROUGH_SCOPE_MARK,
    STRIP_REAL_HOME_PATH_MARK as _STRIP_REAL_HOME_PATH_MARK,
    UPSTREAM_WIRE_UNBRIEFED_MARK as _UPSTREAM_WIRE_UNBRIEFED_MARK,
)

# Process-wide, at import: no test in this process writes the real Windows registry.
registry_write_fence.install()
# Process-wide, at import: every child a test spawns inherits the start-up shortcut (q-chain).
child_startup.install()
# Process-wide, at import: a test's socketserver notices shutdown() within 50 ms (w2-speed-b).
server_shutdown_poll.install()
# Process-wide, at import: the threads and children a test starts are counted (FH-ONE-TEST-SEAL).
seal.install()


# ── Opt-in test-temp root (suite-perf Stage 7, ruled 2026-09-01) ─────────────
# Defender real-time scanning taxes every test file-op 2.3–2.9× on
# non-excluded paths, and %TEMP% — where every tmp_path and hermetic
# HERMES_HOME otherwise lands — is not excluded on the operator's machine
# (the plan's §5 churn table). `HERMES_TEST_TMP_ROOT` names a DEDICATED,
# scan-excluded, throwaway directory (the operator's is `X:\Eternia\test-tmp`,
# inside their existing `X:\Eternia\` exclusion). When it names a real
# directory, the whole session's temp — this process AND every spawned child,
# which inherits the env — moves under a fresh per-run subdir there. Absent or
# missing, NOTHING changes: the opt-in degrades to today's behavior, never to
# an error. `tempfile.tempdir` is set as well as the env because the module
# caches its answer on first use, and pytest has usually asked before conftest
# imports. Each process removes its OWN run-dir when its session ends green
# (kept on a red session, for debugging); whatever is left — red sessions,
# killed processes — is pruned once it is a day old. The keep was 7 days until
# 2026-09-24, when every process also KEPT its dir: ~1,840 dirs per gate run,
# 14,901 in the operator's root that day (lane SUITE2).
#
# The prune runs at most once per `_PRUNE_INTERVAL_SECONDS` per root, not once
# per process. This function runs at IMPORT in every per-file pytest process
# (~1,840 per validated-scope run), and the unthrottled sweep was the fork's
# largest suite cost: measured 2026-09-24 (lane SPEED, the note
# `docs/agent-runtime-harness/planned/suite-cost-centres-2026-09-24.md`) the
# operator's root held 14,901 run-dirs, 322 of them aged dirs that
# `rmtree(ignore_errors=True)` could NOT remove — git writes its objects
# read-only, and on Windows a read-only file refuses deletion — so every
# process re-scanned the whole root and re-failed the same 322 trees. The
# stamp makes the sweep a session-of-runs cost; the chmod-and-retry makes it
# actually finish, so the same trees are not retried forever.
_PRUNE_INTERVAL_SECONDS = 3600
_PRUNE_STAMP = ".prune-stamp"
_RUN_DIR_KEEP_SECONDS = 24 * 3600


def _rmtree_readonly_too(path: str) -> None:
    def _retry_writable(func, target, _exc):
        try:
            os.chmod(target, 0o700)
            func(target)
        except OSError:
            pass

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_retry_writable)
    else:  # pragma: no cover - 3.11 floor
        shutil.rmtree(path, onerror=lambda f, p, e: _retry_writable(f, p, e[1]))


def _sweep_system_temp_named(environ, root: str, now: float) -> list[str]:
    """This repo's aged leftovers in the system temp dir, removed and NAMED (D3.08):
    one line each on stderr and in ``<root>/.temp-sweep.log``."""
    from tests._downstream.temp_prefixes import sweep_system_temp, system_temp_dirs

    removed = sweep_system_temp(system_temp_dirs(environ, root), now=now, rmtree=_rmtree_readonly_too)
    if removed:
        try:
            with open(os.path.join(root, ".temp-sweep.log"), "a", encoding="utf-8") as log:
                log.writelines(f"{int(now)} removed {path}\n" for path in removed)
        except OSError:
            pass
        for path in removed:
            print(f"hermes temp sweep: removed {path}", file=sys.stderr)
    return removed


def _maybe_redirect_test_tmp(environ: dict = os.environ) -> str | None:
    root = (environ.get("HERMES_TEST_TMP_ROOT") or "").strip()
    if not root or not os.path.isdir(root):
        return None
    import time

    now = time.time()
    stamp = os.path.join(root, _PRUNE_STAMP)
    try:
        due = now - os.stat(stamp).st_mtime >= _PRUNE_INTERVAL_SECONDS
    except OSError:
        due = True
    if due:
        # Stamp BEFORE sweeping so the processes starting alongside this one
        # skip instead of racing it through the same trees.
        try:
            with open(stamp, "a", encoding="utf-8"):
                pass
            os.utime(stamp, (now, now))
        except OSError:
            pass
        cutoff = now - _RUN_DIR_KEEP_SECONDS
        for entry in os.scandir(root):
            try:
                if entry.is_dir() and entry.stat().st_mtime < cutoff:
                    _rmtree_readonly_too(entry.path)
            except OSError:
                pass
        if environ is os.environ:  # never a passed-in environ: the system temp is real
            _sweep_system_temp_named(environ, root, now)
    run_dir = tempfile.mkdtemp(prefix="run-", dir=root)
    for key in ("TMP", "TEMP", "TMPDIR"):
        environ[key] = run_dir
    if environ is os.environ:
        tempfile.tempdir = run_dir
    return run_dir


_TEST_TMP_RUN_DIR = _maybe_redirect_test_tmp()


def _release_test_tmp_run_dir(run_dir: str | None, exitstatus: int | None) -> bool:
    """Remove this process's run-dir if its session ended green (exit 0, or 5 =
    nothing collected). A red or unfinished session keeps it for debugging; the
    day-old prune above reclaims it. Returns whether it removed the dir."""

    if not run_dir or exitstatus not in (0, 5):
        return False
    _rmtree_readonly_too(run_dir)
    return not os.path.exists(run_dir)


class _TmpRunRelease:
    """The at-exit release of this process's run-dir, holding the status its session ended with."""

    def __init__(self, run_dir: str) -> None:
        self.run_dir = run_dir
        self.status: int | None = None

    def pytest_sessionfinish(self, exitstatus):  # pytest hook
        self.status = int(exitstatus)

    def release(self) -> bool:
        return _release_test_tmp_run_dir(self.run_dir, self.status)


def pytest_addoption(parser, pluginmanager):  # pytest hook
    """Arm the run-dir release as this plugin registers (a historic hook: it runs at once).

    The release is a plugin of the session's own manager, so the status it reads is that
    session's. It runs at EXIT, not at sessionfinish: ``tempfile.tempdir`` points into the
    run-dir, and pytest's own teardown after sessionfinish may still ask for a temp file.
    Armed at registration, so atexit's LIFO order runs it after every handler registered
    later in the session.
    """
    if _TEST_TMP_RUN_DIR is None:
        return
    import atexit

    release = _TmpRunRelease(_TEST_TMP_RUN_DIR)
    pluginmanager.register(release, "hermes_test_tmp_release")
    atexit.register(release.release)


# HERMES_* vars the FORK blanks before every test, in addition to upstream's
# ``tests/conftest.py::_HERMES_BEHAVIORAL_VARS`` (which ``_hermetic_environment``
# deletes). Kept here so that upstream tuple stays upstream's bytes; the
# autouse fixture below deletes these the same way.
_DOWNSTREAM_BEHAVIORAL_VARS = frozenset({
    # HERMES_HOME is sandboxed below (step 3), but HERMES_HEAD_HOME OUTRANKS it:
    # get_hermes_head_home() (agent_runtime/install_roots/profile_home.py:91-107) returns HERMES_HEAD_HOME
    # verbatim and only falls back to get_hermes_home() when it is unset. The
    # Launcher's serve exports HERMES_HEAD_HOME=<root>/profiles/base, so a suite
    # run from a Launcher-shaped shell inherited the operator's LIVE head home
    # while HERMES_HOME was hermetic — and that home is not read-only config: it
    # selects the SessionDB the Mission Control transcript store WRITES to, and
    # it flips hermes_head_home_is_authoritative() True, which changes which
    # branch the fail-closed guards in persona_chat_history take. Deleting (not
    # re-pinning) is the fix: unset is what CI has, and unset degrades to the
    # already-sandboxed HERMES_HOME. Tests of head-home behavior set it
    # explicitly in their own fixtures, which run after this one.
    "HERMES_HEAD_HOME",
    # The eternia-harness plugin ``os.environ.setdefault()``s this at register() (lane
    # DOORS-A 2026-09-24); a discovery in one test would otherwise raise every later
    # test's kanban claim TTL from upstream's 900 s to 2700 s.
    "HERMES_KANBAN_CLAIM_TTL_SECONDS",
    # The detached-service marker, and it SHORT-CIRCUITS a fallback rather than
    # merely tinting one. ``_windows_gateway_should_absorb_console_controls``
    # (``hermes_cli/gateway.py:1737``) returns True the moment this reads as a
    # truthy word and never reaches the ``sys.stdin.isatty()`` branch below it;
    # ``gateway.py:4924`` then installs ``SIG_IGN`` for SIGINT/SIGBREAK and calls
    # ``SetConsoleCtrlHandler(NULL, TRUE)``. So the suite exercised a DIFFERENT
    # branch of a signal-handling decision depending on whose shell launched it.
    # The Windows service wrappers export it verbatim (``gateway_windows.py:413``,
    # ``:498``, ``:816``, ``:883``), and an operator shell descended from one
    # inherits it — which is exactly how it came to be set live on the machine
    # that found this. Deleted rather than re-pinned, per HERMES_HEAD_HOME above:
    # unset is what CI has, and unset degrades to the isatty() fallback, which
    # under pytest's captured stdin answers the sandboxed way. Both branches are
    # covered by tests that set it explicitly (``tests/hermes_cli/test_gateway.py``
    # :259 deletes it, :289 sets it), and those run after this fixture.
    "HERMES_GATEWAY_DETACHED",
    # The charsheet draftsman seam (RL-26). Set to "fake" it rebinds the ONE
    # charsheet provider door to a local Pillow drawing — which is exactly the
    # right thing for a sandboxed child and exactly the wrong thing to inherit
    # from an operator shell mid-suite: every charsheet test that patches
    # ``pipeline._generate_image`` would keep passing while the test that pins
    # the DEFAULT door read the operator's environment instead of the default.
    # Unset is what CI has; the tests that exercise it set it themselves, after
    # this fixture.
    "HERMES_CHARSHEET_DRAFTSMAN",
    # ── Path-shaped discovery overrides ──────────────────────────────────────
    # Every one of these REDIRECTS a lookup at a filesystem path the operator
    # controls: which profile name the kanban/author defaults resolve to
    # (``agent_runtime/agents/profiles/profile_context.py:129``, ``hermes_cli/kanban_db.py:9450``),
    # which auth home and shared-secret dir the credential resolver reads, which
    # skill / MCP / plugin trees discovery walks, which ``hermes`` binary, TUI
    # bundle and web dist a launcher shells out to, and which home the ACP child
    # inherits. That is the same hazard class as HERMES_HEAD_HOME — not "a flag
    # tints a default" but "a path outside the sandbox wins" — and unlike
    # HERMES_HEAD_HOME it is not one variable but the whole discovery surface.
    #
    # These are blanked as a SET rather than one at a time on purpose. "Not
    # currently set on this machine" is a fact about one operator's shell on one
    # day, not a property of the code: HERMES_HEAD_HOME was also unset until the
    # Launcher's serve started exporting it, and it took a live incident to
    # notice. Test files already hand-roll a private defence against exactly
    # these names leaking in — ``test_skill_publishability.py:38`` pops HERMES_SHARED_SKILLS,
    # ``tests/agent/test_external_skills.py:88`` pops the same one, and
    # ``tests/agent/test_copilot_acp_client.py:200`` names an "ambient
    # HERMES_REAL_HOME". Four independent workarounds for one missing central
    # blank is the argument for blanking centrally.
    #
    # Unset is what CI has for all of them: the HERMES_* names
    # ``scripts/run_tests.sh`` forwards into the per-file subprocesses are
    # HERMES_RUN_SLOW_PET_TESTS, HERMES_E2E_BROWSER, HERMES_TEST_TMP_ROOT and
    # HERMES_TEST_REAL_ROOT — none of which is on this list, all four
    # test-only — and ``.github/workflows/tests.yml`` sets none of these.
    # Tests that need one set it explicitly with monkeypatch, after this.
    #
    # HERMES_TEST_REAL_ROOT is worth naming here because it looks like the
    # opposite of this fixture's job: it carries the operator's REAL store root
    # into the hermetic env. It is not a redirect — nothing production reads it.
    # It is the FORBIDDEN path, handed to ``tests/hermes_cli/_gateway_fence.py``
    # so that fence can refuse a spawn aimed at it. HERMES_HOME stays unset and
    # step 3 below still installs the per-test temp home.
    "HERMES_PROFILE",
    "HERMES_AUTH_HOME",
    "HERMES_SHARED_AUTH_DIR",
    "HERMES_OPTIONAL_SKILLS",
    "HERMES_OPTIONAL_MCPS",
    "HERMES_BUNDLED_SKILLS",
    "HERMES_SHARED_SKILLS",
    "HERMES_BUNDLED_PLUGINS",
    "HERMES_BIN",
    "HERMES_TUI_DIR",
    "HERMES_WEB_DIST",
    "HERMES_REAL_HOME",
    # Upstream's MCP reconcile chore (``gateway/run_profile_reconcile.py::_mcp_config_reconciler``
    # -> ``load_hermes_dotenv(override=True)``) writes a served profile's .env into os.environ
    # under a multiplexed gateway, past monkeypatch: tests/gateway/test_housekeeping_profile_scope.py
    # left ``https://a.example/v1`` here for every later test in the process (L7.19, 7 reds in
    # test_anon_auth_core.py / test_anon_failure_modes.py). Unset is what CI has.
    "NOUS_INFERENCE_BASE_URL",
    # A turn's session id and turn authority (RT-PKG-THREE-HERMES-TESTS-RED-ON-CLEAN-MAIN-CHECK-TODAYS-CODE-AGAIN's
    # sequel, lane w1220t-hmreds3): upstream's ``gateway/session_context.py::set_current_session_id`` writes
    # HERMES_SESSION_ID into os.environ past monkeypatch whenever a test builds an agent or compresses, and the
    # pooled reset only clears the ContextVars, so ``get_session_env`` falls through to the leaked value. The
    # harness CLI then reads every later in-process command as a turn's shell and refuses it ``scope_denied``
    # (``hermes_cli/harness_parts/cli_authority.py::cli_authority``): persona set-context, the coordinator's
    # create and the realm agents CLI went red only in big batches. Unset is what CI has.
    "HERMES_SESSION_ID",
    "HERMES_SESSION_TURN_AUTHORITY",
})


@pytest.fixture(autouse=True)
def _downstream_behavioral_vars_scrubbed(monkeypatch):
    """Delete the fork's behavioural HERMES_* vars (see the set above)."""
    for name in _DOWNSTREAM_BEHAVIORAL_VARS:
        monkeypatch.delenv(name, raising=False)
    # The same leak's ContextVar half: an earlier test in this file that bound a session leaves it bound for
    # the next (the pooled reset clears the vars once per file). Unbound is what a fresh process has.
    session_context = sys.modules.get("gateway.session_context")
    if session_context is not None:
        session_context.reset_session_vars()


# ── The tree-wide no-undo tripwire (ML-14 / C21, EG-0.1) ───────────────────
#
# Every autouse guard in this file installs itself through ``monkeypatch`` —
# ONE MonkeyPatch instance per test function, shared by every fixture that
# requests it AND by the test body. Its ``undo()`` takes no argument and
# unwinds the ENTIRE stack; it cannot drop "the patch I made". So a body that
# calls ``monkeypatch.undo()`` to drop its own stub also takes down
# ``_hermetic_environment`` (HERMES_HOME redirected to a tempdir, every
# credential-shaped env var blanked), ``_kanban_write_guard``,
# ``_live_system_guard``, ``_audio_playback_guard``,
# ``_neutralize_webbrowser`` and ``_neutralize_macos_keychain_creds`` — plus,
# under ``tests/agent_runtime``, that package's ``HERMES_AGENT_RUNTIME_ROOT``
# and worktree-base pins. Everything the test does after that line runs
# against the OPERATOR's live root with their real credentials.
#
# Not hypothetical. On 2026-08-17 (EG-0.1 / HC-H1) five sites did it and the
# damage was found in the live tree: the leaked actor ``ws_office_patch_test``
# sat at revision 67 in X:/Eternia/.hermes and climbed once per suite run, and
# a persona-chat root lease file was taken out there.
#
# TWO WITNESSES, DIFFERENT MECHANISMS. This fixture is the BEHAVIOURAL one:
#
#   1. structural — ``tests/agent_runtime/test_no_midtest_monkeypatch_undo.py``
#      AST-walks the whole tree and reddens in review, naming file and line. It
#      sees only the spellings a walker can resolve.
#   2. behavioural — this fixture. It watches a sentinel minted per test and
#      never handed to the body, so an unwind reddens the exact test that
#      performed it, whatever spelling it used: an alias, a callback, a
#      ``getattr``.
#
# Witness 2 used to live in ``tests/agent_runtime/conftest.py`` and covered
# that package alone while witness 1 covered the tree — a gap that file stated
# rather than closed (ML-4). It is closed here, by hoisting the tripwire to
# where the pins it protects actually live. The package-local copy is RETIRED
# rather than kept alongside: it watched the same event through the same
# mechanism, so two copies produce two teardown errors for one defect, not two
# facts.
#
# WHY A SENTINEL AND NOT A PROBE OF THE PINS THEMSELVES. Comparing
# ``os.environ["HERMES_HOME"]`` against the tempdir at teardown — the obvious
# probe — reddens legitimate tests: re-pointing or dropping a pinned variable
# inside a body is a supported pattern (a test whose SUBJECT is the fallback
# rung must ``delenv`` it; ``test_profile_runner.py`` sets
# ``HERMES_AGENT_RUNTIME_ROOT`` to a literal to prove the runner restores the
# caller's value). Every one of those is a test being explicit about what it
# needs, and a fence that punished them would be re-litigated and then
# weakened. The sentinel is untouchable by all of them and is unwound by
# exactly one thing: an ``undo()`` on the shared instance, which is the defect.


class _SharedMonkeypatchWitness:
    """Holder for the tree-wide teardown tripwire's witness token.

    A module-scope object in this conftest rather than an attribute on a
    production module: nothing under ``agent_runtime``/``hermes_cli`` should
    have to grow a field so the test suite can watch itself.
    """

    token: object | None = None


#: The one instance the fixture below pins. Module-scope so the pin is a real
#: ``monkeypatch.setattr`` on a real attribute — which is what makes
#: ``monkeypatch.undo()`` restore it to ``None`` and redden the tripwire.
_SHARED_MONKEYPATCH_WITNESS = _SharedMonkeypatchWitness()

#: The typed head of the tripwire's failure. Named so the gate
#: (``tests/test_conftest_pin_tripwire.py``) can match on it instead of on
#: prose that is free to be rewritten.
SHARED_MONKEYPATCH_UNWOUND_MESSAGE = (
    "THE SHARED MONKEYPATCH WAS UNWOUND FROM INSIDE THIS TEST"
)


@pytest.fixture(autouse=True)
def _shared_monkeypatch_pin_tripwire(monkeypatch):
    """PROVE, after every test body in the tree, that the autouse pins held.

    Declared FIRST among this file's autouse fixtures on purpose: setup order
    is declaration order, teardown is its reverse, so this assertion runs after
    every other guard's teardown and therefore covers the widest window. It
    still runs before ``monkeypatch``'s own unwind, because this fixture
    requests ``monkeypatch`` and a fixture is torn down before what it depends
    on.

    See the block comment above for the incident and for why the witness is a
    sentinel rather than a probe of the pins themselves.
    """

    # Minted per test and never handed to the body, so a body that unwound the
    # stack cannot restore it: the token is a fresh object this fixture owns,
    # and re-setting it would BE un-doing the unwind.
    token = object()
    monkeypatch.setattr(_SHARED_MONKEYPATCH_WITNESS, "token", token)

    yield

    assert _SHARED_MONKEYPATCH_WITNESS.token is token, (
        f"{SHARED_MONKEYPATCH_UNWOUND_MESSAGE}. `monkeypatch` is ONE instance "
        "shared by every fixture and the test body, and `undo()` takes no "
        "argument — it drops EVERYTHING. So this test also unwound the autouse "
        "guards in tests/conftest.py: HERMES_HOME is no longer the per-test "
        "tempdir, every credential-shaped env var this suite blanks is back, "
        "the kanban write guard, the live-system guard and the audio guard are "
        "all off — and under tests/agent_runtime the HERMES_AGENT_RUNTIME_ROOT "
        "and worktree-base pins are down too. Everything the body did after "
        "that point ran against the OPERATOR's live root with their real "
        "credentials: that is the 2026-08-17 leak (EG-0.1) that left "
        "`ws_office_patch_test` at revision 67 in X:/Eternia/.hermes and took a "
        "persona-chat root lease out there.\n\n"
        "FIX: wrap the one patch you meant to drop in a scoped context instead "
        "of unwinding the shared stack —\n"
        "    with pytest.MonkeyPatch.context() as patched:\n"
        "        patched.setattr(...)\n"
        "        ...  # the patched half of the test\n"
        "    ...            # the unpatched half; ONLY your patch is gone\n\n"
        "HERMES_HOME is now "
        f"{os.environ.get('HERMES_HOME')!r}."
    )


@pytest.fixture(autouse=True)
def _reset_snapshot_catalog_memos():
    """Every declared process-global state starts each test the way a fresh import left it.

    A fork module that keeps state for the whole process (the skill-catalog and
    profile-template memos, the chat-lane bundle, the resident-chat registry, the
    idle keeper, ``builds.detect``) declares its reset beside the global with
    ``agent_runtime.vocabulary.process_state.register_process_state``; this fixture runs them
    all (plan ``process-global-state-reset-2026-10-15.md`` S1). A new leak is
    retired by a declaration in the owning module, never by a line here. Only
    modules already imported have registered, which is exactly the state a test
    could see.

    A test that monkeypatches a resolver BETWEEN two turn-path calls still calls
    ``invalidate_chat_lane_bundles()`` itself: the memo cannot see a function patch.
    """
    from agent_runtime.vocabulary import reset_all_process_state

    reset_all_process_state()
    yield
    # The idle keeper's thread must not outlive the test that armed it.
    keeper_module = sys.modules.get("agent_runtime.chat_turn.engine.idle_turn_keeper")
    if keeper_module is not None:
        keeper_module.stop()


@pytest.fixture(autouse=True)
def _isolate_launcher_process_index(tmp_path, monkeypatch):
    """Keep hermes' process-index entries out of the operator's real Launcher index (D1.09).

    ``agent_runtime.chats.sessions.conversations.process_index`` writes ``<pid>.json`` under
    ``%LOCALAPPDATA%\\EterniaLauncher\\process_index``, which ``_hermetic_environment``
    does not redirect; a test that reaches a spawn site would otherwise name its
    pid in the directory the operator's Launcher sweeps. In-process only, like
    the shim fixture below.
    """
    from agent_runtime.chats import process_index

    monkeypatch.setattr(process_index, "index_directory", lambda: tmp_path / "launcher-process-index")


@pytest.fixture(autouse=True)
def _isolate_hermes_shim_dir(tmp_path, monkeypatch, _hermetic_environment):
    """Keep `hermes postinstall`'s PATH shim out of the developer's real home.

    ``_hermetic_environment`` redirects ``HERMES_HOME`` and, by an explicit
    ruling recorded there, does NOT redirect ``HOME``. So the one directory
    ``register_hermes_command`` writes into — ``~/.local/bin`` on POSIX,
    ``%LOCALAPPDATA%\\hermes\\bin`` on Windows — stayed REAL for every test in
    this tree. A test that reached postinstall wrote a genuine shim onto the
    developer's PATH with the TEST's temp ``HERMES_HOME`` baked in as its
    default state root; that shim then outlives the run and hands every later
    hand-run ``hermes`` a state root that was deleted when the test finished.
    Measured on an operator's Mac, whose `~/.local/bin/hermes` defaulted
    ``HERMES_HOME`` to a macOS temp path from an E2E run.

    Redirecting the seam is the fix rather than redirecting ``HOME``, which
    that ruling forbids, and rather than asking each test to remember: the
    tests that DID remember are not the population this protects.

    **In-process only.** A test that spawns `hermes postinstall` as a
    SUBPROCESS is not covered by a monkeypatch and must isolate the directory
    itself (``LOCALAPPDATA``/``HOME`` in the child's env).
    """
    try:
        from hermes_cli.fork_install import path_setup
    except Exception:
        return None

    shim_dir = tmp_path / "shim-bin"
    monkeypatch.setattr(path_setup, "_shim_install_dir", lambda: str(shim_dir))
    return shim_dir




#: Opt-in marker: the fork's real line-ending pre-read runs (its own control file carries it).
REAL_LINE_ENDING_READ_MARK = "real_line_ending_read"


@pytest.fixture(autouse=True)
def _neutralize_git_line_ending_read(request, monkeypatch):
    """Skip the fork's ``git config`` line-ending pre-read in ``noninteractive_git_env()``.

    The fork half of upstream's ``_neutralize_git_safe_directory_read`` (``tests/conftest.py``):
    the fork's seam (``agent_runtime.workspaces.slots.git_line_endings.user_line_ending_overrides``) asks upstream's
    git resolver and spawns ``git config`` once per config state, and upstream tests that fake
    ``subprocess.run``/``Popen`` or ``shutil.which`` with a fixed sequence trip on it
    (FH-FU-UPSTREAM-TESTS-THAT-FAKE-GIT-RUN-AGAIN-BESIDE-THE-FORKS-LINE-ENDING-PROBE). ``_read``
    holds both the probe and the spawn; the per-environment ``_cache`` is a fresh dict for the test,
    so no answer crosses into or out of it. Tests of the read itself opt in with
    ``@pytest.mark.real_line_ending_read``.
    """
    if request.node.get_closest_marker(REAL_LINE_ENDING_READ_MARK):
        return
    try:
        from agent_runtime.workspaces import git_line_endings
    except Exception:
        return
    monkeypatch.setattr(git_line_endings, "_cache", {})
    monkeypatch.setattr(git_line_endings, "_read", lambda env: [])


@pytest.fixture(autouse=True)
def _neutralize_claude_code_credentials_file(request, monkeypatch, _hermetic_environment):
    """Keep the suite off Claude Code's real ``~/.claude/.credentials.json``.

    The twin of ``_neutralize_macos_keychain_creds`` for the OTHER source
    ``read_claude_code_credentials()`` consults — and, unlike the keychain,
    this one is a READ **and a WRITE**.

    Invariant 2 at the top of this file deliberately does not redirect
    ``HOME`` ("that broke subprocesses in CI"), so ``HERMES_HOME`` never
    covered this path: ``Path.home()`` in any test resolves to the operator's
    real profile. ``~/.claude/.credentials.json`` is Claude Code's file,
    deliberately outside Hermes home (``credential_sources.py`` refuses to
    delete it for exactly that reason), so relocating it under
    ``HERMES_HOME`` was never an option either.

    Two routes reach it from the credential pool, gated differently:

    * ``_seed_from_singletons`` -> ``read_claude_code_credentials()``
      (``credential_pool.py``) sits behind
      ``is_provider_explicitly_configured("anthropic")``, which reads files
      ``HERMES_HOME`` *does* sandbox. Blocked — but only until a fixture
      writes ``active_provider: anthropic`` into its own hermetic
      ``auth.json``, which is one line and which the suite already does.
    * ``_available_entries`` -> ``_sync_anthropic_entry_from_credentials_file``
      has **no gate at all** and fires whenever a hermetic pool holds an
      anthropic entry with ``source="claude_code"`` and an exhausted/dead
      ``last_status``.

    The write side is the worse half: a test that reaches the token-refresh
    path calls ``_write_claude_code_credentials`` (from the adapter's own
    ``_refresh_oauth_token`` and from two pool refresh sites), which
    rewrites the operator's live Claude Code login with whatever the test's
    mocked refresh endpoint returned.

    Both module attributes are replaced here. A test that legitimately needs
    the real code path declares ``@pytest.mark.allow_claude_code_credentials_file``
    **and** points ``Path.home()`` at its own tmpdir — the gate in
    ``tests/test_claude_code_credentials_file_gate.py`` enforces the second
    half, because the marker alone would hand the host file straight back.

    Returns a call-count dict (never argument values — those are
    credentials) so the proof tests can assert the routes actually land here.
    """
    counts = {"read": 0, "write": 0}

    if request.node.get_closest_marker(_ALLOW_CLAUDE_CODE_CREDENTIALS_FILE_MARK):
        return counts

    try:
        import agent.anthropic_credentials as _anthropic_adapter
    except Exception:
        return counts

    real_read = getattr(_anthropic_adapter, "_read_claude_code_credentials_from_file", None)
    host_file = (Path(os.path.expanduser("~")) / ".claude" / ".credentials.json").resolve()

    def _blocked_read(*_args, **_kwargs):
        # A test that moved Claude Code's config dir (``CLAUDE_CONFIG_DIR``, as the Claude CLI
        # honours it) to a file of its own reads that file; the operator's own file never.
        # MUTATION: drop the host-file comparison and test_a_config_dir_at_the_host_file_stays_blocked reddens.
        if os.environ.get("CLAUDE_CONFIG_DIR", "").strip() and real_read is not None:
            target = _anthropic_adapter.claude_code_credentials_path().resolve()
            if target != host_file:
                return real_read(*_args, **_kwargs)
        counts["read"] += 1

    def _blocked_write(*_args, **_kwargs):
        counts["write"] += 1

    _blocked_read._hermes_neutralized = True  # type: ignore[attr-defined]
    _blocked_write._hermes_neutralized = True  # type: ignore[attr-defined]

    monkeypatch.setattr(
        _anthropic_adapter,
        "_read_claude_code_credentials_from_file",
        _blocked_read,
        raising=False,
    )
    monkeypatch.setattr(
        _anthropic_adapter,
        "_write_claude_code_credentials",
        _blocked_write,
        raising=False,
    )
    return counts


# ── O(1) tmp_path (the aging-floor fix) ─────────────────────────────────────
#
# pytest's stock ``tmp_path`` allocates through ``make_numbered_dir``, which
# scans EVERY entry of the session basetemp to find the next free suffix — an
# O(entries) scan per test that makes the per-test floor GROW as a
# single-process run ages. Measured 2026-09-01 on this codebase's own scale:
# a fresh process pays ~2.7 ms/call, the 11,000th call pays ~24 ms, 150.8 s
# cumulative — and a 200-no-op-test probe's setup went 28 ms/test fresh →
# 77 ms/test at the end of a 4.7k-test run, with this scan the largest
# attributed component. (docs/agent-runtime-harness/planned/
# hermes-suite-perf-field-notes-2026-09-01.md §6b-i.)
#
# This override keeps the stock fixture's contract — a unique, empty,
# test-named directory under the session basetemp, kept for the life of the
# session exactly like the default ``tmp_path_retention_policy = "all"`` — and
# replaces only the ALLOCATOR: a process-local counter, so creation is O(1)
# regardless of how many tests have run. Uniqueness is the counter's, not the
# scan's: two tests with the same sanitized name get different suffixes, and
# concurrent pytest processes never share a basetemp in the first place
# (pytest allocates basetemp per process; the HERMES_TEST_TMP_ROOT wiring
# above keeps that per-PID too).
#
# ``tmp_path_factory`` is deliberately NOT overridden — direct
# ``mktemp()`` callers still get stock behavior; they are rare enough not to
# age the floor.

_TMP_COUNTER = itertools.count()
_TMP_NAME_RE = re.compile(r"[\W]")


@pytest.fixture()
def tmp_path(request, tmp_path_factory):
    """O(1) drop-in for pytest's ``tmp_path`` — see block comment above."""
    name = _TMP_NAME_RE.sub("_", request.node.name)[:30]
    path = tmp_path_factory.getbasetemp() / f"{name}-{next(_TMP_COUNTER)}"
    path.mkdir(mode=0o700)
    return path




@pytest.fixture(autouse=True)
def _claude_home_is_tmp_path(request, monkeypatch):
    """Point ``Path.home()`` at the test's own ``tmp_path``, by id.

    The redirect ``allow_claude_code_credentials_file`` REQUIRES
    (``tests/test_claude_code_credentials_file_gate.py``), for an upstream file
    that exercises the real ``~/.claude/.credentials.json`` reader/writer and
    carries no redirect of its own. ``tests/_downstream/id_markers/`` applies
    both marks together; the gate accepts a table scope carrying this mark as
    redirected. ``tmp_path`` is resolved only for marked tests.
    """
    if request.node.get_closest_marker(_CLAUDE_HOME_IS_TMP_PATH_MARK) is None:
        return
    from pathlib import Path

    home = request.getfixturevalue("tmp_path")
    monkeypatch.setattr(Path, "home", lambda: home)


@pytest.fixture(autouse=True)
def _platform_home_is_tmp_path(request, monkeypatch):
    """Point ``$HOME`` (and ``Path.home()``) at a fresh directory under ``tmp_path``, by id.

    For an upstream test whose child resolves the platform default home: the fork's borrowed-home
    activation (``hermes_cli/fork_install/borrowed_home.py``) asks ``pm.environments.owning_home_root``,
    which reads ``~/.hermes/installs/<checkout key>``, so on a machine where this checkout is installed
    the child borrows that real environment. ``tmp_path`` is resolved only for marked tests.
    """
    if request.node.get_closest_marker(_PLATFORM_HOME_IS_TMP_PATH_MARK) is None:
        return
    from pathlib import Path

    home = request.getfixturevalue("tmp_path") / "platform-home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)




def _is_own_load_config(config_module) -> bool:
    """Whether ``config_module.load_config`` is still the module's own definition (no patch).

    A spy built with ``functools.wraps`` keeps the definition's ``__module__`` and
    ``__qualname__`` and counts as unpatched — the readonly path stays readonly.
    """
    current = config_module.load_config
    return (getattr(current, "__module__", None) == config_module.__name__
            and getattr(current, "__qualname__", None) == "load_config")


def _deferring_readonly(config_module, original_readonly, test_file: str):
    """``load_config_readonly`` that reads a patched ``load_config`` for a computed test file.

    Both halves are decided at CALL time: WHEN (``load_config`` is patched) first, then
    WHICH (``file_reads_through(test_file)``) — so the import-graph walk (~60 ms per test
    file, measured 2026-10-10) is paid only by a test that patches and then reads.
    """

    def load_config_readonly():
        if _is_own_load_config(config_module) or not file_reads_through(test_file):
            return original_readonly()
        return config_module.load_config()

    return load_config_readonly


@pytest.fixture(autouse=True)
def _config_reads_through_load_config(request, monkeypatch):
    """Route ``load_config_readonly`` through ``load_config`` while an upstream patch is on it.

    The fork moved some upstream readers from ``hermes_cli.config.load_config`` to
    ``load_config_readonly`` so an import cannot scaffold the home; upstream's tests of
    them patch ``load_config``. Which tests get the route is computed
    (``tests/_downstream/fork_readonly_readers.py``: the ledger's moved readers, one hop
    of the import graph); when is decided at call time — only while ``load_config`` is
    not its own definition. Unpatched calls stay readonly. Plan: D3.06.
    """
    test_file = str(request.node.path)
    _config = sys.modules.get("hermes_cli.config")
    if _config is None:
        # Not imported yet: install only where the rule selects the file (it imports then).
        if not file_reads_through(test_file):
            return
        import hermes_cli.config as _config
    original = getattr(_config, "load_config_readonly", None)
    if original is None:
        return
    monkeypatch.setattr(_config, "load_config_readonly", _deferring_readonly(_config, original, test_file))




def _guard_roots() -> list[Path] | None:
    """``tests/conftest.py``'s live home-I/O guard root list, through its public door."""
    from tests import _downstream

    door = getattr(_downstream.root_conftest, "real_hermes_root_candidates", None)
    return door() if door is not None else None


def _real_hermes_roots() -> list[str]:
    """The home-I/O guard's own roots (``tests/conftest.py``), normcased; [] if unloaded."""
    roots = _guard_roots() or []
    return [os.path.normcase(os.path.abspath(os.fspath(root))) for root in roots]


#: The operator's root as the root ``conftest.py`` recorded it (or the runner forwarded it).
#: The session no longer carries that home in ``HERMES_HOME``, so ``tests/conftest.py``'s
#: import-time captures cannot see it; the two guards below are handed it instead.
_RECORDED_REAL_ROOT = (os.environ.get("HERMES_TEST_REAL_ROOT") or "").strip()


def _home_io_guard_covers_recorded_root() -> None:
    """Add the recorded real root to ``tests/conftest.py``'s home-I/O guard list (read per call)."""
    if not _RECORDED_REAL_ROOT:
        return
    root = Path(_RECORDED_REAL_ROOT).expanduser().resolve()
    roots = _guard_roots()
    if roots is not None and root not in roots:
        roots.append(root)


_home_io_guard_covers_recorded_root()


def _deny_recorded_root_on_state_db_guard(hs, recorded_root: str, monkeypatch) -> bool:
    """Add ``recorded_root`` to ``hs``'s state.db deny roots; True when it now denies it.

    Runs only where upstream's ``_state_db_write_guard`` ran: a SQLite holder module
    still executing its body (seen in ``sys.modules`` before line 209 binds the
    deny roots) has no guard to extend, and ``monkeypatch.setattr`` on the missing
    name raised a setup error instead (office-subscribe fixture, ``c5acdd0f7e``).
    """
    if not recorded_root or hs is None or getattr(hs, "_STATE_DB_GUARD_BYPASS", False):
        return False
    if not hasattr(hs, "_STATE_DB_GUARD_EXTRA_DENY_ROOTS"):
        return False
    extra = tuple(hs._STATE_DB_GUARD_EXTRA_DENY_ROOTS)
    root = Path(recorded_root).expanduser().resolve()
    if root not in extra:
        monkeypatch.setattr(hs, "_STATE_DB_GUARD_EXTRA_DENY_ROOTS", extra + (root,))
    return True


@pytest.fixture(autouse=True)
def _state_db_guard_denies_recorded_root(_state_db_write_guard, monkeypatch):
    """Extend the state.db guard's deny roots with the recorded real root, after upstream sets them."""
    _deny_recorded_root_on_state_db_guard(
        sys.modules.get("persistence.sqlite._holder"), _RECORDED_REAL_ROOT, monkeypatch
    )


def _path_without_real_hermes_roots(path: str, roots: list[str]) -> str:
    """*path* with every entry inside a real hermes root dropped."""
    def inside(entry: str) -> bool:
        normalized = os.path.normcase(os.path.abspath(entry))
        return any(normalized == root or normalized.startswith(root + os.sep) for root in roots)

    return os.pathsep.join(entry for entry in path.split(os.pathsep) if entry and not inside(entry))


@pytest.fixture(autouse=True)
def _strip_real_home_path_entries(request, monkeypatch, _hermetic_environment):
    """Drop PATH entries inside the REAL hermes home for the ids the table marks.

    A command lookup that stats every PATH directory (``shutil.which("")``) is
    I/O against a developer's real ``%LOCALAPPDATA%\\hermes\\bin`` once that is on
    PATH, and the home-I/O guard refuses it. CI has no such entries, so there
    the fixture changes nothing.
    """
    if request.node.get_closest_marker(_STRIP_REAL_HOME_PATH_MARK) is None:
        return
    roots = _real_hermes_roots()
    if roots:
        monkeypatch.setenv("PATH", _path_without_real_hermes_roots(os.environ.get("PATH", ""), roots))


@pytest.fixture(autouse=True)
def _upstream_wire_unbriefed(request, monkeypatch):
    """Let an upstream wire-snapshot test see upstream's tool descriptions.

    The eternia-harness plugin's ``llm_request`` middleware collapses every tool's
    wire description to one line (``agent_runtime.chat_tools.downstream_schema.brief_request_tools``);
    upstream's snapshots pin the registry text. For the ids the table marks the
    brief returns "unchanged", so the snapshot still proves every OTHER wire byte;
    the brief itself is proven by tests/agent_runtime/chat_tools/test_downstream_schema.py and
    tests/tools/test_t6b_brief_descriptions.py.
    """
    if request.node.get_closest_marker(_UPSTREAM_WIRE_UNBRIEFED_MARK) is None:
        return
    import agent_runtime.chat_tools.downstream_schema as _schema

    monkeypatch.setattr(_schema, "brief_request_tools", lambda _request: None)


@pytest.fixture(autouse=True)
def _shutdown_cron_drain_pinned(request, monkeypatch):
    """Pin the cron drain floor ``make_restart_runner`` gives its runner to 0.01 s for a marked test.

    API work shares the cron drain floor (30 s by default), so an upstream settle-window test
    built on ``tests/gateway/restart_test_helpers.make_restart_runner`` waits that floor out: 30.6 s
    green at upstream bytes, above the fork's ``--timeout=30``. The fork once pinned it inside
    the upstream file; the id table now applies it (FH-FOOTPRINT-FORK-TEST-HUNKS-OUT).
    """
    if request.node.get_closest_marker(_SHUTDOWN_CRON_DRAIN_PINNED_MARK) is None:
        return
    import tests.gateway.restart_test_helpers as _helpers

    monkeypatch.setattr(_helpers, "DEFAULT_GATEWAY_CRON_DRAIN_TIMEOUT", 0.01)


@pytest.fixture(autouse=True)
def _no_real_orphan_reap(request, monkeypatch):
    """Keep an upstream web-server test off the machine's real process table.

    ``hermes_cli.web_server._spawn_gateway_restart`` (and the desktop backend's
    startup) call ``hermes_cli.gateway._reap_unsupervised_gateway_orphans``,
    which scans the REAL process table and then waits up to
    ``_ORPHAN_EXIT_GRACE_SECONDS`` (30 s) for every unsupervised gateway it
    found. Any such process on the box — an operator's, or a test-leaked
    ``gateway run --replace`` — turns the wait into the fork's 30 s per-test
    timeout. For the ids ``tests/_downstream/id_markers/`` marks, the reap
    finds nothing; the behaviour under test (the restart report, the ticker)
    is unchanged.
    """
    if request.node.get_closest_marker(_NO_REAL_ORPHAN_REAP_MARK) is None:
        return
    import hermes_cli.gateway as _gateway

    monkeypatch.setattr(_gateway, "_reap_unsupervised_gateway_orphans", lambda *_a, **_k: False)




#: The fork's per-test cap (seconds) and how it fires. ``thread`` dumps every
#: stack and KILLS the process, which is the only method Windows has (no
#: SIGALRM). Applied below as defaults, so an explicit ``--timeout`` /
#: ``--timeout-method`` on the command line still wins, exactly as it did when
#: these rode pyproject's ``addopts``.
FORK_TEST_TIMEOUT_SECONDS = 30.0
FORK_TEST_TIMEOUT_METHOD = "thread"




def pytest_sessionstart(session):  # pytest hook
    """Register the fresh-SessionDB census when ``HERMES_TEST_COUNT_FRESH_DBS`` asks (D3.11).

    At session start, not in ``pytest_configure``: the census is a session's
    plugin (its hooks are per-test and session-finish), and ``pytest_configure``
    is also driven by the marker-registry gates with a bare stand-in config
    (``tests/test_id_markers_downstream.py``) that has no plugin registry.
    """
    from tests._downstream import fresh_db_census

    manager = session.config.pluginmanager
    if fresh_db_census.enabled() and not manager.is_registered(fresh_db_census):
        manager.register(fresh_db_census, "hermes_fresh_db_census")


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):  # pytest hook
    """Register the fork's markers and default the per-test timeout.

    ``tryfirst`` because pytest-timeout reads ``config.option.timeout`` in its
    own ``pytest_configure``; a default set after it would be ignored. Without
    pytest-timeout installed (``requirements-fork-dev.txt``) the options do not
    exist and nothing is set.
    """
    from tests._downstream import closed_loopback, reserved_dns

    reserved_dns.install()  # a fixture host fails fast, not after the 12 s resolver wait
    closed_loopback.install()  # a closed loopback port refuses at once, not after Windows' SYN retries
    if config.pluginmanager.hasplugin("timeout"):
        if getattr(config.option, "timeout", None) is None:
            config.option.timeout = FORK_TEST_TIMEOUT_SECONDS
        if getattr(config.option, "timeout_method", None) is None:
            config.option.timeout_method = FORK_TEST_TIMEOUT_METHOD
    config.addinivalue_line(
        "markers",
        f"{REAL_LINE_ENDING_READ_MARK}: run the fork's real line-ending `git config` pre-read in "
        "noninteractive_git_env (agent_runtime/workspaces/slots/git_line_endings.py), beside upstream's real_safe_directory",
    )
    config.addinivalue_line(
        "markers",
        "real_venv_pip: opt out of the autouse stub that replaces "
        "lazy_deps._venv_pip_install (for the one test that probes that function itself)",
    )
    config.addinivalue_line(
        "markers",
        "gate: a file the gate directory (docs/agent-runtime-harness/11-gate-directory.md) lists; "
        "tests/tooling/test_gate_directory_current.py enumerates every file that carries it",
    )
    config.addinivalue_line(
        "markers",
        "slow_native: a real native-turn test whose wall is the turn itself (tens of seconds); "
        "the scheduler runs it first and alone rather than under suite CPU load "
        "(docs/agent-runtime-harness/planned/suite-speed-2026-10-05.md, Stage 4C)",
    )
    config.addinivalue_line(
        "markers",
        f"{_ALLOW_CLAUDE_CODE_CREDENTIALS_FILE_MARK}: allow a test to "
        "exercise the real ~/.claude/.credentials.json reader/writer. The "
        "test MUST also point Path.home() at its own tmpdir — the marker "
        "alone hands back the operator's live Claude Code login.",
    )
    config.addinivalue_line(
        "markers",
        f"{_CLAUDE_HOME_IS_TMP_PATH_MARK}: Path.home() is the test's tmp_path "
        "(applied by id from tests/_downstream/id_markers/, together with "
        "allow_claude_code_credentials_file).",
    )
    config.addinivalue_line(
        "markers",
        f"{NO_LIVE_GATEWAY_MARK}: the test's premise is that no hermes gateway runs "
        "on this machine (it reads the real fleet process table); it skips, naming "
        "the live pids, where one does (applied by id from "
        "tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_NO_REAL_ORPHAN_REAP_MARK}: the gateway orphan reap finds nothing, so the "
        "test never waits on this machine's real unsupervised gateways (applied by "
        "id from tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_PLATFORM_HOME_IS_TMP_PATH_MARK}: $HOME and Path.home() are a fresh directory under the "
        "test's tmp_path, so children never read this machine's real installs (applied by id from "
        "tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_COLD_PLUGIN_DISCOVERY_MARK}: the plugin discovery cache and the bundled-module keep are "
        "bypassed for the whole test, as the cold_plugin_discovery fixture does (applied by id from "
        "tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_REAL_PROCESS_TABLE_MARK}: tests/hermes_cli's psutil.process_iter stays the real one, "
        "for a test that finds a child it spawned itself (applied by id from "
        "tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_STATE_DB_RESOLVES_THROUGH_SCOPE_MARK}: the active profile store is verified, "
        "including its default store location (applied by id "
        "from tests/_downstream/id_markers/; tests/_downstream/state_db_scope.py).",
    )
    config.addinivalue_line(
        "markers",
        f"{_UPSTREAM_WIRE_UNBRIEFED_MARK}: the fork's one-line tool-description brief is "
        "off, so an upstream wire snapshot sees the registry text (applied by id from "
        "tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_SHUTDOWN_CRON_DRAIN_PINNED_MARK}: make_restart_runner's cron drain floor is 0.01 s, so a "
        "shutdown test's API work does not wait out the 30 s cron drain floor (applied by id "
        "from tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_STRIP_REAL_HOME_PATH_MARK}: PATH entries inside the real hermes home are "
        "dropped for the test (applied by id from tests/_downstream/id_markers/).",
    )
    config.addinivalue_line(
        "markers",
        f"{_SCOPED_MONKEYPATCH_UNDO_MARK}: the upstream test calls monkeypatch.undo() "
        "mid-body; undo is narrowed to the body's own patches so the fixtures' hermetic "
        "pins hold (applied at collection by an AST walk of the test body).",
    )
    config.addinivalue_line(
        "markers",
        f"{_BODY_PATCH_MARK}(mode): 'on' undoes the body's own monkeypatch entries at call end, "
        "before any fixture tears down; 'off' only counts them. Wins over HERMES_TEST_BODY_PATCH_UNDO "
        "(default off; tests/_downstream/body_patch_scope.py).",
    )
    config.addinivalue_line(
        "markers",
        "fresh_schema_path: the test's subject is a fresh state.db's schema build; "
        "tests/agent_runtime's autouse SessionDB template is off for it (D3.11).",
    )
    config.addinivalue_line(
        "markers",
        "e2e_child: the file boots real serve/gateway CHILD processes (suite-speed "
        "Stage 4A's class); a label for the tail report and the scheduler, never a filter.",
    )


@pytest.fixture(autouse=True)
def _mission_chat_door_bound(_reset_snapshot_catalog_memos):
    """Every hermes process that runs a turn has the harness plugin registered,
    and registration binds the mission-chat door's CLI handlers (ruling Q10):
    ``persona instance create`` and the turn's context resolvers
    (``bind_turn_resolvers``). A test process has no registration, so they are
    bound here the same way, after the process-state reset, which unbinds them.
    The turn itself needs no binding: the door runs the pipeline's handler,
    looked up at call time, so a test's stub on
    ``chat_turn_message._cmd_mission_chat_message`` reaches it. The chat core's hooks into the features above
    it are wired the same way (``wire_chat_core_hooks``, from ``install_harness_globals``)."""
    from agent_runtime.chat_turn import mission_chat_slots
    from hermes_cli.harness_parts.mission_chat_door_binding import bind_mission_chat_door
    from hermes_cli.harness_parts.start_time_setup import wire_chat_core_hooks

    door = mission_chat_slots._DOOR
    previous = dict(door.verbs), door.resolvers
    bind_mission_chat_door()
    wire_chat_core_hooks()
    yield
    door.verbs, door.resolvers = previous


@pytest.fixture(autouse=True)
def _no_owning_install_retarget(monkeypatch, _hermetic_environment):
    """No test hands ``hermes update`` to the REAL install that owns this interpreter.

    ``cmd_update`` opens with ``retarget_to_owning_install(PROJECT_ROOT)``. A
    worktree run on the primary checkout's venv is exactly the redirected
    install that function repairs: it re-runs ``sys.argv[1:]`` — pytest's
    arguments — as ``hermes_cli.main`` with ``cwd`` at the primary checkout.
    Measured 2026-09-28 (Discussion qualification, "Contained continuation"): a
    release-channel fixture reached it, the child entered the primary checkout
    and exited 2 on the pytest arguments. Nothing updated only because argparse
    refused. ``None`` from ``owning_install_root`` is production's own "nothing
    redirected" answer, so every other line of ``cmd_update`` runs unchanged;
    ``owning_install_root`` itself stays real for the tests that are about it.
    """
    from hermes_cli import update_owning_install

    monkeypatch.setattr(update_owning_install, "retarget_to_owning_install", lambda *_a, **_k: None)
