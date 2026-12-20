"""The realms door, used the way Eternia uses it: through the serve's ``runtime.realm.*`` methods.

Each test names the mutation that turns it red (``Kill:``).
"""

from __future__ import annotations

import pytest

from tests.agent_runtime.realm_reviews import reviewed
from agent_runtime.serve import serve_rpc
from agent_runtime.board import BoardStore
from agent_runtime.board import defaults as board_models
from agent_runtime.realm_kit import read_realm_revocation
from agent_runtime.store import RealmStore
from tests.agent_runtime.test_workspace_move_out_of_server_realm import _shared_workspace, _Team


def _call(method: str, params: dict) -> dict:
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "door", "method": method, "params": reviewed(method, params)})
    assert "error" not in reply, reply
    return reply["result"]


def test_a_pull_keeps_a_members_unpublished_edit_and_takes_a_teammates_new_card(tmp_path, monkeypatch):
    """Bob retitles the shared card without publishing; Alice adds a card and publishes; Bob's pull brings
    Alice's card in and leaves his own title alone.

    Kill: drop ``PullAction.KEEP_LOCAL`` from ``board_sync._CARD_ARMS`` -> Bob's pull fails on his own edit."""
    team = _Team(tmp_path, monkeypatch)
    shared, workspace = _shared_workspace(team)
    board_id = board_models.default_board_id(workspace.id)
    team.be("bob")
    (seeded,) = BoardStore().list_cards(board_id)
    BoardStore().edit_card(seeded.card_id, title="Ship it Friday")
    team.be("alice")
    BoardStore().add_card(workspace_id=workspace.id, title="Write the notes")
    _call("runtime.realm.sync.publish", {"realm_id": shared.id, "yes": True})

    team.be("bob")
    _call("runtime.realm.sync.pull", {"realm_id": shared.id})

    assert sorted(card.title for card in BoardStore().list_cards(board_id)) == ["Ship it Friday", "Write the notes"]


@pytest.mark.parametrize(("reason", "local"), [("membership_kicked", True), ("realms.git_host_unbound", False)])
def test_losing_access_makes_the_realm_local_and_a_git_host_refusal_keeps_it_bound(reason, local):
    """Kill: route ``realm_mark_revoked`` on ``HOST_STATE_REASONS`` instead of ``MEMBER_ACCESS_REASONS`` ->
    the kicked member's realm stays bound and the host refusal turns the realm local."""
    realm = RealmStore().create(name="Team", server_id="srv_team", realm_id="realm_team")

    result = _call("runtime.realm.revoked", {"realm_id": realm.id, "reason": reason})

    assert result["became_local"] is local
    assert RealmStore().get(realm.id).server_id == (None if local else "srv_team")
    assert (read_realm_revocation(realm.id) is None) is local
