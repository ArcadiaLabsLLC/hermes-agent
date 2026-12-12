import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from agent_runtime.chat_turn import repo_context as _repo_context
from agent_runtime.store import harness_root_config_path
from agent_runtime.install_roots import get_hermes_head_home


@pytest.fixture(autouse=True, scope="session")
def _bind_serve_argv_parser():
    """Bind the harness parser tree into the serve argv lane, as ``_cmd_serve`` does.

    ``hermes_cli.harness`` binds it in production (a harness part may not import
    the harness module — W0-G6); tests that drive ``dispatch_argv`` or
    ``serve_loop(dispatch=dispatch_argv)`` directly never pass through
    ``_cmd_serve``, so the binding is made once here.
    """

    from hermes_cli.harness import build_parser
    from hermes_cli.harness_parts.serve.argv_lane import bind_harness_parser

    bind_harness_parser(build_parser)


_PRODUCTION_WORKTREE_BASE_DIR = _repo_context._worktree_base_dir
_PRODUCTION_LEGACY_WORKTREE_BASE_DIR = (
    _repo_context.legacy_harness_worktree_base_dir
)


# The teardown tripwire that used to live here — a per-test sentinel minted
# through the shared ``monkeypatch`` and asserted still-set after the body, so
# an ``undo()`` reached through an alias/callback/getattr reddened the exact
# test — was HOISTED to the root ``tests/conftest.py`` on 2026-08-18
# (ML-14 / C21) as ``_shared_monkeypatch_pin_tripwire``. It is not gone and it
# is not weaker: it watches the same event through the same mechanism, and it
# now covers every test in the tree rather than this package alone, because the
# pins it protects (hermetic HERMES_HOME + credential blanking, the kanban
# write guard, the live-system guard, the audio guard) are the root conftest's
# and were always tree-wide. Keeping a second copy here would produce two
# teardown errors for one defect, not two facts.


@pytest.fixture
def live_foreign_pid():
    """A pid that is RUNNING and is not this test process.

    The socket-owner lock (R-L2) classifies the pid in
    ``serve_socket.owner.json`` three ways — ours, alive, provably gone — and
    only the middle one is refused as a genuine incumbent. Proving that arm
    needs a real live process: ``os.getpid()`` classifies as ``self`` (the
    re-acquire path) and a parent pid is not guaranteed to outlive the
    assertion. Spawned here rather than in each test file so the two suites that
    need it (``test_serve_socket_lane`` for the lock, ``test_serve_gateway_lane``
    for the block that reports it) cannot drift on how a live process is made or
    reaped.

    The child does nothing but sleep and is killed on teardown.
    """

    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        yield child.pid
    finally:
        child.kill()
        child.wait(timeout=30)


@pytest.fixture
def persisted_persona_samples():
    """Install explicit persona DATA for tests that exercise deployed chat surfaces."""
    from agent_runtime.agents import AgentStore
    from tests.agent_runtime.persona_samples import sample_personas

    store = AgentStore()
    for persona in sample_personas():
        store.save(persona)
    return store.list_all()


@pytest.fixture
def bounded_chat_session():
    """Pin one chat session to the pre-2026-08-09 BOUNDED tier.

    The runtime default is ``unbounded`` (operator ruling 2026-08-09 — see
    ``docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/UNBOUNDED_DEFAULT_PLAN_2026-08-09.md``), so a
    test whose SUBJECT is the bounded tier — the chat-lane cost policy, the
    persona-safety block set, the envelope grants table — has to say so instead
    of leaning on a default that no longer means what it used to. Leaning on it
    would not just fail; it would silently re-pin the old posture the moment
    someone "fixed" the assertion.

    This writes the real store record through the real store, so the test still
    resolves through the ONE chokepoint (``permission_options_for_chat``) rather
    than monkeypatching a mode into place.
    """

    from agent_runtime.vocabulary import PERMISSION_MODE_BOUNDED
    from agent_runtime.chat_tools.tool_permissions import ChatToolPermissionStore

    def _pin(persona_id: str, session_id: str = "bounded-session") -> str:
        ChatToolPermissionStore().set(
            persona_id=str(persona_id),
            session_id=session_id,
            mode=PERMISSION_MODE_BOUNDED,
            reason="test pins the historical bounded tier",
        )
        return session_id

    return _pin


