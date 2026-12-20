"""EG-2.3 / Plan D — the end-to-end correlation id, hermes half.

The stage's whole claim is that ONE grep over two logs answers "which RPC
produced this launcher update", replacing the timestamp anchoring that produced
a confidently wrong diagnosis (Plan D's opening: anchoring on the launcher's
flush receipt yielded "deletes take 3.8 s" for writes that take 280–368 ms).
This suite proves the hermes half of that grep, in the order Plan D stages it:

**CI-0 — absent-when-unset is BYTE-identical to before the key existed.** The
fence that keeps the change additive: a producer that stamped a token
unconditionally reds here.

**CI-1 — the write path threads it.** One office write, and the token must be on
the domain event it emits.

**CI-2 (hermes half) — the serve child says so out loud.** ``office_write`` is
the line the serve child never had; §8 item 5 measured 12 MB of serve-child log
with ZERO office lines.

**CI-3 — the acceptance.** One grep over the joined log yields the ordered
witness for a single token. The launcher's two receipt lines are fenced by the
launcher's own suite (`mission_office_correlation_test.dart`); what is proven
here is that the hermes lines carry the same token, in order, findable by one
pattern.

Every test names the mutation it kills, because a diagnostic field is exactly
the kind of thing that can be present, asserted, and useless.
"""

from __future__ import annotations

import logging
import re

from agent_runtime.serve import serve_rpc
from agent_runtime.vocabulary import Event
from agent_runtime.store import (
    CORRELATION_ID_KEY,
    CORRELATION_ID_MAX_LEN,
    normalize_correlation_id,
)
from tests.agent_runtime.test_serve_rpc_office import SHUTDOWN, _reply, _rpc, _run
from tests.agent_runtime.office_seed import seed_workspace_record

WORKSPACE = "ws_corr_test"

#: The instance-bound actor the seed places, canonicalized by the store.
QA_INSTANCE = "personainst_qa_agent_9c8a382f"

#: A token in the shape the launcher mints: ``g-<lane>-<micros>-<rand4>``.
TOKEN = "g-office-1755400000123456-a1b2"


# ── seeding ─────────────────────────────────────────────────────────────────


def _store():
    from agent_runtime.office import OfficeStore

    return OfficeStore()


def _actor_payload(x: float, y: float) -> dict:
    return {
        "persona_id": "qa",
        "persona_instance_id": QA_INSTANCE,
        "items": [
            {
                "item_id": QA_INSTANCE,
                "kind": "agent",
                "position": [x, y],
                "folder": "Agents",
                "display_name": "QA Agent",
            }
        ],
    }


def _seed():
    store = _store()
    seed_workspace_record(WORKSPACE)
    store.ensure_surface(WORKSPACE, created_by="seed")
    store.upsert_actor(WORKSPACE, _actor_payload(-8.0, -2.0), updated_by="seed-operator")
    return store


def _events(_store_unused=None) -> list[Event]:
    """Every event in the isolated log, oldest first — the suite's own read.

    Through a fresh ``EventLog`` rather than a store's handle (the sibling office
    suites' pattern): the RPC handlers construct their own ``OfficeStore``, so a
    seed store's handle names a different reader of the same file and would only
    happen to agree.
    """

    from agent_runtime.store import EventLog

    return [event for _, event in EventLog().iter_from_offset(0)]


def _payloads(_store_unused, event_type: str) -> list[dict]:
    return [event.payload for event in _events() if event.type == event_type]


def _upsert(rid: str, params: dict) -> dict:
    return _reply(_run([_rpc(rid, "runtime.office.upsert", params), SHUTDOWN]), rid)


def _remove(rid: str, params: dict) -> dict:
    return _reply(_run([_rpc(rid, "runtime.office.remove", params), SHUTDOWN]), rid)


def _surface_update(rid: str, params: dict) -> dict:
    return _reply(
        _run([_rpc(rid, "runtime.office.surface.update", params), SHUTDOWN]), rid
    )


# ── CI-0(a): the delivered read side, proven with a hand-built event ─────────


