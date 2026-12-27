"""The VOCABULARY of the id table: every reason string, the mark constructors, the shared marks.

A vocabulary module (floor-exempt). Each constructor IS a retiring class --
``_posix_only`` / ``_posix_xfail`` (a POSIX premise), ``_up_red`` / ``_up_red_skip``
(upstream's own Windows red), ``_fork_replaces`` (fork behaviour) -- and the prefix is
what a reader greps for in the report. The map is
``tests/_downstream/id_markers/__init__.py``.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path

import pytest

from tests.hermes_cli._gateway_fence import REAL_PAUSE_MARK

__layer__ = "models"

_WIN = sys.platform == "win32"

# ── The marker VOCABULARY the table applies, spelled ONCE ─────────────────────
# ``tests/_downstream/conftest_plugin.py`` imports these names to register them
# (``addinivalue_line``) and to find them (its consumer fixtures); the table
# below builds its mark objects from them with ``getattr(pytest.mark, NAME)``.
# The suite runs without ``--strict-markers``, so a second spelling of any of
# these is a mark nothing reads -- which is why there is only one.
# ``real_windows_gateway_pause`` is ``tests/hermes_cli/_gateway_fence.REAL_PAUSE_MARK``.
ALLOW_CLAUDE_CODE_CREDENTIALS_FILE_MARK = "allow_claude_code_credentials_file"
CHILDREN_DIE_WITH_THE_TEST_MARK = "children_die_with_the_test"
#: The test asserts a forced rediscovery RE-EXECUTES a bundled plugin module, so it runs with
#: ``plugin_discovery_cache``'s bypass on (the ``cold_plugin_discovery`` fixture, by id).
COLD_PLUGIN_DISCOVERY_MARK = "cold_plugin_discovery"
#: The bundled eternia-harness plugin registers no hook in the test (``tests/_downstream/plugins_by_id.py``).
HARNESS_HOOKS_OFF_MARK = "harness_hooks_off"
#: The plugins are loaded before the test's own clock runs (same file).
PLUGINS_LOADED_FIRST_MARK = "plugins_loaded_first"
#: The test's children read the platform default home (``$HOME``): it is a fresh directory under
#: ``tmp_path``, so this machine's real installs (``~/.hermes/installs``) are out of their reach.
PLATFORM_HOME_IS_TMP_PATH_MARK = "platform_home_is_tmp_path"
CLAUDE_HOME_IS_TMP_PATH_MARK = "claude_home_is_tmp_path"
HOST_DISK_HAS_ROOM_MARK = "host_disk_has_room"
NO_REAL_ORPHAN_REAP_MARK = "no_real_orphan_reap"
#: Opts out of ``tests/hermes_cli``'s ``_no_live_process_table`` (an empty
#: ``psutil.process_iter``) for a test that scans for a child it spawned itself.
REAL_PROCESS_TABLE_MARK = "real_process_table"
SCOPED_MONKEYPATCH_UNDO_MARK = "scoped_monkeypatch_undo"
STRIP_REAL_HOME_PATH_MARK = "strip_real_home_path"
STORE_PNPM_ON_PATH_MARK = "store_pnpm_on_path"
#: A cut-down checkout the test copies out of the repo carries the fork files its copies reach
#: (``tests/_downstream/fork_files_travel.py``).
FORK_FILES_TRAVEL_MARK = "fork_files_travel"
STATE_DB_RESOLVES_THROUGH_SCOPE_MARK = "state_db_resolves_through_scope"
UPSTREAM_WIRE_UNBRIEFED_MARK = "upstream_wire_unbriefed"
#: Pins ``make_restart_runner``'s ``_cron_drain_timeout`` to 0.01 s for a shutdown test
#: whose API work shares the 30 s cron drain floor (FH-FOOTPRINT-FORK-TEST-HUNKS-OUT).
SHUTDOWN_CRON_DRAIN_PINNED_MARK = "shutdown_cron_drain_pinned"
#: ``hermes_cli.gateway.resolve_managed_python`` answers whatever ``get_python_path`` answers, so an
#: upstream test that steers the launcher interpreter through ``get_python_path`` steers the fork's too.
MANAGED_PYTHON_FOLLOWS_GET_PYTHON_PATH_MARK = "managed_python_follows_get_python_path"
#: With no ``python`` on PATH (a box with only ``python3``), PATH gains the test interpreter under
#: that name, as setup-python / an activated venv gives a replayed CI step that calls ``python``.
TEST_PYTHON_ON_PATH_MARK = "test_python_on_path"
#: The root conftest's ``GIT_OPTIONAL_LOCKS=0`` is lifted for a test whose own tmp repo needs git's
#: opportunistic ``index.lock`` (a ``git status`` that takes it is the test's premise).
GIT_OPTIONAL_LOCKS_ON_MARK = "git_optional_locks_on"
#: Upstream's e2e history helper's ``identity`` (the message as the model sees it) also reads an
#: assistant row's ``api_content`` sidecar, which the fork writes for a person-stopped turn (c1500e565b).
ASSISTANT_API_CONTENT_IDENTITY_MARK = "assistant_api_content_identity"
#: The test's own name for ``profile_serve_signature`` asks the gateway's current one, which the harness plugin
#: extends by the agents' bots once it loads.
SERVE_SIGNATURE_ASKED_LATE_MARK = "serve_signature_asked_late"
#: Upstream's own mark (read by ``tests/conftest.py``'s live-system guard, used by
#: upstream tests); nobody registers it.
SPAWNS_GATEWAY_LOOKALIKE_MARK = "spawns_gateway_lookalike"
#: A live-machine premise, not a platform one: the test reads the REAL fleet
#: process table and needs it to hold no hermes gateway (``pytest_runtest_setup``).
NO_LIVE_GATEWAY_MARK = "requires_no_live_gateway"
#: A file the gate directory (``docs/agent-runtime-harness/11-gate-directory.md``) lists;
#: spelled in ``scripts/gate_mark.py``, the one reader of it (the gate directory's
#: enumeration and the bundled scope's chain sample both ask it), and re-exported here.
from scripts.gate_mark import GATE_MARK

_PATH_SPELLING = (
    "upstream interpolates a Windows tmp_path into a JSON string literal "
    "(backslash-U and backslash-b are invalid escapes); fixed by the open PR "
    "up/win-path-spelling"
)
_WSL_FAKE = (
    "patches is_wsl but not platform.system/shutil.which, so a native-Windows "
    "host takes the Windows branch; the premise is a Linux (WSL) host"
)
_SEPARATOR_SPELLING = (
    "the tool under test (git worktree --porcelain, find via the POSIX shell) "
    "echoes forward slashes, upstream compares against str(Path) backslashes; "
    "a test-side spelling fix, PR candidate class win-path-spelling"
)
_TMP_LITERAL = (
    "upstream mocks gettempdir() as the literal \"/tmp\" and spells the operand "
    "unquoted; on Windows realpath(\"/tmp\") lands on the current drive and "
    "shlex eats the separators. Test-side spelling, PR candidate class "
    "win-path-spelling"
)
_FORK_SYSTEM_PATH = (
    "the fork's tools/environments/local.py _augment_windows_system_path appends "
    "the System32 dirs, so upstream's verbatim equality cannot hold on Windows; "
    "the fork's assertion is tests/tools/test_local_env_blocklist_downstream.py; "
    "retires with the G2 Windows-paths PR"
)

_FORK_LIVE_GUARD_ENSURE = (
    "the fork's live-system guard (tests/conftest.py) refuses `hermes gateway ensure`: "
    "ensure STARTS a gateway when none answers, and this child keeps the developer's HOME, "
    "so only the live update claim the test plants keeps it from starting one"
)
_FORK_LIVE_GUARD_REAL_BACKEND = (
    "the fork's live-system guard (tests/conftest.py) refuses a real `serve` / `dashboard` backend "
    "start that is not an --isolated serve; row "
    "RT-PKG-THE-UPSTREAM-BACKEND-SPAWN-TESTS-RUN-UNDER-A-ROOT-THE-LIVE-GUARD-ACCEPTS"
)
_FORK_MANAGED_PYTHON = (
    "the fork's hermes_cli.gateway.resolve_managed_python replaces get_python_path "
    "in _build_gateway_argv, so upstream's patch no longer steers it; the fork twin "
    "is tests/hermes_cli/test_gateway_windows_downstream.py"
)
_FORK_SPAWN_DETACHED = (
    "the fork's hermes_cli.gateway_windows._spawn_detached(script_path) replaces "
    "upstream's breakaway retry; covered by tests/gateway/test_windows_gateway_spawn.py"
)

_CREDENTIALS_FILE = getattr(pytest.mark, ALLOW_CLAUDE_CODE_CREDENTIALS_FILE_MARK)
_REAL_PAUSE = getattr(pytest.mark, REAL_PAUSE_MARK)
_NO_LIVE_GATEWAY = getattr(pytest.mark, NO_LIVE_GATEWAY_MARK)
_NO_REAL_ORPHAN_REAP = getattr(pytest.mark, NO_REAL_ORPHAN_REAP_MARK)
_CHILDREN_DIE_WITH_THE_TEST = getattr(pytest.mark, CHILDREN_DIE_WITH_THE_TEST_MARK)

#: Prefix of every row that skips an upstream test because it is POSIX-only
#: (not because of fork behaviour); the tests-PR lane turns these rows into
#: upstream platform marks.
_POSIX_ONLY = "POSIX-only; upstream fix = @pytest.mark.platforms('linux')"


def _posix_only(detail: str) -> pytest.MarkDecorator:
    return pytest.mark.skip(reason=f"{_POSIX_ONLY} ({detail})")


_LOOKALIKE = getattr(pytest.mark, SPAWNS_GATEWAY_LOOKALIKE_MARK)
_REAL_PROCESS_TABLE = getattr(pytest.mark, REAL_PROCESS_TABLE_MARK)
#: Upstream's own opt-out of the whole live-system guard (``tests/_fixtures/live_system_guard.py``,
#: which registers it); applied by id only where the fork's backend-spawn arm is the only refusal
#: and the "backend" is a test-owned stand-in script.
_LIVE_GUARD_BYPASS = pytest.mark.live_system_guard_bypass

# Upstream tests that call monkeypatch.undo() mid-body run upstream's bytes with
# undo narrowed to their own patches (conftest_plugin.pytest_pyfunc_call, lane
# CARRY3); no sibling copy. Applied by hooks.body_calls_monkeypatch_undo at
# collection, never by an id row.
_SCOPED_UNDO = getattr(pytest.mark, SCOPED_MONKEYPATCH_UNDO_MARK)
_STRIP_REAL_HOME_PATH = getattr(pytest.mark, STRIP_REAL_HOME_PATH_MARK)
_STATE_DB_THROUGH_SCOPE = getattr(pytest.mark, STATE_DB_RESOLVES_THROUGH_SCOPE_MARK)
_HOST_DISK_HAS_ROOM = getattr(pytest.mark, HOST_DISK_HAS_ROOM_MARK)
_STORE_PNPM_ON_PATH = getattr(pytest.mark, STORE_PNPM_ON_PATH_MARK)
_FORK_FILES_TRAVEL = getattr(pytest.mark, FORK_FILES_TRAVEL_MARK)
_UPSTREAM_WIRE_UNBRIEFED = getattr(pytest.mark, UPSTREAM_WIRE_UNBRIEFED_MARK)
_CRON_DRAIN_PINNED = getattr(pytest.mark, SHUTDOWN_CRON_DRAIN_PINNED_MARK)
_MANAGED_PYTHON_FOLLOWS = getattr(pytest.mark, MANAGED_PYTHON_FOLLOWS_GET_PYTHON_PATH_MARK)
_TEST_PYTHON_ON_PATH = getattr(pytest.mark, TEST_PYTHON_ON_PATH_MARK)
_GIT_OPTIONAL_LOCKS_ON = getattr(pytest.mark, GIT_OPTIONAL_LOCKS_ON_MARK)
_ASSISTANT_API_CONTENT_IDENTITY = getattr(pytest.mark, ASSISTANT_API_CONTENT_IDENTITY_MARK)
_SERVE_SIGNATURE_ASKED_LATE = getattr(pytest.mark, SERVE_SIGNATURE_ASKED_LATE_MARK)
_COLD_PLUGIN_DISCOVERY = getattr(pytest.mark, COLD_PLUGIN_DISCOVERY_MARK)
_HARNESS_HOOKS_OFF = getattr(pytest.mark, HARNESS_HOOKS_OFF_MARK)
_PLUGINS_LOADED_FIRST = getattr(pytest.mark, PLUGINS_LOADED_FIRST_MARK)
_PLATFORM_HOME_TMP = getattr(pytest.mark, PLATFORM_HOME_IS_TMP_PATH_MARK)

_CLAUDE_HOME_TMP = getattr(pytest.mark, CLAUDE_HOME_IS_TMP_PATH_MARK)
_GATE = getattr(pytest.mark, GATE_MARK)

def _fork_replaces(symbol: str, sibling: str) -> pytest.MarkDecorator:
    return pytest.mark.xfail(strict=True, reason=(
        f"the fork's {symbol} makes this upstream assertion false; fork half: {sibling}"
    ))

# Upstream test files back at upstream's bytes: upstream's own Windows reds at
# the tag (X:/wt/_holds/upstream-reds-v2026.9.24.md). No open fork PR covers any.
_UP_RED = "upstream-red on Windows at v2026.9.24; no fix yet"


def _up_red(detail: str, *, qualified: str = "") -> pytest.MarkDecorator:
    """``qualified`` names the interpreter / SQLite pair (and date) the row was last seen
    red on, so the next re-qualification reads the row's age off its reason (D3.13)."""
    seen = f"; last seen red on {qualified}" if qualified else ""
    return pytest.mark.xfail(strict=True, reason=f"{_UP_RED} ({detail}{seen})")


