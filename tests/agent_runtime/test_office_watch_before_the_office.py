"""A map opened before its workspace has an office hears the first agent placed there, and only who may read it does.

Row RT-PKG-HERMES-STOPS-SENDING-THE-WHOLE-FRAME-ONCE-ETERNIA-READS-EVERYTHING-BY-CALL. MEMBER and STRANGER are
paired accounts (``test_read_accounts``); the realm's workspace is MEMBER's to read.
"""

from __future__ import annotations

import pytest

from agent_runtime.office import OfficeStore
from agent_runtime.serve import MOST_OFFICES_TO_COME, OFFICE_SUBSCRIPTIONS, OFFICES_TO_COME, release_all
from agent_runtime.store import RealmStore, WorkspaceStore
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.agent_runtime.test_office_push_without_the_frame import _actor
from tests.agent_runtime.test_read_accounts import (  # noqa: F401 - fixtures
    MEMBER, STRANGER, TEAM, call, dev_persona, qa_persona, world)
from tests.waiting import wait_until

LATER = "ws_made_later"


@pytest.fixture(autouse=True)
def _released():
    yield
    for key in ("op", MEMBER, STRANGER):
        release_all(key)


def _watch(account, workspace_id, sink):
    return call(account, "runtime.office.subscribe", emit=sink.append, workspace_id=workspace_id)


def _place_agent(workspace_id, x=1.0):
    OfficeStore().upsert_actor_outcome(workspace_id, _actor(x), updated_by="operator")


def _give_to_the_realm(realm_id, workspace_id):
    realm, workspace = RealmStore().get(realm_id), WorkspaceStore().get(workspace_id)
    realm.workspace_ids = [*realm.workspace_ids, workspace_id]
    RealmStore().save(realm)
    workspace.realm_id = realm_id
    WorkspaceStore().save(workspace)


def _watches(account, workspace_id):
    return any(feed.watches(account, workspace_id) for feed in (OFFICE_SUBSCRIPTIONS, OFFICES_TO_COME))


def _patch(workspace_id):
    return {"jsonrpc": "2.0", "method": "runtime.office.patch", "params": {"workspace_id": workspace_id}}


@pytest.mark.parametrize("made_before", [False, True])
def test_the_first_agent_is_heard_by_a_map_opened_before_it(made_before):
    heard = []
    if made_before:
        seed_workspace_record(LATER)
    assert _watch(None, LATER, heard)["error"]["data"]["reason"] == "workspace_not_found"
    if not made_before:
        seed_workspace_record(LATER)
    _place_agent(LATER)
    assert heard == [_patch(LATER)]


@pytest.mark.parametrize("known_before", [False, True])
def test_a_workspace_that_becomes_somebody_elses_is_not_heard(world, known_before):
    """Watched while it was nobody's (not made yet) or open to every account; then it is the member's."""

    heard = {MEMBER: [], STRANGER: []}
    if known_before:
        seed_workspace_record(LATER)
        _place_agent(LATER)
    answers = [_watch(account, LATER, sink) for account, sink in heard.items()]
    assert all(("result" in answer) is known_before for answer in answers)
    if not known_before:
        seed_workspace_record(LATER)
    _give_to_the_realm(world["realm"], LATER)

    _place_agent(LATER, x=5.0)
    wait_until(lambda: heard[MEMBER] and not _watches(STRANGER, LATER), timeout=5)
    assert heard == {MEMBER: [_patch(LATER)], STRANGER: []}


def test_a_refused_watch_does_not_say_whether_the_workspace_exists(world):
    def answer(workspace_id):
        return str(_watch(STRANGER, workspace_id, [])).replace(workspace_id, "<id>")

    assert answer(TEAM) == answer("ws_nobody_here")
    assert not _watches(STRANGER, TEAM)


def test_made_up_ids_are_few_and_end_with_their_connection():
    ids = [f"ws_made_up_{n}" for n in range(MOST_OFFICES_TO_COME + 5)]
    for workspace_id in [*ids, "w" * 5000]:
        assert "error" in _watch(None, workspace_id, [])
    assert [i for i in ids if _watches("op", i)] == ids[-MOST_OFFICES_TO_COME:]
    assert not _watches("op", "w" * 5000)
    release_all("op")
    assert not OFFICES_TO_COME.has_subscribers()
