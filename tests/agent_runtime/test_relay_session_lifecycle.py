"""Agent-to-agent relay session lifecycle (agent_chat_send → mission-chat).

The 2026-07-18 incident: a relay with ``session_id`` omitted minted a FRESH
random ``persona_chat_*`` session on every send (``persona_chat_session_id_for``
appends a uuid; the handler called it per send). So repeated relays never
threaded, and each send left an unpointed session the snapshot projection never
considered — the exchange was invisible in Mission Control, violating the tool's
own contract ("omit to continue the target's default chat session ... the whole
exchange is visible in Mission Control").

The live dispatch handler owns resolve-or-mint; these tests use the same
canonical id derivation while exercising the persisted session contract.

The live contract on top of that chokepoint is V3 (task-scoped dispatch,
2026-07-27): an omitted session no longer means "continue", it means "open this
task's own thread" (``agent_runtime.running_work.dispatch.dispatch_session_policy``, default
``new_per_dispatch``). Continuation is explicit — pass back the returned
``session_id``; ``new_session: false`` continues the target's CURRENT default
thread, which every fresh mint repoints, so it is not a durable pair thread.
These tests pin the 2026-07-18 chokepoint guarantees (canonical id, pointed,
projection-visible, no phantom mints) AND the V3 decisions layered on them:
fresh-per-dispatch, recorded lineage, the reported ``session_established``, and
that a send refused on its own arguments mints nothing at all.
"""

from __future__ import annotations
from agent_runtime.chats import add_instance, bind_chat, create_operator_chat

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

from agent_runtime.upstream_doors import session_store_path
from pathlib import Path

import pytest

from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance
from agent_runtime.vocabulary import canonical_chat_instance_id, persona_chat_session_id_for
from agent_runtime.chats import (
    PERSONA_CHAT_SESSION_SOURCE,
    persona_chat_history_summary,
)
from agent_runtime.agents import persona_profile_context
from agent_runtime.install_roots import PersonaProfileBinding
from agent_runtime.chats.sessions import persona_chat_durability
from agent_runtime.chats import ensure_persona_chat_session


@pytest.fixture(autouse=True)
def _persist_explicit_chat_persona_data():
    from agent_runtime.agents import AgentStore
    from tests.agent_runtime.persona_samples import sample_personas

    store = AgentStore()
    for persona in sample_personas():
        store.save(persona)


def _placed(persona_id: str) -> str:
    """The named placed instance the suite binds for *persona_id* (never the bare hidden copy)."""

    return f"personainst_{persona_id}_agent_1"


def _session_for_test(
    store: PersonaInstanceStore,
    *,
    persona_id: str,
    persona_instance_id: str | None = None,
    mint: bool = False,
) -> str:
    """Seed a chat id with the same primitives used by live dispatch.

    A bare agent names no instance since RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT, and a
    bind on the bare hidden copy is refused (``agent_not_placed``), so the suite names the placed row
    ``open_chat``/``create_operator_chat`` bind (``personainst_<persona>_agent_1``) explicitly."""
    persona_instance_id = persona_instance_id or _placed(persona_id)
    existing = None if mint else resolve_default_chat_session_id_for_instance(
        store,
        persona_id=persona_id,
        persona_instance_id=persona_instance_id,
    )
    return existing or persona_chat_session_id_for(
        canonical_chat_instance_id(persona_id, persona_instance_id)
    )


def test_omitted_session_reuses_targets_existing_default_chat_session(
    isolate_agent_runtime_root,
):
    store = PersonaInstanceStore()
    # The target already has a bound default chat session (e.g. an earlier
    # operator/clarify chat). An omitted-session relay must CONTINUE it.
    existing = create_operator_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", display_name="QA")

    first = _session_for_test(store, persona_id="qa")
    second = _session_for_test(store, persona_id="qa")

    assert first == existing.default_chat_session_id
    assert second == existing.default_chat_session_id  # repeated relays thread into ONE session


