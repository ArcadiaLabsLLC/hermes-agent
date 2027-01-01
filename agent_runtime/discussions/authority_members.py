"""A member's turn as a chat turn of its own profile on upstream's session authority.

The room, its log and its driver stay the discussion's; the authority holds the turn. Nothing about a turn is stored
here: the room's task says where it stands, the admission is found again by its submission id, and a question or an
approval waits inside the turn until ``run.answer`` / ``run.respond`` or the room's own turn limit. A serve that
restarts takes a running turn up again; a turn lost with its owner is settled as failed, never run again.
"""
from __future__ import annotations

import asyncio
import json
import logging
import threading
from concurrent.futures import Future
from contextvars import copy_context
from typing import Any, Mapping

from agent_runtime.chat_turn import redact_persona_chat_text
from agent_runtime.turn_requests import submit_alone
from agent_runtime.vocabulary import OPERATOR_TARGET_MAX, operator_line

from .room_definition import execution_spec
from .run_values import DiscussionError, digest

__layer__ = "lanes"

logger = logging.getLogger(__name__)

_PLUGIN = "plugin.eternia-harness."
#: A turn's end is read from its receipt: at ``message.complete``, and this often in case that event was missed.
_RECEIPT_EVERY_SECONDS = 1.0
#: A room approves one command at a time: a standing approval would outlive the table.
_ROOM_APPROVALS = ("once", "deny")
#: The events of what a turn waits for, and whether each opens it.
_PROMPTS = {"approval.request": True, "clarify.request": True, "approval.settled": False, "clarify.settled": False}
#: How many stopped steps of a turn the room shows.
_STOPPED_MAX = 5
#: The room's task state as the attempt stage every discussion surface reads.
_STAGES = {"running": "running", "stopping": "running", "indeterminate": "uncertain", "deferred": "uncertain",
           "settled": "terminal", "failed": "terminal", "cancelled": "terminal"}


class _Turn:
    """One member turn this process is attached to: what it waits for, and its end."""

    def __init__(self, member_id: str | None = None) -> None:
        self.member_id = member_id
        self.admitted: Future = Future()
        self.admission: dict[str, Any] | None = None
        self.prompt: dict[str, Any] | None = None
        self.receipt: dict[str, Any] | None = None
        self.stopped = False  # its room asked it to stop
        self._tools: dict[str, str] = {}  # call id -> the tool's name
        self.stopped_steps: list[dict[str, Any]] = []

    def heard_call(self, call_id: str, name: str) -> None:
        self._tools[call_id] = name

    def heard_refusal(self, call_id: str, refused: Mapping[str, Any]) -> bool:
        """Keep why Hermes ran none of the call; whether the room has something new to show."""
        step = {"tool": self._tools.get(call_id), "code": refused.get("code"),
                "text": operator_line(refused.get("text"), limit=OPERATOR_TARGET_MAX),
                "level": refused.get("level"), "group": refused.get("group")}
        if step in self.stopped_steps or len(self.stopped_steps) >= _STOPPED_MAX:
            return False
        self.stopped_steps = [*self.stopped_steps, step]
        return True

    @property
    def ended_by_stop(self) -> bool:
        """The room says how such a turn ended: stopped by the person, or past its time limit."""
        return self.stopped and (self.receipt or {}).get("status") == "cancelled"


