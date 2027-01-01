"""The session owner as Hermes meets it, with no gateway and no model: it runs what a test says it runs.

``recorded_owner`` switches chats to the owner, answers the owner's control socket (``store.owner_work`` reads it through
its own code) and stands where Hermes makes its ``AuthorityClient``. Every message it takes, and every turn a test
starts, is a real admission in the chat's own store, and is told in the event log by the owner's own code, so what reads
those reads the truth. The chat must be in the store at ``home`` first (``chat_seed.stored_chat``, ``create_chat``).
What the owner itself does with a turn is proved on a real one: ``persona_turns``.
"""

from __future__ import annotations

import contextvars
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests.agent_runtime.chat_seed import chat_store


class RecordedOwner:
    def __init__(self) -> None:
        self.answers = True  # False: it holds its lock and says nothing
        self.sent: list[dict[str, Any]] = []  # each submit, as its sender made it
        self.made: list[str] = []  # each chat it was asked to make
        self.goals: dict[str, dict[str, Any]] = {}  # chat -> its goal: objective, acceptance, gates, max_turns
        self.refuses: Exception | None = None  # what the next submits are answered
        self.waiting: dict[str, list[dict[str, Any]]] = {}  # chat -> its open prompts
        self._chats: dict[str, str] = {}
        self._running: dict[str, dict[str, Any]] = {}
        self._epochs: dict[Path, int] = {}

    # ── what a test says ──

    def start(self, session_id: str, home: Path | None = None, *, text: str = "hi", submission_id: str = "turn-1",
              subject: str | None = None, waiting: bool = False, since: float | None = None, **says: Any) -> str:
        """A turn of the chat runs now, begun at ``since``; its admission id. ``says``: more of the owner's word
        (``current_tool``, …)."""
        home = self._home(home)
        self._admit(home, session_id, text, submission_id, subject)
        return self.take(session_id, home, waiting=waiting, since=since, **says)

    def take(self, session_id: str, home: Path | None = None, *, waiting: bool = False, since: float | None = None,
             **says: Any) -> str:
        """The oldest message waiting in the chat runs now; its admission id."""
        home = self._home(home)
        with closing(chat_store(home)) as db:
            turn = db.admissions.claim(epoch=self._epoch(db, home), session_id=session_id)
            db.messages.append(session_id, NewMessage(role="user", content=turn.payload["text"], timestamp=since))
        self._running[session_id] = {"home": home, "turn": turn, "unit": {
            "kind": "chat", "session": f"agent:{home.name if home.parent.name == 'profiles' else 'main'}"
                                       f":local:dm:{session_id}", "waiting_for_user": waiting, **says}}
        self._tell(home, "persona_chat.turn_started", session_id, turn)
        return turn.admission_id

    def ask(self, session_id: str, question: str = "Which?", choices: tuple[str, ...] = (), *, kind: str = "clarify") -> str:
        """The running turn waits for a person's answer; the prompt's id."""
        prompt = {"kind": kind, "prompt_id": f"prompt-{uuid.uuid4().hex[:8]}", "question": question,
                  "choices": list(choices), "execution_generation": self._running[session_id]["turn"].generation}
        self.waiting.setdefault(session_id, []).append(prompt)
        self._running[session_id]["unit"]["waiting_for_user"] = True
        self._tell(self._running[session_id]["home"], "persona_chat.question_asked" if kind == "clarify"
                   else "running_work.approval_raised", session_id, None)
        return prompt["prompt_id"]

    def end(self, session_id: str, outcome: str = "completed", *, reply: str = "done", at: float | None = None,
            **result: Any) -> None:
        """The running turn is over. ``result``: more of what the turn left (``completed``, ``error``, …)."""
        ran = self._running.pop(session_id)
        self.waiting.pop(session_id, None)
        with closing(chat_store(ran["home"])) as db:
            db.messages.append(session_id, NewMessage(role="assistant", content=reply, timestamp=at))
            db.admissions.settle(epoch=self._epochs[ran["home"]], admission_id=ran["turn"].admission_id,
                                 generation=ran["turn"].generation, outcome=outcome,
                                 result={"result": {"final_response": reply, **result}})
        self._tell(ran["home"], "persona_chat.turn_ended", session_id, ran["turn"],
                   state="projected" if outcome == "completed" else "interrupted")

    def start_request(self, dispatch_id: str, *, sender_root: str, session_id: str, home: Path | None = None,
                      **request: Any) -> str:
        """A turn of the chat ``session_id`` runs for the request ``dispatch_id`` an agent sent from ``sender_root``;
        its admission id."""
        from agent_runtime.agent_requests.on_owner import agent_subject
        from agent_runtime.agents import install_id
        from agent_runtime.turn_requests import note_run
        from agent_runtime.agent_requests import REQUEST_ORIGIN_KEY

        home = self._home(home)
        asker = agent_subject(install_id(), request.setdefault("sender_agent", "asker"))
        note_run(f"dispatch:{dispatch_id}", session_id, {REQUEST_ORIGIN_KEY: {
            "dispatch_id": dispatch_id, "sender_root": sender_root, "dispatched_at": time.time(), "subject": asker,
            **request}}, home=str(home))
        return self.start(session_id, home, submission_id=f"dispatch:{dispatch_id}", subject=asker)

    # ── what Hermes asks: ``AuthorityClient``'s calls ──

    def create_chat(self, profile_home, persona_instance_id, *, title, request_id, client_scope=None, **stamp):
        from agent_runtime.agents import profile_agent
        from agent_runtime.chat_binding.authority_chat_owner import stamp_chat_owner

        if request_id not in self._chats:
            with closing(chat_store(Path(profile_home))) as db:
                made = db.sessions.create(NewSession(session_id=f"chat-{uuid.uuid4().hex[:12]}", source="gui"))
            session_id = self._chats[request_id] = getattr(made, "session_id", made)
            _in(profile_home, lambda: stamp_chat_owner(
                {"client_scope": client_scope, "title": title, **stamp}, session_id=session_id,
                agent=profile_agent(Path(profile_home), persona_instance_id)))
            self.made.append(session_id)
        return self._chats[request_id]

    def submit(self, profile_home, session_id, text, *, subject, submission_id, turn_author):
        if self.refuses is not None:
            raise self.refuses
        self.sent.append({"home": Path(profile_home), "session_id": session_id, "text": text, "subject": subject,
                          "submission_id": submission_id, "turn_author": turn_author})
        admission = self._admit(Path(profile_home), session_id, text, submission_id, subject)
        return self.receipt(profile_home, session_id, admission)

    def receipt(self, profile_home, session_id, admission_id, *, include_result=False):
        with closing(chat_store(Path(profile_home))) as db:
            row = db.admissions.get(admission_id=admission_id)
            saved = db.admissions.settled_result(admission_id=admission_id) if include_result else None
        return {"admission_id": admission_id, "status": str(row.status), "outcome": row.outcome,
                "execution_generation": row.generation, **((saved.result if saved else None) or {})}

    def withdraw(self, profile_home, session_id, admission_id):
        was = self.receipt(profile_home, session_id, admission_id)["status"]
        if was == "started":
            self.end(session_id, "interrupted", reply="")
        elif was == "queued":
            home = Path(profile_home)
            with closing(chat_store(home)) as db:
                db.admissions.cancel(epoch=self._epoch(db, home), admission_id=admission_id)
        return was

    def prompts(self, profile_home, session_id):
        return self.waiting.get(session_id, [])

    def set_goal(self, profile_home, session_id, objective, **how):
        return self.goals.setdefault(session_id, {"objective": objective, **how})["objective"] == objective

    def clear_goal(self, profile_home, session_id):
        self.goals.pop(session_id, None)

    def running_turns(self, profile_home, turn_ids):
        return {}

    # ── how it is reached ──

    def control(self, ask):
        def answered(root, verb, **how):
            if verb != "active-work":
                return ask(root, verb, **how)
            units = [ran["unit"] for ran in self._running.values()]
            return ({"active_work": units} if self.answers else None), True

        return answered

    def _admit(self, home, session_id, text, submission_id, subject):
        from gateway.owner_identity import host_owner_subject

        with closing(chat_store(home)) as db:
            row, _new = db.admissions.admit(
                epoch=self._epoch(db, home), principal_id=subject or host_owner_subject(), session_id=session_id,
                request_id=submission_id, payload={"text": text})
        return row.admission_id

    def _epoch(self, db, home):
        if home not in self._epochs:
            self._epochs[home] = db.runtime.begin_epoch(instance_id="recorded")
        return self._epochs[home]

    @staticmethod
    def _tell(home, event, session_id, turn, **facts):
        from agent_runtime.chats.sessions.owner_events import _tell
        from agent_runtime.store import turn_name

        name = None
        if turn is not None:
            name, facts["client_message_id"] = turn_name([(turn.admission_id, turn.request_id)])
        _in(home, lambda: _tell(event, session_id, name, **facts))

    @staticmethod
    def _home(home):
        from agent_runtime.chats import chat_session_db_path

        return Path(home) if home is not None else Path(chat_session_db_path()).parent