def test_omitted_session_mints_canonical_default_when_target_never_chatted(
    isolate_agent_runtime_root,
):
    store = PersonaInstanceStore()

    minted = _session_for_test(store, persona_id="qa")

    # The minted default embeds the CANONICAL instance id (personainst_qa_agent_1), not a
    # phantom personainst_qa_<hex>: prefix + single 12-hex session suffix.
    assert minted.startswith(f"persona_chat_{_placed('qa')}_")
    tail = minted[len(f"persona_chat_{_placed('qa')}_") :]
    assert len(tail) == 12 and all(ch in "0123456789abcdef" for ch in tail)
    # No phantom double-hex instance segment: everything before the session suffix is the instance.
    assert minted[: minted.rfind("_")] == f"persona_chat_{_placed('qa')}"


def test_two_relays_thread_after_the_first_creates_the_session(
    isolate_agent_runtime_root,
):
    # Mirrors the handler cycle: resolve → open_chat (binds the pointer) →
    # resolve again. The second relay must land on the SAME session the first
    # created, under the canonical instance id.
    store = PersonaInstanceStore()

    relay1 = _session_for_test(store, persona_id="qa")
    instance = bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=relay1)
    assert instance.id == _placed('qa')  # canonical, no phantom mint

    relay2 = _session_for_test(store, persona_id="qa")
    assert relay2 == relay1
    # The pointer is the canonical instance, updated through the normal write
    # path — no stray personainst_qa_<hex> row was created.
    assert {inst.id for inst in store.list_all()} == {_placed('qa')}
    assert store.get(_placed('qa')).default_chat_session_id == relay1


def test_instance_shaped_target_canonicalizes_and_does_not_mint_a_variant(
    isolate_agent_runtime_root,
):
    store = PersonaInstanceStore()
    existing = create_operator_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", display_name="QA")

    # A caller may hand an instance id (with actor-token drift) instead of a
    # persona id; it must resolve to the SAME canonical instance's session.
    from_instance = _session_for_test(
        store, persona_id="qa", persona_instance_id="personainst_qa_agent_1"
    )
    from_drift = _session_for_test(
        store, persona_id="qa", persona_instance_id="persona_personainst_qa_agent_1"
    )
    assert from_instance == existing.default_chat_session_id
    assert from_drift == existing.default_chat_session_id


def test_relay_exchange_is_visible_in_the_snapshot_projection(
    isolate_agent_runtime_root,
):
    # End-to-end proof of the contract: after the handler-equivalent steps
    # (resolve → open_chat → ensure SessionDB row → append the relayed message +
    # reply), the exchange renders as ONE persona-chat history row, and a second
    # relay threads into the SAME row rather than orphaning a new session.
    from tests._downstream.state_db_scope import open_test_store

    store = PersonaInstanceStore()
    db = open_test_store()

    def _relay(message: str, reply: str) -> str:
        session_id = _session_for_test(store, persona_id="qa")
        bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=session_id, display_name="QA")
        db.sessions.create(
            NewSession(
                session_id=session_id,
                source=PERSONA_CHAT_SESSION_SOURCE,
                model=None,
                system_prompt="Mission Control persona chat for qa",
            )
        )
        db.messages.append(session_id, NewMessage(role="user", content=message))
        db.messages.append(session_id, NewMessage(role="assistant", content=reply))
        return session_id

    first_session = _relay("From Neko: hi", "QA here — hi Neko.")
    second_session = _relay("From Neko: follow up", "QA here — ack.")
    assert first_session == second_session  # threaded, not orphaned

    rows = persona_chat_history_summary(persona_instances=store.list_all(), session_db=db)
    qa_rows = [row for row in rows if row["persona_id"] == "qa"]
    assert len(qa_rows) == 1, "the relay exchange must render as one visible chat row"
    row = qa_rows[0]
    assert row["session_id"] == first_session
    assert row["persona_instance_id"] == _placed('qa')
    texts = [message["text"] for message in row["messages"]]
    assert "From Neko: hi" in texts and "QA here — hi Neko." in texts
    assert "From Neko: follow up" in texts and "QA here — ack." in texts