class AuthorityExecution:
    """The execution adapter ``RoomState`` and ``RoomCommands`` run a member's turns through."""

    def __init__(self, context, runs, client, store, *, activity_changed=None, stop_revoked=None) -> None:
        self.context, self.runs, self.client, self.store = context, runs, client, store
        self._activity_changed, self._stop_revoked = activity_changed, stop_revoked
        self._lock = threading.Lock()
        self._turns: dict[tuple[str, str, int], _Turn] = {}
        self._closed = False
        #: Old chats this process has seen in their own profile's store, and with the person's model pick.
        self._moved: set[str] = set()
        self._carried: set[str] = set()

    # -- the member's chat

    def initialize(self, run, members) -> None:
        for member in members:
            if run["table_id"] is not None:
                live = self.context.resolve_member(run, member)
                if any(live[k] != member[k] for k in ("persona_id", "profile")):
                    raise DiscussionError("profile_binding_changed")
            self.ensure_session(run, member)

    def ensure_session(self, run, member) -> None:
        """The member's hidden chat, stamped with its agent and the room's account; asked again, the same chat."""

        async def verb(rpc, _next):
            made = await rpc("session.create", request_id=f"discussion:{run['run_id']}:{member['member_id']}",
                             source="gui", hidden=True, title=f"Discussion {run['run_id'][-8:]} · {member['handle']}",
                             follow_profile_config=True)  # its agent's current model, until one is picked
            await rpc(_PLUGIN + "chat_owner.stamp", session_id=made["session_id"],
                      persona_instance_id=member["instance_id"], client_scope=run["owner_scope"])
            return made["session_id"]

        self.runs.set_member_session(run["run_id"], member["member_id"], self._ask(member, verb))

    def _home(self, member):
        """The profile home the member's chat is in. One from before the cut-over may still lie in the chat head's
        store: it moves here with its words and its account when it is first used."""
        from agent_runtime.old_chats import adopt_chat

        home = self.context.member_home(member)
        if _from_before(member) and member["session_id"] not in self._moved:
            try:
                with self.context.scope():
                    adopt_chat(home, member["session_id"])
            except RuntimeError as exc:  # a turn holds it, or its rows did not all arrive: the old copy stands
                raise DiscussionError("conversation_busy") from exc
            self._moved.add(member["session_id"])
        return home

    def _old_pick(self, member) -> dict[str, Any]:
        """The ``provider``, ``model`` and ``reasoning_effort`` a person picked for the member before the cut-over."""
        from persistence_assembly import open_persistence_reader

        from agent_runtime.chat_settings import chat_model_override_from_config, chat_session_model_config
        from agent_runtime.local_llm import PROVIDER_ID, model_alias

        if not _from_before(member):
            return {}
        with open_persistence_reader(self._home(member)) as db:
            stored = chat_model_override_from_config(chat_session_model_config(db, member["session_id"])) or {}
        pick = {key: stored[key] for key in ("provider", "model", "reasoning_effort") if stored.get(key)}
        if pick.get("provider") == PROVIDER_ID and "model" in pick:
            pick["model"] = model_alias(pick["model"])  # the name its server knows the saved model by
        return pick

    def _carry_pick(self, member) -> None:
        """Set the old pick on the chat before its first turn here, unless one was made since. A pick that no longer
        resolves fails the turn by name; it is never swapped for another model."""
        from hermes_cli.gateway_client import GatewayRPCError

        if member["session_id"] in self._carried or not (pick := self._old_pick(member)):
            return
        effort = pick.pop("reasoning_effort", None)
        operation, payload = (("model", {**pick, **({"reasoning": effort} if effort else {})}) if "model" in pick
                              else ("reasoning", {"effort": effort}))

        async def verb(rpc, _next):
            chat = await rpc("session.resume", session_id=member["session_id"], omit_messages=True)
            if not _untouched(chat):
                return
            request = f"discussion-carried:{member['member_id']}"
            changed = await _mutate(rpc, chat, request, operation, payload)
            if changed.get("status") == "confirmation_required":  # the person runs on it already: their yes stands
                await _mutate(rpc, chat, request, operation, {**payload, "confirm": changed["confirm"]})

        try:
            self._ask(member, verb)
        except GatewayRPCError as exc:
            raise DiscussionError(str(exc)) from exc
        self._carried.add(member["session_id"])

    def _ask(self, member, verb, *, answers: bool = False) -> Any:
        return self.client.converse(self._home(member), verb, answers=answers)

    # -- the member's model: the session's own, read and changed through ``session.mutate``

    def member_model(self, member, target) -> dict[str, Any]:
        from agent_runtime.agents import PersonaInstanceStore
        from agent_runtime.chat_verbs import authority_model_facts

        async def verb(rpc, _next):
            return (await rpc("session.resume", session_id=member["session_id"], omit_messages=True),
                    await rpc("session.context_breakdown", session_id=member["session_id"]))

        chat, meter = self._ask(member, verb)
        info = {**chat["info"], **(self._old_pick(member) if _untouched(chat) else {})}
        agent = PersonaInstanceStore().get(target["persona_instance_id"])
        result = authority_model_facts(agent, member["session_id"], info)
        if meter["context_max"]:  # how full the member's chat is, once a turn has measured it
            result["facts"]["usage"] = {key: meter[key] for key in ("context_used", "context_max")}
        return result

    def select_member_model(self, member, request, key, claim) -> None:
        from hermes_cli.gateway_client import GatewayRPCError
        from agent_runtime.agents import PersonaInstanceStore
        from agent_runtime.chat_verbs import offered_model

        if "reasoning_effort" in request:
            operation, payload = "reasoning", {"effort": request["reasoning_effort"].strip().lower() or None}
        else:
            agent = PersonaInstanceStore().get(request["persona_instance_id"])
            provider, model = offered_model(agent, request["model_id"])
            operation, payload = "model", {"provider": provider, "model": model}
        claim()

        async def verb(rpc, _next):
            chat = await rpc("session.resume", session_id=member["session_id"], omit_messages=True)
            return await _mutate(rpc, chat, f"discussion-model:{key}", operation, payload)

        try:
            changed = self._ask(member, verb)
        except GatewayRPCError as exc:
            raise DiscussionError(str(exc)) from exc
        if changed.get("status") == "confirmation_required":  # upstream asks the person first; a room has no such ask
            raise DiscussionError("model_confirmation_required")

    # -- the turn

    def transport(self, run, member, task) -> AuthorityMemberRPC:
        return AuthorityMemberRPC(self, run, member, task)

    def _refused(self, run, member) -> dict[str, Any] | None:
        """The receipt of a turn that may not start: the account lost the workspace, or the agent changed."""
        from agent_runtime.workspace_access import Intent

        from .native_context import run_reader

        workspace = run["workspace_id"]
        # MUTATION: ask read intent here and test_discussion_authority_members' demoted member's room takes a turn.
        allowed = self.context.authorized_workspaces(run_reader(run["owner_scope"]), intent=Intent.RUN,
                                                     workspace_id=workspace)
        if workspace not in allowed or allowed[workspace].archived:
            if self._stop_revoked is not None:
                self._stop_revoked(run)
            return {"status": "cancelled", "text": "", "error": None}
        try:
            live = self.context.resolve_member(run, member)
        except DiscussionError as exc:
            return {"status": "failed", "text": "", "error": exc.reason}
        changed = any(live[k] != member[k] for k in ("persona_id", "profile"))
        return {"status": "failed", "text": "", "error": "profile_binding_changed"} if changed else None

    def attach(self, run, member, task, prompt: str, on_terminal=None) -> _Turn:
        """Admit the attempt's turn, or find it, and stay on its chat until it ends."""
        key = _key(run["run_id"], task)
        with self._lock:
            if self._closed:
                raise DiscussionError("runtime_stopping")
            if (turn := self._turns.get(key)) is not None:
                return turn
        home = None
        try:
            refused = self._refused(run, member)
        except DiscussionError as exc:
            if on_terminal is None:  # a turn that may be running already: asked again, never called failed
                raise
            refused = {"status": "failed", "text": "", "error": exc.reason}
        if refused is None:
            try:
                home = self._home(member)
                if on_terminal is not None:  # never while the old engine's turn is still to be settled
                    self._carry_pick(member)
            except DiscussionError as exc:
                refused = {"status": "failed", "text": "", "error": exc.reason}
        if refused is not None:
            turn = _Turn()
            turn.receipt, turn.stopped = refused, True
            if on_terminal is not None:
                on_terminal(refused)
            return turn
        launcher, subject = self.context.launcher.request_for(run["run_id"], key[1]), self._subject(run, task)
        with self._lock:
            if (turn := self._turns.get(key)) is not None:
                return turn
            for held, ended in list(self._turns.items()):  # the member's earlier turns: the room has settled them
                if held[0] == key[0] and ended.member_id == member["member_id"] and ended.receipt is not None:
                    del self._turns[held]
            turn = self._turns[key] = _Turn(member["member_id"])
        threading.Thread(target=copy_context().run, name="discussion-member", daemon=True,
                         args=(self._follow, turn, home, run, member, key, prompt, launcher, subject,
                               on_terminal)).start()
        return turn

    def attached(self, run_id, task) -> _Turn | None:
        return self._turns.get(_key(run_id, task))

    def _subject(self, run, task) -> str | None:
        """Whom the turn acts for: the sender of the room message it answers, as the room's log names them
        (``rpc.console_actor_id``). None is this machine's owner; an old or unreadable name is an outsider's."""
        from gateway import hosted_rooms as rooms

        from agent_runtime.vocabulary import DEVICE_SUBJECT_PROVIDER

        from .room_state import PLACEMENT

        events = rooms.read_events(self.store, placement=PLACEMENT, room_id=run["run_id"], limit=1,
                                   since_seq=task["payload"]["source_event_seq"] - 1, include_disbanded=True)["events"]
        actor = events[0]["actor"]["id"] if events else ""
        if actor.startswith("owner-"):
            return None
        provider = DEVICE_SUBJECT_PROVIDER if actor.startswith("device-") else "eternia-room"
        return "auth:v1:" + json.dumps([provider, "discussion", actor or "unknown"], separators=(",", ":"))

    def _follow(self, turn, home, run, member, key, prompt, launcher, subject, on_terminal) -> None:
        async def verb(rpc, next_event):
            session = member["session_id"]
            snapshot = await rpc("session.resume", session_id=session, omit_messages=True)
            # MUTATION: drop this and test_discussion_authority_members' old question's turn runs a second time.
            if on_terminal is None and _from_before(member) and _untouched(snapshot):
                return {"outcome": "lost"}  # the old engine's turn ended with it; asking again could do its work twice
            token = (await rpc(_PLUGIN + "app_functions.declare", session_id=session,
                               tools=await asyncio.to_thread(_told_by, launcher)))["token"] if launcher else None
            turn.admission = await submit_alone(
                rpc, session_id=session, text=prompt, submission_id=submission_id(key),
                turn_author={"id": f"discussion:{key[0]}", "name": execution_spec(run).name, "is_bot": True})
            turn.admitted.set_result(turn.admission)
            for prompt_row in snapshot["prompts"]:
                await asyncio.to_thread(self._waits, run, turn, prompt_row)
            answering: set = set()
            while (receipt := await rpc("prompt.receipt", session_id=session, include_result=True,
                                        admission_id=turn.admission["admission_id"]))["status"] not in (
                    "terminal", "unknown"):
                if self._closed:
                    raise DiscussionError("runtime_stopping")
                while not self._closed and (event := await next_event(_RECEIPT_EVERY_SECONDS)) is not None:
                    kind, payload = event.get("type"), event.get("payload") or {}
                    if event.get("session_id") != session:
                        continue
                    if kind == "message.complete":
                        break
                    if kind in _PROMPTS:
                        await asyncio.to_thread(self._waits, run, turn, payload if _PROMPTS[kind] else None)
                    elif kind == "tool.start":
                        turn.heard_call(payload.get("tool_id"), payload.get("name"))
                    elif kind == _PLUGIN + "tool.extra" and payload.get("refused"):
                        if turn.heard_refusal(payload.get("tool_call_id"), payload["refused"]):
                            await asyncio.to_thread(self._changed, run)
                    elif kind == _PLUGIN + "app_function.request" and launcher:
                        task = asyncio.ensure_future(_answer_app_function(rpc, session, token, launcher, payload))
                        answering.add(task)
                        task.add_done_callback(answering.discard)
            if receipt["status"] == "unknown":  # lost with its owner: nobody else will settle it, and it never reruns
                await rpc("prompt.resolve_unknown", session_id=session, admission_id=receipt["admission_id"],
                          execution_generation=receipt["execution_generation"])
                receipt = {**receipt, "outcome": "lost"}
            return receipt

        try:
            turn.receipt = _receipt(self.client.converse(home, verb, subject, timeout=None))
        except Exception as exc:
            with self._lock:  # the connection went, not the turn: the room's next look attaches again
                self._turns.pop(key, None)
            if not turn.admitted.done():
                turn.admitted.set_exception(exc)
            elif not self._closed:
                logger.warning("the connection to a discussion member's turn ended", exc_info=True)
            return
        self._waits(run, turn, None)
        if on_terminal is not None and not turn.ended_by_stop:
            on_terminal(turn.receipt)

    def _waits(self, run, turn, prompt) -> None:
        """What the turn waits for, shown in the room. Never on the authority's loop: the room's lock may be held by
        a command that waits for that loop."""
        turn.prompt = prompt
        self._changed(run)

    def _changed(self, run) -> None:
        if self._activity_changed is not None:
            self._activity_changed(run["run_id"])

    def close(self) -> None:
        """The serve goes; the turns stay the authority's, and the next serve attaches to them."""
        with self._lock:
            self._closed = True

    def open_admissions(self, member) -> list[dict[str, Any]]:
        """What the member's chat still runs or holds. Only its room writes there, one task at a time."""
        return self._ask(member, lambda rpc, _next: rpc(
            "session.resume", session_id=member["session_id"], omit_messages=True))["pending"]

    def cancel_open(self, member) -> None:
        for held in self.open_admissions(member):
            ids, method = {"session_id": member["session_id"], "admission_id": held["admission_id"]}, "prompt.cancel"
            if held["status"] == "unknown":
                method, ids["execution_generation"] = "prompt.resolve_unknown", held["execution_generation"]
            self._ask(member, lambda rpc, _next, method=method, ids=ids: rpc(method, **ids))

    # -- what the room reads

    def row(self, run_id, task) -> dict[str, Any] | None:
        """The attempt as the room reads it, from the room's own task."""
        stage = _STAGES.get(task["status"])
        if stage is None:
            return None
        key, turn = _key(run_id, task), self.attached(run_id, task)
        prompt = turn.prompt if turn is not None and stage == "running" else None
        native_id, question = submission_id(key), None
        if prompt is not None and prompt["kind"] == "clarify":
            # A second question of one turn is another question: an answer names the one it was shown.
            stage, native_id = "waiting_input", native_id + "-" + digest({"prompt": prompt["prompt_id"]})[:12]
            question = {"question": prompt["question"], "choices": prompt["choices"]}
        return {"stage": stage, "native_id": native_id, "question": question, "prompt": prompt,
                "run_id": run_id, "member_id": task["payload"]["target_member_id"], "receipt": task.get("result"),
                "stopped": turn.stopped_steps if turn is not None else []}

    def approval_question(self, row) -> dict[str, Any] | None:
        prompt = row["prompt"]
        if prompt is None:
            return None
        from agent_runtime.chat_settings import prompt_extra

        summary = (prompt_extra(prompt) or {}).get("summary")
        return {"request": {"id": prompt["prompt_id"], "method": "approval", "params": {
            "command": prompt["command"], "description": prompt["description"],
            "choices": [c for c in prompt["choices"] if c in _ROOM_APPROVALS],
            **({"summary": summary} if summary else {})}}}

    def settle_dead(self, tasks, reconcile) -> None:
        for task in tasks:
            if task["status"] in {"indeterminate", "deferred"}:
                reconcile(task["identity"])

    # -- what the person answers

    def respond_approval(self, row, request_id: str, choice: str) -> None:
        prompt = row["prompt"]
        if prompt is None or prompt["prompt_id"] != request_id:
            raise DiscussionError("approval_expired")
        # MUTATION: take any offered choice and test_discussion_authority_members' room approves for always.
        if choice not in _ROOM_APPROVALS or choice not in prompt["choices"]:
            raise DiscussionError("invalid_approval_response")
        self._settle_prompt(row, "approval.respond", {"choice": choice}, "approval_expired")

    def answer(self, row, body) -> None:
        if row["stage"] != "waiting_input" or row["native_id"] != body["native_id"]:
            raise DiscussionError("clarification_changed")
        self._settle_prompt(row, "clarify.respond", {"answer": body["answer"]}, "clarification_changed")

    def _settle_prompt(self, row, method, answer, gone) -> None:
        from hermes_cli.gateway_client import GatewayRPCError

        prompt = row["prompt"]
        member = next(m for m in self.runs.members(row["run_id"]) if m["member_id"] == row["member_id"])

        async def verb(rpc, _next):
            # Only a subscriber may answer.
            await rpc("session.resume", session_id=member["session_id"], omit_messages=True)
            return await rpc(method, session_id=member["session_id"], prompt_id=prompt["prompt_id"],
                             execution_generation=prompt["execution_generation"], **answer)

        try:
            settled = self._ask(member, verb, answers=True)
        except GatewayRPCError as exc:
            raise DiscussionError(gone) from exc
        if settled["status"] != "resolved":
            raise DiscussionError(gone)


