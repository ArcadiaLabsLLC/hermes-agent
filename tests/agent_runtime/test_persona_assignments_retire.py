"""Persona instance retirement and the chat-pointer writer fences.

Split from one 5,169-line file so the per-file runner parallelises it
(FH-PREPUSH-TOUCHED-OVER-BUDGET-PERSONA-ASSIGNMENTS); shared helpers live in
``tests/agent_runtime/persona_assignments_helpers.py``.
"""

from __future__ import annotations
from agent_runtime.chats import add_instance, bind_chat

from agent_runtime.upstream_doors import session_record_row
from persistence.conversation.sessions import NewSession

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent_runtime.agents import persona_instance_path, persona_instances_archive_dir
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from hermes_cli.harness_parts.persona import (
    instance_commands,
    lifecycle_commands,
)
from tests.agent_runtime.chat_seed import agent_with_profile
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401
from tests.agent_runtime.persona_assignments_helpers import (
    _assignment_config,
    _persona,
)
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy
from agent_runtime.agents.identity.persona_assignments.steering import set_parents

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


# ---------------------------------------------------------------------------
# Instance end-of-life: `harness persona instance retire` (placement removal).
# The operator ruling — deleting a deliberate placement IS the instance's
# end-of-life — needs a sanctioned verb that archives the ROW (not an
# assignment), emits an evented mutation, guards a working agent, and drops the
# row from every instance-fed projection while leaving chat history on disk.
# ---------------------------------------------------------------------------


def _placement_instance(persona_id: str = "dev", placement_id: str = "scene_child_2_agent_1", display_name: str = "Dev (2)") -> PersonaInstance:
    return add_instance(PersonaInstanceStore(),
        persona_id=persona_id,
        placement_id=placement_id,
        display_name=display_name,
    )