# --------------------------------------------------------------------------- #
# new_session lane (mint= mode) + the read verbs' non-minting resolve          #
# --------------------------------------------------------------------------- #


def test_resolve_default_never_mints_for_a_never_chatted_target(
    isolate_agent_runtime_root,
):
    # The read verbs (agent_chat_threads / agent_chat_open) resolve WITHOUT
    # minting: a never-chatted target reports None, and no instance row is written.
    store = PersonaInstanceStore()
    assert resolve_default_chat_session_id_for_instance(store, persona_id="qa", persona_instance_id=_placed('qa')) is None
    assert PersonaInstanceStore().list_all() == [], "resolving must not create a session/row"


def test_mint_mode_forces_a_fresh_canonical_session_even_with_a_default(
    isolate_agent_runtime_root,
):
    # new_session=True routes through the SAME chokepoint with mint=True: force a
    # fresh canonical session even when a default already exists — no parallel
    # pipeline, just skip the reuse read.
    store = PersonaInstanceStore()
    existing = create_operator_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", display_name="QA")

    assert _session_for_test(store, persona_id="qa") == existing.default_chat_session_id
    fresh = _session_for_test(store, persona_id="qa", mint=True)
    assert fresh != existing.default_chat_session_id
    assert fresh.startswith(f"persona_chat_{_placed('qa')}_")
    tail = fresh[len(f"persona_chat_{_placed('qa')}_"):]
    assert len(tail) == 12 and all(ch in "0123456789abcdef" for ch in tail)


def test_new_session_mint_is_canonical_and_visible_in_the_projection(
    isolate_agent_runtime_root,
):
    # End-to-end: minting a fresh session (new_session lane) and running the
    # handler-equivalent steps repoints the canonical instance and renders as a
    # visible chat row under the canonical instance id — no orphaned session.
    from tests._downstream.state_db_scope import open_test_store

    store = PersonaInstanceStore()
    db = open_test_store()

    def _relay(message: str, reply: str, *, mint: bool) -> str:
        session_id = _session_for_test(store, persona_id="qa", mint=mint)
        bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=session_id, display_name="QA")
        db.sessions.create(
            NewSession(
                session_id=session_id,
                source=PERSONA_CHAT_SESSION_SOURCE,
                model=None,
                system_prompt="Mission Control persona chat for qa",
            )
        )
        db.messages.append(session_id, NewMessage(role="user", content=message))
        db.messages.append(session_id, NewMessage(role="assistant", content=reply))
        return session_id

    first = _relay("thread one", "ack one", mint=False)
    fresh = _relay("thread two — clean", "ack two", mint=True)
    assert fresh != first, "new_session must start a distinct thread"
    # The fresh session became the instance's default going forward.
    assert resolve_default_chat_session_id_for_instance(store, persona_id="qa", persona_instance_id=_placed('qa')) == fresh
    assert _session_for_test(store, persona_id="qa") == fresh

    rows = persona_chat_history_summary(persona_instances=store.list_all(), session_db=db)
    fresh_rows = [row for row in rows if row["session_id"] == fresh]
    assert len(fresh_rows) == 1, "the fresh thread must render as a visible chat row"
    assert fresh_rows[0]["persona_instance_id"] == _placed('qa')


# --------------------------------------------------------------------------- #
# Sibling-instance chat-session ownership (2026-07-18 channel-fold incident)   #
#                                                                             #
# Two live instances of one persona (canonical personainst_qa_agent_1 + placement      #
# personainst_qa_agent_2) folded onto ONE operator channel: the console's      #
# open-chat of the sibling bound its session onto the canonical primary's      #
# pointer, then a bare-persona relay ADOPTED that poisoned pointer, so both     #
# instances shared a session. A chat session encodes its owning instance       #
# (persona_chat_<instance>_<hex>); ownership is enforced at both chokepoints.   #
# --------------------------------------------------------------------------- #


