"""``runtime.persona.prewarm`` — pay the per-type cost BEFORE the drop (Stage 3a).

The plan's Stage 0 convicted C2 off the operator's drop log: the first
``runtime.agent.create`` of a persona type this serve process had not resolved
recently cost ``instance_ms`` 1,906 / 3,203 / 2,858 ms, against 141 / 125 ms for
a second drop seconds later. This suite does not take that on faith — the first
test here reproduces the SHAPE in this process (a create that must probe, then
one that need not), so every later assertion is anchored to a cost that is real
on this machine rather than to a number quoted from a markdown file. It anchors
the SHAPE, not the magnitude — no test here asserts a millisecond.

What the gate has to prove, and what would make it vacuous
----------------------------------------------------------
"The create got faster" is not assertable in a unit test: a wall-clock budget on
a shared CI box is a flake generator, and the plan explicitly forbids wall-clock
deltas. So the gate is the MECHANISM, counted: ``tools.registry``'s thread-local
probe-round counter, which counts one round per availability pass in which a
``check_fn`` was genuinely executed. Zero rounds across a create means every
memo the create's wire-row projection reaches for was already filled.

A zero on its own would still be vacuous — it is also what a create pays when
some earlier test in the same session happened to warm the shared caches. So the
gate is a PAIR, and the negative arm is what makes the positive one mean
something: evict ONE ``check_fn`` cache entry by key and the very same create
pays a nonzero delta again.

By key. Never ``invalidate_check_fn_cache()``. That function is real API with a
real caller (``hermes tools enable``) and it drops the TTL cache the WHOLE
process shares — a row that reached for it handed every later test in the run a
cold re-probe of docker, playwright and sockets, and cost a lane two downstream
failures on 2026-08-21 (commit ``c7dad2f3cd``). ``check_todo_requirements`` is
the key evicted below precisely because re-probing it costs a ``return True``.
"""

from __future__ import annotations

import time

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.chat_turn import persona_prewarm
from tests.agent_runtime.office_seed import seed_workspace_record

WORKSPACE = "ws_persona_prewarm_test"


# ── helpers ──────────────────────────────────────────────────────────────────


def _create(persona_id: str, placement_id: str, rid: str = "c1") -> dict:
    return serve_rpc.handle_request(
        {
            "jsonrpc": "2.0",
            "id": rid,
            "method": "runtime.agent.create",
            "params": {
                "persona_id": persona_id,
                "workspace_id": WORKSPACE,
                "position": [1.5, -2.5],
                "idempotency_key": f"gesture-{placement_id}",
                "placement_id": placement_id,
            },
        }
    )


def _drained(timeout: float = 20.0) -> None:
    """Block until the worker has finished every queued warm.

    Raises rather than looping into pytest-timeout, so a wedged worker names
    itself instead of arriving as a bare 30 s cap.
    """

    worker = persona_prewarm._PREWARMS.worker
    if not worker.join(timeout):
        raise AssertionError(
            "the prewarm worker never drained: still warming "
            f"{sorted(worker.pending())}"
        )


@pytest.fixture
def seeded_workspace():
    from agent_runtime.office import OfficeStore

    store = OfficeStore()
    seed_workspace_record(WORKSPACE)
    store.ensure_surface(WORKSPACE, created_by="seed")
    return store


@pytest.fixture
def persona_factory():
    """Mint roster personas with distinct ids.

    Distinct because "a persona type this process has never created" is the
    whole subject: two tests sharing one id would let the first one's memos
    answer the second one's gate.
    """

    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    def _make(persona_id: str) -> AgentPersona:
        persona = AgentPersona(
            id=persona_id,
            display_name=f"{persona_id.upper()} Agent",
            role="qa",
        )
        AgentStore().save(persona)
        return persona

    return _make


@pytest.fixture
def evict_one_check_fn():
    """Evict ONE ``check_fn`` TTL entry, by key, and restore nothing.

    Restoring nothing is correct: the pass under test re-probes the key and
    re-caches it itself, so the process leaves this fixture in the state it
    entered. ``check_todo_requirements`` is chosen because its body is
    ``return True`` — the eviction costs the suite nothing while still forcing a
    genuine probe round through ``_check_fn_cached``.
    """

    from tools import registry as registry_module
    from tools.todo_tool import check_todo_requirements

    def _evict() -> None:
        registry_module._check_fn_cache.pop(check_todo_requirements, None)
        registry_module._check_fn_last_good.pop(check_todo_requirements, None)

    return _evict


def _probe_rounds() -> int:
    from tools.registry import probe_rounds_this_thread

    return probe_rounds_this_thread()


