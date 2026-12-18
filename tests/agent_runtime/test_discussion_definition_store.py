"""Real SQLite authoring tests; no mocks of transactions or template records."""
from __future__ import annotations

import multiprocessing
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from agent_runtime.discussions import DefinitionKind, DefinitionStore
from agent_runtime.discussions import MAX_REVISION, DefinitionError
from tests.agent_runtime.test_discussion_definitions import table_value


def access(workspace):
    from agent_runtime.discussions import DefinitionAccess
    return DefinitionAccess("install_A", "a"*64, workspace, True, lambda: True)


def write_definition(store, kind, action, workspace, target, **fields):
    from uuid import uuid4
    scope = access(workspace)
    params = {"workspace_id": workspace, kind + "_id": target, "idempotency_key": uuid4().hex, **fields}
    outcome, _ = store.edit(scope, kind, action, params)
    if action == "delete":
        return outcome["deleted"]["revision"]
    return store.get(scope, kind, workspace, target)


@pytest.fixture
def store(tmp_path):
    return DefinitionStore(tmp_path / "owned" / "state.db")


def preset_value(count=2):
    return {"name":"Engineering recipe", "preferred_capacity":"auto", "configuration":table_value(count)["configuration"]}


def test_preset_save_ack_replay_is_scoped_exact_and_cannot_resurrect(store):
    spec = preset_value()
    first = write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=0, spec=spec)
    with pytest.raises(DefinitionError, match="stale_revision"):
        write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=0, spec=spec)
    changed = {**spec, "name": "Changed"}
    with pytest.raises(DefinitionError, match="stale_revision"):
        write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=0, spec=changed)
    second = write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=1, spec=changed)
    assert second.revision == first.revision + 1
    write_definition(store, 'preset', 'delete', 'ws', 'recipe', expect_revision=second.revision)
    with pytest.raises(DefinitionError, match="stale_revision"):
        write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=1, spec=changed)


def test_constructor_and_rejected_requests_do_not_create_storage(tmp_path):
    store = DefinitionStore(tmp_path / "not-created" / "state.db")
    assert not store.db_path.exists()
    invalid = table_value()
    invalid["capacity"] = True
    with pytest.raises(DefinitionError):
        write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=invalid)
    assert not store.db_path.parent.exists()
    with pytest.raises(DefinitionError, match="absolute_database_path_required"):
        DefinitionStore("relative/state.db")


def test_create_update_cas_and_reopen_preserve_data(store):
    original = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value())
    changed = table_value()
    changed["name"] = "Changed"
    updated = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=original.revision, spec=changed)
    assert updated.definition_id == original.definition_id
    assert updated.revision == original.revision + 1
    with pytest.raises(DefinitionError, match="stale_revision"):
        write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=original.revision, spec=table_value())
    assert DefinitionStore(store.db_path).get(access('ws'), 'table', 'ws', 'table') == updated


def test_preset_load_and_revert_are_revisioned_copies_not_live_links(store):
    table = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value(2, 4))
    preset = write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=0, spec=preset_value(3))
    loaded = write_definition(store, 'table', 'load_preset', 'ws', 'table', expect_preset_revision=preset.revision, preset_id='recipe', expect_revision=table.revision)
    assert not loaded.preset_modified
    assert loaded.spec.transform == table.spec.transform
    assert loaded.spec.capacity == table.spec.capacity and loaded.spec.name == table.spec.name
    assert loaded.preset_origin.revision == preset.revision
    edited = loaded.spec.to_dict()
    edited["configuration"]["settings"]["rounds"] = 1
    changed = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=loaded.revision, spec=edited)
    assert changed.preset_modified
    source_update = write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=preset.revision, spec=preset_value(4))
    write_definition(store, 'preset', 'delete', 'ws', 'recipe', expect_revision=source_update.revision)
    assert store.get(access('ws'), 'table', 'ws', 'table') == changed
    reverted = write_definition(store, 'table', 'revert', 'ws', 'table', expect_revision=changed.revision)
    assert reverted.spec.configuration == loaded.spec.configuration
    assert not reverted.preset_modified
    assert reverted.preset_origin == loaded.preset_origin


def test_oversized_or_stale_preset_load_is_all_or_nothing(store):
    table = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value(2, 4))
    preset = write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=0, spec=preset_value(5))
    with pytest.raises(DefinitionError, match="capacity_exceeded"):
        write_definition(store, 'table', 'load_preset', 'ws', 'table', expect_preset_revision=preset.revision, preset_id='recipe', expect_revision=table.revision)
    assert store.get(access('ws'), 'table', 'ws', 'table') == table
    preset = write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=preset.revision, spec=preset_value(3))
    with pytest.raises(DefinitionError, match="stale_revision"):
        write_definition(store, 'table', 'load_preset', 'ws', 'table', expect_preset_revision=preset.revision - 1, preset_id='recipe', expect_revision=table.revision)
    assert store.get(access('ws'), 'table', 'ws', 'table') == table
    loaded = write_definition(store, 'table', 'load_preset', 'ws', 'table', expect_preset_revision=preset.revision, preset_id='recipe', expect_revision=table.revision)
    assert len(loaded.spec.configuration.participants) == 3  # Positive control.