def _in(home, call):
    """``call()`` as the owner runs it: with the chat's profile as its home."""
    from hermes_constants import set_hermes_home_override

    def there():
        set_hermes_home_override(home)
        return call()

    return contextvars.copy_context().run(there)


@pytest.fixture
def recorded_owner(monkeypatch):
    """A :class:`RecordedOwner` that runs nothing yet, for the root this process has now."""
    # A serve beside it runs no chats of its own.
    monkeypatch.setattr("agent_runtime.serve_process.background_workers.BackgroundWorkers._start_session_owner", lambda _serve: None)
    from agent_runtime import agent_requests, turn_requests
    from agent_runtime.turn_requests import authority_client
    from agent_runtime.agent_requests import install_owner_route
    from gateway import control_socket
    from hermes_constants import get_default_hermes_root, get_hermes_home

    owner = RecordedOwner()
    root = get_default_hermes_root(home=get_hermes_home())
    root.mkdir(parents=True, exist_ok=True)
    (root / "gateway.lock").touch()  # what says an owner was ever started here
    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    monkeypatch.setattr(control_socket, "query_gateway_control_checked",
                        owner.control(control_socket.query_gateway_control_checked))
    for door in (turn_requests, authority_client):
        monkeypatch.setattr(door, "AuthorityClient", lambda *_a: owner)
    install_owner_route(agent_requests)
    return owner
