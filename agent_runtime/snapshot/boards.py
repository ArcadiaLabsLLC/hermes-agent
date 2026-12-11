"""The frame's board parity warnings. The board rows themselves are
``board_store.summary``'s (RT-PKG-ETERNIA-LISTS-BOARDS-WITH-ONE-CALL).
"""

from __future__ import annotations

from agent_runtime.vocabulary import section_rows

__layer__ = "stores"

__all__ = [
    "_board_parity_warnings",
]


def _board_parity_warnings(data) -> list[dict]:
    warnings: list[dict] = []
    for board in section_rows(data.get("boards")):
        if board.get("orphaned"):
            warnings.append(
                {
                    "code": "orphaned_board",
                    "entity_id": board.get("board_id"),
                    "detail": (
                        f"board '{board.get('board_id')}' points at workspace "
                        f"'{board.get('workspace_id')}' which no longer resolves; archive to repair"
                    ),
                }
            )
        for card_id in board.get("conflict_card_ids") or []:
            warnings.append(
                {
                    "code": "board_card_conflict",
                    "entity_id": card_id,
                    "board_id": board.get("board_id"),
                    "detail": (
                        f"board card '{card_id}' has an unresolved realm-sync conflict; "
                        "resolve with `harness board resolve-conflict <card_id> --take local|remote`"
                    ),
                }
            )
    return warnings
