"""Local, version-bound operator guidance. Only a new chat composes it into its stable prompt."""
from __future__ import annotations

import json

from agent_runtime.agents.create.bundled_agents.catalog import shipped_agent
from agent_runtime.agents.identity.edits.contracts import AgentEditRefused, fingerprint
from agent_runtime.agents.locations import identity_data_path
from agent_runtime.store import agent_record_write_lock
from utils import atomic_json_write

__layer__ = "stores"


def guidance_path(persona_id):
    return identity_data_path("instructions", fingerprint(persona_id))


def _binding(persona):
    bundled = shipped_agent(persona.id)
    return [persona.id, persona.hermes_profile, bundled.version if bundled else None]


def validate_instructions(text):
    if not isinstance(text, str) or "\x00" in text or len(text.encode("utf-8")) > 16384:
        raise AgentEditRefused("invalid_params", -32602, field="instructions")


def read_instructions(persona):
    path = guidance_path(persona.id)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    if record["binding"] != _binding(persona):
        return None
    validate_instructions(record["text"])
    return record["text"] or None


def save_instructions(persona, text):
    from agent_runtime.agents.identity.edits.receipts import check_preimage
    from agent_runtime.agents.locations import agent_path
    validate_instructions(text)
    with agent_record_write_lock("persona", persona.id):
        stored = json.loads(agent_path(persona.id).read_text(encoding="utf-8"))
        check_preimage("persona", persona.id, stored)
        atomic_json_write(guidance_path(persona.id), {"binding": _binding(persona), "text": text})
