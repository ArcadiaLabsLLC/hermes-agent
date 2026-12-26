"""``agent_create.perform_agent_create`` — the create sequence, off the wire.

``tests/agent_runtime/test_serve_rpc_agent_create.py`` is the fence that the
JSON-RPC lane still behaves exactly as it did; this file is the fence for the
property that lane no longer owns: the sequence RUNS with no ``serve_rpc`` in
the picture at all. That is what makes a cron script and any future MCP
wrapper the same create as the wire lane rather than a second one.

Anti-vacuity notes are attached to each test, because the failure mode this
repo keeps re-discovering is a probe the mutated path also satisfies.
"""

from __future__ import annotations

import math
import pytest

# Deliberately NOT importing ``agent_runtime.serve_methods.serve_rpc`` at module scope. The
# whole claim under test is that the sequence needs no RPC surface; a module
# level import would make every test below pass even if the shim were the only
# real implementation and the service a dead copy.
from agent_runtime.agents import persona_instances_dir, persona_instance_path, agent_create_reservation_path
from agent_runtime.agent_lifecycle import perform_agent_create
from tests.serve_authority import authorized_verb
perform_agent_create = authorized_verb(perform_agent_create, "runtime.agent.create")
from tests.agent_runtime.office_seed import seed_workspace_record
from tests._downstream.split_package_source import patch_where_bound
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy

WORKSPACE = "ws_agent_create_service"


def _seed_workspace(workspace_id: str = WORKSPACE):
    from agent_runtime.office import OfficeStore

    store = OfficeStore()
    seed_workspace_record(workspace_id)
    store.ensure_surface(workspace_id, created_by="seed")
    return store


def _params(**overrides) -> dict:
    params = {
        "persona_id": "qa",
        "workspace_id": WORKSPACE,
        "position": [3.5, -1.25],
        "idempotency_key": "service-1",
    }
    params.update(overrides)
    # A create names its new agent (review w1118a.41 D8); one name per gesture,
    # so a test's second create is a second agent, never a taken name.
    params.setdefault("display_name", f"Agent {params['idempotency_key']}")
    return params


def _actors(workspace_id: str = WORKSPACE) -> dict:
    from agent_runtime.office import OfficeStore

    return {actor.actor_key: actor for actor in OfficeStore().scan_actors(workspace_id).actors}


def _reservation_record(key: str) -> dict:
    """The receipt FILE. The witness that a replay wrote nothing.

    It used to be the ack's ``revision``, and that field is exactly what the
    replay re-read stops freezing — so the witness moved to the artifact a reply
    cannot fabricate.
    """

    import hashlib
    import json

    path = agent_create_reservation_path(
        hashlib.sha256(key.encode("utf-8")).hexdigest()
    )
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def qa_persona():
    """A persona whose configured display name differs from its title-cased id."""

    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import AgentStore

    persona = AgentPersona(
        id="qa",
        display_name="QA Agent",
        role="qa",
    )
    AgentStore().save(persona)
    return persona


# ── the sequence, with no serve in the picture ───────────────────────────────


def test_the_service_places_an_agent_with_no_rpc_layer_involved(qa_persona):
    """UC-H1's load-bearing test.

    ANTI-VACUITY. The kill-mutation is "the shim keeps its own inline copy and
    ``perform_agent_create`` is dead code". Under that mutant this call writes
    NOTHING, so the probes below — the instance FILE on disk under
    ``persona_instances_dir()`` and the office actor's ``revision`` — are
    unreachable, not merely different: the mutated path never executes, so it
    cannot also set them. Both probes are read back off the STORES rather than
    off the returned dict, so a service that fabricated a plausible reply
    without writing would also fail.
    """

    _seed_workspace()

    outcome = perform_agent_create(_params(placement_id="qa_service_agent_2"))

    assert outcome.refusal is None
    assert outcome.refusal is None
    result = outcome.result
    assert result["persona_instance_id"] == "personainst_qa_service_agent_2"
    assert result["idempotent_replay"] is False

    # Witness 1 — the roster row is a FILE, not a reply field.
    assert persona_instance_path("personainst_qa_service_agent_2").exists()
    assert (
        persona_instance_path("personainst_qa_service_agent_2").parent
        == persona_instances_dir()
    )

    # Witness 2 — the placement landed, at its first revision.
    actors = _actors()
    assert result["actor_key"] in actors
    assert actors[result["actor_key"]].revision == 1
    assert actors[result["actor_key"]].persona_instance_id == "personainst_qa_service_agent_2"

    # Witness 3 — the sent name reached the roster row and the office item.
    assert result["display_name"] == "Agent service-1"
    assert actors[result["actor_key"]].items[0].display_name == "Agent service-1"


def test_the_service_refuses_a_bad_position_without_a_reply_envelope(qa_persona):
    """A refusal is a typed object, not a JSON-RPC frame, and still writes nothing."""

    _seed_workspace()
    before = set(_actors())

    outcome = perform_agent_create(_params(position="3,4", placement_id="qa_badpos_agent_2"))

    assert outcome.refusal is not None
    assert outcome.result is None
    assert outcome.refusal.data["reason"] == "position_invalid"
    assert not persona_instance_path("personainst_qa_badpos_agent_2").exists()
    assert set(_actors()) == before