def test_bare_persona_relay_never_adopts_a_sibling_session(
    isolate_agent_runtime_root,
):
    # THE live repro, as a fixture: a handle-targeted relay to the sibling, then
    # a bare-persona relay to the canonical primary. They must resolve to TWO
    # sessions on TWO pointers — no cross-adoption.
    store = PersonaInstanceStore()
    sibling = add_instance(store,
        persona_id="qa", placement_id="qa_agent_2", display_name="QA Agent (2)"
    )
    sibling_session = sibling.default_chat_session_id

    # SEND #1 — handle-targeted at the sibling instance.
    s1 = _session_for_test(
        store, persona_id="qa", persona_instance_id="personainst_qa_agent_2"
    )
    bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_2", session_id=s1)
    assert s1 == sibling_session

    # SEND #2 — bare persona id → the canonical primary. It must NOT adopt the
    # sibling's session; it mints the primary's own.
    s2 = _session_for_test(store, persona_id="qa")
    bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=s2)

    assert s2 != sibling_session, "bare-persona send stole the sibling's session"
    primary = store.get(_placed('qa'))
    assert primary.default_chat_session_id == s2
    assert primary.default_chat_session_id != store.get("personainst_qa_agent_2").default_chat_session_id
    assert store.get("personainst_qa_agent_2").default_chat_session_id == sibling_session


def test_open_chat_refuses_binding_a_siblings_session_onto_the_canonical(
    isolate_agent_runtime_root,
):
    # The write chokepoint every send/open flows through must refuse to bind a
    # session minted for ANOTHER instance onto this one — the exact poison write.
    store = PersonaInstanceStore()
    sibling = add_instance(store,
        persona_id="qa", placement_id="qa_agent_2", display_name="QA Agent (2)"
    )
    with pytest.raises(ValueError, match="belongs to instance"):
        bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=sibling.default_chat_session_id)
    # The canonical primary's pointer was never written.
    assert resolve_default_chat_session_id_for_instance(store, persona_id="qa", persona_instance_id=_placed('qa')) is None


# --------------------------------------------------------------------------- #
# Relay-target transcript persists to the HEAD home (2026-07-18 incident A)     #
#                                                                             #
# An in-process ``agent_chat_send`` relay runs inside the caller/target        #
# persona's profile-home override (``persona_profile_context`` diverts          #
# ``get_hermes_home()``). A bare ``open_test_store()`` there wrote the chat session   #
# row + messages into the PROFILE's ``state.db`` — invisible to Mission         #
# Control, whose projection reads the OPERATOR/head home. The runtime-root-     #
# scoped turn store + trace survived (they are not diverted by the override),   #
# so the console showed only trace thinking rows while the relayed message +    #
# reply never rendered. The persona-chat SessionDB must bind to the head home   #
# regardless of the active override.                                           #
# --------------------------------------------------------------------------- #


def _qa_profile_binding(profile_home: Path) -> PersonaProfileBinding:
    # A profile-backed relay caller/target: binding.profile_home set (so
    # persona_profile_context pushes the override) without needing a real
    # on-disk profile to exist.
    return PersonaProfileBinding(
        persona_id="qa",
        hermes_profile="qa_fake_profile",
        profile_home=profile_home,
    )


def test_persona_session_db_binds_to_head_home_under_profile_override(
    isolate_agent_runtime_root, tmp_path
):
    from hermes_constants import get_hermes_home
    from agent_runtime.install_roots import get_hermes_head_home

    head_home = get_hermes_home()  # hermetic HERMES_HOME — the projection's home
    profile_home = tmp_path / "qa_profile"
    profile_home.mkdir()

    # Top level (no override): ordinary default DB, head resolves to itself.
    assert get_hermes_head_home() == head_home
    assert session_store_path(persona_chat_durability.default_persona_session_db()) == head_home / "state.db"

    # Inside the relay's profile-home override: get_hermes_home() is diverted to
    # the profile, but the operator-visible chat DB still binds to the head home.
    with persona_profile_context(_qa_profile_binding(profile_home)):
        assert get_hermes_home() == profile_home  # the override IS active
        assert get_hermes_head_home() == head_home  # …but head is preserved
        db = persona_chat_durability.default_persona_session_db()
        assert session_store_path(db) == head_home / "state.db"
        assert session_store_path(db) != profile_home / "state.db"


