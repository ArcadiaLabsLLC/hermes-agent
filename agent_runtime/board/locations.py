"""Where the board store keeps its files under the store root: each board's definition, cards, archived cards,
conflict sidecars, idempotency receipts and the realm's held archive ledger.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "board_archive_dir",
    "board_archived_card_path",
    "board_card_path",
    "board_cards_dir",
    "board_conflict_path",
    "board_conflicts_dir",
    "board_def_path",
    "board_dir",
    "board_idempotency_dir",
    "board_idempotency_path",
    "board_realm_held_path",
    "boards_root",
]


def boards_root() -> Path:
    return install_roots.store_root() / "boards"


def board_dir(board_id: str) -> Path:
    return boards_root() / install_roots.safe_path_token(board_id)


def board_def_path(board_id: str) -> Path:
    return board_dir(board_id) / "board.json"


def board_realm_held_path(board_id: str) -> Path:
    # which ``archived_card_ids`` the REALM put here, not this machine's own
    # deletes (``agent_runtime.realms.membership.realm_held``); never published (publish walks
    # ``board.json`` and ``cards/``)
    return board_dir(board_id) / "realm_archived.json"


def board_cards_dir(board_id: str) -> Path:
    return board_dir(board_id) / "cards"


def board_card_path(board_id: str, card_id: str) -> Path:
    return board_cards_dir(board_id) / f"{install_roots.safe_path_token(card_id)}.json"


def board_archive_dir(board_id: str) -> Path:
    # archive-never-delete; NOT published to realms
    return board_dir(board_id) / "archive"


def board_archived_card_path(board_id: str, card_id: str) -> Path:
    return board_archive_dir(board_id) / f"{install_roots.safe_path_token(card_id)}.json"


def board_conflicts_dir(board_id: str) -> Path:
    # per-card sync conflict sidecars; NOT published to realms
    return board_dir(board_id) / "conflicts"


def board_conflict_path(board_id: str, card_id: str) -> Path:
    return board_conflicts_dir(board_id) / f"{install_roots.safe_path_token(card_id)}.json"


def board_idempotency_dir(board_id: str) -> Path:
    return board_dir(board_id) / "idempotency"


def board_idempotency_path(board_id: str, key: str) -> Path:
    return board_idempotency_dir(board_id) / f"{install_roots.safe_path_token(key)}.json"
