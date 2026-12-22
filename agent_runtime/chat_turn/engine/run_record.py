"""What a sender lends one run beside its text: its folder, its skills, its wall, that nobody is there to answer, and
a Lens Episode's token budget and act gate.

One file per lent run, ``<store_root>/run_records/<sha256(submission_id)>.json``, written by the sender before its
submit and read once by the policy door (:mod:`.authority_policy`), which removes it when the turn ends and refuses
a lent run (``work:``, ``sched:``, ``run:``, ``lens:``) that has none. Nothing sweeps the folder: :func:`submit_lent_run`
takes back the record of a run that will not come to read it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from agent_runtime.chat_turn.engine.authority_client import AuthorityClient

__layer__ = "lanes"
__all__ = ["lent_skills_prompt", "run_record_path", "submit_lent_run", "take_spent"]


def run_record_path(submission_id: str) -> Path:
    from agent_runtime.install_roots import roots

    return roots.store_root() / "run_records" / (hashlib.sha256(submission_id.encode()).hexdigest() + ".json")


def take_spent(submission_id: str) -> dict[str, Any] | None:
    """What an ended Lens run spent (``TurnTokenBudget.summary``), as the policy door left it, and the last of its
    files gone; None for one that never reached its agent."""

    record = run_record_path(submission_id)
    record.unlink(missing_ok=True)  # a run that never started did not read it
    spent = record.with_suffix(".spent")
    try:
        return json.loads(spent.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    finally:
        spent.unlink(missing_ok=True)


def submit_lent_run(client: AuthorityClient, profile_home: Path, session_id: str, text: str, *, subject: str,
                    submission_id: str, turn_author: dict[str, Any], workdir: str | None = None,
                    skill_prompt: str | None = None, lens: dict[str, Any] | None = None) -> dict[str, Any]:
    """Lend the run its record and submit it (:meth:`.AuthorityClient.submit`); its receipt.

    Unattended, on the chat lane's default wall. A submit whose outcome is unknown may be repeated: the same id
    writes the same record and answers the same admission."""

    from hermes_cli.gateway_client import GatewayRPCError, GatewayUnavailableError
    from utils.files import atomic_write_text

    from agent_runtime.runtime_config import mission_chat_default_max_seconds

    path = run_record_path(submission_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps({
        "submission_id": submission_id, "workdir": workdir, "skill_prompt": skill_prompt, "unattended": True,
        "max_wall_seconds": float(mission_chat_default_max_seconds()), **({"lens": lens} if lens else {})},
        ensure_ascii=False))
    try:
        receipt = client.submit(profile_home, session_id, text, subject=subject, submission_id=submission_id,
                                turn_author=turn_author)
    except GatewayUnavailableError:
        path.unlink(missing_ok=True)
        raise
    except GatewayRPCError as refusal:
        if str(refusal) != "admission_conflict":  # a conflict is an earlier run of this id: the record is its own
            path.unlink(missing_ok=True)
        raise
    if receipt["status"] in ("terminal", "unknown"):
        path.unlink(missing_ok=True)  # the run is over, or lost with its owner: it reads no record again
    return receipt


def lent_skills_prompt(profile_home: Path, session_id: str, skills: list[str]) -> str:
    """The skills' text as one preload block for the run's turn, loaded as the agent's own profile loads them; a
    skill that does not load refuses the run (``ValueError``)."""

    from agent.skill_commands import build_preloaded_skills_prompt

    from agent_runtime.install_roots import process_home_scope
    from agent_runtime.vocabulary import render_skill_preload_envelope, skill_preload_revision

    with process_home_scope(profile_home):
        prompt, loaded, missing = build_preloaded_skills_prompt(skills, task_id=session_id)
    if missing:
        raise ValueError(f"Selected skills are not loadable ({', '.join(missing)})")
    return render_skill_preload_envelope(skill_names=loaded, skill_preload_content=prompt,
                                         revision=skill_preload_revision(prompt), delivery="snapshot")