def test_explicit_head_home_is_stable_across_launcher_profile_selection(
    isolate_agent_runtime_root, tmp_path, monkeypatch
):
    from agent_runtime.chats import chat_session_db_read_scope
    from agent_runtime.agents import persona_profile_context
    from hermes_constants import get_hermes_home
    from agent_runtime.install_roots import get_hermes_head_home

    shared_head = tmp_path / "profiles" / "base"
    selected_home = tmp_path / "profiles" / "alice"
    persona_home = tmp_path / "profiles" / "neko"
    for path in (shared_head, selected_home, persona_home):
        path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(selected_home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(shared_head))

    assert get_hermes_home() == selected_home
    assert get_hermes_head_home() == shared_head
    assert session_store_path(persona_chat_durability.default_persona_session_db()) == shared_head / "state.db"
    with chat_session_db_read_scope() as reader:
        assert session_store_path(reader) == shared_head / "state.db"

    with persona_profile_context(_qa_profile_binding(persona_home)):
        assert get_hermes_home() == persona_home
        assert get_hermes_head_home() == shared_head
        assert session_store_path(persona_chat_durability.default_persona_session_db()) == shared_head / "state.db"
        with chat_session_db_read_scope() as reader:
            assert session_store_path(reader) == shared_head / "state.db"


def test_head_bound_persona_override_equal_to_head_home_is_the_same_db(
    isolate_agent_runtime_root, tmp_path, monkeypatch
):
    # A persona bound to the operator's own head profile (e.g. Neko on the
    # seeded ``base`` profile) relays in-process with the override EQUAL to the
    # authoritative head home. That is the same database, not a lost head —
    # the acquire must succeed and bind to the head DB. The former
    # path-equality fail-closed check raised here and killed every relay such
    # a persona sent (live 2026-07-23: agent_chat_send →
    # chat_session_db_unavailable in ~20ms).
    from hermes_constants import get_hermes_home
    from agent_runtime.install_roots import get_hermes_head_home

    shared_head = tmp_path / "profiles" / "base"
    shared_head.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(shared_head))

    with persona_profile_context(_qa_profile_binding(shared_head)):
        assert get_hermes_home() == shared_head
        assert get_hermes_head_home() == shared_head
        db = persona_chat_durability.default_persona_session_db()
        assert session_store_path(db) == shared_head / "state.db"


def test_override_without_any_head_authority_still_fails_closed(
    isolate_agent_runtime_root, tmp_path, monkeypatch
):
    # The original 2026-07-18 incident shape: an override is active but no
    # head was recorded and no HERMES_HEAD_HOME is configured, so the "head"
    # degenerates to the override and the operator home is unknown. Writing
    # there would create a transcript invisible to Mission Control — the
    # acquire must keep failing closed.
    from hermes_constants import (
        reset_hermes_home_override,
        set_hermes_home_override,
    )

    monkeypatch.delenv("HERMES_HEAD_HOME", raising=False)
    profile_home = tmp_path / "orphan_profile"
    profile_home.mkdir()

    token = set_hermes_home_override(str(profile_home))
    try:
        with pytest.raises(persona_chat_durability.PersonaChatPersistenceError):
            persona_chat_durability.default_persona_session_db()
    finally:
        reset_hermes_home_override(token)


