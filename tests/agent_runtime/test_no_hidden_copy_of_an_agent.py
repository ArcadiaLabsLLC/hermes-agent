"""Hermes makes no hidden copy of an agent; an agent's template is its persona.

Row ``RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT`` (plan
``agent-template-vs-canonical-instance-2026-11-21`` §2, §3(c), §3(e), §4; owner RULED 2026-11-21: Base is a
template like any persona, and every new instance gets a workspace). Read in code before it:
``PersonaInstanceStore.ensure_for_persona(s)`` minted ``personainst_<persona>`` on discovery, prewarm, every
snapshot build, status, the peer roster, every send and the CLI, and the canonical predicate special-cased
that row at about 37 sites. The fixture is a fresh namespace the way the serve boot leaves it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.agents import persona_instance_path
from agent_runtime.chat_turn import DEFAULT_WORKSPACE_ID, ensure_default_scope
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.vocabulary import canonical_chat_instance_id, persona_instance_id_for
from tests.agent_runtime.persona_instance_mint import mint_placed_instance

pytestmark = pytest.mark.usefixtures(
    "isolate_agent_runtime_root", "persisted_persona_samples", "bundled_persona_profiles")


def _hidden_copies() -> list[str]:
    return sorted(i.id for i in PersonaInstanceStore().list_all() if i.id == persona_instance_id_for(i.persona_id))


def test_the_first_new_chat_places_an_instance_in_the_default_workspace():
    """The operator's open of a bare agent places ``personainst_<persona>_agent_<hex>`` in ``ws_default``."""
    from agent_runtime.agents import reuse_or_place

    ensure_default_scope(boot=True)
    instance_id, refusal = reuse_or_place("dev")
    assert refusal is None and instance_id.startswith(f"{persona_instance_id_for('dev')}_agent_")
    assert PersonaInstanceStore().get(instance_id).workspace_id == DEFAULT_WORKSPACE_ID
    assert _hidden_copies() == []


def test_a_bare_agent_names_no_hidden_copy():
    """Kill-mutation: answer ``persona_instance_id_for`` for every persona in ``canonical_chat_instance_id`` → red."""
    assert canonical_chat_instance_id("dev") is None
    assert canonical_chat_instance_id("dev", "personainst_dev_agent_2") == "personainst_dev_agent_2"
    assert canonical_chat_instance_id("profile_alice") == persona_instance_id_for("profile_alice")


def test_a_bind_on_an_agents_bare_name_is_refused():
    """RT-FU-A-CHAT-OPENED-ON-AN-AGENTS-BARE-NAME-NO-LONGER-MAKES-A-HELD-ROW: a bind naming an agent by its
    bare id (its old hidden copy) refuses ``agent_not_placed`` and writes nothing; a profile's own channel
    keeps its id and is made HELD machine-local as before. Kill-mutations: drop the refusal in
    ``chat_binding._load_or_mint_chat_instance`` → red (a held row is made); drop the profile stamp → red."""
    from agent_runtime.agents import AgentNotPlacedError

    copy = persona_instance_id_for("dev")
    with pytest.raises(AgentNotPlacedError) as refused:
        PersonaInstanceStore().open_chat(persona_id="dev", session_id=f"persona_chat_{copy}_0123456789ab")
    assert refused.value.code == "agent_not_placed"
    assert _hidden_copies() == []
    channel = persona_instance_id_for("profile_alice")
    opened = PersonaInstanceStore().open_chat(persona_id="profile_alice", session_id=f"persona_chat_{channel}_0123456789ab")
    assert opened.id == channel and opened.adopted_from_global


