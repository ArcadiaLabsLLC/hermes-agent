"""The fork's one client of upstream's session authority, for a sender that is not a person at a window: a Work row,
a schedule, a Lens episode.

- ``AuthorityClient(gateway, loop)`` in the process that runs the gateway (the gateway itself, the phone's app):
  each call is one in-process ``AuthorityConnection``, no socket.
- ``AuthorityClient()`` anywhere else (serve on desktop): upstream's own Python client, which starts the root's
  sessions-only owner when none runs, takes a ticket from it and dials it. In a phone's app, whose owner is this very
  process (``store.owner_in_this_process``), it is the first kind, and starts that owner instead.

A submit names the ``subject`` its turn acts for, and that decides how far the turn's app tools reach
(``authority_policy._turn_origin``): the machine's owner (``gateway.owner_identity.host_owner_subject``) gets the
owner's reach, any other subject (``auth:v1:[provider, issuer, user]``) the narrower one of a paired device. There
is no default: another install's agent must never pass as the owner. Retries of one turn keep its subject.

Both raise upstream's own errors (``hermes_cli.gateway_client``): ``GatewayRPCError``
is the owner's refusal, ``GatewayUnavailableError`` means nothing was sent, and any other ``GatewayClientError``
means the outcome is unknown. A submit is safe to repeat: one ``submission_id`` is one admission however often it is
sent, through a killed owner too, and another text under the same id is refused (``admission_conflict``). A turn
whose owner was killed reads ``unknown``; nothing here sends it again.
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import hashlib
import itertools
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

__layer__ = "stores"
__all__ = ["MAX_TURNS", "AuthorityClient"]

#: In-process calls answer promptly (admissions and reads); the bound upstream's own client puts on them.
_CALL_TIMEOUT_SECONDS = 30
_CHROME_WITHIN_SECONDS = 60
_LOOK_WITHIN_SECONDS = 2
#: How long a call waits while another Hermes that ran the chats ends and this one takes them, and what the other says then.
_CHANGES_OVER_WITHIN_S = 20.0
_IT_LEAVES = frozenset({"runtime_draining", "runtime_retired"})
#: The running turns one look names at most.
MAX_TURNS = 200
#: ``owner_calls``, as the plugin serves it.
_RUNNING = "plugin.eternia-harness.running."


class AuthorityClient:
    """Synchronous; call it from a worker thread, never from the gateway's own event loop."""

    def __init__(self, gateway: Any = None, loop: asyncio.AbstractEventLoop | None = None) -> None:
        if (gateway is None) != (loop is None):
            raise ValueError("an in-process client needs both the gateway and its event loop")
        self._gateway, self._loop = gateway, loop

    def submit(self, profile_home: Path, session_id: str, text: str, *, subject: str, submission_id: str,
               turn_author: dict[str, Any]) -> dict[str, Any]:
        """Queue ``text`` as one turn of the chat ``session_id`` of the profile at ``profile_home``; its receipt
        (``admission_id``, ``status``, ``outcome``, ``execution_generation``). A busy chat queues it in upstream's
        order; a distinct ``turn_author`` keeps it out of every other sender's turn, and one no person typed joins
        none (:func:`submit_alone`)."""

        async def verb(rpc):
            await rpc("session.resume", session_id=session_id, omit_messages=True)  # a submit needs a subscription
            return await submit_alone(rpc, session_id=session_id, text=text, submission_id=submission_id,
                                      turn_author=turn_author)

        return self._run(profile_home, verb, subject)

    def create_chat(self, profile_home: Path, persona_instance_id: str, *, title: str, request_id: str,
                    client_scope: str | None = None, **stamp: str) -> str:
        """A new chat of the agent, stamped as its own before any prompt: no account's unless ``client_scope`` names
        one, a monitor's when ``lens_monitor_id`` does. One chat per ``request_id`` however often it is asked."""

        async def verb(rpc):
            # MUTATION: name the title here, and two accounts' chats of one title in
            # test_a_request_never_loops_reaches_only_its_accounts_chats_and_waits_its_turn are one: upstream opens it.
            made = await rpc("session.create", request_id=request_id, source="gui",
                             follow_profile_config=True)  # its agent's current model, as today
            await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=made["session_id"],
                      persona_instance_id=persona_instance_id, client_scope=client_scope, title=title, **stamp)
            return made["session_id"]

        return self._run(profile_home, verb)

    def set_goal(self, profile_home: Path, session_id: str, objective: str, *, acceptance: str = "",
                 gates: tuple[str, ...] = (), max_turns: int | None = None) -> bool:
        """Set the chat's goal in its owner, which judges each turn and queues the next: the objective, the
        acceptance as its contract, one gate per test command. False, and nothing set, when it already works
        another; the same goal with no turn judged yet is this send's own, whose submit was lost."""

        async def verb(rpc):
            await rpc("session.resume", session_id=session_id, omit_messages=True)

            async def goal(call, *args, **kwargs):
                answer = await rpc("session.automation", session_id=session_id, kind="goal", call=call,
                                   args=list(args), kwargs=kwargs)
                if "error" in answer:
                    raise ValueError(f"goal {call}: {answer['error']['message']}")

            # MUTATION: ask with ``goal("state")`` and test_a_row_and_a_schedule_each_run_once fails: whoever calls
            # ``session.automation`` is taken for a terminal that judges the goal itself, so a reply that ended while
            # this asked was never judged, and the work stood still.
            held = (await rpc("session.control.read", session_id=session_id))["control"]["goal"] or {}
            if held.get("status") == "active":
                return held["title"] == objective.strip() and not held.get("turns_used")
            await goal("set", objective, max_turns=max_turns,
                       contract={"outcome": acceptance, "verification": "; ".join(gates)})
            for command in gates:
                await goal("add_gate", command)
            return True

        return self._run(profile_home, verb)

    def clear_goal(self, profile_home: Path, session_id: str) -> None:
        """Drop the chat's goal: the run it was set for never started."""

        self._run(profile_home, lambda rpc: rpc("session.automation", session_id=session_id, kind="goal",
                                                call="clear", args=[], kwargs={}))

    def receipt(self, profile_home: Path, session_id: str, admission_id: str, *,
                include_result: bool = False) -> dict[str, Any]:
        """The admission as it stands; ``include_result`` adds a finished turn's ``result`` and ``usage``."""

        return self._run(profile_home, lambda rpc: rpc(
            "prompt.receipt", session_id=session_id, admission_id=admission_id,
            **({"include_result": True} if include_result else {})))

    def resolve_unknown(self, profile_home: Path, session_id: str, admission_id: str,
                        execution_generation: int) -> dict[str, Any]:
        """Settle an ``unknown`` turn as interrupted, so the chat's queue goes on; it is never run again."""

        return self._run(profile_home, lambda rpc: rpc(
            "prompt.resolve_unknown", session_id=session_id, admission_id=admission_id,
            execution_generation=execution_generation))

    def stop(self, profile_home: Path, session_id: str, admission_id: str) -> bool:
        """A person's Stop of the turn ``admission_id`` and no other, its chat's queue held as their Stop in the chat
        holds it; False when it no longer runs."""
        from hermes_cli.gateway_client import GatewayRPCError

        async def verb(rpc):
            turn = await rpc("prompt.receipt", session_id=session_id, admission_id=admission_id)
            if turn["status"] != "started":
                return False
            try:
                await rpc("session.interrupt", session_id=session_id, hold_queue=True,
                          execution_generation=turn["execution_generation"])
            except GatewayRPCError as exc:
                if str(exc) != "stale_generation":
                    raise
                return False  # it ended between the two
            return True

        return self._run(profile_home, verb)

    def withdraw(self, profile_home: Path, session_id: str, admission_id: str) -> str:
        """Take back the message ``admission_id``: out of its chat's queue, or stopped where it runs, with the queue
        behind it going on. What it was: ``queued``, ``started`` or ``terminal``."""

        async def verb(rpc):
            was = (await rpc("prompt.receipt", session_id=session_id, admission_id=admission_id))["status"]
            if was in ("queued", "started"):
                await rpc("prompt.cancel", session_id=session_id, admission_id=admission_id)
            return was

        return self._run(profile_home, verb)

    def stop_process(self, profile_home: Path, session_id: str, process_id: str) -> bool:
        """End one command a turn of this chat left running; False when the chat has no such command."""
        from hermes_cli.gateway_client import GatewayRPCError

        try:
            self._run(profile_home, lambda rpc: rpc("process.kill", session_id=session_id, process_id=process_id))
        except GatewayRPCError as exc:
            if str(exc) != "process_not_found":
                raise
            return False
        return True

    def stop_helper(self, profile_home: Path, session_id: str, delegation_id: str) -> bool:
        """Stop the helpers of one delegation this chat made, and no other's; False when none of them runs."""

        async def verb(rpc):
            helpers = (await rpc("subagent.list", session_id=session_id))["subagents"]
            told = [(await rpc("subagent.interrupt", session_id=session_id, subagent_id=helper["subagent_id"]))["found"]
                    for helper in helpers if helper.get("delegation_id") == delegation_id]
            return any(told)

        return self._run(profile_home, verb)

    def running_turns(self, profile_home: Path, turn_ids: list[str]) -> dict[str, tuple[Any, frozenset[str]]]:
        """``{admission id: (what the turn is doing, the calls that can go to the background)}`` of the turns that run
        now. A list waits for it, so it gives up soon."""
        from agent_runtime.chat_turn import live_turn_of

        told = self._run(profile_home, lambda rpc: asyncio.wait_for(
            rpc(_RUNNING + "turns", turn_ids=turn_ids[:MAX_TURNS]), _LOOK_WITHIN_SECONDS))["turns"]
        return {each: (live_turn_of(entry["view"]), frozenset(entry["promotable"])) for each, entry in told.items()}

    def stop_call(self, profile_home: Path, session_id: str, **named: str) -> bool:
        """End one tool call of the chat, its turn going on: ``turn_id`` (the admission) and ``call_id``, or the
        ``handle`` of one in the background. False when the call is over."""

        return self._run(profile_home, lambda rpc: rpc(_RUNNING + "stop_call", session_id=session_id, **named))["stopped"]

    def background_call(self, profile_home: Path, session_id: str, turn_id: str, call_id: str) -> dict[str, Any]:
        """Send one tool call of the running turn to the background: ``long_tool_calls.request_promotion``'s answer."""

        return self._run(profile_home, lambda rpc: rpc(
            _RUNNING + "background_call", session_id=session_id, turn_id=turn_id, call_id=call_id))

    def connect_chrome(self, profile_home: Path, session_id: str, persona_id: str, connect: bool) -> dict[str, Any]:
        """Start the chat's own Chrome, or close it: ``chat_tools.chat_chrome.chrome_connect_rpc``'s answer. A browser's
        first start is slower than any other call."""

        async def verb(rpc, _next):
            await rpc("session.resume", session_id=session_id, omit_messages=True)  # a chat nobody has open yet
            return await rpc("plugin.eternia-harness.chrome.connect", session_id=session_id, persona_id=persona_id,
                             connect=connect)

        return self.converse(profile_home, verb, timeout=_CHROME_WITHIN_SECONDS)

    def prompts(self, profile_home: Path, session_id: str) -> list[dict[str, Any]]:
        """The approvals and questions the chat waits on now, as its viewers are shown them."""

        return self._run(profile_home, lambda rpc: rpc(
            "session.resume", session_id=session_id, omit_messages=True))["prompts"]

    def answer_approval(self, profile_home: Path, session_id: str, prompt_id: str, choice: str) -> bool:
        """Answer the approval ``prompt_id`` and no other, as the machine's owner; False when it no longer waits."""

        async def verb(rpc):
            chat = await rpc("session.resume", session_id=session_id, omit_messages=True)
            for prompt in chat["prompts"]:
                # MUTATION: drop the id and a late answer settles whatever the agent asked next.
                if (prompt["kind"], prompt["prompt_id"]) == ("approval", prompt_id):
                    return await rpc("approval.respond", session_id=session_id, prompt_id=prompt["prompt_id"],
                                     choice=choice, execution_generation=prompt["execution_generation"])
            return {}

        return self._run(profile_home, verb, approves=True).get("status") == "resolved"

    def _run(self, profile_home: Path, verb, subject: str | None = None, *,
             approves: bool = False) -> Any:
        return self.converse(profile_home, lambda rpc, _next: verb(rpc), subject, answers=approves, again=True)

    def converse(self, profile_home: Path, verb, subject: str | None = None, *, answers: bool = False,
                 timeout: float | None = _CALL_TIMEOUT_SECONDS, again: bool = False) -> Any:
        """``await verb(rpc, next_event)`` on one connection: ``rpc(method, **params)``, and ``next_event(seconds)``, the
        next event's params (``type``, ``session_id``, ``payload``) or None when none came. For a sender that stays on
        its turn's chat (a group chat's member turn); ``timeout`` None lets it stay as long as it needs. ``answers``:
        the call carries a person's answer to an approval or a question. ``again``: it may be said twice."""

        from gateway.owner_identity import host_owner_subject
        from gateway.session_identity import parse_authenticated_subject

        from agent_runtime.store import owner_in_this_process

        owner = host_owner_subject()
        subject = owner if subject is None else subject  # a receipt or a settle starts no turn: the owner's own call
        if subject != owner and parse_authenticated_subject(subject) is None:
            raise ValueError("a turn acts for this machine's owner or an auth:v1:[provider, issuer, user] subject")

        gateway, loop = self._gateway, self._loop
        if gateway is None and (here := owner_in_this_process()) is not None:
            from hermes_cli.gateway_client import GatewayUnavailableError

            try:
                gateway, loop = here.start()
            except GatewayUnavailableError as exc:
                if exc.reason_code != "owner_not_ours":
                    raise
                # MUTATION: raise it and test_agents_are_asked_where_another_hermes_runs_the_chats is answered by nobody.
                return _asked_elsewhere(here, Path(profile_home), verb, subject, answers=answers, timeout=timeout, again=again)

        async def call():
            async with (_dialed(Path(profile_home), None if subject == owner else subject) if gateway is None
                        else _in_process(gateway, Path(profile_home), subject, answers)) as (rpc, events):
                return await verb(_without_the_banner(rpc), functools.partial(_next_event, events))

        if loop is None:
            # Its own context: the profile override below ends with the call.
            return contextvars.copy_context().run(asyncio.run, call())
        return asyncio.run_coroutine_threadsafe(asyncio.wait_for(call(), timeout), loop).result()


