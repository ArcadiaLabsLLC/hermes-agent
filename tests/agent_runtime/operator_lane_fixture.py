"""Deterministic real serve lanes; no socket, process, thread, provider or model."""
import threading
from concurrent.futures import Future
from types import SimpleNamespace

from agent_runtime.serve import TurnRequesters
from hermes_cli.harness_parts.serve.handle_message import MessageHandling
from hermes_cli.harness_parts.serve.lanes import ArgvLanes
from hermes_cli.harness_parts.serve.request_pool import TurnClaims
from hermes_cli.harness_parts.serve.settle_push import SettlePush


class OperatorLane(MessageHandling, ArgvLanes, SettlePush):
    def __init__(self, home, dispatch):
        self.serve_request_home = home
        self.dispatch = dispatch
        self.inflight_lock = threading.Lock()
        self.inflight, self.inflight_futures = {}, {}
        self.drain_state = None
        # The session's services this lane has none of: RpcContext reads None as "not served here".
        self._console_suggestions_service = self._provider_signins_service = self._speech_service = None
        self.jobs, self.output = [], []
        self.frames = SimpleNamespace(emit=self.output.append)
        # The serve's stdout proxy surface the lanes call (frames.py): the settle push
        # (56fbb418de) captures a claimed turn's tail with begin_capture / end_capture.
        self.stdout_proxy = self.stderr_proxy = SimpleNamespace(
            flush_request=lambda _rid: None,
            begin_capture=lambda _rid, **_kw: None,
            end_capture=lambda _rid: [],
        )
        self.pool = SimpleNamespace(submit=self.submit, submit_turn=self.submit)
        self.turn_claims = TurnClaims()
        self.turn_requesters = TurnRequesters()
        # SettlePush (56fbb418de) records each claimed turn's settle; no pusher thread here.
        self.boot_id, self.service_log = "operator-lane-fixture", []
        self._service_log = self.service_log.append

    def submit(self, function, *args, **_label):
        future = Future()
        self.jobs.append((function, args, future))
        return future

    def advance(self):
        function, args, future = self.jobs.pop(0)
        try:
            result = function(*args)
        except BaseException as exc:
            future.set_exception(exc)
            raise
        else:
            future.set_result(result)

    @staticmethod
    def _owner_of(_):
        return "stdio"

    def rpc(self, method, params):
        rid = f"rpc-{len(self.output)}"
        self._dispatch_rpc({"jsonrpc": "2.0", "id": rid, "method": method,
                            "params": params}, self.frames, None)
        replies = [row for row in self.output if row.get("id") == rid]
        return replies[-1] if replies else None