def test_a_replay_through_the_service_writes_nothing(qa_persona):
    """ANTI-VACUITY. The witness is the actor's REVISION, never the ids: the
    ids derive from the placement id, so a duplicating replay returns them
    unchanged while ``upsert_actor`` bumps the revision monotonically. A
    mutation that bypasses the reservation cannot re-write the actor without
    moving the probed field."""

    _seed_workspace()
    first = perform_agent_create(_params(placement_id="qa_svc_replay_agent_2")).result

    second = perform_agent_create(_params(placement_id="qa_svc_replay_agent_2")).result

    assert second["idempotent_replay"] is True
    assert second["persona_instance_id"] == first["persona_instance_id"]
    assert _actors()[first["actor_key"]].revision == 1


# ── the roster refusal, on the lane with no wire (UC-H2) ─────────────────────


def test_the_service_itself_refuses_an_unknown_bare_persona(qa_persona):
    """The refusal must live in the SERVICE, not in the RPC handler — otherwise
    every future MCP wrapper fails open while the
    wire lane fails closed, which is the two-spellings bug one layer up.

    ANTI-VACUITY: absence probes, and the kill-mutation's whole effect is to
    make those absences exist. See the sibling test in
    ``test_serve_rpc_agent_create.py`` for the three-witness argument.
    """

    _seed_workspace()

    outcome = perform_agent_create(
        _params(persona_id="qa_agent", placement_id="qa_agent_svc_agent_2")
    )

    assert outcome.refusal is not None
    assert outcome.refusal.data["reason"] == "persona_not_found"
    assert not persona_instance_path("personainst_qa_agent_svc_agent_2").exists()
    assert _actors() == {}


def test_a_caller_supplied_persona_cannot_override_the_authoritative_roster(qa_persona):
    from agent_runtime.vocabulary import AgentPersona

    _seed_workspace()
    synthesized = AgentPersona(
        id="only_in_the_callers_hand",
        display_name="Synthesised Agent",
        role="profile",
    )

    outcome = perform_agent_create(
        _params(persona_id="only_in_the_callers_hand", placement_id="handed_in_agent_2"),
        persona=synthesized,
    )

    assert outcome.refusal.data["reason"] == "persona_not_found"


# ── the shim is a shim ───────────────────────────────────────────────────────


def test_verb_authors_no_desk(qa_persona):
    """D6, proven at RUNTIME rather than by reading ``placement_actor_payload``.

    The actor the create WROTE is read back off the store and must hold exactly
    one item, of ``kind: "agent"``. A source walk over
    ``placement_actor_payload`` would answer a question about a SPELLING
    instead — every legal respelling of a desk item walks through one.

    It USED to carry a second witness: the create succeeds into a workspace
    where another actor already holds a desk for this persona, which the store's
    one-desk-per-persona fence was armed against, so a create that authored a
    desk would have been REFUSED rather than merely different. That fence was
    deleted 2026-09-18 with its invariant (owner ruling: one generic desk type,
    unlimited per workspace), so the second witness proves nothing now and the
    claim is stated honestly as one witness rather than left reading as two.
    The pre-existing desk stays in the fixture — it is what the last assertion
    below is about, and a create that "won" by replacing a neighbouring holder
    is a real failure mode with or without a fence.

    THE killing mutation is adding a desk item to ``placement_actor_payload``:
    the item-list assertion reds.
    """

    store = _seed_workspace()
    # A desk held by somebody else entirely, beside ``qa``. It is a generic (self-addressed)
    # desk: a desk filed under a persona is legacy and the office migration sweeps it.
    store.upsert_actor(
        WORKSPACE,
        {
            "persona_id": "qa",
            "items": [
                {"item_id": "qa_desk", "persona_id": "qa_desk", "kind": "desk", "position": [0.0, 0.0]}
            ],
        },
    )

    outcome = perform_agent_create(_params(placement_id="qa_no_desk_agent_2"))

    assert outcome.refusal is None, outcome.refusal
    placed = _actors()[outcome.result["actor_key"]]
    assert [item.kind for item in placed.items] == ["agent"]
    assert all(item.kind != "desk" for item in placed.items)
    # And the pre-existing desk is untouched — the create did not "win" by
    # replacing the holder.
    assert [i.item_id for i in _actors()["qa"].items] == ["qa_desk"]


def test_the_services_error_codes_are_serve_rpcs_error_codes():
    """The four constants are re-spelled in ``agent_create`` so a CLI process
    need not import the RPC registry. This is the fence that keeps the two
    spellings from drifting into two different wire contracts."""

    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.agents.create.agent_create import outcome as create_words

    assert create_words.ERR_INVALID_PARAMS == serve_rpc.ERR_INVALID_PARAMS
    assert create_words.ERR_HANDLER_FAILED == serve_rpc.ERR_HANDLER_FAILED
    assert create_words.ERR_NOT_FOUND == serve_rpc.ERR_NOT_FOUND
    assert create_words.ERR_CONFLICT == serve_rpc.ERR_CONFLICT


# ── the roster fault is not the roster's answer (reviewer addition) ──────────
#
# UC-H2 made the roster load-bearing: before it, a config this process could not
# read degraded quietly to a title-cased display name. After it, routing that
# fault through the same ``None`` as "no such persona" would have refused EVERY
# bare-id create on EVERY lane with a message blaming the operator's id.
#
# ANTI-VACUITY. Each test probes the ``reason`` STRING, and the two tests demand
# DIFFERENT values from the same call shape — a mutant that collapses the two
# branches (either direction) can satisfy at most one of them. Probing "was the
# create refused?" alone would pass under the collapse, which is exactly the
# vacuous witness this file's other tests were careful to avoid.