@pytest.fixture
def bundled_persona_profiles():
    """Provision the explicit profile homes used by legacy runtime test data.

    Each home carries an identity marker. Since upstream ``93889b770d``'s
    profile-identity work (merged 2026-09-17), ``profile_exists`` is
    ``named_profile_is_live``: a bare directory is a GHOST shell that resolves
    as ``missing_profile``, so a marker-less home would make every persona
    binding built on this fixture unready for a reason unrelated to the test.

    The marker is ``profile.yaml``, NOT ``config.yaml``, and the difference is
    load-bearing: consumers of this fixture write and DELETE ``config.yaml`` to
    exercise declaration rules (``test_toolset_declaration``'s "a missing config
    file resolves the lane default"). Were the identity claim the same file,
    deleting it would also un-exist the profile and that test would read
    ``profile_unresolved`` — a true answer to a question it is not asking.
    ``profile.yaml`` is an optional metadata dict (``hermes_cli/profiles.py``
    ``_read_profile_meta``); ``{}`` is indistinguishable from absent to every
    reader except the identity check.
    """

    from hermes_cli.profiles import get_profile_dir

    homes = []
    for profile in ("gpt-launcher", "backend-dev", "qa"):
        home = get_profile_dir(profile)
        home.mkdir(parents=True, exist_ok=True)
        (home / "profile.yaml").write_text("{}\n", encoding="utf-8")
        homes.append(home)
    return homes


@pytest.fixture(autouse=True)
def reset_chat_lane_tool_form_memo():
    """Keep the tool form's per-process memo from crossing test boundaries.

    It keys on registry content and the actor's inputs, none of which distinguish one
    test's monkeypatched ``get_tool_definitions`` from the next test's.
    """

    from agent_runtime.chat_tools.chat_lane_tool_form import clear_tool_form_memo

    clear_tool_form_memo()
    yield
    clear_tool_form_memo()


@pytest.fixture(autouse=True)
def reset_chat_curation_memo():
    """Keep the per-chat curation memo from crossing test boundaries.

    It keys on everything the curation READS, none of which distinguishes one test's
    monkeypatched curation step from the next test's over the same rows and journal.
    """

    from agent_runtime.persona_chat_history.curation import _CURATION_MEMO

    _CURATION_MEMO.clear()
    yield
    _CURATION_MEMO.clear()


@pytest.fixture(autouse=True)
def in_process_gateway_methods_follow_the_method_table():
    """Re-arm the in-process peer's once-per-process method install after every test.

    ``in_process_peer._install_gateway_methods`` registers ``eternia.skills.*`` into
    ``tui_gateway.server._methods`` once and sets ``_installed``. The root conftest's
    ``_reset_tui_gateway_server_state`` restores ``_methods`` to its pre-test snapshot,
    which drops those methods whenever the server was imported before the test (any
    earlier file in the process, e.g. ``test_native_worker_app_function_lifetime.py``),
    while the flag stays set: the next test's ``eternia.skills.list`` answered -32601
    "unknown method" (``native_refusal``). The flag follows the table it guards.
    """

    yield
    peer = sys.modules.get("agent_runtime.conversations.in_process_peer")
    if peer is not None:
        peer._installed = False


@pytest.fixture(autouse=True)
def reset_profile_runner_runtime_resolve_cache():
    """Keep the T6 runtime-resolve memo from crossing test boundaries.

    The memo keys on (profile home, provider, model, config stamps) — none of
    which distinguish one test's monkeypatched ``resolve_runtime_provider`` from
    the next test's. Without this, a suite that patches two different resolvers
    for the same provider/model silently reads the first one's answer in the
    second test. Process-global state gets a process-global reset.
    """

    from tests._downstream._seams import reset_runtime_resolve_cache

    reset_runtime_resolve_cache()
    yield
    reset_runtime_resolve_cache()


