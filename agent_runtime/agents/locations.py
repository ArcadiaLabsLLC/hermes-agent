"""Where the agents feature keeps its files under the store root: agent records, persona instance records and their
archive, the alias registry, moved chats, and the agent-create progress receipts.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "identity_data_path",
    "agent_create_reservation_path",
    "agent_create_reservations_dir",
    "agent_path",
    "agents_dir",
    "persona_chat_moves_path",
    "persona_instance_aliases_path",
    "persona_instance_path",
    "persona_instances_archive_dir",
    "persona_instances_dir",
]


def agents_dir() -> Path:
    return install_roots.store_root() / "agents"


def agent_path(persona_id: str) -> Path:
    return agents_dir() / f"{persona_id}.json"


def persona_instances_dir() -> Path:
    return install_roots.store_root() / "persona_instances"


def persona_instance_path(persona_instance_id: str) -> Path:
    return persona_instances_dir() / f"{install_roots.safe_path_token(persona_instance_id)}.json"


def persona_instances_archive_dir() -> Path:
    return install_roots.store_root() / "persona_instances_archive"


def persona_instance_aliases_path() -> Path:
    """Durable legacy-id -> canonical-id registry written by the reconciler.

    Emitted as ``identity_map`` on the snapshot/stream so consumers can
    collapse rows persisted under retired id schemes without heuristics.
    """
    return install_roots.store_root() / "persona_instance_aliases.json"


def persona_chat_moves_path() -> Path:
    """Saved chats moved to another instance of their agent: session id -> holding instance.

    Written only by ``persona_assignments.chat_moves.record_chat_move``.
    """
    return install_roots.store_root() / "persona_chat_moves.json"


def agent_create_reservations_dir() -> Path:
    """Recorded-progress receipts for ``runtime.agent.create``.

    A sibling of ``persona_chat_mint_receipts`` rather than a directory inside
    it: the two ledgers answer different questions (one write vs. a two-store
    sequence) and share no reader, and nesting them would make a sweep of one
    silently sweep the other.
    """
    return install_roots.store_root() / "agent_create_reservations"


def agent_create_reservation_path(key_digest: str) -> Path:
    return agent_create_reservations_dir() / f"{install_roots.safe_path_token(key_digest)}.json"


def identity_data_path(family: str, digest: str) -> Path:
    """Machine-local guidance and recovery data, outside published persona records."""
    return install_roots.store_root() / "identity" / family / f"{digest}.json"