def _asked_elsewhere(here: Any, profile_home: Path, verb, subject: str, *, answers: bool, timeout: float | None,
                     again: bool) -> Any:
    """Another Hermes runs these chats until the person stops it: asked there, and here as soon as that one has ended. None
    is started for it. Said twice only with ``again``: a message's id admits it once, whichever of the two hears it."""

    from gateway.owner_identity import host_owner_subject
    from hermes_cli.gateway_client import GatewayClientError, GatewayRPCError, GatewayUnavailableError, connect_gateway
    from hermes_cli.gateway_runtime import attachable, discover_gateway_endpoint

    until, said = time.monotonic() + _CHANGES_OVER_WITHIN_S, False

    async def call(endpoint):
        nonlocal said
        async with connect_gateway(endpoint, subject=None if subject == host_owner_subject() else subject) as other:
            said = True
            return await verb(_without_the_banner(other.rpc), functools.partial(_next_event, other.events))

    def asked():
        from hermes_constants import set_hermes_home_override

        set_hermes_home_override(profile_home)  # whose chats: the ticket is minted for this profile alone
        if attachable(found := discover_gateway_endpoint(profile_home)):
            return asyncio.run(call(found.endpoint))
        raise GatewayUnavailableError(f"gateway {found.state}: {found.reason_code or 'not_ready'}", found.state, found.reason_code)

    while True:
        try:
            return contextvars.copy_context().run(asked)
        except GatewayClientError as exc:
            leaves = not isinstance(exc, GatewayRPCError) or str(exc) in _IT_LEAVES
            # MUTATION: raise it and test_a_message_sent_as_the_other_hermes_ends_is_taken_here_once is refused.
            if not leaves or said and not again or time.monotonic() >= until:
                raise
        time.sleep(0.25)
        try:
            running = here.start()
        except GatewayUnavailableError as exc:
            if exc.reason_code != "owner_not_ours":
                raise
        else:
            return AuthorityClient(*running).converse(profile_home, verb, subject, answers=answers, timeout=timeout)