class AuthorityMemberRPC:
    """The room driver's transport for one member task."""

    def __init__(self, execution: AuthorityExecution, run, member, task) -> None:
        self.execution, self.run, self.member, self.task = execution, run, member, task
        self.task_id = task["identity"].task_id
        self.generation = int(task["execution_generation"])

    def _validate(self, profile: str, source: str, session_id: str | None = None) -> None:
        if profile != self.member["profile"] or source != "bot_room" or (session_id is not None and session_id != self.member["session_id"]):
            raise DiscussionError("session_binding_mismatch")

    def resolve_exact(self, *, profile, title, source):
        self._validate(profile, source)
        if title != "Group: " + self.run["run_id"]:
            raise DiscussionError("room_binding_mismatch")
        # Session creation is an initialization effect. Recovery never guesses a new root.
        return {"session_id": self.member["session_id"]}

    def create(self, **kwargs):
        self._validate(kwargs["profile"], kwargs["source"])
        # Membership supplies the exact session; transports never create replacement identities.
        raise DiscussionError("session_not_initialized")

    def resume(self, *, profile, session_id, source):
        self._validate(profile, source, session_id)
        return {"session_id": session_id}

    def submit(self, *, profile, session_id, source, prompt, task, execution_generation, on_terminal, member_id,
               attachments=None):
        from hermes_cli.gateway_client import GatewayRPCError, GatewayUnavailableError

        self._validate(profile, source, session_id)
        if attachments:
            raise DiscussionError("attachments_unsupported_on_route")
        if task.task_id != self.task_id or member_id != self.member["member_id"] or task.room_id != self.run["run_id"]:
            raise DiscussionError("attempt_identity_conflict")
        # The driver made this transport before it claimed the task: the attempt is the claim's generation.
        # MUTATION: drop these lines and test_discussion_authority_members' question never reaches its room.
        self.generation = execution_generation
        self.task = {**self.task, "execution_generation": execution_generation, "status": "running"}
        turn = self.execution.attach(self.run, self.member, self.task, prompt, on_terminal)
        if turn.receipt is not None:
            return {"accepted": True}
        try:
            turn.admitted.result()
        except GatewayRPCError as exc:
            on_terminal({"status": "failed", "text": "", "error": str(exc), "message_id": self.task_id})
        except GatewayUnavailableError as exc:
            exc.not_admitted = True  # nothing was sent: the driver queues the task again
            raise
        return {"accepted": True}

    def _turn(self) -> _Turn | None:
        """The attached turn; after a restart, or a lost connection, attached again (the same submission is the same
        turn). A stopped one is not: that could start what was never admitted."""
        if self.task["status"] in {"running", "indeterminate", "deferred"}:
            return self.execution.attach(self.run, self.member, self.task, self.task["payload"]["prompt"])
        return self.execution.attached(self.run["run_id"], self.task)

    def history(self, *, profile, session_id, source):
        self._validate(profile, source, session_id)
        turn = self._turn()
        if turn is None or (receipt := turn.receipt) is None or turn.ended_by_stop:
            return []
        if receipt["status"] == "cancelled":  # stopped past its room, which waits for an answer
            receipt = {"status": "failed", "text": "", "error": "Native turn interrupted"}
        return [{"task_id": self.task_id, "execution_generation": self.generation, "role": "assistant",
                 "status": receipt["status"], "message_id": submission_id(_key(self.run["run_id"], self.task)),
                 "content": receipt["text"], "error": receipt["error"]}]

    def info(self, *, profile, session_id, source):
        self._validate(profile, source, session_id)
        turn = self._turn()
        active = bool(self.execution.open_admissions(self.member)) if turn is None else turn.receipt is None
        ended = "cancelled" if turn is None else (turn.receipt or {}).get("status")
        if ended == "cancelled" and str(self.task.get("cancel_id") or "").startswith("deadline:"):
            ended = "timed_out"  # the driver reads "cancelled" as the person's stop, and the room would not say why
        return {"task_id": self.task_id, "execution_generation": self.generation, "active": active,
                "status": "running" if active else ended}

    def interrupt(self, *, profile, session_id, source, expected_task_id):
        self._validate(profile, source, session_id)
        if expected_task_id != self.task_id:
            raise DiscussionError("stale_stop")
        if (turn := self.execution.attached(self.run["run_id"], self.task)) is not None:
            turn.stopped = True
        self.execution.cancel_open(self.member)
        return {"interrupted": False}  # asked, not done: the room waits for the turn's own end