def test_relay_under_profile_override_persists_transcript_to_the_projection_home(
    isolate_agent_runtime_root, tmp_path
):
    # End-to-end: run the handler-equivalent persistence UNDER a profile-home
    # override, then read the projection from the head home. The relayed message
    # + reply must render as conversation, and the profile home must hold NO
    # chat state.db at all.
    from tests._downstream.state_db_scope import open_test_store

    from hermes_constants import get_hermes_home

    head_home = get_hermes_home()
    profile_home = tmp_path / "qa_profile"
    profile_home.mkdir()
    store = PersonaInstanceStore()

    with persona_profile_context(_qa_profile_binding(profile_home)):
        session_id = _session_for_test(store, persona_id="qa")
        bind_chat(store, persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=session_id, display_name="QA Agent")
        db = persona_chat_durability.default_persona_session_db()
        # The write path resolved the head home even though the override is live.
        assert session_store_path(db) == head_home / "state.db"
        ensure_persona_chat_session(
            session_db=db,
            session_id=session_id,
            persona_id="qa",
            title="QA Agent chat",
        )
        db.messages.append(session_id, NewMessage(role="user", content="From Neko: status?"))
        db.messages.append(session_id, NewMessage(role="assistant", content="QA here — all green."))

    # The profile home never received a chat DB — the whole point.
    assert not (profile_home / "state.db").exists()

    # The projection (head home) sees the relayed exchange as one visible row.
    rows = persona_chat_history_summary(persona_instances=store.list_all(), session_db=open_test_store())
    qa_rows = [row for row in rows if row["persona_id"] == "qa"]
    assert len(qa_rows) == 1, "the relay exchange must project as one visible chat row"
    row = qa_rows[0]
    assert row["session_id"] == session_id
    texts = [message["text"] for message in row["messages"]]
    assert "From Neko: status?" in texts and "QA here — all green." in texts


def test_head_home_is_the_outermost_across_nested_relay_hops(
    isolate_agent_runtime_root, tmp_path
):
    # operator -> Neko -> QA: each hop pushes its own profile-home override, but
    # the head home stays the OUTERMOST (operator) home the projection reads.
    from hermes_constants import get_hermes_home
    from agent_runtime.install_roots import get_hermes_head_home

    head_home = get_hermes_home()
    neko_home = tmp_path / "neko_profile"
    neko_home.mkdir()
    qa_home = tmp_path / "qa_profile"
    qa_home.mkdir()

    with persona_profile_context(
        PersonaProfileBinding(persona_id="neko", hermes_profile="neko", profile_home=neko_home)
    ):
        assert get_hermes_head_home() == head_home
        with persona_profile_context(_qa_profile_binding(qa_home)):
            assert get_hermes_home() == qa_home  # deepest override
            assert get_hermes_head_home() == head_home  # still the operator home
            assert session_store_path(persona_chat_durability.default_persona_session_db()) == head_home / "state.db"


# --------------------------------------------------------------------------- #
# Relay SENDER attribution (finish_reason marker → relayed_message projection)  #
#                                                                             #
# A relayed incoming message persists as a role="user" row. Without a sender    #
# marker the target's chat renders it as the OPERATOR ("Tony") instead of the   #
# sending agent. The handler resolves the caller once and stamps the sending    #
# identity onto the row's finish_reason; the read side + conversation           #
# projection attribute the message to the sending agent, role stays "operator". #
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# The relay sender-attribution WIRE (2026-07-31)                              #
#                                                                             #
# The four tests above pin the two ENDS: the resolver produces a marker, and a #
# row that already carries one projects as the sending agent. They pinned      #
# nothing in between — so when native session continuity (c60413e17) deleted   #
# the mission-chat lane's own `_append_persona_operator_turn(relay_marker=)`   #
# call site, all seven stayed green while every live relay went back to        #
# rendering as the OPERATOR. These tests walk the middle: CLI chokepoint ->    #
# mission_chat_reply -> AgentRunRequest -> the staged user-row dict -> the     #
# native message projection -> the persisted row -> history parse ->          #
# attribution.                                                                 #
# --------------------------------------------------------------------------- #