def _up_red_when(condition: bool, detail: str) -> pytest.MarkDecorator:
    """``_up_red`` for a red that belongs to the HOST, not to Windows as a whole.

    The condition names what makes it red (an interpreter, its bundled SQLite, a
    directory on the checkout's drive), so a host without it runs the test
    unmarked instead of reporting a strict XPASS.
    """
    return pytest.mark.xfail(condition, strict=True, reason=f"{_UP_RED} ({detail})")


def _up_red_skip(detail: str) -> pytest.MarkDecorator:
    """For a red that kills the process (a thread-method timeout), not an assertion."""
    return pytest.mark.skip(reason=f"{_UP_RED} ({detail})")


def _posix_xfail(detail: str) -> pytest.MarkDecorator:
    return pytest.mark.xfail(strict=True, reason=f"{_POSIX_ONLY} ({detail})")


_LIFECYCLE_SCAN = _up_red(
    "the lifecycle guard reads a referenced script through a POSIX command "
    "string; a Windows path in it loses its separators (class c-E)"
)

_TCC_POSIX_VENV = _posix_xfail(
    "the fixture builds a POSIX venv (bin/, symlinked interpreters) and patches only "
    "platform.system; venv_python_path follows sys.platform to Scripts/python.exe"
)

#: A system TOOL the test drives, absent from the box: ``tmux`` (the live classic-CLI tests type
#: into a real terminal through it). Runs again the day it is on PATH
#: (FH-HERMES-CLI-GATEWAY-UPDATE-REDS-REMAINDER, 2026-11-02).
_NEEDS_TMUX = pytest.mark.skipif(
    shutil.which("tmux") is None,
    reason="drives a real terminal through `tmux`, which is not on PATH; runs once it is installed",
)