def test_an_unreadable_roster_is_its_own_reason_not_persona_not_found(
    monkeypatch, qa_persona
):
    """A runtime fault must not wear a bad id's costume."""

    from agent_runtime.agents import normalize_agent_create
    from agent_runtime.agents.create.agent_create import outcome as create_words

    # Patched at the CONFIG loader, not at ``persona_roster`` — so the real
    # wrapping runs and the test proves the typed fault is actually minted
    # rather than assuming it. Patching the wrapper would have tested nothing
    # but the wrapper's absence.
    from agent_runtime import runtime_config as runtime_config

    def _explode(*args, **kwargs):
        raise OSError("config file is locked by another process")

    patch_where_bound(monkeypatch, runtime_config, "load_agent_runtime_config", _explode)

    with pytest.raises(create_words.AgentCreateInvalid) as caught:
        normalize_agent_create(
            {
                "persona_id": "qa",
                "workspace_id": "ws_probe",
                "position": [0.0, 0.0],
                "idempotency_key": "k-roster-fault",
            }
        )

    assert caught.value.reason == create_words.PERSONA_ROSTER_UNAVAILABLE_REASON
    assert caught.value.reason != create_words.PERSONA_NOT_FOUND_REASON
    # The message must not send the operator hunting a typo.
    assert "not in the agent roster" not in str(caught.value)


def test_an_empty_roster_that_LOADED_still_refuses_as_persona_not_found(
    monkeypatch, qa_persona
):
    """An empty roster is a real answer, and keeps the actionable reason.

    The counterpart to the test above: this is what stops the fix from being a
    blanket excuse that reopens the hole UC-H2 closed.
    """

    from agent_runtime.agents import normalize_agent_create
    from agent_runtime.agents.create.agent_create import outcome as create_words, roster as create_roster

    monkeypatch.setattr(create_roster, "persona_roster", list)

    with pytest.raises(create_words.AgentCreateInvalid) as caught:
        normalize_agent_create(
            {
                "persona_id": "qa",
                "workspace_id": "ws_probe",
                "position": [0.0, 0.0],
                "idempotency_key": "k-empty-roster",
            }
        )

    assert caught.value.reason == create_words.PERSONA_NOT_FOUND_REASON
    assert caught.value.reason != create_words.PERSONA_ROSTER_UNAVAILABLE_REASON


# ── every pre-store refusal stamps ``rolled_back: true`` (plan F3) ────────────
#
# ``1da669d908`` stamped the reservation and placement arms and stopped there,
# leaving every ``AgentCreateInvalid`` arm — the eight refusals that provably
# run before ``OfficeStore`` is even constructed — with NO ``rolled_back`` key.
# An absent key is not neutral: the launcher's decoder reads it as ``false`` and
# renders "the placement could not be undone", so a mistyped persona id told the
# operator to go check the runtime for wreckage that cannot exist.


