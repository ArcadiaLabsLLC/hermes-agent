import pytest
from agent_runtime.vocabulary import STDIO_OWNER, UNKNOWN_CALLER
from agent_runtime.build_identity import execution_identity
from agent_runtime.serve_methods import handle_request, method_tier
from agent_runtime.serve_methods import DEFERRED, RpcContext
from agent_runtime.rpc_methods import work_tasks as work
from agent_runtime.work import Reason, WorkRefused


def test_work_family_private_deferred_and_execution_guarded(monkeypatch):
    calls, replies = [], []
    def execute(operation, params, caller, **_):
        calls.append(operation)
        return {"version": 1}
    monkeypatch.setattr("agent_runtime.work.work_request", execute)
    assert work.OPERATIONS == ("capabilities", "context", "list", "inspect", "start", "edit", "assign", "claim",
                               "release", "set_status", "move", "answer", "pull", "done", "close", "create_brain",
                               "lend_skills",
                               "unsent.retry", "unsent.dismiss", "board_links", "link_board", "unlink_board", "copy_spec")
    monkeypatch.setattr("agent_runtime.work.conversation_targets", lambda params, caller, **_: execute("targets", params, caller))
    for operation in (*work.OPERATIONS, "targets"):
        name = "runtime.operator.conversation.targets" if operation == "targets" else "runtime.work." + operation
        request = {"jsonrpc": "2.0", "id": operation, "method": name, "params": {}}
        assert method_tier(name) == "console"
        assert "error" in handle_request(request, RpcContext(caller=UNKNOWN_CALLER))
        context = RpcContext(caller=STDIO_OWNER, spawn_reply=lambda job: replies.append(job) or True)
        assert handle_request(request, context) is DEFERRED
        assert operation not in calls
        assert replies.pop()()["result"] == {"version": 1}
        assert calls[-1] == operation
        wrong = handle_request({**request, "execution_id": "wrong"}, context)
        assert wrong["error"]["data"]["reason"] == "execution_identity_mismatch"
        good = handle_request({**request, "execution_id": execution_identity()["execution_id"]}, context)
        assert good is DEFERRED
        replies.pop()()


def test_work_refusal_carries_reason_and_detail(monkeypatch):
    def refuse(*args, **_):
        raise WorkRefused(Reason.ALREADY_TAKEN, "persona:pi_alice_01")
    monkeypatch.setattr("agent_runtime.work.work_request", refuse)
    with pytest.raises(WorkRefused) as refused:
        work._work_reply("r", "claim", {}, STDIO_OWNER)
    assert refused.value.wire_code == 4090
    assert refused.value.wire_data() == {"reason": "already_taken", "detail": "persona:pi_alice_01"}