# ── the cost this stage exists to remove ─────────────────────────────────────
#
# ONE of the four memos this module warms left the create path entirely on
# 2026-09-02, and this section is what is left of the pair that measured it.
#
# ``tools.registry._check_fn_cached`` (30 s TTL) was reached because
# ``personas.all_registered_toolsets`` asked ``get_available_toolsets()`` for a
# list of NAMES, and that call runs one availability round per toolset to
# compute an ``available`` boolean the caller discarded. It now asks
# ``get_registered_toolset_names()``, whose key set is identical by
# construction, and the create path probes NOTHING — measured 25 rounds → 0,
# and −1.43 s median on the first call in a fresh interpreter (see
# ``archive/serve-small-batch-field-notes-2026-09-02.md`` §2).
#
# Two tests died with that cost and are not replaced by weaker ones. The
# probe-round GATE ("after a prewarm the create pays no rounds") became
# vacuous — a create pays none with or without a prewarm — and its anti-vacuity
# twin ("without the prewarm it pays them again") became unsatisfiable, which is
# exactly the pair working as designed: the twin is what told us the gate had
# stopped meaning anything. The surviving gate is
# ``test_the_prewarm_fills_the_PERSONA_keyed_readiness_memo_the_create_reads``,
# which was always the honest per-persona witness and says so in its own
# docstring. Whether the OTHER three memos still justify this stage is an open
# row for its owner; nothing here answers it.


def test_a_create_resolves_tool_visibility_without_probing_anything(
    seeded_workspace, persona_factory, evict_one_check_fn
):
    """The inverse of the C2 measurement, and now the true statement.

    It holes the cache first rather than trusting the session to be cold —
    without the eviction this would pass on a warm TTL entry left by an earlier
    file, which is the order-dependence the original pair was written to avoid
    and the reason the eviction is kept.
    """

    persona_factory("prewarm_cost_a")
    persona_factory("prewarm_cost_b")

    evict_one_check_fn()
    before = _probe_rounds()
    _create("prewarm_cost_a", "prewarm_cost_a_1_agent_2")
    cold_rounds = _probe_rounds() - before

    before = _probe_rounds()
    _create("prewarm_cost_b", "prewarm_cost_b_1_agent_2")
    second_rounds = _probe_rounds() - before

    assert cold_rounds == 0, (
        "a create against a HOLED check_fn cache ran "
        f"{cold_rounds} availability probe rounds — the create path is asking "
        "for an availability verdict again"
    )
    assert second_rounds == 0, second_rounds


# ── the gate ─────────────────────────────────────────────────────────────────


# ── the ack contract the launcher trigger is wired from ──────────────────────


# ── refusals ─────────────────────────────────────────────────────────────────


# ── the "fills memos and NOTHING else" property ──────────────────────────────


# -- the pacing receipt (W2-H3) ----------------------------------------------


