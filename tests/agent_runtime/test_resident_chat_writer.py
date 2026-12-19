"""Real SQLite generations through actual fork resident acquisition/retirement.

The resident actor is built on its own pinned writer (a lease of the same store generation as the turn's),
never on the turn's writer, which closes when the turn ends; the physical writer both share is the storage
layer's holder generation (``persistence.sqlite._registry``).
"""

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession
from types import SimpleNamespace
from agent_runtime.prompt_observability import chat_turn_resolvers
from unittest.mock import Mock

import pytest
from persistence.sqlite import _registry as writers
from agent_runtime.upstream_doors import session_store_holder
from agent_runtime.chats import ChatSessionWriterLease, chat_session_writer_owner
from agent_runtime.chat_turn import MissionChatDeferredFinalization
from agent_runtime.chats import default_persona_session_db
from agent_runtime.chats import runtime_registry as residents
from agent_runtime.chat_turn import OperatorTurn, operator_turn_actor
from agent_runtime.chat_turn import AgentRunRequest
from tests.agent_runtime.test_chat_session_writer import (
    assert_closed, assert_open, canonical_scope, closes, live_writers_at,
)


def owned_execution(registry, db, factory=None, *, root="root", signature="context", revision="revision", tip="tip", prewarm=False):
    request = AgentRunRequest(profile=None, root_chat_session_id=root, session_id=tip,
        persona_chat_runtime_registry=registry, persona_chat_runtime_signature=signature,
        persona_chat_native_revision=revision, prewarm_only=prewarm)
    execution = OperatorTurn(SimpleNamespace(_session_db=db), None, request)
    execution.runtime = dict(provider="custom", model="test", api_mode="chat_completions")
    # The leaf of an acquisition is the actor build (a gateway session around the constructed agent,
    # ``OperatorTurn.open_session``); the registry and writer bookkeeping above it is what is tested.
    # A factory gets the execution: the writer it builds on is ``execution.resident_writer`` (the
    # resident's pin), as ``OperatorTurn.construct_agent`` passes it.
    build = factory or (lambda execution: SimpleNamespace(db=execution.resident_writer, close=Mock()))
    execution.open_session = lambda: build(execution)
    operator_turn_actor.acquire_session(execution)
    return execution


def test_resident_serial_reuse_one_physical_writer(canonical_scope, monkeypatch):
    opens = []
    original = writers._open_holder
    def opened(path):
        holder = original(path); opens.append(holder); return holder
    monkeypatch.setattr(writers, "_open_holder", opened)
    actors = residents.PersonaChatRuntimeRegistry()
    try:
        with chat_session_writer_owner():
            first = default_persona_session_db()
            a = owned_execution(actors, first)
            first.sessions.create(NewSession(session_id="persist", source="test"))
        assert_closed(first)  # the turn's writer; the resident keeps its own
        resident = a.agent.db
        assert resident is not first
        assert_open(resident)
        with chat_session_writer_owner():
            second = default_persona_session_db()
            b = owned_execution(actors, second)
            assert b.agent is a.agent and b.agent.db is resident
            assert session_store_holder(resident) is session_store_holder(second)
            assert session_record_row(b.agent.db, "persist") is not None
        assert len(opens) == 1
        print("resident serial census: 2 turns, 1 physical writer, 1 resident owner")
    finally: actors.close()
    assert_closed(resident)
    assert live_writers_at(canonical_scope.db_path) == []


@pytest.mark.parametrize("retire", ["signature", "revision", "tip", "lru", "ttl", "evict", "close", "reset", "disable", "close-error"])
def test_all_resident_retirement_paths_release_exact_generation(canonical_scope, monkeypatch, closes, retire):
    actors = residents.initialize_persona_chat_runtime_registry(max_entries=1, ttl_seconds=1)
    clock = [1.0]
    monkeypatch.setattr(residents.time, "monotonic", lambda: clock[0])
    releases = closes
    close = Mock(side_effect=RuntimeError("close error") if retire == "close-error" else None)
    try:
        with chat_session_writer_owner():
            db = default_persona_session_db()
            first = owned_execution(actors, db, lambda execution: SimpleNamespace(db=execution.resident_writer, close=close))
        pin = first.agent.db
        assert releases == [db]  # turn reference; resident remains
        assert_open(pin)
        if retire in {"signature", "revision", "tip", "lru", "ttl"}:
            clock[0] = 3.0 if retire == "ttl" else 1.0
            changes = {"signature":"changed"} if retire == "signature" else {"revision":"changed"} if retire == "revision" else {"tip":"newtip"} if retire == "tip" else {"root":"other"} if retire == "lru" else {}
            with chat_session_writer_owner():
                current = default_persona_session_db()
                second = owned_execution(actors, current, **changes)
                assert second.agent is not first.agent
                close.assert_called_once()
                assert_closed(pin)
                assert_open(current)  # own current turn/resident unaffected
                assert_open(second.agent.db)
            actors.close()
            assert_closed(second.agent.db)
        elif retire in {"reset", "disable"}:
            residents.initialize_persona_chat_runtime_registry(enabled=retire != "disable")
        elif retire == "evict": actors.evict("root")
        else: actors.close()
        close.assert_called_once()
        assert_closed(pin)
        assert releases.count(db) == 1 and releases.count(pin) == 1
        assert live_writers_at(canonical_scope.db_path) == []
        actors.close()  # idempotent
    finally: residents.initialize_persona_chat_runtime_registry(enabled=False)


