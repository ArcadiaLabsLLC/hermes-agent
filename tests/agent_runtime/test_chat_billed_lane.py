"""A chat names the exact account or plan lane Hermes bills, even when two lanes share a label
(RT-FU-A-CHATS-USAGE-NAMES-THE-EXACT-BILLED-LANE).

Consumer doors: ``runtime.operator.conversation.models`` ``facts.billed_lane`` (the pre-send warning) and a
turn's stored ``provider_usage.billed_lanes`` (what a finished turn spent). Both read the same lane: a
``provider_usage`` account ``id``, never a display name. Killing mutations at the ``MUTATION:`` lines of
``agent_runtime/providers/billed_lane.py``, ``agent_runtime/chat_turn/record/turn_usage.py`` and
``agent_runtime/chat_turn/engine/operator_turn_runtime.py``."""
import json
import time
from types import SimpleNamespace

from tests.agent_runtime.test_instance_conversation_owner import chat_head  # noqa: F401 (autouse)
from tests.agent_runtime.test_operator_session_inspection import inspect, target
from tests.agent_runtime.test_operator_session_models import catalog  # noqa: F401
from tests.agent_runtime.test_serve_rpc_open_chat import placed_agent, qa_persona  # noqa: F401


def _row(i, token, **extra):
    return {"id": f"e{i}", "label": "work", "auth_type": "api_key", "priority": i, "source": "manual",
            "access_token": token, **extra}


def _pool(*rows):
    from hermes_constants import get_hermes_home

    (get_hermes_home() / "auth.json").write_text(json.dumps({"version": 1, "credential_pool": {"deepseek": list(rows)}}))


def _facts(params):
    return inspect("models", params)["result"]["facts"]


def test_two_lanes_of_one_label_are_billed_by_their_own_account_ids(placed_agent, catalog):
    _pool(_row(0, "tok-a"), _row(1, "tok-b"))
    params = target(placed_agent["persona_instance_id"])
    assert _facts(params)["billed_lane"] == {"state": "unattributed", "reason": "no_model"}

    flash = '["deepseek","deepseek-flash"]'
    assert "result" in inspect("model.select", {**params, "model_id": flash, "scope": "conversation"})
    facts = _facts(params)
    first, second = [account["id"] for account in facts["provider_usage"]["deepseek"]["accounts"]]
    assert first != second
    assert facts["billed_lane"] == {"state": "account", "provider_id": "deepseek", "account_id": first, "kind": "api_key"}

    # The first lane cools down: the next turn bills the second, same label, other id.
    cooled_at = time.time()
    _pool(_row(0, "tok-a", last_status="exhausted", last_status_at=cooled_at,
               last_error_reset_at=cooled_at + 3600), _row(1, "tok-b"))
    assert _facts(params)["billed_lane"]["account_id"] == second

    # A signed-in account is a plan lane, an API key is not.
    _pool(_row(0, "tok-a", auth_type="oauth"), _row(1, "tok-b"))
    assert _facts(params)["billed_lane"]["kind"] == "plan"

    _pool(_row(0, "tok-a", last_status="dead"), _row(1, "tok-b", last_status="dead"))
    assert _facts(params)["billed_lane"] == {"state": "unattributed", "reason": "no_available_credential"}

    _pool()
    assert _facts(params)["billed_lane"] == {"state": "provider", "provider_id": "deepseek"}


def test_a_rotation_between_turns_bills_each_turn_to_its_own_lane(placed_agent, catalog):
    from agent.credential_pool import load_pool
    from agent_runtime.chat_turn import safe_turn_usage, turn_usage_block
    from agent_runtime.chat_turn.engine.operator_turn_runtime import _run_conversation_with_usage_ledger
    from agent_runtime.plugin_doors.harness import on_post_api_request

    _pool(_row(0, "tok-a"), _row(1, "tok-b"))
    params = target(placed_agent["persona_instance_id"])
    first, second = [a["id"] for a in _facts(params)["provider_usage"]["deepseek"]["accounts"]]

    class Agent:
        def __init__(self, *keys):
            self.provider, self._credential_pool, self.keys = "deepseek", load_pool("deepseek"), keys

        def run_conversation(self, **_):
            for key in self.keys:  # one provider call per key, through the post_api_request hook
                self.api_key = key
                on_post_api_request(usage={"input_tokens": 5, "output_tokens": 1})
            return {"final_response": "ok"}

    def billed(agent):
        ledger = _run_conversation_with_usage_ledger(agent, {})["usage_ledger"]
        return safe_turn_usage(turn_usage_block(SimpleNamespace(provider="deepseek", model="m", usage_ledger=ledger)))[
            "billed_lanes"]

    def lane(account_id):
        return {"state": "account", "provider_id": "deepseek", "account_id": account_id, "kind": "api_key"}

    assert billed(Agent("tok-a")) == [lane(first)]
    assert billed(Agent("tok-b")) == [lane(second)]
    assert billed(Agent("tok-a", "tok-b")) == [lane(first), lane(second)]  # a mid-turn rotation names both, in order

    class Unpooled(Agent):
        def __init__(self):
            super().__init__("env-key")
            self._credential_pool = None

    assert billed(Unpooled()) == [{"state": "provider", "provider_id": "deepseek"}]