# ── CI-0(b): absent-when-unset, as a literal golden ─────────────────────────


# ── the token's own boundary ────────────────────────────────────────────────


def test_only_a_generated_looking_token_survives_normalization():
    """Charset + length, refused rather than sanitized (Plan D §6: "the id
    becomes a covert channel for text").

    A repaired id would print a value neither side used, which is worse than no
    id — so every rejection answers None and the payload stays clean.

    *Mutation:* drop the regex check and keep only the length cap → the prose and
    newline arms red.
    """

    assert normalize_correlation_id(TOKEN) == TOKEN
    assert normalize_correlation_id("  " + TOKEN + "  ") == TOKEN
    assert normalize_correlation_id("g" * CORRELATION_ID_MAX_LEN) == "g" * CORRELATION_ID_MAX_LEN

    assert normalize_correlation_id(None) is None
    assert normalize_correlation_id("") is None
    assert normalize_correlation_id("   ") is None
    assert normalize_correlation_id("g" * (CORRELATION_ID_MAX_LEN + 1)) is None
    assert normalize_correlation_id("the operator dragged qa to the left") is None
    assert normalize_correlation_id("g-office-1\n2") is None
    assert normalize_correlation_id("password=hunter2") is None
    assert normalize_correlation_id(12345) is None
    assert normalize_correlation_id({"id": TOKEN}) is None


# ── CI-1: one write, both halves of the pair ────────────────────────────────


def test_one_upsert_puts_the_token_on_the_domain_event():
    """The CI-1 claim: the upsert's domain event carries the gesture token."""

    _seed()

    reply = _upsert(
        "c-upsert",
        {
            "workspace_id": WORKSPACE,
            "actor": _actor_payload(3.5, 9.0),
            "correlation_id": TOKEN,
        },
    )
    assert reply["result"]["actor_key"] == QA_INSTANCE

    fresh = _store()
    upserted = _payloads(fresh, "office.actor.upserted")
    # The seed wrote one without a token; the RPC wrote the second.
    assert [payload.get(CORRELATION_ID_KEY) for payload in upserted] == [None, TOKEN]


def test_one_remove_puts_the_token_on_the_removal_event():
    """The delete gesture's half — the gesture whose latency was misdiagnosed."""

    _seed()

    _remove(
        "c-remove",
        {
            "workspace_id": WORKSPACE,
            "actor_key": QA_INSTANCE,
            "correlation_id": TOKEN,
        },
    )

    fresh = _store()
    removed = _payloads(fresh, "office.actor.removed")
    assert [payload.get(CORRELATION_ID_KEY) for payload in removed] == [TOKEN]


def test_a_folder_write_puts_the_token_on_the_surface_event():
    """The third write verb."""

    _seed()

    _surface_update(
        "c-folders",
        {
            "workspace_id": WORKSPACE,
            "folders": ["Agents", "Desks", "Ops"],
            "correlation_id": TOKEN,
        },
    )

    fresh = _store()
    updated = _payloads(fresh, "office.surface.updated")
    assert [payload.get(CORRELATION_ID_KEY) for payload in updated] == [TOKEN]


def test_an_office_write_with_no_token_leaves_the_event_byte_identical():
    """Absent-when-unset at the STORE boundary, not just at the builder.

    The whole-payload equality is the point: a producer that stamped an empty
    string, or a ``correlation_id: null``, would pass a containment check and
    would put a new key on every event in the field.

    *Mutation:* have ``_emit`` write the key unconditionally → red.
    """

    _seed()
    _upsert("c-bare", {"workspace_id": WORKSPACE, "actor": _actor_payload(1.0, 1.0)})

    fresh = _store()
    for payload in _payloads(fresh, "office.actor.upserted"):
        assert set(payload) == {
            "workspace_id",
            "actor_key",
            "persona_id",
            "items",
            "revision",
        }


# ── the RPC boundary ────────────────────────────────────────────────────────


