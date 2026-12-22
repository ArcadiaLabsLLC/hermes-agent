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


import pytest

from agent_runtime.serve import serve_rpc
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


# -- a live chat turn goes first (w1122e-homeslow-rt) -------------------------
#
# Covers ``persona_prewarm._warm_one`` / ``_wait_out_live_turns`` / ``_live_turn`` and the
# idle-listener registration. Owner's box 2026-11-22: a warm pass started a second after
# a send ran beside the turn and its ``write_ahead -> agent_ready`` took 8,071 ms.