def _from_before(member) -> bool:
    """Whether the old engine made the member's chat: it named one after its agent, the authority never does."""
    return member["session_id"].startswith(f"persona_chat_{member['instance_id']}_")


def _untouched(chat) -> bool:
    """Whether nothing has run, waits or was changed in the chat on the session authority."""
    return not (chat["pending"] or chat["execution_generation"] or chat["revision"])


def submission_id(key: tuple[str, str, int]) -> str:
    """The one id a room task's attempt is admitted under, however often it is sent."""
    return f"discussion:{key[0]}:" + digest({"task": key[1], "generation": key[2]})[:32]


def _key(run_id, task) -> tuple[str, str, int]:
    return run_id, task["identity"].task_id, int(task["execution_generation"])


def _receipt(admission: Mapping[str, Any]) -> dict[str, Any]:
    outcome = admission["outcome"]
    if outcome == "completed":
        result = admission.get("result")
        text = result.get("final_response") if isinstance(result, dict) else None
        # The room shows it to people and to the other members; the member's own chat keeps what it wrote.
        return {"status": "settled", "text": redact_persona_chat_text(text), "error": None}
    if outcome in ("interrupted", "cancelled"):
        return {"status": "cancelled", "text": "", "error": None}
    # "lost": the word the room has always used for a turn that died with its process.
    return {"status": "failed", "text": "", "error": "indeterminate_outcome_explicitly_abandoned" if outcome == "lost"
            else "Native turn " + str(outcome)}


