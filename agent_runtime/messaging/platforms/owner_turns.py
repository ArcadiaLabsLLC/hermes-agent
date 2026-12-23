"""A platform message: one turn of the bound agent's home chat on its session owner, its reply sent back once.

The message is written down before anything is sent (``store/messaging/turns/<platform>/<update id>.json``) and its
note goes only when the reply is on the platform, so neither a stopped serve, a dead owner nor a dead network loses
one. A worker thread walks the notes in the order they came:

* ``new``: submitted as ``msg:<platform>:<update id>``, under the sender's own subject (never the machine owner's), as
  an unattended lent run like a schedule's. An owner that does not answer is asked again; its refusal is told.
* ``sent``: read in the chat's own store until the turn ended. A turn lost with its owner is settled and said, never
  run again.
* ``reply``: sent, and sent again while the platform does not take it, for a day. A serve that stopped mid-send
  cannot know whether it arrived: the second copy says so.
* ``follow``: the turn left work in the background. What the chat says of it later becomes a note of its own and goes
  to the same place, once (``chat_turn.background_answers``); that note stays as ``done`` while another may name it.

An update delivered again finds its note, or once answered its admission in the chat's store.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import path_here
from agent_runtime.messaging.locations import messaging_turns_dir
from agent_runtime.messaging.platforms.models import Platform
from agent_runtime.messaging.platforms.transport import InboundMessage, Transport
from agent_runtime.observability import emit
from agent_runtime.vocabulary import MESSAGING_SUBJECT_PROVIDER, iso_timestamp, write_json_atomic
from agent_runtime.work import Reason as WorkReason
from agent_runtime.work import WorkRefused

__layer__ = "lanes"
__all__ = ["OwnerTurns"]

logger = logging.getLogger(__name__)

WATCH_SECONDS = 1.0
#: How often the cards' ``look`` reads what the owner waits for.
LOOK_SECONDS = 2.0
RETRY_SECONDS = (5.0, 15.0, 60.0, 300.0)
#: How long a reply the platform does not take is kept.
KEEP_REPLY_SECONDS = 24 * 3600.0
#: How long the answers of work left in the background are waited for, and how often they are looked for.
FOLLOW_SECONDS, FOLLOW_LOOK_SECONDS = 7 * 24 * 3600.0, 5.0
QUEUED_NOTICE = "Queued behind the current reply."
KEPT_NOTICE = "Hermes can't take messages right now. Yours is kept and goes in as soon as it can."
TEXT_ONLY = "Only text reaches the agent from here. Send it as words."
MAYBE_TWICE = "(You may have this answer already.)\n"
#: A start that may work later: nothing was sent, or what was sent is asked about again under the same id.
_LATER = frozenset({WorkReason.UNAVAILABLE, WorkReason.UNKNOWN, WorkReason.DRAIN_BEGUN})


class OwnerTurns:
    """``turns`` is the serve's ``PersonaTurnExecutor``; ``client`` its ``AuthorityClient``; ``scope`` the serve's
    home; ``look`` the approval cards' own round (``ApprovalCards.look``), run on this thread."""

    def __init__(self, transport: Transport, turns: Any, client: Any, *, platform: Platform,
                 scope: Callable[[], Any], look: Callable[[], None] = lambda: None) -> None:
        self.transport, self.turns, self.client, self.platform = transport, turns, client, platform
        self._scope, self._look = scope, look
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread: threading.Thread | None = None
        self._due: dict[str, float] = {}  # note name -> when it is tried again

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=f"messaging-owner-turns-{self.platform.value}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=5)

    def _run(self) -> None:
        looked = 0.0
        while not self._stop.is_set():
            with self._scope():
                self.step()
                if time.monotonic() - looked >= LOOK_SECONDS:
                    looked = time.monotonic()
                    self._look()
            self._wake.wait(WATCH_SECONDS)
            self._wake.clear()

    # ── a message arrives ──

    def take(self, msg: InboundMessage, persona_instance_id: str) -> bool:
        """Keep the message for its turn; False for an update already kept or answered."""

        name = f"{msg.update_id}.json"
        path = self._dir() / name
        if path.exists() or self._answered(msg, persona_instance_id):
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write(path, {"state": "new", "at": time.time_ns(), "persona_instance_id": persona_instance_id,
                           "submission_id": self._submission_id(msg), "text": msg.text, "chat_id": msg.chat_id,
                           "thread_id": msg.thread_id, "user_id": msg.user_id, "user_display": msg.user_display,
                           "message_id": msg.message_id, "update_id": msg.update_id})
        self._wake.set()
        return True

    def _submission_id(self, msg: InboundMessage) -> str:
        return f"msg:{self.platform.value}:{msg.update_id}"

    def _answered(self, msg: InboundMessage, persona_instance_id: str) -> bool:
        try:
            home = self.turns.profile_home(persona_instance_id)
            return home is not None and bool(_admissions(home, self._submission_id(msg)))
        except Exception:
            # Kept, not dropped: its own id still makes it one turn.
            logger.warning("whether update %s was answered cannot be read", msg.update_id, exc_info=True)
            return False

    # ── the walk ──

    def _dir(self) -> Path:
        return messaging_turns_dir() / self.platform.value

    def notes(self) -> list[tuple[Path, dict[str, Any]]]:
        found = []
        for path in self._dir().glob("*.json"):
            try:
                note = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                logger.warning("the messaging note %s is unreadable; its message waits", path.name, exc_info=True)
                continue
            if note.get("home"):  # MUTATION: as written and test_what_hermes_stored_by_path_is_read_where_it_is_now is red.
                note["home"] = path_here(note["home"])
            found.append((path, note))
        return sorted(found, key=lambda each: each[1]["at"])

    def step(self) -> None:
        """Move every note on as far as it goes now. Never raises."""

        held: set[str] = set()  # agents with an earlier message still to submit: a later one never overtakes it
        for path, note in self.notes():
            agent = note["persona_instance_id"]
            if self._stop.is_set():
                return
            if time.monotonic() < self._due.get(path.name, 0.0) or (note["state"] == "new" and agent in held):
                held |= {agent} if note["state"] == "new" else set()
                continue
            try:
                while (moved := getattr(self, f"_{note['state']}")(path, note)) is not None:
                    note = moved
                    if self._stop.is_set():  # the bridge that takes over walks the same notes
                        return
            except Exception:
                logger.warning("messaging note %s did not move on", path.name, exc_info=True)
                self._later(path, note)
            if note["state"] == "new":
                held.add(agent)

    def _write(self, path: Path, note: dict[str, Any], **changes: Any) -> dict[str, Any]:
        note = {**note, **changes}
        write_json_atomic(path, note)
        return note

    def _later(self, path: Path, note: dict[str, Any]) -> None:
        """Try the note again after a while, longer each time."""
        note["tries"] = tries = int(note.get("tries") or 0) + 1
        if path.exists():
            write_json_atomic(path, note)
        self._due[path.name] = time.monotonic() + RETRY_SECONDS[min(tries, len(RETRY_SECONDS)) - 1]

    def _new(self, path: Path, note: dict[str, Any]) -> dict[str, Any] | None:
        """Submit it; None while the chat's owner cannot be asked."""

        if not note["text"].strip():
            return self._write(path, note, state="reply", reply=TEXT_ONLY)
        subject = "auth:v1:" + json.dumps([MESSAGING_SUBJECT_PROVIDER, self.platform.value, note["user_id"]], separators=(",", ":"))
        # One author per message, so the owner never answers two that waited together as one turn.
        # MUTATION: leave the update out and test_messages_that_waited_together get the same answer twice.
        author = {"id": f"{self._place(note)}{note['user_id']}:{note['update_id']}", "name": note["user_display"] or note["user_id"]}
        try:
            home, root, receipt = self.turns.submit_from_person(
                self.client, note["persona_instance_id"], note["text"], subject=subject,
                submission_id=note["submission_id"], turn_author=author,
                origin={"messaging": {"platform": self.platform.value, "chat_id": note["chat_id"],
                                      "thread_id": note["thread_id"]}, "queued_at": iso_timestamp(note["at"] / 1e9)})
        except WorkRefused as refused:
            if refused.reason in _LATER:
                logger.warning("a %s message waits for the chat's owner: %s", self.platform.value, refused)
                self._later(path, note)
                if not note.get("told"):
                    self._write(path, note, told=True)
                    self.transport.send(note["chat_id"], KEPT_NOTICE, note["thread_id"], note["message_id"])
                return None
            emit("messaging.refused", platform=self.platform.value, update_id=note["update_id"], chat_id=note["chat_id"],
                 user_id=note["user_id"], reason=refused.reason.value)
            return self._write(path, note, state="reply", reply=f"Not queued: {refused.reason.value}.")
        note = self._write(path, note, state="sent", tries=0, home=str(home), root=root, admission_id=receipt["admission_id"])
        ahead = _turns_before(home, root, receipt["admission_id"])
        emit("messaging.queued", platform=self.platform.value, update_id=note["update_id"],
             run_id=f"{root}/{note['submission_id']}", persona_instance_id=note["persona_instance_id"],
             position=ahead + 1, replay=False)
        self.transport.typing(note["chat_id"], note["thread_id"])
        if ahead:
            self.transport.send(note["chat_id"], QUEUED_NOTICE, note["thread_id"], note["message_id"])
        return note

    def _sent(self, path: Path, note: dict[str, Any]) -> dict[str, Any] | None:
        """The turn's reply once it ended; None while it waits or runs."""
        from agent_runtime.turn_requests import promises_an_answer, reply_text
        from hermes_cli.gateway_client import GatewayRPCError

        home, root, admission_id = Path(note["home"]), note["root"], note["admission_id"]
        row = next(iter(_admissions(home, note["submission_id"])), None)
        if row is not None and row.status in ("queued", "started"):
            return None
        try:
            receipt = self.client.receipt(home, root, admission_id, include_result=True)
        except GatewayRPCError as refusal:
            if row is not None or str(refusal) != "not_found":
                raise
            return self._write(path, note, state="reply", tries=0, reply="(no reply: the chat was deleted)")
        if receipt["status"] == "unknown":
            self.client.resolve_unknown(home, root, admission_id, receipt["execution_generation"])
        elif receipt["status"] != "terminal":
            return None
        return self._write(path, note, state="reply", tries=0, reply=reply_text(receipt),
                           follows=promises_an_answer(receipt.get("result")))

    def _reply(self, path: Path, note: dict[str, Any]) -> None:
        text = (MAYBE_TWICE if note.get("sending") else "") + note["reply"]
        self._write(path, note, sending=True)
        try:
            taken = bool(self.transport.send(note["chat_id"], text, note["thread_id"], note["message_id"]).refs)
        except Exception:
            logger.warning("a reply did not reach %s", self.platform.value, exc_info=True)
            taken = False
        run_id = f"{note.get('root', '')}/{note['submission_id']}"
        if not taken and time.time() - note["at"] / 1e9 < KEEP_REPLY_SECONDS:
            emit("messaging.reply_kept", platform=self.platform.value, update_id=note["update_id"], run_id=run_id)
            self._later(path, {**note, "sending": False})
            return
        self._due.pop(path.name, None)
        if note.get("follows") or note.get("follow_up"):
            self._write(path, note, state="follow" if note.get("follows") else "done", sending=False)
        else:
            path.unlink(missing_ok=True)
        emit("messaging.replied" if taken else "messaging.reply_dropped", platform=self.platform.value,
             update_id=note["update_id"], run_id=run_id)

    def _follow(self, path: Path, note: dict[str, Any]) -> None:
        """What the chat has said since of the work the turn left in the background, each answer as its own note."""
        from agent_runtime.turn_requests import background_answers

        said, waiting = background_answers(Path(note["home"]), note["admission_id"], mine=self._place(note))
        for admission_id, words in said:
            # Named for the answer and the place: two messages whose results came back together get it once.
            # MUTATION: name it for the message and test_a_background_answer's one answer to two messages comes twice.
            answer = path.with_name(f"later-{admission_id}-{self._place(note).split(':')[2]}.json")
            if not answer.exists():
                self._write(answer, {**note, "state": "reply", "at": time.time_ns(), "reply": words, "follow_up": True,
                                     "follows": False, "message_id": None})
                self._wake.set()
        if waiting and time.time() - note["at"] / 1e9 < FOLLOW_SECONDS:
            self._due[path.name] = time.monotonic() + FOLLOW_LOOK_SECONDS
        else:
            path.unlink(missing_ok=True)

    def _place(self, note: dict[str, Any]) -> str:
        """What the author id of every message from the note's platform chat and thread starts with."""
        place = sha256(json.dumps([note["chat_id"], note["thread_id"]]).encode()).hexdigest()[:12]
        return f"messaging:{self.platform.value}:{place}:"

    def _done(self, path: Path, note: dict[str, Any]) -> None:
        if time.time() - note["at"] / 1e9 >= FOLLOW_SECONDS:
            path.unlink(missing_ok=True)


def _admissions(home: Path, submission_id: str) -> list[Any]:
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        return db.admissions.match(request_id=submission_id)


def _turns_before(home: Path, root: str, admission_id: str) -> int:
    """How many turns of the chat come before this one."""
    from persistence_assembly import open_persistence_reader

    with open_persistence_reader(home) as db:
        waiting = [row.admission_id for row in db.admissions.list(session_id=root)]
    return waiting.index(admission_id) if admission_id in waiting else 0