@pytest.fixture(autouse=True)
def reset_core_cache_fingerprint_home():
    """Keep the core cache's captured HOME from crossing test boundaries.

    ``core_cache.resolved_fingerprint_home`` is captured ONCE per process on
    purpose — that is what makes the input closure independent of the
    ``HERMES_HOME`` a persona scope exports mid-build. The per-test environment
    sandbox moves ``HERMES_HOME`` between cases, so without this a capture taken
    in case 1 would answer case 2 through a directory pytest has already deleted:
    a fingerprint that is stable for the wrong reason, and a cache that could
    "hit" across two unrelated roots. Process-global state gets a process-global
    reset — the same argument as the memo above.
    """

    from tests._downstream._seams import reset_fingerprint_home

    reset_fingerprint_home()
    yield
    reset_fingerprint_home()


@pytest.fixture(autouse=True)
def no_test_reaches_a_git_host(monkeypatch):
    """The default brain's automatic promotion asks the machine's GitHub chain (``gh auth token``, the git
    credential helper, ``api.github.com``) whether it is connected (p10-work §2.5). No test does: the
    chain holds no credential, so the door answers "not connected" unless a test fakes the chain itself."""

    import hermes_cli.git_credentials as credentials
    from agent_runtime.workspaces import reset_connected_cache

    monkeypatch.setattr(credentials, "iter_git_basic_auth", lambda url: iter(()))
    reset_connected_cache()


@pytest.fixture(autouse=True)
def isolate_agent_runtime_root(tmp_path, monkeypatch):
    """Pin this package's runtime root into ``tmp_path``.

    =====================================================================
    THE PINS, AND WHAT PROVES THEY WERE STILL STANDING (EG-0.1)
    =====================================================================

    ``monkeypatch`` is ONE instance per test function, shared by every fixture
    and the test body. So ``monkeypatch.undo()`` called from inside a test body
    does not drop "the patch this test made" — it unwinds the WHOLE stack,
    including the three pins below. Three tests did exactly that on 2026-08-17:

    * ``test_office_state_patches.py:751`` — dropped the projection cap, and
      three lines later wrote the OPERATOR's live store. The leaked actor
      ``ws_office_patch_test`` reached revision 67, climbing once per suite run;
    * ``test_persona_chat_continuity.py:156`` — dropped an unlock stub, then
      took a chat-root lease against the live root (the lease file is the
      physical evidence);
    * ``test_mcp_admission_r2.py:327`` — dropped a deregister stub in a
      ``finally``.

    Nothing went red. ``assert_root_config_resolution_is_hermetic`` below is
    SETUP-ONLY by design, so a mid-body unpin is invisible to it, and the tests
    themselves only assert about their own subject. All three now use a scoped
    ``pytest.MonkeyPatch.context()``.

    The fence that keeps a fourth site from being silent is NOT here: it is the
    root conftest's ``_shared_monkeypatch_pin_tripwire``, which watches a
    per-test sentinel on the same shared instance and therefore reddens an
    unwind of THESE pins too (see the note at the top of this file for the
    2026-08-18 hoist, and ``test_no_midtest_monkeypatch_undo.py`` for the
    second, structural witness).
    """

    root = tmp_path / "agent-runtime"
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(root))
    # Structural janitor boundary: no agent-runtime test may discover the
    # machine-global fallback or a live profile's worktrees by accident. Tests
    # that exercise explicit bases may still layer their narrower pins on top.
    monkeypatch.setattr(
        _repo_context, "_worktree_base_dir", lambda: tmp_path / "worktrees"
    )
    monkeypatch.setattr(
        _repo_context,
        "legacy_harness_worktree_base_dir",
        lambda: tmp_path / "legacy-worktrees",
    )
    yield root


#: Producer threads the hub names per generation (``serve_stream_hub.subscribe``).
_STREAM_PRODUCER_THREAD_PREFIX = "serve-stream-producer-"

#: How long the tripwire below will wait for a producer to finish winding down.
#: Bounded, and spent INSIDE the still-pinned sandbox, which is the whole reason
#: it is not a weakening: see the fixture's docstring.
_STREAM_PRODUCER_GRACE_SECONDS = 2.0
_STREAM_PRODUCER_POLL_SECONDS = 0.02


def _live_stream_producer_names() -> set:
    return {
        thread.name
        for thread in threading.enumerate()
        if thread.name.startswith(_STREAM_PRODUCER_THREAD_PREFIX) and thread.is_alive()
    }