def test_generation_replacement_rebuilds_without_stealing_tail(canonical_scope, monkeypatch):
    original = writers._stat_db_file_identity
    changed = [False]
    monkeypatch.setattr(writers, "_stat_db_file_identity", lambda path: ("replacement", original(path)) if changed[0] else original(path))
    actors = residents.PersonaChatRuntimeRegistry()
    tail = MissionChatDeferredFinalization()
    try:
        with chat_session_writer_owner() as owner:
            old = default_persona_session_db()
            first = owned_execution(actors, old)
            tail.defer(lambda: old.sessions.create(NewSession(session_id="tail", source="test")))
            assert owner.transfer_to(tail, old)
        changed[0] = True
        with chat_session_writer_owner():
            new = default_persona_session_db()
            second = owned_execution(actors, new)
            assert second.agent is not first.agent and new is not old
            assert second.timing["resident_rebuild_writer_generation_changed"] == 1
            assert_closed(first.agent.db)  # the retired resident released its old-generation pin
            assert session_store_holder(second.agent.db) is session_store_holder(new)
            assert_open(old)  # transferred tail still owns old
            assert tail.run_once()
            assert_closed(old)
            assert_open(new)
    finally: tail.cancel(); actors.close()
    assert_closed(new)
    assert live_writers_at(canonical_scope.db_path) == []


def test_pin_mismatch_releases_successor_and_never_constructs(canonical_scope, monkeypatch, closes):
    actors = residents.PersonaChatRuntimeRegistry()
    with chat_session_writer_owner():
        old = default_persona_session_db()
        original = writers._stat_db_file_identity
        monkeypatch.setattr(writers, "_stat_db_file_identity", lambda path: ("changed", original(path)))
        factory = Mock()
        with pytest.raises(RuntimeError, match="generation changed"):
            owned_execution(actors, old, factory)
        factory.assert_not_called()
        assert len(closes) == 1 and closes[0] is not old  # successor released
        assert_closed(closes[0])
        assert actors._entries == {}
        assert_open(old)
    assert_closed(old)
    assert live_writers_at(canonical_scope.db_path) == []
    actors.close()


@pytest.mark.parametrize("failure", ["constructor", "publication", "entry-build"])
def test_failed_construction_or_publication_releases_pin(canonical_scope, monkeypatch, failure):
    actors = residents.PersonaChatRuntimeRegistry()
    close = Mock()
    with chat_session_writer_owner():
        db = default_persona_session_db()
        def factory(execution):
            if failure == "constructor": raise ValueError("failure")
            return SimpleNamespace(db=execution.resident_writer, close=close)
        if failure == "publication": monkeypatch.setattr(actors, "_record_transition", Mock(side_effect=ValueError("failure")))
        if failure == "entry-build": monkeypatch.setattr(residents, "now_iso_micro", Mock(side_effect=ValueError("failure")))
        with pytest.raises(ValueError): owned_execution(actors, db, factory)
        assert_open(db)
        assert actors._entries == {}
    assert_closed(db)
    assert live_writers_at(canonical_scope.db_path) == []  # the pin was released too
    if failure != "constructor": close.assert_called_once()
    actors.close()