def test_the_warm_fills_the_exact_toolset_key_the_create_reads(
    persona_factory, tmp_path, monkeypatch
):
    """The scope application inside ``warm_persona_memos`` is key ALIGNMENT.

    Measured 2026-08-22: the module's original claim ("warming without it
    primes nothing the create reads") was false in every dimension that was
    checked — the expensive inputs are process/callable-keyed and warm either
    way, and a per-session BOUNDED record can never reach this pair
    (``ChatToolPermissionStore.get`` answers ``None`` for the warm's
    ``session_id=None`` and for a create's fresh session alike). Under the
    UNBOUNDED runtime default even the ``(toolsets, blocked)`` name-cache key
    coincides, so no gate can hold the claim there — this test measured that
    too (a deleted scope call stayed green under the default posture).

    The configuration where the call IS load-bearing is an install whose
    RUNTIME DEFAULT is the bounded posture (root ``config.yaml``
    ``default_mode: profile_default`` — install-level, so it governs both the
    warm and the create, unlike session records). There the chat-lane cost cut
    makes the scoped key genuinely different from the unscoped neighbour, and
    a warm without the scope application fills the wrong one. This gate pins
    exactly that: under a bounded runtime default, a create-shaped resolve
    after a warm takes CACHE HITS ONLY on ``cached_tool_names_for_toolsets``.
    Remove ``apply_chat_lane_tool_scope`` from the warm and this reds.
    """

    import textwrap

    from agent_runtime.chat_tools import tool_names, tool_visibility
    from agent_runtime.store import clear_parse_cache
    from agent_runtime.chat_tools.chat_lane_bundle import apply_chat_lane_tool_scope
    from agent_runtime.chat_tools.tool_permissions import permission_options_for_chat

    root = tmp_path / "hermes-root"
    root.mkdir(parents=True, exist_ok=True)
    (root / "config.yaml").write_text(
        textwrap.dedent(
            """
            agent_runtime:
              tool_permissions:
                default_mode: profile_default
            """
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("HERMES_HOME", str(root))
    clear_parse_cache()

    persona = persona_factory("prewarm_keyalign")
    persona_prewarm.warm_persona_memos(persona)

    # The create's shape: a freshly minted session id, which has no permission
    # record — the same runtime-default posture the warm's ``None`` resolves.
    fresh_session = "persona_chat_personainst_prewarm_keyalign_fresh01"
    options = permission_options_for_chat(persona, session_id=fresh_session)
    apply_chat_lane_tool_scope(persona, options, session_id=fresh_session)

    before = tool_names.cached_tool_names_for_toolsets.cache_info()
    tool_visibility.resolve_tool_visibility(persona, options)
    after = tool_names.cached_tool_names_for_toolsets.cache_info()

    assert after.misses == before.misses, (
        "under the bounded runtime default, the create-shaped resolve MISSED "
        f"the toolset-name key after a warm: misses {before.misses} -> "
        f"{after.misses} — the warm filled the unscoped neighbour instead of "
        "the key the create reads"
    )
    assert after.hits > before.hits, (
        "the create-shaped resolve never consulted the toolset-name cache — "
        "this gate would be vacuous; find where the resolve reads names"
    )


# -- a live chat turn goes first (w1122e-homeslow-rt) -------------------------
#
# Covers ``persona_prewarm._warm_one`` / ``_wait_out_live_turns`` / ``_live_turn`` and the
# idle-listener registration. Owner's box 2026-11-22: a warm pass started a second after
# a send ran beside the turn and its ``write_ahead -> agent_ready`` took 8,071 ms.


def _record_warms(patch, started: list):
    def _warm(persona):
        started.append(time.monotonic())

    patch.setattr(persona_prewarm, "warm_persona_memos", _warm)


def _queue_warm(persona_id: str) -> None:
    persona_prewarm._PREWARMS.worker.request(persona_id, payload=object())


def test_a_warm_queued_during_an_admitted_turn_waits_for_the_turn_to_end(caplog):
    """MUTATION: ``waited_ms = 0`` in place of ``_wait_out_live_turns()`` in ``_warm_one`` -> red
    (the warm runs while the turn is admitted). Recorded red 2026-11-22."""

    import logging

    from agent_runtime.chat_turn import turn_activity

    started: list[float] = []
    with pytest.MonkeyPatch.context() as patch:
        _record_warms(patch, started)
        with caplog.at_level(logging.INFO, logger=persona_prewarm.__name__):
            with turn_activity.admitted_turn("t-live"):
                _queue_warm("yield_admitted")
                time.sleep(0.4)
                assert started == [], "the warm ran beside an admitted turn"
                ended = time.monotonic()
            _drained()
    assert len(started) == 1 and started[0] >= ended
    deferred = [r.getMessage() for r in caplog.records if r.getMessage().startswith("persona_prewarm deferred ")]
    assert len(deferred) == 1 and deferred[0].startswith("persona_prewarm deferred persona=yield_admitted waited_ms=")


def test_a_warm_waits_for_an_accepted_turn_that_has_not_anchored_yet():
    """MUTATION: ``_live_turn`` reads only ``chat_turns_admitted()`` -> red (the accept-to-anchor
    window, where the serve has the turn but no handler yet, is unguarded). Recorded red 2026-11-22."""

    from agent_runtime.chat_turn import turn_activity

    started: list[float] = []
    with pytest.MonkeyPatch.context() as patch:
        _record_warms(patch, started)
        accepted = turn_activity.AcceptedTurn("req-accepted")
        try:
            _queue_warm("yield_accepted")
            time.sleep(0.4)
            assert started == [], "the warm ran beside an accepted turn"
        finally:
            accepted.release()
        _drained()
    assert len(started) == 1


def test_the_turn_s_idle_boundary_wakes_a_deferred_warm_without_the_recheck():
    """MUTATION: drop ``register_turn_idle_listener(_turns_idle.set)`` -> red (the warm sleeps the
    whole 30 s recheck and ``_drained`` gives up at 5 s). Recorded red 2026-11-22."""

    from agent_runtime.chat_turn import turn_activity

    started: list[float] = []
    with pytest.MonkeyPatch.context() as patch:
        _record_warms(patch, started)
        patch.setattr(persona_prewarm, "TURN_IDLE_RECHECK_SECONDS", 30.0)
        with turn_activity.admitted_turn("t-idle"):
            _queue_warm("yield_idle_signal")
            time.sleep(0.3)  # the worker is inside its wait now
        _drained(timeout=5.0)
    assert len(started) == 1


def test_a_warm_with_no_turn_in_flight_starts_at_once_and_logs_no_deferral(caplog):
    """Positive control for the three above: the same queue with no turn runs straight through."""

    import logging

    started: list[float] = []
    with pytest.MonkeyPatch.context() as patch:
        _record_warms(patch, started)
        with caplog.at_level(logging.INFO, logger=persona_prewarm.__name__):
            _queue_warm("no_turn")
            _drained()
    assert len(started) == 1
    assert not [r for r in caplog.records if r.getMessage().startswith("persona_prewarm deferred ")]
