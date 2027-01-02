"""One paired device's gate to the session owner: every frame of its chat link, in both directions, passes here.

:meth:`DeviceGate.ask` takes a device's frame and answers what goes on to the owner, or the refusal the device gets;
:meth:`DeviceGate.tell` takes the owner's and answers what the device may see, or None. Each first reads the pairing,
the access switch and the bound account again (:class:`GateClosed` ends the link), so unpairing and turning access off
hold from the next frame. On a phone the "device" is a computer the phone granted: its grant and the phone's live sign-in
are read instead, and the computer is held to the same verbs. It knows no socket: ``gateway_relay`` runs it.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Mapping
from functools import partial
from pathlib import Path
from typing import Any

from agent_runtime.chat_binding import FIRST_MESSAGE
from agent_runtime.serve_process.gateway_verbs import (
    PLUGIN, ATTACHES, DEVICE_VERBS, DROPPED, HELPERS, LISTS, MOVES, MUTATIONS, STAMPS, WRITES, DeviceVerb)
from agent_runtime.serve_process.gateway_view import device_event, device_refusal, device_result
from agent_runtime.vocabulary import CALLER_COMPUTER

__layer__ = "lanes"
__all__ = ["RELAYS_OWN", "DeviceGate", "GateClosed"]

logger = logging.getLogger(__name__)
#: Old chats a list settles before it answers: 500 took over a minute. The next list settles the next ones.
_AT_ONCE = 100


class GateClosed(Exception):
    """The link ends: ``reason`` is the ``gw_end`` word."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _Refused(Exception):
    def __init__(self, reason: str, **data: Any) -> None:
        super().__init__(reason)
        self.data = {"reason": reason, **data}


#: The id of what the relay asks for itself.
RELAYS_OWN = "device"


def _first_message(said: Any, name: str = "state") -> dict[str, Any] | None:
    """A word about this program alone, and no more of the frame than that word."""
    state = said.get(name) if isinstance(said, Mapping) else None
    return {"jsonrpc": "2.0", "method": "event", "params": {"type": FIRST_MESSAGE, "payload": {"state": state}}} if (
        state in ("loading", "loaded")) else None