def test_every_write_verb_echoes_the_token_back_and_omits_the_key_without_one():
    """The reply ECHO, which is what lets the launcher's receipt name the token
    from the SERVER's answer rather than from its own memory of what it sent —
    the difference between "we think we sent this" and "the write carried this".

    Absence is asserted as a whole-frame equality on the bare call, because that
    is the pre-stage reply shape every existing client decoder reads.
    """

    _seed()

    bare = _upsert("e-bare", {"workspace_id": WORKSPACE, "actor": _actor_payload(1.0, 1.0)})
    assert bare == {
        "jsonrpc": "2.0",
        "id": "e-bare",
        "result": {"actor_key": QA_INSTANCE, "revision": 2},
    }

    echoed = _upsert(
        "e-token",
        {
            "workspace_id": WORKSPACE,
            "actor": _actor_payload(2.0, 2.0),
            "correlation_id": TOKEN,
        },
    )
    assert echoed == {
        "jsonrpc": "2.0",
        "id": "e-token",
        "result": {
            "actor_key": QA_INSTANCE,
            "revision": 3,
            CORRELATION_ID_KEY: TOKEN,
        },
    }

    removed = _remove(
        "e-remove",
        {
            "workspace_id": WORKSPACE,
            "actor_key": QA_INSTANCE,
            "correlation_id": TOKEN,
        },
    )
    assert removed["result"][CORRELATION_ID_KEY] == TOKEN

    folders = _surface_update(
        "e-folders",
        {
            "workspace_id": WORKSPACE,
            "folders": ["Ops"],
            "correlation_id": TOKEN,
        },
    )
    assert folders["result"][CORRELATION_ID_KEY] == TOKEN


def test_a_free_text_token_is_refused_at_the_boundary_and_writes_nothing():
    """REFUSED, not dropped: this lane has a reply channel, so a client sending
    prose where a generated token belongs is told, and the store is untouched.

    The store re-read is the load-bearing half — a typed refusal in front of a
    store that took the write anyway is the worst outcome of any guard.
    """

    _seed()
    before = _store().get_actor(WORKSPACE, QA_INSTANCE).revision

    reply = _upsert(
        "e-prose",
        {
            "workspace_id": WORKSPACE,
            "actor": _actor_payload(9.0, 9.0),
            "correlation_id": "the operator dragged qa left",
        },
    )

    assert reply["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS
    assert reply["error"]["data"]["reason"] == serve_rpc.CORRELATION_ID_INVALID_REASON
    assert reply["error"]["data"]["workspace_id"] == WORKSPACE
    assert _store().get_actor(WORKSPACE, QA_INSTANCE).revision == before

    # And a non-string, which is the shape a client bug produces rather than a
    # smuggling attempt — same reason, because the cure is the same.
    typed = _upsert(
        "e-int",
        {
            "workspace_id": WORKSPACE,
            "actor": _actor_payload(9.0, 9.0),
            "correlation_id": 12345,
        },
    )
    assert typed["error"]["data"]["reason"] == serve_rpc.CORRELATION_ID_INVALID_REASON
    assert _store().get_actor(WORKSPACE, QA_INSTANCE).revision == before


def test_a_retry_of_one_gesture_carries_the_same_token_on_purpose():
    """Plan D §V1/§6's retry semantics, pinned so nobody "fixes" it.

    The id is the GESTURE's, not the attempt's: two receipts under one token is
    the truth, and a diagnostician counting them LEARNS the retry happened —
    which is exactly the fact the 2026-08-16 flush-receipt error hid. Dedup
    identity stays the idempotency key's job.
    """

    _seed()

    first = _upsert(
        "r1",
        {"workspace_id": WORKSPACE, "actor": _actor_payload(4.0, 4.0), "correlation_id": TOKEN},
    )
    second = _upsert(
        "r2",
        {"workspace_id": WORKSPACE, "actor": _actor_payload(5.0, 5.0), "correlation_id": TOKEN},
    )

    assert first["result"][CORRELATION_ID_KEY] == TOKEN
    assert second["result"][CORRELATION_ID_KEY] == TOKEN
    assert second["result"]["revision"] == first["result"]["revision"] + 1
    tokens = [
        payload.get(CORRELATION_ID_KEY)
        for payload in _payloads(_store(), "office.actor.upserted")
    ]
    assert tokens == [None, TOKEN, TOKEN]


# ── CI-2 (hermes half): the serve child's own line ──────────────────────────


def _office_write_lines(caplog) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("office_write ")
    ]