def _invalid_reasons_declared_in_the_module() -> set[str]:
    """Every ``AgentCreateInvalid`` reason the module can RAISE, read off its AST.

    Enumerated from the source rather than typed here, and the split matters:
    the source walk only builds the PARAMETER LIST, and every reason it finds is
    then driven through the live ``perform_agent_create`` below and asserted at
    runtime. A typed list would go stale the day somebody adds a ninth arm — the
    parametrisation would keep passing while the new arm shipped unstamped,
    which is precisely the shape of the hole this test closes.
    """

    import ast

    from agent_runtime import vocabulary
    from agent_runtime.agents.create import agent_create
    from agent_runtime.agents.create.agent_create import outcome as create_words

    from tests._downstream.split_package_source import package_tree

    tree = package_tree(agent_create)
    reasons: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        # BOTH spellings. Matching only the bare ``ast.Name`` made this walk a
        # question about how the raise happens to be WRITTEN: a refusal
        # re-spelled ``agent_create.AgentCreateInvalid(...)`` — the ordinary
        # shape the moment this module is imported rather than star-imported —
        # would vanish from ``declared`` AND from ``covered`` at once, and the
        # parametrisation would keep passing while the arm shipped unstamped.
        # That is the same class of hole the typed-list version had.
        named = isinstance(func, ast.Name) and func.id == "AgentCreateInvalid"
        qualified = (
            isinstance(func, ast.Attribute) and func.attr == "AgentCreateInvalid"
        )
        if not (named or qualified):
            continue
        assert node.args, "AgentCreateInvalid is constructed reason-first"
        first = node.args[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            reasons.add(first.value)
        elif isinstance(first, ast.Name):
            # A module-level constant (``PERSONA_NOT_FOUND_REASON``); resolved
            # through the module so a renamed constant cannot go unnoticed.
            reasons.add(getattr(create_words, first.id, None) or getattr(vocabulary, first.id))
        else:  # pragma: no cover - a shape nobody has written
            raise AssertionError(f"unrecognised reason expression: {ast.dump(first)}")
    # A FLOOR, not a roster. Its job is to fail a walk that stopped matching —
    # a renamed exception, an ``ast`` change, a raise moved behind a helper —
    # because a walk that finds nothing satisfies every ``for`` below it. Eight
    # is what §0.1 F3 enumerates; a ninth arm raises this number on purpose.
    assert len(reasons) >= 8, sorted(reasons)
    return reasons


#: One request per arm, each keeping every EARLIER field valid so the refusal
#: under test is the one the normaliser actually reaches.
_INVALID_ARM_PARAMS: dict[str, dict] = {
    "invalid_client_scope": {"client_scope": "not-a-digest"},
    "invalid_params": {"request_id": "second-key"},
    "persona_id_required": {"persona_id": ""},
    "persona_not_found": {"persona_id": "qa_agent"},
    "workspace_id_required": {"workspace_id": ""},
    "position_invalid": {"position": "3,4"},
    "idempotency_key_required": {"idempotency_key": ""},
    "idempotency_key_invalid": {"idempotency_key": "k" * 241},
    "placement_id_invalid": {"placement_id": "!!!"},
    # R1. The id the wrong-alice incident was actually typed with: it TOKENISES
    # (so it clears the arm above) and still derives an instance id neither
    # repo's discriminator can classify.
    "placement_id_not_discriminable": {"placement_id": "known_alice"},
}


def test_every_invalid_arm_has_a_case():
    """The parametrisation covers the module, not the author's memory.

    ``persona_roster_unavailable`` is driven by its own test below (it needs a
    fault injected, not a parameter), so it is excluded here by name rather than
    by being forgotten.
    """

    from agent_runtime.agents.create.agent_create import outcome as create_words

    declared = _invalid_reasons_declared_in_the_module()
    assert declared, "the AST walk found no arms at all"
    covered = set(_INVALID_ARM_PARAMS) | {
        create_words.PERSONA_ROSTER_UNAVAILABLE_REASON
    }
    assert declared == covered, {
        "unparametrised": sorted(declared - covered),
        "stale": sorted(covered - declared),
    }


@pytest.mark.parametrize("reason", sorted(_INVALID_ARM_PARAMS))
def test_invalid_arms_stamp_rolled_back(reason, qa_persona):
    """KILLING MUTATION: drop the stamp on one arm and that parameter reds.

    ANTI-VACUITY. The stamp is asserted beside the two witnesses that make it
    TRUE rather than merely present — no roster row file and no new actor — so a
    mutant that stamped ``rolled_back: True`` on an arm that had in fact written
    something would fail on the witnesses, not pass on the stamp.
    """

    _seed_workspace()
    before = set(_actors())

    overrides = {"placement_id": "qa_stamp_agent_2", **_INVALID_ARM_PARAMS[reason]}
    outcome = perform_agent_create(_params(**overrides))

    assert outcome.refusal is not None
    assert outcome.refusal.data["reason"] == reason
    assert outcome.refusal.data["rolled_back"] is True
    # The claim, not just the key.
    assert not persona_instance_path("personainst_qa_stamp_agent_2").exists()
    assert set(_actors()) == before


def test_the_roster_fault_arm_stamps_rolled_back(monkeypatch, qa_persona):
    """The eighth arm, which needs a fault rather than a parameter.

    Patched at the config loader for the same reason the sibling test one file
    section up is: patching ``persona_roster`` itself would prove the wrapper's
    absence rather than the typed fault's presence.
    """

    from agent_runtime.agents.create.agent_create import outcome as create_words
    from agent_runtime import runtime_config as runtime_config

    _seed_workspace()

    def _explode(*args, **kwargs):
        raise OSError("config file is locked by another process")

    patch_where_bound(monkeypatch, runtime_config, "load_agent_runtime_config", _explode)

    outcome = perform_agent_create(_params(placement_id="qa_roster_stamp_agent_2"))

    assert outcome.refusal is not None
    assert (
        outcome.refusal.data["reason"]
        == create_words.PERSONA_ROSTER_UNAVAILABLE_REASON
    )
    assert outcome.refusal.data["rolled_back"] is True


# ── S2 / D2: the position is optional, and the ack says what was written ─────


def _no_position(**overrides) -> dict:
    """``_params`` with the key REMOVED, not set to ``None``.

    Both spellings mean absence to the service and there is a test below for
    the ``null`` one; this helper is the omitted-key shape, which is what every
    door without a canvas actually sends.
    """

    params = _params(**overrides)
    params.pop("position")
    return params


def _policy_slot(row: int, column: int):
    from agent_runtime.office import slot_at

    return list(slot_at(row, column))


def test_a_create_with_no_position_lands_on_the_policys_slot(
    qa_persona, isolate_agent_runtime_root
):
    """ANTI-VACUITY. The probe is the position READ BACK OUT OF THE STORE, not
    the one on the ack: an implementation that reported a slot and wrote (0, 0)
    — which is what a payload builder falling back to its default would do —
    passes an ack-only assertion and fails this one.

    KILLING MUTATION (plan §C): make ``normalize_agent_create`` refuse an absent
    position again and this reds on ``position_invalid``.
    """

    _seed_workspace()
    outcome = perform_agent_create(_no_position(placement_id="qa_unaimed_agent_2"), persona=qa_persona)

    assert outcome.refusal is None, outcome.refusal
    stored = _actors()[outcome.result["actor_key"]]
    assert [float(v) for v in stored.items[0].position] == _policy_slot(0, 0)


def test_a_create_with_a_position_still_lands_there_verbatim(
    qa_persona, isolate_agent_runtime_root
):
    """The other half of the same fence, and the reason it is a separate test.

    KILLING MUTATION (plan §C): make the service substitute the policy's slot
    when a position IS given and this reds — the policy's first slot is the world
    origin ``(0.0, 0.0)`` (operator ruling 2026-08-27; it was ``(-5.0, 6.4)``
    until then) and nothing about ``(3.5, -1.25)`` is near either.
    """

    _seed_workspace()
    outcome = perform_agent_create(_params(placement_id="qa_aimed_agent_2"), persona=qa_persona)

    assert outcome.refusal is None, outcome.refusal
    stored = _actors()[outcome.result["actor_key"]]
    assert [float(v) for v in stored.items[0].position] == [3.5, -1.25]
    assert stored.items[0].position != _policy_slot(0, 0)


def test_an_explicit_null_position_is_absence_not_a_malformed_aim(
    qa_persona, isolate_agent_runtime_root
):
    """A JSON client spelling "no opinion" as ``null`` means what one omitting
    the key means. Refusing one while accepting the other would make the wire's
    meaning depend on a serializer's omit-none setting.
    """

    _seed_workspace()
    outcome = perform_agent_create(
        _params(position=None, placement_id="qa_null_agent_2"), persona=qa_persona
    )

    assert outcome.refusal is None, outcome.refusal
    assert _actors()[outcome.result["actor_key"]].items[0].position == _policy_slot(0, 0)


def test_a_malformed_position_still_refuses(qa_persona, isolate_agent_runtime_root):
    """Absence became legal; a MANGLED aim did not. A transport that lost half a
    coordinate is not an operator who had no opinion, and the two must not
    collapse into one silently-placed agent.
    """

    _seed_workspace()
    for bad in ([1.0], "3,4", [float("inf"), 0.0], [True, False]):
        outcome = perform_agent_create(
            _params(position=bad, placement_id="qa_bad_agent_2"), persona=qa_persona
        )
        assert outcome.refusal is not None, bad
        assert outcome.refusal.data["reason"] == "position_invalid", bad
    assert _actors() == {}


def test_the_policy_scans_the_requests_folder_and_skips_the_occupied_slot(
    qa_persona, isolate_agent_runtime_root
):
    """Two placements, no aim: the second must not land on the first.

    That is the whole reason the policy reads the store rather than returning a
    constant, and it is the property a "just use the origin" implementation
    satisfies for exactly one agent.

    This is also the END-TO-END proof of the 2026-08-27 ruling, through the real
    service rather than the policy alone: the first unaimed create lands on the
    world origin and the second stands one full grid step ABOVE it, not beside
    it. Before that ruling the second answer was ``slot(0, 1)``.
    """

    _seed_workspace()
    first = perform_agent_create(
        _no_position(idempotency_key="unaimed-1", placement_id="qa_one_agent_2"),
        persona=qa_persona,
    )
    second = perform_agent_create(
        _no_position(idempotency_key="unaimed-2", placement_id="qa_two_agent_2"),
        persona=qa_persona,
    )

    assert first.refusal is None and second.refusal is None
    actors = _actors()
    assert [float(v) for v in actors[first.result["actor_key"]].items[0].position] == _policy_slot(0, 0)
    assert [float(v) for v in actors[second.result["actor_key"]].items[0].position] == _policy_slot(1, 0)


def test_agents_placed_at_the_earlier_step_stay_and_a_new_one_stands_clear(qa_persona, isolate_agent_runtime_root):
    """A workspace from before the step grew, or copied or synced from one: nobody is moved, and the new
    agent's name lies on none of them. KILLING MUTATION: ``OCCUPANCY_RADIUS`` back to 0.7."""

    store = _seed_workspace()
    old = {f"personainst_qa_agent_{n}": [0.0, -1.6 * n] for n in range(3, 6)}
    perform_agent_create(
        _params(position=[0.0, -1.6], idempotency_key="old-1", placement_id="qa_old_agent_2"), persona=qa_persona)
    for key, position in old.items():
        store.upsert_actor(WORKSPACE, {"persona_id": "qa", "persona_instance_id": key, "items": [
            {"item_id": key, "persona_id": "qa", "kind": "agent", "position": position, "folder": "Agents"}]})
    before = {key: list(actor.items[0].position) for key, actor in _actors().items()}

    new = perform_agent_create(
        _no_position(idempotency_key="new-1", placement_id="qa_new_agent_2"), persona=qa_persona)
    again = perform_agent_create(
        _no_position(idempotency_key="old-2", placement_id="qa_old_agent_2"), persona=qa_persona)

    after = {key: list(actor.items[0].position) for key, actor in _actors().items()}
    assert {key: after[key] for key in before} == before
    assert again.refusal.data["reason"] == "placement_conflict"
    x, y = new.result["position"]
    assert all(math.hypot(x - ox, y - oy) >= 2.75 for ox, oy in before.values())


def test_a_different_folder_is_a_different_scan(qa_persona, isolate_agent_runtime_root):
    """The scan is FOLDER-scoped, so an agent filed under a custom folder starts
    that folder's lattice at column 0 rather than queueing behind ``Agents``.

    KILLING MUTATION: scan every item regardless of folder and the second
    assertion reds at column 1.
    """

    _seed_workspace()
    perform_agent_create(
        _no_position(idempotency_key="folder-1", placement_id="qa_agents_agent_2"),
        persona=qa_persona,
    )
    other = perform_agent_create(
        _no_position(idempotency_key="folder-2", placement_id="qa_ops_agent_2", folder="Ops"),
        persona=qa_persona,
    )

    assert other.refusal is None, other.refusal
    placed = _actors()[other.result["actor_key"]].items[0]
    assert placed.folder == "Ops"
    assert [float(v) for v in placed.position] == _policy_slot(0, 0)


def test_the_policy_excludes_the_actor_it_is_about_to_write(
    qa_persona, isolate_agent_runtime_root
):
    """A resumed attempt whose placement already landed must recompute the SAME
    slot, not step one along.

    Proved at the pure seam (``placement_slot_for``) rather than by arranging a
    crashed reservation, because the property is about which actor set the scan
    sees and that is exactly what this function decides. Without the exclusion
    an idempotent replay WALKS: every retry reads its own item as a blocker and
    moves the agent one column.

    The seam is now PURE — actors in, point out — because H-H10 moved the store
    read into ``upsert_actor``'s lock; the exclusion stayed here, with the lane
    that knows which row is "mine".
    """

    from agent_runtime.agents import normalize_agent_create
    from agent_runtime.agent_lifecycle import placement_slot_for
    from agent_runtime.office import OfficeStore

    store = _seed_workspace()
    request = normalize_agent_create(
        _no_position(placement_id="qa_resume_agent_2"), persona=qa_persona
    )
    store.upsert_actor(
        WORKSPACE,
        {
            "persona_id": "qa",
            "persona_instance_id": request.persona_instance_id,
            "items": [
                {
                    "item_id": request.persona_instance_id,
                    "persona_id": "qa",
                    "kind": "agent",
                    "position": _policy_slot(0, 0),
                    "folder": request.folder,
                }
            ],
        },
    )

    actors = OfficeStore().scan_actors(WORKSPACE).actors
    assert actors, "the seeded blocker must be visible, or this proves nothing"
    assert list(placement_slot_for(actors, request)) == _policy_slot(0, 0)


def test_the_ack_carries_the_position_that_was_written(
    qa_persona, isolate_agent_runtime_root
):
    """Both arms, because a result that echoed the REQUEST would be right for
    the aimed one and silent for the unaimed one — which is the arm that needs
    it, since an unaimed caller has no other way to learn where its agent went.
    """

    _seed_workspace()
    aimed = perform_agent_create(_params(placement_id="qa_ack_a_agent_2"), persona=qa_persona)
    unaimed = perform_agent_create(
        _no_position(idempotency_key="ack-2", placement_id="qa_ack_b_agent_2"),
        persona=qa_persona,
    )

    assert aimed.result["position"] == [3.5, -1.25]
    # Slot 0, not slot 1: the aimed placement is off in the corner at
    # (3.5, -1.25), nowhere near the lattice, so it blocks nothing. That is the
    # policy working — occupancy is a DISTANCE question, never "how many agents
    # are on this floor".
    assert unaimed.result["position"] == _policy_slot(0, 0)
    for outcome in (aimed, unaimed):
        stored = _actors()[outcome.result["actor_key"]].items[0]
        assert outcome.result["position"] == [float(v) for v in stored.position]


def test_the_acks_actor_is_the_row_the_store_returned(
    qa_persona, isolate_agent_runtime_root
):
    """KILLING MUTATION (plan §C): build the ack's ``actor`` from the request
    payload instead of the store's return value and this reds on ``revision``
    — the payload has none, and the store's is 1 on a fresh create and 2 after
    a second write to the same key.

    So the second create here is not decoration: it is the assertion that the
    number came from the store.
    """

    from agent_runtime.office import office_actor_wire_row
    from agent_runtime.office import OfficeStore

    _seed_workspace()
    first = perform_agent_create(_params(placement_id="qa_row_agent_2"), persona=qa_persona)
    actor_key = first.result["actor_key"]

    assert first.result["actor"] == office_actor_wire_row(
        OfficeStore().get_actor(WORKSPACE, actor_key)
    )
    assert first.result["actor"]["revision"] == 1
    assert first.result["actor"]["items"][0]["position"] == [3.5, -1.25]
    assert first.result["actor"]["persona_instance_id"] == first.result["persona_instance_id"]

    # A move on the same key: the ack's revision has to follow the store's.
    OfficeStore().upsert_actor(
        WORKSPACE,
        {
            "persona_id": "qa",
            "persona_instance_id": first.result["persona_instance_id"],
            "items": [
                {
                    "item_id": first.result["persona_instance_id"],
                    "persona_id": "qa",
                    "kind": "agent",
                    "position": [9.0, 9.0],
                }
            ],
        },
    )
    assert OfficeStore().get_actor(WORKSPACE, actor_key).revision == 2


def test_an_idempotent_replay_re_reads_the_actor_instead_of_echoing_the_receipt(
    qa_persona, isolate_agent_runtime_root
):
    """A replay reports where the agent IS, not where it was first put.

    RED-FIRST against the arm this replaces. Until now the ``done`` arm returned
    ``record.result`` verbatim, so this test's ``moved`` assertions FAIL on that
    code: the receipt was written at the first create and the actor has been
    dragged since.

    WHY IT MATTERS RATHER THAN BEING TIDY. Plan S7 makes the launcher ADOPT the
    ack's actor — key, position and revision — into its scene and its
    ``expect_revision`` bookkeeping. A replay that hands back the revision the
    row had at first write makes the client's very next guarded write refuse
    ``stale_revision``, and hands back a position that snaps the agent to where
    it used to be. The office actor is mutable by drag, by realm pull and by
    conflict resolution, so "the receipt is current" is false the moment anyone
    touches the level.

    KILLING MUTATION: return ``record.result`` verbatim from the ``STATE_DONE``
    arm and the three ``moved`` assertions red.

    ANTI-VACUITY. The move is made through the REAL store write
    (``upsert_actor``), so the revision genuinely advances and the position
    genuinely differs from the recorded one — a replay that happened to
    recompute the same slot cannot pass by coincidence. And "no second write
    happened" is asserted on the RECEIPT FILE and on the store's own revision,
    NOT on the reply's revision: that field is exactly what this change stops
    freezing, so leaning on it would be asserting the bug.
    """

    from agent_runtime.office import OfficeStore

    _seed_workspace()
    first = perform_agent_create(
        _no_position(idempotency_key="replay-1", placement_id="qa_replay_agent_2"),
        persona=qa_persona,
    )
    actor_key = first.result["actor_key"]
    assert first.result["actor_fresh"] is True
    receipt_before = _reservation_record("replay-1")

    # The agent is dragged somewhere else, the way an operator moves one.
    stored = OfficeStore().get_actor(WORKSPACE, actor_key)
    payload = {
        "actor_key": actor_key,
        "persona_id": stored.persona_id,
        "persona_instance_id": stored.persona_instance_id,
        "items": [
            {
                "item_id": item.item_id,
                "kind": item.kind,
                "position": [41.0, -17.0],
                "folder": item.folder,
                "display_name": item.display_name,
            }
            for item in stored.items
        ],
    }
    moved_actor = OfficeStore().upsert_actor(WORKSPACE, payload, updated_by="operator")
    assert moved_actor.revision > stored.revision

    again = perform_agent_create(
        _no_position(idempotency_key="replay-1", placement_id="qa_replay_agent_2"),
        persona=qa_persona,
    )

    assert again.result["idempotent_replay"] is True
    # The three keys a client adopts, all as the row is NOW.
    assert again.result["position"] == [41.0, -17.0]
    assert again.result["position"] != first.result["position"]
    assert again.result["revision"] == moved_actor.revision
    assert again.result["actor"]["revision"] == moved_actor.revision
    assert again.result["actor_fresh"] is True

    # IDENTITY is the recorded decision and is NOT re-derived.
    assert again.result["persona_instance_id"] == first.result["persona_instance_id"]
    assert again.result["placement_id"] == first.result["placement_id"]
    assert (
        again.result["default_chat_session_id"]
        == first.result["default_chat_session_id"]
    )

    # The witness that the replay wrote nothing — the receipt, and the store's
    # own revision, neither of which the reply can fabricate.
    assert _reservation_record("replay-1") == receipt_before
    assert OfficeStore().get_actor(WORKSPACE, actor_key).revision == moved_actor.revision


def test_a_replay_whose_actor_is_gone_says_so_instead_of_inventing_one(
    qa_persona, isolate_agent_runtime_root
):
    """``actor_fresh: false``, and the recorded row returned UNCHANGED.

    The other half of the re-read, and the half that keeps it honest: an actor
    that has been archived since the create cannot be re-read, and the two wrong
    answers are (a) fabricate a row and (b) raise, stranding a client that only
    wanted its recorded ack back. The reply degrades to "here is what was
    recorded, and it may be stale", which is a thing a client can act on.

    KILLING MUTATION: stamp ``actor_fresh: True`` unconditionally and this reds.
    """

    from agent_runtime.office import OfficeStore

    _seed_workspace()
    first = perform_agent_create(
        _no_position(idempotency_key="replay-gone", placement_id="qa_replay_gone_agent_2"),
        persona=qa_persona,
    )
    actor_key = first.result["actor_key"]
    OfficeStore().remove_actor(WORKSPACE, actor_key, updated_by="operator")

    again = perform_agent_create(
        _no_position(idempotency_key="replay-gone", placement_id="qa_replay_gone_agent_2"),
        persona=qa_persona,
    )

    assert again.result["idempotent_replay"] is True
    assert again.result["actor_fresh"] is False
    # Unchanged, not invented.
    assert again.result["actor"] == first.result["actor"]
    assert again.result["position"] == first.result["position"]
    assert again.result["revision"] == first.result["revision"]


# ── a copy is named distinctly by the server (runtime row, launcher MC ruling 2026-10-15) ──


def test_extra_seats_are_numbered_with_a_dot_across_every_workspace(qa_persona):
    """A PLACE with no ``display_name`` is numbered against the agent's OTHER
    placed instances in EVERY workspace (owner 2026-11-19: "Per agent,
    everywhere"; row ``RT-EXTRA-AGENT-INSTANCES-ARE-NUMBERED-WITH-A-DOT``) — a
    seat label, never a new agent's name (a nameless create is refused, review
    w1118a.41 D8). The first place is the positive control: the plain name. The
    third lands in a second workspace and still counts the first two; a replay
    of the second's key and a re-place of its placement id mint no number."""

    from agent_runtime.agent_lifecycle import perform_agent_place
    from tests.serve_authority import authorized_verb
    perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")

    _seed_workspace()
    _seed_workspace("ws-qa-other")
    seat = {"display_name": None}
    first = perform_agent_place(_params(placement_id="qa_service_agent_11", idempotency_key="copy-1", **seat))
    second = perform_agent_place(_params(placement_id="qa_service_agent_12", idempotency_key="copy-2",
                                         position=[6.0, 1.0], **seat))
    third = perform_agent_place(_params(placement_id="qa_service_agent_13", idempotency_key="copy-3",
                                        workspace_id="ws-qa-other", position=[9.0, 1.0], **seat))
    replay = perform_agent_place(_params(placement_id="qa_service_agent_12", idempotency_key="copy-2",
                                         position=[6.0, 1.0], **seat))
    replaced = perform_agent_place(_params(placement_id="qa_service_agent_12", idempotency_key="copy-2b",
                                           position=[6.0, 1.0], **seat))

    assert first.result["display_name"] == "QA Agent"
    assert second.result["display_name"] == "QA Agent · 2"
    assert third.result["display_name"] == "QA Agent · 3"
    assert replay.result["display_name"] == "QA Agent · 2"
    assert replaced.refusal.data["reason"] == "placement_conflict"
    here = {actor.items[0].display_name for actor in _actors().values()}
    there = {actor.items[0].display_name for actor in _actors("ws-qa-other").values()}
    assert (here, there) == ({"QA Agent", "QA Agent · 2"}, {"QA Agent · 3"})


def test_a_sent_display_name_still_wins(qa_persona):
    _seed_workspace()
    perform_agent_create(_params(placement_id="qa_service_agent_11", idempotency_key="named-1"))
    named = perform_agent_create(_params(placement_id="qa_service_agent_12", idempotency_key="named-2",
                                         position=[6.0, 1.0], display_name="Scout"))
    assert named.result["display_name"] == "Scout"


def test_the_instance_numbering_rule():
    from agent_runtime.agents import numbered_instance_name

    assert numbered_instance_name("Neko", []) == "Neko"
    assert numbered_instance_name("Neko", ["neko"]) == "Neko · 2"
    assert numbered_instance_name("Neko", ["Neko", "Neko · 2"]) == "Neko · 3"
    # a retry that hands back a numbered name never doubles the suffix
    assert numbered_instance_name("Neko · 2", ["Neko", "Neko · 2"]) == "Neko · 3"
    # the first number no instance wears; a seat placed before the dot still counts
    assert numbered_instance_name("Neko", ["Neko", "Neko · 3"]) == "Neko · 2"
    assert numbered_instance_name("Neko", ["Neko", "Neko (2)"]) == "Neko · 3"
    # another agent's numbered seat is not this agent's
    assert numbered_instance_name("Neko", ["Neko Lead · 2", "Nekomata"]) == "Neko"


def test_a_new_agent_copies_portable_settings_into_its_own_profile(qa_persona):
    from hermes_cli.profiles import get_profile_dir

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import AgentStore

    _seed_workspace()
    source = get_profile_dir("source-agent")
    (source / "memories").mkdir(parents=True)
    (source / "config.yaml").write_text("model:\n  default: example-model\n  provider: openai\n", encoding="utf-8")
    (source / ".env").write_text("OPENAI_API_KEY=test-key-kept-at-source\n", encoding="utf-8")
    (source / "SOUL.md").write_text("An original soul.", encoding="utf-8")
    (source / "memories" / "MEMORY.md").write_text("Private history.", encoding="utf-8")
    qa_persona.hermes_profile = "source-agent"
    qa_persona.skills = ["local/example-skill"]
    qa_persona.repo_scope = "/machine/only"
    AgentStore().save(qa_persona)

    first = perform_agent_create(_params(idempotency_key="first-independent")).result
    second = perform_agent_create(_params(idempotency_key="second-independent")).result
    retry = perform_agent_create(_params(idempotency_key="first-independent")).result

    assert len({qa_persona.id, first["persona_id"], second["persona_id"]}) == 3
    assert len({qa_persona.hermes_profile, first["profile_id"], second["profile_id"]}) == 3
    assert (retry["persona_id"], retry["profile_id"]) == (first["persona_id"], first["profile_id"])
    assert retry["idempotent_replay"]
    instance = PersonaInstanceStore().get(first["persona_instance_id"])
    assert instance.persona_id == first["persona_id"]
    persona = AgentStore().get(instance.persona_id)
    assert persona.hermes_profile == first["profile_id"]
    assert persona.skills == ["local/example-skill"]
    assert persona.repo_scope is None
    observed = _ensure_hidden_copies(PersonaInstanceStore(), [persona])
    assert [row.id for row in observed if row.persona_id == persona.id] == [instance.id]
    home = get_profile_dir(first["profile_id"])
    assert (home / "SOUL.md").read_text() == "An original soul."
    assert "example-model" in (home / "config.yaml").read_text()
    assert "test-key-kept-at-source" not in (home / ".env").read_text()
    assert not (home / "memories" / "MEMORY.md").exists()
    (home / "SOUL.md").write_text("Independent soul.", encoding="utf-8")
    assert (source / "SOUL.md").read_text() == "An original soul."


def _ensure_hidden_copies(store, personas, **_):
    from agent_runtime.agents import is_independent_agent_persona, is_runtime_persona

    for persona in personas:
        if is_runtime_persona(persona) and not is_independent_agent_persona(persona):
            mint_hidden_copy(persona, store=store)
    return store.list_all()