def _without_the_banner(rpc: Any) -> Any:
    """A chat opened or made here answers without upstream's list of every tool, skill and the git branch, a second's
    work nobody here reads: as for Eternia's own window, by naming whom the connection acts for. Nobody: it keeps the
    reach it has (``chat_binding.acting_account``)."""
    named = False

    async def asked(method: str, **params: Any) -> Any:
        nonlocal named
        if not named and method in ("session.create", "session.resume"):
            named = True
            # MUTATION: leave it out and test_no_opened_chat_of_eternias_builds_the_terminals_banner finds it built.
            await rpc("plugin.eternia-harness.chat_owner.acting", client_scope=None)
        return await rpc(method, **params)

    return asked


async def submit_alone(rpc: Any, *, submission_id: str, **turn: Any) -> dict[str, Any]:
    """``prompt.submit``, a turn of its own when no person typed the message (its id opens with a kind, ``sched:``).
    Upstream runs a sender's waiting messages as one turn, and only the first one's run record would count. It joins
    none sent by another client, and the client's name, which it reads for nothing else, is this message's own."""

    if ":" in submission_id:
        # MUTATION: skip this and test_two_waiting_requests_of_one_agent_are_two_turns reads one record for both.
        await rpc("client.capabilities", client={
            "name": "eternia-run", "version": hashlib.sha256(submission_id.encode()).hexdigest()})
    return await rpc("prompt.submit", submission_id=submission_id, **turn)