def test_retire_archives_placement_row_and_emits_event(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    instance = _placement_instance()
    assert instance.id == "personainst_scene_child_2_agent_1"
    session_id = instance.default_chat_session_id
    assert session_id  # a real chat session pointer we must NOT destroy

    result = store.retire(instance.id, reason="placement deleted", requested_by="operator")

    # Row left the live dir ...
    assert not persona_instance_path(instance.id).exists()
    assert instance.id not in {row.id for row in store.list_all()}
    # ... and landed in the archive (never deleted); its session pointer survives.
    # The receipts subdirectory is excluded, because it does not hold ROWS. H-H5
    # writes the retire's own outcome to ``<ts>_retire/receipts/<id>.json`` —
    # the same basename, one directory down — so this recursive glob began
    # answering 2 for a single archived row. The guarantee here was always "the
    # row landed exactly once and was never deleted", and a receipt is not a
    # row; the repair is to say which files count, not to loosen the count.
    # Every PRODUCTION reader of this archive already excludes it structurally,
    # by exact child path (``_retired_persona_instance_archive_path``) or by a
    # non-recursive ``*.json`` glob inside the batch
    # (``retired_persona_instance_ids``) — which is the whole reason the receipt
    # lives in a subdirectory rather than beside the row, where it would have
    # minted a phantom retirement tombstone.
    archived = [
        path
        for path in persona_instances_archive_dir().rglob(f"{instance.id}.json")
        if path.parent.name != "receipts"
    ]
    assert len(archived) == 1
    archived_payload = json.loads(archived[0].read_text(encoding="utf-8"))
    assert archived_payload["default_chat_session_id"] == session_id
    assert Path(result["archive_path"]) == archived[0]
    assert result["persona_id"] == "dev"

    events = [event for event in EventLog().tail(50) if event.type == "persona_instance.retired"]
    assert len(events) == 1
    payload = events[0].payload
    assert payload["persona_instance_id"] == instance.id
    assert payload["reason"] == "placement deleted"
    assert payload["requested_by"] == "operator"
    assert payload["persona_id"] == "dev"


def test_retire_releases_child_backlinks_without_clearing_child_context(
    isolate_agent_runtime_root,
):
    store = PersonaInstanceStore()
    retiring = _placement_instance(
        persona_id="neko_supervisor",
        placement_id="lead_retiring_agent_2",
        display_name="Retiring lead",
    )
    remaining = _placement_instance(
        persona_id="neko_supervisor",
        placement_id="lead_remaining_agent_2",
        display_name="Remaining lead",
    )
    child = _placement_instance(
        persona_id="dev",
        placement_id="dev_child_agent_2",
        display_name="Dev child",
    )
    child = set_parents(
        store,
        child.id,
        [retiring.id, remaining.id],
        goal_id="goal_live",
    )

    store.retire(retiring.id, reason="placement deleted")

    child = store.get(child.id)
    assert child.steered_by == [remaining.id]
    assert child.goal_id == "goal_live"
    # The goal is a correlation id, never a task binding (RT-TASK-BOUND-VOCABULARY).
    assert child.mode != "task_bound"


def test_retire_last_parent_preserves_child_mission_context(
    isolate_agent_runtime_root,
):
    store = PersonaInstanceStore()
    retiring = _placement_instance(
        persona_id="neko_supervisor",
        placement_id="lead_only_agent_2",
        display_name="Only lead",
    )
    child = _placement_instance(
        persona_id="dev",
        placement_id="dev_only_child_agent_2",
        display_name="Dev child",
    )
    child = set_parents(store, child.id, [retiring.id], goal_id="goal_live")

    store.retire(retiring.id, reason="placement deleted")

    child = store.get(child.id)
    assert child.steered_by == []
    assert child.goal_id == "goal_live"
    # The goal is a correlation id, never a task binding (RT-TASK-BOUND-VOCABULARY).
    assert child.mode != "task_bound"


def test_retired_placement_cannot_be_resurrected_from_its_saved_chat(
    isolate_agent_runtime_root,
):
    from agent_runtime.agents import RetiredPersonaInstanceError

    store = PersonaInstanceStore()
    instance = _placement_instance(placement_id="dev_agent_2")
    session_id = instance.default_chat_session_id
    assert session_id

    result = store.retire(instance.id, reason="placement deleted")

    with pytest.raises(RetiredPersonaInstanceError) as excinfo:
        bind_chat(store,
            persona_id=instance.persona_id,
            persona_instance_id=instance.id,
            session_id=session_id,
        )

    assert excinfo.value.persona_instance_id == instance.id
    assert excinfo.value.archive_path == Path(result["archive_path"])
    assert not persona_instance_path(instance.id).exists()
    assert instance.id not in {row.id for row in store.list_all()}


def test_a_chat_made_on_the_session_owner_names_no_retired_or_unknown_agent(
    isolate_agent_runtime_root, recorded_owner,  # noqa: F811
):
    from agent_runtime.chats import ConversationOwnerError

    home, agent = agent_with_profile("neko")
    assert recorded_owner.create_chat(home, agent.id, title="t", request_id="live")
    PersonaInstanceStore().retire(agent.id, reason="placement deleted")
    # MUTATION: stamp without asking ``profile_agent`` and both are taken.
    for request, named in enumerate((agent.id, "personainst_nobody")):
        with pytest.raises(ConversationOwnerError, match="persona_instance_not_found"):
            recorded_owner.create_chat(home, named, title="t", request_id=str(request))


def test_retirement_is_answerable_read_only_before_anything_is_written(
    isolate_agent_runtime_root,
):
    """``open_chat`` answers "is this target retired?" only by RAISING, which is
    too late for a caller whose durable writes come first (the chat mint created
    and titled a session row, then bound). The same rule — no live row PLUS a
    ``*_retire`` tombstone — is available as a read-only predicate, and the rule
    itself has exactly one home: ``open_chat`` asks the predicate too."""

    store = PersonaInstanceStore()
    live = _placement_instance(placement_id="dev_agent_3")
    retired = _placement_instance(placement_id="dev_agent_2")
    result = store.retire(retired.id, reason="placement deleted")

    assert str(store.retired_instance_archive_path(retired.id)) == result["archive_path"]
    # A live placement is never a tombstone, and neither is an id that never
    # existed — retirement is absence PLUS a tombstone, not absence alone, or
    # every first-ever mint in the product would refuse.
    assert store.retired_instance_archive_path(live.id) is None
    assert store.retired_instance_archive_path("personainst_never_placed") is None
    assert store.retired_instance_archive_path(None) is None
    # The predicate is READ-ONLY: asking must not resurrect, create, or evict.
    assert {row.id for row in store.list_all()} == {live.id}
    # ``persona_id`` resolves a caller-supplied id through the same derivation
    # ``open_chat`` uses, so a drifted actor token gets the same answer.
    assert str(
        store.retired_instance_archive_path(f"persona_{retired.id}", persona_id="dev")
    ) == result["archive_path"]


def test_a_live_row_outranks_a_stale_retire_tombstone_for_the_same_id(
    isolate_agent_runtime_root,
):
    """The predicate's live-row-wins branch, pinned on a CONSTRUCTED state.

    No public verb can produce this state today: ``retire`` archives the row in
    the same breath as it writes the tombstone, so live-row-AND-tombstone is
    unreachable through the store's API — which is exactly why this branch
    survives every realistic scenario untested and reads like dead weight to
    the next person holding a knife.

    It is armor for the verb this design invites next. Tombstones are permanent,
    so an un-retire / re-placement that writes an id back into the live roster
    would leave precisely this shape behind — and a predicate that consulted
    only the archive would then call that live placement retired and refuse
    every chat it ever opened. So the state is built by hand: the archived row
    put back on disk, the tombstone deliberately left where it is.
    """


    store = PersonaInstanceStore()
    retired = _placement_instance(placement_id="dev_agent_2")
    result = store.retire(retired.id, reason="placement deleted")
    tombstone = Path(result["archive_path"])
    assert str(store.retired_instance_archive_path(retired.id)) == result["archive_path"]

    live_path = persona_instance_path(retired.id)
    live_path.parent.mkdir(parents=True, exist_ok=True)
    live_path.write_text(tombstone.read_text(encoding="utf-8"), encoding="utf-8")

    # Both facts hold at once now, and the LIVE one is the one that decides.
    assert store.get(retired.id).id == retired.id
    assert tombstone.is_file(), "the tombstone must survive for this to prove anything"
    assert store.retired_instance_archive_path(retired.id) is None

def test_assert_bindable_answers_the_binds_refusals_without_writing(
    isolate_agent_runtime_root,
):
    """The seam that lets a lane refuse BEFORE its first durable write.

    ``open_chat`` answers "may this bind happen?" only by raising at the end
    of whatever the caller already did, which is why a mint could reach it
    with a titled session row already on disk. Same refusals, same typed
    error, same canonical target id — asserted without touching the store."""

    from agent_runtime.agents import RetiredPersonaInstanceError

    store = PersonaInstanceStore()
    live = _placement_instance(placement_id="dev_agent_2")

    # A live placement is bindable, and the canonical id comes back once.
    assert store.assert_bindable(persona_id="dev", persona_instance_id=live.id) == live.id
    # A first-ever canonical channel is bindable too: retirement is the
    # ABSENCE of a live row PLUS a tombstone, never absence alone.
    assert store.assert_bindable(persona_id="qa") == "personainst_qa"
    assert not persona_instance_path("personainst_qa").exists()

    # A sibling's session is the same ValueError the bind raises.
    with pytest.raises(ValueError):
        store.assert_bindable(
            persona_id="dev",
            persona_instance_id="personainst_dev",
            session_id=f"persona_chat_{live.id}_abcdef123456",
        )

    archived = store.retire(live.id, reason="placement deleted")
    with pytest.raises(RetiredPersonaInstanceError) as excinfo:
        store.assert_bindable(persona_id="dev", persona_instance_id=live.id)
    assert excinfo.value.persona_instance_id == live.id
    assert str(excinfo.value.archive_path) == archived["archive_path"]
    # …and the refusal never revived the row it refused.
    assert live.id not in {row.id for row in PersonaInstanceStore().list_all()}


def test_open_chat_cli_reports_a_retired_root_as_retired_not_unknown(
    monkeypatch,
    capsys,
    isolate_agent_runtime_root,
):
    from hermes_cli.harness_parts.persona import chat_commands
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    instance = _placement_instance(placement_id="dev_agent_2")
    session_id = instance.default_chat_session_id
    assert session_id
    PersonaInstanceStore().retire(instance.id, reason="placement deleted")

    code = chat_commands._cmd_persona_instance_open_chat(
        Namespace(
            persona_id=instance.persona_id,
            session_id=session_id,
            add_instance=False,
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    # `retired_persona_instance`, not `unknown_chat_session`. Retiring a
    # placement archives the row and deliberately PRESERVES its chat on disk,
    # so re-opening that thread has a typed end-of-life answer: the tombstone
    # path and "history preserved". "unknown chat session" named the wrong
    # fact (the root is known; its owner ended) and offered the wrong next
    # step. The genuinely-unknown case is a different case, pinned below.
    assert payload["persona_instance_id"] == instance.id
    assert payload["history_preserved"] is True
    assert payload["error_kind"] == "retired_persona_instance"
    assert instance.id not in {
        row.id for row in PersonaInstanceStore().list_all()
    }


def test_open_chat_cli_still_rejects_a_genuinely_unknown_root(
    monkeypatch,
    capsys,
    isolate_agent_runtime_root,
):
    """The case `unknown_chat_session` is actually for, kept distinct.

    A LIVE instance whose named root was never persisted: nothing was
    retired, nothing has an archive to point at, and "open a server-minted
    chat root before sending" is the right next step. The retirement
    pre-flight must not swallow it."""

    from hermes_cli.harness_parts.persona import chat_commands
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    instance = _placement_instance(placement_id="dev_agent_3")
    assert instance.id in {row.id for row in PersonaInstanceStore().list_all()}

    code = chat_commands._cmd_persona_instance_open_chat(
        Namespace(
            persona_id=instance.persona_id,
            session_id=f"persona_chat_{instance.id}_abcdef123456",
            add_instance=False,
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error_kind"] == "unknown_chat_session"


def test_an_old_hidden_copy_retires_and_stays_retired(isolate_agent_runtime_root):
    """The canonical guard left with the mint (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT): an old
    hidden copy retires like any instance, and the archive refuses a later bind onto its id."""
    from agent_runtime.agents import RetiredPersonaInstanceError

    store = PersonaInstanceStore()
    canonical = mint_hidden_copy(store=store, persona=_persona("dev"))
    store.retire(canonical.id)
    assert not persona_instance_path(canonical.id).exists()
    with pytest.raises(RetiredPersonaInstanceError):
        bind_chat(store, persona_id="dev", session_id=f"persona_chat_{canonical.id}_0123456789ab")


def test_retire_refuses_missing_instance(isolate_agent_runtime_root):
    from agent_runtime.agents import PersonaInstanceRetireError

    with pytest.raises(PersonaInstanceRetireError) as excinfo:
        PersonaInstanceStore().retire("personainst_does_not_exist")
    assert excinfo.value.code == "not_found"


def test_retire_cli_happy_path_archives_row(monkeypatch, isolate_agent_runtime_root):
    from argparse import Namespace


    cfg = _assignment_config()
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    instance = _placement_instance()

    code = instance_commands._cmd_persona_instance_retire(
        Namespace(
            persona_instance_id=instance.id,
            reason="placement deleted",
            requested_by="operator",
            coordinator_id=None,
            json=True,
        )
    )

    assert code == 0
    assert not persona_instance_path(instance.id).exists()
    assert instance.id not in {row.id for row in PersonaInstanceStore().list_all()}


def test_retire_cli_coordinator_operator_placed_needs_confirm(monkeypatch, capsys, isolate_agent_runtime_root):
    from argparse import Namespace

    cfg = _assignment_config()
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    # A placement dropped by the operator is not owned by a coordinator, so a
    # coordinator cannot end-of-life it (KILL_ACTIONS gate -> operator confirm).
    instance = _placement_instance()

    code = instance_commands._cmd_persona_instance_retire(
        Namespace(
            persona_instance_id=instance.id,
            reason="coordinator tried retiring operator placement",
            requested_by="coordinator:neko_supervisor",
            coordinator_id="neko_supervisor",
            json=True,
        )
    )

    assert code == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "needs_operator_confirm"


# ── how many paths may move an instance's chat pointers ─────────────────────
#
# ``clear_chat_session_binding`` used to claim "every unbind … goes through
# here so a stale binding can never be cleared silently by one path and loudly
# by another". Since ``b912cce88a`` that was false: ``rollback_chat_root_bind``
# nulls the same two fields and emits no ``chat_binding_cleared``.
#
# The claim was corrected rather than made true, because the retraction cannot
# route through the clear without losing two properties it needs (restores
# instead of clearing, must not raise inside a failure handler) — the argument
# is spelled out in ``clear_chat_session_binding``'s docstring.
#
# A corrected sentence is only worth what enforces it, so this is the fence: a
# prose claim about "two paths" is checkable only if the count is checked. It
# reads the module's AST rather than grepping, so a rename or a reformat does
# not silently widen it.


def _chat_pointer_writers() -> dict[str, set[str]]:
    """Every function in ``persona_assignments`` that assigns a chat pointer.

    Maps function name -> the pointer fields it writes. Attribute targets only
    (``<something>.default_chat_session_id = …``): the local rebinds inside the
    module's own helpers are not writes to a row.
    """

    import ast

    from agent_runtime.agents import persona_assignments

    pointers = {"default_chat_session_id"}
    # The package's modules, each parsed on its own (the file became a package).
    package_dir = Path(persona_assignments.__file__).parent
    # The bind is chats' (``chat_bind``, owner ruling 2026-12-21); the fence still counts it.
    from agent_runtime.chats.sessions import chat_bind

    paths = [*sorted(package_dir.glob("*.py")), Path(chat_bind.__file__)]
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in paths]
    writers: dict[str, set[str]] = {}
    for node in (node for tree in trees for node in ast.walk(tree)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for inner in ast.walk(node):
            # ``AnnAssign``/``AugAssign`` too, not just ``Assign``: a gate that
            # only recognises one assignment node is a gate a third path walks
            # past by writing ``instance.default_chat_session_id: str | None = None``.
            if isinstance(inner, ast.Assign):
                targets = list(inner.targets)
            elif isinstance(inner, (ast.AnnAssign, ast.AugAssign)):
                targets = [inner.target]
            else:
                continue
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr in pointers:
                    writers.setdefault(node.name, set()).add(target.attr)
    return writers


def test_only_two_paths_may_move_an_instances_chat_pointers():
    """One bind, one clear, one restore — and the module says which is which.

    If a THIRD unbind path appears, this fails and names it. That is the whole
    point: the docstring in ``clear_chat_session_binding`` now enumerates the
    exception instead of denying it, and an enumeration nobody counts drifts
    back into the sentence it replaced within one commit.

    A new writer is not automatically wrong — it is unreviewed. The cure is to
    decide whether it belongs behind ``clear_chat_session_binding`` (a stale
    binding being reaped) or beside ``rollback_chat_root_bind`` (a bind this
    same lane made being retracted), say so in that docstring, and add it here.
    """

    writers = _chat_pointer_writers()
    assert "bind_chat" in writers  # THE bind: the root it is opening
    assert set(writers) <= {
        "bind_chat",
        # THE clear: nulls only pointers matching one session id, demotes the
        # mode, and emits ``persona_instance.chat_binding_cleared``.
        "clear_chat_session_binding",
        # THE retraction: restores the pre-bind values (which may be ``None``),
        # keyed on the root identity it bound, and never raises.
        "rollback_chat_root_bind",
    }


def test_persona_chat_delete_takes_the_compression_lineage_with_a_real_session_db(
    monkeypatch, capsys, isolate_agent_runtime_root, tmp_path
):
    """A real SessionDB goes through ``session_extensions.delete_compression_lineage``:
    the root's compression continuation leaves with it, an explicit branch stays."""
    from agent_runtime.chat_verbs import chat_delete
    from agent_runtime.chats import create_operator_chat
    from agent_runtime.chats.sessions import open_chat
    from hermes_cli.harness_parts.persona import chat_commands
    from tests._downstream.state_db_scope import open_test_store

    cfg = _assignment_config()
    db = open_test_store(tmp_path / "state.db")
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: cfg)
    monkeypatch.setattr(chat_delete, "default_persona_session_db", lambda: db)
    monkeypatch.setattr(open_chat, "default_persona_session_db", lambda: db)

    instance = create_operator_chat(
        PersonaInstanceStore(),
        persona_id="profile_reviewer",
        display_name="Reviewer",
    )
    root = instance.default_chat_session_id
    db.sessions.create(NewSession(session_id=root, source="agent_runtime_persona_chat"))
    db.sessions.end(root, "compression")
    db.sessions.create(NewSession(session_id="tip", source="agent_runtime_persona_chat", parent_session_id=root))
    db.sessions.create(
        NewSession(
            session_id="branch",
            source="agent_runtime_persona_chat",
            parent_session_id=root,
            model_config={"_branched_from": root},
        )
    )

    code = chat_commands._cmd_persona_chat_delete(
        SimpleNamespace(
            session_id=root,
            persona_id=instance.persona_id,
            persona_instance_id=instance.id,
            requested_by="test",
            json=True,
        )
    )

    assert code == 0, capsys.readouterr()
    assert session_record_row(db, root) is None
    assert session_record_row(db, "tip") is None
    assert session_record_row(db, "branch")["parent_session_id"] is None
