"""An agent whose chat the session owner runs, and what it sends and hears when it asks another agent (``asker``)."""

from __future__ import annotations

import json
from contextlib import closing, contextmanager

import pytest

import tools.agent_chat_tool  # noqa: F401  (registers the tools)

from tests.agent_runtime.chat_seed import agent_with_profile, chat_store, stored_chat
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tools.registry import registry


class Asker:
    def __init__(self, owner, home, agent_id: str) -> None:
        self.owner, self.home, self.agent = owner, home, agent_id
        self.root = f"persona_chat_{agent_id}_aaaaaaaaaaaa"
        with closing(chat_store(home)) as db:
            stored_chat(db, self.root, agent_id.split("_")[1])

    def send(self, target="dev", message="hi", **args) -> dict:
        """The tool's answer, called as a model calls it."""
        return json.loads(registry.dispatch("agent_chat_send", {"target": target, "message": message, **args},
                                            session_id=self.root))

    @contextmanager
    def in_a_turn(self, *chain):
        """Send inside this agent's own turn, which answers a request that came by way of ``chain``."""
        from agent_runtime.turn_requests.run_record import run_record_path
        from agent_runtime.chat_turn.engine.run_context import turn_authority_scope
        from agent_runtime.vocabulary import AGENT_CALLER

        record = run_record_path("dispatch:asked-me")
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"relay_chain": list(chain)}), encoding="utf-8")
        with turn_authority_scope(AGENT_CALLER, "", "dispatch:asked-me"):
            yield

    def requests(self) -> list[dict]:
        """Each request sent here: its submit, and the ``agent`` and ``title`` of the chat it went to."""
        found = []
        for sent in self.owner.sent:
            if sent["submission_id"].startswith("dispatch:"):
                with closing(chat_store(sent["home"])) as db:
                    row = db.sessions.get(sent["session_id"])
                found.append({**sent, "agent": row.model_config["persona_instance_id"], "title": row.title})
        return found

    def notes(self) -> list[dict]:
        """The requests whose answer is owed."""
        from agent_runtime.turn_requests import sent_runs
        from agent_runtime.agent_requests import REQUEST_ORIGIN_KEY

        return [note["origin"][REQUEST_ORIGIN_KEY] for note in sent_runs(REQUEST_ORIGIN_KEY)]

    def sent_nothing(self) -> bool:
        return self.owner.sent == [] and self.owner.made == [] and self.notes() == []

    def hear(self) -> list[dict]:
        """One pass of the serve, then every answer this agent's chat holds."""
        from agent_runtime.agent_requests import settle_requests
        from agent_runtime.running_work import build_running_work

        settle_requests(lambda call, *args, **kwargs: call(*args, **kwargs), build_running_work)
        return [sent for sent in self.owner.sent if sent["submission_id"].startswith("delivery:")]


@pytest.fixture
def asker(recorded_owner):  # noqa: F811
    home, agent = agent_with_profile("alice")
    return Asker(recorded_owner, home, agent.id)


@pytest.fixture
def teammates(persisted_persona_samples):
    """The sample ``qa`` and ``dev``, each with its profile and one placed copy ``personainst_<name>_agent_2``."""
    from hermes_cli.profiles import create_profile
    from tests.agent_runtime.persona_instance_mint import mint_placed_instance

    for persona in persisted_persona_samples:
        if persona.id in ("qa", "dev"):
            create_profile(persona.hermes_profile, no_alias=True, no_skills=True)
            mint_placed_instance(persona.id, display_name=f"{persona.id.title() if persona.id == 'dev' else 'QA'} Agent")