@pytest.mark.parametrize(("row", "kind", "chat"), [
    ({"id": "personainst_dev_agent_1a2b3c4d", "persona_id": "dev", "mode": "chat"}, "placed", True),
    ({"id": "personainst_profile_alice", "persona_id": "profile_alice", "mode": "chat"}, "profile_channel", True),
    ({"id": "personainst_dev", "persona_id": "dev", "mode": "configured"}, "reserved_channel", False),
    ({"id": "personainst_qa_agent_2", "persona_id": "qa", "mode": "free_floating"}, "placed", False),
])
def test_an_instance_kind_is_read_from_its_id_and_agent(row, kind, chat):
    """A stored row's kind follows from its id and its agent; a retired ``free_floating`` row holds no chat.
    Kill-mutation: answer RESERVED_CHANNEL before asking ``is_profile_persona`` in ``InstanceKind.of`` → the
    profile row reads ``reserved_channel``, red."""
    import json

    from agent_runtime.vocabulary import InstanceKind
    from agent_runtime.vocabulary import holds_chat

    stored = {**row, "role": row["persona_id"], "display_name": "Seat", "runtime_root": str(roots.store_root()),
              "state": "idle", "default_chat_session_id": f"persona_chat_{row['id']}_0123456789ab"}
    path = persona_instance_path(row["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stored), encoding="utf-8")
    read = PersonaInstanceStore().get(row["id"])
    assert (InstanceKind.of(read.id, read.persona_id), holds_chat(read)) == (kind, chat)


def test_a_cli_open_on_an_agents_bare_name_says_it_is_not_placed(monkeypatch, capsys):
    """The CLI open of a saved root on an agent's bare id goes through placement; with no Default workspace
    to place in it refuses in its own words (``agent_not_placed``, naming the place step), never "foreign
    chat session", and makes no row. Kill-mutation: answer ``foreign_chat_session`` in
    ``open_chat._place_for_bare_open`` → red. The placed and reused arms:
    ``test_bare_name_chat_open.py``."""
    import json
    from argparse import Namespace

    from agent_runtime.chats.sessions import open_chat
    from hermes_cli.harness_parts.persona import chat_commands, lifecycle_commands
    from tests.agent_runtime.persona_assignments_helpers import _assignment_config, _TranscriptDB

    db = _TranscriptDB()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", _assignment_config)
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: db)

    code = chat_commands._cmd_persona_instance_open_chat(
        Namespace(persona_id="dev", session_id="chat_old_123", json=True))

    payload = json.loads(capsys.readouterr().out)
    assert code == 2
    assert payload["error_kind"] == "agent_not_placed"
    assert payload["persona_instance_id"] == persona_instance_id_for("dev")
    assert _hidden_copies() == []

def test_retire_acts_on_an_adopted_hidden_copy_with_no_guard():
    """Plan §3(c): with no mint the retire guard is deleted; an adopted copy retires like any instance.
    Duplicate is not ordinary here: since b528afef4f a persona's own channel is a reserved channel that
    never moves (``test_agent_duplicate_in_one_step.test_a_reserved_channel_cannot_be_repointed``).
    Kill-mutation: refuse ``personainst_<persona>`` in ``PersonaInstanceStore.retire`` → red."""
    import json

    from agent_runtime.vocabulary import PersonaInstance
    from agent_runtime.vocabulary import to_jsonable
    from agent_runtime.vocabulary import WorkerSessionState

    legacy_id = persona_instance_id_for("dev")
    row = PersonaInstance(
        id=legacy_id, persona_id="dev", role="dev", display_name="Dev",
        runtime_root=str(roots.store_root()), state=WorkerSessionState.IDLE, mode="configured",
        workspace_id=DEFAULT_WORKSPACE_ID, adopted_from_global="2026-11-21",
    )
    path = persona_instance_path(legacy_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(to_jsonable(row)), encoding="utf-8")
    receipt = PersonaInstanceStore().retire(legacy_id, reason="test")
    assert receipt["persona_instance_id"] == legacy_id and not path.exists()


def test_a_held_copy_is_never_addressable():
    """Kill-mutation: return the input unfiltered in ``workspace_scope.exclude_held_copies`` → red."""
    from agent_runtime.workspaces import workspace_scope

    held = SimpleNamespace(id="personainst_dev", persona_id="dev", workspace_id=None, adopted_from_global="2026-11-21")
    adopted = SimpleNamespace(id="personainst_qa", persona_id="qa", workspace_id="ws_a", adopted_from_global="2026-11-21")
    unseated = SimpleNamespace(id="personainst_dev_k1", persona_id="dev", workspace_id=None, adopted_from_global=None)
    for scope in (None, "ws_a"):
        roster = workspace_scope.addressable_roster([held, adopted, unseated], scope_workspace_id=scope)
        assert [i.id for i in roster] == ["personainst_qa", "personainst_dev_k1"]
    # The lane asking keeps itself: a held row that runs turns (a profile's own channel) sees itself in its
    # own HUD roster. Kill-mutation: drop the ``keep_id`` test in ``exclude_held_copies`` → red.
    roster = workspace_scope.addressable_roster([held, adopted, unseated], scope_workspace_id=None, self_id=held.id)
    assert [i.id for i in roster] == ["personainst_dev", "personainst_qa", "personainst_dev_k1"]


def test_a_channel_naming_no_instance_is_not_filed_under_a_hidden_copy():
    """Kill-mutation: restore the ``persona_instance_id_for`` fallback in ``channel_identity`` → red."""
    from agent_runtime.chats import channel_identity

    builder = SimpleNamespace(
        _bound_history=lambda: {"persona_id": "dev", "session_id": "persona_chat_legacy"},
        history_rows=[], trace_rows=[], instances=[],
    )
    identity = channel_identity(builder)
    assert identity.persona_id == "dev" and identity.canonical_id != persona_instance_id_for("dev")


def test_the_cli_operator_chat_opens_on_a_placed_instance(capsys):
    """``harness persona-instance create --display-name`` opens its chat on a placed instance.

    Kill-mutation: skip ``reuse_or_place`` in ``lifecycle_commands._cmd_persona_instance_create`` → the
    chat opens on a held ``personainst_dev`` row, red."""
    import json

    from hermes_cli.harness_parts.persona import lifecycle_commands

    ensure_default_scope(boot=True)
    args = SimpleNamespace(
        json=True, persona_id="dev", title="t", display_name="Cli chat", requested_by="cli", coordinator_id=None,
        client_message_id=None, client_scope=None, session_id=None, workspace_id=None, realm_id=None,
        placement_id=None, source_instance_id=None, add_instance=False, independent_agent=False,
    )
    assert lifecycle_commands._cmd_persona_instance_create(args) == 0
    row = json.loads(capsys.readouterr().out)
    assert row["persona_instance_id"].startswith(f"{persona_instance_id_for('dev')}_agent_")
    assert PersonaInstanceStore().get(row["persona_instance_id"]).workspace_id == DEFAULT_WORKSPACE_ID
    assert _hidden_copies() == []


def test_a_batch_roster_borrows_no_unplaced_instance():
    """A workspace's batch roster is its own instances only. Kill-mutation: admit ``workspace_id is None``
    again in ``batch/serve_wiring.py::_workspace_roster`` → the unplaced row joins the roster, red."""
    from agent_runtime.work.boards.batch.serve_wiring import _workspace_roster

    mine = mint_placed_instance("dev", placement="agent_1", workspace_id="ws_a")
    mint_placed_instance("dev", placement="agent_2", workspace_id="ws_b")
    mint_placed_instance("qa", placement="agent_3")  # standing in no workspace
    assert [member.instance_id for member in _workspace_roster("ws_a")] == [mine.id]
