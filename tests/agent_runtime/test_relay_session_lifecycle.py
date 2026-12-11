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
task's own thread" (``agent_runtime.dispatch_session_policy``, default
``new_per_dispatch``). Continuation is explicit — pass back the returned
``session_id``; ``new_session: false`` continues the target's CURRENT default
thread, which every fresh mint repoints, so it is not a durable pair thread.
These tests pin the 2026-07-18 chokepoint guarantees (canonical id, pointed,
projection-visible, no phantom mints) AND the V3 decisions layered on them:
fresh-per-dispatch, recorded lineage, the reported ``session_established``, and
that a send refused on its own arguments mints nothing at all.
"""

from __future__ import annotations

from agent_runtime.upstream_doors import session_store_path
from pathlib import Path

import pytest

from agent_runtime.persona_assignments import (
    PersonaInstanceStore,
    canonical_chat_instance_id,
    persona_chat_session_id_for,
    resolve_default_chat_session_id_for_instance,
)
from agent_runtime.persona_chat_history import (
    PERSONA_CHAT_SESSION_SOURCE,
    persona_chat_history_summary,
)
from agent_runtime.agents import persona_profile_context
from agent_runtime.install_roots import PersonaProfileBinding
from hermes_cli.harness_parts.persona import (
    chat_delete,
    chat_history_writes,
    chat_open,
)
from tests._downstream.persona_source import package_source


@pytest.fixture(autouse=True)
def _persist_explicit_chat_persona_data():
    from agent_runtime.store import AgentStore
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
    existing = store.create_operator_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", display_name="QA")

    first = _session_for_test(store, persona_id="qa")
    second = _session_for_test(store, persona_id="qa")

    assert first == existing.session_id
    assert second == existing.session_id  # repeated relays thread into ONE session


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
    instance = store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=relay1)
    assert instance.id == _placed('qa')  # canonical, no phantom mint

    relay2 = _session_for_test(store, persona_id="qa")
    assert relay2 == relay1
    # The pointer is the canonical instance, updated through the normal write
    # path — no stray personainst_qa_<hex> row was created.
    assert {inst.id for inst in store.list_all()} == {_placed('qa')}
    assert store.get(_placed('qa')).session_id == relay1


def test_instance_shaped_target_canonicalizes_and_does_not_mint_a_variant(
    isolate_agent_runtime_root,
):
    store = PersonaInstanceStore()
    existing = store.create_operator_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", display_name="QA")

    # A caller may hand an instance id (with actor-token drift) instead of a
    # persona id; it must resolve to the SAME canonical instance's session.
    from_instance = _session_for_test(
        store, persona_id="qa", persona_instance_id="personainst_qa_agent_1"
    )
    from_drift = _session_for_test(
        store, persona_id="qa", persona_instance_id="persona_personainst_qa_agent_1"
    )
    assert from_instance == existing.session_id
    assert from_drift == existing.session_id


def test_task_bound_session_pointer_is_not_absorbed_as_a_chat_lane(
    isolate_agent_runtime_root,
):
    # A legacy worker pointer cannot displace the dedicated chat pointer.
    store = PersonaInstanceStore()
    instance = store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id="persona_chat_seed_000000000000")
    instance.session_id = "worker_session_task_42"  # not a persona_chat_* id
    store.update(instance)

    minted = _session_for_test(store, persona_id="qa")
    assert minted == "persona_chat_seed_000000000000"


def test_relay_exchange_is_visible_in_the_snapshot_projection(
    isolate_agent_runtime_root,
):
    # End-to-end proof of the contract: after the handler-equivalent steps
    # (resolve → open_chat → ensure SessionDB row → append the relayed message +
    # reply), the exchange renders as ONE persona-chat history row, and a second
    # relay threads into the SAME row rather than orphaning a new session.
    from hermes_state import SessionDB

    store = PersonaInstanceStore()
    db = SessionDB()

    def _relay(message: str, reply: str) -> str:
        session_id = _session_for_test(store, persona_id="qa")
        store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=session_id, display_name="QA")
        db.create_session(
            session_id=session_id,
            source=PERSONA_CHAT_SESSION_SOURCE,
            model=None,
            system_prompt="Mission Control persona chat for qa",
        )
        db.append_message(session_id=session_id, role="user", content=message)
        db.append_message(session_id=session_id, role="assistant", content=reply)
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
    existing = store.create_operator_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", display_name="QA")

    assert _session_for_test(store, persona_id="qa") == existing.session_id
    fresh = _session_for_test(store, persona_id="qa", mint=True)
    assert fresh != existing.session_id
    assert fresh.startswith(f"persona_chat_{_placed('qa')}_")
    tail = fresh[len(f"persona_chat_{_placed('qa')}_"):]
    assert len(tail) == 12 and all(ch in "0123456789abcdef" for ch in tail)


def test_new_session_mint_is_canonical_and_visible_in_the_projection(
    isolate_agent_runtime_root,
):
    # End-to-end: minting a fresh session (new_session lane) and running the
    # handler-equivalent steps repoints the canonical instance and renders as a
    # visible chat row under the canonical instance id — no orphaned session.
    from hermes_state import SessionDB

    store = PersonaInstanceStore()
    db = SessionDB()

    def _relay(message: str, reply: str, *, mint: bool) -> str:
        session_id = _session_for_test(store, persona_id="qa", mint=mint)
        store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=session_id, display_name="QA")
        db.create_session(
            session_id=session_id,
            source=PERSONA_CHAT_SESSION_SOURCE,
            model=None,
            system_prompt="Mission Control persona chat for qa",
        )
        db.append_message(session_id=session_id, role="user", content=message)
        db.append_message(session_id=session_id, role="assistant", content=reply)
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
    sibling = store.add_instance(
        persona_id="qa", placement_id="qa_agent_2", display_name="QA Agent (2)"
    )
    sibling_session = sibling.session_id

    # SEND #1 — handle-targeted at the sibling instance.
    s1 = _session_for_test(
        store, persona_id="qa", persona_instance_id="personainst_qa_agent_2"
    )
    store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_2", session_id=s1)
    assert s1 == sibling_session

    # SEND #2 — bare persona id → the canonical primary. It must NOT adopt the
    # sibling's session; it mints the primary's own.
    s2 = _session_for_test(store, persona_id="qa")
    store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=s2)

    assert s2 != sibling_session, "bare-persona send stole the sibling's session"
    primary = store.get(_placed('qa'))
    assert primary.session_id == s2
    assert primary.session_id != store.get("personainst_qa_agent_2").session_id
    assert store.get("personainst_qa_agent_2").session_id == sibling_session


def test_open_chat_refuses_binding_a_siblings_session_onto_the_canonical(
    isolate_agent_runtime_root,
):
    # The write chokepoint every send/open flows through must refuse to bind a
    # session minted for ANOTHER instance onto this one — the exact poison write.
    store = PersonaInstanceStore()
    sibling = store.add_instance(
        persona_id="qa", placement_id="qa_agent_2", display_name="QA Agent (2)"
    )
    with pytest.raises(ValueError, match="belongs to instance"):
        store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=sibling.session_id)
    # The canonical primary's pointer was never written.
    assert resolve_default_chat_session_id_for_instance(store, persona_id="qa", persona_instance_id=_placed('qa')) is None


def test_resolve_default_ignores_a_foreign_pointer_and_self_heals(
    isolate_agent_runtime_root,
):
    # Poisoning the retired scalar cannot corrupt the dedicated default.
    store = PersonaInstanceStore()
    sibling = store.add_instance(
        persona_id="qa", placement_id="qa_agent_2", display_name="QA Agent (2)"
    )
    # Poison the canonical pointer directly (bypassing the write-guard) to model
    # the on-disk corrupted state.
    primary = store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=_session_for_test(store, persona_id="qa"))
    primary.session_id = sibling.session_id
    store.update(primary)
    assert store.get(_placed('qa')).session_id == sibling.session_id

    # Read side ignores the foreign legacy scalar and keeps the dedicated root.
    own_root = primary.default_chat_session_id
    assert resolve_default_chat_session_id_for_instance(store, persona_id="qa", persona_instance_id=_placed('qa')) == own_root
    healed = _session_for_test(store, persona_id="qa")
    assert healed == own_root
    store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=healed)
    assert store.get(_placed('qa')).default_chat_session_id == healed
    assert store.get("personainst_qa_agent_2").session_id == sibling.session_id


# --------------------------------------------------------------------------- #
# Relay-target transcript persists to the HEAD home (2026-07-18 incident A)     #
#                                                                             #
# An in-process ``agent_chat_send`` relay runs inside the caller/target        #
# persona's profile-home override (``persona_profile_context`` diverts          #
# ``get_hermes_home()``). A bare ``SessionDB()`` there wrote the chat session   #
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
    assert session_store_path(chat_delete._default_persona_session_db()) == head_home / "state.db"

    # Inside the relay's profile-home override: get_hermes_home() is diverted to
    # the profile, but the operator-visible chat DB still binds to the head home.
    with persona_profile_context(_qa_profile_binding(profile_home)):
        assert get_hermes_home() == profile_home  # the override IS active
        assert get_hermes_head_home() == head_home  # …but head is preserved
        db = chat_delete._default_persona_session_db()
        assert session_store_path(db) == head_home / "state.db"
        assert session_store_path(db) != profile_home / "state.db"


def test_explicit_head_home_is_stable_across_launcher_profile_selection(
    isolate_agent_runtime_root, tmp_path, monkeypatch
):
    from agent_runtime import snapshot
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
    assert session_store_path(chat_delete._default_persona_session_db()) == shared_head / "state.db"
    assert session_store_path(snapshot._default_persona_session_db()) == shared_head / "state.db"

    with persona_profile_context(_qa_profile_binding(persona_home)):
        assert get_hermes_home() == persona_home
        assert get_hermes_head_home() == shared_head
        assert session_store_path(chat_delete._default_persona_session_db()) == shared_head / "state.db"
        assert session_store_path(snapshot._default_persona_session_db()) == shared_head / "state.db"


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
        db = chat_delete._default_persona_session_db()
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
        with pytest.raises(chat_delete.PersonaChatPersistenceError):
            chat_delete._default_persona_session_db()
    finally:
        reset_hermes_home_override(token)


def test_relay_under_profile_override_persists_transcript_to_the_projection_home(
    isolate_agent_runtime_root, tmp_path
):
    # End-to-end: run the handler-equivalent persistence UNDER a profile-home
    # override, then read the projection from the head home. The relayed message
    # + reply must render as conversation, and the profile home must hold NO
    # chat state.db at all.
    from hermes_state import SessionDB

    from hermes_constants import get_hermes_home

    head_home = get_hermes_home()
    profile_home = tmp_path / "qa_profile"
    profile_home.mkdir()
    store = PersonaInstanceStore()

    with persona_profile_context(_qa_profile_binding(profile_home)):
        session_id = _session_for_test(store, persona_id="qa")
        store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=session_id, default_display_name="QA Agent")
        db = chat_delete._default_persona_session_db()
        # The write path resolved the head home even though the override is live.
        assert session_store_path(db) == head_home / "state.db"
        chat_open._ensure_persona_chat_session(
            session_db=db,
            session_id=session_id,
            persona_id="qa",
            title="QA Agent chat",
        )
        db.append_message(session_id=session_id, role="user", content="From Neko: status?")
        db.append_message(session_id=session_id, role="assistant", content="QA here — all green.")

    # The profile home never received a chat DB — the whole point.
    assert not (profile_home / "state.db").exists()

    # The projection (head home) sees the relayed exchange as one visible row.
    rows = persona_chat_history_summary(persona_instances=store.list_all(), session_db=SessionDB())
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
            assert session_store_path(chat_delete._default_persona_session_db()) == head_home / "state.db"


# --------------------------------------------------------------------------- #
# Relay SENDER attribution (finish_reason marker → relayed_message projection)  #
#                                                                             #
# A relayed incoming message persists as a role="user" row. Without a sender    #
# marker the target's chat renders it as the OPERATOR ("Tony") instead of the   #
# sending agent. The handler resolves the caller once and stamps the sending    #
# identity onto the row's finish_reason; the read side + conversation           #
# projection attribute the message to the sending agent, role stays "operator". #
# --------------------------------------------------------------------------- #


def _target_channel(channels, session_id):
    matches = [channel for channel in channels if channel.get("session_id") == session_id]
    assert len(matches) == 1, f"expected one channel for {session_id}, got {len(matches)}"
    return matches[0]


def test_resolve_sender_none_for_operator_and_non_relay_requests(isolate_agent_runtime_root):
    # Only requested_by="agent:<token>" is a relay. Operator/CLI/coordinator
    # sends resolve to None → no marker → byte-identical persistence.

    store = PersonaInstanceStore()
    for requested_by in ("operator", "cli", "agent-chat-relay", None, "agent:"):
        assert (
            chat_history_writes._resolve_relay_sender_marker(
                requested_by, instance_store=store, relay_chain_in=("neko",)
            )
            is None
        ), requested_by


def test_resolve_sender_tier1_chat_session_owner_full_identity(isolate_agent_runtime_root):
    # The caller session is the SENDER's minted chat session; its exact-mint
    # owner + store row give the full sender identity (persona + instance).
    from agent_runtime.relay_policy import build_relay_sender_marker

    store = PersonaInstanceStore()
    sender_session = _session_for_test(store, persona_id="neko")
    store.open_chat(persona_id="neko", persona_instance_id="personainst_neko_agent_1", session_id=sender_session, display_name="Neko Mission Lead")
    sender_id = _placed("neko")

    marker = chat_history_writes._resolve_relay_sender_marker(
        f"agent:{sender_session}", instance_store=store, relay_chain_in=("neko",)
    )
    assert marker == build_relay_sender_marker("neko", sender_id)


def test_resolve_sender_tier2_bound_session_scan(isolate_agent_runtime_root):
    # A task-lane caller whose token is the instance's bound session but whose
    # exact-mint owner is not a live row: tier 1 misses, the tier-2 store scan
    # matches on default_chat_session_id — full identity, and it wins over the
    # tier-3 chain fallback. S56 removed the active_worker_session_id candidate
    # from this scan with the worker store that was its only writer; the
    # bound-session candidate is what survives.
    from agent_runtime.relay_policy import build_relay_sender_marker

    store = PersonaInstanceStore()
    inst = store.open_chat(
        persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="persona_chat_seed_000000000000", display_name="Dev"
    )
    assert inst.default_chat_session_id == "persona_chat_seed_000000000000"

    marker = chat_history_writes._resolve_relay_sender_marker(
        "agent:persona_chat_seed_000000000000", instance_store=store, relay_chain_in=("neko",)
    )
    assert marker == build_relay_sender_marker("dev", inst.id)


def test_resolve_sender_tier3_persona_chain_fallback(isolate_agent_runtime_root):
    # The token resolves to no instance, but the relay chain names the immediate
    # caller persona → persona-only marker (no instance).
    from agent_runtime.relay_policy import build_relay_sender_marker

    store = PersonaInstanceStore()
    marker = chat_history_writes._resolve_relay_sender_marker(
        "agent:unresolvable_token", instance_store=store, relay_chain_in=("dev", "neko")
    )
    assert marker == build_relay_sender_marker("neko", None)


def test_relay_incoming_row_carries_marker_and_projects_relayed_with_sender_name(
    isolate_agent_runtime_root,
):
    # (a) the relay-persisted row carries the sender marker with the caller's
    # instance identity; (c) the conversation projection exposes
    # kind=relayed_message + actor_persona_id/actor_instance_id/actor_display_name.
    from hermes_state import SessionDB

    from agent_runtime.operator_channels import operator_channel_summary
    from agent_runtime.persona_chat_history import PERSONA_RELAYED_MESSAGE_KIND

    store = PersonaInstanceStore()
    sender_session = _session_for_test(store, persona_id="neko")
    store.open_chat(persona_id="neko", persona_instance_id="personainst_neko_agent_1", session_id=sender_session, display_name="Neko Mission Lead")
    sender_id = _placed("neko")

    target_session = _session_for_test(store, persona_id="qa")
    store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=target_session, display_name="QA")

    marker = chat_history_writes._resolve_relay_sender_marker(
        f"agent:{sender_session}", instance_store=store, relay_chain_in=("neko",)
    )

    db = SessionDB()
    chat_open._ensure_persona_chat_session(
        session_db=db, session_id=target_session, persona_id="qa", title="QA chat"
    )
    chat_history_writes._append_persona_operator_turn(
        session_db=db,
        session_id=target_session,
        message="From Neko: status?",
        client_message_id="cm-relay-1",
        relay_marker=marker,
    )

    # Read side: the target history row is tagged relayed with the sender ids.
    rows = persona_chat_history_summary(persona_instances=store.list_all(), session_db=db)
    target_rows = [row for row in rows if row["session_id"] == target_session]
    assert len(target_rows) == 1
    relayed_history = [
        message
        for message in target_rows[0]["messages"]
        if message.get("kind") == PERSONA_RELAYED_MESSAGE_KIND
    ]
    assert len(relayed_history) == 1
    assert relayed_history[0]["relay_sender_persona_id"] == "neko"
    assert relayed_history[0]["relay_sender_instance_id"] == sender_id

    # Conversation projection: attributed to the SENDING agent, named, role
    # still "operator".
    channels = operator_channel_summary(
        persona_instances=store.list_all(),
        persona_chat_history=rows,
        persona_chat_trace=[],
    )
    messages = _target_channel(channels, target_session)["conversation"]["messages"]
    relayed = [m for m in messages if m.get("kind") == PERSONA_RELAYED_MESSAGE_KIND]
    assert len(relayed) == 1
    message = relayed[0]
    assert message["actor_persona_id"] == "neko"
    assert message["actor_instance_id"] == sender_id
    assert message["actor_display_name"] == "Neko Mission Lead"
    assert message["role"] == "operator"


def test_operator_row_carries_no_marker_and_projects_as_operator(isolate_agent_runtime_root):
    # (b) an operator-persisted row carries NO marker and projects exactly as
    # today: actor_persona_id="operator", kind="operator_message", no name.
    from hermes_state import SessionDB

    from agent_runtime.operator_channels import operator_channel_summary

    store = PersonaInstanceStore()
    target_session = _session_for_test(store, persona_id="qa")
    store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=target_session, display_name="QA")

    marker = chat_history_writes._resolve_relay_sender_marker(
        "operator", instance_store=store, relay_chain_in=()
    )
    assert marker is None

    db = SessionDB()
    chat_open._ensure_persona_chat_session(
        session_db=db, session_id=target_session, persona_id="qa", title="QA chat"
    )
    chat_history_writes._append_persona_operator_turn(
        session_db=db,
        session_id=target_session,
        message="Operator: ping",
        client_message_id="cm-op-1",
        relay_marker=marker,
    )

    stored = db.get_messages(target_session)
    user_rows = [row for row in stored if row.get("role") == "user"]
    assert user_rows and all(row.get("finish_reason") in (None, "") for row in user_rows)

    rows = persona_chat_history_summary(persona_instances=store.list_all(), session_db=db)
    channels = operator_channel_summary(
        persona_instances=store.list_all(),
        persona_chat_history=rows,
        persona_chat_trace=[],
    )
    messages = _target_channel(channels, target_session)["conversation"]["messages"]
    operator_messages = [m for m in messages if m.get("role") == "operator"]
    assert operator_messages
    message = operator_messages[0]
    assert message["kind"] == "operator_message"
    assert message["actor_persona_id"] == "operator"
    assert message["actor_instance_id"] is None
    assert "actor_display_name" not in message


def test_unresolvable_sender_projects_as_agent_without_a_name(isolate_agent_runtime_root):
    # (d) an unresolvable sender (bogus token + empty chain) yields the bare
    # marker and projects actor_persona_id="agent" with no actor_display_name —
    # the honest unknown, never the operator.
    from hermes_state import SessionDB

    from agent_runtime.operator_channels import operator_channel_summary
    from agent_runtime.persona_chat_history import PERSONA_RELAYED_MESSAGE_KIND
    from agent_runtime.relay_policy import build_relay_sender_marker

    store = PersonaInstanceStore()
    target_session = _session_for_test(store, persona_id="qa")
    store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=target_session, display_name="QA")

    marker = chat_history_writes._resolve_relay_sender_marker(
        "agent:worker_session_bogus_999", instance_store=store, relay_chain_in=()
    )
    assert marker == build_relay_sender_marker(None, None)  # relay_from::

    db = SessionDB()
    chat_open._ensure_persona_chat_session(
        session_db=db, session_id=target_session, persona_id="qa", title="QA chat"
    )
    chat_history_writes._append_persona_operator_turn(
        session_db=db,
        session_id=target_session,
        message="From ???: hi",
        client_message_id="cm-relay-x",
        relay_marker=marker,
    )

    rows = persona_chat_history_summary(persona_instances=store.list_all(), session_db=db)
    channels = operator_channel_summary(
        persona_instances=store.list_all(),
        persona_chat_history=rows,
        persona_chat_trace=[],
    )
    messages = _target_channel(channels, target_session)["conversation"]["messages"]
    relayed = [m for m in messages if m.get("kind") == PERSONA_RELAYED_MESSAGE_KIND]
    assert len(relayed) == 1
    message = relayed[0]
    assert message["actor_persona_id"] == "agent"
    assert message["actor_instance_id"] is None
    assert "actor_display_name" not in message
    assert message["role"] == "operator"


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


def _persona_commands_source() -> str:
    return package_source()


# The mission-chat turn body was split on 2026-07-31 into a PLAN phase
# (``_cmd_mission_chat_message``: resolve, refuse, decide) and the SOLE WRITER
# (``_mission_chat_commit_turn``: everything under the chat-root lease). The
# relay marker is resolved and forwarded inside the writer. Both halves are
# searched so this guard follows the code if the boundary moves again, rather
# than silently finding nothing and passing.
_TURN_BODY_FUNCTIONS = ("_mission_chat_commit_turn", "_cmd_mission_chat_message")


def _mission_chat_reply_call_in_chat_command():
    """The `mission_chat_reply(...)` call inside the mission-chat turn body.

    Pinned over the persona package's source, the same idiom as the
    record-at-injection and usage-single-writer guards.
    """
    import ast

    from tests._downstream.persona_source import turn_body

    tree = ast.parse(_persona_commands_source())
    for name in _TURN_BODY_FUNCTIONS:
        node = turn_body(tree, name)
        if node is not None:
                for call in ast.walk(node):
                    if (
                        isinstance(call, ast.Call)
                        and getattr(call.func, "attr", None) == "mission_chat_reply"
                    ):
                        return node, call
    raise AssertionError(
        "mission_chat_reply call not found in the mission-chat turn body "
        f"({' / '.join(_TURN_BODY_FUNCTIONS)})"
    )


def test_the_chat_lane_resolves_the_sender_and_hands_it_to_the_runtime():
    # Hop 1: the live lane must both CALL the resolver and forward its answer.
    # A resolver with no caller is exactly the state c60413e17 left behind.
    import ast

    func, call = _mission_chat_reply_call_in_chat_command()
    resolver_targets = [
        node.targets[0].id
        for node in ast.walk(func)
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and getattr(node.value.func, "id", None) == "_resolve_relay_sender_marker"
        and isinstance(node.targets[0], ast.Name)
    ]
    # The turn commit carries the answer across its phases as ``self.<name>``;
    # the carrier is the resolver's own target, re-read by attribute name.
    carried = {
        node.targets[0].attr
        for node in ast.walk(func)
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Name)
        and node.value.id in resolver_targets
        and isinstance(node.targets[0], ast.Attribute)
    }
    assert resolver_targets, (
        "_cmd_mission_chat_message never calls _resolve_relay_sender_marker; "
        "relayed rows will persist unattributed"
    )
    forwarded = [
        keyword.value.id if isinstance(keyword.value, ast.Name) else keyword.value.attr
        for keyword in call.keywords
        if keyword.arg == "relay_sender_marker"
        and (
            isinstance(keyword.value, ast.Name)
            or (
                isinstance(keyword.value, ast.Attribute)
                and isinstance(keyword.value.value, ast.Name)
                and keyword.value.value.id == "self"
            )
        )
    ]
    assert forwarded, "mission_chat_reply is not given relay_sender_marker"
    assert set(forwarded) <= set(resolver_targets) | carried, (
        "relay_sender_marker is forwarded from something other than the resolver"
    )


def test_mission_chat_reply_puts_the_marker_on_the_run_request(monkeypatch):
    # Hop 2: the runtime request carries the marker to the runner.
    from agent_runtime import persona_runtime
    from agent_runtime.store import AgentStore

    persona = next(item for item in AgentStore().list_all() if item.id == "qa")
    captured: dict[str, object] = {}

    class _StubRunner:
        def run(self, request):
            captured["request"] = request
            raise RuntimeError("stop after request assembly")

    runtime = persona_runtime.GPTPersonaRuntime()
    runtime._runner = _StubRunner()
    monkeypatch.setattr(
        persona_runtime, "assert_provider_health_for_persona", lambda _persona: None
    )
    monkeypatch.setattr(
        persona_runtime,
        "resolve_persona_profile",
        lambda _persona: PersonaProfileBinding(
            persona_id="qa",
            hermes_profile="qa",
            profile_home=None,
            readiness="ready",
            summary="stubbed for the wire test",
        ),
    )
    with pytest.raises(RuntimeError, match="stop after request assembly"):
        runtime.mission_chat_reply(
            persona,
            "From Neko: status?",
            session_id="persona_chat_personainst_qa_deadbeef",
            permission_session_id="persona_chat_personainst_qa_deadbeef",
            root_chat_session_id="persona_chat_personainst_qa_deadbeef",
            client_message_id="cm-relay-wire",
            relay_sender_marker="relay_from:neko:personainst_neko_agent_1",
            # A turn with no model is refused before the runner (RT-NO-MODEL-CHAT-SENDS-AND-404S).
            model_override="test-model",
        )
    assert captured["request"].persona_chat_user_finish_reason == (
        "relay_from:neko:personainst_neko_agent_1"
    )


def test_the_runner_stages_the_marker_where_the_prologue_will_adopt_it():
    # Hop 3: the runner stages the exact dict `build_turn_context` adopts.
    # The adoption predicate is an equality check against the prologue's
    # SANITIZED copy of this turn's message, so the staged content is asserted
    # against that same sanitizer rather than the raw string.
    from agent.message_sanitization import _sanitize_surrogates
    from agent_runtime.profile_runner import AgentRunRequest
    from agent_runtime.operator_turn_policy import stage_persona_chat_user_row_marker

    class _Agent:
        pass

    agent = _Agent()
    request = AgentRunRequest(
        profile="qa",
        user_message="From Neko: status?\ud800",
        root_chat_session_id="persona_chat_personainst_qa_deadbeef",
        client_message_id="cm-relay-wire",
        persona_chat_user_finish_reason="relay_from:neko:personainst_neko_agent_1",
    )
    staged = stage_persona_chat_user_row_marker(agent, request)
    assert staged is agent._pending_cli_user_message
    assert staged["role"] == "user"
    assert staged["finish_reason"] == "relay_from:neko:personainst_neko_agent_1"
    assert staged["content"] == _sanitize_surrogates(request.user_message)


def test_an_operator_send_stages_nothing_and_clears_a_resident_leftover():
    # The byte-identical guarantee, and the resident-agent hazard that comes
    # with it: a marker staged for one relay turn must never be adopted by the
    # NEXT turn on the same resident chat actor.
    from agent_runtime.profile_runner import AgentRunRequest
    from agent_runtime.operator_turn_policy import stage_persona_chat_user_row_marker

    class _Agent:
        pass

    agent = _Agent()
    agent._pending_cli_user_message = {
        "role": "user",
        "content": "From Neko: status?",
        "finish_reason": "relay_from:neko:personainst_neko_agent_1",
    }
    request = AgentRunRequest(
        profile="qa",
        user_message="Operator: ping",
        root_chat_session_id="persona_chat_personainst_qa_deadbeef",
        client_message_id="cm-op-wire",
    )
    assert stage_persona_chat_user_row_marker(agent, request) is None
    assert agent._pending_cli_user_message is None


def test_the_staged_row_survives_the_native_projection_and_attributes(
    isolate_agent_runtime_root,
):
    # Hops 4-6: the staged dict goes through the SAME native-message projection
    # the session flush applies, is persisted as the turn's user row, and the
    # read side attributes it to the SENDING agent.
    from hermes_state import SessionDB

    from agent_runtime.operator_channels import operator_channel_summary
    from agent_runtime.persona_chat_continuity import safe_native_message
    from agent_runtime.persona_chat_history import PERSONA_RELAYED_MESSAGE_KIND
    from agent_runtime.profile_runner import AgentRunRequest
    from agent_runtime.operator_turn_policy import stage_persona_chat_user_row_marker

    store = PersonaInstanceStore()
    sender_session = _session_for_test(store, persona_id="neko")
    store.open_chat(
        persona_id="neko", persona_instance_id="personainst_neko_agent_1", session_id=sender_session, display_name="Neko Mission Lead"
    )
    sender_id = _placed("neko")
    target_session = _session_for_test(store, persona_id="qa")
    store.open_chat(persona_id="qa", persona_instance_id="personainst_qa_agent_1", session_id=target_session, display_name="QA")

    marker = chat_history_writes._resolve_relay_sender_marker(
        f"agent:{sender_session}", instance_store=store, relay_chain_in=("neko",)
    )

    class _Agent:
        pass

    agent = _Agent()
    request = AgentRunRequest(
        profile="qa",
        user_message="From Neko: status?",
        root_chat_session_id=target_session,
        client_message_id="cm-relay-wire",
        persona_chat_user_finish_reason=marker,
    )
    staged = stage_persona_chat_user_row_marker(agent, request)

    # The flush hands every persona-chat row through safe_native_message before
    # writing it; a projection that dropped finish_reason would silently strip
    # the attribution.
    native = safe_native_message(
        {
            **staged,
            "root_chat_session_id": target_session,
            "client_message_id": request.client_message_id,
        }
    )
    assert native["finish_reason"] == marker

    db = SessionDB()
    chat_open._ensure_persona_chat_session(
        session_db=db, session_id=target_session, persona_id="qa", title="QA chat"
    )
    db.append_message(
        session_id=target_session,
        role=native["role"],
        content=native["content"],
        finish_reason=native["finish_reason"],
        platform_message_id=request.client_message_id,
    )

    rows = persona_chat_history_summary(
        persona_instances=store.list_all(), session_db=db
    )
    channels = operator_channel_summary(
        persona_instances=store.list_all(),
        persona_chat_history=rows,
        persona_chat_trace=[],
    )
    messages = _target_channel(channels, target_session)["conversation"]["messages"]
    relayed = [m for m in messages if m.get("kind") == PERSONA_RELAYED_MESSAGE_KIND]
    assert len(relayed) == 1
    assert relayed[0]["actor_persona_id"] == "neko"
    assert relayed[0]["actor_instance_id"] == sender_id
    assert relayed[0]["actor_display_name"] == "Neko Mission Lead"


def test_the_two_upstream_seams_the_marker_rides_are_still_present():
    # The staging seam is only as durable as the two upstream lines it rides.
    # Pin them by source so an upstream merge that reshapes either one fails
    # HERE — loudly — instead of silently un-attributing every relay again.
    from agent import turn_context
    from agent import session_persistence

    prologue = Path(turn_context.__file__).read_text(encoding="utf-8")
    assert 'pending_cli_message = getattr(agent, "_pending_cli_user_message", None)' in prologue
    assert "user_msg = pending_cli_message" in prologue

    flush = Path(session_persistence.__file__).read_text(encoding="utf-8")
    assert '"finish_reason": msg.get("finish_reason")' in flush