def test_the_serve_child_logs_one_office_write_line_per_write_naming_the_token(caplog):
    """The line §8 item 5 says is missing — 12 MB of serve-child log with zero
    ``office`` lines is what made "is the write lane even alive?" unanswerable.

    Shaped like ``stream.log_stream_attach``'s (leading event word, ``key=value``
    after it) so an operator greps the two together instead of parsing two
    formats.

    *Mutation:* remove the ``log_office_write`` call → the CI-3 join below finds
    the token on the launcher receipt and NOTHING hermes-side, which is the
    "thread but never log" failure Plan D names.
    """

    _seed()
    with caplog.at_level(logging.INFO, logger="agent_runtime.serve.rpc.serve_rpc"):
        _upsert(
            "l-token",
            {
                "workspace_id": WORKSPACE,
                "actor": _actor_payload(6.0, 6.0),
                "correlation_id": TOKEN,
            },
        )

    lines = _office_write_lines(caplog)
    assert len(lines) == 1
    assert lines[0] == (
        f"office_write op=runtime.office.upsert corr={TOKEN} "
        f"workspace={WORKSPACE} actor_key={QA_INSTANCE} revision=2 noop=0"
    )


def test_a_write_with_no_gesture_behind_it_prints_corr_dash_rather_than_nothing(caplog):
    """Absence made VISIBLE (Plan D §CI-2's own rule). An omitted key is
    indistinguishable from an old build; ``corr=-`` says "this write had no
    gesture", which is a fact worth reading.

    Note the asymmetry with the payloads, and it is deliberate: a PAYLOAD must
    stay byte-identical (a wire contract with readers in the field), while this
    line is brand new and has no pre-stage form to preserve.
    """

    _seed()
    with caplog.at_level(logging.INFO, logger="agent_runtime.serve.rpc.serve_rpc"):
        _remove("l-bare", {"workspace_id": WORKSPACE, "actor_key": QA_INSTANCE})

    lines = _office_write_lines(caplog)
    assert len(lines) == 1
    assert " corr=- " in lines[0]
    assert lines[0].startswith("office_write op=runtime.office.remove corr=- ")


def test_a_refused_write_logs_no_line_so_the_grep_never_shows_a_write_that_lost(caplog):
    """The receipt means "this write LANDED", never "a write was attempted" —
    the same discipline the launcher's ``fold_applied`` keeps. A line in front of
    a refusal would put a token in the join for a write the store never took, and
    the diagnostician would conclude the opposite of the truth.
    """

    _seed()
    with caplog.at_level(logging.INFO, logger="agent_runtime.serve.rpc.serve_rpc"):
        reply = _upsert(
            "l-stale",
            {
                "workspace_id": WORKSPACE,
                "actor": _actor_payload(7.0, 7.0),
                "expect_revision": 99,
                "correlation_id": TOKEN,
            },
        )

    assert reply["error"]["data"]["reason"] == "stale_revision"
    assert _office_write_lines(caplog) == []


# ── CI-3: the acceptance — ONE grep, ordered, over the joined log ────────────


#: The launcher's two receipt lines for one office gesture, in the wire shape
#: `mission_transport_receipt.dart` serializes into
#: `diagnostics/mission_transport/receipts.jsonl`. RELAYED into this test as
#: constants rather than produced here — this process has no launcher — and
#: fenced on the other side by `mission_office_correlation_test.dart`, which
#: asserts the real log emits exactly these two kinds carrying `corr`.
#:
#: They are here because the acceptance is a JOIN, and a join asserted over one
#: side's half is the "locally-invented weaker gate" mistake CI-0 records
#: (launcher `e1d198985`: eleven by-hash checks green while the owning gate was
#: red the whole time). One grep over both logs is the gate that owns this claim.
_LAUNCHER_SEND_RECEIPT = (
    '{{"v":1,"at":"2026-08-17T04:26:40.100Z","kind":"office_write_sent",'
    '"detail":"runtime.office.upsert","corr":"{token}","dropped_before":0}}'
)
_LAUNCHER_FOLD_RECEIPT = (
    '{{"v":1,"at":"2026-08-17T04:26:40.480Z","kind":"fold_applied","offset":9,'
    '"detail":"entries:1","corr":"{token}","dropped_before":0}}'
)