#: ``node`` (Node.js), absent from the Linux box's test PATH: upstream's desktop/web build tests
#: ``assert shutil.which("node")`` (or spawn it), so they red for the host, not the code. Runs
#: again the day Node is on PATH (FH-LINUX-BOX-SCRIPTS-NEED-NODE, 2026-11-08).
_NEEDS_NODE = pytest.mark.skipif(
    shutil.which("node") is None,
    reason="REQUIRES node: drives Node.js (`node`/`npm`), which is not on PATH; runs once it is",
)

#: ``node`` outside ``~/.hermes``: upstream's source-driver fixture drops every ``.hermes`` PATH entry
#: before ``shutil.which("node")`` (it links Node into its store and hashes the tree), so the managed
#: Node the fork puts on PATH under ``~/.hermes/tools`` does not count (lane w1220l-hmreds, 2026-12-20).
_NEEDS_NODE_OUTSIDE_HERMES = pytest.mark.skipif(
    shutil.which("node", path=os.pathsep.join(
        p for p in os.get_exec_path() if ".hermes" not in Path(p).parts)) is None,
    reason="REQUIRES node outside ~/.hermes: the fixture ignores .hermes PATH entries; runs once one is on PATH",
)

#: ``node`` AND ``pnpm``: upstream's source-launch and web-build tests prepare a real workspace
#: with pnpm under the host's Node, so either one missing reds them at fixture setup
#: (``os.symlink(None, …)``, ``assert node and pnpm``). Runs again the day both are on PATH
#: (FH-LINUX-BOX-NO-NODE-UPSTREAM-REDS, 2026-11-11).
_NEEDS_NODE_AND_PNPM = pytest.mark.skipif(
    shutil.which("node") is None or shutil.which("pnpm") is None,
    reason="REQUIRES node and pnpm: prepares a real pnpm workspace under Node, and one of them is not on PATH; "
    "runs once both are",
)