class DeviceGate:
    def __init__(self, caller: Any, computer: Any = None, *, grant: Any = None) -> None:
        """``computer`` calls the owner as this computer itself (``turn_requests.AuthorityClient``): the owner shows and
        hands over a chat it has not opened yet to nobody else. ``grant``: a calling computer's proven one
        (``peer_calls.ComputerBinding``)."""

        from agent_runtime.turn_requests import AuthorityClient

        self._caller, self._computer, self._grant = caller, computer or AuthorityClient(), grant
        self.scope = self._standing()
        self._lock = threading.Lock()
        #: Request id -> (its verb, its agent's home, its chat), until the owner answers.
        self._asked: dict[Any, tuple[str, Path, str | None]] = {}
        #: The chats this link opened, whose events it hears; the ones it made, not yet stamped among them.
        self._open: set[str] = set()
        self._lies: dict[str, set[str]] = {}  # where the attachments of each chat it opened lie
        self._made: set[str] = set()
        #: The profiles this link found no old chat left in.
        self._settled_homes: set[Path] = set()
        #: The chats known to be open to the owner, so to a device (:meth:`_open_as_computer`).
        self._opened: set[str] = set()
        #: ``(chat, helper)`` pairs this link was shown. A starting helper's record names its chat before its own id.
        self._helpers: set[tuple[str, str]] = set()
        #: Chat -> the connection of this computer's Eternia last asked to follow it.
        self._followed: dict[str, Any] = {}
        #: What this link uploaded: the file's name -> the owner's staging path, which the device never learns.
        self._staged: dict[str, str] = {}
        #: The same for a file, which a message names in its words: the device's ``@file:`` reference -> the owner's.
        self._refs: dict[str, str] = {}

    @property
    def subject(self) -> str:
        """Whom the owner's connection acts for: the account, never the machine's owner, so its turns reach this
        computer's app tools as a paired device's do, and one account's phone and tablet are one author."""

        return "auth:v1:" + json.dumps(["eternia-device", self._caller.namespace or "root", self.scope],
                                       separators=(",", ":"))

    @property
    def label(self) -> dict[str, str]:
        """What the owner writes beside this device's or computer's messages (``devices.left_waiting``)."""

        from agent_runtime.devices import computer_label, device_label

        if self._caller.kind == CALLER_COMPUTER:
            return computer_label(self._caller.computer_id)
        return device_label(self._caller.device_id)

    # -- the device's frames ------------------------------------------------

    def ask(self, frame: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        """``(to the owner, to the device)``: one of them, or neither for a frame that asks nothing."""

        self._check_standing()
        if not isinstance(frame, Mapping) or "method" not in frame:
            return None, None  # a response: the owner's own requests never reach a device, so it answers none
        rid, verb, params = frame.get("id"), frame.get("method"), frame.get("params") or {}
        if type(rid) not in (int, str):
            return None, None
        try:
            spec = DEVICE_VERBS.get(verb) if isinstance(verb, str) else None
            if spec is None:
                # MUTATION: pass an unlisted verb on and test_every_verb_outside_the_table_is_refused reaches the owner.
                raise _Refused("method_not_allowed")
            self._authorize(verb, spec)
            if not isinstance(params, Mapping):
                raise _Refused("invalid_params")
            params = {key: value for key, value in params.items() if key not in DROPPED}
            if unknown := sorted(set(params) - spec.params):
                raise _Refused("invalid_params", fields=unknown)
            home, seats = self._agent(params.get("profile"))
            if verb in LISTS and home not in self._settled_homes:
                self._settle_old_chats(home)
            chat = self._chat(verb, spec, params, home)
            params = self._settled(verb, params, seats)
            if chat is not None and chat not in self._made:
                self._open_as_computer(home, chat)
            # The chats no window holds open, asked as this computer; ``_listed`` keeps this account's.
            if verb == "session.list" and params.get("scope") == "stored":
                stored = self._as_computer(home, verb, {k: v for k, v in params.items() if k != "profile"})
                return None, {"jsonrpc": "2.0", "id": rid, "result": self._answer(verb, home, None, stored)}
            with self._lock:
                # MUTATION: allow a second and one reply is shown under the other verb's rule.
                if rid in self._asked:
                    raise _Refused("invalid_params", field="id")
                self._asked[rid] = (verb, home, chat)
            if (first := _FIRST.get(verb)) is not None:
                first(self, params)
        except _Refused as refused:
            return None, _error(rid, {"code": 4001, "message": refused.data["reason"], "data": refused.data})
        return {"jsonrpc": "2.0", "id": rid, "method": verb, "params": params}, None

    def _authorize(self, verb: str, spec: DeviceVerb) -> None:
        from agent_runtime.serve_methods import authorize_call

        decision = authorize_call(spec.tier, self._caller, method=f"gw:{verb}")
        if not decision.ok:
            raise _Refused(decision.reason)

    def _agent(self, profile: Any) -> tuple[Path, list[Any]]:
        """The profile's home and its agents in a workspace this account may read; a profile with none is not named."""

        from agent_runtime.agents import profile_seats
        from hermes_cli.profiles import get_profile_dir

        try:
            home = Path(get_profile_dir(profile)) if isinstance(profile, str) and profile else None
        except ValueError:
            home = None
        # MUTATION: keep every seat and test_another_accounts_chat_and_agent_are_refused opens a workspace not its own.
        seats = [] if home is None else [seat for seat in profile_seats(home) if self._may_read(seat)]
        if not seats:
            raise _Refused("profile_not_available")
        return home, seats

    def _may_read(self, seat: Any) -> bool:
        from agent_runtime.workspace_access import Access, AccessCheck

        return AccessCheck(self._reader()).instance(seat) is Access.ALLOWED

    def _reader(self) -> Any:
        from agent_runtime.devices import on_own_account
        from agent_runtime.workspace_access import AccessReader

        return AccessReader(self.scope, False, on_own_account(
            self._caller, self.scope, grant_current=self._grant and self._grant.current))

    def _who_sent(self, line: Any) -> Any:
        """A facts line with the agent that sent the message named only when this account may read that agent
        (``agent:<instance id>``); of another it learns that an agent wrote. What the turn spent, and on whose sign-in,
        stays on this computer; so do the words under a reply (``reply_added``), which name files by their path here."""

        from agent_runtime.agents import PersonaInstanceStore, instance_for_id

        if isinstance(line, Mapping):
            line = {key: value for key, value in line.items() if key not in ("usage", "reply_added")}
        origin = line.get("origin") if isinstance(line, Mapping) else None
        if not isinstance(origin, Mapping) or origin.get("kind") not in ("agent", "delivery"):
            return line
        named = str((origin.get("sender") or {}).get("id") or "").removeprefix("agent:")
        found = instance_for_id(named, PersonaInstanceStore().list_all()) if named else None
        # MUTATION: answer the line and test_a_device_is_told_of_no_agent's phone reads the other account's agent.
        if found is not None and self._may_read(found[1]):
            return line
        return {**line, "origin": {key: value for key, value in origin.items() if key != "sender"}}

    def _told(self, event: dict[str, Any]) -> dict[str, Any]:
        facts = event.get("type") == PLUGIN + "turn.facts"
        return {**event, "payload": self._who_sent(event.get("payload"))} if facts else event

    def _facts(self, _home: Path, _chat: str | None, result: Mapping[str, Any]) -> Mapping[str, Any]:
        return {**result, "facts": [self._who_sent(line) for line in _rows(result.get("facts"))]}

    def _chat(self, verb: str, spec: DeviceVerb, params: dict[str, Any], home: Path) -> str | None:
        if not spec.chat and "session_id" not in params:
            return None
        chat = params.get("session_id")
        if not isinstance(chat, str) or not chat:
            raise _Refused("invalid_params", field="session_id")
        # A chat this link just made is nobody's until its stamp: it takes that, or goes again.
        made = chat in self._made and (verb == STAMPS or (verb == "session.mutate"
                                                          and params.get("operation") == "delete"))
        # MUTATION: drop the read and test_another_accounts_chat_and_agent_are_refused reads the other's chat.
        if not made and chat not in self._readable(home, [chat]):
            why = self._settle_old_chats(home, chat)
            if chat not in self._readable(home, [chat]):
                raise _Refused(why or "conversation_owner_changed", **({"field": "old_chat"} if why else {}))
        helper = params.get("subagent_id")
        # MUTATION: drop the shown pairs and test_a_device_reaches_only_its_own_chats_helpers cannot open one that starts.
        if verb in HELPERS and (chat, str(helper)) not in self._helpers and not self._reaches(home, helper):
            raise _Refused("not_found", field="subagent_id")
        if verb == "session.steer":
            self._own_turn(home, chat, params.get("execution_generation"))
        return chat

    def _own_turn(self, home: Path, chat: str, generation: Any) -> None:
        """A steer joins a turn this account started, and no other: a turn runs with what its sender lent it (a course
        grant, skills), and the owner never compares who steers. ``delivered`` False: nothing of it arrived, so the
        device may send it as a message of its own. The owner holds the steer to the same generation."""

        from persistence_assembly import open_persistence_reader

        with open_persistence_reader(home) as db:
            root = next(iter(db.lineage.lineage(chat)), chat)  # a compressed chat's turns keep its first id
            senders = {row.principal_id for row in db.admissions.list(session_id=root)
                       if row.status == "started" and row.generation == generation}
        if not senders:
            raise _Refused("stale_generation", delivered=False)
        # A result that waited beside the person's message runs in their turn.
        # MUTATION: skip this and test_a_device_steers_no_turn_another_sender_started acts on the computer's course grant.
        if {sender for sender in senders if not sender.startswith("automation:")} != {self.subject}:
            raise _Refused("turn_of_another_sender", delivered=False)

    def _settle_old_chats(self, home: Path, chat: str | None = None) -> str | None:
        """The profile's chats from before the session authority, made ready for it as this computer's own Eternia has
        them made: the newest at each list until none is left, or ``chat`` alone when a device names one the profile
        does not hold yet, and why it could not be. One the profile holds, the owner settles itself as it opens."""

        from agent_runtime.chats import chat_session_db_path
        from agent_runtime.old_chats import adopt_legacy_chats

        # MUTATION: skip this and test_a_device_opens_an_old_chat_first finds no chat.
        settled = adopt_legacy_chats(home, only=None if chat is None else [chat], limit=_AT_ONCE, wait_s=0.0)
        if chat is None and not settled["left"]:
            self._settled_homes.add(home)
        why = settled["waiting"].get(chat) or settled.get("refused", {}).get("reason")
        # MUTATION: answer the reason to anyone and the same test's other account learns the chat exists.
        return why if why and chat and chat in self._readable(chat_session_db_path().parent, [chat]) else None

    def _hear(self, params: dict[str, Any]) -> None:
        self._open.add(params["session_id"])  # its events may come before the reply

    def _follow_here(self, params: dict[str, Any]) -> None:
        """This computer's Eternia, when it is open, answers the app tools of a chat only a device has open. Asked
        once, and again after a refusal: its own connection to the owner may be back. Without them the turn runs."""

        from agent_runtime.app_functions import (
            FOLLOW_METHOD, ORIGIN_PAIRED_DEVICE, device_local_launcher_link,
        )
        from agent_runtime.vocabulary import ClientRequestFailed

        chat, link = params["session_id"], device_local_launcher_link(ORIGIN_PAIRED_DEVICE)
        # MUTATION: ask each time and a silent Eternia holds every message of a device for the whole wait.
        if link is None or self._followed.get(chat) is link.sink:
            return
        self._followed[chat] = link.sink
        try:
            link.request(FOLLOW_METHOD, {"profile": params["profile"], "session_id": chat})
        except ClientRequestFailed as failed:
            if not failed.timed_out:
                del self._followed[chat]
            logger.info("this computer's Eternia does not follow a device's chat: %s", failed.message)

    def _as_computer(self, home: Path, verb: str, params: dict[str, Any]) -> dict[str, Any]:
        from hermes_cli.gateway_client import GatewayRPCError

        try:
            return self._computer.converse(home, lambda rpc, _next: rpc(verb, **params))
        except GatewayRPCError as refused:  # its text is the owner's bounded reason
            raise _Refused(str(refused), **({"field": "old_chat"} if refused.data.get("field") == "old_chat" else {})
                           ) from None

    def _open_as_computer(self, home: Path, chat: str) -> None:
        """An old chat is a device's to read and never to write in until this computer opened it once."""

        from persistence_assembly import open_persistence_reader

        if chat in self._opened:
            return
        with open_persistence_reader(home) as db:
            row = db.sessions.get(chat)
        # MUTATION: skip the call and test_a_device_opens_an_old_chat_first is answered session_read_only.
        if row is not None and not row.chat_id:
            self._as_computer(home, "session.resume", {"session_id": chat, "omit_messages": True})
        self._opened.add(chat)

    def _reaches(self, home: Path, helper: Any) -> bool:
        from agent_runtime.chat_binding import account_reaches_helper

        # MUTATION: answer True and test_a_device_reaches_only_its_own_chats_helpers reads the other's helper.
        return isinstance(helper, str) and account_reaches_helper(
            home, helper, client_scope=self.scope, reads_agent=self._reads_agent)

    def _readable(self, home: Path, chats: list[str]) -> frozenset[str]:
        from agent_runtime.chat_binding import readable_profile_chats

        # MUTATION: leave ``reads_agent`` out and one agent's workspace opens another's chats in the same profile.
        return readable_profile_chats(home, chats, client_scope=self.scope, reads_agent=self._reads_agent)

    def _reads_agent(self, instance_id: str) -> bool:
        from agent_runtime.chat_history import AgentReach

        return AgentReach(self._reader).refuses(instance_id) is None

    def _settled(self, verb: str, params: dict[str, Any], seats: list[Any]) -> dict[str, Any]:
        """The parameters as the owner gets them: the account and the uploads are this gate's to say."""

        if "client_scope" in DEVICE_VERBS[verb].params:
            params["client_scope"] = self.scope
        if (settle := _ASKS.get(verb)) is not None:
            settle(self, params, seats)
        return params

    def _creates(self, params: dict[str, Any], _seats: list[Any]) -> None:
        params["source"] = "gui"
        if type(params.get("follow_profile_config", True)) is not bool:
            raise _Refused("invalid_params", field="follow_profile_config")

    def _stamps(self, params: dict[str, Any], seats: list[Any]) -> None:
        from agent_runtime.agents import instance_for_id

        # MUTATION: drop it and test_a_device_moves_its_own_chat_alone puts one on a copy its account may not read.
        if instance_for_id(params.get("persona_instance_id"), seats) is None:
            raise _Refused("profile_not_available")

    def _changes(self, params: dict[str, Any], _seats: list[Any]) -> None:
        if params.get("operation") not in MUTATIONS:
            raise _Refused("method_not_allowed")

    def _attaches(self, params: dict[str, Any], _seats: list[Any]) -> None:
        name = params.get("name")
        if not isinstance(name, str) or not name.strip() or re.search(r"[\\/]", name):
            raise _Refused("invalid_params", field="name")
        if not isinstance(params.get("data_url"), str):
            raise _Refused("invalid_params", field="data_url")

    def _writes(self, params: dict[str, Any], _seats: list[Any]) -> None:
        override = params.get("model_override")
        if override is not None and (not isinstance(override, Mapping) or set(override) - {"model", "provider"}):
            raise _Refused("invalid_params", field="model_override")
        if isinstance(params.get("attachments"), list):
            params["attachments"] = [self._uploaded(item) for item in params["attachments"]]
        if isinstance(params.get("text"), str):
            from agent_runtime.chat_media import remote_words

            # MUTATION: send the words as they came and test_a_device_names_no_file_of_this_computer reads another's.
            params["text"] = remote_words(params["text"], self._refs)

    def _uploaded(self, item: Any) -> dict[str, Any]:
        path = self._staged.get(str(item.get("path"))) if isinstance(item, Mapping) else None
        if path is None:
            raise _Refused("invalid_params", field="attachments")
        return {**item, "path": path}

    # -- the owner's frames -------------------------------------------------

    def tell(self, frame: Any) -> dict[str, Any] | None:
        self._check_standing()
        if not isinstance(frame, Mapping):
            return None
        if frame.get("method") == "event":
            params = frame.get("params")
            if isinstance(params, Mapping) and params.get("type") == FIRST_MESSAGE:
                return _first_message(params.get("payload"))
            chat = params.get("session_id") if isinstance(params, Mapping) else None
            # MUTATION: skip the open set and an event of a chat this link never opened is told.
            shown = device_event(params, partial(_files_of, chat),
                                 self._lies.setdefault(chat, set())) if chat in self._open else None
            return None if shown is None else {"jsonrpc": "2.0", "method": "event", "params": self._told(shown)}
        if "method" in frame:
            return None  # the owner asks this computer (a password, a connection), never a device
        rid = frame.get("id")
        with self._lock:
            asked = self._asked.pop(rid, None) if type(rid) in (int, str) else None
        if asked is None:  # the relay's own: what this computer's Eternia reads in its answer, a device hears
            return _first_message(frame.get("result"), "first_message") if rid == RELAYS_OWN else None
        if "error" in frame:
            return _error(rid, device_refusal(frame["error"]))
        try:
            return {"jsonrpc": "2.0", "id": rid, "result": self._answer(*asked, frame.get("result"))}
        except _Refused as refused:
            return _error(rid, {"code": 4001, "message": refused.data["reason"], "data": refused.data})

    def _answer(self, verb: str, home: Path, chat: str | None, result: Any) -> dict[str, Any]:
        result, settle = result if isinstance(result, Mapping) else {}, _SETTLES.get(verb)
        opened = str(result.get("session_id") or chat)
        shown = device_result(verb, result if settle is None else settle(self, home, chat, result),
                              partial(_files_of, opened), self._lies.setdefault(opened, set()))
        if isinstance(shown.get("events"), list):  # the chat's replayed ones
            shown["events"] = [self._told(event) for event in shown["events"]]
        return shown

    def _created(self, _home: Path, _chat: str | None, result: Mapping[str, Any]) -> Mapping[str, Any]:
        self._made.add(str(result.get("session_id")))
        self._open.add(str(result.get("session_id")))
        return result

    def _resumed(self, home: Path, chat: str | None, result: Mapping[str, Any]) -> Mapping[str, Any]:
        opened = str(result.get("session_id"))  # the chat that holds the one asked for: a rotation's newest
        if opened != chat and opened not in self._readable(home, [opened]):
            raise _Refused("conversation_owner_changed")
        self._open.add(opened)
        from agent_runtime.turn_run import with_refused_calls

        return {**result, "messages": with_refused_calls(opened, result["messages"], home)} if "messages" in result else result

    def _detached(self, _home: Path, chat: str | None, result: Mapping[str, Any]) -> Mapping[str, Any]:
        self._open.discard(str(chat))
        return result

    def _listed(self, home: Path, _chat: str | None, result: Mapping[str, Any]) -> Mapping[str, Any]:
        rows = _rows(result.get("sessions"))
        mine = self._readable(home, [str(row.get("session_id")) for row in rows])
        return {**result, "sessions": [row for row in rows if row.get("session_id") in mine]}

    def _helped(self, home: Path, chat: str | None, result: Mapping[str, Any]) -> Mapping[str, Any]:
        rows = [row for row in _rows(result.get("subagents")) if self._reaches(
            home, row.get("child_session_id") or row.get("subagent_id"))]
        self._helpers.update((str(chat), str(row.get("subagent_id"))) for row in rows)
        return {**result, "subagents": rows}

    def _attached(self, _home: Path, _chat: str | None, result: Mapping[str, Any]) -> Mapping[str, Any]:
        path = str(result.get("path") or "")
        name = Path(path).name
        self._staged[name] = path
        shown = {**result, "path": name}
        if ref := str(result.get("ref_text") or ""):
            shown["ref_text"] = ref.replace(str(result.get("ref_path")), name)
            self._refs[shown["ref_text"]] = ref
        return shown

    # -- the pairing --------------------------------------------------------

    def _check_standing(self) -> None:
        from agent_runtime.agents import account_said_to_be_out
        from agent_runtime.devices import REASON_ACCESS_OFF, gateway_access_allowed

        # MUTATION: skip this and test_a_chat_link_ends_with_the_sign_in hears the owner's next word.
        if account_said_to_be_out():
            raise GateClosed("account_signed_out")
        # MUTATION: keep the first answer and the unpaired device of test_unpairing_access_off_and_a_gone_owner_each_end
        # _a_live_link stays connected.
        if self._standing() != self.scope:
            raise GateClosed("unpaired")
        if self._grant is None and not gateway_access_allowed():  # a phone's switch for a computer is the grant
            raise GateClosed(REASON_ACCESS_OFF)

    def _standing(self) -> str:
        """The account the pairing binds now. One that is gone, or binds none, is no device: never "signed out"."""

        if self._caller.kind == CALLER_COMPUTER:
            # MUTATION: keep the first answer and test_every_agent_of_the_account_chats_with_the_person_and_with_a_granted_computer goes on.
            scope = self._grant and self._grant.scope_for(self._caller.computer_id, self._caller.computer_grant)
            if not scope:
                raise GateClosed("unpaired")
            return scope
        row = self._device_row()
        # MUTATION: answer None for a pairing with no account and it reads every account's chats.
        if row is None or row.revoked or row.client_scope is None:
            raise GateClosed("unpaired")
        return row.client_scope

    def _device_row(self) -> Any:
        """The device's row, read again only when its file changed: a reply streams many frames a second."""

        from agent_runtime.devices import current_device, peer_store_root

        return current_device(peer_store_root(), self._caller.device_id)


#: What a verb's parameters must hold, and what the gate says of them itself, before the owner gets them.
_ASKS = {"session.create": DeviceGate._creates, STAMPS: DeviceGate._stamps, MOVES: DeviceGate._stamps,
         "session.mutate": DeviceGate._changes,
         "file.attach": DeviceGate._attaches, **dict.fromkeys(WRITES, DeviceGate._writes)}
#: What happens here just before the owner gets the verb.
_FIRST = {"session.resume": DeviceGate._hear, "prompt.submit": DeviceGate._follow_here}
#: What a verb's reply settles in the gate before it is shown.
_SETTLES = {"session.create": DeviceGate._created, "session.resume": DeviceGate._resumed,
            "session.detach": DeviceGate._detached, "session.list": DeviceGate._listed,
            "subagent.list": DeviceGate._helped, PLUGIN + "turn_facts": DeviceGate._facts,
            **dict.fromkeys(ATTACHES, DeviceGate._attached)}


def _files_of(chat: Any, name: str, args: Any, result: Any) -> dict[str, Any]:
    """The files a call changed, and a patch's diff: kept under the chat's first id, whose account alone opens it
    (``runtime.media.get``)."""

    from agent_runtime.chat_media import patch_diff_of
    from agent_runtime.turn_run import tool_extra
    from agent_runtime.chats import ChatNotFound, open_chat

    changed = tool_extra(name, args, result).get("changed_paths")
    files = {"changed_paths": changed} if changed else {}
    if not isinstance(result, Mapping) or not result.get("diff"):
        return files
    try:
        with open_chat(str(chat)) as (held, _):
            root = str(held.root["id"])
    except ChatNotFound:
        return files
    return files | (patch_diff_of(result, root_session_id=root) or {})


def _rows(rows: Any) -> list[Mapping[str, Any]]:
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def _error(rid: Any, error: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": error}