async def _mutate(rpc, chat, request_id, operation, payload) -> dict[str, Any]:
    return await rpc("session.mutate", session_id=chat["session_id"], request_id=request_id, operation=operation,
                     expected_revision=chat["revision"], expected_generation=chat["execution_generation"],
                     payload=payload)


def _told_by(launcher) -> list:
    """The app functions of the Eternia connection that sent the room's message; none when it does not say."""
    from agent_runtime.app_functions import LIST_METHOD

    try:
        return launcher(LIST_METHOD, {}).get("tools") or []
    except Exception:
        logger.info("a discussion's Eternia did not tell its app functions", exc_info=True)
        return []


async def _answer_app_function(rpc, session_id, token, launcher, request) -> None:
    """One app-function call of the member's turn, answered by the Eternia connection that sent the room's message."""
    try:
        reply = {"result": await asyncio.to_thread(launcher, request["method"], request.get("params") or {})}
    except Exception:
        reply = {"error": {"code": -32000, "message": "The discussion's Launcher is unavailable."}}
    try:
        await rpc(_PLUGIN + "app_functions.answer", session_id=session_id, token=token,
                  frame={"jsonrpc": "2.0", "id": request["id"], **reply})
    except Exception:
        logger.warning("a discussion member's app-function answer was not taken", exc_info=True)