#: ``rg`` (ripgrep) on PATH: with none, the search tool falls back to grep, which cannot match
#: across lines and gives no zero-match hint, and the doctor's executable parity test pins the
#: host's own rg. Runs again the day rg is on PATH (FH-LINUX-BOX-NO-RIPGREP-SEARCH-REDS, 2026-11-11).
_NEEDS_RIPGREP = pytest.mark.skipif(
    shutil.which("rg") is None,
    reason="REQUIRES ripgrep: needs `rg` on PATH (grep, the fallback, cannot do this); runs once it is installed",
)


def _chrome_desktop_entry_installed() -> bool:
    data_dirs = [os.environ.get("XDG_DATA_HOME", ""),
                 *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(os.pathsep)]
    return any(d and (Path(d) / "applications" / "google-chrome.desktop").is_file() for d in data_dirs)


#: The desktop-update shim renders its UI only when ``xdg-settings get default-web-browser``
#: names a Chromium-family browser. The test points ``mimeapps.list`` at
#: ``google-chrome.desktop`` and puts a stub ``google-chrome`` on PATH, but both ``xdg-mime``
#: and GNOME's ``gio`` honour a default only for an INSTALLED desktop entry: on a box with no
#: ``google-chrome.desktop`` they answer the host's real default (Firefox, Brave), the shim
#: skips its UI and the stub never writes ``launched-profile``. Measured 2026-11-08 on the Linux
#: box: no entry -> ``firefox_firefox.desktop``; an entry under a prepended ``XDG_DATA_DIRS`` ->
#: ``google-chrome.desktop`` (FH-LINUX-BOX-SCRIPTS-NEED-NODE).
_NEEDS_CHROME_DESKTOP_ENTRY = pytest.mark.skipif(
    shutil.which("xdg-settings") is not None and not _chrome_desktop_entry_installed(),
    reason="REQUIRES google-chrome.desktop: xdg-settings honours the test's mimeapps.list default only for "
    "an installed google-chrome.desktop, and this host has none, so it names the host's own browser",
)