def test_shrink_then_revert_requires_room_for_the_saved_recipe(store):
    t = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value(4, 4))
    p = write_definition(store, 'preset', 'save', 'ws', 'recipe', expect_revision=0, spec=preset_value(4))
    t = write_definition(store, 'table', 'load_preset', 'ws', 'table', expect_preset_revision=p.revision, preset_id='recipe', expect_revision=t.revision)
    t = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=t.revision, spec=table_value(2, 2))
    with pytest.raises(DefinitionError, match="capacity_exceeded"):
        write_definition(store, 'table', 'revert', 'ws', 'table', expect_revision=t.revision)
    assert store.get(access('ws'), 'table', 'ws', 'table') == t


def test_delete_tombstones_cannot_be_resurrected_by_old_clients(store):
    t = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value())
    tombstone_revision = write_definition(store, DefinitionKind.TABLE, 'delete', 'ws', 'table', expect_revision=t.revision)
    for expected in (0, t.revision, tombstone_revision):
        reason = "definition_deleted" if expected == tombstone_revision else "stale_revision"
        with pytest.raises(DefinitionError, match=reason):
            write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=expected, spec=table_value())
    assert not store.list(access('ws'), 'table', 'ws').records
    with pytest.raises(DefinitionError, match="definition_deleted"):
        store.get(access('ws'), 'table', 'ws', 'table')
    assert write_definition(store, 'table', 'save', 'ws', 'new_table', expect_revision=0, spec=table_value()).definition_id == "new_table"


def test_workspace_and_kind_are_part_of_the_storage_key(store):
    left = write_definition(store, 'table', 'save', 'left', 'same', expect_revision=0, spec=table_value())
    right_data = table_value()
    right_data["name"] = "Right"
    right = write_definition(store, 'table', 'save', 'right', 'same', expect_revision=0, spec=right_data)
    preset = write_definition(store, 'preset', 'save', 'left', 'same', expect_revision=0, spec=preset_value())
    assert store.list(access('left'), 'table', 'left').records == (left,)
    assert store.list(access('right'), 'table', 'right').records == (right,)
    assert store.list(access('left'), 'preset', 'left').records == (preset,)
    with pytest.raises(DefinitionError, match="definition_not_found"):
        write_definition(store, 'table', 'load_preset', 'right', 'same', expect_preset_revision=1, preset_id='same', expect_revision=right.revision)


def test_paging_is_bounded_and_does_not_reintroduce_deleted_rows(store):
    rows = [write_definition(store, 'table', 'save', 'ws', f'table_{i}', expect_revision=0, spec=table_value()) for i in range(5)]
    write_definition(store, 'table', 'delete', 'ws', 'table_2', expect_revision=rows[2].revision)
    first = store.list(access('ws'), 'table', 'ws', limit=2)
    second = store.list(access('ws'), 'table', 'ws', limit=2, after=first.next_cursor)
    assert [r.definition_id for r in first.records + second.records] == ["table_0","table_1","table_3","table_4"]
    assert second.next_cursor is None
    for invalid in (0, 101, True, 1.0):
        with pytest.raises(DefinitionError, match="invalid_limit"):
            store.list(access('ws'), 'table', 'ws', limit=invalid)


@pytest.mark.parametrize("expected", [True, False, 1.0, "1", -1, 2**53])
def test_revision_inputs_are_lossless_json_integers(store, expected):
    with pytest.raises(DefinitionError, match="invalid_revision"):
        write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=expected, spec=table_value())
    assert not store.db_path.exists()


def test_unknown_rows_and_revision_exhaustion_are_not_overwrites(store):
    with pytest.raises(DefinitionError, match="definition_not_found"):
        write_definition(store, 'table', 'save', 'ws', 'missing', expect_revision=2, spec=table_value())
    original = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value())
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        conn.execute("UPDATE mc_discussion_definitions SET revision=?", (MAX_REVISION,))
    for mutate in (
        lambda: write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=MAX_REVISION, spec=table_value()),
        lambda: write_definition(store, 'table', 'delete', 'ws', 'table', expect_revision=MAX_REVISION),
    ):
        with pytest.raises(DefinitionError, match="revision_exhausted"):
            mutate()
    assert store.get(access('ws'), 'table', 'ws', 'table').spec == original.spec


