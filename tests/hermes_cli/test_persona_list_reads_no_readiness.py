"""``harness persona list`` builds its rows without profile readiness (w3-perf).

The wire row (``persona_instance_summary``) keeps only the tool-visibility head
scalars — permission mode, mutation boundary, tool and blocked counts, effective
toolsets — and none of them depends on readiness. Readiness was nevertheless
computed per row and thrown away: per profile home a credential-pool load, an
OAuth-grant heal and a full plugin discovery, ~29 s of a 47 s live run.

Two pins:

* the reply is byte-identical to what it was before the cut, on a fixture home
  (``tests/fixtures/persona_list_wire.json``, generated from ``69305cc48a`` with
  this file's own builder; volatile timestamps normalised; re-saved 2026-11-14
  for harness_core's ``browser-use`` toolset, d572176d5c, 34 -> 35 tools; re-saved 2026-11-21
  for its ``agent_add_instance`` tool, 2ae02cbf29, 35 -> 36; re-saved 2026-12-04 for v0.23.6, which
  moved the five Feishu document/comment tools out of core: blocked_tools_count 20 -> 15, the 15
  kanban tools left; re-saved 2026-12-11: a skill is a pointer row {pointer, skill, source}; re-saved 2026-12-20
  for ``board``'s ``work_row`` row tool, 36 -> 37; re-saved 2026-12-21: the board deletion (a0418385048) and the chat live log
  deletion (e832052f433) took ``board_cards``, ``board_card_add`` and ``agent_chat_log_path``, 37 -> 34);
* the listing reaches no readiness and no credential pool, with a POSITIVE
  CONTROL: ``persona-instance detail`` — which does emit readiness — trips the
  same recorders on the same home, so a zero here is not an instrument that sees
  nothing.

Killing mutation (applied, red recorded, reverted — the commit message has the
output): ``include_readiness=False`` -> ``True`` in ``persona_instance_summary``
reds ``test_persona_list_computes_no_readiness`` and leaves the shape pin green,
which is the cut's whole claim: readiness never reached the reply.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pytest

from hermes_cli.harness_parts.parser import build_parser
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures" / "persona_list_wire.json"
_MACHINE_ID = re.compile(r"machine:mach_[0-9a-f]+")
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T[\d:.]+(?:Z|[+-]\d{2}:\d{2})?$")


def _parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser()
    build_parser(root.add_subparsers(dest="command"))
    return root


def _run(capsys, argv: list[str]) -> str:
    args = _parser().parse_args(argv)
    assert args.func(args) == 0
    return capsys.readouterr().out


def _normalised(text: str, tmp_root: Path) -> str:
    """The reply with wall-clock values and the per-test temp root replaced; the rest verbatim."""

    def walk(value):
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, str) and _TIMESTAMP.match(value):
            return "<timestamp>"
        if isinstance(value, str):
            # The machine id is minted per run; the address around it is what the reply pins.
            value = _MACHINE_ID.sub("machine:<machine>", value)
            return value.replace(str(tmp_root), "<tmp>").replace("\\", "/")
        return value

    return json.dumps(walk(json.loads(text)), indent=2, sort_keys=False) + "\n"


@pytest.fixture
def roster_home(tmp_path, monkeypatch):
    """Three personas across two profiles, one on the Codex provider (the branch
    whose readiness loads a credential pool)."""

    from agent_runtime.vocabulary import AgentPersona
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import AgentStore

    home = tmp_path / "hermes-home"
    # Gadget's model is its profile's (owner 2026-12-20): beta holds it.
    models = {"alpha": "model: {}\n",
              "beta": "model:\n  default: gpt-5.4\n  provider: openai-codex\n"}
    for profile in ("alpha", "beta"):
        (home / "profiles" / profile).mkdir(parents=True, exist_ok=True)
        (home / "profiles" / profile / "config.yaml").write_text(models[profile], encoding="utf-8")
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    personas = [
        AgentPersona(id="widget", display_name="Widget Agent", role="dev",
                     hermes_profile="alpha"),
        AgentPersona(id="gadget", display_name="Gadget Agent", role="qa",
                     hermes_profile="beta"),
        AgentPersona(id="sprocket", display_name="Sprocket", role="dev",
                     hermes_profile="alpha",
                     skills=["local/plan"]),
    ]
    store = AgentStore()
    for persona in personas:
        mint_hidden_copy(store=PersonaInstanceStore(), persona=store.save(persona))
    return home


def test_persona_list_reply_is_byte_identical_to_before_the_cut(roster_home, capsys, tmp_path):
    reply = _normalised(_run(capsys, ["harness", "persona", "list", "--json"]), tmp_path)
    assert reply == GOLDEN.read_text(encoding="utf-8")


def test_persona_list_computes_no_readiness(roster_home, capsys, monkeypatch):
    from agent import credential_pool
    from agent_runtime.agent_readiness import profile_readiness_memo

    calls: list[str] = []
    real_readiness = profile_readiness_memo.profile_readiness_for_persona
    real_load_pool = credential_pool.load_pool

    def readiness(persona, *a, **kw):
        calls.append(f"readiness:{persona.id}")
        return real_readiness(persona, *a, **kw)

    def load_pool(provider):
        calls.append(f"load_pool:{provider}")
        return real_load_pool(provider)

    monkeypatch.setattr(profile_readiness_memo, "profile_readiness_for_persona", readiness)
    monkeypatch.setattr(credential_pool, "load_pool", load_pool)

    rows = json.loads(_run(capsys, ["harness", "persona", "list", "--json"]))["persona_instances"]
    assert len(rows) == 3 and all("tool_count" in row for row in rows)
    assert calls == []

    # Positive control: the detail verb emits readiness, so the same recorders see it.
    gadget = next(row["persona_instance_id"] for row in rows if row["persona_id"] == "gadget")
    _run(capsys, ["harness", "persona-instance", "detail", gadget, "--json"])
    assert "readiness:gadget" in calls and "load_pool:openai-codex" in calls, calls