@pytest.fixture(autouse=True)
def no_serve_stream_producer_outlives_the_test(isolate_agent_runtime_root):
    """Fail LOUDLY when a ``serve-stream-producer-*`` thread survives a test body.

    =====================================================================
    THE PRODUCER TRIPWIRE (EG-4.1 / TC-1, the 2026-08-17 leak by thread)
    =====================================================================

    Same leak class as EG-0.1 above, reached by a route that tripwire cannot
    see: it watches the PINS, and this one walks out on a THREAD.

    ``StreamHub.stop()`` cannot interrupt a generator parked inside ``next()``
    (its own module docstring says so, and CPython refuses ``close()`` on an
    executing generator anyway). The real producer —
    ``hermes_cli/harness_parts/serve.py::_stream_source`` over
    ``stream_frames`` — polls its event tail every 250ms and only YIELDS on a
    frame, so on a quiet lane it surfaces once per 5s heartbeat. A test that
    attaches the REAL producer through ``serve_loop`` could therefore return
    while a daemon producer thread was still parked; the fixture above then
    unwound ``HERMES_AGENT_RUNTIME_ROOT``, and that producer's next EventLog
    read resolved against the OPERATOR's live store. Observed while building
    EG-4.1 as a ``producer_error:JSONDecodeError`` — the producer reading a
    foreign event log mid-line — and recorded as debt in
    ``docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/SINGLE_TRANSPORT_COLLAPSE_PLAN_2026-08-16.md``
    (TC-1, "Debt found, not fixed"). Read-only today, by luck rather than by
    design: nothing about the route made it a read.

    ``test_serve_stream_lane_parity.py`` drains its own producers and asserts the
    drain (``_drain_stream_producers``). That is one file being careful. This is
    the fence for the next author, who will not know to.

    WHY IT SHOULD NEVER FIRE. ``_stream_source`` now binds the hub's
    per-generation stop event to ``request_control``'s cancellation seam, so an
    abandoned generation returns at its own next safe point (~100ms) instead of
    at its next frame (~5s) — measured, ``hub.stop()`` comes back with zero
    producers alive. This fixture is what turns a regression in that into a red
    test instead of another silent write to the live root.

    WHY THE GRACE PERIOD IS NOT A WEAKENING. The claim being enforced is not
    "the thread was gone by the body's last line" — it is "the thread was gone
    before the sandbox was unpinned", because the unpinning is what makes a
    surviving read dangerous. This fixture DECLARES ``isolate_agent_runtime_root``,
    so it is set up after it and finalized before it: every millisecond of the
    wait below is spent with the root pin, both worktree-base pins and the
    ``HERMES_HOME`` pin still standing. A producer that exits inside the grace
    never had an unpinned moment to read in. One that does not exit inside it
    would have leaked, and is named.

    Only threads that appeared DURING this test are reported. A producer already
    running at setup belongs to whatever started it — reporting it here would
    turn one leak into a red mark on every test that ran afterwards, which is how
    a fence gets deleted for noise.
    """

    before = _live_stream_producer_names()

    yield

    leaked = _live_stream_producer_names() - before
    if not leaked:
        return
    deadline = time.monotonic() + _STREAM_PRODUCER_GRACE_SECONDS
    while leaked and time.monotonic() < deadline:
        time.sleep(_STREAM_PRODUCER_POLL_SECONDS)
        leaked = _live_stream_producer_names() - before
    assert not leaked, (
        "A SERVE STREAM PRODUCER THREAD OUTLIVED THIS TEST: "
        f"{sorted(leaked)} still alive {_STREAM_PRODUCER_GRACE_SECONDS}s after "
        "the body finished. This is the 2026-08-17 live-store leak by THREAD "
        "(EG-4.1 / TC-1), the sibling of the teardown tripwire above: in a "
        "moment this fixture returns, `isolate_agent_runtime_root` unwinds "
        "`HERMES_AGENT_RUNTIME_ROOT`, and that producer's next EventLog read "
        "resolves against the OPERATOR's live runtime root in X:/Eternia/.hermes "
        "— which is how a `producer_error:JSONDecodeError` from a foreign event "
        "log was seen in the first place. `StreamHub.stop()` cannot interrupt a "
        "generator parked in `next()`, so stopping the hub is not by itself "
        "enough.\n\n"
        "FIX, in order of preference:\n"
        "  1. Make the SOURCE stop-aware. `serve.py`'s `_stream_source` binds "
        "the hub's per-generation stop event to `request_control`'s cancellation "
        "seam so the tail loop abandons within ~100ms; if you injected your own "
        "`stream_source_factory`, take the stop event and honour it the same way "
        "(`test_serve_rpc_office_subscribe_live_hub.py::live_hub` is the shape).\n"
        "  2. Drain before returning: append one event to wake the parked "
        "generator, then wait for the thread to exit — "
        "`test_serve_stream_lane_parity.py::_drain_stream_producers`.\n"
        "  3. Shorten the cadences. A producer built at "
        "`heartbeat_interval_seconds=5.0` (the production default) is parked for "
        "up to five seconds between frames and nothing outside it can say "
        "otherwise."
    )