@asynccontextmanager
async def _dialed(profile_home: Path, subject: str | None):
    """``subject`` None: the machine's owner, whom the owner's control socket names by itself."""
    from hermes_cli.gateway_client import GatewayUnavailableError, connect_gateway
    from hermes_cli.gateway_runtime import attachable, ensure_gateway_runtime
    from hermes_constants import set_hermes_home_override

    set_hermes_home_override(profile_home)  # whose chats: the ticket is minted for this profile alone
    found = await asyncio.to_thread(ensure_gateway_runtime, profile_home, idle_exit=True, sessions_only=True)
    if not attachable(found):
        raise GatewayUnavailableError(f"gateway {found.state}: {found.reason_code or 'not_ready'}", found.state,
                                      found.reason_code)
    async with connect_gateway(found.endpoint, subject=subject) as client:
        yield client.rpc, client.events


@asynccontextmanager
async def _in_process(gateway: Any, profile_home: Path, subject: str, answers: bool = False):
    """``answers``: only the call that carries a person's answer may settle an approval or a question; a sender
    never does."""
    from gateway.session_controls import AuthorityConnection
    from hermes_cli.gateway_client import GatewayUnavailableError, rpc_error
    from hermes_constants import profile_name_for_home

    primary, calls, events = gateway.session_authority, itertools.count(1), asyncio.Queue()
    # A native client's host ticket, less what a sender never does (``create`` also opens an old chat).
    heard = _Heard(events)
    connection = AuthorityConnection(primary, heard, {
        "user_id": subject, "provider": "local", "profile_id": primary.profile_id,
        "instance_id": primary.instance_id, "native_bootstrap": True, "profile_scope": "host",
        "capabilities": ["session:create", "session:read", "session:submit", "session:control",
                         *(("session:approve", "session:respond") if answers else ())]}, operator=True)
    # The profile picks the connection, not each call: ``session.automation`` takes no ``profile``.
    serving = connection.serving_connection({"profile": profile_name_for_home(profile_home)})

    async def rpc(method: str, **params: Any) -> dict[str, Any]:
        if serving is None:
            raise GatewayUnavailableError("the gateway does not serve this profile", "not_served", "profile_mismatch")
        if method == "client.capabilities":  # upstream's socket answers it before the session owner
            heard.client_identity = params["client"]
            return {}
        reply = await serving.dispatch({"jsonrpc": "2.0", "id": next(calls), "method": method, "params": params})
        if "error" in reply:
            raise rpc_error(reply["error"])
        return reply["result"]

    try:
        yield rpc, events
    finally:
        await connection.close()


class _Heard:
    """The in-process connection's transport: its frames wait on the caller's queue, which ends with the connection."""

    client_identity: dict[str, str] | None = None  # who is calling, as ``submit_alone`` names it

    def __init__(self, events: asyncio.Queue) -> None:
        self._events, self._loop = events, asyncio.get_running_loop()

    def write(self, frame: dict[str, Any]) -> bool:
        self._loop.call_soon_threadsafe(self._events.put_nowait, frame)
        return True

    def close(self) -> None:
        pass


async def _next_event(events: asyncio.Queue, seconds: float) -> dict[str, Any] | None:
    try:
        frame = await asyncio.wait_for(events.get(), seconds)
    except TimeoutError:
        return None
    if isinstance(frame, Exception):  # upstream's client puts the lost connection here, behind the last event
        raise frame
    return frame.get("params") if frame.get("method") == "event" else None
