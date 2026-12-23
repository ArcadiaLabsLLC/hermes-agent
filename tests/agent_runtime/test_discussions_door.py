"""The discussions door's consumer effect: ``runtime.discussion.*`` answers from the serve's own bound service.

Row RT-PKG-DISCUSSIONS-LIVE-IN-ONE-FOLDER-BEHIND-ONE-DOOR: no process global holds the service; the serve hands it to
the methods as ``RpcContext.discussions``. A caller with it reads the serve's rooms; a caller without one (no serve
behind it, or a serve before its bind) is refused with a branchable reason, never a crash.

Mutation (run, red): ``rpc_methods.discussion._service`` returns ``context.discussions()`` without the ``None`` check ->
the ``serve_not_bound_yet`` case answers a generic handler failure instead of ``discussion_service_unavailable``.
"""
from agent_runtime import rpc_methods  # noqa: E402
import pytest

from agent_runtime.serve_methods import handle_request, RpcContext
from agent_runtime.vocabulary import STDIO_OWNER
from tests.agent_runtime.test_discussion_runtime import begin, engine  # noqa: F401 - engine is a fixture

pytestmark = pytest.mark.timeout(90)


@pytest.mark.parametrize("case", ["bound", "no_serve", "serve_not_bound_yet"])
def test_discussion_calls_read_the_serves_bound_service_or_refuse(engine, case):
    service, _context = engine
    from tests.agent_runtime.test_native_discussion_room import spec
    run = service.begin_room("ws", spec(), key="door", actor_id="operator", topic="", client_scope="a"*64)
    context = {"bound": RpcContext(caller=STDIO_OWNER, discussions=lambda: service),
               "no_serve": RpcContext(caller=STDIO_OWNER),
               "serve_not_bound_yet": RpcContext(caller=STDIO_OWNER, discussions=lambda: None)}[case]

    reply = handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.discussion.run.list",
                            "params": {"workspace_id": "ws", "client_scope": "a"*64}}, context)

    if case == "bound":
        assert [row["run_id"] for row in reply["result"]["runs"]] == [run["run_id"]]
    else:
        assert reply["error"]["data"]["reason"] == "discussion_service_unavailable"