def assert_under(path, base, *, what: str) -> None:
    """Fail unless ``path`` resolves INSIDE ``base``.

    Shared by the guard fixture below and ``test_root_config_hermetic.py`` so
    the guard and the test that proves the guard cannot drift apart.
    """

    resolved = path.resolve()
    root = base.resolve()
    assert root == resolved or root in resolved.parents, (
        f"{what} resolved to {resolved}, which is OUTSIDE the per-test tmp dir "
        f"{root}. Root-config resolution has escaped the sandbox: this test is "
        "reading the OPERATOR's live runtime root, so what it exercises depends "
        "on a file nobody in this repo controls."
    )


@pytest.fixture(autouse=True)
def assert_root_config_resolution_is_hermetic(tmp_path, _hermetic_environment):
    """Prove — before every agent-runtime test body — that ROOT-scope config
    resolution lands inside the per-test tmp dir.

    WHY AN ASSERTION AND NOT A THIRD PIN. The ``HERMES_HOME`` pin already
    exists and already works: ``tests/conftest.py::_hermetic_environment``
    (autouse, repo-wide) redirects it to ``tmp_path/hermes_test``, and
    ``config.harness_root_config_path()`` reads ``HERMES_HOME`` through
    ``hermes_constants.get_default_hermes_root()``, so the ROOT config a test
    sees is already synthetic. Re-pinning ``HERMES_HOME`` HERE would create a
    SECOND authority for the same variable pointing at a DIFFERENT directory
    than the one the root fixture pre-populates (``sessions/``, ``cron/``,
    ``memories/``, ``skills/``), and the two would drift the first time either
    moved. What was actually missing is not a pin — it is any statement,
    anywhere, that the pin is load-bearing for this package.

    That matters here specifically. ``ROOT_ONLY_CONFIG_KEYS``
    (``agent_runtime/store/config/schema.py:109``) names four readers —
    ``store.delta_patches_enabled``, ``mcp_admission.admission_config``,
    ``config.chat_lane_restore_toolsets``, ``config.mission_chat_workdir`` —
    that resolve ONLY through the root config. If the root pin ever regresses,
    those four silently start answering out of the operator's live
    ``config.yaml``, every one of them gates real behavior, and NOTHING in the
    suite goes red: the tests keep passing, against a different runtime. That
    is the failure mode this fixture converts into a loud one.

    ``HERMES_HEAD_HOME`` is asserted alongside it because it is the same hole
    one variable over, and unlike ``HERMES_HOME`` it was genuinely unpinned
    until this change (see ``tests/conftest.py::_HERMES_BEHAVIORAL_VARS``). It
    is not merely read: ``get_hermes_head_home()`` selects the SessionDB the
    Mission Control transcript store WRITES to, and the Launcher's serve does
    export it, so a suite run from a Launcher-shaped shell wrote test rows into
    the operator's live ``profiles/base/state.db``.

    Declares ``_hermetic_environment`` explicitly rather than trusting autouse
    ordering: this fixture asserts a property that fixture establishes, so the
    dependency is real and stating it removes any question of which runs first.

    SETUP ONLY, deliberately. Tests that must read the live tree opt out of the
    sandbox INSIDE their own body — ``test_launcher_qa_template_drift.py``
    restores the pre-sandbox ``HERMES_HOME`` on purpose to check the real
    profile tree — and a teardown assertion would punish exactly that legitimate
    pattern for doing the honest thing.
    """

    assert_under(
        harness_root_config_path(),
        tmp_path,
        what="config.harness_root_config_path()",
    )
    assert_under(
        get_hermes_head_home(),
        tmp_path,
        what="agent_runtime.install_roots.profile_home.get_hermes_head_home()",
    )
    yield