def test_database_abort_rolls_back_revision_and_contents(store):
    original = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value())
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        conn.execute("""CREATE TRIGGER reject_definition BEFORE UPDATE ON mc_discussion_definitions
                        BEGIN SELECT RAISE(ABORT,'injected-storage-failure'); END""")
    changed = table_value()
    changed["name"] = "New"
    with pytest.raises(sqlite3.IntegrityError, match="injected-storage-failure"):
        write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=original.revision, spec=changed)
    assert store.get(access('ws'), 'table', 'ws', 'table') == original
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        conn.execute("DROP TRIGGER reject_definition")
    assert write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=original.revision, spec=changed).spec.name == "New"


def test_owned_database_does_not_follow_ambient_profile_changes(tmp_path, monkeypatch):
    a = DefinitionStore(tmp_path / "a" / "state.db")
    b = DefinitionStore(tmp_path / "b" / "state.db")
    for home in ("a", "b", "a"):
        monkeypatch.setenv("HERMES_HOME", str(tmp_path / home))
        write_definition(a, 'table', 'save', 'ws', f'table_{home}', expect_revision=0 if home == 'b' else 1 if a.db_path.exists() else 0, spec=table_value())
    write_definition(b, 'table', 'save', 'ws', 'table_b', expect_revision=0, spec=table_value())
    assert {r.definition_id for r in a.list(access('ws'), 'table', 'ws').records} == {"table_a", "table_b"}
    assert {r.definition_id for r in b.list(access('ws'), 'table', 'ws').records} == {"table_b"}
    assert a.get(access('ws'), 'table', 'ws', 'table_a').revision == 2


def test_shared_session_database_and_future_schema_are_preserved(store):
    from tests._downstream.state_db_scope import open_test_store

    db = open_test_store(db_path=store.db_path)
    try:
        with closing(sqlite3.connect(store.db_path)) as conn:
            before = conn.execute("PRAGMA user_version").fetchone()[0]
            sessions = conn.execute("SELECT count(*) FROM sessions").fetchone()[0]
        original = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value())
        with closing(sqlite3.connect(store.db_path)) as conn, conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == before
            assert conn.execute("SELECT count(*) FROM sessions").fetchone()[0] == sessions
            conn.execute("UPDATE mc_discussion_schema SET version=3")
        with pytest.raises(DefinitionError, match="unsupported_schema"):
            write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=original.revision, spec=table_value())
        with closing(sqlite3.connect(store.db_path)) as conn:
            assert conn.execute("SELECT revision FROM mc_discussion_definitions").fetchone()[0] == original.revision
            assert conn.execute("SELECT version FROM mc_discussion_schema").fetchone()[0] == 3
    finally:
        db.close()


def test_corrupt_stored_definitions_do_not_look_like_an_empty_list(store):
    write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value())
    with closing(sqlite3.connect(store.db_path)) as conn, conn:
        conn.execute("UPDATE mc_discussion_definitions SET document='{}'")
    with pytest.raises(DefinitionError, match="corrupt_definition"):
        store.list(access('ws'), 'table', 'ws')


def _competing_writer(db_path, start, result, label):
    # Separate interpreter/process and real independent SQLite connection.
    if not start.wait(8):
        result.put("barrier_timeout")
        return
    value = table_value()
    value["name"] = label
    try:
        record = write_definition(DefinitionStore(Path(db_path)), 'table', 'save', 'ws', 'table', expect_revision=1, spec=value)
        result.put(("saved", record.spec.name, record.revision))
    except DefinitionError as error:
        result.put((error.reason, label))


def test_two_processes_with_same_revision_have_exactly_one_winner(store):
    original = write_definition(store, 'table', 'save', 'ws', 'table', expect_revision=0, spec=table_value())
    context = multiprocessing.get_context("spawn")
    start, results = context.Event(), context.Queue()
    processes = [context.Process(target=_competing_writer, args=(str(store.db_path), start, results, label)) for label in ("Left", "Right")]
    try:
        for process in processes:
            process.start()
        start.set()
        outcomes = [results.get(timeout=8) for _ in processes]
        for process in processes:
            process.join(timeout=3)
            assert process.exitcode == 0
        assert sorted(row[0] for row in outcomes) == ["saved", "stale_revision"]
        winner = next(row for row in outcomes if row[0] == "saved")
        stored = store.get(access('ws'), 'table', 'ws', 'table')
        assert stored.spec.name == winner[1] and stored.revision == original.revision + 1
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
            if process.pid is not None:
                process.join(timeout=3)
        results.close()
        results.join_thread()