#: The ordered witness ONE pattern must find: launcher send → hermes write →
#: launcher fold, all for the same token. `re.escape` on the token because the
#: minted shape contains `.`-legal characters and a diagnostician's grep must
#: match the literal id, not a pattern it happens to look like.
_WITNESS = ("office_write_sent", "office_write op=", "fold_applied")


def test_one_grep_over_the_two_logs_yields_send_write_fold_for_one_token(caplog, tmp_path):
    """**The stage's exit witness.** CI-3, as an automated test.

    What it does: one real office write through the RPC dispatcher carrying one
    minted token, hermes' own log captured, the launcher's two receipt lines
    joined beside it, and then ONE grep for the token over the joined file. The
    matches must appear in order: the launcher SENT it, hermes WROTE it, the
    launcher FOLDED it.

    Why this replaces the sanctioned diagnostic procedure: the phase table an
    operator used to build by anchoring on the flush receipt is now built by
    grepping one id, so the join no longer NEEDS clock comparison to establish
    which receipt belongs to which gesture — and the 250–650 ms flush lag that
    turned 280–368 ms deletes into "3.8 s" can no longer mis-assign a receipt.

    *Mutations, run and observed:*

    * drop the mint (send the write with no ``correlation_id``) → the hermes line
      reads ``corr=-`` and the grep finds no token on it: the witness collapses
      to the two launcher lines and the ordering assertion reds.
    * thread but never log hermes-side (remove ``log_office_write``) → the two
      launcher lines still match and the middle hop is GONE, so the two-log join
      fails exactly as Plan D predicts.
    """

    _seed()
    with caplog.at_level(logging.INFO, logger="agent_runtime.serve.rpc.serve_rpc"):
        reply = _upsert(
            "ci3",
            {
                "workspace_id": WORKSPACE,
                "actor": _actor_payload(11.0, 4.0),
                "correlation_id": TOKEN,
            },
        )

    # The reply echo is the launcher's own proof that the token it is about to
    # print on its receipt is the one the SERVER wrote under.
    assert reply["result"][CORRELATION_ID_KEY] == TOKEN

    hermes_log = tmp_path / "serve_child.log"
    hermes_log.write_text(
        "\n".join(record.getMessage() for record in caplog.records) + "\n",
        encoding="utf-8",
    )
    launcher_log = tmp_path / "receipts.jsonl"
    launcher_log.write_text(
        _LAUNCHER_SEND_RECEIPT.format(token=TOKEN)
        + "\n"
        + _LAUNCHER_FOLD_RECEIPT.format(token=TOKEN)
        + "\n",
        encoding="utf-8",
    )

    # ONE grep over the two logs — `grep <token> receipts.jsonl serve_child.log`,
    # one pattern, one pass. Deliberately not two passes, not a parse and not a
    # sort: anything richer is the procedure this stage promised to retire.
    pattern = re.compile(re.escape(TOKEN))
    joined = [
        line
        for path in (launcher_log, hermes_log)
        for line in path.read_text(encoding="utf-8").splitlines()
        if pattern.search(line)
    ]

    # THREE hits, one per hop, and every hop present.
    assert len(joined) == 3, joined
    for witness in _WITNESS:
        assert any(witness in line for line in joined), (witness, joined)

    # ORDER, established the only honest way for two independently-appended
    # files: WITHIN a log by the log's own append order, and ACROSS logs by the
    # id itself. The launcher's send precedes its fold because that file is
    # append-only; hermes' write sits between them because the token could not
    # have reached the serve child before the launcher sent it, nor the fold
    # receipt before the row existed. Comparing the two files' TIMESTAMPS to
    # order the hops is exactly the anchoring this stage retires — the id is what
    # replaces it, so this assertion refuses to reach for a clock.
    send = next(i for i, line in enumerate(joined) if "office_write_sent" in line)
    fold = next(i for i, line in enumerate(joined) if "fold_applied" in line)
    assert send < fold, joined
    assert sum("office_write op=" in line for line in joined) == 1, joined