@pytest.fixture
def production_worktree_base_functions():
    """Explicit opt-in for tests that characterize production base selection."""

    return _PRODUCTION_WORKTREE_BASE_DIR, _PRODUCTION_LEGACY_WORKTREE_BASE_DIR


# S7-B RULING-0 COMPAT STRIP (2026-07-16): the ``history_in_frame_config`` and
# ``inline_prompt_payloads_config`` kill-switch fixtures were removed with the
# flags they flipped. The evicted/hoisted read-model shape is the only shape;
# tests that used to assert the legacy full-in-frame / inline content now
# re-target the on-disk archive artifacts + the paged history / on-demand fetch
# paths (see test_snapshot_history_eviction.py, test_snapshot.py,
# test_persona_assignments.py, test_stage52_role_envelopes.py).


def release_to_implementation(task, *, owner_slots=("dev", "backend_dev")):
    """Retarget an old dev-mechanics fixture after removal of the stage graph."""

    task.current_stage_id = "implement"
    return task


@pytest.fixture(autouse=True, scope="module")
def _drop_tree_index_between_modules(request):
    """Clear the source-walk gates' shared I/O+parse cache at module teardown.

    ``tests/agent_runtime/_tree_index.py`` memoizes file text and parsed ASTs
    so the gate tests in ONE module share a single parse of the production
    tree instead of repeating it per test. Retaining those ASTs for the life
    of the process measured 785 MB (2026-09-01, 839 files) and the ballast
    pushed a later 13 s gate over the 30 s pytest-timeout ceiling in a serial
    full-directory run. Clearing here bounds retention to one module's walk
    set, held only while that module runs; a module that never touched the
    cache pays one no-op call. See the lifetime section of the module
    docstring in ``_tree_index.py``.

    Every module clears at its own teardown; the deferred-clear "family" for
    the s27/s29/s49/s50 removal gates went with those gates (2026-09-24).
    """
    yield
    from tests.agent_runtime import _tree_index

    _tree_index.clear()


#: The real-repository realm suites that run once per realm-sync git backend (plan
#: phone-realm-sync-dulwich-2026-11-16 §5): every test in these files gets ``[binary]`` and ``[dulwich]``.
REALM_SYNC_BOTH_ARMS = frozenset({
    "test_realm_sync.py", "test_realm_sync_clone_per_realm.py", "test_realm_sync_clone_before_first_publish.py",
    "test_realm_sync_eol.py", "test_realm_sync_history.py", "test_realm_sync_identity.py",
    "test_realm_sync_local_remote.py", "test_realm_sync_publish_race.py", "test_realm_sync_publish_accounting.py",
    "test_realm_sync_workspace_slots.py", "test_realm_sync_ledger_union.py", "test_realm_sync_level_artifact.py",
    "test_realm_sync_profile_destinations.py", "test_realm_sync_tables.py",
    "test_realm_sync_host_refusal.py", "test_git_remote_adopt.py", "test_realm_leave.py",
    "test_realm_revert_version.py", "test_realm_sync_publish_keeps_team_copies.py",
})

#: Tests of those files that stay on the git program alone, by ``file::test`` (a whole file by its
#: name): they assert git's argv or stderr, or patch ``run_git``, or test the desktop's own door.
#: SHRINK-ONLY — a test leaves it when it is rewritten to hold for both gits; nothing joins it to hide a
#: dulwich defect.
REALM_SYNC_BINARY_ONLY = frozenset({
    # git's argv: the ``-c`` pairs a credential renders into (the phone's git has no argv).
    "test_realm_sync.py::test_git_clone_renders_extra_config",
    "test_realm_sync.py::test_git_extra_config_threads_and_never_leaks",
    "test_realm_sync.py::test_pull_threads_credential_header_per_invocation_only",
})