@pytest.mark.parametrize("mode", ["warmed", "refused", "yield", "yield-after-pin", "failed", "registry-off"])
def test_prewarm_request_owner_releases_or_transfers_to_resident(canonical_scope, monkeypatch, mode):
    from agent_runtime.chat_turn import persona_chat_actor_prewarm as prewarm
    from agent_runtime.chat_turn.warmup import chat_actor_first_turn_request, chat_actor_prewarm_outcomes
    from agent_runtime.chat_turn import PrewarmYielded
    actors = residents.initialize_persona_chat_runtime_registry(enabled=mode != "registry-off")
    opened = []
    monkeypatch.setattr(prewarm, "_stand_down_outcome", lambda: None)
    def prepare(root, instance, resolvers=None):
        db = default_persona_session_db(); opened.append(db)
        if mode == "refused": raise chat_actor_first_turn_request.PrewarmRefused(chat_actor_prewarm_outcomes.OUTCOME_SKIPPED_PROFILE_UNREADY)
        def run(request):
            if mode == "yield": raise PrewarmYielded("test", "yield")
            if mode == "failed": raise ValueError("construction")
            execution = owned_execution(actors, db, root=root, prewarm=True)
            if mode == "yield-after-pin": raise PrewarmYielded("acquired", "yield")
            return execution.timing
        return SimpleNamespace(), SimpleNamespace(prewarm=run)
    monkeypatch.setattr(prewarm, "prepare_first_turn_request", prepare)
    try:
        outcome = prewarm.prewarm_chat_actor("root", resolvers=chat_turn_resolvers())
        if mode == "registry-off": assert not opened
        elif mode in {"warmed", "yield-after-pin"}:
            assert outcome == (chat_actor_prewarm_outcomes.OUTCOME_WARMED if mode == "warmed" else "yield")
            warmed = actors._entries["root"].agent.db
            assert_closed(opened[0])  # the prewarm's request writer; the resident holds its own pin
            assert_open(warmed)
            with chat_session_writer_owner():
                current = default_persona_session_db()
                turn = owned_execution(actors, current)
                assert turn.agent.db is warmed and turn.timing["resident_actor_reused"] == 1
                assert session_store_holder(warmed) is session_store_holder(current)
        else: assert_closed(opened[0])
    finally: residents.initialize_persona_chat_runtime_registry(enabled=False)
    if opened: assert_closed(opened[0])
    assert live_writers_at(canonical_scope.db_path) == []


def test_two_roots_with_different_canonical_heads_are_isolated(tmp_path):
    from tests.agent_runtime.test_chat_session_writer import scope_at
    actors = residents.PersonaChatRuntimeRegistry()
    try:
        with chat_session_writer_owner() as first:
            one = first.acquire(scope_at(tmp_path / "operator-one"))
            a = owned_execution(actors, one, root="one")
            one.sessions.create(NewSession(session_id="only-one", source="test"))
        with chat_session_writer_owner() as second:
            two = second.acquire(scope_at(tmp_path / "operator-two"))
            b = owned_execution(actors, two, root="two")
            assert two is not one and b.agent is not a.agent
            assert session_store_holder(b.agent.db) is not session_store_holder(a.agent.db)
            assert session_record_row(two, "only-one") is None
        assert_closed(one)  # the turns' writers
        assert_closed(two)
        actors.evict("one")
        assert_closed(a.agent.db)
        assert_open(b.agent.db)
    finally: actors.close()
    assert_closed(b.agent.db)


def test_registry_reset_does_not_release_inflight_turn_or_transferred_tail(canonical_scope):
    actors = residents.initialize_persona_chat_runtime_registry()
    tail = MissionChatDeferredFinalization()
    with chat_session_writer_owner() as turn:
        db = default_persona_session_db()
        owned_execution(actors, db)
        residents.initialize_persona_chat_runtime_registry(enabled=False)
        assert_open(db)  # current turn still owns its reference
        db.sessions.create(NewSession(session_id="turn-after-reset", source="test"))
        tail.defer(lambda: db.sessions.create(NewSession(session_id="tail-after-reset", source="test")))
        assert turn.transfer_to(tail, db)
    assert_open(db)
    assert tail.run_once()
    assert_closed(db)


def test_resident_refuses_unowned_writer_before_constructor(canonical_scope):
    from tests._downstream.state_db_scope import open_test_store
    actors = residents.PersonaChatRuntimeRegistry()
    db = open_test_store(db_path=canonical_scope.db_path)
    factory = Mock()
    try:
        with pytest.raises(RuntimeError, match="no request owner"):
            owned_execution(actors, db, factory)
        factory.assert_not_called()
    finally: db.close(); actors.close()