class _GitSpellsUtcAsOffset:
    """A LAZY probe (pytest ``bool()``s a skipif condition at the marked test's setup, never at
    import): does this host's ``git log --format=%cI`` spell a UTC commit ``+00:00``?

    git 2.45 made ``iso-strict`` spell UTC ``Z``; older gits (the Linux box's 2.43.0) print
    ``+00:00``. The probe asks git itself, the way the test does: one empty commit dated UTC in a
    throwaway repository, its ``%cI`` read back. Memoized; run only when a marked test is set up.
    """

    _answer: bool | None = None

    def __bool__(self) -> bool:
        if self._answer is None:
            type(self)._answer = self._probe()
        return bool(self._answer)

    @staticmethod
    def _probe() -> bool:
        import subprocess
        import tempfile

        git = shutil.which("git")
        if git is None:
            return False  # no git: the test reds for that, which this probe does not describe
        date = "2026-01-01T00:00:00+00:00"
        env = {"PATH": os.environ.get("PATH", ""), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_AUTHOR_DATE": date,
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_COMMITTER_DATE": date}
        with tempfile.TemporaryDirectory(prefix="git-iso-probe-") as repo:
            for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "probe"]):
                subprocess.run([git, *args], cwd=repo, env=env, check=True, capture_output=True, timeout=30)
            spelled = subprocess.run([git, "log", "-1", "--format=%cI"], cwd=repo, env=env, check=True,
                                     capture_output=True, text=True, timeout=30).stdout.strip()
        return spelled.endswith("+00:00")