def _place_git_stand_in(monkeypatch) -> None:
    """The phone's loud ``git_cmd.run_git`` stand-in, at every module that bound the real one: a realm
    verb that reaches the git program on the DULWICH arm raises ``LifecycleNotShipped``, as on a phone.

    Every fork git call runs through ``git_cmd.run_git`` (the module's own docstring: the ONE fork git
    chokepoint), so this is the "no git program" proof. ``PATH`` is left alone: the FIXTURES build
    remotes and teammates' commits with the git program, which the plan allows (§5)."""

    import sys

    from agent_runtime.vocabulary import git_cmd
    from agent_runtime.chat_tools.loop_tool_lifecycles import GIT_COMMAND, not_shipped

    real, stand_in = git_cmd.run_git, not_shipped(GIT_COMMAND, "run_git")
    for module in list(sys.modules.values()):
        if getattr(module, "run_git", None) is real and getattr(module, "__name__", "").startswith(("agent_runtime", "hermes_cli")):
            monkeypatch.setattr(module, "run_git", stand_in)


def _use_realm_sync_backend(monkeypatch, backend: str) -> None:
    """Pick ``backend`` the way a profile does: ``realm_sync.git_backend`` in this home's config.yaml."""

    import hermes_yaml as yaml

    from hermes_constants import get_hermes_home

    home = Path(get_hermes_home())
    home.mkdir(parents=True, exist_ok=True)
    path = home / "config.yaml"
    config = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}
    config.setdefault("realm_sync", {})["git_backend"] = backend
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    if backend == "dulwich":
        _place_git_stand_in(monkeypatch)


@pytest.fixture(params=["binary", "dulwich"])
def sync_git_backend(request, monkeypatch):
    """Each realm-sync port test once per git backend (plan phone-realm-sync-dulwich-2026-11-16 §5)."""

    from agent_runtime.realm_sync import git as realm_git

    _use_realm_sync_backend(monkeypatch, request.param)
    backend = realm_git.SyncGitBackend(request.param)
    assert realm_git.sync_git_backend() is backend  # positive control: the config reached the selector
    return backend


@pytest.fixture
def realm_sync_arm(request, monkeypatch):
    """The arm a ``REALM_SYNC_BOTH_ARMS`` test runs on (parametrized by ``pytest_generate_tests``)."""

    node = f"{Path(request.node.fspath).name}::{request.node.originalname}"
    if request.param == "dulwich" and (node in REALM_SYNC_BINARY_ONLY or node.split("::")[0] in REALM_SYNC_BINARY_ONLY):
        pytest.skip("asserts the git program itself (REALM_SYNC_BINARY_ONLY)")
    _use_realm_sync_backend(monkeypatch, request.param)
    return request.param


@pytest.fixture(autouse=True)
def _realm_sync_arm_applies(request):
    """A parametrized fixture runs only when requested: every test of a ``REALM_SYNC_BOTH_ARMS`` file asks for
    its arm here (a parametrize alone made ``[dulwich]`` ids that still ran the git program)."""

    if Path(str(request.node.fspath)).name in REALM_SYNC_BOTH_ARMS:
        request.getfixturevalue("realm_sync_arm")


def pytest_generate_tests(metafunc):
    if Path(str(metafunc.module.__file__)).name in REALM_SYNC_BOTH_ARMS:
        if "realm_sync_arm" not in metafunc.fixturenames:
            metafunc.fixturenames.append("realm_sync_arm")
        metafunc.parametrize("realm_sync_arm", ["binary", "dulwich"], indirect=True)


#: The account a test's paired device is bound to when its row binds none (``bound_device_scope``).
TEST_DEVICE_SCOPE = "d" * 64


@pytest.fixture
def bound_device_scope(monkeypatch):
    """A paired person device bound to :data:`TEST_DEVICE_SCOPE` when its row (or a made-up device id)
    binds none: the serve refuses an unbound person device every call (``device_account_unbound``, row
    ``RT-PKG-EVERY-CALL-THAT-NAMES-AN-ACCOUNT-IS-CHECKED-AGAINST-THE-ACCOUNT-THE-CALLER-PAIRED-WITH``), so a
    test about something else pairs its device with an account, as Eternia's account pairing does."""

    from agent_runtime.serve_rpc import channel

    read = channel._device_identity

    def bound(device_id):
        name, scope = read(device_id)
        return name, scope or TEST_DEVICE_SCOPE

    monkeypatch.setattr(channel, "_device_identity", bound)
    return TEST_DEVICE_SCOPE