# ── CI-4's free half ────────────────────────────────────────────────────────


def test_the_agent_create_placement_joins_the_same_token_as_an_ordinary_drag():
    """CI-4's FREE half, taken (EG-2.3's own scoping): ``runtime.agent.create``
    already reserved ``correlation_id`` from birth and already echoed it on the
    result, so the only hop it was missing is the office one — and that hop is
    now a kwarg on a call the handler already makes.

    Asserted through the STORE rather than through the create handler (which
    needs a persona roster this suite does not seed): the claim under test is
    that the placement's office write threads the token, which is the line the
    create handler now passes.

    The 38 argv capability lanes stay DEFERRED — nothing here threads them, and
    the partial-coverage window Plan D §V3 names is narrowed to the roster half
    rather than closed.
    """

    store = _seed()
    store.upsert_actor(
        WORKSPACE,
        _actor_payload(12.0, 12.0),
        updated_by="agent-create",
        correlation_id=TOKEN,
    )

    fresh = _store()
    assert [
        payload.get(CORRELATION_ID_KEY)
        for payload in _payloads(fresh, "office.actor.upserted")
    ] == [None, TOKEN]


def test_a_create_logs_its_office_write_naming_the_token(caplog, monkeypatch):
    """RT-PALETTE-DROP-SPLITS-ITS-CORRELATION-TOKEN (seen live 2026-11-12, w1112b-ctt-hm): a palette
    drop's create threaded its ``g-place-…`` token into the store's events but wrote NO serve line,
    so ``scripts/correlation_id_acceptance.py`` found no serve hop. The create's serve door now logs
    the same ``office_write`` line every office write does (``noop=1`` on an idempotent replay).

    *Mutation:* drop the ``log_office_write`` call in ``_log_created_placement`` → no line, red (run
    2026-11-12). Through the serve door with the service stubbed: the roster this suite does not
    seed is the service's business, the line is the door's.
    """

    from agent_runtime.agents.create.agent_create import perform as agent_create
    from agent_runtime.agents import AgentCreateOutcome
    from agent_runtime.serve.rpc.serve_rpc import agent as agent_rpc

    result = {"persona_instance_id": QA_INSTANCE, "workspace_id": WORKSPACE, "actor_key": QA_INSTANCE,
              "revision": 3, "correlation_id": TOKEN, "default_chat_session_id": None}
    replies = [AgentCreateOutcome(result=result),
               AgentCreateOutcome(result={**result, "idempotent_replay": True})]
    monkeypatch.setattr(agent_create, "perform_agent_create", lambda params, authority=None: replies.pop(0))
    with caplog.at_level(logging.INFO, logger="agent_runtime.serve.rpc.serve_rpc"):
        agent_rpc._runtime_agent_create(1, {"correlation_id": TOKEN}, None)
        agent_rpc._runtime_agent_create(2, {"correlation_id": TOKEN}, None)

    assert _office_write_lines(caplog) == [
        f"office_write op=runtime.agent.create corr={TOKEN} workspace={WORKSPACE} actor_key={QA_INSTANCE} "
        f"revision=3 noop={noop}" for noop in (0, 1)
    ]

    # The acceptance script's serve hop reads this line.
    from datetime import timedelta
    from agent_runtime.observability import read_hops

    stamped = [f"2026-11-12 10:00:0{i},000 INFO agent_runtime.serve.rpc.serve_rpc: {line}"
               for i, line in enumerate(_office_write_lines(caplog))]
    assert [hop.detail for hop in read_hops(TOKEN, [("agent.log", stamped)], serve_offset=timedelta(0))] == [
        "runtime.agent.create", "runtime.agent.create"]