#: The host's ``git`` spells a UTC ``%cI`` date ``+00:00`` (git before 2.45), where upstream's plugin
#: catalog test pins git 2.45's ``Z``: both are ISO 8601, so the red is the host's git, not the
#: extractor. Runs again the day the box's git is 2.45 or later
#: (FH-PLUGIN-DATES-TEST-RED-AGAIN-ON-GIT-ISO-SPELLING, 2026-11-15; FH-LINUX-BOX-GIT-ISO-UTC-SPELLING).
_NEEDS_GIT_ISO_STRICT_UTC_Z = pytest.mark.skipif(
    _GitSpellsUtcAsOffset(),
    reason="REQUIRES git 2.45+: this git spells a UTC `%cI` date `+00:00`, the test pins `Z`; "
    "runs once the host's git spells it `Z`",
)

class _GitLacksNoLazyFetch:
    """A LAZY probe like :class:`_GitSpellsUtcAsOffset`: does this host's ``git`` refuse the
    ``--no-lazy-fetch`` global option (added in git 2.44; the Linux box's 2.43.0 says
    ``unknown option``)? Memoized; run only when a marked test is set up."""

    _answer: bool | None = None

    def __bool__(self) -> bool:
        if self._answer is None:
            import subprocess

            git = shutil.which("git")
            type(self)._answer = git is not None and subprocess.run(
                [git, "--no-lazy-fetch", "version"], capture_output=True, timeout=30, check=False
            ).returncode != 0
        return bool(self._answer)


#: The host's ``git`` predates 2.44 and refuses ``--no-lazy-fetch``, so upstream v1.0.7's worktree
#: space gate cannot size a checkout (``_checkout_bytes`` answers 0 by design: "the floor alone
#: gates") and the tests that pin the sized checkout red. Runs again the day the box's git is 2.44+.
_NEEDS_GIT_2_44 = pytest.mark.skipif(
    _GitLacksNoLazyFetch(),
    reason="REQUIRES git 2.44+: this git refuses `--no-lazy-fetch`, so the checkout cannot be sized "
    "without fetching and the gate falls back to its floor; runs once the host's git is 2.44 or later",
)

_NEEDS_ACP = pytest.mark.skipif(
    importlib.util.find_spec("acp") is None,
    reason="imports `acp` inside the test (agent-client-protocol, extra [acp]), "
    "which the canonical test venv does not carry; runs once it is installed",
)
