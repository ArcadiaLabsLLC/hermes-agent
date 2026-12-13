"""The Lens door's consumer: the serve's ``runtime.lens.*`` method answers what the feature behind the door decides.

Killing mutation (seen red): dropping the ``episode_has_no_chat`` refusal in ``lens.calls.answer_action`` -> the
approval goes through and the proposal reads ``approved``.
"""

from __future__ import annotations

from datetime import timedelta

from test_lens_exit_door import T0, _armed, _episode, _monitor, _rpc

from agent_runtime.lens import store_actions
from agent_runtime.lens.store_values import to_ms


def test_an_approval_with_no_chat_to_follow_up_in_is_refused(monkeypatch):
    store = _armed(_monitor(level="act"))
    proposed = store_actions.record_action(
        store, episode_id=_episode(1).id, monitor_id="status", turn_id="t1", tool="terminal",
        arguments={"command": "systemctl restart api"}, verdict="not_listed", decided_by="rules", result="proposed",
        why="not listed", undoable=False, created_ms=to_ms(T0))
    monkeypatch.setattr(store_actions, "wall_ms", lambda: to_ms(T0 + timedelta(hours=1)))

    approve = _rpc("runtime.lens.proposal.answer", {"action_id": proposed["action_id"], "decision": "approve"})
    assert approve["error"]["data"]["reason"] == "episode_has_no_chat"
    assert store_actions.action(store, proposed["action_id"])["result"] == "proposed"

    deny = _rpc("runtime.lens.proposal.answer", {"action_id": proposed["action_id"], "decision": "deny"})
    assert deny["result"]["result"] == "denied"