def test_actual_prewarm_runner_and_first_run_keep_constructor_writer(canonical_scope, monkeypatch):
    from agent_runtime.chat_turn import persona_chat_actor_prewarm as prewarm
    from agent_runtime.chat_turn.warmup import chat_actor_prewarm_outcomes
    from agent_runtime.chat_turn import ProfileAgentRunner
    from tests.agent_runtime.test_persona_chat_actor_prewarm import _Agent, _request
    from agent_runtime.chats import chat_session_scope as scopes
    from hermes_cli.profiles import get_profile_dir
    from tests.agent_runtime.test_chat_session_writer import scope_at
    # The chat's turn engine opens a chat only in a profile's own store, not in a bare directory: the
    # writer under test is a profile store's (not the head's, which the engine's launch scope holds).
    home = get_profile_dir("writerchat")
    home.mkdir(parents=True, exist_ok=True)
    chat = scope_at(home)
    monkeypatch.setattr(scopes, "resolve_process_chat_scope", lambda: chat)
    actors = residents.initialize_persona_chat_runtime_registry()
    agents = []
    def factory(**kwargs):
        agent = _Agent(**kwargs); agent.db = kwargs["session_db"]
        agents.append(agent); return agent
    monkeypatch.setattr("agent_runtime.chat_turn.engine.operator_turn_runtime.resolve_runtime_provider", lambda provider, model: dict(provider=provider, model=model, api_mode="chat_completions"))
    monkeypatch.setattr(prewarm, "_stand_down_outcome", lambda: None)
    def prepare(root, instance, resolvers=None):
        db = default_persona_session_db()
        return _request(prewarm_only=True, registry=actors, provider="custom"), ProfileAgentRunner(agent_factory=factory, session_db=db)
    monkeypatch.setattr(prewarm, "prepare_first_turn_request", prepare)
    try:
        assert prewarm.prewarm_chat_actor("chat_root_1", resolvers=chat_turn_resolvers()) == chat_actor_prewarm_outcomes.OUTCOME_WARMED
        assert len(agents) == 1 and agents[0].conversations == 0
        original = agents[0].db
        assert_open(original)
        physical = session_store_holder(original)
        with chat_session_writer_owner():
            current = default_persona_session_db()
            result = ProfileAgentRunner(agent_factory=factory, session_db=current).run(_request(prewarm_only=False, registry=actors, provider="custom"))
            assert result.profile_timing["resident_actor_reused"] == 1
            assert len(agents) == 1 and agents[0].db is original
            assert session_store_holder(current) is physical
            assert agents[0].conversations == 1
    finally: residents.initialize_persona_chat_runtime_registry(enabled=False)
    # Retirement released every reference the turn and the resident held. What is left is the chat
    # engine's own handle on the store it serves (the gateway keeps one per served profile store, as it
    # does for any conversation): one reference, on this very generation.
    assert_closed(original)
    generation = writers._generations.get(home.resolve() / "state.db")
    assert generation is not None and generation.db is physical and generation.refcount == 1


def test_concurrent_turn_tail_and_retirement_keep_independent_references(canonical_scope, closes):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    actors = residents.PersonaChatRuntimeRegistry()
    ready, retire, exited = threading.Event(), threading.Event(), threading.Event()
    tail = MissionChatDeferredFinalization()
    releases = closes
    concurrent = []
    def concurrent_turn(expected):
        with chat_session_writer_owner():
            current = default_persona_session_db()
            assert session_store_holder(current) is session_store_holder(expected)
            concurrent.append(current)
            ready.set()
            assert retire.wait(10)
            current.sessions.create(NewSession(session_id="concurrent", source="test"))
        exited.set()
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with chat_session_writer_owner() as first:
                db = default_persona_session_db()
                pin = owned_execution(actors, db).agent.db
                future = pool.submit(concurrent_turn, db)
                assert ready.wait(10)
                tail.defer(lambda: db.sessions.create(NewSession(session_id="tail", source="test")))
                assert first.transfer_to(tail, db)
            actors.close()  # release only resident; concurrent turn and tail remain
            assert releases == [pin] and is_open_all(db, concurrent[0])
            retire.set()
            future.result(timeout=10)
            assert exited.is_set() and releases == [pin, concurrent[0]]
            assert_open(db)
            assert tail.run_once()
            assert releases == [pin, concurrent[0], db]
            assert_closed(db)
            assert live_writers_at(canonical_scope.db_path) == []
    finally: retire.set(); tail.cancel(); actors.close()


def is_open_all(*dbs):
    for db in dbs:
        assert_open(db)
    return True


def test_interrupted_registry_close_drains_every_resident_writer(canonical_scope):
    actors = residents.PersonaChatRuntimeRegistry()
    other_close = Mock()
    with chat_session_writer_owner():
        db = default_persona_session_db()
        one = owned_execution(actors, db, lambda execution: SimpleNamespace(db=execution.resident_writer, close=Mock(side_effect=KeyboardInterrupt())), root="one")
        two = owned_execution(actors, db, lambda execution: SimpleNamespace(db=execution.resident_writer, close=other_close), root="two")
    assert_closed(db)
    with pytest.raises(KeyboardInterrupt): actors.close()
    other_close.assert_called_once()
    assert_closed(one.agent.db)
    assert_closed(two.agent.db)
    assert live_writers_at(canonical_scope.db_path) == []
    actors.close()
